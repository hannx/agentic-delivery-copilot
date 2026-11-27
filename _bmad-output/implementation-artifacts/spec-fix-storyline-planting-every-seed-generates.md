---
title: 'Fix Story 1.6 storyline planting so every seed generates'
type: 'bugfix'
created: '2026-11-27'
status: 'done'
baseline_revision: '4dd113c5c929da77fcc5fd9c90c26fba56409d8e'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/storylines/phase-1-storyline-scripts.md'
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/spec-1-7-meeting-transcripts-with-speaker-ids-and-planted-traps.md'
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Problem:** 91 of seeds 0-1499 cannot be generated (`StorylinePlantingError`): the duplicate (43) and due-date-past (34) defects pick owners with no movable hours that week, and SL-1 has no lead (14) when the start week's critical Integrations Work Item has no hours. Two quieter defects: SL-1 overtime is booked for Integration Developers absent the whole week, and SL-3's reopened Work Item gets 0 hours in a week when its owner is absent. `size_overtime` divides by the developer count unchecked. These are the five deferred Story 1.6 items in spec 1-7's frontmatter.

**Approach:** Filter candidates on movable hours before drawing (as `finance_bugs` and `_plant_hours_after_close` already do); for SL-1, fall back to the next critical Integrations Work Item that has hours (owner decision, 2026-11-27); book overtime only for developers present that week; raise named errors where a planting step still cannot proceed. Prove it with a sweep over seeds 0-1499.

## Boundaries & Constraints

**Always:** TDD, each fix starts with a failing test. Numbers from code. Keep the owner-approved scripts in `docs/storylines/phase-1-storyline-scripts.md` true for every seed. The SL-1 start week is drawn as before and never redrawn. Refresh fixtures that change because of different draws and say why in the commit message.

**Never:** Change storyline scripts, thresholds or the answer-key rules. Touch `sprint-status.yaml`. Silently swallow a planting failure (no retries, no skipping a storyline).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Duplicate owner absent | seed 43 | original drawn only among Work Items whose owner has movable hours in its start week; duplicate gets hours | None |
| Due-past owner absent | seed 88 | owner drawn only among people with movable hours in the drawn week | None |
| SL-1 lead has no hours | seeds 133, 1462 | lead = earliest critical Integrations Work Item starting after the start week with hours; start week unchanged | `StorylinePlantingError` if none exists |
| Developer absent all week | `absence_days == 5` | gets no overtime that week; present developers share it | week with nobody present is skipped; error if no week left |
| No developers | empty developer list | — | `StorylinePlantingError` naming SL-1 |
| SL-3 owner absent | seed 67 etc. | candidate drawn only if owner has movable hours in start and start+1; both weeks get hours | `StorylinePlantingError` if a move returns 0 |

</intent-contract>

## Code Map

- `src/mcp_delivery_data/storylines/defects.py` -- `_plant_duplicate` (candidate list has no movable filter), `_plant_due_past` (owners list has none); `_moved` helper; `_plant_hours_after_close` is the pattern to copy (`book.movable(..., keep=(*used, p.work_item_id))`).
- `src/mcp_delivery_data/storylines/bank_gateway.py` -- `plant_bank_gateway` lead `choose` (keep the primary draw identical so working seeds keep their data), `_has_work`, `size_overtime` (developers from `structure.people`; `structure.staffing` gives `absence_days` per person and week), `_book_overtime`, missing-burn pass over `early`.
- `src/mcp_delivery_data/storylines/scope_creep.py` -- candidates and the unchecked `book.move` loop.
- `src/mcp_delivery_data/storylines/editing.py` -- `PlanBook.movable/take/move`, `tenths`, `StorylinePlantingError`, `choose` (read-only reuse).
- `src/mcp_delivery_data/structure.py` -- `WORKING_DAYS`, `StaffingRecord.absence_days` (read-only).
- `tests/mcp_delivery_data/storylines/test_storylines.py` -- `_build`, 40-seed sweep; add the known-failing-seed tests and the full sweep here.
- `tests/mcp_delivery_data/fixtures/transcripts_seed_42.json` -- refresh only if seed 42's draws change.

## Tasks & Acceptance

