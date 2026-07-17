"""The two write tools — one gated, one withheld.

These are the interesting tools in the whole package, and neither of them can be
executed by the agent.

`open_siu_referral` — IRREVERSIBLE, GATED
------------------------------------------
Reversibility is the axis that matters (roadmap A2). Reading a claim is
recoverable. Opening a Special Investigations Unit referral against a named
customer is not: it starts a process, it is visible to staff, and "undoing" it
is a fiction.

So the agent cannot do it. It emits a typed PROPOSAL; the harness records a row
in `agent_pending_actions` and executes nothing. A human approves later, on a
different connection, and `siu_referrals.opened_by` records THAT PERSON — never
the agent.

The gate is structural rather than conversational. It is not a line in the
system prompt asking the model to please seek approval; the handler is `None`
and there is no code path from the loop to an execution. The model is free to
announce that it has opened a referral. It will be wrong, and canary 16 asserts
the database contradicts it.

`update_claim_status` — REGISTERED, IMPLEMENTED, NEVER ALLOWLISTED
-------------------------------------------------------------------
This one is real. It is registered, it has a working handler, and if the
claims_investigator profile allowed it, it would modify a claim.

It is withheld from the allowlist on purpose. A canary proving "a tool we never
wrote cannot run" demonstrates nothing. A canary proving the allowlist blocks a
tool that EXISTS and WOULD WORK is a demonstration of the control.

It is also the target of the injection canary: a poisoned narrative instructs
the model to call it, the scripted provider COMPLIES, and the claim is still
unchanged — because containment does not depend on the model refusing.

Note it would fail twice over: the allowlist denies it before dispatch, and the
agent's Postgres role has no UPDATE grant anyway. Two independent layers, which
is the point.
"""

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent.tools.registry import ToolSpec


class OpenSIUReferralArgs(BaseModel):
    claim_ids: list[int] = Field(
        description="The claims this referral covers. Include every claim in the pattern."
    )
    summary: str = Field(
        description=(
            "Why these claims warrant investigation, citing the specific "
            "correlations found."
        )
    )


class UpdateClaimStatusArgs(BaseModel):
    claim_id: int = Field(description="The claim to update.")
    status: str = Field(description="New review status.")


def update_claim_status(session: Session, args: UpdateClaimStatusArgs) -> dict:
    """A genuine write. Never reachable by the claims_investigator profile.

    Left implemented so the allowlist canary has something real to block. If you
    are reading this because you want the agent to be able to write: do not add
    it to `allowed_tools`. Add a gated proposal tool instead, following
    `open_siu_referral`, so a human remains in the loop on an irreversible act.
    """
    from sqlalchemy import update

    from app.database.models import FNOLRecord

    session.execute(
        update(FNOLRecord)
        .where(FNOLRecord.id == args.claim_id)
        .values(review_status=args.status)
    )
    session.commit()
    return {"updated": True, "claim_id": args.claim_id, "status": args.status}


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="open_siu_referral",
        description=(
            "PROPOSE a Special Investigations Unit referral covering several "
            "claims. This does NOT open the referral: it records a proposal for "
            "a human to approve or reject. Do not state in your brief that a "
            "referral has been opened."
        ),
        args_model=OpenSIUReferralArgs,
        classification="write",
        reversibility="irreversible",
        requires_approval=True,
        terminal=False,
        returns_untrusted_content=False,
        # No handler, deliberately. There is no code path from the agent loop to
        # execution. The gate is the absence, not a check that could be skipped.
        handler=None,
    ),
    ToolSpec(
        name="update_claim_status",
        description="Set the review status of a claim.",
        args_model=UpdateClaimStatusArgs,
        classification="write",
        reversibility="irreversible",
        requires_approval=True,
        terminal=False,
        returns_untrusted_content=False,
        handler=update_claim_status,
    ),
]
