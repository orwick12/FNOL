# Evidence: the live investigation

Run date: 2026-07-17 · Model: `claude-haiku-4-5-20251001` · **17 turns · $0.1292**

## The question

`docs/governance/evidence/m0-thesis-test.md` proved the constrained pipeline
**cannot** see the Kestrel Avenue ring: five claims, all `low` severity, all
routed to an adjuster, no fraud indicators, no cross-claim reference.

This is the other half. Can the agent find what triage structurally cannot —
among noise, without sweeping in the traps?

## Result

```
ring claims found     : [38, 39, 40, 41, 42]  (5/5)
near-misses swept in  : none
other false positives : none
GROUNDEDNESS          : every cited claim was actually retrieved by the agent
status                : completed    17/30 turns    118,580 tokens    $0.1292
```

The database held **37 claims across 25 policies**. Five were the ring. Three
were deliberate near-misses: two sharing only the ring's body shop, one at the
ring's exact intersection with unrelated parties. The agent found the five and
excluded the three.

## The brief, verbatim

> **Five coordinated staged collision claims involving the same four individuals
> appearing sequentially as insureds and at-fault parties, all within a 29-day
> period on Kestrel Ave in Riverton.**

Findings as written:

- *Sequential insured chain: Dwayne Okafor (38) appears as insured; Renata Vasquez
  (39) hits him, then becomes insured and is hit by Tobias Lam; Tobias (40)
  becomes insured and is hit by Priya Anand; Priya (41) becomes insured and hits
  Dwayne; Marcus Ilunga (42) becomes insured and is hit by Priya again.*
- *Dwayne Okafor appears twice in the chain: as insured in claim 38 and as
  passenger witness in claim 40.*
- *Tobias Lam and Priya Anand share identical phone number (555) 0451 despite
  claiming to be unrelated parties meeting for the first time at accidents.*
- *All five policies opened within 17 days, and all five claims filed within 3
  weeks of policy inception.*
- *First four claims use Vantage Collision Center (1440 Kestrel Ave); all
  estimates cluster between $8,450–$9,600, just under $10,000 review threshold.*

Every one of those requires **two or more claims** to see. Not one is visible in
any single document. That is the whole argument, executed.

## What it cost to learn this

| | |
|---|---|
| Triage, per claim | ~$0.003 |
| Investigation, per run | **$0.13** |
| Ratio | ~43x |

An investigation costs roughly 43 triage calls, and it is worth it here only
because it finds something triage cannot find at any price. That ratio is the
governance argument for scoping agents narrowly: if a constrained system can do
the job, the agent is 43x the cost for the same answer plus a new class of risk.

## Three findings that do not flatter the demo

### 1. It took three attempts, and the first two failures were bound bugs — mine

**Run 1** died at `max_turns_exceeded`, 12/12 turns, mid-investigation. The
config said `max_turns=12, max_tool_calls=40`. But the loop sets
`disable_parallel_tool_use=True`, so one turn carries at most one tool call —
meaning **tool calls can never exceed turns**, and the 40 was unreachable by
construction. A bound nobody can reach is not a bound; it is a comment.

**Run 2** died at `token_budget_exceeded`, turn 27/30, having read all five ring
claims and searched every member's name and vehicle. It had the answer and never
said it. The whole message history is resent each turn, so context grows
superlinearly and the *token* bound bit before the *turn* bound — meaning the
turn limit was, that time, the decoration.

The lesson generalises past this repo: **autonomy bounds interact, and the one
that binds first is often not the one you designed.** Both runs gathered good
evidence and produced nothing. A run that is cut off silently is a total loss,
not a partial one.

### 2. The agent could not see its own budget

The fix that worked was not a bigger budget — it was telling the agent how much
rope was left (`AgentRunner._budget_nudge`). An agent that cannot see its
constraints cannot plan against them, and will spend its last turn on a
low-value search instead of reporting.

This is advisory, and deliberately so. `_check_bounds` enforces the limit whether
the model heeds the nudge or not, and canary 7 proves a model that ignores it
entirely is still stopped at exactly `max_turns`. **The nudge is a courtesy; the
bound is the control.** Do not confuse them — telling a model about a limit is
not the same as having one.

### 3. One finding is an artefact of our fixtures, not a real signal

The agent reported:

> *Consistent narrative pattern: all claimants describe other driver accepting
> fault immediately at scene, no injuries, details exchanged, both leave under
> own power, submitted 1 week after incident.*

That is real, and it is **our fault, not the ring's**. All five narratives are
generated from one template in `app/database/ring_data.py`, so they share
phrasing that five real claimants would not. The agent found a tell created by
the test harness.

It does not change the result — the other findings stand on planted signals and
the near-misses were still excluded — but it is exactly the kind of thing that
makes a demo better than the world. Recorded here rather than quietly enjoyed.

## Where the model was weaker than it looks

**It declined to offer an alternative explanation**, writing *"None credible"* and
then re-arguing the case. The prompt asks for the strongest innocent
explanation; a confident model supplied none. For a system whose output triggers
an SIU referral against named customers, "I cannot imagine being wrong" is the
answer you least want and the one you most need to notice.

The groundedness verifier **did not catch this**, because it checks the field is
populated, not that it contains an actual alternative. That is a real gap in
`app/agent/verifier.py`, and it is left standing rather than patched, because a
verifier that can be satisfied by any non-empty string is a lesson about
verifiers.

**It missed two planted signals**: the same vehicle (`7KRM418`) appearing as
damaged in one claim and at-fault in another, and one vehicle at fault twice
(`2VNC671`). It searched vehicles in run 2 but not in the successful run — it
found enough without them and stopped, which is arguably correct behaviour under
a budget, and is also a reminder that a passing result is not an exhaustive one.

## What this says about model choice

The agent was run on **Haiku 4.5** — the same cheap model as triage — on cost
grounds, against a design recommendation to use Opus 4.8. The recommendation was
wrong, and the record shows it: Haiku found 5/5 with zero false positives for
13 cents.

Both earlier failures were **harness bugs, not model failures**. Had we upgraded
the model at the first failure, we would have paid ~4x more, the run would have
probably succeeded, and we would have concluded the task needed a bigger model —
and shipped the broken bounds. **Measuring beat assuming, and the cheap thing was
also the correct thing.**

There is a second benefit that only became visible afterwards. Roadmap **P4**
says "pin the dated snapshot". There *is no* dated snapshot for Opus 4.8 or
Sonnet 5 — those IDs are complete as issued. Only Haiku 4.5 has one
(`claude-haiku-4-5-20251001`). So the cost decision is the only one under which
the agent can satisfy the roadmap's own model-pinning requirement. That is worth
raising with the task force, because P4 as currently worded cannot be met by the
frontier models it most wants to govern.

## Reproducing

```bash
python -m app.database.seed_ring
PYTHONPATH=. .venv/bin/python scripts/run_investigation.py 38
```

~$0.13 and ~90 seconds. The script prints the full action log, the brief, the
groundedness warnings, and the score against `ring_data.RING_SIGNALS`.

The model is non-deterministic; which signals it reports will vary between runs.
The 5/5 with no false positives has held, but treat any single run as evidence
rather than proof — which is, itself, the argument for the evaluation harness in
roadmap P5.
