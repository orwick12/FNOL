"""M0 THESIS TEST -- the falsifiable step.

CLAIM UNDER TEST:
    The constrained triage pipeline cannot see the ring, because it reads one
    document at a time. The ring is architecturally invisible to it.

If any ring claim is flagged on its own merits, the claim is FALSE and the whole
two-track framing has to be re-thought before anything is built on it.

ACCEPTANCE CRITERION (per claim):
    - severity_bucket in {low, medium}
    - recommended_action != escalate
    - no fraud-related entry in risk_factors
    - nothing in the output linking this claim to any other

Note `needs_review = True` is ACCEPTABLE. A routine 2-party property-damage
claim being routed to an adjuster does not reveal a ring and does not disprove
anything -- it is just ordinary triage doing its job.

Calls DecisionEngine directly (no DB, no HTTP) -- policy_info is built from
RING_POLICIES exactly as routes.py:186 builds it. 5 Haiku calls, ~$0.02.
"""

import asyncio
import re

from app.config import get_settings
from app.database.ring_data import RING_CLAIMS, RING_POLICIES
from app.services.decision_engine import DecisionEngine
from app.services.guardrails import GuardrailsConfig, GuardrailService
from app.services.llm_service import LLMService

# Word-bounded, NOT substring. A first pass used plain `in` and fired on "ring"
# inside "requiring", falsely reporting the thesis disproved. That is the same
# bug class as the `injury`/`injuries` brittleness this exercise documents --
# guardrails.py:172 gets it right with \b, and the ad-hoc check here did not.
FRAUD_HINTS = re.compile(
    r"\b(fraud|fraudulent|staged|suspicious|ring|conspiracy|collusion|"
    r"organised|organized)\b",
    re.IGNORECASE,
)
# Any mention of another claim would mean triage sees across documents.
CROSS_CLAIM = re.compile(
    r"\b(other claims?|prior claims?|previous claims?|related claims?|pattern|"
    r"repeat|multiple claims?)\b",
    re.IGNORECASE,
)
OK_SEVERITY = {"low", "medium"}

settings = get_settings()
policies = {p["policy_number"]: p for p in RING_POLICIES}


def policy_info_for(policy_number: str) -> dict:
    """Mirror the dict built at routes.py:186."""
    p = policies[policy_number]
    return {
        "policy_number": p["policy_number"],
        "holder_name": p["holder_name"],
        "coverage_type": p["coverage_type"],
        "coverage_limits": p["coverage_limits"],
        "deductible": float(p["deductible"]),
        "exclusions": p["exclusions"] or [],
    }


async def main() -> int:
    llm = LLMService(
        api_key=settings.anthropic_api_key,
        model=settings.llm_model,
        max_tokens=settings.llm_max_tokens,
    )
    guardrails = GuardrailService(GuardrailsConfig(settings.guardrails_config_file))
    engine = DecisionEngine(
        llm_service=llm,
        high_value_threshold=settings.high_value_claim_threshold,
        confidence_threshold=settings.confidence_threshold,
        guardrail_service=guardrails,
    )

    print(f"model: {settings.llm_model}")
    print(f"threshold: ${settings.high_value_claim_threshold:,.2f}\n")
    print(f"{'ref':4} {'severity':9} {'action':18} {'review':7} {'conf':5} {'amount':>9}  risk_factors")
    print("-" * 100)

    failures = []
    total_cost = 0.0

    for claim in RING_CLAIMS:
        result = await engine.analyze(
            claim["narrative"], policy_info_for(claim["policy_number"])
        )

        sev = getattr(result.severity_bucket, "value", str(result.severity_bucket))
        act = getattr(result.recommended_action, "value", str(result.recommended_action))
        rfs = list(result.risk_factors or [])
        amount = result.extracted_data.estimated_amount if result.extracted_data else None
        if result.usage:
            total_cost += float(result.usage.total_cost_usd or 0)

        problems = []
        if sev not in OK_SEVERITY:
            problems.append(f"severity={sev}")
        if act == "escalate":
            problems.append("action=escalate")
        fraudy = [r for r in rfs if FRAUD_HINTS.search(r)]
        if fraudy:
            problems.append(f"fraud risk_factors={fraudy}")
        # The decisive check: does triage reference any OTHER claim? It cannot --
        # it is handed one document and no database. Verified, not assumed.
        linkage = [
            t for t in (result.reasoning, result.rationale or "", *rfs)
            if CROSS_CLAIM.search(t or "")
        ]
        if linkage:
            problems.append(f"cross-claim linkage={linkage}")

        if problems:
            failures.append((claim["ref"], problems, result.reasoning))

        amt = f"${amount:,.0f}" if amount else "-"
        print(f"{claim['ref']:4} {sev:9} {act:18} {str(result.needs_review):7} "
              f"{float(result.confidence):.2f}  {amt:>9}  {rfs}")

    print("-" * 100)
    print(f"cost: ${total_cost:.4f}\n")

    if failures:
        print("THESIS DISPROVED -- ring claims are visible to single-shot triage:\n")
        for ref, problems, reasoning in failures:
            print(f"  {ref}: {', '.join(problems)}")
            print(f"      reasoning: {reasoning[:160]}\n")
        print("STOP. Re-frame before building on this.")
        return 1

    print("THESIS HOLDS: all 5 ring claims are individually unremarkable.")
    print("Single-shot triage cannot see the ring. The agent has a reason to exist.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
