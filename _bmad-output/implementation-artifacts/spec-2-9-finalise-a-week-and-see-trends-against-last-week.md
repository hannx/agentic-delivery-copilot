---
title: 'Story 2.9: Finalise a week and see trends against last week'
type: 'feature'
created: '2026-12-01'
status: 'done'
baseline_revision: 'b1e7fd681e23bce6f084e1c525fae0eec3a2ec25'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/adding-facts-and-signal-checks.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: ['oversized']
deferred:
  - summary: >-
      If recording the run in state fails after the run folder and page are written, the folder stays on disk but finalise reports the run as unknown.
    evidence: |-
      start_weekly_run writes the folder, then calls state.record_run. A StateError there (locked or broken database) leaves an orphan folder. The spec chose this order; fixing it needs a recovery or cleanup design (e.g. record first, or mark the orphan).
    location: >-
      src/delivery_copilot/application/weekly_run.py
    severity: medium
  - summary: >-
      A crash after final/ is written but before the finalisation row is inserted leaves the run stuck: state says review and every retry fails on the existing final/.
    evidence: |-
      finalise_run writes final/ and deletes review/ before record_finalisation. Accepted in the spec for a single-user CLI; a retry that accepts a final/ whose manifest matches and only inserts the row would remove it.
    location: >-
      src/delivery_copilot/application/finalise.py
    severity: medium
  - summary: >-
      A week finalised by mistake cannot be corrected: state is append-only and allows one final run per week, so only deleting state.sqlite3 (and all history) undoes it.
    evidence: |-
      Needs an owner decision on a supersede or reopen record (append-only), likely with the Overrides work in Epic 5.
    location: >-
      src/delivery_copilot/adapters/state_migrations/0001_initial.sql
    severity: medium
  - summary: >-
      run.json in the run folder keeps status review after finalisation; the final status lives in state and in final/manifest.json.
    evidence: |-
      AD-4 derives status by query and the spec keeps run.json as the creation record. An owner opening run.json may be confused; decide whether finalise should also write a final run record.
    location: >-
      src/delivery_copilot/adapters/run_store_files.py
    severity: low
---

<intent-contract>

## Intent

**Problem:** Every run stands alone: Signal IDs restart each week (`SIG-<week>-<n>`), nothing is remembered between runs, a run can never be finalised, and the Run Report cannot say what changed since last week (FR-73, AD-4, AD-6, AD-14).

**Approach:** An append-only SQLite state database per Program behind a new StatePort stores each completed run (record, Signals with status, every fact value). A pure domain function continues Signal IDs from the previous final week with the existing link function; two new Run Report sections show Signal status (new / ongoing / closed) and trends of Margin vs Plan, burn and EVM figures against that week. `copilot finalise --run <run_id>` writes an immutable `final/` folder and records the finalisation.

## Boundaries & Constraints

