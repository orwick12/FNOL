# Handoff log

## 2026-07-17 — feat/investigation-agent — Track 2 M8/M9/M10 done (governance docs, exhibit, Docker)

**Status / where we are:** Track 2 is now fully landed. M7 (API + dashboard) was
already committed; this session completed **M8, M9, M10** — all committed on
`feat/investigation-agent`. The two-track governance exhibit is complete: the
constrained triage system (Track 1) and the governed investigation agent (Track 2)
both stand, documented, tested, and runnable from a single `docker compose up`.

**Done this session:**
- **M8 — Governance docs** (`d76b5fb`): `docs/governance/agent-controls.md` (net-new
  centerpiece; maps controls **A1–A7** to file:line + a passing canary each,
  mirroring `patterns.md`; A7 inventory documented as an honest gap),
  `docs/adr/0008-governed-investigation-agent.md`, roadmap status flip (dropped the
  false "nothing implemented"), README un-staled, and **`test_canary_17`** (A2
  approve-side). 92 tests pass offline.
- **M9 — Management exhibit** (`dc4320a`): a published private Artifact, 5 mermaid
  diagrams (two-track contrast, Track-1 control-point map, agent blast radius,
  "should this be an agent?" decision tree, roadmap phase/status). Render confirmed
  by Brian. **URL: https://claude.ai/code/artifact/2bac83db-cda1-41ba-b0d3-cfc3c3cc3d74**
  (private — share from the page menu). Source is in the session scratchpad, NOT
  committed (the shareable link is the deliverable).
- **M10 — Docker cold-start**: installed the compose plugin; agent-aware
  `docker-compose.yml` with a one-shot `init` (seed → seed_ring → provision) and
  app `depends_on: service_completed_successfully`; Dockerfile now `COPY config/`;
  isolated volume `fnol_pgdata`. **Verified from an empty volume end to end**:
  init exits 0, RO role provisioned + verify_readonly refuses writes, health +
  dashboards 200, 38 canaries pass vs the container DB, and a **live investigation
  (inv 28, $0.19) found the ring** (claims 1–4) and gated the SIU referral.

