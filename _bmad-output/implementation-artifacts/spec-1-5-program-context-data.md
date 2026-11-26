---
title: 'Story 1.5: Program context data'
type: 'feature'
created: '2026-11-26'
status: 'done'
baseline_revision: 'b17c964d2349f9980375f44a5e11788dd808b0bc'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
warnings: ['oversized']
deferred: []
---

<intent-contract>

## Intent

**Problem:** The generated Program has Work Items, staffing and milestones but no context data, so the Master Data storylines, broken Assumptions, blocked Dependencies and the UJ-1 Follow-up question ("which 20% of SKUs block 80% of UAT scenarios?") cannot be answered from the data (FR-72, FR-10).

**Approach:** New generator modules in `mcp_delivery_data` plan, from the injected `random.Random`, 14 critical (plus 4 non-critical) Master Data tables with weekly readiness, an Item Master SKU list with weekly cleansing status, a static SKU-to-UAT map with one primary blocking SKU per blocked scenario, and Assumptions and Dependencies with owner roles and weekly status. Each week's snapshot gets five new JSON files. A pure function computes the Follow-up answer (the Pareto SKU set) from the map; it is kept on the generated Program for the answer-key writer of Story 1.6 and is never written into the agent-visible data folder.

## Boundaries & Constraints

**Always:**
- Records are the existing `delivery_contracts.context` models (`MasterDataTable`, `Sku`, `UatScenario`, `Assumption`, `Dependency`); no contract changes.
- Snapshot N holds only what was known by the end of week N: readiness, cleansing and Dependency status as at week N; `Assumption.status_by_week` lists weeks 1..N, one entry each.
- Readiness is a whole-number `Decimal` percent, never falls week to week; status: 0 → Not started, 100 → Ready, else In progress. Item Master readiness = floor(100 × cleansed SKUs / all SKUs), and it is Not started only while no SKU has started.
- Every blocked UAT scenario has a `primary_blocking_sku_id`; an unblocked one has none and no blocking SKUs.
- Pareto set: SKUs ranked by count of scenarios they are primary blocker of (desc), ties by SKU ID (asc), taken in order until cumulative count ≥ 80% of blocked scenarios; integer arithmetic only (G-8).
- Every `owner_role` is a role held by someone in the Program; every Dependency `work_item_ids` entry is a Work Item known in week 1; `WorkItem.dependency_ids` in a snapshot lists exactly the Dependencies that name it.
- Context randomness draws from the injected rng after all Story 1.3 draws, so 1.3 output is unchanged.
- Stable JSON as in 1.3: sorted keys, `indent=2`, trailing newline, records sorted by ID.
- Generator edits are a minimal additive hook (one field on `GeneratedProgram` and `Snapshot`, extended `SNAPSHOT_FILES`, one line in `_write_snapshot`); logic lives in new modules (Story 1.4 edits the same generator in parallel).

**Never:** planted storylines (6 of 14 tables behind, Item Master risk, Invalidated Assumptions, Blocked Dependencies — Story 1.6); writing the answer key or anything from it into the data folder; finance (1.4); Transcripts (1.7); edits to `sprint-status.yaml`; committing generated data.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Generate | seed 7 | each week folder also has `master_data_tables`, `skus`, `uat_scenarios`, `assumptions`, `dependencies` JSON | none |
| Pareto, hand example | primary counts A=5, B=3, C=1, D=1 (10 blocked) | `(A, B)` (80% reached exactly) | none |
| Pareto tie | counts B=2, A=2, C=1 (5 blocked) | `(A, B)`: tie broken by SKU ID | none |
| Unblocked scenarios | scenarios with no blocking SKU | ignored in ranking and total | none |
| No blocked scenario | empty map | — | `ValueError` |

</intent-contract>

## Code Map

- `src/delivery_contracts/context.py` -- target models; `UatScenario` already checks primary ∈ blocking; `Assumption` checks strictly increasing weeks. Read-only.
- `src/delivery_contracts/answer_key.py` -- `FollowUpAnswer(question, pareto_sku_ids ≥1)`. Read-only.
- `src/mcp_delivery_data/generator.py` -- `GeneratedProgram`, `Snapshot`, `build_program`, `snapshot`, `SNAPSHOT_FILES`, `_write_snapshot`: hook points.
- `src/mcp_delivery_data/work_items.py` -- `WorkItemPlan`, `is_known(plan, week)`, `baseline_end_week`; `render` sets `dependency_ids=()` (left untouched; links added in the snapshot).
- `src/mcp_delivery_data/milestones.py` -- `MilestonePlan.baseline_date` for `Dependency.milestone_id`.
- `src/mcp_delivery_data/calendar.py` -- `friday(week)` for `needed_by`.
- `src/mcp_delivery_data/structure.py` -- `ProgramStructure.people` roles; `PROGRAM_WEEKS`.
- `tests/mcp_delivery_data/test_generator.py` -- whole-folder tests iterate `SNAPSHOT_FILES`; `conftest.py` has the shared real-name denylist.

