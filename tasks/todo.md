# Todo

The working plan for the current task. Add checkable items, work them top to
bottom, and check them off as you go. Add a short review section when done.

## Needs Brian

- [ ] Decide whether `feat/investigation-agent` merges to `main`.
- [ ] Historical `usage`/cost rows in `fnol_records` were written under the old
      (wrong) Haiku pricing and under-report by ~20%. Backfill, or leave as-is?
- [ ] Retire the old hand-started `fnol-db` container and its
      `fnol_postgres_data` volume, now that compose owns `fnol_pgdata`?
- [ ] Commit the M9 management-exhibit source into the repo (e.g.
      `docs/governance/exhibit.md` with mermaid fences that render on GitHub),
      or leave the published Artifact link as the only deliverable?

## Documented gaps, open

- [ ] P1 — no authentication. `authorised_by` is self-asserted and
      `authorisation_verified` is always False; the dashboards say so in a banner.
- [ ] A7 — inventory: the one A-control with neither code nor a canary.
- [ ] The verifier's alternative-explanation check only tests non-emptiness; a
      live agent satisfied it with "None credible".
- [ ] Verifier branches and the injection flag have untested paths.
- [ ] `/api/v1/health` reports `llm_service: "healthy"` on a completely bogus API
      key — it checks presence, not validity. That is partly why two live-calling
      tests went unnoticed for months.

## Test coverage

- [ ] Fixtures for the three seeded exclusions nothing exercises yet:
      `intentional_damage` (HOME-112233), `professional_errors` and `pollution`
      (COMM-987654).
- [ ] Live-run the coverage fixtures 16–21 against a real key and check them
      against the expected-outcome matrix in `docs/project-history.md`. The
      `coverage_concern` guardrail keywords are adjuster vocabulary no claimant
      writes, so the keyword layer structurally cannot catch 16–18 — they isolate
      the model's reasoning against the policy `exclusions` list.

## Tuning, carried over from the 2026-02 status file

- [ ] Prompt engineering — review and tune the LLM prompt for accuracy.
- [ ] Guardrails tuning — adjust keyword lists against test results.
- [ ] Error handling — improve the error messages the dashboard shows.
- [ ] Confidence calibration — review the thresholds.
- [ ] Audit trail — consider detailed logging for compliance.
- [ ] User authentication — plan admin login (this is roadmap P1 above).
