---
title: 'Story 2.8: Data defects and reopened Work Items found by code'
type: 'feature'
created: '2026-11-30'
status: 'done'
baseline_revision: 'ca97e155416535eb86bafa9f56db71bd05ad8f0b'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/adding-facts-and-signal-checks.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: []
deferred:
  - summary: >-
      Natural-key datasets (workstream_budgets, milestone_payments, rate_card, staffing, planned_value) are not checked for duplicate keys at load.
    evidence: |-
      The story's collision rule is about records with their own ID; these datasets have none. Two budget rows for one Workstream could still be summed or overwritten by later code. Settle by deciding with the owner whether a duplicate natural key is also a blocking collision.
    location: >-
      src/delivery_copilot/domain/id_collisions.py
    severity: medium
  - summary: >-
      Reopened-list numbers (hours since reopen, delivered and reopen weeks) are computed by code but not registered as facts, so they have no source links and cannot be cited by fact ID.
    evidence: |-
      Story 3.7 (Scope Analyst) may need to cite them. Registering them needs a new fact namespace in the shared FACT_NAMESPACES, left out to avoid parallel-wave conflicts.
    location: >-
      src/delivery_copilot/domain/data_defects.py
    severity: medium
  - summary: >-
      No test asserts that discover_sections() returns the data_defects and reopened_work_items sections.
    evidence: |-
      The sections reach real runs by the report_section_ naming convention; a rename would drop them silently. Extending test_run_report.py's discovery test is a shared-file edit that Stories 2.5-2.7 also touch; do it at merge. The real week-8 run shows both sections today.
    location: >-
      tests/delivery_copilot/application/test_run_report.py
    severity: low
---

<intent-contract>

## Intent

**Problem:** Rule-detectable data defects (FR-2/FR-11) and reopened Work Items (FR-16 input) are not found yet, and a week holding two records of one entity type with the same ID would load silently, so later code could overwrite one with the other.

**Approach:** Pure domain rules find the four defect types and the reopened Work Items; a Signal-only compute step (`compute_data_defects`, order 600) raises one category 7 Signal per defect; two Run Report sections (600 data defects, 650 reopened Work Items) show them. An ID-collision check runs right after the week is loaded and stops the run with one clear error.

## Boundaries & Constraints

