---
title: 'Story 5.8: The DM reports misses from the CLI'
type: 'feature'
created: '2026-12-02'
status: 'done'
baseline_revision: 'cdf551be069f22d30c959d2c753483993bfc8f5f'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: [oversized]
deferred:
  - summary: >-
      check_source_unchanged compares only dataset counts and data gaps, so a reloaded week with the same counts but changed records passes, and known items come from the new data.
    evidence: |-
      Same function the Follow-up Run uses (domain/followup.py). Settle it by storing a week fingerprint (hash of record IDs) on the run record and comparing it in both callers.
    location: >-
      src/delivery_copilot/domain/followup.py:109
    severity: medium (unverified)
  - summary: >-
      A miss on an old final run is refused when its source is unreachable or changed, even for the run's own Signal, Review Item or fact IDs, which need no reload.
    evidence: |-
      Cannot happen with the synthetic source (each week is regenerated identically). With a live connector (Jira, NFR-1) the week moves on; settle it by falling back to state-only known items when the reload fails or differs, with a notice.
    location: >-
      src/delivery_copilot/application/report_miss.py
    severity: medium (unverified)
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

### 2026-12-02 — Review pass
- verdicts: 37 findings — high 0, medium 5, low 21, false 5, maybe-false 6
- findings:
  - `[low]` `[reject]` (intent) Reading B: the count is not in an eval report document — the invocation scoped it to the `copilot eval` output until Story 4.5 creates `evals/report.md`; recorded in the intent contract.
  - `[maybe-false]` `[reject]` (intent) Reading C: a miss does not become a golden-set case — the invocation scoped "feed the eval set" to the count in eval output; turning misses into cases would only be low-severity scope growth now, and a later eval story owns the golden set.
  - `[false]` `[reject]` (intent) "My role" is hard-coded — only the DM uses the CLI in Phase 1 (AD-13); a Tech Lead channel (F5) builds its own command later.
  - `[false]` `[reject]` (intent) Any recorded run is accepted — the intent names "a run" with no status limit; review and final are both covered.
  - `[low]` `[reject]` (intent) The count is Program-wide, not tied to the evaluated weeks — stated in Design Notes (eval scopes hold no person entries); README now says so (see the README patch row).
  - `[medium]` `[patch]` (intent) No automated test chains the CLI command to the real reporter — grouped with the verification-gap keyword-contract row.
  - `[maybe-false]` `[reject]` (intent) "Missed by checks" is not checked against check entries on the same item — a person report means a person found it; matching it to a check entry would need a rule the story does not give, and would only change which count it lands in.
  - `[medium]` `[patch]` (edge) A failing DM state read after all repeats loses result.json — misses are now read before the repeats run; test added.
  - `[low]` `[reject]` (edge) EOF at the note prompt prints "Aborted!" — the same prompt pattern as `copilot override`; a DM at a terminal does not meet it, and the fix adds a new branch.
  - `[low]` `[reject]` (edge) Quarantined records are not known items — a quarantined record is already reported to the DM as quarantined, so it is not a miss of the checks; its ID may not even parse.
  - `[medium]` `[patch]` (edge) Facts added by a Follow-up Run are not known items — the handler now adds the run's Follow-up fact IDs; domain and handler tests added.
  - `[low]` `[reject]` (edge) A repeated report double-counts — append-only by design (AD-4), like Overrides; a dedupe rule is new behaviour the story does not ask for.
  - `[low]` `[reject]` (edge) An unparsable stored entry raises ValidationError — the same as every existing state read; only a future schema change could cause it.
  - `[low]` `[patch]` (edge) "Read only" overstates it: opening an existing state may switch on WAL and migrate — docstrings and README reworded to "never writes an entry and creates no state".
  - `[maybe-false]` `[defer]` (edge) `check_source_unchanged` compares counts and gaps only — the same check the Follow-up Run uses; a stronger week fingerprint belongs to both callers. See deferred.
  - `[low]` `[reject]` (edge) Non-CopilotError exceptions bypass the one-Error-line contract — grouped with the EOF and ValidationError rows above.
  - `[medium]` `[patch]` (verification gap) CLI-to-reporter keywords tested only against a spy — CLI test through `create_app` with the real `report_miss_weekly` (in-process source) and `--program --runs-dir` added.
  - `[low]` `[reject]` (verification gap) The eval's default runs dir is not pinned by a test — one-line default; the filed disposition was defer, and a test needs monkeypatching module globals.
  - `[low]` `[patch]` (verification gap, other) A failing state read throws away a finished eval — grouped with the edge row above.
  - `[low]` `[patch]` (verification gap, other) "Read only" is not strictly true — grouped with the wording row above.
  - `[low]` `[patch]` (verification gap, other) `test_default_evaluator_runs_a_week_into_the_given_eval_root` reads the repo's real `runs/` — it now passes `--runs-dir` under tmp_path.
  - `[low]` `[reject]` (blind) `person_caught_errors` is not on `ErrorLogPort` as the Code Map said — moved off on purpose: the eval read happens in the composition root (bootstrap may use adapters), and the port change forced edits to six shared test fakes that parallel stories also edit; no caller depends on the port.
  - `[low]` `[patch]` (blind) The SM-C3 count ignores the evaluated seed and weeks — grouped with the intent Program-wide row; README now says it is Program-wide.
  - `[low]` `[reject]` (blind) result.json does not record the runs dir — adds a field for a case the DM does not meet; the console prints it with the command.
  - `[low]` `[reject]` (blind) "Nothing read" and "zero misses" look the same — a new state_found signal is new surface; README tells which `--runs-dir` to pass.
  - `[medium]` `[patch]` (blind) A state failure after the repeats loses the eval — grouped with the edge row above.
  - `[low]` `[patch]` (blind) Quarantined and Follow-up items cannot be named — Follow-up part patched; quarantined part rejected as above.
  - `[maybe-false]` `[defer]` (blind) The source check blocks reports on old final runs whose source moved on — the synthetic source returns the same week every time, so it cannot happen today; a real connector (NFR-1) could. See deferred.
  - `[low]` `[reject]` (blind) Duplicate reports inflate SM-C3 — duplicate of the edge row.
  - `[false]` `[reject]` (blind) The note skips the "no personal names" rule — the rule is that the entry records the reporter's role, not her name; the note is the DM's own text in her own state, never logged, and name screening of free text is not reliable.
  - `[low]` `[reject]` (blind) The type is checked only after the note prompt — reordering needs a partial parse; `--note` avoids the prompt.
  - `[low]` `[reject]` (blind) The error-type rule is written twice, and a missing type gets the not-reportable message — the validator guards direct model use, the pre-check gives the clear CLI message, both read one tuple; the CLI option is required, so a missing type never reaches it.
  - `[false]` `[reject]` (blind) Parsing every entry then filtering is a problem — one Program's Error Log is small (tens of entries per week); no named harm.
  - `[maybe-false]` `[reject]` (blind) "Human finds reach the eval set" is not delivered — duplicate of intent Reading C.
  - `[false]` `[reject]` (blind) The read-only claim is untested — the no-state case is tested (nothing created); the wording no longer claims more.
  - `[low]` `[reject]` (blind) A closed stdin at the note prompt prints "Aborted!" — duplicate of the edge EOF row.
  - `[maybe-false]` `[patch]` (blind) README lacks the source requirement and Program-wide note — both sentences added.

