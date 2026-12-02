---
title: 'Story 5.8: The DM reports misses from the CLI'
type: 'feature'
created: '2026-12-02'
status: 'in-review'
baseline_revision: 'cdf551be069f22d30c959d2c753483993bfc8f5f'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: [oversized]
deferred: []
---

<intent-contract>

## Intent

**Problem:** Checks write Error Log entries with `caught_by = check`, but the DM has no way to log an error the checks missed, so SM-C3 (errors caught by people but missed by checks) cannot be counted and human finds never reach the eval set (FR-45, AD-17).

**Approach:** A `copilot report-miss` CLI command takes a run, an error type, the affected item and a note, validates them into one typed command (AD-13) and hands it to one application handler. The handler checks the run, the error type and the item against what the run knows, then appends one Error Log entry with `caught_by = person` and `found_by = Delivery Manager` (AD-4). `copilot eval` prints, as its own line and in `result.json`, how many person-caught entries the Program's Error Log holds, by error type.

## Boundaries & Constraints

**Always:**
- One typed command `ReportMissCommand` (run ID, error type, item ID, note) built by `parse_report_miss_command(raw)`; the CLI builds it, a later Slack channel would build the same one.
- Reportable error types are the AD-17 types plus the person checks: `wrong_citation`, `wrong_speaker`, `unsupported_claim`, `internal_financial_leak`, `number_mismatch`, `injection_suspected`, `data_defect_missed`, `person_named`, `person_evaluated`. Guard and runtime types (tool, path, turn, budget, failed call) are refused: a person does not report those.
- The affected item must be known to the run: a record ID of the week reloaded from the run's own source (`record_ids`, which also adds the run's Signal IDs), a Review Item target ID, or a fact ID of the run. The reloaded week must equal the run's record (`check_source_unchanged`).
- A miss can be reported on a run in review or a final run (errors are often found after SteerCo); nothing in the run folder is written or changed.
- The entry: `error_type`, `source_refs = (item_id,)`, `found_by = "Delivery Manager"` (role only, never a name), `caught_by = person`, `detail` written by code, the DM's note in a new optional `note` field of `ErrorLogEntry`, `recorded_at` from the Clock.
- A blank or missing note is refused; without `--note` the CLI asks for one, like the Override reason.
- Any refusal writes nothing and ends with one `Error: ...` line on stderr and exit code 1.
- The eval reads the DM's state read-only (no database created) through a collaborator wired by the CLI; `evals` never imports adapters. The count is a separate line after the repeats: `Errors caught by people, missed by checks (SM-C3): N` plus a per-type breakdown, and `EvalResult.human_caught` in `result.json`. `evals/report.md` comes with Story 4.5; until then the count lives in the `copilot eval` output.
- CLI text that tests check is compared as plain text (Typer colours output on CI).

**Never:**
- No model call; tests use fakes and the in-process MCP source only.
- No personal names anywhere: the role only; the note is not written to logs.
- No UPDATE or DELETE on state; no change to how checks write entries or to the eval's fresh state scopes (AD-4).
- No Run Report change; no pattern counting or rule suggestions (FR-36, later); no Tech Lead/Slack channel.
- Shared files (`cli/main.py`, `evals/command.py`, `evals/result.py`, `ports/state.py`, `adapters/state_sqlite.py`) get additive edits only (Story 6.3 edits the eval output in parallel).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Happy path | run in review; `--type wrong_speaker --item TR-05-2-U02 --note "..."` | one entry, caught_by person, found_by Delivery Manager, source_refs [item]; prints `Miss recorded on run <id>: wrong_speaker on TR-05-2-U02 (caught by person, Delivery Manager).` | none |
| Final run | run finalised | entry recorded; run folder untouched | none |
| Fact item | `--item margin_vs_plan.program` | recorded | none |
| Unknown type | `--type typo` or `budget_exhausted` | nothing written, exit 1, message lists the reportable types | `InvalidMissReportError` |
| Unknown item | `--item WI-NOPE` | nothing written, exit 1, `WI-NOPE is not a record, Signal, Review Item or fact of run <id>; nothing was recorded` | `UnknownMissItemError` |
| Missing note | no `--note`, empty prompt answer | nothing written, exit 1 | `MissingNoteError` |
| Unknown run | run not in state | nothing written, exit 1 | `UnknownRunError` |
| Source changed | reloaded week differs from the record | nothing written, exit 1 | `SourceChangedError` |
| Eval count | DM state holds 2 person entries and 3 check entries for PRG-ERP | eval prints `Errors caught by people, missed by checks (SM-C3): 2` and the types; result.json has `human_caught` | none |
| Eval, no state | no DM state for the Program | prints `...: 0`; nothing created | none |

</intent-contract>

## Code Map

