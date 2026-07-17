# 8. A governed claims-investigation agent, alongside the constrained triage system

Date: 2026-07-17

## Status

Accepted.

This is the decision behind Track 2 of the repo — the claims-investigation agent
in `app/agent/`. Track 1 (the constrained triage system this ADR does *not*
change) is documented in `docs/governance/patterns.md`; the agent's control set is
`docs/governance/agent-controls.md`; the empirical evidence is under
`docs/governance/evidence/`. This ADR records *why the agent exists at all*, *why
it is built the way it is*, and *what it costs*.

## Context

The repo is a two-track AI-governance exhibit for a cross-departmental AI task
force whose mandate is the governance **and** exploitation of AI, with risk
analysis as the first use case. Track 1 already demonstrates the constrained half:
an LLM advises, deterministic rules decide. The gap it names about itself is Part 2
of `roadmap.md` — agent governance — which was "the working group's real agenda"
and was not represented in the repo at all.

### Rejected: turn triage into an agent

The obvious way to add an agent is to make the existing triage loop agentic. We
rejected it, and the rejection is itself part of the exhibit. `README.md` and
`roadmap.md` both argue that the cheapest control is scope — *if a use case can be
solved by an LLM that advises while code decides, require that it is.* Triage is
one-shot classification; it does not need agency. Converting it would violate the
repo's own stated principle inside the exhibit meant to teach it, and would spend
real governance credibility to do so.

### Chosen: a second track that earns its risk

Instead we added a *distinct* capability that the constrained system is
**architecturally incapable of**, and let the two stand side by side. The
constrained system reads one document at a time. A staged-accident *ring* — several
claims, different policies, overlapping parties, a shared repair shop, clustered
timing, amounts each parked just under the review threshold — is invisible to it.
Not because the model is weak, but because single-shot design has no place to hold
the cross-claim correlation. No prompt tuning fixes a structural property.

We tested that claim before building on it (`evidence/m0-thesis-test.md`): five
ring fixtures, each individually unremarkable, all returned `low` severity /
`route_to_adjuster` through live triage. The system demonstrated its own blindness
in its own words — it flagged *"damages approach the $10,000 threshold"* on three
of the five claims **independently**, and could never notice all five did it
together. An agent that queries across claims then found the ring on Haiku 4.5
(`evidence/m6-live-investigation.md`). That yields the operational rule we hand the
task force:

> **Accept agent risk only when the value is architecturally unreachable without
> it.**

Both goals land at once: exploitation (the agent recovers fraud the current system
structurally cannot see) and governance (the agent is where the real risk lives,
so it is where the controls get demonstrated).

### Rejected: `claude-agent-sdk` and `beta.messages.tool_runner`

We build the agent loop on the raw `anthropic` SDK (`AsyncAnthropic`), by hand,
rather than on a framework. Two frameworks were considered and rejected:

- **`claude-agent-sdk`** — rejected on the same dependency grounds recorded in
  ADR-0007: it forces `starlette>=1.6`, which breaks the `fastapi==0.109.2` pin.
  Adopting it means upgrading the whole web stack to gain an agent loop.
- **`beta.messages.tool_runner`** — available and dependency-compatible, but it
  moves the tool-dispatch loop *inside the vendor's code*. ADR-0007 is the reason
  that is disqualifying here: we already caught a competent vendor's documented
  tool-lockdown flag (`--allowed-tools ""`) silently no-op — it did not disable
  tools, logged no denial, and was found only by trying to violate it. For an
  exhibit whose entire thesis is *every control gets a canary that attempts to
  breach it*, every interception point must be **ours** and must be
  canary-testable. A permission check we cannot write a failing test against is a
  permission check we are assuming.

The hand-written loop is a **feature** for this audience, not a cost. The
permission check is ~10 readable lines of our own code
(`app/agent/permissions.py`), and a governance reviewer can read the control
directly rather than trusting framework-internal behaviour. The full mapping of
each control to its code and its canary is `docs/governance/agent-controls.md`.

