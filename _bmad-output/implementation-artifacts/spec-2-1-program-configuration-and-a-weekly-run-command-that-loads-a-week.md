---
title: 'Story 2.1: Program configuration and a Weekly Run command that loads a week'
type: 'feature'
created: '2026-11-27'
status: 'done'
baseline_revision: 'ca2146f4788b43d5c3d5549dc93bf985d667ad80'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md'
warnings: [oversized]
deferred:
  - summary: >-
      Default config and runs folders resolve from the source checkout (Path(__file__).parents[3]).
    evidence: |-
      Correct for the editable `uv run` install this project uses; a non-editable wheel would point inside site-packages. Switch to cwd-relative defaults or an env override if the package is ever installed elsewhere.
    location: >-
      src/delivery_copilot/bootstrap/weekly_run.py
    severity: low
  - summary: >-
      run.json does not record the source module and args (seed) or a hash of the Program config.
    evidence: |-
      Needed to tell which data and settings produced a run; add when Story 2.9 moves run records into StatePort.
    location: >-
      src/delivery_copilot/domain/runs.py
    severity: low
---

<intent-contract>

## Intent

**Problem:** Nothing can start a Weekly Run yet: there is no Program config, no SourcePort client for the read-only MCP server, no run folder and no `copilot` command (FR-9, NFR-3, AD-11, AD-14). Story 3.3 also left the tracer, log redaction and run ID unwired.

**Approach:** One Pydantic `ProgramConfig` schema in `delivery_contracts`, loaded from `config/programs/<program_id>.toml` with `tomllib`. A Typer `copilot run --program <id> --week <n> [--request "<preset>"]` calls the composition root, which loads config first, builds the MCP stdio SourcePort adapter, a file RunStorePort, the system Clock and the tracer, and runs the application's `start_weekly_run` use case: check Program and week against the source, load and validate the week (quarantine counted, failed operations become data gaps), then write `runs/<program>/<run_id>/review/` plus a `run.json` run record holding the request.

## Boundaries & Constraints

**Always:**
- Config: one schema, `extra="forbid"`; an invalid config raises `ProgramConfigError` whose message names the file and each failing field path (e.g. `thresholds.workstream_overspend`), before any source is built or read. Decimal thresholds accept TOML ints, floats (converted via `str`) and strings, never bools.
- Config holds Workstreams, sources, thresholds (Workstream overspend 0.15, Alert burn ratio 1.5), risk matrix bands (1–3 Low, 4–9 Medium, 10–12 Elevated, 15–16 High, 20–25 Critical) with the any-5 → at least High rule, Earned Value crediting rule (`0/100` default, or `50/50`) and model roles (reusing `ModelRoles`).
- No caller string becomes a path: the Program ID is matched against the stems of `*.toml` files in the config folder; the run folder is built from the validated config `program_id` and the code-made `run_id`, both checked against a simple-name pattern and checked to resolve inside the runs root.
- `run_id` = `<week:02d>-<UTC timestamp %Y%m%dT%H%M%SZ>` from the injected Clock (pure domain function). Folder already present → refused, never overwritten.
- Application imports only ports, domain and contracts; only `bootstrap` constructs adapters; the CLI never imports adapters (import-linter).
- Source adapter: MCP `Client` over stdio running `sys.executable -m <module> <args>` (default inherited env of the MCP SDK, so no secrets pass to the child). Each week operation failing (error reply, timeout, connection failure), a missing dataset, or a list dataset that is not a list becomes a `SourceGap` (operation, datasets, fixed reason text, never source text); records go through `validate_records`, quarantine counted per dataset.
- Tracer built with `build_tracer(run_id, env)` after the Program and week are accepted, flushed at the end even on failure; CLI logging installs `install_log_redaction(build_redactor(env))`.
- Secrets/env read only in `bootstrap`; tests pass explicit `env={}`.
- TDD: each behaviour's test seen failing first; no network in tests (in-process MCP server or stdio subprocess only).

