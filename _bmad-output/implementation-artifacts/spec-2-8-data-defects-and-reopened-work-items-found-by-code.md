---
title: 'Story 2.8: Data defects and reopened Work Items found by code'
type: 'feature'
created: '2026-11-30'
status: 'in-progress'
baseline_revision: 'ca97e155416535eb86bafa9f56db71bd05ad8f0b'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/adding-facts-and-signal-checks.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: []
deferred: []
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

## Design Notes

The reopened list is not a fact or Signal, so it is not carried on `ComputeResult`; the section and Story 3.7 call the same pure function on the loaded week (deterministic, no shared-file edit). The data-defects section shows every category 7 Signal of the run, so 2.6's unlinked-drawdown Signal appears there too if 2.6 raises one. Epic context was not recompiled: the only planning change since it was built is the new 2.8 acceptance criterion (read directly), and regenerating the shared file in four parallel worktrees would conflict.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- pass, coverage gates hold
- `uv run copilot run --program PRG-ERP --week 8` -- report shows both sections