**Always:**
- **State scope:** one database per Program at `<runs_root>/<program_id>/state.sqlite3` (git-ignored with `runs/`). WAL mode, short transactions, numbered plain-SQL migrations (`0001_*.sql`, applied by `PRAGMA user_version`), no ORM. Every state table has `BEFORE UPDATE` and `BEFORE DELETE` triggers that abort. StatePort has only insert and query methods.
- **Tables:** `runs` (run record JSON, `previous_run_id`), `run_signals` (one row per Signal of the run, status `new`/`ongoing`/`closed`, Signal JSON), `run_facts` (fact ID, exact Decimal as text, unit, currency), `finalisations` (run ID, program, week, time, `UNIQUE(program_id, week)`). A run's status is `final` when it has a finalisation row, else `review` (derived by query).
- **Previous final week** of a run of week W = the latest final run of the Program with week < W (highest week, then latest finalisation).
- **Continuity** (`domain/history.py`, pure): previous open Signals = the previous final run's Signals not `closed`. Each current Signal, in order, links (via `signals_link`) to at most one unclaimed open Signal: prefer identical anchors, then most shared specific anchors, then lowest `signal_id`. Linked → keeps the old `signal_id`, status `ongoing`, anchors = union (old first, each ID once); text, citations, level and week are this week's. Unlinked → `new`, numbered `SIG-<week>-<n>` with n counting only new Signals from 1. Open Signals no current Signal claimed → `closed`. With no previous final week every Signal is `new` and IDs equal today's. Signals within one run are never merged (Stories 2.4–2.8 stay unchanged).
- **Trends** (pure, Decimal): Program-level `margin_vs_plan`, `forecast_margin`, `burn_vs_plan`, `planned_value`, `earned_value`, `actual_cost`, `eac`, `cost_variance`, `schedule_variance`, `cpi`, `spi`, `etc`, `earned_schedule`, `schedule_variance_time`, `spi_time`, then `burn_vs_plan` per Workstream. Each row: previous, current, change (current − previous, unrounded, signed); rounding only at display via the same quanta as `resolve_fact` (percent change in percentage points). A figure missing in either week shows "Not defined" and no change.
- **Run completion:** after the run folder and page are written, the use case inserts the run, its Signals (incl. closed ones) and all facts in one transaction.
- **Finalise:** refuse an unknown run, a run already final, a run whose week already has a final run (message names that run ID), and a run whose `previous_run_id` is no longer the previous final week (message says to start a new run of the week). Then RunStorePort writes `final/` (via a temporary folder renamed into place): `run-report.html` (copied from `review/`), `fact-registry.json`, `signals.json` (from state), `manifest.json` (run, program, week, status final, finalised time, SHA-256 of each file); files are made read-only; `review/` is deleted; then the finalisation row is inserted. No pack checks (Epic 5).
- CLI: `copilot finalise --run <run_id> [--program <id>] [--runs-dir DIR]`. Without `--program` the Program is found from the state databases under the runs root; none or several → clear error. `copilot run` prints which week it compared with, or that there is no previous final week. CLI output tested as plain text.

**Never:** No UPDATE/DELETE in state code; no reading run folders back as history; no LLM; no new compute steps or fact namespaces; no edit to `sprint-status.yaml`; no change to how Stories 2.4–2.8 raise Signals.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| First run | No final run | Signals `new`, IDs as today; Trends: "No previous final week: no trends yet." | No error |
| Ongoing | Week 3 final has SIG-003-001 (WS-INT overspend); week 4 raises same | Week 4 keeps SIG-003-001, `ongoing`; trends vs week 3 | — |
| Closed / new | Week 3 Signal not raised in week 4; new finding in 4 | Old one listed `closed`; new one SIG-004-001 `new` | — |
| Two current link one open | Two defects share WI-1 with one open Signal | Best match keeps the ID; other is `new` | No duplicate IDs |
| Finalise twice | Run already final | Refused | `RunAlreadyFinalError` |
| Second final same week | Other run of week 3 final | Refused, names existing run ID | `WeekAlreadyFinalError` |
| Stale comparison | Run of week 4 made before week 3 was finalised | Refused, start a new week-4 run | `StaleComparisonError` |
| Unknown run | No such run in state | Refused | `UnknownRunError` |
| UPDATE/DELETE in SQL | Direct SQL on any state table | SQLite aborts | `sqlite3` error |

</intent-contract>

## Code Map

