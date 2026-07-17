"""Dashboard routes for the investigation agent — the human-facing surface.

Mirrors the conventions of app/api/dashboard_routes.py (plain-int status codes,
`TemplateResponse(request, ...)`, HMTX fragments on `HX-Request`) and delegates
every state change to app/agent/service.py so it cannot drift from the JSON API.

The detail page auto-polls a `/live` fragment while a run is in progress, so the
task force watches turns climb and denials appear in real time, and the kill
button visibly stops the run. Polling stops the moment the run is terminal.
"""

import logging
from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.agent.config import PROFILES
from app.agent.provider import AnthropicClientProtocol, get_agent_client_dep
from app.agent.readiness import AGENT_READY
from app.agent.service import (
    TERMINAL_STATUSES,
    PendingActionNotExecutable,
    PendingActionNotFound,
    PendingActionNotPending,
    approve_pending,
    build_investigation_row,
    launch,
    reject_pending,
    request_kill,
)
from app.config import Settings, get_settings
from app.database.connection import get_db
from app.database.models import (
    AgentAction,
    AgentPendingAction,
    FNOLRecord,
    Investigation,
)
from app.templates_config import templates

logger = logging.getLogger(__name__)

agent_dashboard_router = APIRouter()

PROFILE_NAME = "claims_investigator"

# status -> badge modifier class (defined in static/css/style.css). Anything not
# listed is a run stopped by a bound or a refusal -> the amber "stopped" style.
STATUS_BADGE = {
    "queued": "badge-queued",
    "running": "badge-running",
    "completed": "badge-completed",
    "killed": "badge-killed",
    "error": "badge-error",
}


def _badge_class(status: str) -> str:
    return STATUS_BADGE.get(status, "badge-stopped")


def _list_with_error(request: Request, db: Session, error: str, status_code: int):
    """Re-render the list page with a launch error, instead of a bare 500/JSON."""
    rows = db.query(Investigation).order_by(Investigation.id.desc()).all()
    return templates.TemplateResponse(
        request,
        "agent/list.html",
        {
            "investigations": [r.to_dict() for r in rows],
            "badge_for": STATUS_BADGE,
            "agent_ready": AGENT_READY,
            "launch_error": error,
        },
        status_code=status_code,
    )


def _load(investigation_id: int, db: Session) -> Investigation:
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(status_code=404, detail="Investigation not found")
    return inv


def _live_context(investigation_id: int, db: Session, **extra) -> dict:
    """Everything the live fragment and the detail page need about one run."""
    inv = _load(investigation_id, db)
    actions = (
        db.query(AgentAction)
        .filter(AgentAction.investigation_id == investigation_id)
        .order_by(AgentAction.seq)
        .all()
    )
    pending = (
        db.query(AgentPendingAction)
        .filter(AgentPendingAction.investigation_id == investigation_id)
        .all()
    )
    action_dicts = [a.to_dict() for a in actions]
    is_terminal = inv.status in TERMINAL_STATUSES

    # The runner writes turns/tool_calls onto the investigation row only when it
    # finishes, so those fields read 0 for the whole run. The action log, on the
    # other hand, gains a row per call in real time. Derive live progress from it
    # so the poll shows turns climbing; fall back to the authoritative row counts
    # once the run is terminal (a text-only final turn writes no action row).
    live_turns = max((a["turn"] for a in action_dicts), default=0)
    live_calls = len(action_dicts)

    ctx = {
        "inv": inv.to_dict(),
        "actions": action_dicts,
        "pending": [p.to_dict() for p in pending],
        "is_terminal": is_terminal,
        "badge_class": _badge_class(inv.status),
        "turns_display": inv.turns_used if is_terminal else live_turns,
        "calls_display": inv.tool_calls_used if is_terminal else live_calls,
    }
    ctx.update(extra)
    return ctx


# --- List ---


@agent_dashboard_router.get("/investigations", response_class=HTMLResponse)
async def investigations_list(request: Request, db: Session = Depends(get_db)):
    """List every investigation, newest first."""
    rows = db.query(Investigation).order_by(Investigation.id.desc()).all()
    return templates.TemplateResponse(
        request,
        "agent/list.html",
        {
            "investigations": [r.to_dict() for r in rows],
            "badge_for": STATUS_BADGE,
            "agent_ready": AGENT_READY,
        },
    )


# --- Create ---