**Never:**
- No StatePort/SQLite (run records go into StatePort in Story 2.9), no Run Report HTML or cost display (2.2), no data-gap rendering (2.2), no facts or Signals, no `finalise` command (2.9), no `--seed`/held-out behaviour (4.1), no interpretation of the request (3.8), no disabled-source switch (2.2).
- No edits to `sprint-status.yaml`; no new sub-packages (flat modules only).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Happy path | `copilot run --program PRG-ERP --week 3 --request "Weekly cut"` | `runs/PRG-ERP/03-<ts>/review/` and `run.json` with run_id, program, week, request, status `review`, per-dataset valid/quarantined counts, no gaps; exit 0 and a summary line naming the folder | — |
| No request | same without `--request` | `run.json` has `"request": null` | — |
| Unknown Program | `--program PRG-NOPE` (or `../x`) | exit 1, message names the ID and the configured Programs; no run folder | `UnknownProgramError` |
| Configured but not served | config for a Program the source does not list | exit 1, clear message; no run folder | `UnknownProgramError` |
| Week out of range | `--week 0` or `--week 11` (Program has 10) | exit 1, message gives the range 1–10; no run folder | `WeekOutOfRangeError` |
| Invalid config | e.g. `workstream_overspend = -1`, unknown key, bad band layout, broken TOML | exit 1, message names file and field; source never built | `ProgramConfigError` |
| Blank request | `--request "  "` | exit 1, "request must not be blank"; no folder | `ValueError` → message |
| Malformed records | source returns one invalid Work Item | run created; that dataset's `quarantined_count` = 1 | quarantined, logged |
| Failing operation | a tool returns an error or times out | run created; `gaps` lists the operation and its datasets | gap, warning logged |
| Source cannot start | listing Programs fails | exit 1, "source ... unavailable"; no folder | `SourceUnavailableError` |
| Same second twice | run folder exists | refused, no overwrite | `RunFolderExistsError` |

</intent-contract>

## Code Map