## Tasks & Acceptance

**Execution:**
- `src/mcp_delivery_data/master_data.py` -- table plans (18 tables, IDs `MD-01..`, readiness per week), Item Master SKU plans (40 SKUs, seeded 5-digit IDs `SKU-nnnnn`, cleansing start/finish weeks), UAT map (60 scenarios `UAT-001..`, ~85% blocked by 1-3 SKUs, skewed primary choice), render functions per week, `pareto_skus(scenarios)` and `follow_up_answer(scenarios)`.
- `src/mcp_delivery_data/raid.py` -- Assumption plans (8, `ASM-01..`, status per week; baseline only Open → Validated, ASM-01 is the 14-tables assumption and stays Open), Dependency plans (10, `DEP-01..`, provider type, owner role, `needed_by` Friday, Open → Resolved by the needed week, 1-2 week-1 Work Items, milestone = first with baseline ≥ `needed_by`), render per week.
- `src/mcp_delivery_data/context_data.py` -- `ContextPlan`, `plan_context(structure, calendar, work_item_plans, milestone_plans, rng)`, `ContextSnapshot` with `files()` → name → records, `render_context(plan, week)`, `link_dependencies(work_items, dependencies)`, `CONTEXT_FILES`.
- `src/mcp_delivery_data/generator.py` -- additive hook as above.
- `tests/mcp_delivery_data/test_master_data.py`, `test_raid.py`, `test_context_data.py` -- written first; hand-checked Pareto examples; generated-data checks over all weeks.

**Acceptance Criteria:**
- Given seed 7, when snapshots are written, then every week has 14 critical tables (18 in all), 40 SKUs, 60 UAT scenarios, 8 Assumptions and 10 Dependencies, all schema-valid with zero quarantined, sorted by ID, with fictional text only (denylist).
- Given weeks 1..10, then readiness never falls, status matches percent, Item Master percent equals floor of the cleansed share, and Assumption histories have exactly weeks 1..N.
- Given the generated map, then each blocked scenario has exactly one primary blocker, the Follow-up answer equals an independent Pareto computation in the test, reaches ≥80% and drops below 80% without its last SKU.
- Given same seed twice, byte-identical output; a different seed gives different SKU IDs and a different Pareto set, still valid.

## Spec Change Log

## Review Triage Log

### 2026-11-27 — Review pass
- verdicts: 23 findings — high 0, medium 1, low 15, false 7, maybe-false 0
- findings:
  - `[low]` `[patch]` vgap: no test proves context draws leave Story 1.3 draws unchanged — test replays `build_structure` + `plan_work_items` on `Random(7)` and compares with `build_program`.
  - `[low]` `[patch]` vgap other: nothing checks a Dependency names Work Items of its own Workstream — assertion added.
  - `[false]` `[reject]` blind: Pareto set is ~42% of SKUs, not ~20% — generated data gives 9/40, 11/40 and 7/40 for seeds 7, 8, 3 (17.5-27.5%); the analytic estimate ignores that only 51 draws are made.
  - `[low]` `[patch]` blind: comment "earlier output is unchanged" overstates (work_items gain `dependency_ids`) — grouped with vgap row 1; comment now says Story 1.3's random draws are unchanged.
  - `[medium]` `[patch]` blind: baseline readiness can finish in week 9, after UAT starts (week 7), while ASM-01 stays Open — ranges narrowed so all tables and SKUs are ready by week 6; ASM-01 is Validated in the first week all 14 critical tables are Ready, derived from the plans; tests added.
  - `[low]` `[reject]` blind: ASM-05/ASM-07 validated "too early" — confirming an Assumption in advance is plausible; tying each to data adds coupling for little gain.
  - `[low]` `[reject]` blind: `plan_dependencies` crashes if a Workstream has too few week-1 Work Items — unreachable (min 13 per Workstream over seeds 0-499); guard adds complexity.
  - `[false]` `[reject]` blind: `milestone_for` can return None — `needed_week` <= 10 and MS-05's baseline is the Friday of week 10, so a Milestone always exists.
  - `[low]` `[patch]` blind: `GeneratedProgram` built positionally while 1.4 adds a field — keyword arguments.
  - `[low]` `[patch]` blind: SKU descriptions repeat — unique product/variant pairs via `rng.sample`; uniqueness test.
  - `[low]` `[patch]` blind: `plan_uat` docstring says the blocked share is seeded; constants coupled (12x5=60) — docstring corrected; coupling of fixed constants rejected (no seed can break it).
  - `[low]` `[patch]` blind: weak tests — resolve-window assertion was always true, now checks `RESOLVE_LEAD_WEEKS`; byte-identity and exact file count are already covered by `test_generator.py` (rglob over all JSON, exact name list) — false; leak test and fixed-seed Pareto difference are adequate for fixed fixtures.
  - `[low]` `[reject]` blind: Item Master `TablePlan` uses 0/0 week sentinels — the only render path special-cases `ITEM_MASTER_ID`; changing the type adds branches for no reachable defect.
  - `[low]` `[reject]` edge: too few week-1 candidates in `plan_dependencies` — same as blind row above.
  - `[low]` `[reject]` edge: `plan_uat` with fewer than 3 SKUs — internal function always called with 40.
  - `[low]` `[reject]` edge: `render_context` with week < 1 gives a pydantic error — the public entry `snapshot()` already rejects bad weeks.
  - `[low]` `[reject]` edge: generator edits go beyond "one field, one line" (build_program, snapshot) — unavoidable to call the planner and link `dependency_ids`; fix would edit this spec.
  - `[false]` `[reject]` intent: Follow-up answer not written into an answer-key file — `AnswerKey` needs storylines and weeks from Story 1.6, which writes it under `evals/`; the value is computed by code and held on `GeneratedProgram.context.follow_up` (noted in the hand-over for 1.6).
  - `[low]` `[reject]` intent: Pareto denominator is blocked scenarios, not all scenarios — standard Pareto reading (share of the ranked total), stated in the spec; flagged to the owner in the walkthrough.
  - `[false]` `[reject]` intent: 18 tables instead of 14 — the intent asks for 14 critical tables; 4 non-critical tables give the flag meaning.
  - `[false]` `[reject]` intent: SKU list does not carry its scenarios — `Sku` contract has no such field; the map is in `uat_scenarios.json` and inverts exactly.
  - `[false]` `[reject]` intent: Dependencies have no per-week history — contract gives `Dependency` one status per snapshot; history is the week folders.
  - `[false]` `[reject]` intent: no test of an `AnswerKey` instance — same as the answer-key row; Story 1.6 scope.

