# FNOL — First Notice of Loss processing

The global working agreement applies in full — Claude Code reads it from `~/.claude/CLAUDE.md`,
Codex from `~/.codex/AGENTS.md` (the same file). This file adds only what is specific to this
project, and it is the canonical instructions for every agent. Keep it flat: no `@` import lines
(that syntax is Claude-only, and Codex reads it as literal text).

A Python/FastAPI service that triages First Notice of Loss documents with an LLM. It doubles as
the reference implementation behind an AI-governance exhibit, so the documentation's claims are
expected to check out against the code line by line.

Two tracks, deliberately different in kind:

- **Track 1 — constrained triage.** The LLM advises, code decides, nothing acts.
  `app/services/`, `app/api/routes.py`, `config/guardrails.yaml`.
- **Track 2 — governed investigation agent.** `app/agent/` chooses its own next action across
  claims. Every bound on it is a control with a canary in `tests/test_agent_permissions.py`.

## Project facts

- Stack: Python 3.11, FastAPI, SQLAlchemy, PostgreSQL 15, Anthropic API. Dependencies are pinned
  in `requirements.txt`; the virtualenv is `.venv/`.
- Run: `make run` — uvicorn on `:8000`, dashboard at `/dashboard`, API docs at `/docs`.
- Test: `make test` — the pytest suite. It makes **zero** calls to api.anthropic.com, but it does
  need a real Postgres: `make db` first, or every DB-backed test errors.
- Gate: `make check` = byte-compile every source file, then the full pytest suite. Must pass
  before any change is called done.
- No linter or formatter is configured; `make check` is the whole gate.
- Layout: `app/` (`api/`, `services/`, `database/`, `agent/`, `templates/`), `tests/`, `scripts/`,
  `sample_data/`, `config/guardrails.yaml`, `agents/` (role definitions), `docs/`, `tasks/`.

`make help` lists every target. Nothing in the Makefile ships or destroys.

## Commands that destroy data or cost money — never run these unasked

- `docker compose down -v` **wipes the `fnol_pgdata` volume.** It is the documented cold-start
  step, and it stays a human keystroke rather than a Make target.
- `scripts/run_investigation.py` and `scripts/m0_thesis_test.py` bill the live Anthropic API
  (roughly $0.13–0.20 and $0.02 per run), as does any request to the investigation endpoints.
- `.env` holds the API key. Never read it, never print it, never write to it.

## Data and boundaries

- Postgres runs on host port **5433**, database `fnol`, compose volume **`fnol_pgdata`**. A
  separate, stopped, hand-started `fnol-db` container owns the volume `fnol_postgres_data`; only
  one of the two can bind 5433. Do not confuse them.
- `create_tables()` is `create_all` and never ALTERs, so a column added to an existing model
  silently never appears on an existing database. That is why claim narratives live in their own
  `claim_narratives` table instead of as a column on `FNOLRecord`. Do not "simplify" it.
- **The seeded fraud ring is claim ids 1–5 on a freshly seeded database** (it was 38–42 on the
  old dev DB). Any doc, script or example that hardcodes 38 is only valid against that older
  database.
- The agent connects as `fnol_agent_ro`, a Postgres role holding **column-level** SELECT grants
  and nothing else. It is provisioned out of band by `python -m app.agent.provision` (`make seed`
  runs it); the app never grants itself permissions. Until it is provisioned, every agent
  endpoint returns 503 — that is the boot gate working, not a bug.
- Column-level grants break `session.query(Entity)`, so every agent tool uses explicit
  projections. The friction is the control working.

## Architecture constraints

- The agent loop is hand-written on the raw `AsyncAnthropic` SDK — not `claude-agent-sdk` (it
  breaks the starlette pin) and not `beta.messages.tool_runner` (a vendor lockdown flag there was
  found to silently no-op). Every interception point has to be ours and canary-testable.
- `agent_model` is pinned to a **dated snapshot**, `claude-haiku-4-5-20251001`, which is roadmap
  control P4. Haiku is the only model in the lineup with a dated snapshot, so switching to Opus
  or Sonnet silently breaks that control.