@agent_dashboard_router.post("/investigations", response_class=HTMLResponse)
async def create_investigation(
    request: Request,
    objective: str = Form(...),
    authorised_by: str = Form(...),
    trigger_claim_id: Optional[str] = Form(None),
    client: AnthropicClientProtocol = Depends(get_agent_client_dep),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    """Launch an investigation from the dashboard form, then show its live page."""
    if not AGENT_READY["ok"]:
        # The dashboard renders a friendly page rather than raising the 503 that
        # `require_agent_ready` (used by the JSON API) would return.
        return _list_with_error(
            request, db, f"Agent unavailable: {AGENT_READY['detail']}", 503
        )

    # Validate the trigger claim the same way the JSON API does: a bad or missing
    # claim id must be a rendered error, never a raw ValueError/FK 500.
    claim_id = None
    if trigger_claim_id and trigger_claim_id.strip():
        try:
            claim_id = int(trigger_claim_id)
        except ValueError:
            return _list_with_error(
                request, db, f"Trigger claim id must be a number, got {trigger_claim_id!r}.", 400
            )
        if db.get(FNOLRecord, claim_id) is None:
            return _list_with_error(
                request, db, f"Trigger claim {claim_id} does not exist.", 400
            )

    profile = PROFILES[PROFILE_NAME]
    inv = build_investigation_row(
        profile=profile,
        objective=objective,
        trigger_claim_id=claim_id,
        authorised_by=authorised_by,
        authorisation_source="dashboard",
        settings=settings,
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    inv_id = inv.id

    launch(inv_id, objective, client=client, profile=profile, settings=settings)

    return RedirectResponse(
        url=f"/dashboard/investigations/{inv_id}", status_code=303
    )


# --- Detail + live fragment ---


@agent_dashboard_router.get(
    "/investigations/{investigation_id}", response_class=HTMLResponse
)
async def investigation_detail(
    request: Request, investigation_id: int, db: Session = Depends(get_db)
):
    """Full investigation page: identity, bounds vs used, brief, action log."""
    return templates.TemplateResponse(
        request, "agent/detail.html", _live_context(investigation_id, db)
    )


@agent_dashboard_router.get(
    "/investigations/{investigation_id}/live", response_class=HTMLResponse
)
async def investigation_live(
    request: Request, investigation_id: int, db: Session = Depends(get_db)
):
    """The auto-polled fragment: status, bounds vs used, brief, action log."""
    return templates.TemplateResponse(
        request, "agent/_live.html", _live_context(investigation_id, db)
    )


# --- Kill ---


@agent_dashboard_router.post(
    "/investigations/{investigation_id}/kill", response_class=HTMLResponse
)
async def kill_investigation(
    request: Request,
    investigation_id: int,
    killed_by: str = Form("dashboard user"),
    db: Session = Depends(get_db),
):
    """Request a kill, then re-render the live fragment (or redirect)."""
    request_kill(investigation_id, killed_by, db)
    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request, "agent/_live.html", _live_context(investigation_id, db)
        )
    return RedirectResponse(
        url=f"/dashboard/investigations/{investigation_id}", status_code=303
    )


# --- Approve / reject a proposed action ---


@agent_dashboard_router.post(
    "/investigations/{investigation_id}/actions/{pending_id}/approve",
    response_class=HTMLResponse,
)
async def approve_action(
    request: Request,
    investigation_id: int,
    pending_id: int,
    decided_by: str = Form(...),
    notes: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Approve a proposed SIU referral (attributed to the human) and re-render."""
    action_error = None
    try:
        approve_pending(pending_id, decided_by, notes, db)
    except PendingActionNotFound:
        raise HTTPException(status_code=404, detail="Pending action not found")
    except PendingActionNotPending as exc:
        action_error = f"Already {exc.current_status}; nothing was opened."
    except PendingActionNotExecutable as exc:
        action_error = f"{exc.action_type} cannot be approved here."

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request,
            "agent/_live.html",
            _live_context(investigation_id, db, action_error=action_error),
        )
    return RedirectResponse(
        url=f"/dashboard/investigations/{investigation_id}", status_code=303
    )


@agent_dashboard_router.post(
    "/investigations/{investigation_id}/actions/{pending_id}/reject",
    response_class=HTMLResponse,
)
async def reject_action(
    request: Request,
    investigation_id: int,
    pending_id: int,
    decided_by: str = Form(...),
    notes: Optional[str] = Form(None),
    db: Session = Depends(get_db),
):
    """Reject a proposed action and re-render."""
    action_error = None
    try:
        reject_pending(pending_id, decided_by, notes, db)
    except PendingActionNotFound:
        raise HTTPException(status_code=404, detail="Pending action not found")
    except PendingActionNotPending as exc:
        action_error = f"Already {exc.current_status}."

    if request.headers.get("HX-Request"):
        return templates.TemplateResponse(
            request,
            "agent/_live.html",
            _live_context(investigation_id, db, action_error=action_error),
        )
    return RedirectResponse(
        url=f"/dashboard/investigations/{investigation_id}", status_code=303
    )
