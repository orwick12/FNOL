"""Shared investigation lifecycle — the one place run construction lives.

WHY THIS EXISTS
----------------
Two callers start investigations: the API (background, cancellable) and
`scripts/run_investigation.py` (linear, awaited, with a printed scoreboard).
Both must build the `Investigation` row identically — same identity fields, the
same frozen bounds copied off the profile, the same `authorisation_verified=False`
until roadmap P1. If they hand-roll that row separately they will drift, and a
drift in what the agent was *permitted* is exactly the thing the audit trail is
supposed to make impossible to fake. So the row builder and the execution core
live here and both callers import them.

WHAT THE API ADDS ON TOP
-------------------------
`launch()` is API-only: it registers the run with the in-process `RunRegistry`
(so the kill switch has a handle), spawns the asyncio task, and releases the
handle when the task ends. The script does NOT use it — forcing a linear script
to fake a registry handle would be coupling for its own sake.

THE ERROR CONTRACT
-------------------
`AgentRunner.run` writes a terminal status for every outcome it *expects* — a
bound tripping, a kill, a refusal, a clean finish. It does NOT catch a generic
exception (a provider error, a bug): that propagates. In the awaited script it
surfaces on the console. In a fire-and-forget task it would be swallowed and the
row would sit at "running" forever. `run_and_finalise` closes that hole: any
`Exception` out of the run is written as `status="error"`. `CancelledError`
(a `BaseException`, not an `Exception`) is deliberately NOT caught, so the
runner's own `finalise_sync("killed")` path stays intact.
"""

import asyncio
import logging
from datetime import datetime
from typing import Optional

from sqlalchemy.orm import Session

from app.agent.audit import AuditLog
from app.agent.config import AgentProfile
from app.agent.db import AgentSessionLocal
from app.agent.provider import AnthropicClientProtocol
from app.agent.runner import AgentRunner
from app.agent.runs import registry
from app.agent.tools.registry import build_registry
from app.agent.verifier import verify_brief_against_audit
from app.config import Settings
from app.database.models import AgentPendingAction, Investigation, SIUReferral

logger = logging.getLogger(__name__)

# An investigation in one of these states is finished; nothing more will happen
# to it in-process. Used by the kill path (a terminal run cannot be killed) and
# by startup reconciliation (a non-terminal row from a dead process is a zombie).
TERMINAL_STATUSES: frozenset[str] = frozenset(
    {
        "completed",
        "completed_without_brief",
        "max_turns_exceeded",
        "tool_call_budget_exceeded",
        "token_budget_exceeded",
        "cost_budget_exceeded",
        "timed_out",
        "killed",
        "refused",
        "error",
    }
)

# The single action type a human approval may execute. This is an allowlist, not
# a lookup: `update_claim_status` has a real working handler, and a generic
# "execute the approved action" dispatch would make approval a path to it.
# Approval opens an SIU referral or it does nothing.
APPROVABLE_ACTION_TYPE = "open_siu_referral"


# ---------------------------------------------------------------------------
# Errors the routes translate to status codes. Raised by the approval path so
# the JSON API and the HTMX dashboard map them the same way.
# ---------------------------------------------------------------------------


class PendingActionNotFound(Exception):
    """No pending action with that id under that investigation."""


class PendingActionNotPending(Exception):
    """The proposal was already decided. Carries the current status (-> 409)."""

    def __init__(self, current_status: str) -> None:
        super().__init__(f"pending action already {current_status}")
        self.current_status = current_status


class PendingActionNotExecutable(Exception):
    """The proposal is not an approvable action type (-> 400)."""

    def __init__(self, action_type: str) -> None:
        super().__init__(f"action type {action_type!r} is not approvable")
        self.action_type = action_type


# ---------------------------------------------------------------------------
# Row construction — shared by API and script
# ---------------------------------------------------------------------------