- `src/delivery_contracts/error_log.py` -- `ErrorType`, `CaughtBy`, `ErrorLogEntry`; add `note: Text | None = None`.
- `src/delivery_copilot/domain/override_commands.py` -- pattern: typed command, `require_reason`, `_problems` (field errors without values).
- `src/delivery_copilot/domain/overrides.py:52` -- `DM_ROLE = "Delivery Manager"`; reuse.
- `src/delivery_copilot/domain/errors.py` -- `CopilotError` hierarchy (`MissingReasonError`, `InvalidOverrideError`, `UnknownRunError`); add `MissingNoteError`, `InvalidMissReportError`, `UnknownMissItemError`.
- `src/delivery_copilot/domain/number_checks.py:137` -- `record_ids(snapshot, signals)`: every `*_id` of valid records plus Signal IDs.
- `src/delivery_copilot/domain/followup.py:109` -- `check_source_unchanged(record, snapshot)`.
- `src/delivery_copilot/application/followup.py:216-221` -- pattern: `state.stored_run`, `source_factory(record.source).load_week(...)` (async), `SourceFactory`.
- `src/delivery_copilot/ports/state.py` -- `ErrorLogPort` (`record_error`, `error_log`), `StatePort` (`stored_run`, `review_items`); add `person_caught_errors(program_id)` to `ErrorLogPort`.
- `src/delivery_copilot/adapters/state_sqlite.py:252` -- `error_log` via `_existing` (no database created); add `person_caught_errors` the same way. Test fakes of the port: grep `tests` for `def error_log(`.
- `src/delivery_copilot/bootstrap/weekly_run.py` -- `build_source`, `program_for_run`, `DEFAULT_RUNS_DIR`; new `bootstrap/report_miss.py` reuses them.
- `src/delivery_copilot/cli/override.py` -- pattern for a command module with prompt and `Error:` handling; `cli/main.py` `create_app` gains `reporter` and registers the command; `evaluate` gains the misses reader.
- `evals/command.py` -- `EvalCollaborators`, `_report`, `_run`; `evals/result.py` -- `EvalResult`.
- `tests/delivery_copilot/cli/test_main.py`, `tests/delivery_copilot/application/test_followup.py`, `tests/evals/test_command.py` -- fakes and plain-text comparison patterns; in-process MCP source in bootstrap tests.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/error_log.py` -- add `note` field -- the DM's text has a home; `detail` stays code-written.
- `src/delivery_copilot/domain/miss_reports.py` -- `REPORTABLE_ERROR_TYPES`, `ReportMissCommand`, `parse_report_miss_command`, `known_items(snapshot, stored, review_items)`, `missed_error_entry(command, program_id, recorded_at)` -- typed command and pure rules.
- `src/delivery_copilot/domain/errors.py` -- three new errors.
- `src/delivery_copilot/application/report_miss.py` -- `async handle_report_miss(command, *, program_id, state, source_factory, clock) -> ErrorLogEntry` -- one handler (AD-13).
- `src/delivery_copilot/ports/state.py`, `adapters/state_sqlite.py` -- `person_caught_errors(program_id)`, read-only.
- `src/delivery_copilot/bootstrap/report_miss.py` -- `report_miss_weekly(...)` and `reported_misses(program_id, runs_dir)`.
- `src/delivery_copilot/cli/report_miss.py` + `cli/main.py` -- `copilot report-miss --run --type --item [--note] [--program] [--runs-dir]`; `copilot eval --runs-dir`.
- `evals/human_caught.py` -- `HumanCaughtCount`, `count_human_caught(entries)`, `human_caught_lines(count)`; `evals/command.py`, `evals/result.py` additive wiring.
- Tests mirroring each file (I/O matrix rows), README command list.

**Acceptance Criteria:**
- Given a recorded run, when `copilot report-miss` runs with a reportable error type, a known item and a note, then exactly one Error Log entry is appended with `caught_by = person`, `found_by = Delivery Manager` and the item in `source_refs`.
- Given the state database, when the new entry is updated or deleted by SQL, then it aborts (existing triggers, asserted).
- Given person-caught and check-caught entries in a Program's state, when `copilot eval` runs for that Program, then the output shows the person-caught count separately with its types, and `result.json` holds the same count.

## Spec Change Log

## Review Triage Log

## Design Notes

Why reload the week: a miss is often about something the copilot never flagged (a data defect on an unreferenced Work Item), so the run's Signals alone are too narrow. The Follow-up Run already reloads the run's week from its recorded source and refuses a changed week; the same check keeps "known item" honest.

Why read the DM's state in the eval: eval runs use fresh throwaway state (AD-4), where no person ever reports. SM-C3 is about the DM's real Error Log, so the eval reads it read-only, Program-wide, with `--runs-dir` (default `runs/`).

## Verification

**Commands:**
- `uv run ruff format --check .` / `uv run ruff check .` / `uv run mypy` / `uv run lint-imports` -- clean.
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- all pass, coverage thresholds hold.

**Manual checks:**
- `uv run python scripts/demo_fake_run.py --week 5`, then `uv run copilot report-miss --runs-dir runs/demo --run <id> --type wrong_speaker --item TR-05-2-U02 --note "..."`, then `uv run copilot eval --seed dev --weeks 5-5 --code-only --runs-dir runs/demo` shows a count of 1.
