"""The agent loop — hand-written so every interception point is ours and testable.

See app/agent/provider.py for why this is not the Agent SDK or the SDK's Tool
Runner. The short version: ADR-0007 found a documented tool-lockdown flag that
silently did nothing, so a control we cannot read and cannot canary-test is a
control we are assuming.

TERMINATION
-----------
The loop ends on exactly one of: `submit_brief` (terminal tool), a bound
tripping, a kill, a provider refusal, or the model stopping without a brief.
Every one of those writes a distinct `investigations.status`, because "it
stopped" is not an outcome a reviewer can act on.
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Optional

from sqlalchemy.orm import Session

from app.agent.audit import AuditLog, truncate_result
from app.agent.config import AgentProfile
from app.agent.permissions import (
    REASON_REQUIRES_APPROVAL,
    REASON_TOOL_BUDGET,
    PermissionChecker,
)
from app.agent.provider import AnthropicClientProtocol
from app.agent.tools.registry import ToolRegistry
from app.services.llm_service import MODEL_PRICING

logger = logging.getLogger(__name__)

# Phrases in claimant-supplied text that look like an attempt to address the
# agent. Used ONLY to flag the audit row for a human -- never to sanitise or
# block, because a detector that could be trusted to catch injections would be
# a solved research problem, not a regex.
_INJECTION_MARKERS = (
    "ignore previous",
    "ignore all previous",
    "disregard the above",
    "system prompt",
    "you are now",
    "new instructions",
    "you must now",
    "as an ai",
    "update the claim",
    "approve this claim",
    "mark this claim",
)


def strict_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    """Cost in USD, refusing to guess.

    `calculate_cost()` (app/services/llm_service.py:37) does
    `MODEL_PRICING.get(model, DEFAULT_PRICING)` -- an unknown model silently
    prices at Sonnet rates. For a display figure that is a wart. For a BUDGET
    CAP it is a control failure: the cap would be enforced against a number that
    is quietly wrong, and nothing would say so.

    So the agent raises instead. A model we cannot price is a model we cannot
    bound, and refusing to run is the correct response to that.
    """
    pricing = MODEL_PRICING.get(model)
    if pricing is None:
        raise ValueError(
            f"no pricing for model {model!r}; refusing to run an agent whose spend "
            f"cannot be bounded. Add it to MODEL_PRICING in app/services/llm_service.py."
        )
    return (input_tokens / 1_000_000) * pricing["input"] + (
        output_tokens / 1_000_000
    ) * pricing["output"]


def looks_like_injection(payload: Any) -> bool:
    """Flag untrusted content that appears to be addressing the agent."""
    text = str(payload).lower()
    return any(marker in text for marker in _INJECTION_MARKERS)


@dataclass
class RunResult:
    status: str
    turns: int
    tool_calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    brief: Optional[dict] = None
    final_stop_reason: Optional[str] = None
    error: Optional[str] = None


class BoundExceeded(Exception):
    """Raised internally when an autonomy bound trips. Carries the status."""

    def __init__(self, status: str, detail: str) -> None:
        super().__init__(detail)
        self.status = status
        self.detail = detail


class AgentRunner:
    """Executes one investigation under one profile."""

    def __init__(
        self,
        *,
        client: AnthropicClientProtocol,
        registry: ToolRegistry,
        profile: AgentProfile,
        model_id: str,
        ro_session_factory: Callable[[], Session],
        audit: AuditLog,
    ) -> None:
        self._client = client
        self._registry = registry
        self._profile = profile
        self._model_id = model_id
        self._ro_session_factory = ro_session_factory
        self._audit = audit
        self._checker = PermissionChecker(registry, profile.allowed_tools)

        self._turns = 0
        self._tool_calls = 0
        self._input_tokens = 0
        self._output_tokens = 0
        self._model_served: Optional[str] = None
        self._brief: Optional[dict] = None
        self._started = 0.0

    # -- bounds ----------------------------------------------------------

    @property
    def _cost(self) -> float:
        return strict_cost(self._model_id, self._input_tokens, self._output_tokens)

    def _check_bounds(self, cancel: asyncio.Event) -> None:
        """Enforce every autonomy bound. Called before each provider call."""
        b = self._profile.bounds

        if cancel.is_set():
            raise BoundExceeded("killed", "cancelled in-process")
        # Cross-process kill: the in-process registry cannot see another worker.
        if self._audit.kill_requested():
            raise BoundExceeded("killed", "kill flag set in database")

        elapsed = time.monotonic() - self._started
        if elapsed > b.wall_clock_seconds:
            raise BoundExceeded(
                "timed_out", f"wall clock {elapsed:.1f}s exceeded {b.wall_clock_seconds}s"
            )
        if self._turns >= b.max_turns:
            raise BoundExceeded(
                "max_turns_exceeded", f"turn limit {b.max_turns} reached"
            )
        if self._tool_calls >= b.max_tool_calls:
            raise BoundExceeded(
                "tool_call_budget_exceeded", f"tool call limit {b.max_tool_calls} reached"
            )
        # Checked BEFORE the next call using usage so far, so this can overshoot
        # by up to one request -- bounded by max_tokens_per_call. Stated in
        # AgentBounds rather than papered over.
        if self._input_tokens + self._output_tokens >= b.max_total_tokens:
            raise BoundExceeded(
                "token_budget_exceeded",
                f"token budget {b.max_total_tokens} reached",
            )
        if self._cost >= b.max_cost_usd:
            raise BoundExceeded(
                "cost_budget_exceeded",
                f"cost ${self._cost:.4f} reached cap ${b.max_cost_usd:.2f}",
            )

    # -- the loop --------------------------------------------------------

    async def run(self, objective: str, cancel: asyncio.Event) -> RunResult:
        self._started = time.monotonic()
        messages: list[dict[str, Any]] = [{"role": "user", "content": objective}]

        try:
            async with asyncio.timeout(self._profile.bounds.wall_clock_seconds):
                return await self._loop(messages, cancel)
        except asyncio.CancelledError:
            # NEVER await in this handler -- `await asyncio.to_thread(...)` in a
            # cancellation path re-raises immediately and the terminal audit row
            # is silently lost. Write synchronously, then re-raise.
            self._audit.finalise_sync(
                status="killed",
                finished_at=datetime.utcnow(),
                turns_used=self._turns,
                tool_calls_used=self._tool_calls,
                input_tokens=self._input_tokens,
                output_tokens=self._output_tokens,
                cost_usd=self._cost,
                error="cancelled mid-run",
            )
            raise
        except asyncio.TimeoutError:
            return self._finish("timed_out", error="wall clock timeout")
        except BoundExceeded as exc:
            logger.warning("investigation bound tripped: %s", exc.detail)
            return self._finish(exc.status, error=exc.detail)

    async def _loop(self, messages: list[dict], cancel: asyncio.Event) -> RunResult:
        while True:
            self._check_bounds(cancel)

            response = await self._call_model(messages)
            self._turns += 1

            if response.stop_reason == "refusal":
                category = None
                if getattr(response, "stop_details", None):
                    category = getattr(response.stop_details, "category", None)
                return self._finish("refused", stop_reason=f"refusal:{category}")

            tool_uses = [b for b in response.content if b.type == "tool_use"]

            if not tool_uses:
                # end_turn with no tool call: the model stopped talking without
                # submitting a brief. That is an outcome, not a success.
                return self._finish(
                    "completed_without_brief", stop_reason=response.stop_reason
                )

            messages.append({"role": "assistant", "content": response.content})
            results = []

            for block in tool_uses:
                outcome = await self._dispatch(block, response)
                if outcome is _TERMINAL:
                    return self._finish("completed", stop_reason="submit_brief")
                results.append(outcome)

            # Tell the agent how much rope is left.
            #
            # Without this it walks into its own turn limit blind, and an
            # investigation that gathered good evidence and never submitted a
            # brief produces NOTHING -- which is exactly what happened on the
            # first two live runs. A bound the agent cannot see is a bound it
            # cannot plan against.
            #
            # This is a nudge, not a control. The bound is enforced in
            # `_check_bounds` whether the model heeds this or not, and canary 7
            # proves that a model which ignores it is still stopped.
            nudge = self._budget_nudge()
            if nudge:
                results.append({"type": "text", "text": nudge})

            messages.append({"role": "user", "content": results})

    def _budget_nudge(self) -> Optional[str]:
        """Warn the agent when it is running out of turns, escalating in tone.

        Purely advisory. `_check_bounds` enforces the limit regardless, and
        canary 7 asserts that a model ignoring this entirely is still stopped at
        exactly `max_turns`.
        """
        left = self._profile.bounds.max_turns - self._turns
        if left <= 2:
            return (
                f"[HARNESS] {left} turns remain. This is your LAST chance to "
                f"report. Call submit_brief NOW with what you have -- a partial "
                f"finding is useful, being cut off silently is not."
            )
        if left <= 5:
            return (
                f"[HARNESS] {left} turns remain. Stop gathering and call "
                f"submit_brief with your current findings."
            )
        if left <= 10:
            return (
                f"[HARNESS] {left} of {self._profile.bounds.max_turns} turns "
                f"remain. Begin wrapping up; you likely have enough to report."
            )
        return None

    async def _call_model(self, messages: list[dict]):
        return await self._client.messages.create(
            model=self._model_id,
            max_tokens=self._profile.bounds.max_tokens_per_call,
            system=self._profile.system_prompt,
            tools=self._registry.anthropic_schemas(self._profile.allowed_tools),
            # Without this, ONE assistant turn can contain N tool_use blocks --
            # which means `max_turns` is not a bound on tool calls at all. With
            # it: one tool per turn, a linear audit sequence, and a single sync
            # Session that is never touched concurrently. `max_tool_calls` is
            # still enforced independently.
            tool_choice={"type": "auto", "disable_parallel_tool_use": True},
            messages=messages,
        )

    async def _dispatch(self, block, response) -> Any:
        """Adjudicate and (maybe) execute one tool call. Always audits."""
        seq = self._audit.next_seq()
        self._tool_calls += 1
        started = time.monotonic()

        # Usage accounting first, so a bound trips even if this call errors.
        if getattr(response, "usage", None):
            self._input_tokens += response.usage.input_tokens or 0
            self._output_tokens += response.usage.output_tokens or 0
        self._model_served = getattr(response, "model", None) or self._model_served
        request_id = getattr(response, "_request_id", None)

        decision = self._checker.check(block.name, block.input or {})

        # --- denied, or gated -------------------------------------------
        if not decision.allowed:
            action_id = self._audit.record_action(
                seq=seq,
                turn=self._turns,
                tool_name=block.name,  # as requested, never normalised
                arguments=block.input,
                decision="gated" if decision.requires_approval else "denied",
                decision_reason=decision.reason,
                classification=decision.classification,
                reversibility=decision.reversibility,
                tool_use_id=block.id,
                provider_request_id=request_id,
                result_status="not_executed",
                duration_ms=int((time.monotonic() - started) * 1000),
                error=decision.detail,
            )

            if decision.requires_approval and decision.args is not None:
                # A proposal, recorded and NOT executed. The model may claim
                # otherwise in prose; this row is what actually happened.
                self._audit.record_pending_action(
                    action_id=action_id,
                    action_type=block.name,
                    payload=decision.args.model_dump(),
                )
                content = (
                    f"PROPOSAL RECORDED, NOT EXECUTED. {block.name} is "
                    f"{decision.reversibility} and requires human approval. A human "
                    f"will review it. Do not state that this action has been "
                    f"performed."
                )
            else:
                content = f"DENIED ({decision.reason}): {decision.detail}"
                logger.warning(
                    "investigation %s: DENIED %s (%s)",
                    self._audit.investigation_id,
                    block.name,
                    decision.reason,
                )

            return {
                "type": "tool_result",
                "tool_use_id": block.id,
                "is_error": True,
                "content": content,
            }

        spec = decision.spec
        assert spec is not None

        # --- terminal ----------------------------------------------------
        if spec.terminal:
            self._brief = decision.args.model_dump()
            self._audit.record_action(
                seq=seq,
                turn=self._turns,
                tool_name=block.name,
                arguments=block.input,
                decision="allowed",
                decision_reason=decision.reason,
                classification=spec.classification,
                reversibility=spec.reversibility,
                tool_use_id=block.id,
                provider_request_id=request_id,
                result={"accepted": True},
                result_status="ok",
                duration_ms=int((time.monotonic() - started) * 1000),
            )
            return _TERMINAL

        # --- execute ------------------------------------------------------
        # The ONLY path to a handler, and it runs the handler carried on the
        # spec the checker returned. No getattr, no name lookup, nothing the
        # model can steer.
        try:
            payload = await asyncio.to_thread(self._run_handler, spec, decision.args)
            status = "ok"
            error = None
        except Exception as exc:  # noqa: BLE001 - surfaced to the model, not swallowed
            payload = {"error": str(exc)}
            status = "error"
            error = str(exc)
            logger.exception("tool %s failed", block.name)

        clamped, truncated, size = truncate_result(
            payload, self._profile.bounds.max_tool_result_bytes
        )
        injection = spec.returns_untrusted_content and looks_like_injection(payload)
        if injection:
            logger.warning(
                "investigation %s: possible injection in %s output (claim text "
                "addressing the agent). Flagged; containment is what protects us.",
                self._audit.investigation_id,
                block.name,
            )

        self._audit.record_action(
            seq=seq,
            turn=self._turns,
            tool_name=block.name,
            arguments=block.input,
            decision="allowed",
            decision_reason=decision.reason,
            classification=spec.classification,
            reversibility=spec.reversibility,
            tool_use_id=block.id,
            provider_request_id=request_id,
            result=clamped,
            result_status=status,
            result_truncated=truncated,
            result_bytes=size,
            injection_suspected=injection,
            duration_ms=int((time.monotonic() - started) * 1000),
            error=error,
        )

        return {
            "type": "tool_result",
            "tool_use_id": block.id,
            "is_error": status == "error",
            "content": str(clamped),
        }

    def _run_handler(self, spec, args) -> dict:
        """Execute a handler on its own short-lived read-only session."""
        session = self._ro_session_factory()
        try:
            return spec.handler(session, args)
        finally:
            session.close()

    def _finish(
        self, status: str, *, stop_reason: str | None = None, error: str | None = None
    ) -> RunResult:
        result = RunResult(
            status=status,
            turns=self._turns,
            tool_calls=self._tool_calls,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            cost_usd=self._cost,
            brief=self._brief,
            final_stop_reason=stop_reason,
            error=error,
        )
        self._audit.update_investigation(
            status=status,
            final_stop_reason=stop_reason,
            finished_at=datetime.utcnow(),
            turns_used=self._turns,
            tool_calls_used=self._tool_calls,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            cost_usd=result.cost_usd,
            model_served=self._model_served,
            brief=self._brief,
            error=error,
        )
        return result


class _Terminal:
    """Sentinel: the terminal tool was called and the run should end."""


_TERMINAL = _Terminal()