### The retention / PII trade, decided rather than defaulted

Detecting a ring requires data the constrained system deliberately never kept.
Track 1's `ExtractedData` records `parties_involved` as an integer *count* — no
names, no vehicles, no repair shops — and `FNOLRecord` stores only a SHA-256 hash
of the narrative, not the narrative itself. There is nothing to correlate on. This
is the sharpest lesson in the exhibit: *capability is bounded by what you chose to
record at ingest, long before anyone wanted an agent.*

Enabling the agent therefore meant **retaining more**: claimant entities (names,
vehicles, service providers) as the search surface, and the raw narrative so the
agent can read a claim in depth. That is a real widening of the PII footprint, and
the retained narrative is user-supplied text flowing into agent context — an
injection vector. We took the trade deliberately, mitigated by control A6
(containment, canaries 14/15), and record it here because the exhibit's own
argument is that this gets *decided*, not defaulted into. The data here is
synthetic, so today it is a talking point rather than a live compliance
constraint — but the point is the decision, not the data.

### Model choice, pinned

The agent runs on Haiku 4.5, pinned to the dated snapshot
`claude-haiku-4-5-20251001`, matching triage and chosen on cost (this is a testing
exhibit, and the whole live spend across the build was under $1). Pinning the dated
snapshot is roadmap control P4 — but P4 *as currently worded* cannot be met by the
frontier models, because Opus 4.8 and Sonnet 5 have no dated snapshot to pin. That
tension is a documented eval finding, not a defect to paper over: the point at
which "which model" becomes a governance question.

## Decision

Build a claims-investigation agent as a second track, on the raw `AsyncAnthropic`
SDK with a hand-written, canary-tested loop; retain claimant entities and raw
narratives to make ring detection possible; gate the one irreversible action (an
SIU referral) behind human approval; and enforce read-only access at a Postgres
role the agent's own code cannot revoke. The constrained triage system is left
unchanged. The seven agent controls (A1–A7) and their canaries are catalogued in
`docs/governance/agent-controls.md`; A7 (inventory) is documented as an
organisational gap, not a repo feature.

## Consequences

**Positive.**

- The repo now demonstrates both columns of the `README.md` table *and the
  judgement call between them* — which is the thing a cross-departmental task force
  most needs and can least easily learn.
- The agent's containment is demonstrated by *subtraction*: widen the allowlist and
  the claim is still not modified, because the DB grant refuses. Defence in depth
  shown by deleting a layer rather than drawing one.
- Both live-run failures during the build were **our bound bugs, not the model's**
  (`started_at` never written; `verify_brief_against_audit` output never
  persisted). Upgrading the model at the first failure would have cost ~4× and
  shipped the broken bounds. "Measure before you spend" is not a slogan here; it is
  what happened.

**Negative / accepted.**

- **Wider PII footprint and a live injection vector**, per the retention trade
  above. Contained by A6, not eliminated.
- **No authentication yet (roadmap P1).** The agent acts under *self-asserted*
  authority — `authorisation_verified` is hard-coded `False`. Identity is recorded
  and attributed (A4) but not proven. The dashboard shows a banner saying so.
- **Adding the agent re-prioritised an existing gap.** Spend controls (roadmap P7)
  were a theoretical Part-1 gap when a single-shot call could not run away; a loop
  can, so P7 became urgent and is now enforced for the agent (cost cap, canaries
  10/10b). That an agent re-prioritised a control we already knew we lacked is the
  governance lesson in miniature.
- The groundedness verifier is real but lightly tested, and its
  alternative-explanation check is weak (`evidence/m6-live-investigation.md`). Left
  standing as an honest limitation about verifiers, documented in A5.

**Revisit when:** authentication (P1) lands, at which point `authorisation_verified`
becomes meaningful; or a frontier model gains a dated snapshot, at which point the
P4 tension resolves and the model choice can be re-evaluated against cost.