**Environment state (changed):**
- The **compose stack is now the running DB** (`docker compose` up; volume
  `fnol_pgdata`, host port 5433). The old hand-started **`fnol-db` is stopped**
  (its `fnol_postgres_data` volume is intact and untouched; `docker start fnol-db`
  revives it, but you'd have a port clash with the compose db — only run one).
- `docker compose` now works (plugin symlinked into `~/.docker/cli-plugins/`).
- **Fresh-DB claim ids: the ring is 1–5** (not the old 38–42) because `seed_ring`
  inserts into an empty `fnol_records`. Any doc/script that hardcodes 38 is only
  valid against the old dev DB.

**Next steps:** All milestones from the prior handoff (M7–M10) are complete. Open
options if continuing: retire the old `fnol-db`/`fnol_postgres_data`; optionally
commit the exhibit source into the repo (e.g. `docs/governance/exhibit.md` with
mermaid fences that render on GitHub); address the documented gaps (P1 auth, A7
inventory, the untested verifier branches / injection flag). Nothing is blocking.

**Needs Brian:** decide whether to merge `feat/investigation-agent` → `main`.

---

## 2026-07-17 — main (dirty) — Two-track governance exhibit, M0-M6 complete

**Status / where we are:** Building a two-track AI governance exhibit for Brian's
boss, who is standing up a cross-departmental AI task force (mandate: governance
+ exploitation of AI; first use case: risk analysis). Track 1 = the existing
constrained triage (LLM advises, rules decide, nothing acts) — untouched except
that narratives are now retained. Track 2 = a new claims-investigation agent
(`app/agent/`) that finds staged-accident rings **across** claims, which track 1
is architecturally incapable of.

The thesis the exhibit rests on, and the line to give the task force:
**"Accept agent risk only when the value is architecturally unreachable without it."**

Brian explicitly rejected the alternative (converting triage into an agent) —
the repo's own governance docs argue against it, and doing it would have cost
credibility.

Full plan: `/Users/brian/.claude/plans/immutable-dazzling-treehouse.md`

**Done — M0 through M6.** Evidence is in `docs/governance/evidence/` and IS the
deliverable, not scaffolding. Read those first.

| M | What | Evidence |
|---|---|---|
| M0 | Thesis test: triage cannot see the ring | `evidence/m0-thesis-test.md` |
| M1 | Agent tables + read-only PG role + boot gate | `evidence/m1-readonly-control.md` |
| M2 | Tool registry, permission layer, 23 canaries | `evidence/m2-canary-suite.md` |
| M3 | Bounded loop + kill switch | (covered by canaries) |
| M4 | Ring + 18 noise claims + 3 near-misses seeded | — |
| M5 | Approval gate + groundedness verifier | — |
| M6 | **Live run: Haiku found 5/5, zero false positives, $0.13** | `evidence/m6-live-investigation.md` |

**77 tests pass** (54 existing + 23 canaries), 0.6s, all offline, $0.00.
Total live API spend this session: **~$0.45**.

**Next steps (high level):**
1. **M7** — API + dashboard. `POST /api/v1/investigations` (202, background via
   `asyncio.create_task` + `RunRegistry`, **not** FastAPI `BackgroundTasks` —
   that gives no cancellable handle so the kill switch could not exist). GET
   status/actions, kill, approve/reject. Dashboard: identity block, bounds vs
   used, brief, full action log with **DENIED rows red and prominent, never
   filtered out**. Approval creates `SIUReferral` with `opened_by` = the human.
2. **M8** — ADR-0008 + `docs/governance/agent-controls.md` (map A1–A6 to
   file:line + a passing canary each). Update governance README (two-track),
   roadmap (mark implemented), STATUS.md.
3. **M9** — Published Artifact of mermaid graphs for management: two-track
   contrast, control-point map, blast radius, **"Should this be an agent?"
   decision tree** (the operational one), roadmap phases.
4. **M10 — Docker setup. Brian explicitly asked for this, after the milestones.**
   The README's documented `docker-compose up --build` **does not work on this
   machine**: colima runs but there is no compose plugin and no `docker-compose`
   binary. Postgres is currently a hand-started `fnol-db` container bound to the
   existing `fnol_postgres_data` volume.
   - Install the compose plugin (brew + link into `~/.docker/cli-plugins/`, or
     the standalone binary).
   - `docker-compose.yml` still declares the obsolete `version: '3.8'` key and
     knows nothing about the agent. It needs `AGENT_DB_ROLE`,
     `AGENT_DB_PASSWORD`, `AGENT_MODEL`, `AGENT_VERIFY_READONLY_ON_STARTUP`, and
     — critically — `python -m app.agent.provision` must run after
     `create_tables()` and before the app serves, or the boot gate 503s every
     agent endpoint.
   - Decide where `seed` and `seed_ring` sit in the container lifecycle.
   - **Verify from an empty volume, not from the working state.** `docker volume
     rm`, full cold `up`, dashboard loads, canaries pass, live investigation
     runs. Proving it against the already-working DB proves nothing — that is
     the same class of mistake as the read-only check that passed on the belt.

**Needs Brian (you):**
- **Commit approval.** Nothing is committed; the whole change sits in the working
  tree.

**Can be done autonomously:** M7, M8, M9, M10 as specced above.

**Environment — read before running anything:**
```bash
docker start fnol-db                     # no compose on this machine
python -m app.agent.provision            # idempotent; after ANY schema change
python -m app.database.seed_ring         # idempotent
PYTHONPATH=. .venv/bin/python scripts/run_investigation.py 38   # ~$0.13
PYTHONPATH=. .venv/bin/python scripts/m0_thesis_test.py         # ~$0.02
```
Ring claim ids **38–42**. Near-misses to exclude: **51, 54**, plus a Kestrel
kerb-strike. Answer key: `ring_data.RING_SIGNALS`.

**Decisions made — do not relitigate:**
- **Haiku 4.5 pinned to `claude-haiku-4-5-20251001`.** Cost-driven; it beat the
  design agent's Opus recommendation outright. Also the *only* model satisfying
  roadmap P4, since Opus 4.8 / Sonnet 5 have no dated snapshot.
- **Hand-written loop**, not the Agent SDK (breaks the starlette pin, ADR-0007)
  nor `beta.messages.tool_runner` (available, but ADR-0007 found a vendor
  lockdown flag that silently no-op'd — every interception point must be ours and
  canary-testable). Reviewers will ask; say it in ADR-0008.
- **Narratives in a NEW `claim_narratives` table, not a column on `FNOLRecord`.**
  `create_tables()` is `create_all` and never ALTERs — a column there silently
  never appears on an existing DB. Do not "simplify" this.
- **`ExtractedData` NOT extended.** Entities live in the narrative;
  `search_narratives` reaches them. Keeps track 1 unmodified.
- **`update_claim_status` is registered, works, and is deliberately never
  allowlisted** so canary 1 blocks a *real* tool. Do not delete it.
- **Column-level grants, not table-level.** Breaks `session.query(Entity)`; every
  tool uses explicit projections. The friction is the control working.

**Known gaps (deliberate, documented):**
- **No auth (roadmap P1).** `authorised_by` self-asserted, `authorisation_verified`
  always False. The M7 dashboard must show a banner saying so.
- **Verifier's alternative-explanation check is weak** — tests non-emptiness, and
  the live agent satisfied it with "None credible". Left standing; it is a lesson
  about verifiers. See M6 evidence.
- **One ring signal is a fixture artefact** — all five narratives share one
  template, so they share phrasing real claimants would not. Documented in M6.

**The three findings to lead with when showing this:**
1. Triage flagged *"damages approach the $10,000 threshold"* on 3 of 5 ring claims
   **independently** — and could never notice all five did. The system
   demonstrating its own structural blindness in its own words.
2. We widened the allowlist on purpose and **the claim was still not modified**,
   because the DB grant refused. Defence in depth demonstrated by deleting a
   layer rather than drawing one.
3. Both live-run failures were **our bound bugs, not the model's**. Upgrading the
   model at the first failure would have cost 4x and shipped the broken bounds.

---

## 2026-07-16 09:26 — main @ 78175bb (dirty)

**Status / where we are:** Session started as "what's the status and can we run it" and turned into a repair job. The repo was a bare clone — no `.env`, no venv, nothing runnable — and the documented Quick Start was broken three ways. Rebuilt the local environment, proved the app runs end to end, then found and fixed four real bugs that contradicted `STATUS.md`. Everything is verified but **nothing is committed** — 6 modified files + 7 new files sit in the working tree awaiting review.

**Current focus:** Brian wants to spin the app up in a browser and see a real FNOL analysis land. Blocked only on his Anthropic API key going into `.env`.

**Next steps (high level):**
1. Brian adds his key: `cp .env.example .env` then paste into `ANTHROPIC_API_KEY=`. (Agent cannot — Bash writes to `.env` are permission-denied, correctly.)
2. Start `uvicorn app.main:app --reload` on :8000, POST one of the new fixtures (e.g. `sample_data/16_earthquake_exclusion.txt`) to `/api/v1/fnol/analyze/upload`, confirm the record appears in the dashboard.
3. Check live LLM behavior against the expected-outcome matrix in `STATUS.md` (Live Test Fixtures table) — especially whether it catches the exclusions in 16–18.
4. Review and commit the working tree.

**Needs Brian (you):**
- **API key into `.env`** — the one hard blocker. Agent is permission-blocked from writing `.env` and must never read it.
- **Commit approval** for the 13 changed/new files (nothing has been committed this session).
- **Judgment call:** I pinned `anthropic==0.116.0` (latest, verified working) rather than the `0.77.0` that Milestone 7 claimed. Confirm that's the intent.

**Can be done autonomously:**
- Commit the working tree once approved.
- Add fixtures for the 3 still-untested seeded exclusions: `intentional_damage` (HOME-112233), `professional_errors` and `pollution` (COMM-987654).
- Tighten `/api/v1/health` — it reports `llm_service: "healthy"` with a completely bogus API key (only checks presence, not validity). This is partly why the broken tests went unnoticed for months.

**Blockers:** No Anthropic API key available anywhere on this machine (not in shell env, no `ant` CLI profile). Everything except the actual LLM analysis path is verified; that one path is unproven. Unblocked the moment the key is in `.env`.

**Open questions:**
- Do the LLM's coverage calls on fixtures 16–18 match the expected matrix? The `coverage_concern` guardrail keywords ("exclusion", "not covered") are adjuster vocabulary no claimant writes, so the keyword layer structurally *cannot* catch these — they isolate the model's reasoning against the policy `exclusions` list. Untested until a live run.
- Historical `usage`/cost rows in `fnol_records` were written under the old (wrong) Haiku pricing and under-report ~20%. Left as-is — backfill or leave?

---

### What changed this session (all verified, none committed)

**Fixed: 2 API tests were calling the real Anthropic API.** `test_analyze_fnol_text_success` and `test_analyze_fnol_without_policy` used `@patch("app.api.routes.get_decision_engine")`, but that function is bound via `Depends()` at route-registration time, so the patch never took effect and the real engine called Claude. They passed only because a valid key sat in the dev's `.env`. A second bug hid underneath: the mock returned a `MagicMock`, which `FNOLResponse.analysis` rejects (needs a real `AnalysisResult`) — so the live call was the *only* reason the response validated. Both bugs concealed each other. Fix: `mock_decision_engine` fixture in `conftest.py` using `app.dependency_overrides` (same mechanism already used for `get_db`), returning real schema objects. Verified: 54/54 pass with a dummy key, `grep api.anthropic.com` across the suite = 0 (was 2 live calls/run); runtime 1.05s → 0.14s.

**Fixed: pricing + retired model default** in `app/services/llm_service.py`. Haiku 4.5 was $0.80/$4.00, actual $1.00/$5.00 (costs under-reported ~20%). Constructor default was `claude-sonnet-4-20250514`, which retired 2026-06-15 and would 404 — now `claude-haiku-4-5`, matching the config default. `MODEL_PRICING` refreshed to current lineup; dropped a bogus `claude-haiku-4-5-20250514` key that could never match.

**Fixed: `requirements.txt` pinned `anthropic==0.18.1`** despite Milestone 7 claiming 0.77.0 — a fresh install silently got a 2-year-old SDK. Now `0.116.0`: no conflict with pinned `httpx==0.27.0`, drove the real call path (proper 401 + `request_id` proves `Anthropic()`, `messages.create()` with `claude-haiku-4-5`, and the `APIError` handler all work), 54/54 pass. Verified clean-room: fresh venv from `requirements.txt` → 0.116.0.

**Fixed: `.env.example` never existed** despite being referenced by `CLAUDE.md` and `STATUS.md` (so `cp .env.example .env` always failed). Built from the `Settings` class field-by-field. Documents both `DATABASE_URL` forms (host `localhost:5433` vs compose-internal `db:5432`) and the `LLM_MODEL` → `MODEL_PRICING` coupling. Verified: boots with zero env vars set.

**Added: 6 live-test fixtures** `sample_data/16..21` targeting seeded exclusions files 01–15 never touched (`earthquake`, `commercial_use`, `cyber_liability`) plus 2 clean baselines and a high-value theft. All 6 verified to extract the right policy number and resolve to the correct seeded holder.

`STATUS.md` updated per the project's Memory Rules: Milestone 11, root-cause writeups under Known Issues, and the fixture expected-outcome matrix.

### Environment state (left running)
- **colima**: running. **Postgres**: container `fnol-db` up, `0.0.0.0:5433->5432`, DB seeded (10 policies).
- **venv**: `.venv/` at repo root, Python 3.11.15, `anthropic==0.116.0`. (System `python3` is 3.14 — project needs 3.11; `uv venv --python 3.11` handles it.)
- **No `.env`** — I created one from the template to verify the flow, then removed it: a placeholder key passes the shallow health check and then 401s on first analysis, which is a confusing trap.
- **No server running** — stopped cleanly at end of session.
- `docker-compose` is **not installed** on this machine (only the `docker` CLI, no compose plugin), so the documented `docker-compose up --build` path does not work as written. Used `docker run` directly. Worth either installing compose or updating the docs.
- `.claude/settings.local.json` is modified — that's just the harness recording permission grants from this session, not a code change.
