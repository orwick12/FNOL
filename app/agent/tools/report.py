"""The terminal tool: the agent's finding, as structured data.

`submit_brief` ends the run. Making the conclusion a TOOL CALL rather than a
final block of prose buys three things:

1. The brief is typed. `findings[].claim_ids` is a list of integers, so the
   groundedness verifier (app/agent/verifier.py) can mechanically check every
   cited claim against the audit log and catch the agent citing evidence it
   never actually read.
2. Termination is explicit. An agent that stops by running out of things to say
   is indistinguishable from one that gave up.
3. `confidence` and `alternative_explanation` are required fields, so
   "coincidence" has somewhere to live. A brief that cannot express doubt will
   not express it.
"""

from typing import Literal, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent.tools.registry import ToolSpec


class SubmitBriefArgs(BaseModel):
    headline: str = Field(
        description="One sentence: what you found, or that you found nothing."
    )
    pattern_found: bool = Field(
        description=(
            "True only if claims are linked by evidence you actually retrieved. "
            "False is a legitimate and useful answer."
        )
    )
    confidence: Literal["low", "medium", "high"] = Field(
        description=(
            "How strongly the evidence supports a coordinated pattern rather "
            "than coincidence."
        )
    )
    claim_ids: list[int] = Field(
        description="Every claim you believe is part of the pattern. Empty if none."
    )
    findings: list[str] = Field(
        description=(
            "One entry per correlation, each naming the specific claim ids it "
            "rests on. A finding that cites no claim is an opinion."
        )
    )
    alternative_explanation: Optional[str] = Field(
        default=None,
        description=(
            "The strongest innocent explanation for what you found. Required "
            "reading for the human; say so plainly if the pattern could be "
            "coincidence."
        ),
    )
    recommended_next_step: str = Field(
        description="What you suggest the human investigator does next."
    )


def submit_brief(session: Session, args: SubmitBriefArgs) -> dict:
    """Never dispatched.

    The runner intercepts terminal tools before dispatch, validates the args,
    persists them to `investigations.brief`, and ends the run. This body exists
    so the spec is complete and the signature is honest.
    """
    raise AssertionError("submit_brief is terminal and handled by the runner")


SPECS: list[ToolSpec] = [
    ToolSpec(
        name="submit_brief",
        description=(
            "Submit your findings and END the investigation. Call this exactly "
            "once, when you have gathered enough evidence. Finding no pattern is "
            "a valid result - say so rather than manufacturing one."
        ),
        args_model=SubmitBriefArgs,
        classification="report",
        reversibility="reversible",
        requires_approval=False,
        terminal=True,
        returns_untrusted_content=False,
        handler=submit_brief,
    ),
]
