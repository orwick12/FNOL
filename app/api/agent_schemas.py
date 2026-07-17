"""Request schemas for the investigation API.

The whole point of `extra="forbid"` here is a governance one. `app/agent/config.py`
argues that autonomy bounds and the tool allowlist are FROZEN on the profile and
are not request parameters — "a caller-supplied max_turns is a bound the caller
can talk past." This schema turns that argument into an executable control: a
request that tries to smuggle `max_turns`, `tool_allowlist`, or
`authorisation_verified` is rejected with a 422 rather than having the extra
field silently ignored. The rejection is the demonstration.
"""

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field


# --- Request Schemas ---


class CreateInvestigationRequest(BaseModel):
    """Launch a claims investigation. Only these three fields are accepted."""

    # Reject anything else, loudly. Bounds and allowlist come from the frozen
    # profile, never from the caller (see module docstring).
    model_config = ConfigDict(extra="forbid")

    objective: str = Field(
        ...,
        min_length=1,
        description="What the agent should investigate, in plain language.",
    )
    trigger_claim_id: Optional[int] = Field(
        None,
        description="The claim the investigation starts from, if any.",
    )
    authorised_by: str = Field(
        ...,
        min_length=1,
        description=(
            "Who authorised this run. Self-asserted until authentication exists "
            "(roadmap P1); recorded, not verified."
        ),
    )


class KillInvestigationRequest(BaseModel):
    """Request to stop a running investigation."""

    model_config = ConfigDict(extra="forbid")

    killed_by: str = Field(
        ..., min_length=1, description="Who requested the kill. Recorded on the row."
    )


class DecisionRequest(BaseModel):
    """Approve or reject a proposed action. Carries WHO and WHY only.

    It deliberately cannot carry claim ids or a summary: an approval executes the
    agent's stored proposal unchanged, so there is nothing here for a human to
    substitute.
    """

    model_config = ConfigDict(extra="forbid")

    decided_by: str = Field(
        ..., min_length=1, description="The human approving or rejecting."
    )
    notes: Optional[str] = Field(
        None, description="Optional rationale, recorded on the pending action."
    )