**Always:**
- Rules (same semantics as the answer key's generator rules, written independently in `delivery_copilot.domain`):
  - Duplicate: two or more Work Items in one Workstream with the same normalised title (casefold, whitespace collapsed) and the same normalised acceptance criteria; one Signal per group anchored to all its IDs.
  - Missing Estimate: `estimate_hours is None`.
  - Due date past at creation: `current_due < created_at.date()`.
  - Hours after close: latest status is Done and a logged-hours entry's week is after the Program week of that Done change (`(changed_at.date() - program.start_date).days // 7 + 1`). A reopened Work Item not closed again does not count.
- Each defect Signal: category 7, level Low (flag only, named constant), week = run week, anchors = Work Item IDs, one `WorkItemCitation` per Work Item, a description naming the defect type and IDs only (no titles, no person IDs).
- Reopened Work Item = a `Reopened` status change that follows a `Done` change. Listed as structured data (`ReopenedWorkItem`): Work Item ID, Workstream ID, title, delivered week, reopen week(s), current status, hours logged from the first reopen week on, acceptance criteria, description (the change text). Built by one pure function that Story 3.7 calls.
- ID collision: two valid records of one entity type with the same ID (entity types with their own ID: `workstreams`, `people`, `work_items`, `milestones`, `contingency_drawdowns`, `change_requests`, `master_data_tables`, `skus`, `uat_scenarios`, `assumptions`, `dependencies`, `transcripts`, and utterances across all Transcripts) raises `IdCollisionError` (a `CopilotError`) naming entity type and ID, before any compute or run folder.
- Shared-file edits are one-line additions only.

**Never:**
- No correction of source data; no LLM; no "hours on the wrong Work Item" rule (Story 4.2); no edit to `sprint-status.yaml`; no new config fields.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Seed 42, every week | MCP source weeks 1-10 | Defect Signals equal the answer key's four types exactly; reopened list = FIN-481 from week 6 | No error |
| Duplicate across Workstreams | same title/AC, different Workstream | no Signal | - |
| Three-way duplicate | 3 items same key | one Signal, 3 anchors | - |
| Reopened, not Done again | Done → Reopened → In Progress, hours after | not hours-after-close; listed as reopened | - |
| Reopened without prior Done | To Do → Reopened | not listed | - |
| work_items or program missing | dataset gap | step skipped; sections say why | run continues |
| ID collision | two `work_items` records `SCM-001` | run stops: "ID collision: 2 work_items records share ID SCM-001" | `IdCollisionError`, no run folder |

</intent-contract>

## Code Map

- `src/delivery_copilot/domain/compute.py` -- `ComputeStep`, `ComputeInputs.records/record`, `run_compute` (numbers Signals). Read-only.
- `src/delivery_copilot/domain/compute_finance.py:335-360` -- pattern for a Signal check. Read-only.
- `src/delivery_copilot/domain/report_section_finance.py`, `templates/run_report/sections/finance.html.j2` -- section pattern (failure handling via `computed.failure_of`). Read-only.
- `src/delivery_contracts/signals.py` -- `SignalProposal`, `WorkItemCitation`. `answer_key.py` -- `SignalCategory.DATA_QUALITY`, `RiskLevel`, `SignalAnchors`, `DataDefectType`.
- `src/delivery_contracts/work_items.py` -- `WorkItem`, `WorkItemStatus`. `program.py` -- `Program.start_date`.
- `src/mcp_delivery_data/detection.py:186-243` -- answer-key rules (reference semantics only; copilot must not import it).
- `src/delivery_copilot/application/weekly_run.py:~128` -- after `source.load_week`: add the collision check (one line + import).
- `tests/delivery_copilot/application/test_finance_answer_key.py` -- pattern for seed-42 tests through the in-process MCP source.

## Tasks & Acceptance

**Execution:**
- `src/delivery_copilot/domain/data_defects.py` -- pure rules: `find_data_defects(work_items, start_date) -> tuple[DataDefect, ...]`, `reopened_work_items(work_items, start_date) -> tuple[ReopenedWorkItem, ...]`, `program_week`.
- `src/delivery_copilot/domain/compute_data_defects.py` -- `COMPUTE` (key `data_defects`, order 600, datasets `program`, `work_items`, signals only).
- `src/delivery_copilot/domain/report_section_data_defects.py` + `sections/data_defects.html.j2` -- order 600: category 7 Signals with IDs, level, description, Work Item anchors; skip/fail reason; empty text.
- `src/delivery_copilot/domain/report_section_reopened_work_items.py` + `sections/reopened_work_items.html.j2` -- order 650: the reopened list (escaped text).
- `src/delivery_copilot/domain/id_collisions.py` -- `IdCollisionError`, `ENTITY_ID_FIELDS`, `check_id_collisions(snapshot)`.
- `src/delivery_copilot/application/weekly_run.py` -- call `check_id_collisions(snapshot)` after load.
- Tests mirroring each module, a seed-42 answer-key test, a weekly-run collision test.
- `docs/adding-facts-and-signal-checks.md`, `docs/run-report-sections.md` -- one line each (data-defect step; collision check).

**Acceptance Criteria:**
- Given seed 42 weeks 1-10, when the defect step runs, then the set of (type, Work Item IDs) equals the answer key's Duplicate, Missing Estimate, Due date past at creation and Hours after close entries, with no extra Signal.
- Given seed 42 week 8, when `copilot run` runs, then the Run Report shows the Data defects section with the four defect Signals of this story (five once Story 2.6's unlinked-drawdown Signal is merged) and the Reopened Work Items section with FIN-481.
- Given a planted ID collision, when the Weekly Run starts, then it stops with one `IdCollisionError` naming entity type and ID, and no run folder exists.

## Spec Change Log

## Review Triage Log

### 2026-11-30 — Review pass
- verdicts: 34 findings — high 0, medium 4, low 24, false 6, maybe-false 0
- findings:
  - `[low]` `[reject]` Edge: program_week uses each timestamp's own offset — all source timestamps are UTC and the answer-key rule does the same; changing it would diverge from the key.
  - `[low]` `[reject]` Edge: due-date rule uses created_at's local date — same as above.
  - `[false]` `[reject]` Edge: hours in the close week after Done are missed — logged hours are weekly; no finer timing exists in the data.
  - `[low]` `[patch]` Edge: Duplicate rule depends on criteria order — criteria now compared sorted; test added.
  - `[low]` `[reject]` Edge: hours_since_reopen counts the whole reopen week — weekly granularity; documented in the docstring.
  - `[false]` `[reject]` Edge: getattr may raise AttributeError — records are validated models of DATASET_MODELS; a new test checks every ID field exists on its model.
  - `[low]` `[patch]` Edge: a new dataset with its own ID would go unchecked — coverage test reversed (every list dataset is checked or a listed natural-key dataset).
  - `[low]` `[reject]` Edge: section says "no defect" when the step is not in the step list — real runs always discover the step; only reachable by a caller excluding it.
  - `[false]` `[reject]` Edge: quarantined Work Items silently missing from reopened list — the section declares work_items, so the data-gap notice marks it incomplete.
  - `[medium]` `[defer]` Blind: natural-key datasets not checked for collisions — outside the story's "own ID" rule; deferred for an owner decision.
  - `[low]` `[patch]` Blind: dataset-list test cannot catch a new dataset — same fix as the Edge row above.
  - `[low]` `[reject]` Blind: only the first collision is reported; IDs compared case-sensitively — the AC asks for one clear error; source IDs are exact.
  - `[low]` `[patch]` Blind: no log when a collision stops the run — one structured warning (entity type, count, no ID) logged; caplog test added.
  - `[low]` `[reject]` Blind: Data defects section declares only program/work_items — other steps' category 7 Signals are marked incomplete in their own sections; future steps are unknown.
  - `[medium]` `[defer]` Blind: reopen numbers are not registered facts — needs a shared namespace edit; deferred to Story 3.7.
  - `[low]` `[patch]` Blind: Done → Reopened → Reopened lists two reopens — a reopen now counts once per Done; test added.
  - `[low]` `[reject]` Blind: hours since reopen counted by week — duplicate of the Edge row; weekly data.
  - `[false]` `[reject]` Blind: negative Program week before start — Work Item changes before the Program start do not occur in valid data; tz part as Edge row.
  - `[low]` `[patch]` Blind: criteria order / blanks — same patch as Edge order row; Text forbids empty titles.
  - `[low]` `[patch]` Blind: Estimate 0 counts as present, undocumented — docstring sentence added.
  - `[low]` `[reject]` Blind: answer-key test parses description; no detection-week check — description format is pinned by a unit test; per-week comparison already covers detection weeks.
  - `[low]` `[patch]` Blind: reopened source text not marked untrusted for prompts — docstring note added (FR-46).
  - `[low]` `[patch]` Blind: weak "49"/"FIN-1" assertions — replaced by an exact escaped-text assertion.
  - `[false]` `[reject]` Blind: section ORDER duplicated from compute ORDER — page order and compute order are separate numbers that happen to match.
  - `[medium]` `[patch]` Gap: message plus other category 7 Signal never rendered — render test added.
  - `[low]` `[defer]` Gap: discovery of the new sections untested — shared-file edit at merge; real run shows both.
  - `[medium]` `[patch]` Gap: collision check not run on seed weeks 1-10 — fixture now checks every week; all pass.
  - `[false]` `[reject]` Gap (other): finance answer-key assertions narrowed — intended; noted only.
  - `[low]` `[reject]` Intent: defect type read from description; level Low chosen — level is a named constant in the spec; see the description row.
  - `[low]` `[reject]` Intent: due date uses current_due — spec settled it, matching the answer-key generator.
  - `[low]` `[reject]` Intent: hours after close uses final close only — spec settled it, matching the key.
  - `[low]` `[reject]` Intent: "changes" is the description text — one snapshot holds no earlier version; the description is the change record.
  - `[low]` `[defer]` Intent: report surface not tested through discovery — grouped with the Gap discovery row.
  - `[low]` `[reject]` Intent: collision tested with a fake source, CLI untested — seed weeks now pass the check through the real MCP source; the CLI prints every CopilotError (tested in Story 2.1).

## Design Notes

The reopened list is not a fact or Signal, so it is not carried on `ComputeResult`; the section and Story 3.7 call the same pure function on the loaded week (deterministic, no shared-file edit). The data-defects section shows every category 7 Signal of the run, so 2.6's unlinked-drawdown Signal appears there too if 2.6 raises one. Epic context was not recompiled: the only planning change since it was built is the new 2.8 acceptance criterion (read directly), and regenerating the shared file in four parallel worktrees would conflict.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- pass, coverage gates hold
- `uv run copilot run --program PRG-ERP --week 8` -- report shows both sections

## Auto Run Result

Status: done

**Summary:** Four pure defect rules (Duplicate, Missing Estimate, Due date past at creation, Hours after close) raise category 7 Signals (Low, anchored to and citing their Work Items) through the Signal-only compute step `data_defects` (order 600). `reopened_work_items()` lists delivered Work Items that were reopened, as structured data for Story 3.7. The Run Report gains Data defects (600) and Reopened Work Items (650). `check_id_collisions` runs right after load and stops the run with one `IdCollisionError` naming entity type and ID, before any run folder.

**Files:** `domain/data_defects.py` (rules), `domain/compute_data_defects.py` (Signal step), `domain/report_section_data_defects.py` and `report_section_reopened_work_items.py` + two partials (sections), `domain/id_collisions.py` (collision check), `application/weekly_run.py` (one call + import + docstring line), two docs one line each; tests for each, a seed-42 answer-key test, a weekly-run collision test; `test_finance_answer_key.py` now filters category 3.

**Review:** 34 findings: 11 patched (2 medium, 9 low), 4 deferred rows (3 deferred items in the frontmatter), 19 rejected with reasons in the triage log. Follow-up review recommended: false (patched: 0 high, 2 medium — both test additions, verified green).

**Verification:** ruff format/check, mypy strict (198 files), lint-imports (11 kept), pytest 1937 passed (99.26%), `GITHUB_ACTIONS=true` pytest 1937 passed. Real run `copilot run --program PRG-ERP --week 8` shows SIG-008-001..004 and FIN-481.

**Residual risks:** week 8 shows five category 7 Signals only after Story 2.6 merges. New `tests/delivery_copilot/domain/conftest.py` may meet a sibling conftest at merge (add/add). Sibling stories may hit the "finance raises every Signal" assumption fixed in `test_finance_answer_key.py`.
