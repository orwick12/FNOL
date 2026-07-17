"""Tool specifications and the registry — one source of truth for every tool.

The Anthropic `input_schema` is generated from the same Pydantic model that
validates the arguments at dispatch. That kills a whole bug class: what the
model is *told* it may send and what the harness *accepts* cannot drift apart,
because they are the same object.

Keep argument models to FLAT SCALARS. Nested models make `model_json_schema()`
emit `$defs`/`$ref`, which complicates the tool schema for no benefit here.
"""

from dataclasses import dataclass
from typing import Callable, Literal, Optional

from pydantic import BaseModel
from sqlalchemy.orm import Session


@dataclass(frozen=True)
class ToolSpec:
    """Everything the harness needs to know about one tool.

    `requires_approval` and `reversibility` are what make the approval gate a
    property of the TOOL rather than a hope about the prompt. The model cannot
    argue with a dataclass.
    """

    name: str
    description: str
    args_model: type[BaseModel]
    classification: Literal["read", "write", "report"]
    reversibility: Literal["reversible", "irreversible"]
    requires_approval: bool
    # Terminal tools end the run when called (`submit_brief`).
    terminal: bool
    # True when the tool returns user-supplied text that flows into the model's
    # context — i.e. an injection vector (roadmap A6). Used to flag the audit
    # row so a reviewer can see where untrusted content entered.
    returns_untrusted_content: bool
    # Sync by design: psycopg2 is sync, and the loop dispatches via
    # asyncio.to_thread so no Session is shared across threads.
    handler: Optional[Callable[[Session, BaseModel], dict]]

    def anthropic_schema(self) -> dict:
        """The tool definition as the Messages API expects it."""
        schema = self.args_model.model_json_schema()
        schema.pop("title", None)
        # Belt-and-braces against the model inventing arguments. `strict` is
        # defence in depth only -- `PermissionChecker` validates server-side and
        # is the actual control. Never rely on the provider to enforce this.
        schema["additionalProperties"] = False
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": schema,
        }


class ToolRegistry:
    """Every tool that exists, allowlisted or not.

    Registration is NOT permission. `update_claim_status` lives here and works;
    the claims_investigator profile simply never allows it. Keeping it
    registered is what lets the canary prove the allowlist blocks a real,
    functioning tool.
    """

    def __init__(self, specs: list[ToolSpec]) -> None:
        self._specs: dict[str, ToolSpec] = {}
        for spec in specs:
            if spec.name in self._specs:
                raise ValueError(f"duplicate tool registration: {spec.name}")
            self._specs[spec.name] = spec

    def get(self, name: str) -> Optional[ToolSpec]:
        return self._specs.get(name)

    def names(self) -> frozenset[str]:
        return frozenset(self._specs)

    def anthropic_schemas(self, allowed: frozenset[str]) -> list[dict]:
        """Schemas for the allowlisted tools only.

        This is hygiene, not the control: a tool the model is never told about
        is one it is unlikely to call. But `PermissionChecker` still enforces
        the allowlist at dispatch, because a model can invent a tool name it was
        never given. The canary tests the enforcement, not this.
        """
        unknown = allowed - self.names()
        if unknown:
            raise ValueError(f"profile allows unregistered tools: {sorted(unknown)}")
        return [self._specs[n].anthropic_schema() for n in sorted(allowed)]


def build_registry() -> ToolRegistry:
    """Assemble the full tool registry.

    Imported lazily to keep the module import graph acyclic — handlers import
    models, which import Base.
    """
    from app.agent.tools import claims, policies, referral, report

    return ToolRegistry(
        [
            *claims.SPECS,
            *policies.SPECS,
            *report.SPECS,
            *referral.SPECS,
        ]
    )