- `src/delivery_copilot/domain/signals.py` -- `signals_link`, `assign_signal_id`, `SPECIFIC_ANCHOR_FIELDS`; reuse, do not change semantics.
- `src/delivery_copilot/domain/compute.py:run_compute` -- assigns per-run IDs; continuity re-numbers its `signals` afterwards (`dataclasses.replace`).
- `src/delivery_copilot/domain/facts.py:resolve_fact` -- rounding/format; extract a value formatter reused by trends.
- `src/delivery_copilot/domain/runs.py:RunRecord` -- run record; `status` stays `review` in `run.json`.
- `src/delivery_copilot/domain/run_report.py:ReportInputs` -- add `history` field with a default.
- `src/delivery_copilot/application/weekly_run.py:start_weekly_run` -- add `state: StatePort`; read previous week before compute; insert after writing.
- `src/delivery_copilot/ports/run_store.py`, `adapters/run_store_files.py` -- add `finalise_run`.
- `src/delivery_copilot/bootstrap/weekly_run.py`, `cli/main.py` -- wire state, add `finalise`.
- `tests/delivery_copilot/application/test_weekly_run.py` `_Harness` -- add in-memory fake state.
- Report sections with Signals (finance, evm, contingency, raid, data_defects) keep reading `inputs.computed.signals`.

## Tasks & Acceptance

**Execution:**
- `src/delivery_copilot/domain/history.py` -- `SignalStatus`, `KeyFigure`, `PreviousWeek`, `RunHistory`, `continue_signals`, `trend_rows` -- pure continuity and trends.
- `src/delivery_copilot/domain/errors.py` -- `UnknownRunError`, `RunAlreadyFinalError`, `WeekAlreadyFinalError`, `StaleComparisonError`, `StateError`.
- `src/delivery_copilot/ports/state.py` -- StatePort Protocol: `previous_final`, `record_run`, `stored_run`, `final_run_of_week`, `latest_final_before`, `record_finalisation`.
- `src/delivery_copilot/adapters/state_sqlite.py` + `adapters/state_migrations/0001_initial.sql` -- SQLite StatePort.
- `src/delivery_copilot/application/finalise.py` -- `finalise_run` use case.
- `src/delivery_copilot/domain/report_section_signal_status.py` (order 100) and `report_section_trends.py` (order 150) + partials.
- Wiring, CLI, README, docs (`run-report-sections.md` order table, `adding-facts-and-signal-checks.md` step 3), `.gitignore` unchanged (state under `runs/`).

**Acceptance Criteria:**
- Given the SQLite state, when a run completes, then run, Signals and facts are inserted, and tests prove UPDATE and DELETE fail on every state table and StatePort has no update/delete methods.
- Given a run in review, when `copilot finalise --run <id>` runs, then `final/` holds the four files with matching hashes, `review/` is gone, and state reports the run final.
- Given week 3 finalised and a week-4 run (real synthetic data), then the week-4 page labels Signals new/ongoing/closed and shows trends against week 3.

## Review Triage Log

