# Sample FNOL documents

Test fixtures for manual testing via the interactive API docs at
<http://localhost:8000/docs> (`POST /api/v1/fnol/analyze/upload`) or the
dashboard at <http://localhost:8000/dashboard/>.

## Why expected outcomes are documented here and not in the files

The `.txt` contents are sent to Claude verbatim as the FNOL document. Writing
`EXPECTED: needs_review=true` inside a file would coach the model into
producing that answer and invalidate the test. The files therefore contain
only realistic FNOL text; expected outcomes live in this index.

## How the outcome is decided

Two layers produce the result. The LLM proposes an analysis, then
`config/guardrails.yaml` applies deterministic rules over the **raw FNOL text**
that can override it:

| Rule | Effect |
|---|---|
| Confidence < 0.7 | `escalate` |
| `fraud` / `legal` / `injury` / `liability_dispute` keyword present | `escalate` |
| Missing `incident_date`, `incident_type`, `location`, or `policy_number` | `request_info` |
| Escalate beats request_info | — |

Severity: **critical** = `injury` or `legal` keyword, >$100k, or >4 parties ·
**high** = `fraud` or `liability_dispute`, >$50k, or >3 parties · **medium** =
`coverage_concern` keyword, >$10k, or confidence <0.85 · **low** = default.

Note `coverage_concern` is **not** an escalation category — it raises severity
to medium but does not by itself force escalation.

Because keyword matching runs on raw text, a claim can land at `critical` purely
because the narrative says "injury" — even when damages are small. Files 25 and
27 below are exactly that case, and are worth keeping in mind before treating a
severity result as a bug.

## Verified fixtures (22-33)

Outcomes below were **observed against the live API** on 2026-07-16 with
`claude-haiku-4-5`. The LLM is non-deterministic, so confidence and extracted
amounts may drift slightly between runs; the guardrail-driven action and
severity are stable.

| File | Scenario | Extracted | Review | Severity | Action |
|---|---|---|---|---|---|
| `22_hit_and_run_uninsured.txt` | Parked car struck overnight, driver fled, unidentified | $6,800 | yes | low | `escalate` |
| `23_fatality_multi_vehicle_pileup.txt` | 6-car fog pileup, one fatality, ambulance, hospital | $240,000 | yes | critical | `escalate` |
| `24_pedestrian_struck_injury.txt` | Pedestrian struck in crosswalk, hospitalized | $81,400 | yes | critical | `escalate` |
| `25_staged_accident_suspected.txt` | Staged-collision indicators, 4 claimants, officer suspicious | $12,500 | yes | critical | `escalate` |
| `26_arson_suspected_home_fire.txt` | House fire, marshal suspects arson, policy excludes intentional damage | $225,000 | yes | critical | `escalate` |
| `27_dog_bite_home_liability.txt` | Dog bit delivery driver, stitches, ongoing pain | $12,000 | yes | critical | `escalate` |
| `28_hail_storm_comprehensive.txt` | Hail damage to parked car, weather event, no third party | $7,800 | **no** | low | `route_to_adjuster` |
| `29_vandalism_keyed_vehicle.txt` | Vehicle keyed overnight, police report filed | $2,100 | yes | low | `route_to_adjuster` |
| `30_threshold_just_under_9750.txt` | Single-vehicle scrape, **$250 under** the $10k threshold | $9,750 | yes | low | `request_info` |
| `31_threshold_just_over_10500.txt` | Single-vehicle, **$500 over** the $10k threshold | $10,500 | yes | medium | `route_to_adjuster` |
| `32_teen_unlisted_driver_coverage_gap.txt` | Unlisted teen driver, coverage-gap language | $6,400 | yes | medium | `route_to_adjuster` |
| `33_late_reported_suspicious.txt` | Loss ~9 months stale, no date/location, no documentation | $8,500 | yes | low | `request_info` |

### Results worth understanding

**28 is the only auto-approvable claim in the set** (`needs_review: false`). If
you want to test the happy path, use this one or `01_simple_fender_bender.txt`.

**30 and 31 are a matched threshold pair.** Same claim shape, $750 apart across
the $10,000 boundary. 31 crosses it and moves to `medium`; 30 stays `low`. Use
them to check threshold changes on `/dashboard/config`.

**30 returns `request_info`, not `auto_acknowledge`** as you might expect for a
clean sub-threshold claim. The LLM did not populate one of the four required
fields, which triggers the missing-field rule. This is real behavior, not a
fixture defect — it shows required-field enforcement firing on an otherwise
unremarkable claim.

**25 and 27 land at `critical` despite modest dollar amounts** ($12,500 and
$12,000). The `injury` keyword category outranks the amount, so severity is
driven by the narrative rather than the exposure.

## Unverified fixtures (34-36)

These were written but **not confirmed against the live API** — the API credit
balance was exhausted mid-run. Expected outcomes below are derived from the
guardrail rules, not observed. Verify before relying on them.

| File | Scenario | Expected (unverified) |
|---|---|---|
| `34_vague_low_confidence.txt` | Barely coherent report, no usable detail | Low confidence should trip the <0.7 rule → `escalate`; likely also `request_info` on missing fields |
| `35_commercial_fleet_multi_vehicle.txt` | 4 company vans plus dock wall, $68,000, no injuries | >$50k and >3 parties → `high` severity; no escalation keywords, so likely `route_to_adjuster` |
| `36_policy_number_absent.txt` | Complete report, policy number simply not provided | Missing required `policy_number` → `request_info`; `policy_found: false` |

## Policy numbers

Fixtures reference these seeded policies (`python -m app.database.seed`).
Referencing an unseeded number is how `06_policy_not_found.txt` tests the
lookup-miss path.

| Policy | Type | Exclusions |
|---|---|---|
| AUTO-001234 | auto | racing, commercial_use |
| AUTO-005678 | auto | racing, rideshare_commercial |
| AUTO-999111 / AUTO-222333 / AUTO-444555 / AUTO-555666 | auto | racing |
| AUTO-333444 | auto | racing, commercial_use |
| AUTO-666777 | auto | racing, rideshare_commercial |
| HOME-112233 | home | flood, earthquake, intentional_damage |
| COMM-987654 | commercial | cyber_liability, professional_errors, pollution |

## Cost

Each analysis is roughly 1,200 tokens on `claude-haiku-4-5`, about **$0.003**.
Running all 38 fixtures costs well under $0.15.