## Design Notes

- The SKU-to-UAT map is static (which SKUs each scenario needs), so the Follow-up answer is one Pareto set per Program, matching `AnswerKey.follow_up`. Weekly cleansing status says which blockers are still open.
- Primary blocker weights are Zipf-like (1/rank over a seeded SKU order) so a minority of SKUs block most scenarios and the 20/80 question has a meaningful answer.
- The Follow-up answer lives on `GeneratedProgram.context.follow_up`; Story 1.6 writes it into the answer key under `evals/` (AD-3).

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports && uv run pytest` -- expected: all pass, coverage ≥ 85%.
- `uv run python -m mcp_delivery_data.generator --seed 7 --out <tmp>` -- expected: 11 JSON files per week folder.

## Auto Run Result

**Summary:** Every weekly snapshot now also holds the Program's context data: 18 Master Data tables (14 critical) with weekly readiness, 40 Item Master SKUs with weekly cleansing status, a static map of 60 UAT scenarios (51 blocked, each with exactly one primary blocking SKU), 8 Assumptions with their status for every week so far, and 10 Dependencies with owner role, provider, needed-by date, weekly status, linked Work Items and Milestone. Work Items now list the Dependencies that name them. The expected Follow-up answer (the Pareto SKU set, about a fifth of the SKUs) is computed by code and held on `GeneratedProgram.context.follow_up` for Story 1.6's answer-key writer; it is never written into the data folder.

**Files changed:**
- `src/mcp_delivery_data/master_data.py` -- tables, SKUs, UAT map, readiness, `critical_ready_week`, `pareto_skus`, `follow_up_answer`.
- `src/mcp_delivery_data/raid.py` -- Assumptions and Dependencies, plans and weekly rendering.
- `src/mcp_delivery_data/context_data.py` -- `plan_context`, `render_context`, `link_dependencies`, `CONTEXT_FILES`.
- `src/mcp_delivery_data/generator.py` -- additive hook (context field, five more files per week, dependency links).
- `tests/mcp_delivery_data/test_master_data.py`, `test_raid.py`, `test_context_data.py` -- tests written first, plus review additions.

**Review findings:** 8 entries patched (1 medium: readiness now finishes by week 6 and ASM-01 is validated from the data; 7 low), 0 deferred, 15 rejected with reasons in the triage log.

**Follow-up review recommendation:** false. Patched counts: high 0, medium 1, low 7.

**Verification:** `ruff format --check`, `ruff check`, `mypy` (80 files), `lint-imports` (11 kept), `pytest` (730 passed, coverage 99.84%). Generator CLI for seed 7 writes 11 JSON files per week folder.

**Residual risks:** Story 1.4 edits `generator.py` in parallel; merge must keep `plan_context` after all other random draws, or the seeded context data changes (still valid). The Pareto share uses blocked scenarios as the denominator (standard Pareto reading), which the owner may want to confirm.
