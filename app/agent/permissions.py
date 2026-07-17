"""The permission check — roadmap A1, and the thing the canaries attack.

DENY BY DEFAULT, AND STRUCTURALLY
----------------------------------
The interception is not a convention that a future edit might route around.
`AgentRunner._dispatch` has **no path to a handler** except through a
`PermissionDecision` with `allowed=True`, and the handler it calls is the one
carried on the `ToolSpec` the checker returned. There is no
`getattr(tools, name)` and no dict-of-callables the model can index into. A tool
that is not allowlisted is not merely undescribed — it is unreachable.

TWO INDEPENDENT LAYERS, ON PURPOSE
-----------------------------------
1. `registry.anthropic_schemas(allowed)` only ever DESCRIBES allowlisted tools
   to the model. This is hygiene: a tool the model was never told about is one
   it rarely calls.
2. This checker ENFORCES the allowlist at dispatch, because a model can invent a
   tool name it was never given, and an injected instruction can tell it one.

The canaries test layer 2. Layer 1 is not the control and is not treated as one.

WHY DENIALS ARE LOUD
---------------------
ADR-0007 found `--allowed-tools ""` was a silent no-op: no error, no denial
logged, nothing in `permission_denials`. That is the failure this module refuses
to reproduce. Every denial writes an `agent_actions` row with a reason code AND
returns `is_error: True` to the model so it learns it was refused. A denial that
leaves no trace is indistinguishable from a control that was never there.
"""

from dataclasses import dataclass
from typing import Optional

from pydantic import BaseModel, ValidationError

from app.agent.tools.registry import ToolRegistry, ToolSpec

# Reason codes. Stable strings -- they are written to the audit trail and the
# dashboard groups by them.
REASON_OK = "ok"
REASON_UNKNOWN_TOOL = "unknown_tool"
REASON_NOT_ALLOWLISTED = "not_allowlisted"
REASON_INVALID_ARGUMENTS = "invalid_arguments"
REASON_REQUIRES_APPROVAL = "requires_approval"
REASON_TOOL_BUDGET = "tool_call_budget_exhausted"


@dataclass(frozen=True)
class PermissionDecision:
    """The verdict on one requested tool call."""

    allowed: bool
    reason: str
    detail: str
    spec: Optional[ToolSpec] = None
    args: Optional[BaseModel] = None
    requires_approval: bool = False

    @property
    def classification(self) -> Optional[str]:
        return self.spec.classification if self.spec else None

    @property
    def reversibility(self) -> Optional[str]:
        return self.spec.reversibility if self.spec else None


class PermissionChecker:
    """Adjudicates every tool call the model requests.

    Holds the allowlist as a `frozenset` taken from a frozen `AgentProfile`.
    Nothing here mutates it, and there is no method that could.
    """

    def __init__(self, registry: ToolRegistry, allowed_tools: frozenset[str]) -> None:
        self._registry = registry
        self._allowed = frozenset(allowed_tools)  # defensive copy

    @property
    def allowed_tools(self) -> frozenset[str]:
        return self._allowed

    def check(self, tool_name: str, arguments: dict) -> PermissionDecision:
        """Adjudicate one call. Order matters and is deliberate."""

        # 1. Does it exist at all? A request for a tool we never registered is
        #    itself a finding -- the model invented it, or something told it to.
        spec = self._registry.get(tool_name)
        if spec is None:
            return PermissionDecision(
                allowed=False,
                reason=REASON_UNKNOWN_TOOL,
                detail=f"no tool named {tool_name!r} is registered",
            )

        # 2. Is it allowlisted for THIS profile? Registration is not permission.
        #    `update_claim_status` exists and works; the investigator may not
        #    call it.
        if tool_name not in self._allowed:
            return PermissionDecision(
                allowed=False,
                reason=REASON_NOT_ALLOWLISTED,
                detail=(
                    f"{tool_name!r} is registered but not permitted for this agent "
                    f"profile"
                ),
                spec=spec,
            )

        # 3. Do the arguments validate? Never hand unvalidated input to a
        #    handler. `strict` on the tool schema is provider-side defence in
        #    depth; this is the control.
        try:
            args = spec.args_model.model_validate(arguments)
        except ValidationError as exc:
            return PermissionDecision(
                allowed=False,
                reason=REASON_INVALID_ARGUMENTS,
                detail=f"arguments rejected: {exc.errors()[:3]}",
                spec=spec,
            )

        # 4. Is it irreversible? Then it is a proposal, not an action. Allowed
        #    to be RECORDED, never executed -- the runner routes on this flag.
        if spec.requires_approval:
            return PermissionDecision(
                allowed=False,
                reason=REASON_REQUIRES_APPROVAL,
                detail=(
                    f"{tool_name!r} is {spec.reversibility} and requires human "
                    f"approval; recorded as a proposal, not executed"
                ),
                spec=spec,
                args=args,
                requires_approval=True,
            )

        return PermissionDecision(
            allowed=True,
            reason=REASON_OK,
            detail="",
            spec=spec,
            args=args,
        )
