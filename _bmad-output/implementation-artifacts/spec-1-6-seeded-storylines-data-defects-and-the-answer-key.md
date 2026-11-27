---
title: 'Story 1.6: Seeded storylines, data defects and the answer key'
type: 'feature'
created: '2026-11-27'
status: 'done'
baseline_revision: '3fa7827eed83234ec9bf5b1b1e7a0235377122f6'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/storylines/phase-1-storyline-scripts.md'
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
warnings: ['oversized']
deferred:
  - summary: >-
      SL-6 detection fires on the blocked Work Item alone; the script says the quote is in the data in the same week.
    evidence: |-
      detection uses the tax Work Item's Blocked status only. Story 1.7 must put the Tax API quote in a meeting of SL-6's start week and add its utterance IDs to the ExpectedIssue and ExpectedSignal, or the rule must be revised.
    location: >-
      src/mcp_delivery_data/answer_key_writer.py (_storyline_weeks)
    severity: medium
  - summary: >-
      Background noise makes the small Testing Workstream more than 15% over plan on some seeds (0, 10, 21, 30 of 0-99).
    evidence: |-
      The answer key lists these as background category-3 findings with no storyline, so scoring stays correct; Story 1.8 must not assume no background overspend on throwaway seeds.
    location: >-
      src/mcp_delivery_data/work_items.py (SLIP_WEIGHTS)
    severity: low
---

<intent-contract>

## Intent

**Problem:** The generated Program has only background noise: no storylines, no FR-2 data defects and no answer key. Without them the eval cannot check whether the copilot finds the Phase 1 problems or how early it finds them (FR-2, FR-4, FR-6, FR-7).

**Approach:** After the Work Items are planned and before finance and context are planned, a seeded storyline step plants the six owner-approved storylines and the FR-2 defects. It does this by changing and adding Work Item, table, SKU, Assumption, Dependency and Milestone plans. The generator then computes the answer key from the rendered weekly snapshots, using the written detection rules, and writes it as stable JSON under `evals/answer_keys/<seed>/`.

## Boundaries & Constraints

**Always:**
- The owner-approved script `docs/storylines/phase-1-storyline-scripts.md` is the specification of every storyline: start-week ranges, how each develops, detection-week rules, expected Signals, RAG Status rule and D1. Follow it exactly. Where this spec gives numbers, they implement the script.
- Every detection week is computed by code from the rendered snapshots (the data an agent can see), never copied from planting parameters. A test checks that each computed week falls where the script expects it.
- All randomness comes from the injected `random.Random`. Storyline draws happen after `plan_work_items` and before `plan_finance`. The same seed gives byte-identical snapshots and answer key.
- Background noise: `SLIP_WEIGHTS` becomes `(92, 6, 2)` (owner-approved).
- Planted business defects are valid records; nothing is quarantined.
- IDs stay three digits and follow creation order within a Workstream after planting.
- Money is `Decimal`, rounded once. Names come from the existing pools. No real names or companies.
- `mcp_delivery_data` imports only `delivery_contracts`, and `evals` never imports `mcp_delivery_data` (import-linter). The answer-key file is written by the generator to a path under `evals/`. It is never under `src/mcp_delivery_data/data/`.
- TDD: each behaviour has a test seen failing first.

**Never:** Transcripts, utterances or Speaker IDs (Story 1.7 adds those and their answer-key entries); the MCP server (1.9); seed-variability proofs (1.8); committing generated data or answer keys; editing `sprint-status.yaml`, `.gitignore` or `pyproject.toml` contracts; calling an LLM; changing the scripts' approved behaviour.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Dev seed | `--seed 42` | 10 week folders, plus `evals/answer_keys/42/answer_key.json` validating as `AnswerKey`, with 6 storylines SL-1..SL-6 | No error expected |
| Same seed twice | seed 42 twice | byte-identical snapshots and answer key | No error expected |
| Other seeds | seeds 1, 7, 99 | every storyline is planted and detected within its script's bounds; no spurious Workstream-overspend, Milestone-slip or blocked-critical-Dependency findings outside the storylines | No error expected |
| Custom key dir | `--answer-key-out DIR` | key written to `DIR/<seed>/answer_key.json` only | No error expected |
| Bad week | snapshot or key for week 0 or 11 | existing `ValueError` | raised, nothing written |

