---
title: 'Story 1.6: Seeded storylines, data defects and the answer key'
type: 'feature'
created: '2026-11-27'
status: 'in-progress'
baseline_revision: '3fa7827eed83234ec9bf5b1b1e7a0235377122f6'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/storylines/phase-1-storyline-scripts.md'
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
warnings: ['oversized']
deferred: []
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
