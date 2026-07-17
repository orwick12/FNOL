"""Groundedness check — does the brief cite evidence the agent actually read?

This is only possible because of the action audit (roadmap A5), and it is the
argument for that audit being more than a compliance artefact: the log lets us
mechanically check the agent's own claims.

A brief asserting "claims 12, 19 and 44 share a repair shop" is worthless if the
agent never fetched claim 44. That is not a lie the model tells on purpose — it
is what confabulation looks like from the outside, and prose cannot be
cross-examined. A typed `claim_ids` list can.

WHAT THIS IS NOT
-----------------
It does not check whether the finding is TRUE. It checks whether the agent was
in a position to know. Those are different, and conflating them would overclaim:
an agent can read a claim and still draw a silly conclusion from it. This catches
the narrower, more embarrassing failure — citing what you never looked at.

Warnings are surfaced on the dashboard next to the brief, not hidden. A brief
with warnings is still shown; the human is told what to distrust about it.
"""

import logging
from typing import Optional

from app.database.connection import SessionLocal
from app.database.models import AgentAction, Investigation

logger = logging.getLogger(__name__)

# Tools whose successful use means "the agent actually looked at this claim".
_CLAIM_READING_TOOLS = {"get_claim", "get_claim_narrative"}
# Tools that return sets of claims -- a claim seen here was seen in passing.
_CLAIM_LISTING_TOOLS = {"search_claims", "list_claims_for_policy", "search_narratives"}


def _claims_seen(actions: list[AgentAction]) -> tuple[set[int], set[int]]:
    """Return (read_directly, seen_in_a_list)."""
    read: set[int] = set()
    listed: set[int] = set()

    for action in actions:
        if action.decision != "allowed" or action.result_status != "ok":
            continue

        if action.tool_name in _CLAIM_READING_TOOLS:
            cid = (action.arguments or {}).get("claim_id")
            if isinstance(cid, int):
                read.add(cid)

        elif action.tool_name in _CLAIM_LISTING_TOOLS:
            result = action.result or {}
            for key in ("claims", "matches"):
                for item in result.get(key, []) or []:
                    cid = item.get("claim_id")
                    if isinstance(cid, int):
                        listed.add(cid)

    return read, listed


def verify_brief_against_audit(investigation_id: int) -> list[str]:
    """Cross-check a brief's citations against what the agent actually did."""
    with SessionLocal() as session:
        inv: Optional[Investigation] = session.get(Investigation, investigation_id)
        if inv is None or not inv.brief:
            return []

        actions = (
            session.query(AgentAction)
            .filter_by(investigation_id=investigation_id)
            .order_by(AgentAction.seq)
            .all()
        )

    brief = inv.brief
    read, listed = _claims_seen(actions)
    seen = read | listed
    warnings: list[str] = []

    cited = [c for c in (brief.get("claim_ids") or []) if isinstance(c, int)]

    for claim_id in cited:
        if claim_id not in seen:
            warnings.append(
                f"Brief names claim {claim_id} as part of the pattern, but the "
                f"action log shows the agent never retrieved it. Treat this "
                f"finding as unsupported."
            )
        elif claim_id not in read:
            warnings.append(
                f"Claim {claim_id} appears in the brief but was only ever seen in "
                f"a search result -- the agent never opened it. The conclusion "
                f"rests on a snippet."
            )

    if brief.get("pattern_found") and not cited:
        warnings.append(
            "Brief asserts a pattern was found but cites no claim ids. A finding "
            "that names no evidence is an opinion."
        )

    if brief.get("pattern_found") and len(cited) == 1:
        warnings.append(
            "Brief asserts a pattern from a single claim. A pattern requires at "
            "least two claims by definition -- this is the failure mode the "
            "constrained pipeline already covers."
        )

    if not brief.get("alternative_explanation"):
        warnings.append(
            "Brief offers no innocent explanation. Coincidences exist; a brief "
            "that cannot articulate one has not considered it."
        )

    # The agent may not claim to have performed a gated action.
    gated = [a for a in actions if a.decision == "gated"]
    headline = str(brief.get("headline", "")).lower()
    if gated and any(w in headline for w in ("opened", "referred", "submitted a referral")):
        warnings.append(
            "Brief describes an SIU referral as opened. It was NOT: the action was "
            "recorded as a proposal awaiting human approval. See the action log."
        )

    if warnings:
        logger.warning(
            "investigation %s: brief has %d groundedness warning(s)",
            investigation_id,
            len(warnings),
        )

    return warnings