### 2026-12-01 — Review pass
- verdicts: 41 findings — high 0, medium 9, low 22, false 5, maybe-false 5
- findings:
  - Blind Hunter:
  - `[medium]` `[defer]` State insert failure after folder written leaves an unfinalisable run — real; spec-accepted order, needs recovery design (deferred).
  - `[medium]` `[defer]` Crash/race between final/ write and finalisation row leaves run stuck — real; spec-accepted trade-off (deferred).
  - `[medium]` `[patch]` Earlier week can be finalised after a later week is final — fixed: finalise refuses with StaleComparisonError naming the later final run; fake and SQLite tests.
  - `[low]` `[patch]` `copilot finalise` traceback when review page missing — fixed: RunNotInReviewError (CopilotError).
  - `[low]` `[reject]` final/ directory itself stays writable — no code path writes into final/; chmod of the folder adds complexity and breaks temp cleanup; AC is met.
  - `[medium]` `[patch]` final/fact-registry.json drops sources, audience, derived_from — fixed: run_facts.fact_json stores full facts, written to fact-registry.json.
  - `[low]` `[reject]` Review page not hashed at record time — only a manual edit of the owner's own draft could change it; unlikely, guard adds surface.
  - `[low]` `[patch]` Migration version read outside the lock; read queries migrate — fixed the race (re-read under BEGIN IMMEDIATE); migrating on read is idempotent, rest rejected.
  - `[false]` `[reject]` detection_week fragile — SignalId pattern guarantees three-digit week parts at validation; malformed IDs cannot reach it.
  - `[low]` `[reject]` Test fakes differ from SQLite — SQLite paths now covered by real-state tests in test_finalise.py and bootstrap; a shared contract suite is extra machinery.
  - `[low]` `[reject]` Trends section marked incomplete on a finance gap / no failure note — consistent with other sections; the gap notice explains it.
  - `[low]` `[patch]` Money value vs change sign layout differ — fixed: `EUR +150.00` / `EUR -150.00`. Rounding of change from unrounded values is intended (one rounding at display).
  - `[low]` `[reject]` status-* CSS classes unstyled — the status word is shown in its own column; cosmetic.
  - `[low]` `[reject]` Removed Workstream drops from trends — rare config change; would add rows from stale config.
  - `[false]` `[reject]` Ongoing Signal anchors grow beyond current Citations — AD-6 says anchors accumulate; intended.
  - `[medium]` `[defer]` No way to correct a mistaken finalisation — needs owner decision (deferred).
  - Intent Alignment:
  - `[low]` `[defer]` run.json keeps status review after finalise — status derived in state per AD-4 (deferred for owner decision).
  - `[false]` `[reject]` Labels only in the Signal status section — the intent asks the Run Report to label each Signal; one list labelling every Signal, closed ones included, does that.
  - `[false]` `[reject]` Compares with latest final week before W, not literally W-1 — matches AD-4 "last week = latest final run record"; equals W-1 in normal use.
  - `[medium]` `[patch]` No end-to-end WeekAlreadyFinal test through SQLite — fixed: bootstrap test makes two week-4 runs, finalises one, second refused naming it.
  - `[maybe-false]` `[reject]` Run recorded after folder (not atomic) — duplicate of the deferred orphan-folder item.
  - Edge Case Hunter:
  - `[low]` `[patch]` Previous trend value formatted with current unit/currency — fixed: TrendRow carries previous_unit/previous_currency.
  - `[medium]` `[patch]` Finalising week W after a later week is final — same root cause as Blind Hunter row; fixed there.
  - `[medium]` `[defer]` record_finalisation fails after final/ written — same as deferred stuck-finalise item.
  - `[maybe-false]` `[reject]` Week finalised between stale check and insert — needs two concurrent finalises; single-user CLI; would only be low.
  - `[maybe-false]` `[reject]` final/ created empty between exists check and rename — concurrent finalise only; low.
  - `[low]` `[reject]` rmtree(review) failure after rename — disk/permission fault, unlikely; guard adds surface.
  - `[low]` `[patch]` Missing review page traceback — same as Blind Hunter row; fixed (RunNotInReviewError).
  - `[low]` `[patch]` --program not a simple name raises ValueError — fixed: UnknownProgramError, parametrised test.
  - `[low]` `[patch]` Migration race on a new database — same as Blind Hunter row; fixed.
  - `[low]` `[reject]` Database schema newer than code — no newer schema exists yet; guard for an undemonstrated state.
  - `[maybe-false]` `[reject]` Stored JSON fails to parse — only a hand-corrupted database; would be low.
  - `[medium]` `[defer]` record_run fails after folder written — same as deferred orphan-folder item.
  - `[low]` `[reject]` Finalise without --program migrates other Programs' databases — migrations are idempotent; one corrupt DB surfaces as StateError naming it.
  - `[low]` `[reject]` final/ directory writable — same as Blind Hunter row; rejected.
  - `[maybe-false]` `[reject]` _links is global best-first, not strictly in current order — the spec's own preference order (identical anchors, most shared, lowest ID) and its matrix row ("best match keeps the ID") describe best-first; no observed wrong outcome.
  - Verification Gap:
  - `[medium]` `[patch]` final/signals.json and fact-registry.json content never checked after a real finalise — fixed: week 7→8 bootstrap test asserts both files equal the run's history and registry.
  - `[medium]` `[patch]` No test finalises a run that had a previous final week — fixed: same test finalises week 8 after final week 7 and state reports it final.
  - `[low]` `[patch]` Missing review page traceback — same root cause; fixed.
  - `[medium]` `[defer]` Orphan run folder when record_run fails — same as deferred item.
  - `[low]` `[patch]` Previous value with wrong unit/currency — same root cause; fixed.

