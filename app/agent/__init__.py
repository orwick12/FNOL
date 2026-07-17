"""The claims-investigation agent — track 2 of this repo's two AI systems.

Track 1 (`app/services/`) is a **constrained decision system**: an LLM advises,
deterministic rules decide, nothing acts. It is deliberately not an agent, and
docs/governance/README.md argues that this is the cheapest control available.

This package is the exception that earns its risk. The constrained pipeline
reads one document at a time, so a staged-accident ring spread across several
claims is architecturally invisible to it — proved, not assumed, in
docs/governance/evidence/m0-thesis-test.md. Cross-claim investigation is a task
whose value cannot be reached by a better prompt or a better model, only by a
different shape. That is the bar an agent has to clear here:

    Accept agent risk only when the value is architecturally unreachable
    without it.

The blast radius is deliberately legible: everything the agent can reach is in
`tools/`, and what it can reach in the database is fixed by a Postgres role with
column-level SELECT grants (see `provision.py`) rather than by our good
intentions.
"""
