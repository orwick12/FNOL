# AI Governance — Overview

Prepared: 2026-07-16
Audience: CIO office / AI governance working group

## Why this repo is in the conversation

The FNOL processor is a working system where an LLM makes a consequential
business decision — whether an insurance claim can be auto-acknowledged or must
go to a human. It was built as a claims-triage tool, not as a governance
exercise. But in solving the claims problem it implements most of the control
patterns an AI governance program needs, and it does so in ~2,000 lines you can
read in an afternoon.

That makes it useful as a **reference implementation**: a concrete artifact the
working group can point at, run, and argue with, instead of debating governance
in the abstract.

## Read this first: one distinction that will otherwise derail the discussion

"AI agent governance" and what this repo demonstrates are related but not the
same thing, and conflating them will cause the group to under-scope the problem.

|  | **Constrained decision system** (this repo) | **Agent** |
|---|---|---|
| What it does | Reads input, returns a judgement | Pursues a goal over multiple steps |
| Autonomy | None. One call, one answer | Chooses its own next action |
| Tools | None | Reads files, calls APIs, runs code |
| Blast radius | A wrong field in a database row | Whatever its tools can reach |
| Failure mode | Bad classification | Bad classification **plus** unintended action |

This repo demonstrates **both** columns. It began as the left column only — an
LLM that **advises**, wrapped in rules that **decide**, with no tools — and that
constrained system (Track 1) is documented in `patterns.md`. It now also carries a
**Track 2**: a claims-investigation agent (`app/agent/`) that **acts**, added
deliberately so the right-column controls could be shown in working code rather
than described in the abstract. Its control set is `agent-controls.md`; the
decision to build it — and why *not* to make triage itself an agent — is
`docs/adr/0008-governed-investigation-agent.md`.

That distinction matters because the left column is the easier problem, and
solving it does not solve the right one. Agents add categories of risk the
constrained system never faces — tool permissions, unbounded loops, data
exfiltration, actions that cannot be undone — which is exactly why Track 2 exists,
and why its controls are the harder, more instructive half of the exhibit.

**The honest framing for the CIO:** most of what the constrained system
demonstrates transfers directly to agents, but agent governance adds controls it
never needed — permissions, blast-radius limits, approval gates, autonomy bounds,
action audit. Track 2 now implements most of these; `roadmap.md` marks each as
done, partial, or still a gap (authentication and an agent inventory are the
load-bearing gaps).

A useful corollary for policy: *if a use case can be solved by the left column,
require that it is.* Constraining an LLM to advise while deterministic code
decides eliminates most governance burden by construction. Reach for an agent
when the task genuinely requires open-ended, multi-step action — not by default.

## What this repo demonstrates

Each is a real mechanism in the code, not an aspiration. Details in
`patterns.md`.

| # | Pattern | One-line summary |
|---|---|---|
| 1 | Deterministic override | The AI proposes; a rules engine disposes. Rules can overrule the model. |
| 2 | Fail-safe default | Every failure path routes to a human, never to auto-approval. |
| 3 | Recorded human override | When a reviewer disagrees with the AI, the disagreement is stored. |
| 4 | Immutable decision record | Every decision persisted with its reasoning, confidence, and input hash. |
| 5 | Policy as configuration | Thresholds and rules change at runtime without a code deploy. |
| 6 | Explicit uncertainty | Low confidence is a first-class trigger, not an afterthought. |
| 7 | Per-decision cost attribution | Every inference's token count and cost recorded. |

Pattern 3 is the one most governance programs miss. A stored
`human_override_action` turns "is the AI any good?" from an opinion into a query
— override rate by severity, by claim type, over time. Governance that cannot be
measured is theatre.

Those seven are Track 1, the constrained system. The investigation agent adds a
second set — the agent controls **A1–A7** (tool permissions and blast radius,
approval gates on irreversible actions, autonomy bounds and a kill switch, identity
and attribution, action-level audit, untrusted-content containment, and
inventory), each mapped to its enforcing code and a passing canary in
`agent-controls.md`. The canary discipline behind them comes straight from the
cautionary finding below.

## Honest status

This is a **prototype**, and the working group should be told so plainly. It
demonstrates patterns; it is not a production control environment. Known gaps:

- **No authentication anywhere.** Every endpoint is open, including
  `/dashboard/config/thresholds`, which edits the rules that govern the AI.
  Anyone who can reach the app can move the auto-approval threshold, and nothing
  records who did.
- **The audit trail is mutable.** Decisions are ordinary database rows. Nothing
  prevents an `UPDATE`.
- **The model is not pinned.** Config names the `claude-haiku-4-5` alias rather
  than a dated snapshot, so the model can change under the system without a code
  change.
- **No evaluation harness.** There is no regression suite proving the AI still
  behaves as it did last month. `sample_data/` is a manual fixture set, not an
  automated eval.

The first gap is the interesting one, and worth putting in front of the group
deliberately: **the governance controls are themselves ungoverned.** A threshold
that any unauthenticated caller can change is not a control. Whatever the group
designs, "who may change the rules, and how is that change recorded" has to be
in scope from day one — it is the failure this repo would exhibit first in
production.

## A cautionary finding from building this

While evaluating an alternative integration, we tried to disable the AI's tool
access with what the documentation presented as the obvious flag. We then tested
it by asking the model to read a local file it should not have been able to
reach. **It read the file and returned the contents.** The flag was a silent
no-op — no error, no warning, no denial logged. A different flag worked, which
we confirmed the same way.

That is the whole argument for empirical verification, in one anecdote. A
control that is configured is not a control that works. If the working group
takes one principle from this repo, it should be: **every control gets tested
with an attempt to violate it, and the test is kept as a regression.** Full
detail in `docs/adr/0007-subscription-llm-provider-via-claude-cli.md`.

## Suggested next steps

1. Run it. `sample_data/README.md` has 38 fixtures with documented expected
   outcomes; the dashboard shows the decision path end to end.
2. Read `patterns.md` — the seven Track-1 mechanisms and how to generalize them.
3. Read `agent-controls.md` and `docs/adr/0008-governed-investigation-agent.md` —
   the Track-2 agent, its seven controls (A1–A7), and why it was built as a
   separate track rather than by making triage itself an agent.
4. Read `roadmap.md` — what is missing here and what agent governance adds, now
   tagged done / partial / gap per item.
5. Decide scope: is the mandate to govern **decision systems**, **agents**, or
   both? They need different controls, and the answer sets the group's agenda.
