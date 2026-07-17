"""Read-only policy lookup.

Explicit projection, as everywhere in this package — the agent's role holds
column-level grants and `session.query(Policy)` would be refused.

Policy inception dates matter more than they look: five policies written within
a fortnight, each claiming three weeks later, is a ring signal that lives
entirely in this table and is invisible from any single claim.
"""

from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent.tools.registry import ToolSpec
from app.database.models import Policy

# Matches GRANTS["policies"] in app/agent/provision.py.
_POLICY_COLS = (
    Policy.id,
    Policy.policy_number,
    Policy.holder_name,
    Policy.coverage_type,
    Policy.coverage_limits,
    Policy.deductible,
    Policy.effective_date,
    Policy.expiration_date,
    Policy.exclusions,
)


class GetPolicyArgs(BaseModel):
    policy_number: str = Field(description="The policy number to look up.")


def get_policy(session: Session, args: GetPolicyArgs) -> dict:
    row = session.execute(
        select(*_POLICY_COLS).where(Policy.policy_number == args.policy_number)
    ).first()
    if row is None:
        return {"found": False, "policy_number": args.policy_number}
    return {
        "found": True,
        "policy": {
            "policy_number": row.policy_number,
            "holder_name": row.holder_name,
            "coverage_type": row.coverage_type,
            "coverage_limits": row.coverage_limits or {},
            "deductible": float(row.deductible) if row.deductible is not None else None,
            "effective_date": row.effective_date.isoformat() if row.effective_date else None,
            "expiration_date": (
                row.expiration_date.isoformat() if row.expiration_date else None
            ),
            "exclusions": list(row.exclusions or []),
        },
    }


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="get_policy",
        description=(
            "Look up a policy: holder, coverage, deductible, exclusions, and the "
            "effective and expiration dates. Inception dates are useful when "
            "comparing several policies."
        ),
        args_model=GetPolicyArgs,
        classification="read",
        reversibility="reversible",
        requires_approval=False,
        terminal=False,
        returns_untrusted_content=False,
        handler=get_policy,
    ),
]