**Execution:**
- `tests/mcp_delivery_data/storylines/test_storylines.py` -- failing tests first: known failing seeds generate and keep the scripts; no overtime for fully absent developers; SL-3 gets hours in both weeks; full sweep 0-1499 -- reproduce each bug.
- `src/mcp_delivery_data/storylines/defects.py` -- movable-hours filters in `_plant_duplicate` and `_plant_due_past` -- fix 1.
- `src/mcp_delivery_data/storylines/bank_gateway.py` -- lead fallback; present-only overtime; named error for no developers -- fixes 2-4.
- `src/mcp_delivery_data/storylines/scope_creep.py` -- movable filter for both weeks; check each move -- fix 5.
- `tests/mcp_delivery_data/fixtures/` -- regenerate if changed.

**Acceptance Criteria:**
- Given any seed in 0-1499, when the Program is built, then it generates without error and every storyline and defect is planted.
- Given the previously failing seeds (43, 88, 133, 1462, 67, 94, 111, 151, 198), when the answer key is built, then each storyline's start ≤ detection week, SL-1's lead reaches 1.5× its Estimate, the three reach 2×, and SL-1 is detected within two weeks of its start.
- Given any seed, when SL-1 overtime is booked, then no developer with 5 absence days gets hours that week.
- Given any seed, when SL-3 is planted, then its Work Item has hours in the start week and start+1.

## Review Triage Log

### 2026-11-27 — Review pass
- verdicts: 28 findings — high 0, medium 1, low 11, false 13, maybe-false 0 (3 more were notes with no bad outcome, counted as false)
- findings:
  - Blind Hunter:
    - `[false]` `[reject]` Fallback ignores `used`. SL-1 is planted first, so `used` is empty there. The cleanup below still makes the fallback list come from the same plans as the draw.
    - `[low]` `[reject]` Fallback lead has no upper start-week bound. On 0-1499 it starts at start+1 or start+2, and all 14 such seeds pass the script checks. The full sweep now enforces those checks, so a drift fails loudly.
    - `[low]` `[patch]` `_choose_lead` re-implements `book.active`. It now reuses `book.active(start)`; the draw is unchanged, and seed 42 and the fixtures are identical.
    - `[medium]` `[patch]` The slow sweep checked generation, not the scripts. It now runs `_check_scripts` (answer key, SL-1 burn and detection window, absence and SL-3 hours) on every seed 0-1499: passes in 113 s.
    - `[low]` `[patch]` The skipped-week test could pass vacuously. It now asserts that at least one entry was compared.
    - `[low]` `[patch]` Error tests matched only "SL-1". They now match the specific message. Untested raises (no later lead, empty early list, SL-3 zero move): rejected low, unreachable on 0-1499 and guarded by the sweep.
    - `[low]` `[patch]` Tests hard-coded 5 absence days. They now use `WORKING_DAYS` with `>=`.
    - `[low]` `[reject]` Partly absent developers get an equal share. The intent names only developers "absent the whole week".
    - `[false]` `[reject]` Fixtures not proven unchanged. `transcripts_seed_42.json` and the finance fixture tests run in the default suite and pass unchanged.
    - `[false]` `[reject]` Spec Verification omits the slow sweep. The fix would edit this build's spec. The command is recorded in the Auto Run Result.
    - `[low]` `[patch]` Spec 1-7's deferred list is stale. A resolution note was appended to spec 1-7 (the deferred list is append-only).
    - `[low]` `[patch]` CI step has no timeout. Added `timeout-minutes: 15`. Running by test ID needs `-m slow`, as the marker description says: rejected low.
    - `[low]` `[patch]` Step name repeated the seed range. Range removed from the name.
  - Edge Case Hunter:
    - `[low]` `[reject]` Fallback start week unbounded. Same as above.
    - `[false]` `[reject]` `_overtime_weeks` empty. Critical Program Work Items start in week 10 at the latest, so each has at least one week.
    - `[false]` `[reject]` Movable > 0 but the share rounds to 0 tenths. A present person has at least 4 staffed hours, so the share is at least 1.0 h, and `take` moves min(movable, share) > 0.
    - `[low]` `[patch]` Vacuous skipped-week test. Same patch as above.
    - `[medium]` `[patch]` Sweep does not check the scripts. Same patch as above.
    - `[false]` `[reject]` Fallback lead not active in the start week. This is the owner's decision (take the next item, do not redraw); detection stays within two weeks.
  - Verification Gap:
    - `[low]` `[patch]` The fallback test did not pin which later Work Item is chosen. It now asserts that the lead is the earliest-starting later critical Integrations Work Item with hours.
  - Intent Alignment:
    - `[medium]` `[patch]` (a) Full sweep checked generation only. Same patch as above.
    - `[low]` `[reject]` (b) Only some script clauses are asserted. Signals, anchors and RAG come from the unchanged answer-key code; the existing 40-seed test checks planting, detection and anchors.
    - `[false]` `[reject]` (c) The fallback shifts SL-1's first activity to start+1 or start+2. This follows the owner decision (do not redraw the start week). Surfaced to the owner in the walkthrough.
    - `[false]` `[reject]` (d) Seed 77 not tested. In the deferral, "77 of seeds 0-1499" is a count, not a seed; seed 77 generated before the fix.
    - `[low]` `[reject]` (e) "Present" means not absent the whole week. Same as the partial-absence row.
    - `[false]` `[reject]` (f) SL-3 narrows the Work Item, not the person. The owner's decision was to skip absent people, and the hours belong to the Work Item's owner.
    - `[false]` `[reject]` (g) No fixture changed. Verified: seed 42's draws are identical.
    - `[false]` `[reject]` (h) Slow marker and CI step are out of scope. The intent asks to "mark it slow".