## Design Notes

Why reload the week: a miss is often about something the copilot never flagged (a data defect on an unreferenced Work Item), so the run's Signals alone are too narrow. The Follow-up Run already reloads the run's week from its recorded source and refuses a changed week; the same check keeps "known item" honest.

Why read the DM's state in the eval: eval runs use fresh throwaway state (AD-4), where no person ever reports. SM-C3 is about the DM's real Error Log, so the eval reads it read-only, Program-wide, with `--runs-dir` (default `runs/`).

## Verification

**Commands:**
- `uv run ruff format --check .` / `uv run ruff check .` / `uv run mypy` / `uv run lint-imports` -- clean.
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- all pass, coverage thresholds hold.

**Manual checks:**
- `uv run python scripts/demo_fake_run.py --week 5`, then `uv run copilot report-miss --runs-dir runs/demo --run <id> --type wrong_speaker --item TR-05-2-U02 --note "..."`, then `uv run copilot eval --seed dev --weeks 5-5 --code-only --runs-dir runs/demo` shows a count of 1.

## Auto Run Result

Status: done

**Summary:** `copilot report-miss --run <id> --type <error type> --item <ID> [--note] [--program] [--runs-dir]` lets the DM log an error the checks missed. The arguments become one typed `ReportMissCommand` (AD-13) handled by one application handler (`handle_report_miss`). A blank note is refused (the CLI asks for one when `--note` is missing). Only the 9 types a person can see are accepted. The item must be a record of the run's week (reloaded from its own source, refused if changed), a Signal, a Review Item, a fact or a Follow-up fact of the run. The handler appends one Error Log entry: `caught_by = person`, `found_by = Delivery Manager` (role only), `source_refs = (item,)`, a code-written detail and the DM's note in the new `note` field. Runs in review and final runs are both accepted; the run folder is never touched. `copilot eval` reads the DM's person-caught entries once before any run (`--runs-dir`, default `runs/`) and prints `Errors caught by people, missed by checks (SM-C3): N` with a per-type breakdown after the repeats, and stores `human_caught` in `result.json`. `evals/report.md` comes with Story 4.5.