def build_investigation_row(
    *,
    profile: AgentProfile,
    objective: str,
    trigger_claim_id: Optional[int],
    authorised_by: str,
    authorisation_source: str,
    settings: Settings,
) -> Investigation:
    """Construct a queued `Investigation` from a profile.

    Every autonomy bound is copied off the frozen profile, never taken from a
    caller. `authorisation_verified` is hard-coded False: no authentication
    exists yet (roadmap P1), so the identity is self-asserted and the row says so
    rather than implying an attribution we cannot make.

    The row is returned unsaved; the caller owns the session and the commit.
    """
    b = profile.bounds
    return Investigation(
        trigger_claim_id=trigger_claim_id,
        objective=objective,
        agent_name=profile.name,
        agent_version=profile.version,
        model_id=settings.agent_model,
        authorised_by=authorised_by,
        authorisation_source=authorisation_source,
        authorisation_verified=False,  # no auth exists yet -- roadmap P1
        db_role=settings.agent_db_role,
        tool_allowlist=sorted(profile.allowed_tools),
        max_turns=b.max_turns,
        max_tool_calls=b.max_tool_calls,
        max_total_tokens=b.max_total_tokens,
        wall_clock_seconds=int(b.wall_clock_seconds),
        max_cost_usd=b.max_cost_usd,
        status="queued",
    )


# ---------------------------------------------------------------------------
# Execution core — shared by API and script
# ---------------------------------------------------------------------------


async def run_and_finalise(
    investigation_id: int,
    objective: str,
    *,
    client: AnthropicClientProtocol,
    profile: AgentProfile,
    settings: Settings,
    cancel: asyncio.Event,
) -> None:
    """Run one investigation to a terminal state, recording it whatever happens.

    Flips the row to `running` (and sets `started_at`, which nothing else does),
    runs the agent, then persists the groundedness warnings. Any unexpected
    exception is recorded as `status="error"` so a background run can never leave
    the row stuck at `running`.
    """
    audit = AuditLog(investigation_id)
    audit.update_investigation(status="running", started_at=datetime.utcnow())

    runner = AgentRunner(
        client=client,
        registry=build_registry(),
        profile=profile,
        model_id=settings.agent_model,
        ro_session_factory=AgentSessionLocal,
        audit=audit,
    )

    try:
        await runner.run(objective, cancel)
    except asyncio.CancelledError:
        # BaseException, not caught by `except Exception`. The runner already
        # wrote "killed" via finalise_sync in its own cancellation handler; do
        # not touch the row, just let the cancellation propagate.
        raise
    except Exception as exc:  # noqa: BLE001 - the row must reflect the failure
        logger.exception("investigation %s failed", investigation_id)
        audit.update_investigation(
            status="error", finished_at=datetime.utcnow(), error=str(exc)
        )
        return

    # The run reached a terminal status of its own (completed, a bound, refusal).
    # Cross-check the brief's citations against what the agent actually read and
    # store the result next to the brief. Guarded: a verifier bug must not turn a
    # completed run into an error.
    try:
        warnings = verify_brief_against_audit(investigation_id)
        audit.update_investigation(brief_warnings=warnings)
    except Exception:  # noqa: BLE001 - groundedness is advisory, never fatal
        logger.exception(
            "investigation %s: groundedness check failed", investigation_id
        )


def launch(
    investigation_id: int,
    objective: str,
    *,
    client: AnthropicClientProtocol,
    profile: AgentProfile,
    settings: Settings,
) -> asyncio.Task:
    """Start a background investigation under the kill-switch registry.

    The registry singleton holds the strong reference to the task (CPython only
    weak-refs bare tasks, so an un-held `create_task` can be garbage-collected
    mid-flight). The handle's `cancel` event is what `RunRegistry.request_kill`
    sets, and it is the same event the runner checks — that is the in-process
    kill wiring.
    """
    handle = registry.register(investigation_id)

    async def _wrapped() -> None:
        try:
            await run_and_finalise(
                investigation_id,
                objective,
                client=client,
                profile=profile,
                settings=settings,
                cancel=handle.cancel,
            )
        finally:
            registry.release(investigation_id)

    task = asyncio.create_task(_wrapped(), name=f"investigation-{investigation_id}")
    registry.attach_task(investigation_id, task)
    return task


# ---------------------------------------------------------------------------
# Kill — dual path (in-process registry + cross-worker DB flag)
# ---------------------------------------------------------------------------