## Design Notes

The SL-1 fallback takes the first (by start week, then ID) unused critical Integrations Work Item with `start_week > start` and work, with no extra random draw, so seeds that already worked keep identical SL-1 draws. Candidate filters on other storylines do change the draw on some working seeds (list length changes), which is expected and is why fixtures may need a refresh.

## Verification

**Commands:**
- `uv run ruff format --check .` -- expected: no changes
- `uv run ruff check .` -- expected: clean
- `uv run mypy` -- expected: no errors
- `uv run lint-imports` -- expected: all contracts kept
- `uv run pytest` -- expected: all pass, coverage ≥ 85%

## Auto Run Result

**Summary:** All 1500 seeds (0-1499) now generate and pass the storyline-script checks; before, 91 failed. The duplicate and due-date-past defects, and SL-3, only pick owners with hours to move. If no critical Integrations Work Item with hours is active in SL-1's start week, the lead is the next one to start (owner decision; no extra draw; start week kept). SL-1 overtime goes only to Integration Developers present that week, and named errors replace the divide-by-zero. Seed 42 and every committed fixture are unchanged.

**Files changed:**
- `src/mcp_delivery_data/storylines/defects.py`: movable-hours filters.
- `src/mcp_delivery_data/storylines/bank_gateway.py`: `_choose_lead` fallback, `_present_developers`, present-only `_book_overtime`, named errors.
- `src/mcp_delivery_data/storylines/scope_creep.py`: movable filter for both weeks; checked move.
- `tests/mcp_delivery_data/storylines/test_storylines.py`: `_check_scripts`; the 9 previously failing seeds; every 25th seed; the fallback, absence and SL-3 tests; slow full sweep.
- `tests/mcp_delivery_data/storylines/test_bank_gateway.py` (new): no developers, an all-absent week, all absent.
- `pyproject.toml`: `slow` marker, deselected by default.
- `.github/workflows/ci.yml`: a "Seed sweep" step (`pytest -m slow --no-cov`, 15-minute timeout).
- `spec-1-7-...md`: resolution note.

**Review findings:** 28 findings:
- Patched: 13 rows (one medium root cause, the sweep, reported by three layers; 10 low).
- Deferred: 0.
- Rejected: 15, with reasons in the log.

**Follow-up review recommendation:** false. One medium entry was patched (a test-only change), and it was verified by the full sweep passing.

**Verification:**
- `ruff format --check`, `ruff check`: clean.
- `mypy`: 125 files clean.
- `lint-imports`: 11 kept.
- `pytest`: 1320 passed (1 slow deselected), coverage 99.14%.
- `uv run pytest -m slow --no-cov`: the 0-1499 sweep passes in 113 s.

**Effect on data:** 710 of the 1409 seeds that already worked draw differently, because the candidate lists are shorter (mostly the duplicate defect and SL-3). Overtime splits differ wherever a developer is away all week. Seed 42's draws are unchanged, so no fixture needed a refresh.

**Residual risks:**
- On the 14 fallback seeds, SL-1 shows no activity in its declared start week: the lead starts 1-2 weeks later. Detection is still within the two-week window.
- Partly absent developers still get an equal share of overtime.