**Files:** contracts `error_log.py` (`note`); domain `miss_reports.py` (command, reportable types, known items, entry), `errors.py` (3 errors); application `report_miss.py` (handler); ports `state.py` (`MissReportStatePort`); adapters `state_sqlite.py` (`person_caught_errors`); bootstrap `report_miss.py` (`report_miss_weekly`, `reported_misses`); cli `report_miss.py` + registration and `eval --runs-dir` in `main.py`; evals `human_caught.py`, `command.py`, `result.py` (additive); README; tests per module.

**Review:** 37 findings (high 0, medium 5, low 21, false 5, maybe-false 6). Patched 5 entries: medium 3 (state read moved before the repeats; Follow-up facts are known items; CLI test through the real composition root), low 2 (hermetic default-evaluator test; "read only" wording and README notes). Deferred 2 (medium, unverified): `check_source_unchanged` compares counts only; a changed or unreachable source blocks misses on old runs (cannot happen with the synthetic source). Rejected the rest with reasons in the triage log (duplicates allowed by append-only design, EOF prompt pattern shared with `override`, quarantined records, Program-wide count by design, port placement kept off `ErrorLogPort` to avoid churn in shared test fakes).

**Follow-up review recommended: true.** Three medium entries were patched. Unverified risk: the known-item check depends on reloading the week from the run's source; with a live connector (post-MVP) old final runs may refuse misses (deferred).

**Verification:** ruff format/check clean; mypy strict clean (420 files); lint-imports 11 kept; pytest 3829 passed, 99.44% coverage; `GITHUB_ACTIONS=true` pytest 3829 passed. Manual: demo week 6 in a scratch runs folder, `report-miss --type internal_financial_leak --item margin_vs_plan.program` recorded; `--type typo` and `--item WI-NOPE` refused with one `Error:` line; `copilot eval --seed dev --weeks 6-6 --code-only --runs-dir <that folder>` printed SM-C3: 1 (internal_financial_leak: 1).

**Residual risks:** the SM-C3 count is Program-wide and lifetime, not limited to the evaluated weeks; duplicate reports are counted twice (append-only, no retraction); opening an existing state may apply pending migrations, as every command does.

