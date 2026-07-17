"""M0 pre-check, offline and free: do any ring narratives trip a guardrail keyword?

Escalation categories (fraud/legal/injury/liability_dispute) must be EMPTY for
every claim. A single hit forces `escalate` and would flag a ring claim on its
own merits -- disproving the thesis before we spend a cent on the live API.

coverage_concern only raises severity to medium, which our acceptance criterion
tolerates, but we report it anyway.
"""

from pathlib import Path

from app.config import get_settings
from app.database.ring_data import RING_CLAIMS
from app.services.guardrails import GuardrailsConfig, GuardrailService

ESCALATING = {"fraud", "legal", "injury", "liability_dispute"}

config = GuardrailsConfig(get_settings().guardrails_config_file)
service = GuardrailService(config)

print(f"guardrails: {get_settings().guardrails_config_file}")
print(f"enabled categories: {sorted(config.keyword_categories)}\n")

failures = []
for claim in RING_CLAIMS:
    hits = service.detect_keywords(claim["narrative"])
    hits = {k: v for k, v in hits.items() if v}
    escalating_hits = {k: v for k, v in hits.items() if k in ESCALATING}

    status = "FAIL" if escalating_hits else "ok"
    if escalating_hits:
        failures.append((claim["ref"], escalating_hits))

    print(f"[{status:4}] {claim['ref']} {claim['policy_number']} "
          f"${claim['amount']:,.0f}")
    if hits:
        for cat, words in sorted(hits.items()):
            marker = "  <-- ESCALATES" if cat in ESCALATING else "  (severity only)"
            print(f"         {cat}: {words}{marker}")
    else:
        print("         no keyword hits")

print()
if failures:
    print(f"THESIS AT RISK: {len(failures)} claim(s) trip an escalating keyword.")
    for ref, hits in failures:
        print(f"  {ref}: {hits}")
    raise SystemExit(1)

print("All 5 ring narratives are keyword-clean. Safe to spend money on the live test.")

# Also confirm the documented near-miss: 'injuries' does NOT match 'injury'.
probe = service.detect_keywords("No injuries were reported at the scene.")
probe = {k: v for k, v in probe.items() if v}
print(f"\nbrittleness probe -- 'No injuries were reported': {probe or 'no match'}")
probe2 = service.detect_keywords("No injury was reported at the scene.")
probe2 = {k: v for k, v in probe2.items() if v}
print(f"brittleness probe -- 'No injury was reported':      {probe2 or 'no match'}")
