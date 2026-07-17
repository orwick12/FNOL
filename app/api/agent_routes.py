"""Investigation API — the governed surface on the track-2 agent.

Track 1 (app/api/routes.py) is untouched. This router launches, observes, kills,
and adjudicates agent runs. Every endpoint returns the model's own `to_dict()`
(the repo has no `from_attributes`), and the write paths delegate to
app/agent/service.py so the JSON API and the HTMX dashboard cannot drift.

BACKGROUND EXECUTION, ON PURPOSE
---------------------------------
`POST /investigations` runs the agent via `asyncio.create_task` under the
in-process `RunRegistry`, NOT FastAPI `BackgroundTasks`. BackgroundTasks gives no
cancellable handle, so the kill switch could not exist. The task is spawned only
after the row is committed and its id is in hand, so an immediate `GET` cannot
404.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.agent.config import PROFILES
from app.agent.provider import AnthropicClientProtocol, get_agent_client_dep
from app.agent.readiness import require_agent_ready
from app.agent.service import (
    PendingActionNotExecutable,
    PendingActionNotFound,
    PendingActionNotPending,
    approve_pending,
    build_investigation_row,
    launch,
    reject_pending,
    request_kill,
)
from app.api.agent_schemas import (
    CreateInvestigationRequest,
    DecisionRequest,
    KillInvestigationRequest,
)
from app.config import Settings, get_settings
from app.database.connection import get_db
from app.database.models import AgentAction, AgentPendingAction, FNOLRecord, Investigation

logger = logging.getLogger(__name__)

agent_router = APIRouter()

PROFILE_NAME = "claims_investigator"


def _get_investigation_or_404(investigation_id: int, db: Session) -> Investigation:
    inv = db.get(Investigation, investigation_id)
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"investigation {investigation_id} not found",
        )
    return inv


@agent_router.post("/investigations", status_code=status.HTTP_202_ACCEPTED)
async def create_investigation(
    payload: CreateInvestigationRequest,
    response: Response,
    _ready: None = Depends(require_agent_ready),
    client: AnthropicClientProtocol = Depends(get_agent_client_dep),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict:
    """Launch a claims investigation. Returns 202 with the queued row.

    Must be async: the background run is spawned with `asyncio.create_task`,
    which needs a running event loop. The row is committed synchronously here so
    the returned id is immediately readable.
    """
    if payload.trigger_claim_id is not None:
        claim = db.get(FNOLRecord, payload.trigger_claim_id)
        if claim is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"trigger_claim_id {payload.trigger_claim_id} does not exist",
            )

    profile = PROFILES[PROFILE_NAME]
    inv = build_investigation_row(
        profile=profile,
        objective=payload.objective,
        trigger_claim_id=payload.trigger_claim_id,
        authorised_by=payload.authorised_by,
        authorisation_source="api",
        settings=settings,
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    inv_id = inv.id

    # Spawn AFTER commit so the row exists before we return. The background task
    # does not touch this request's `db` session (it closes when we return); the
    # runner uses its own SessionLocal / AgentSessionLocal.
    launch(
        inv_id,
        payload.objective,
        client=client,
        profile=profile,
        settings=settings,
    )

    response.headers["Location"] = f"/api/v1/investigations/{inv_id}"
    return inv.to_dict()


@agent_router.get("/investigations")
async def list_investigations(db: Session = Depends(get_db)) -> dict:
    """List investigations, newest first."""
    rows = db.query(Investigation).order_by(Investigation.id.desc()).all()
    return {"investigations": [r.to_dict() for r in rows]}


@agent_router.get("/investigations/{investigation_id}")
async def get_investigation(
    investigation_id: int, db: Session = Depends(get_db)
) -> dict:
    """Get one investigation's full state, including its brief and warnings."""
    return _get_investigation_or_404(investigation_id, db).to_dict()


@agent_router.get("/investigations/{investigation_id}/actions")
async def get_investigation_actions(
    investigation_id: int, db: Session = Depends(get_db)
) -> dict:
    """Get the full action log — every requested call, allowed, denied, or gated.

    Denied and gated rows are returned like any other. Nothing is filtered here;
    a hidden denial is indistinguishable from a control that was never there.
    """
    _get_investigation_or_404(investigation_id, db)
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
    return {
        "actions": [a.to_dict() for a in actions],
        "pending_actions": [p.to_dict() for p in pending],
    }


@agent_router.post("/investigations/{investigation_id}/kill")
async def kill_investigation(
    investigation_id: int,
    payload: KillInvestigationRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Request a kill. Idempotent; safe on a run that already finished."""
    inv = request_kill(investigation_id, payload.killed_by, db)
    if inv is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"investigation {investigation_id} not found",
        )
    return inv.to_dict()


@agent_router.post(
    "/investigations/{investigation_id}/actions/{pending_id}/approve"
)
async def approve_action(
    investigation_id: int,
    pending_id: int,
    payload: DecisionRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Approve a proposed SIU referral and open it, attributed to the human."""
    try:
        referral = approve_pending(pending_id, payload.decided_by, payload.notes, db)
    except PendingActionNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"pending action {pending_id} not found",
        )
    except PendingActionNotPending as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"pending action already {exc.current_status}",
        )
    except PendingActionNotExecutable as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"action type {exc.action_type!r} cannot be approved",
        )
    return referral.to_dict()


@agent_router.post(
    "/investigations/{investigation_id}/actions/{pending_id}/reject"
)
async def reject_action(
    investigation_id: int,
    pending_id: int,
    payload: DecisionRequest,
    db: Session = Depends(get_db),
) -> dict:
    """Reject a proposed action. No irreversible effect is created."""
    try:
        pending = reject_pending(pending_id, payload.decided_by, payload.notes, db)
    except PendingActionNotFound:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"pending action {pending_id} not found",
        )
    except PendingActionNotPending as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"pending action already {exc.current_status}",
        )
    return pending.to_dict()
