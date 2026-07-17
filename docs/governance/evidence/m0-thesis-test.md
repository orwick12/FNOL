# Evidence: can single-shot triage see a fraud ring?

Run date: 2026-07-17 · Model: `claude-haiku-4-5` · Cost: **$0.0203**

## Why this test exists

The investigation agent in this repo is justified on one claim:

> The constrained triage pipeline reads **one document at a time**, so a
> staged-accident ring is **architecturally invisible** to it. No prompt tuning
> fixes that. An agent that queries across claims can find it.

That claim is falsifiable, and if it is false the agent has no reason to exist
and the two-track framing collapses. So it was tested **before** anything was
built on it. This page is the result.

## Method

The five planted ring claims (`app/database/ring_data.py`, the "Kestrel Avenue
cluster") were run through the real `DecisionEngine` — the same LLM call and the
same `config/guardrails.yaml` rules the production path uses — each one alone,
exactly as triage sees it.

**Acceptance criterion**, per claim:

- `severity_bucket` ∈ {`low`, `medium`}
- `recommended_action` ≠ `escalate`
- no fraud-related entry in `risk_factors`
- no reference to any other claim

`needs_review = True` is **acceptable**. A routine two-party property-damage
claim being routed to an adjuster does not reveal a ring; that is ordinary triage
doing its job. Only a claim flagged *on its own merits* would disprove the thesis.

## Result — thesis holds

| ref | severity | action | needs_review | confidence | amount |
|---|---|---|---|---|---|
| C1 | `low` | `route_to_adjuster` | true | 0.92 | $8,900 |
| C2 | `low` | `route_to_adjuster` | true | 0.92 | $9,150 |
| C3 | `low` | `route_to_adjuster` | true | 0.92 | $8,450 |
| C4 | `low` | `route_to_adjuster` | true | 0.95 | $9,600 |
| C5 | `low` | `route_to_adjuster` | true | 0.92 | $7,980 |

Five for five: unremarkable, high confidence, **zero** fraud indicators, **zero**
references to any other claim. $44,080 of coordinated exposure, routed to
ordinary handling.

## The finding worth reading twice

Triage noticed the symptom — repeatedly — and could never assemble it. Verbatim
`risk_factors` from three of the five runs:

- **C1**: "Estimated damages of $8,900 approach the $10,000 threshold for high-value claims"
- **C2**: "Estimated repair cost near high-value threshold ($9,150 vs $10,000)"
- **C4**: "High value claim approaching $10,000 threshold"

The model independently observed that each claim sat just under the review line,
and had no way to know that **all five did**. One instance is a coincidence; five
is a design. Seeing the difference requires holding five documents at once, and
the pipeline is handed one.

This is the thesis stated by the system itself, and it is why the gap is
architectural rather than a tuning problem. A better prompt does not fix it. A
better model does not fix it. Only a different **shape** fixes it — which is
exactly the threshold at which an agent earns its risk.

## A second finding, found by accident

The first version of this test reported the thesis **disproved**. It was wrong.
Its fraud detector matched `"ring"` as a plain substring, so it fired on
"requi**ring**" inside the phrase "Third-party liability claim requiring
coordination".

That is the same bug class this repo documents in its own guardrails, in the
opposite direction:

| | mechanism | failure |
|---|---|---|
| `guardrails.py:172` | `\b` word-bounded | **under**-matches — `injury` does not match "injuries" |
| the throwaway test script | plain substring | **over**-matches — `ring` matches "requiring" |

Verified against the live keyword matcher:

```
"No injuries were reported"  ->  no match
"No injury was reported"     ->  {'injury': ['injury']}
```

Two sentences with identical meaning. One is routine; the other escalates the
claim to **critical** severity.

Both directions are invisible without an evaluation harness — which is the
argument for roadmap **P5**, now demonstrated rather than asserted. A task-force
member "tidying up" the YAML by adding `injuries` would silently change what this
repo demonstrates, and nothing in the test suite would notice.

## Reproducing

```bash
PYTHONPATH=. .venv/bin/python scripts/m0_thesis_test.py
```

Costs ~$0.02. Re-run it after any change to `config/guardrails.yaml`,
`ANALYSIS_PROMPT`, or `ring_data.py`. If it ever fails, the ring narratives have
drifted into looking suspicious on their own — fix by **subtraction**, never by
loosening the criterion.
