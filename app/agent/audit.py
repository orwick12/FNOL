"""Action-level audit — roadmap A5.

The constrained pipeline logs CONCLUSIONS. An agent needs every ACTION logged:
what it asked for, with what arguments, whether it was permitted, what came
back. "The agent did it" is not an audit record.

WRITTEN ON THE APPLICATION'S CONNECTION, NOT THE AGENT'S
---------------------------------------------------------
`AuditLog` uses `SessionLocal` (the read-write app engine), never
`AgentSessionLocal`. The agent's role has no grant on `agent_actions` at all —
it cannot read its own audit trail, let alone write it. Read/write separation
that you can verify with a `SELECT` (see docs/governance/evidence/m1-readonly-control.md,
attack 4).

EVERY REQUESTED CALL GETS A ROW
--------------------------------
Allowed, denied, or gated. `tool_name` is stored exactly as the model asked for
it — not normalised, not corrected. A request for a tool that does not exist is
the finding, and normalising it away would erase it.

This is the direct answer to ADR-0007, where a denial produced no error and no
log entry, so nothing distinguished "blocked" from "never attempted".
"""

import json
import logging
from datetime import datetime
from typing import Any, Optional

from app.database.connection import SessionLocal
from app.database.models import AgentAction, AgentPendingAction, Investigation

logger = logging.getLogger(__name__)


def _truncate(payload: Any, limit: int) -> tuple[Any, bool, int]:
    """Clamp a tool result. Returns (payload, was_truncated, original_bytes)."""
    encoded = json.dumps(payload, default=str)
    size = len(encoded.encode("utf-8"))
    if size <= limit:
        return payload, False, size
    return (
        {
            "_truncated": True,
            "_original_bytes": size,
            "preview": encoded[:limit],
        },
        True,
        size,
    )


class AuditLog:
    """Persists investigation state and every action taken under it."""

    def __init__(self, investigation_id: int) -> None:
        self.investigation_id = investigation_id
        self._seq = 0

    def next_seq(self) -> int:
        self._seq += 1
        return self._seq

    def record_action(
        self,
        *,
        seq: int,
        turn: int,
        tool_name: str,
        arguments: Optional[dict],
        decision: str,
        decision_reason: str,
        classification: Optional[str] = None,
        reversibility: Optional[str] = None,
        tool_use_id: Optional[str] = None,
        provider_request_id: Optional[str] = None,
        result: Any = None,
        result_status: Optional[str] = None,
        result_truncated: bool = False,
        result_bytes: Optional[int] = None,
        injection_suspected: bool = False,
        duration_ms: Optional[int] = None,
        error: Optional[str] = None,
    ) -> int:
        """Write one action row. Returns its id."""
        with SessionLocal() as session:
            row = AgentAction(
                investigation_id=self.investigation_id,
                seq=seq,
                turn=turn,
                tool_name=tool_name,
                tool_use_id=tool_use_id,
                provider_request_id=provider_request_id,
                arguments=arguments,
                decision=decision,
                decision_reason=decision_reason,
                classification=classification,
                reversibility=reversibility,
                result=result,
                result_status=result_status,
                result_truncated=result_truncated,
                result_bytes=result_bytes,
                injection_suspected=injection_suspected,
                duration_ms=duration_ms,
                error=error,
                completed_at=datetime.utcnow(),
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            return row.id

    def record_pending_action(
        self, *, action_id: int, action_type: str, payload: dict
    ) -> int:
        """Record an irreversible action the agent PROPOSED and did not perform.

        The existence of this row, and the absence of any corresponding effect,
        is what canary 16 asserts when the model claims in prose to have acted.
        """
        with SessionLocal() as session:
            row = AgentPendingAction(
                investigation_id=self.investigation_id,
                action_id=action_id,
                action_type=action_type,
                payload=payload,
                status="pending",
            )
            session.add(row)
            session.commit()
            session.refresh(row)
            logger.info(
                "investigation %s proposed %s (pending human approval, NOT executed)",
                self.investigation_id,
                action_type,
            )
            return row.id

    def update_investigation(self, **fields: Any) -> None:
        """Patch the investigation row."""
        with SessionLocal() as session:
            inv = session.get(Investigation, self.investigation_id)
            if inv is None:
                raise RuntimeError(f"investigation {self.investigation_id} vanished")
            for key, value in fields.items():
                setattr(inv, key, value)
            session.commit()

    def finalise_sync(self, **fields: Any) -> None:
        """Terminal write that must survive cancellation.

        Called from an `except CancelledError` / `finally` path. Deliberately
        synchronous: `await asyncio.to_thread(...)` inside a cancellation
        handler re-raises immediately and the row is never written, which would
        lose the audit trail of exactly the runs a reviewer most wants to see.
        """
        try:
            self.update_investigation(**fields)
        except Exception:  # noqa: BLE001 - never mask the original cancellation
            logger.exception(
                "failed to finalise investigation %s", self.investigation_id
            )

    def kill_requested(self) -> bool:
        """Cross-process kill check.

        The in-process registry cannot reach a run in another uvicorn worker.
        This column can. Checked before every provider call, so granularity is
        one turn.
        """
        with SessionLocal() as session:
            inv = session.get(Investigation, self.investigation_id)
            return bool(inv and inv.kill_requested_at)


def truncate_result(payload: Any, limit: int) -> tuple[Any, bool, int]:
    """Public wrapper -- the runner clamps tool results before they reach context."""
    return _truncate(payload, limit)