- `src/delivery_contracts/model_roles.py` -- `ModelRoles`, `AgentRole`; reuse inside the config; docstring says it moves into Program config in 2.1.
- `src/delivery_contracts/base.py` -- `ContractModel`, `SourceId`, `Text`, `ExactDecimal` (rejects floats; config needs its own float-tolerant decimal).
- `src/delivery_contracts/source.py` -- `SourceOperation`, `OPERATION_DATASETS`, `WEEK_OPERATIONS`, `DATASET_MODELS`, `OBJECT_DATASETS`, `PROGRAMS_DATASET`: the adapter's whole vocabulary.
- `src/delivery_contracts/boundary.py` -- `validate_records`, `ValidationResult` (PEP 695, covariant), `QuarantinedRecord`.
- `src/mcp_delivery_data/server.py` -- server under test; `create_server()` for in-process tests; refuses unknown Program and weeks outside 1..weeks; module `mcp_delivery_data.server`, flag `--seed`.
- `tests/test_source_contract.py` -- shows `Client(create_server())`, `Client(StdioServerParameters(...))`, `call_tool`, `is_error`, `structured_content`.
- `src/delivery_copilot/bootstrap/tracing.py` -- `build_tracer`, `build_redactor`, `install_log_redaction` to wire.
- `src/delivery_copilot/ports/trace.py` -- `TracePort` (`flush`).
- `src/mcp_delivery_data/data/42/` -- committed seed: Program `PRG-ERP`, 10 weeks, Workstreams WS-FIN, WS-INT, WS-SCM, WS-TST.
- `pyproject.toml` -- import-linter contracts (AD-2), add `[project.scripts] copilot`, deps `typer==0.29.1` (added), `anyio`.
- `tests/conftest.py` -- secret guard fails any read of a secret name from `os.environ`; network guard.
- `tests/test_skeleton.py` -- forbids new sub-packages.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/program_config.py` -- `ProgramConfig` and parts (`WorkstreamConfig`, `SourceConfig`, `Thresholds`, `RiskBand`, `RiskMatrix`, `EarnedValue`), band validator (ordered, non-overlapping, every achievable 1–5 × 1–5 product in exactly one band, unique levels, any-5 level known), single source for Phase 1 -- AC1.
- `config/programs/PRG-ERP.toml` -- committed development config with the PRD defaults and AD-9 roles.
- `src/delivery_copilot/domain/errors.py` -- `CopilotError` base and `ProgramConfigError`, `UnknownProgramError`, `WeekOutOfRangeError`, `SourceUnavailableError`, `RunFolderExistsError`.
- `src/delivery_copilot/domain/runs.py` -- `make_run_id`, `SourceGap`, `DatasetLoad`, `WeekSnapshot`, `RunRecord`.
- `src/delivery_copilot/ports/clock.py`, `ports/source.py`, `ports/run_store.py` -- `Clock`, `SourcePort` (async `list_programs`, `load_week`), `RunStorePort` (`create_run(record) -> Path`).
- `src/delivery_copilot/adapters/clock.py` -- `SystemClock` (UTC).
- `src/delivery_copilot/adapters/config_toml.py` -- `load_program_config(config_dir, program_id)`.
- `src/delivery_copilot/adapters/source_mcp.py` -- `McpSource` with an injected client factory and `stdio` constructor.
- `src/delivery_copilot/adapters/run_store_files.py` -- `FileRunStore`.
- `src/delivery_copilot/application/weekly_run.py` -- `start_weekly_run` use case returning `StartedRun`.
- `src/delivery_copilot/bootstrap/weekly_run.py` -- `configure_logging`, `run_weekly` composition root.
- `src/delivery_copilot/cli/main.py`, `cli/__main__.py` -- `create_app(...)`, module-level `app`, `run` command.
- `.gitignore` -- ignore `/runs/` (recorded demo runs come in Epic 7).
- Tests mirroring each module, plus a CLI subprocess end-to-end test.

**Acceptance Criteria:**
- Given the committed config, when `copilot run --program PRG-ERP --week 3` runs against the real stdio MCP server, then a run folder with `review/` and a `run.json` showing zero quarantined records and no gaps exists, and the command exits 0.
- Given an invalid config, when the run starts, then it fails naming the field and the source factory is never called.
- Given unknown Program or out-of-range week, when the run starts, then it fails clearly and the runs root holds no run folder.
- Given `--request "<preset>"`, then `run.json` stores it verbatim; the code never reads it otherwise.
- Given a run, then the tracer is built with that run's `run_id` and flushed.

## Spec Change Log

## Review Triage Log

### 2026-11-28 — Review pass
- verdicts: 37 findings — high 0, medium 5, low 21, false 11, maybe-false 0
- findings:
  - `[medium]` `[patch]` (verification-gap) Mid-session `load_week` failure, session timeout and `_failure_reason` group handling untested — added tests for kept datasets plus pending-only gaps, a session-budget TIMEOUT, all-timeout versus mixed groups, and a programming error propagating.
  - `[false]` `[reject]` (intent) Week range is taken from the source, not the generator — that matches the AC's "generated range". The source serves exactly the generated weeks.
  - `[low]` `[patch]` (intent) The installed `copilot` script is never exercised — added a `<venv>/copilot --help` test.
  - `[low]` `[reject]` (intent) Invalid config is not fed through the CLI end to end — the bootstrap test proves the error and that the source factory is never called. The CLI only prints `CopilotError`. Adding another subprocess test buys little.
  - `[low]` `[reject]` (intent) A quarantined count above zero is never seen end to end — the adapter tests cover the count and the record copies it. Planting bad data in the committed seed is out of scope.
  - `[false]` `[reject]` (intent) The CLI exposes no clock — that is by design. The Clock is injected at the application and bootstrap layers, where tests pin it.
  - `[low]` `[patch]` (intent) The end-to-end "no run folder" assertion was too weak — it now requires the runs dir to be missing or empty.
  - `[low]` `[reject]` (intent) "Only bootstrap constructs adapters" is enforced only as "cli does not import adapters" — this is the existing import-linter contract from Story 1.1, so it predates this story. Application, agents and hooks are already forbidden from importing adapters.
  - `[low]` `[patch]` (intent) The any-5 rule is stored, never applied — removed the misleading `RiskMatrix.level_for`. Banding with the rule is Story 2.7.
  - `[false]` `[reject]` (intent) Config-held week range — the intent does not ask for it.
  - `[false]` `[reject]` (intent) Named presets — PRD UJ-1 and Story 3.8 define the request as free text.
  - `[low]` `[reject]` (edge) `RuntimeError` from the client on an output-schema mismatch — the server declares no output schema for its dict replies, so it is unlikely in practice. Catching it would add a guard for a state we have not shown.
  - `[medium]` `[patch]` (edge) A failure inside `_validate_reply` could leave a dataset both loaded and a gap — validation now goes into a per-operation dict, merged only after it succeeds. The outer handler catches only transport errors.
  - `[low]` `[reject]` (edge) Records with another `program_id` or a later week — the source contract test pins the server to the requested week and Program. Re-checking client-side is Story 2.2-plus hardening.
  - `[low]` `[reject]` (edge) A quarantined Program record gives a misleading "not served" message — `validate_records` already logs each quarantined record. This is rare and the fix adds a branch.
  - `[low]` `[reject]` (edge) A crash between mkdir and the `run.json` write leaves an orphan folder — rare, and the fix adds rollback complexity.
  - `[low]` `[reject]` (edge) `OSError` from the run store shows a traceback — rare (an unwritable runs dir). Mapping it would add a new error type.
  - `[medium]` `[patch]` (edge) A pydantic `ValidationError` caught as `ValueError` could echo input — added `InvalidRequestError(CopilotError)`, and the CLI now catches only `CopilotError`.
  - `[low]` `[patch]` (edge) `timeout_seconds = true` was accepted — bools are now refused, with a test.
  - `[medium]` `[patch]` (edge) Threshold bounds — `workstream_overspend` is now ≤ 1 and `alert_burn_ratio` ≥ 1, with tests.
  - `[low]` `[defer]` (edge) Default dirs resolve from the source checkout (`parents[3]`) — fine for the editable `uv run` install this project uses. Revisit if a wheel is ever shipped.
  - `[false]` `[reject]` (edge) Same-second run ID clash — the matrix row says it is refused, never overwritten. That is the intended behaviour.
  - `[false]` `[reject]` (edge) A whitespace request should be stored verbatim — the matrix row says a blank request is refused.
  - `[low]` `[patch]` (blind) The any-5 rule is not applied — same root cause as the intent row above. `level_for` was removed.
  - `[low]` `[patch]` (blind) Some transport errors skip the per-operation handling — one shared `TRANSPORT_ERRORS` tuple now covers the extra anyio errors and `ExceptionGroup`.
  - `[medium]` `[patch]` (blind) The broad `except Exception` hides bugs as gaps — same root cause as the edge `_validate_reply` row. Only transport errors are caught now.
  - `[false]` `[reject]` (blind) Invalid Program records dropped without a log or count — `validate_records` logs every quarantined record and the batch count.
  - `[false]` `[reject]` (blind) The end-to-end test could send traces over the network — `pytest_configure` removes every `.env.example` name from the real environment before any subprocess starts, so the child has no Langfuse keys.
  - `[low]` `[defer]` (blind) Default folders break for an installed wheel — same root cause as the edge `parents[3]` row.
  - `[low]` `[reject]` (blind) Config Workstreams are not checked against the source — not in the AC. Story 2.4 uses the Workstreams and can compare them then.
  - `[false]` `[reject]` (blind) No upper bound on thresholds — fixed under the edge row above (counted as patched there). The finding itself is a duplicate, not an extra defect.
  - `[low]` `[reject]` (blind) The run folder is not atomic — same as the edge orphan-folder row.
  - `[low]` `[defer]` (blind) `run.json` lacks source args and a config hash for reproducibility — useful once StatePort stores run records (Story 2.9).
  - `[low]` `[patch]` (blind) The CLI's `except ValueError` is too wide — same root cause as the edge `ValidationError` row.
  - `[low]` `[patch]` (blind) A bad week starts the source before it is refused — `--week` now has `min=1`, with a test.
  - `[false]` `[reject]` (blind) Missing error-path tests and `flush` replacing the original error — the TracePort contract says `flush` never raises. `RunFolderExistsError` is a `CopilotError` covered by the generic CLI catch. `SourceUnavailableError` happens before any tracer exists.
  - `[false]` `[reject]` (blind) Spec and docs unfinished — the triage log is written in this step. Docs were added under the README row: a "Run a week" section, applied with the patches (hard-coded dataset count also fixed). The typing (`Callable[...]`) and `SourceId`-for-args notes are cosmetic, so they were rejected.

## Design Notes

Run record lives in the run folder (`run.json`) until Story 2.9 adds StatePort; 2.9 inserts it there. `run_id` is made in the application from the Clock before the tracer exists, so the application takes a `tracer_factory: Callable[[str], TracePort]`.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports && uv run pytest` -- expected: all pass, coverage gates hold.
- `uv run copilot run --program PRG-ERP --week 3 --runs-dir <tmp>` -- expected: exit 0, folder printed.