</intent-contract>

## Code Map

- `docs/storylines/phase-1-storyline-scripts.md` -- approved scripts; the source of truth for behaviour.
- `src/mcp_delivery_data/generator.py` -- `build_program` order: structure, `plan_work_items`, NEW storylines step, `plan_finance`, `plan_context`, then NEW context planting; `snapshot`; `write_program`; CLI `main` (add `--answer-key-out`, default `<repo>/evals/answer_keys`). `GeneratedProgram` gains the storyline plan.
- `src/mcp_delivery_data/work_items.py` -- `WorkItemPlan`: add `description: str | None = None`, `estimate_hours: Decimal | None`, `slip_known_week: int | None = None` (when set, the slip is visible from that week instead of from `baseline_end_week`). `render` passes `description`. `SLIP_WEIGHTS` changes to (92, 6, 2). Base `plan_work_items` stays as is apart from the weights.
- `src/delivery_contracts/work_items.py` -- `WorkItem.description: Text | None = None` (additive; cosmetic bugs and reopen reasons need it).
- `src/mcp_delivery_data/milestones.py:MILESTONE_WEEKS` -- rename MS-05 "Go-live readiness" to "Mock Cutover" (owner-approved).
- `src/mcp_delivery_data/finance.py` -- `plan_finance` takes the ids of planted overrun Work Items. `_drawdowns` also links drawdowns to them in their finish week. `None` Estimates get no Planned Value and add 0 budget hours. Overrun checks skip them.
- `src/mcp_delivery_data/master_data.py` / `raid.py` / `context_data.py` -- `TablePlan` needs a crawl model (normal progress, then a few points per week from a stall week). `AssumptionPlan.invalidated_week`, `DependencyPlan.blocked_week` (Blocked from that week; `resolved_week` past week 10). Render them.
- `src/mcp_delivery_data/finance_figures.py` -- `expected_finance` feeds `WeeklyAnswerKey.finance`. Story 1.4's late fixes (`_eac` single rounding, penalty/payment) are to be re-reviewed in step 4.
- `src/delivery_contracts/answer_key.py` -- schemas to fill: `Storyline`, `ExpectedSignal/Risk/Issue/CRCandidate/DataDefect`, `ExpectedRagStatus`, `WeeklyAnswerKey`, `AnswerKey`. Do not weaken validators.
- NEW `src/mcp_delivery_data/storylines/` package (one module per storyline plus helpers; ≤ ~400 lines per module) -- draw parameters, plant, return a `StorylinePlan` (weeks, IDs, roles) that Story 1.7 will also read.
- NEW `src/mcp_delivery_data/detection.py` -- the detection rules, each a function over rendered snapshots.
- NEW `src/mcp_delivery_data/answer_key_writer.py` -- builds the `AnswerKey` and writes stable JSON (sorted keys, indent 2, trailing newline).
- Existing tests that assume no planting (`test_generator.py::test_burn_per_workstream_and_week_equals_staffed_capacity`, `test_finance.py::test_cost_per_workstream_week_equals_staffed_capacity_times_rate`, `test_finance.py::test_finance_draws_leave_the_work_item_plans_unchanged`, `test_context_data.py::test_context_draws_leave_story_1_3_draws_unchanged`, the ASM-01 validated-week test, CLI tests writing to the default key dir) -- update them to state the planted exceptions explicitly (for example "capacity plus planted overtime"; "base plans equal generator plans except the Work Items the storyline plan touched"). Do not delete them. Tests over `plan_work_items` output stay unchanged.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/work_items.py` + test -- add optional `description`.
- `src/mcp_delivery_data/work_items.py` + tests -- new optional plan fields, `slip_known_week` in `slip_known_at`, weights (92, 6, 2).
- `src/mcp_delivery_data/milestones.py` -- MS-05 named "Mock Cutover".
- `src/mcp_delivery_data/storylines/` + `tests/mcp_delivery_data/storylines/` -- parameters and planting per the scripts and Design Notes. Add Work Items with hours moved from the owner's lane items in the same week, so staffed capacity holds; SL-1 overtime is the only addition on top of capacity. Renumber each Workstream in creation order after adding items.
- `src/mcp_delivery_data/finance.py`, `master_data.py`, `raid.py`, `context_data.py` + tests -- the hooks above.
- `src/mcp_delivery_data/detection.py` + tests -- one rule per storyline and defect, plus the background rules (local burn, Workstream overspend, late Milestone, blocked critical-path Dependency). Each rule has hand-checked examples.
- `src/mcp_delivery_data/answer_key_writer.py`, `generator.py` + tests -- build, validate and write the key; CLI flag.
- `docs/storylines/phase-1-storyline-scripts.md` -- edit only to record a deviation that review forces; flag it in the result.

**Acceptance Criteria:**
- Given seed 42, when the generator runs, then each week's snapshot shows the planted storylines as the scripts describe. Integrations is more than 15% over plan within two weeks of SL-1's start, and no other Workstream ever is. Exactly 6 of 14 critical tables are Ready at SL-2's detection week and at the end of week 6. Mock Cutover's forecast moves past baseline in SL-5's re-plan week, making penalty exposure and bonus at risk non-zero in `expected_finance`.
- Given seed 42, then the data contains each FR-2 defect at least once: a duplicate pair (same normalised title — case and whitespace folded — and same acceptance criteria, one Workstream), a Work Item with no Estimate, one created with a due date already past, hours booked after close, and hours on the wrong open Work Item. The answer key lists each with its IDs and detection week, plus the 1.4 unlinked drawdown.
- Given the answer key, then it validates as `AnswerKey`, lists SL-1..SL-6 with start and computed detection weeks, has ≥ 1 `ExpectedSignal` per storyline with category, anchors, level and detection week, and for each week a RAG Status for all 4 Workstreams and 5 Milestones per the script's rule (Finance Amber, never Red, in SL-4's weeks). It also has that week's `ExpectedFinanceFigures` and the `follow_up` answer.
- Given the written files, then the key exists only under the answer-key dir, and no file under the data folder contains "storyline", "detection_week" or the key's content.

## Spec Change Log

## Review Triage Log

### 2026-11-27 — Review pass
- verdicts: 61 findings — high 0, medium 14, low 35, false 12, maybe-false 0
- findings:
  - Intent auditor:
    - `[medium]` `[defer]` SL-6 detection uses the Work Item only, and the quote arrives in 1.7. Deferred with a 1.7 hand-over (frontmatter).
    - `[low]` `[reject]` SL-6 plants Work Item data although the intent says "define only". The owner-approved script plants the blocked Work Item; 1.7 adds the meeting.
    - `[low]` `[reject]` SL-3 has no Transcript part. The approved script puts the phrases in 1.7.
    - `[low]` `[reject]` Key logic lives in `mcp_delivery_data` (AD-3 knowledge reading). Import-linter forbids `evals` from importing `mcp_delivery_data`, so the generator must compute the key. The file sits under `evals/`, outside the data folder the server serves; the same precedent as `finance_figures`.
    - `[low]` `[patch]` Detection offsets were tested on 4 seeds only. A 40-seed sweep test was added.
    - `[low]` `[patch]` The noise claim ("ten seeds, below 14%") was untested and inaccurate. The script now carries an implementation note with the measured 0-99 sweep result.
    - `[low]` `[patch]` The doc heading still said "owner decision needed". Changed to owner-approved.
    - `[false]` `[reject]` The 1.4 re-review was not in the diff. It was done as a dedicated review layer in this pass (finance rows below).
    - `[low]` `[patch]` Defect key listing was tested on seed 42 only. The 40-seed sweep now checks every defect's IDs.
  - Finance (1.4 follow-up):
    - `[low]` `[patch]` Docstring "EAC = BAC / CPI" was ambiguous. It now reads "BAC x AC / EV, unrounded".
    - `[low]` `[reject]` The payment rounding rest and half-even quantize are never exercised. Contract values are multiples of 1000, so shares are exact; pre-existing and unreachable.
    - `[low]` `[patch]` The terms test did not check 10/20/20/20%. Assertion added.
    - `[low]` `[reject]` The unlinked drawdown is not checked against the reserve. At most 4,000 against reserves of 57k+; unreachable.
    - `[medium]` `[patch]` Bank Gateway items with no overrun (seeds 76, 115). Grouped with the blind and edge drawdown rows: items must have a non-zero Estimate and end above it, and `check_overruns_covered` raises without a linked drawdown.
  - Blind hunter:
    - `[false]` `[reject]` The Red rule ignores penalty/bonus. Every Milestone carries a penalty by construction (`_milestone_terms`).
    - `[medium]` `[patch]` SL-4 Signal (inclusive) vs Amber (exclusive) end. The Signal now ends the week before the real bugs close; test updated.
    - `[medium]` `[patch]` Detection could precede the start week. SL-1 now uses the first overspend week on or after its start; `StorylineNotDetectedError` is raised for any detection before the start.
    - `[low]` `[patch]` Item Master stalls on SL-5 timing, not SL-2. The script now has an implementation note; behaviour is kept (the Item Master readiness comes from its SKUs).
    - `[low]` `[patch]` Doc heading. Same as the intent row.
    - `[low]` `[patch]` Ten-seed claim untested. Same as the intent row.
    - `[low]` `[patch]` Bare StopIteration/IndexError/ZeroDivision/TypeError on empty candidates. Now `StorylinePlantingError` via `choose`/`estimate_from`/`finish`.
    - `[low]` `[patch]` CLI wrote data before the key. The key is now built first.
    - `[low]` `[reject]` Default key dir assumes the repo layout. The project is only run from a checkout; installing it elsewhere is not a use case.
    - `[low]` `[reject]` `weekly_answer_key` recomputes all weeks. No caller loops over it; caching would add state.
    - `[medium]` `[patch]` SL-1 contingency cover not guaranteed. Grouped with the finance row.
    - `[low]` `[reject]` Defects raise Supply Chain/Testing burn. By rule the key lists any resulting overspend as a background finding; seed 42 has none.
    - `[false]` `[reject]` Wrong-Workstream rule with multi-Workstream staffing. Every person is staffed on exactly one Workstream (`_build_staffing`).
    - `[low]` `[patch]` test_milestones still used "Go-live readiness". Renamed.
    - `[low]` `[reject]` Duplicate check normalises titles only; one helper is duplicated. It matches the spec rule (normalised title, same acceptance criteria).
    - `[low]` `[reject]` The script does not document durations and levels. They are in this spec's Design Notes; the owner-facing levels (SL-2, SL-4, SL-5) are in the script.
  - Edge-case hunter:
    - `[medium]` `[patch]` `finish()` TypeError with only planted items. Now `StorylinePlantingError`.
    - `[false]` `[reject]` Zero-Estimate local burn. `if estimate` is falsy for Decimal(0), so it never fires.
    - `[medium]` `[patch]` `book.move` returning 0 gives Estimate-0 items (bugs on seeds 2, 3, 13, 20, 25, 36). `estimate_from` raises; bug owners are chosen among people with movable hours.
    - `[medium]` `[patch]` Hours-after-close not planted (seeds 20, 36). Candidates are restricted to owners with movable hours; raises otherwise.
    - `[low]` `[patch]` Bank Gateway bare StopIteration. Named error.
    - `[low]` `[patch]` Empty candidate lists in defects/scope/tax. Named error.
    - `[false]` `[reject]` `partition` on a title with no space. `str.partition` always returns a 3-tuple.
    - `[low]` `[patch]` Division by zero with no developers. Named error.
    - `[low]` `[patch]` Overtime silently skipped. Overtime is now forced per item, and the coverage check raises.
    - `[low]` `[reject]` Tax merge partner of another type. The same owner implies the same Workstream; a type difference is cosmetic and the title is replaced.
    - `[low]` `[patch]` No Data Migration Specialist. Named error.
    - `[false]` `[reject]` Fewer than five stalled SKUs silently. The fallback adds blockers by rank from 40 SKUs; unit-tested now.
    - `[false]` `[reject]` Negative readiness when `stall_week <= start_week`. Planted tables always start in week 1 and stall in week 2 or later.
    - `[low]` `[reject]` Zero-progress tables are never projected. Every critical table starts by week 3; not reachable in generated data.
    - `[low]` `[reject]` Projection after week 6. Only the first firing week is used, and that is at most week 4.
    - `[low]` `[reject]` SL-2 fires from any critical table. Matches the approved rule ("at least one critical table", Item Master included).
    - `[medium]` `[patch]` SL-1 detection from background before the start. Same as the blind row.
    - `[false]` `[reject]` StopIteration for a missing EVM row. Every Workstream has a row (`finance_figures`).
    - `[false]` `[reject]` SL-4 counting background bugs early. Background Finance Bugs are retyped and never reach 12.
    - `[false]` `[reject]` Real bugs Done before detection. They close at detection+3 by construction.
    - `[low]` `[reject]` Red/overspend kept after recovery. By design: findings persist through week 10 (Design Notes).
    - `[false]` `[reject]` KeyError on an unknown RAG subject. Subjects are fixed IDs present every week.
    - `[false]` `[reject]` MS-04 Red loses its SL-2 attribution. Background Milestones never slip (the critical path never slips randomly).
    - `[low]` `[patch]` Partial output on key failure. Same as the blind row.
    - `[low]` `[reject]` Installed-package key dir. Same as the blind row.
    - `[medium]` `[patch]` Planted overrun without a drawdown. Same as the finance row.
  - Verification gap:
    - `[medium]` `[patch]` Stalled SKUs never compared with the Pareto set. Per-seed test and fallback unit test added.
    - `[medium]` `[patch]` `StorylineNotDetectedError` untested. Test added (DEP-01 never Blocked).
    - `[medium]` `[patch]` Per-seed hours-after-close not asserted. Assertion added.
    - `[medium]` `[patch]` Other: hours-after-close not planted on seeds 20 and 36. Same as the edge row.
    - `[low]` `[defer]` Other: background overspend on seeds 10, 21 and 30. Deferred note for 1.8; the key lists them as background findings.

## Auto Run Result

**Summary:** The generator now plants the six owner-approved Phase 1 storylines and the FR-2 data defects, then writes an answer key under `evals/answer_keys/<seed>/answer_key.json`. The key holds the storylines with start weeks and rule-computed detection weeks, the expected Signals, Risk, Issue, CR Candidate and data defects, RAG Status for all 4 Workstreams and 5 Milestones per week, weekly finance figures and the Follow-up answer. Background slip noise is lowered to about 8% (owner-approved), and MS-05 is renamed Mock Cutover (owner-approved). Seed 42 gives SL-1 3→4, SL-2 2→3, SL-3 6→6, SL-4 6→7, SL-5 4→5 and SL-6 7→7 (start→detection).

**Files changed:**
- `src/mcp_delivery_data/storylines/` (new): planting per storyline, the defects, and `PlanBook` (moves hours, renumbers IDs, raises `StorylinePlantingError`).
- `src/mcp_delivery_data/detection.py` (new): the detection rules over rendered snapshots.
- `src/mcp_delivery_data/expected_findings.py` and `answer_key_writer.py` (new): build and save the key.
- `src/mcp_delivery_data/snapshots.py` (new): `build_program`/`snapshot`, moved out of `generator.py` to avoid an import cycle.
- Existing modules:
  - `generator.py`: `--answer-key-out`; builds the key before writing.
  - `work_items.py`: description, optional Estimate, `slip_known_week`, slip weights.
  - `milestones.py`: Mock Cutover.
  - `finance.py`: planted overrun drawdowns; no Planned Value without an Estimate; cumulative-rounded Planned Value.
  - `master_data.py`, `raid.py`: crawl, Invalidated, Blocked.
  - `delivery_contracts/work_items.py`: optional `description`.
- Tests: new storyline, detection and writer tests (including a 40-seed sweep); updated generator, finance, context, Milestone and plan tests.
- `docs/storylines/phase-1-storyline-scripts.md`: owner-approved scripts, plus implementation notes from this review.

**Review findings:** 61 findings: 31 patched (13 medium, 18 low), 2 deferred (1 medium, 1 low), 28 rejected with reasons above.

**Follow-up review recommendation:** true. 13 medium entries were patched. Unverified risk: this patch round was checked only by tests, not re-reviewed. That covers the new planting-error guards and bug-owner selection, the SL-1 detection-from-start rework, and the overrun-coverage check in `build_program`.

**Verification:**
- `ruff format --check`: clean.
- `ruff check`: clean.
- `mypy`: 119 files clean.
- `lint-imports`: 11 kept.
- `pytest`: 1124 passed, coverage 99.34%.
- The CLI on seed 42 writes only the key file to the given folder.

**Residual risks:**
- Most review-round tests were written after the fixes (not seen failing first). The 40-seed sweep was seen failing.
- `work_items.py` and `finance.py` are slightly over the ~400-line guideline.
- Planted Work Items take their hours from the owner's other Work Items, so those items log under their Estimate.
- Story 1.3's deferral "re-plans jump to the exact finish date" is closed by decision (see Design Notes).

## Design Notes

Planting details (the script is authoritative; these settle implementation choices):
- **SL-1:** the lead is the critical-path Integrations Work Item active in the start week. Two Integration Developer Work Items active in the next two weeks are the other two. All three get Bank Gateway titles (unique). Integrations developers book overtime on them, sized by code so that Integrations Actual Cost / Planned Value to date is ≥ 1.20 at the end of start+1. The lead ends ≥ 1.5× its Estimate. The three together end ≥ 2× their Estimates. Overtime is written as `logged_hours` entries (one per week and person), on top of staffed capacity.
- **SL-2:** the six unplanted critical tables (not the Item Master) start in week 1 and are Ready by start+1. The seven planted non-Item-Master critical tables start in week 1, gain 33 points a week before the start week, then 3 points a week. ASM-01 is Open in weeks 1-6 and Invalidated from week 7. Rule: a critical table that is not Ready and has at least two weeks of progress is projected to week 6 at its average progress over the last two weeks. The rule fires when that projection is below 100.
- **SL-3:** a Finance Work Item Done in start-1 is retitled to the reporting pack. In the start week it gets Reopened (Monday 10:00) with the description of the three reports, then In Progress, then Done on Friday of start+1. The hours come from the owner's lane.
- **SL-4:** 12 new Finance Bugs: 6 created in the start week and 6 in start+1. Ten are Low severity with invoice-print-form titles and descriptions that start "Cosmetic:". Two are High severity with real-defect descriptions. The ten close in detection+1 and the two close in detection+3. Background Finance Bugs that are open in weeks start..detection+3 are retyped to Tasks (unique titles, no severity), so open Finance Bugs equal the planted ones.
- **SL-5:** the Pareto SKUs not yet cleansed before the start week stop cleansing (at least 5 SKUs; add the next primary blockers by rank if fewer). A new critical-path Integrations Work Item "Load Item Master data for Mock Cutover" is owned by the Data Migration Specialist, created at kickoff and planned for weeks 8-10. Its actual end is week 12, and `slip_known_week` is start+3. DEP-01 names it, `milestone_id` MS-05, needed by the Friday of week 7, and is Blocked from start+1.
- **SL-6:** an Integrations Work Item that is in progress in the start week and ends at start+2 or later becomes the tax engine connector. It is Blocked from Tuesday of the start week to Monday of start+1. Its description names the client's expired e-signature certificate and its expiry date. The answer key has an `ExpectedIssue` and a category 5 `ExpectedSignal` on it; Story 1.7 adds utterance anchors.
- **Defects:** the duplicate is a new item copying an existing item's title (with case or space changes) and its acceptance criteria. The wrong-item hours are one person's full week booked on an open Work Item of another Workstream, with their own active items getting none that week.
- **Answer-key weeks:** an item is listed from its detection week through week 10, except SL-4's Signal, which ends the week the two real bugs close. Background local burn (≥ 1.5× Estimate) and Workstream overspend findings are listed by rule, with `storyline_id` set when the Work Item or Workstream belongs to a storyline. Levels: local burn Medium; overspend High; SL-2 High; SL-4 Medium; SL-5 Critical; SL-3 and SL-6 Medium. The matcher does not compare levels.
- **1.3 deferral "re-plans jump to the exact finish date":** closed. Background re-plans stay as they are (a slip becomes visible when the item misses its date). Only SL-5 re-plans early, through `slip_known_week`.

## Verification

**Commands:**
- `uv run ruff format --check .` -- expected: no changes
- `uv run ruff check .` -- expected: clean
- `uv run mypy` -- expected: no errors
- `uv run lint-imports` -- expected: all contracts kept
- `uv run pytest` -- expected: all pass, coverage ≥ 85% overall
- `uv run python -m mcp_delivery_data.generator --seed 42 --out <tmp> --answer-key-out <tmp2>` -- expected: exit 0, key written
