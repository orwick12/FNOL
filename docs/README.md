# docs

Specs, plans, design and product notes, and anything else an agent should read *only when the task
needs it*.

Keep this material out of `AGENTS.md`. That file loads into every session, so it stays small and
points here instead. A document that would bloat it belongs in this directory with a one-line
pointer from there.

What is here:

- `adr/` — architecture decision records. 001 the LLM-based analysis approach, 002 guardrails
  design, 003 dashboard design, 0007 the subscription LLM provider path, 0008 the governed
  investigation agent.
- `governance/` — the AI-governance exhibit. `README.md` frames it for a governance audience,
  `patterns.md` documents the seven Track 1 control patterns, `agent-controls.md` maps controls
  A1–A7 to `file:line` plus a canary each, `roadmap.md` is the gap list, and `evidence/` holds the
  live-run evidence behind the claims.
- `project-history.md` — the milestone record and the root cause of every bug already fixed once,
  as it stood on 2026-07-17. History, not state; current state is `tasks/handoff.md`.
- `user-guide.md` — the dashboard user guide and glossary.