- Investigation runs execute through `asyncio.create_task` + `RunRegistry`, **not** FastAPI
  `BackgroundTasks` — the kill switch needs a cancellable handle.
- `update_claim_status` is registered, works, and is deliberately never allowlisted, so canary 1
  blocks a real tool instead of a straw one. Do not delete it.
- `ExtractedData` is deliberately not extended for Track 2. Entities live in the narrative and
  `search_narratives` reaches them, which keeps Track 1 unmodified.
- **There is no authentication anywhere** (roadmap gap P1): `authorised_by` is self-asserted,
  `authorisation_verified` is always False, and both dashboards carry a banner saying so. Leave
  the banner alone — it is the honest part.

## Conventions

- Never patch a symbol that FastAPI binds through `Depends()`. The binding is captured when the
  route is registered, so the patch silently does nothing and the real service runs — that is how
  two tests billed live API calls for months. Override it in `app.dependency_overrides`, the
  mechanism `tests/conftest.py` already uses for `get_db`.
- A test double must return real schema objects (`AnalysisResult`, `ExtractedData`). A `MagicMock`
  fails response validation, and only a live API call would paper over it.
- `pytest-asyncio` runs in strict mode: every async test needs an explicit `@pytest.mark.asyncio`.
- The `postgres`-marked canaries must never skip. A skipped canary renders green, which is worse
  than no canary at all; `test_canary_meta_db_canaries_must_not_silently_skip` fails the build
  rather than letting that happen quietly.
- The governance docs are only worth anything because their `file:line` citations check out.
  Verify every citation you touch against the committed tree, and state a gap as a gap (A7 has
  neither code nor a canary, and says so) rather than papering over it.
- Record a significant decision as a numbered ADR in `docs/adr/`.
- `agents/` holds five role definitions (pm-integrator, backend-dev, ai-engineer, devops, qa).
  When you adopt one of those roles, open that file.

## Where things live

- `tasks/todo.md` — the working plan for the current task.
- `tasks/lessons.md` — durable corrections, reviewed at the start of each session.
- `tasks/handoff.md` — the session passdown, newest entry on top. This is where project state
  lives; nothing in this file claims a phase is finished.
- `docs/project-history.md` — the milestone record and the root cause of every bug already fixed
  once. Read it when you need to know why something is shaped the way it is.
- `docs/governance/agent-controls.md` — controls A1–A7 mapped to `file:line` plus a passing
  canary each. Read before changing anything under `app/agent/` or the canary suite.
- `docs/governance/patterns.md` — the seven Track 1 control patterns. Read before changing the
  guardrails, the decision engine, or the human-override flow.
- `docs/governance/roadmap.md` — the gap list (P1–P7, A1–A7) and the cost of closing each.
- `docs/governance/evidence/` — the live-run evidence behind the milestone claims.
- `docs/governance/README.md` — the framing written for a governance audience.
- `docs/adr/` — 001 analysis approach, 002 guardrails, 003 dashboard, 0007 the LLM provider path,
  0008 the investigation agent. Read the matching one before changing that area.
- `docs/user-guide.md` — dashboard terminology and the override workflow.
- `README.md` — human-facing setup and the API reference.

## Plan → build

- Write the working plan to `tasks/todo.md` with checkable items, and check in before
  implementing.
- Once the plan is approved, resume from `tasks/todo.md`, working items top to bottom and
  checking them off. It is written down so the build survives a context reset.
- When the work is done, add a short review section to `tasks/todo.md`.

## Memory

- When I correct your approach, append a rule to `tasks/lessons.md`: the date, what was
  corrected, and the preferred approach — phrased so it prevents the same mistake without the
  original conversation. Confirm the update in your reply.
- Review `tasks/lessons.md` at the start of each session; every rule in it applies.
- Tool-private memory is a holding area, not a source of truth. Promote anything durable into
  this file, `tasks/lessons.md`, or `tasks/todo.md`, where the other tool will see it.

## Verify before done

Prove the change works: `make check`, with Postgres up. Then say plainly what you did not verify
— in particular anything on the live-API path, since the suite deliberately never calls it.
