# Lessons

Durable corrections, captured as rules and reviewed at the start of each session.

Format: `- **Bold summary.** The rule, stated so it's actionable without the
original conversation.`

- **Verify from empty, not from the working state.** A cold start proved against
  the database that was already up proves nothing. `docker compose down -v`, then
  a full `up`, then the dashboards, the canaries and a real run. Same class of
  mistake as a read-only check that passes because it was run on the belt.
- **A control you configured but never tried to violate is a control you are
  assuming.** ADR-0007 found a vendor lockdown flag that silently did nothing.
  This is why the agent's boot gate attempts a real UPDATE and expects to be
  refused, and why every control in `agent-controls.md` carries a canary.
- **A gate that has never fired is untested.** `open_siu_referral` had never been
  called in any live run — the prompt mentioned it only under "what you cannot
  do", so no real model ever proposed it and the approval gate fired solely under
  the scripted canary. Check the audit log for zero-call tools before claiming a
  gate works. The gate's reliability is prompt-engineered; containment must never
  depend on it.
- **Don't reach for a bigger model when your own bounds are broken.** Both live
  run failures were our bound bugs, not the model's. Upgrading at the first
  failure would have cost 4x and shipped the broken bounds.
- **Run the documented Quick Start from a bare clone before believing it.** It was
  broken three ways at once — a `.env.example` that had never been committed, a
  `requirements.txt` pinning a two-year-old SDK, and a `docker-compose up` that
  needed a plugin this machine did not have. All three were documented as working.
- **2026-09-07 — Don't mandate a session read.** `CLAUDE.md` told every agent to
  start by reading `STATUS.md` and `docs/adr/`: 110 visible lines that actually
  cost 1365. Either a line is a rule and belongs in `AGENTS.md`, or it is
  reference and gets a pointer that says *when* to read it.
