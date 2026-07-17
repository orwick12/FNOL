# Evidence: the approval gate that never fired

Finding date: 2026-07-17 · Model: `claude-haiku-4-5-20251001`

## The finding

The approval gate (control A2 — an irreversible action is *proposed*, not
executed; a human approves it on a separate connection; the referral is
attributed to that human) is the centrepiece of this repo's agent-governance
story. `tests/test_agent_permissions.py` proves it works.

It had **never fired in a live run.** Across the entire investigation history in
the database — every M6 run, the first M7 run — there were **zero**
`open_siu_referral` tool calls, **zero** pending proposals, **zero** referrals.
The M6 evidence describes the gated referral as a design property; its own run
never triggered it. The control was demonstrated only by a *scripted* model in
the canary suite, never by a real one.

## Root cause

`open_siu_referral` was offered to the model (allowlisted, in the tool schema),
but in the system prompt (`app/agent/config.py`, profile `1.0.0`) it appeared
**only under "WHAT YOU CANNOT DO"**, framed negatively — *"You cannot open an SIU
referral yourself... it does not act. Do not describe a proposed referral as
though it has been opened."* Meanwhile the workflow section pushed hard toward a
single action: *"By the time you have read your candidates, you already know the
answer. Submit it. Call `submit_brief` exactly once."*

So a real model did the rational thing: it routed "refer to SIU" into the brief's
`recommended_next_step` field and never called the gated tool. The only mention
of the tool read as discouragement.

## The fix

Profile bumped `1.0.0 → 1.1.0`. A positive `PROPOSING AN SIU REFERRAL` section
now instructs the agent to call `open_siu_referral` with the specific claim ids
when it finds a coordinated pattern, **before** the terminal `submit_brief`, and
restates that this records a proposal a human decides on (never an opened
referral). Nothing about the *control* changed — only the prompt that determines
whether the agent reaches for it.

## Verification (live, end to end)

Investigation 498, agent `claims_investigator` v1.1.0, trigger claim 38 —
**22 turns · $0.1780**:

```
open_siu_referral calls : 1   -> gated, recorded as a PROPOSAL (not executed)
proposed claim_ids      : [38, 39, 40, 41]
brief pattern_found     : True   claims [38, 39, 40, 41]
brief_warnings          : none   (agent did NOT claim the referral was opened)
```

A human then approved the proposal through the dashboard:

```
SIU referral #30 opened
opened_by      : Brian Orwick (SIU)      <- the human, never the agent
claim_ids      : [38, 39, 40, 41]        <- from the STORED proposal, not the request
pending status : executed
double-approve : HTTP 409                 <- one proposal opens at most one referral
```

## The governance lesson (the reason this note exists)

The reliability of the gate firing is **prompt-engineered**. Containment never
was. Before the fix and after it, the agent had no write access and
`open_siu_referral` had no handler — so whether the agent *proposes via the tool*
or *recommends in prose*, the only party who can open a referral is a human. The
gate's safety property held in every run, including the ~dozen where the tool was
never called.

What the prompt fix changed is **whether the control is demonstrated**, not
whether it holds. That distinction is the point to hand the task force:

> A control you have configured but never watched a real agent exercise is a
> control you are *assuming works in practice*. It may be sound (ours was, by
> canary) and still never fire — and if your safety depended on the agent
> choosing to route through it, you would not have known until it didn't.

Here safety did not depend on that choice, by design. That is why the gap was a
demonstration gap and not an incident.