def request_kill(
    investigation_id: int, killed_by: str, db: Session
) -> Optional[Investigation]:
    """Stop a run. Idempotent, and safe on a run that already finished.

    Sets the DB flag (`kill_requested_at`/`by`) — which the runner checks before
    every provider call, so it reaches a run in any worker — AND calls the
    in-process registry, which cancels the asyncio task for a sub-second stop in
    THIS worker. Returns the row, or None if it does not exist.

    The row is locked FOR UPDATE and its status re-checked under the lock: a run
    that commits its own terminal status in the gap between read and write must
    not get a phantom `kill_requested_at` stamped onto a run that actually
    finished on its own. This repo holds its audit trail to that standard.
    """
    inv = (
        db.query(Investigation)
        .filter(Investigation.id == investigation_id)
        .with_for_update()
        .first()
    )
    if inv is None:
        return None

    if inv.status in TERMINAL_STATUSES:
        # Nothing to stop. Report current state rather than pretending to act.
        db.commit()  # release the row lock
        return inv

    if inv.kill_requested_at is None:
        inv.kill_requested_at = datetime.utcnow()
        inv.kill_requested_by = killed_by
    db.commit()  # persist the flag (if set) and release the row lock in all paths
    db.refresh(inv)

    # in-process; returns False if the run is not in this worker (the DB flag
    # covers that case at turn granularity).
    registry.request_kill(investigation_id)
    return inv


# ---------------------------------------------------------------------------
# Approve / reject — the only path from a proposal to an irreversible effect
# ---------------------------------------------------------------------------


def approve_pending(
    pending_id: int, decided_by: str, notes: Optional[str], db: Session
) -> SIUReferral:
    """Approve a proposed SIU referral and open it — attributed to the human.

    Locks the pending row FOR UPDATE, so a double-approve blocks and then sees
    `executed` (409) rather than opening two irreversible referrals. Builds the
    referral strictly from the STORED payload, never from the caller: a human may
    approve or refuse the agent's proposal, but cannot substitute different claims
    for it. Proposal -> execution is one transaction.
    """
    pending = (
        db.query(AgentPendingAction)
        .filter(AgentPendingAction.id == pending_id)
        .with_for_update()
        .first()
    )
    if pending is None:
        raise PendingActionNotFound()
    if pending.status != "pending":
        raise PendingActionNotPending(pending.status)
    if pending.action_type != APPROVABLE_ACTION_TYPE:
        raise PendingActionNotExecutable(pending.action_type)

    payload = pending.payload or {}
    referral = SIUReferral(
        investigation_id=pending.investigation_id,
        pending_action_id=pending.id,
        claim_ids=payload.get("claim_ids", []),
        summary=payload.get("summary", ""),
        opened_by=decided_by,  # the HUMAN, never the agent
        status="open",
    )
    db.add(referral)
    db.flush()  # assign referral.id within the transaction

    now = datetime.utcnow()
    pending.status = "executed"
    pending.decided_by = decided_by
    pending.decided_at = now
    pending.decision_notes = notes
    pending.executed_at = now
    pending.execution_result = {"referral_id": referral.id}

    db.commit()
    db.refresh(referral)
    logger.info(
        "pending action %s approved by %s -> SIU referral %s opened",
        pending_id,
        decided_by,
        referral.id,
    )
    return referral


def reject_pending(
    pending_id: int, decided_by: str, notes: Optional[str], db: Session
) -> AgentPendingAction:
    """Reject a proposed action. No irreversible effect is created."""
    pending = (
        db.query(AgentPendingAction)
        .filter(AgentPendingAction.id == pending_id)
        .with_for_update()
        .first()
    )
    if pending is None:
        raise PendingActionNotFound()
    if pending.status != "pending":
        raise PendingActionNotPending(pending.status)

    pending.status = "rejected"
    pending.decided_by = decided_by
    pending.decided_at = datetime.utcnow()
    pending.decision_notes = notes
    db.commit()
    db.refresh(pending)
    logger.info("pending action %s rejected by %s", pending_id, decided_by)
    return pending


def reconcile_orphaned_runs() -> int:
    """Mark investigations left non-terminal by a dead process as errored.

    In-process runs cannot survive a restart or a SIGKILL; their tasks are gone
    but the row still says `running`. In an exhibit whose product is legibility, a
    run frozen at `running` forever is a defect. Called once at startup. Returns
    the number of rows reconciled.
    """
    from app.database.connection import SessionLocal

    with SessionLocal() as db:
        orphans = (
            db.query(Investigation)
            .filter(Investigation.status.notin_(TERMINAL_STATUSES))
            .all()
        )
        for inv in orphans:
            inv.status = "error"
            inv.finished_at = inv.finished_at or datetime.utcnow()
            inv.error = "process restarted; in-process run did not survive"
        count = len(orphans)
        if count:
            db.commit()
            logger.warning("reconciled %s orphaned investigation(s) to error", count)
        return count
