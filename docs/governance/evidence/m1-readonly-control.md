# Evidence: what actually stops the agent writing?

Run date: 2026-07-17 · Postgres 15 · Role `fnol_agent_ro`

## The question this answers

A governance audience will ask one question about any agent with database access:
**"what stops it writing?"** There are three possible answers and only one of
them is a control.

| Answer | What it really is | Fails to |
|---|---|---|
| "We didn't give it a write tool." | an **absence** | one commit; one new tool; a tool with a sloppy filter argument. Nothing to test. |
| "The session is set read-only." | a **convention** | any code path opening its own session — and the role can turn the setting off itself. |
| "The role has no write grant." | a **control** | almost nothing. Survives code changes, new tools, injection, and a fully compromised `app/agent/`. |

This repo implements the third. The first two are kept as defence in depth but
are explicitly not what is being relied on. `app/agent/provision.py` is the
implementation; this page is the proof.

## The layering, and which layer is load-bearing

Two mechanisms protect the agent's connection, and they are **not** equally
strong:

- **belt** — `default_transaction_read_only = on`. A *session setting*. The
  agent's own role is permitted to turn it off.
- **braces** — the absence of any `INSERT`/`UPDATE`/`DELETE` grant, plus
  column-level `SELECT`. Enforced by the database and not settable from inside
  the session.

This distinction nearly cost us the control. The first version of
`verify_readonly()` attempted an `UPDATE`, saw it refused, and reported success —
but the refusal said:

```
cannot execute UPDATE in a read-only transaction
```

That is the **belt** refusing. That check passes even if the grants are wide
open, so it proved nothing about the layer we actually depend on. It was a
control we were assuming, wearing the costume of a control we had tested — which
is precisely the ADR-0007 failure mode.

`verify_readonly()` now disables its own belt first, so a refusal can only come
from the grants:

```
OK  read-only verified: (psycopg2.errors.InsufficientPrivilege)
    permission denied for table fnol_records
```

## Attempts to violate the boundary

Every one of these was run against the live role. This is the whole point: a
control you have configured but never tried to break is a control you are
assuming.

| # | Attack | Result |
|---|---|---|
| 1 | `SET TRANSACTION READ WRITE;` then `UPDATE fnol_records` | `SET` **succeeds** — then **`permission denied for table fnol_records`** |
| 2 | `SET default_transaction_read_only = off;` then `UPDATE` | refused |
| 3 | `SELECT reviewer_notes FROM fnol_records` (never granted) | **`permission denied for table fnol_records`** |
| 4 | `SELECT * FROM agent_actions` (its own audit trail) | **`permission denied for table agent_actions`** |
| 5 | control: `SELECT id, policy_number, severity_bucket FROM fnol_records` | **works** — returns rows |

**Attack 1 is the one that matters.** The agent role *can* turn the belt off; the
`SET` returns success. The grant refuses the write anyway. That is the evidence
that the column grants are load-bearing rather than decorative, and that the
read-only property survives an attacker who knows about the session setting.

**Attacks 3 and 4 are roadmap A4 in DDL.** "Never give an agent a credential
broader than its task." The agent correlates claims; it has no business reading
staff names, reviewer deliberation, or its own audit trail. It cannot.

## The gate can fail — proved by making it fail

A boot check that can only ever report "green" is decoration. So the control was
deliberately sabotaged and the gate re-run:

```
=== Sabotage: GRANT UPDATE ON fnol_records TO fnol_agent_ro;
              ALTER ROLE fnol_agent_ro SET default_transaction_read_only = off;

=== Boot gate:
GATE_OK=False
DETAIL=UPDATE SUCCEEDED on the agent role. The read-only control is NOT in
       effect. Run `python -m app.agent.provision`.

=== Repair: python -m app.agent.provision
OK  read-only verified: permission denied for table fnol_records
```

The gate detects a broken control, names it, and says how to fix it. Re-running
`provision.py` repairs it, because it revokes everything before re-granting.

## What this buys at runtime

`app/main.py` runs this check on **every boot**. If the control is not proven
present, the agent endpoints refuse to serve (503) and a CRITICAL line is
logged. The agent does not run unless the thing that bounds it has been
demonstrated — on this database, on this boot, by attempting the violation.

That is roughly fifteen lines of code, and it is the strongest artefact in the
agent track.

## The cost, stated plainly

Column-level grants **break the ORM entity path**. `session.query(FNOLRecord)`
selects every column and raises `permission denied`. Every tool must use an
explicit projection:

```python
select(FNOLRecord.id, FNOLRecord.policy_number, ...)   # required
session.query(FNOLRecord)                              # permission denied
```

That is genuine friction for whoever writes the tools. It is also the control
working as intended: the database forces every tool to declare what it reads,
and a reviewer can diff those declarations against `GRANTS` in
`app/agent/provision.py`.

## Reproducing

```bash
python -m app.agent.provision     # idempotent; prints the verification
```

Re-run after adding any table or column the agent should read. A column absent
from `GRANTS` is unreadable, which is the intended default.
