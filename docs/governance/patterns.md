# Governance patterns in the FNOL processor

How each control works here, and how to lift it into other systems. Every
pattern cites the code so claims can be checked.

---

## 1. Deterministic override — the AI advises, code decides

**Here:** `app/services/guardrails.py` (`apply_guardrails`), rules in
`config/guardrails.yaml`.

The LLM returns a proposed decision. A rules engine then runs over the **raw
input text** and can overrule it:

| Condition | Override |
|---|---|
| Confidence < 0.7 | `escalate` |
| `fraud` / `legal` / `injury` / `liability_dispute` keyword present | `escalate` |
| Required field missing | `request_info` |

Escalation beats request_info. The model cannot talk its way out of these: a
claim narrative containing "ambulance" escalates regardless of how confidently
the LLM called it routine.

**Why it matters:** this inverts the usual trust relationship. The model's
output is an *input to* the decision, not the decision. The auditable rule is
deterministic, reviewable by a non-technical risk owner, and diffable in version
control.

**Generalising:** identify the small set of conditions that must hold no matter
what the model says, and enforce them in ordinary code outside the model. Keep
this layer boring and readable — a compliance officer should be able to read
`guardrails.yaml` without knowing Python. The strength of the control comes from
being unable to be argued with, so resist implementing it as a second LLM call.

**Caveat this repo illustrates:** the rules are keyword matches on raw text,
which is crude. A claim saying "no injuries" matches nothing, but the word
"injury" anywhere escalates. Fixtures 25 and 27 in `sample_data/` land at
`critical` on ~$12k claims purely because the narrative mentions injury. That is
the trade: crude rules are predictable and explainable, but they are blunt. That
is usually the right trade for a control — just make it knowingly.

---

## 2. Fail-safe default — failures route to humans

**Here:** `app/services/llm_service.py`. When the LLM's response cannot be
parsed, the system does not retry silently or guess:

```python
return {
    "needs_review": True,
    "confidence": 0.0,
    "reasoning": "Failed to parse LLM response - flagging for manual review",
    "risk_factors": ["parsing_error"],
}
```

Missing fields default the same way — `needs_review` defaults to `True`,
confidence to `0.5`.

**Why it matters:** the failure mode is a queue backlog, not a wrongly
auto-approved claim. Cost of being wrong is asymmetric, and the default reflects
that asymmetry.

**Verified:** when API credits ran out mid-test, every affected request returned
`success: false` with the upstream error surfaced. No partial writes, no
silent auto-approvals, no crash.

**Generalising:** write down which direction is expensive to be wrong in, then
make every default, timeout, and exception path fall that way. The test is:
*when this system breaks, does it fail toward caution or toward throughput?*
Most systems answer "throughput" by accident, because that is what happens when
nobody decides.

---

## 3. Recorded human override — measuring AI/human disagreement

**Here:** `FNOLRecord` in `app/database/models.py`:

```python
review_status:         str        # pending_review | approved | ...
assigned_to:           str | None
reviewer_notes:        str | None
reviewed_at:           datetime | None
reviewed_by:           str | None
human_override_action: str | None   # what the human decided instead
```

**Why it matters:** this is the pattern most governance programs omit, and the
one that pays the most. Storing what the human decided *instead of* the AI turns
model quality into a measurable quantity: override rate by severity, by claim
type, over time. Rising override rate is an early warning of model drift, prompt
regression, or a changing claim mix. Falling override rate on high-severity
claims may mean the model improved — or that reviewers started rubber-stamping.
Both are things you want to know, and neither is knowable without this column.

**Generalising:** wherever a human can correct the AI, store the correction as
structured data, not as free text in a ticket. Two fields — what the AI said,
what the human chose — turn governance from anecdote into telemetry. This is
also your best source of evaluation data: today's overrides are tomorrow's
regression tests.

---

## 4. Immutable decision record

**Here:** every analysis is persisted with `reasoning`, `rationale`,
`confidence`, `risk_factors`, `compliance_flags`, `extracted_data`, and
`raw_content_hash` (SHA-256 of the input).

**Why it matters:** you can reconstruct *why* a decision was made months later,
and the hash proves *what input* produced it. For a regulated decision, "the AI
said so" is not a defensible record. This is.

**Generalising:** persist the model's stated reasoning alongside its conclusion,
and hash the input. Reasoning without the input hash is unfalsifiable; the input
hash without reasoning is unexplainable.

**Gap:** "immutable" describes intent, not enforcement — these are ordinary rows
and nothing stops an `UPDATE`. Real immutability needs append-only storage or an
external log. See `roadmap.md`.

---

## 5. Policy as configuration, not code

**Here:** `config/guardrails.yaml` holds thresholds, keyword categories, and
severity rules. `/dashboard/config` edits them at runtime; `GuardrailsConfig.reload()`
re-reads without restart.

**Why it matters:** the people who own the risk are usually not the people who
can ship code. When tightening a threshold needs a sprint, it does not happen.
When it is a config change, governance becomes operational rather than
aspirational.

**Generalising:** separate the *policy* from the *engine*. Policy should be
data — reviewable, diffable, ideally editable by the risk owner.

**Danger this repo demonstrates:** the config endpoints have **no
authentication**. Anyone reachable can move the auto-approval threshold, and
nothing records who did. Runtime-editable policy without authentication,
authorisation, and a change log is a liability, not a feature — it converts your
control surface into your attack surface. If you adopt one pattern from this
repo, adopt this one *with* the controls it is missing.

---

## 6. Explicit uncertainty

**Here:** two distinct thresholds, deliberately not one:

- `escalation_confidence: 0.7` — below this, escalate
- `auto_approve_confidence: 0.85` — above this, may auto-approve

The band between them is neither trusted nor escalated — routed for ordinary
handling.

**Why it matters:** "the model is unsure" is a distinct state from "the model
says no", and deserves distinct handling. Systems that collapse confidence into
a single yes/no throw away the most useful signal the model produces.

**Generalising:** make low confidence trigger a *different path*, not a worse
answer on the same path. Two thresholds, not one — the gap between them is where
you put the cases that need a human but are not alarming.

---

## 7. Per-decision cost attribution

**Here:** `calculate_cost()` records tokens and cost per call; `UsageInfo` returns
it on every response.

**Why it matters:** unit economics per decision, known at decision time. During
testing, 14 analyses cost $0.0639 — measured, not estimated. You cannot govern
spend you cannot attribute, and "our AI bill went up" is unactionable without
per-decision granularity.

**Generalising:** attribute cost at the decision, not the month. It makes
"should this run on the cheap model?" answerable with data, and makes runaway
spend visible in hours instead of on an invoice.

---

## How to use these elsewhere

The transferable core is four moves, in dependency order:

1. **Constrain the model's job.** Have it return structured data, not perform
   the action. The narrower its output, the less can go wrong downstream.
2. **Put deterministic rules between the model and the consequence.** Rules can
   overrule the model; the model can never bypass the rules.
3. **Make every failure fall toward caution.** Decide which direction is
   expensive, then make defaults, timeouts, and exceptions all fall that way.
4. **Record the decision, the reasoning, the input hash, and any human
   override.** This is what makes the other three auditable rather than merely
   claimed.

A system doing these four is governable regardless of the model behind it — and
stays governable when the model is swapped.

**What none of this covers:** all four assume the AI *returns a value* and
something else acts on it. An agent that acts directly needs a different control
set — permissions, blast-radius limits, approval gates on irreversible actions.
See `roadmap.md`.