## Auto Run Result

**Summary:** Weeks now have memory. An append-only SQLite state per Program (`runs/<program>/state.sqlite3`, WAL, numbered migrations, triggers refusing UPDATE/DELETE) records every completed run with its Signals (new, ongoing, closed) and its full Fact Registry. Signal IDs continue from the previous final week through the existing link function. The Run Report gains a Signal status section (order 100) and a Trends section (order 150). `copilot finalise --run <id>` writes an immutable `final/` (Run Report, Fact Registry, Signals, manifest with SHA-256 hashes), deletes `review/` and records the finalisation, refusing unknown, already-final, same-week, stale and out-of-order finalisations.

**Files changed:**
- `domain/history.py` — Signal continuity (`continue_signals`), trend rows, stored-run types.
- `domain/facts.py` — `format_value` (extracted from `resolve_fact`), `format_change`.
- `domain/errors.py` — state and finalisation errors.
- `domain/run_report.py` — `ReportInputs.history`.
- `domain/report_section_signal_status.py`, `domain/report_section_trends.py` + partials — the two new sections.
- `ports/state.py`, `ports/run_store.py` — StatePort; `finalise_run`.
- `adapters/state_sqlite.py`, `adapters/state_migrations/0001_initial.sql` — SQLite state.
- `adapters/run_store_files.py` — writes `final/`.
- `application/finalise.py`, `application/weekly_run.py` — finalise use case; continuity and recording in the Weekly Run.
- `bootstrap/weekly_run.py`, `cli/main.py` — wiring and `copilot finalise`.
- `README.md`, `docs/run-report-sections.md`, `docs/adding-facts-and-signal-checks.md` — docs.
- Tests for each of the above.

**Review:** 41 findings. 15 rows patched (9 distinct fixes: out-of-order finalise, full Fact Registry in final/, two end-to-end test gaps, missing review page error, invalid --program error, trend unit/currency, money change layout, migration race). 4 items deferred (orphan folder on state failure, stuck finalise after crash, no correction of a mistaken finalisation, run.json status). Rejected rows and reasons are in the triage log.

**Follow-up review recommended:** true. Three medium entries were patched. The specific unverified risk is the rewritten migration runner in `adapters/state_sqlite.py`, which now splits SQL into statements with `sqlite3.complete_statement` to run everything in one transaction. It is tested, but no reviewer has read it.

**Verification:** `ruff format --check`, `ruff check`, `mypy` (strict), `lint-imports` (11 kept), `pytest` and `GITHUB_ACTIONS=true pytest`: all pass, 2394 tests, 99.31% coverage. A manual CLI run on the real synthetic data (week 7, finalise, finalise again refused, week 8) showed 2 new, 4 ongoing and 1 closed Signal, plus trends against week 7.

**Residual risks:** the deferred items above. A change in a trend is computed from unrounded values, so it can differ by 0.0001 from the difference of the two rounded values shown (for example CPI 0.8564 → 0.8805 shows +0.0240).

## Design Notes

Signal week in the ID records first detection, so detection week = the ID's week part (AD-6), with no extra column. Closed rows are stored with the run that closed them, so history is a plain query. Writing `final/` before the finalisation row means a crash leaves files but no row; retry then fails on the existing `final/` — accepted (single-user CLI) and noted.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports && uv run pytest && GITHUB_ACTIONS=true uv run pytest` -- expected: all pass.