## Auto Run Result

Status: done

**Summary:** `copilot run --program <id> --week <n> [--request "..."]` loads a Program config (`config/programs/<id>.toml`, one `ProgramConfig` schema in `delivery_contracts`), checks the Program and week against the read-only MCP source, loads and validates the week (quarantine counted, failed operations recorded as data gaps), and creates `runs/<program>/<run_id>/review/` with a `run.json` run record holding the request. The composition root wires the tracer (built with the run ID, flushed at the end) and log redaction.

**Files changed:**
- `src/delivery_contracts/program_config.py`: the Program config schema, with Workstreams, the source, thresholds, risk bands with the any-5 level, the EV rule and model roles.
- `config/programs/PRG-ERP.toml`: the committed development config.
- `src/delivery_copilot/domain/errors.py`, `domain/runs.py`: error types, `make_run_id`, `SourceGap`, `WeekSnapshot` and `RunRecord`.
- `src/delivery_copilot/ports/clock.py`, `ports/source.py`, `ports/run_store.py`: the Clock, SourcePort and RunStorePort.
- `src/delivery_copilot/adapters/clock.py`, `config_toml.py`, `source_mcp.py`, `run_store_files.py`: the system clock, the TOML loader, the MCP stdio client and the run folder writer.
- `src/delivery_copilot/application/weekly_run.py`: the `start_weekly_run` use case.
- `src/delivery_copilot/bootstrap/weekly_run.py`: the composition root and logging setup.
- `src/delivery_copilot/cli/main.py`, `cli/__main__.py`: the Typer `copilot` app.
- `pyproject.toml`, `uv.lock`: typer 0.29.1, anyio and the `copilot` script.
- `.gitignore`: ignores `/runs/`.
- `README.md`: a "Run a week" section.
- `model_roles.py`: a docstring update.
- Tests mirror each module, including a CLI subprocess end-to-end test.

**Review:**
- 37 findings.
- 13 patched rows (5 medium, 8 low), 3 deferred rows (2 deferred entries) and 21 rejected. Each rejection is in the Review Triage Log with its reason.

**Follow-up review recommended:** true. Five medium rows (four entries) were patched. The specific unverified risk is the reworked session and transport error handling in `source_mcp.py`. It is exercised only through fake clients and a hanging-client timeout, not a real stdio server dying partway through a week.

**Verification:**
- `ruff format --check`, `ruff check`, `mypy` (strict, 156 files) and `lint-imports` (11 contracts kept) all pass.
- `pytest`: 1543 passed, overall coverage 99.07%.
- Manual: `uv run copilot run --program PRG-ERP --week 3 --request "Weekly cut" --runs-dir <tmp>` exited 0 and wrote `run.json` with 20 datasets, 0 quarantined and 0 gaps.

**Residual risks:**
- The default folders depend on the source checkout.
- Run records live in `run.json` until StatePort arrives in Story 2.9.
- The any-5 rule is stored only. Applying it is Story 2.7.

