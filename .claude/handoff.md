# Handoff log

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
