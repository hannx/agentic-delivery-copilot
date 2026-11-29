---
title: 'Story 2.2: Run Report page with data-gap notices'
type: 'feature'
created: '2026-11-29'
status: 'done'
baseline_revision: '0a7704556718330aaa756d242060a633556b3c40'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md'
warnings: [oversized]
deferred:
  - summary: >-
      A replayed run still shows "No agent calls" instead of "Not traced", because the replay LLM adapter records no agent_call events.
    evidence: |-
      format_run_cost shows "Not traced: k of n agent calls reported no cost" when calls lack cost, but RecordingLLM replay emits no TraceEvent at all, so a replayed run has calls == 0. The display half of the Story 3.3 deferral is closed; the replay adapter (Epic 7, AD-14 demo replay) must record agent_call events without cost_usd.
    location: >-
      src/delivery_copilot/adapters/llm_recording.py
    severity: medium
  - summary: >-
      Default config and runs folders still resolve from the source checkout (carried over from Story 2.1).
    evidence: |-
      Out of this story's scope (the Run Report); fine for the editable `uv run` install. Switch to cwd-relative defaults or an env override if a wheel is ever shipped.
    location: >-
      src/delivery_copilot/bootstrap/weekly_run.py
    severity: low
---

<intent-contract>

## Intent

**Problem:** A Weekly Run creates a run folder but no page the DM can read; data gaps and quarantined records are only in `run.json` (FR-17, NFR-4, NFR-5). Stories 2.4–2.8 each need to add a Run Report section in parallel. Story 3.3 left the run cost unshown.

**Approach:** The application builds a pure domain `RunReport` view (header, data-gap notices, sections, run cost) from the run record, the loaded week, the config and `tracer.cost_summary()`. Sections are discovered: each is a domain module `report_section_<key>.py` exposing `SECTION` plus a partial `sections/<key>.html.j2`. An ArtifactPort adapter renders the page with Jinja2 (autoescape, strict undefined, inline CSS); RunStorePort writes `review/run-report.html`. A source operation can be disabled in the Program config or with `--disable-source`, giving a data gap.

## Boundaries & Constraints

**Always:**
- Page shows Program, week, run ID, created time, request (escaped), "Synthetic data, fictional company" and "For the DM only"; it has no external URL (no `http(s)://`, `//`, `@import` or `url(` that is not `data:`), no script.
- Jinja2 `Environment(autoescape=True, undefined=StrictUndefined)`; values are passed as data only; no template is built from run data. The partial name comes from a code key checked against `^[a-z][a-z0-9_]*$`.
- Data-gap notice lists, per source operation: a label and operation name, status `missing` (gap) or `partial` (quarantined records), the reason (fixed `GapReason` text), the datasets, the quarantined record count and the titles of the sections whose declared datasets intersect; "No report section uses this data yet" when none. No gaps and no quarantine → "No data gaps: every source loaded in full."
- A section affected by a gap or quarantine shows "Incomplete: see data-gap notice".
- "Unowned problems" and "Client-caused delays" sections render "Phase 2: not collected yet".
- Run cost from `cost_summary()`: no agent calls → "No agent calls (code-only run): USD 0.00"; every call costed → "USD <4 dp>, <n> agent calls, <tokens> tokens"; some call without cost → "Not traced: <k> of <n> agent calls reported no cost". Rounding only in this formatter.
- `run.json` additionally records the effective `source` config (module, args, disabled operations) and `config_sha256` (SHA-256 of the effective config's canonical JSON) — closes the 2.1 deferral.
- `disabled_operations` accepts week operations only, no duplicates; disabled operations are not called and become gaps with reason "the source is turned off for this run".
- Application uses ports only; only bootstrap builds the renderer; TDD with each test seen failing first.

**Never:**
- No facts, Signals, finance/EVM/RAID content (2.4–2.8), no trends or finalisation (2.9), no StatePort.
- No edits to `sprint-status.yaml`; no new Python sub-packages; no network in tests.
- Not changing default config/runs folders (2.1 deferral stays).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Happy path | `copilot run --program PRG-ERP --week 3` | `review/run-report.html` written; CLI prints its path; notice says no gaps | — |
| Disabled source | `--disable-source get_transcripts` or config | run completes; notice: Transcripts missing, turned off, sections affected | gap, not error |
| Failing operation | finance times out | notice: Finance missing, "did not answer in time", datasets, affected sections | gap |
| Malformed records | 2 invalid Work Items | notice: Work Items partial, 2 quarantined | quarantined |
| Hostile text | request `<script>x</script>{{ 7*7 }}` | rendered escaped, literal `{{ 7*7 }}`, no `<script>` | — |
| Bad disable value | `--disable-source list_programs` / unknown | CLI usage error, no run folder | Typer choice |
| Duplicate in config | `disabled_operations = ["get_finance","get_finance"]` | `ProgramConfigError` naming the field | — |
| Missing partial | a section module with no template | rendering raises a clear error naming the key | `TemplateNotFound` → `RunReportTemplateError` |

</intent-contract>

## Code Map

- `src/delivery_copilot/application/weekly_run.py` -- `start_weekly_run`; tracer built and flushed in `finally`; add report build/render/write inside the try, before flush.
- `src/delivery_copilot/domain/runs.py` -- `GapReason`, `SourceGap`, `WeekSnapshot.datasets` (name → `ValidationResult`, `quarantined_count`), `RunRecord.from_snapshot`.
- `src/delivery_contracts/source.py` -- `SourceOperation`, `OPERATION_DATASETS`, `WEEK_OPERATIONS`.
- `src/delivery_contracts/program_config.py:82` -- `SourceConfig` (extra forbid) gets `disabled_operations`.
- `src/delivery_copilot/adapters/source_mcp.py` -- `McpSource.load_week` loop over `WEEK_OPERATIONS`; `stdio(...)` constructor; `_gap` helper.
- `src/delivery_copilot/ports/run_store.py`, `adapters/run_store_files.py` -- add `write_run_report`.
- `src/delivery_copilot/ports/trace.py`, `domain/tracing.py:102` -- `RunCost` (`calls`, `calls_without_cost`, `usage.total_tokens`, `cost_usd`).
- `src/delivery_copilot/bootstrap/weekly_run.py` -- `build_source`, `run_weekly`; CLI `cli/main.py` `run` command.
- `tests/test_skeleton.py` -- forbids new packages; template folder has no `__init__.py`.
- `pyproject.toml` -- add `jinja2`; hatch wheel ships non-Python files inside packages.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/program_config.py` -- `SourceConfig.disabled_operations` (week ops only, unique).
- `src/delivery_copilot/domain/runs.py` -- `GapReason.DISABLED`; `RunRecord.source`, `config_sha256`; `config_fingerprint(config)`.
- `src/delivery_copilot/domain/run_report.py` -- `ReportInputs`, `SectionSpec`, `ReportSection`, `DataGapNotice`, `RunReport`, `OPERATION_LABELS`, `build_run_report`, `data_gap_notices`, `format_run_cost`, label constants.
- `src/delivery_copilot/domain/report_section_loaded_data.py`, `report_section_unowned_problems.py`, `report_section_client_caused_delays.py` -- the three 2.2 sections.
- `src/delivery_copilot/application/run_report.py` -- `discover_sections()` (imports `delivery_copilot.domain.report_section_*`, checks `SECTION` type and key = module suffix).
- `src/delivery_copilot/ports/artifact.py` -- `ArtifactPort.render_run_report(report) -> str`.
- `src/delivery_copilot/adapters/run_report_html.py` + `adapters/templates/run_report/page.html.j2`, `sections/*.html.j2` -- Jinja2 renderer.
- `src/delivery_copilot/adapters/source_mcp.py` -- skip disabled operations as gaps.
- `src/delivery_copilot/ports/run_store.py`, `adapters/run_store_files.py` -- `write_run_report(record, html) -> Path`.
- `src/delivery_copilot/application/weekly_run.py`, `bootstrap/weekly_run.py`, `cli/main.py` -- wire renderer, `--disable-source`, print report path; `StartedRun.report_path`.
- `docs/run-report-sections.md` -- how to add a section (order numbers reserved per story).
- Tests mirroring each module, including an end-to-end CLI test against the real stdio server.

**Acceptance Criteria:**
- Given a completed run, when `review/run-report.html` is read, then it holds Program, week, run ID, the synthetic label and "For the DM only", references no external URL, and has the two Phase 2 sections.
- Given a run with one source disabled (end-to-end CLI), when it completes, then exit code is 0 and the page's data-gap notice names that source, its datasets and affected sections.
- Given a new `report_section_<key>.py` and `sections/<key>.html.j2`, then it appears in the page with no other file changed (proved with a test-only section via the discovery/renderer seams).
- Given hostile request text, then it is escaped and not evaluated.

## Spec Change Log

## Review Triage Log

### 2026-11-29 — Review pass
- verdicts: 33 findings — high 0, medium 7, low 19, false 6, maybe-false 1
- findings:
  - `[medium]` `[patch]` (verification-gap) Loaded data table cells never rendered in a test — added a render test pinning the partial and missing rows' cells.
  - `[low]` `[patch]` (verification-gap) Program name in the `<h1>` never rendered in a test — folded into the same render test.
  - `[medium]` `[patch]` (edge 1) Report built after `create_run`, so a section/template failure leaves a run folder without a page — report is now built and rendered before the folder is created; test added.
  - `[low]` `[reject]` (edge 2) A section `build` raising a non-CopilotError shows a traceback — that is a programming bug in a section; failing loudly is correct, and wrapping adds a guard for no demonstrated input.
  - `[low]` `[reject]` (edge 3) A section module that fails to import raises raw — the ImportError/SyntaxError traceback already names the module; a bug, not run data.
  - `[low]` `[reject]` (edge 4) `page.html.j2` render errors are not wrapped — the page template is fixed project code covered by every render test; adding a guard for a bug state is not worth it.
  - `[low]` `[reject]` (edge 5) `extra_template_dirs` could override the page shell — test-only seam; bootstrap never passes it.
  - `[low]` `[reject]` (edge 6) `write_text` OSError shows a traceback — same rare unwritable-runs-dir case rejected in Story 2.1; needs a new error type.
  - `[low]` `[reject]` (edge 7) All operations disabled still opens a session — unlikely in use; the early-return guard adds a branch.
  - `[low]` `[patch]` (edge 8) `created_at` labelled UTC without converting — now converted with `astimezone(UTC)`.
  - `[low]` `[patch]` (edge 9) Zero-call cost shows 2 decimals, others 4 — now "USD 0.0000".
  - `[false]` `[reject]` (edge 10) Older `run.json` files no longer validate — nothing reads `run.json` back yet; run records move into StatePort in Story 2.9, and runs are git-ignored dev output.
  - `[false]` `[reject]` (edge 11) `model_copy` skips ProgramConfig validation — `SourceConfig` is re-validated and `sources` is limited to exactly one entry by schema, so no ProgramConfig rule is bypassed.
  - `[medium]` `[patch]` (blind 1) Failed report leaves a half-made run folder — same root cause as edge 1.
  - `[low]` `[reject]` (blind 2) Page template error escapes raw — same as edge 4.
  - `[low]` `[reject]` (blind 3) Discovery import failures crash — same as edge 3; `RunReportSectionError` from `__post_init__` is already a CopilotError with the key in its message.
  - `[medium]` `[patch]` (blind 4) Tests pin the exact section list, so every parallel section story edits the same lines — assertions now check only the 2.2 keys and their relative order, and affected-section text tolerates extra sections.
  - `[medium]` `[patch]` (blind 5) Loaded data declares every dataset, so every notice names it, it marks itself incomplete and "No report section uses this data yet" never appears — Loaded data now declares no datasets (it reports gaps rather than being affected by them).
  - `[false]` `[reject]` (blind 6) `with_disabled_operations` drops other sources — the schema allows exactly one source in Phase 1.
  - `[low]` `[patch]` (blind 7) Docs call the fingerprint "the SHA-256 of the effective Program config" — README and docs now say it is the SHA-256 of the validated config's canonical JSON, not the TOML file.
  - `[false]` `[reject]` (blind 8) Older `run.json` no longer loads — same as edge 10.
  - `[low]` `[reject]` (blind 9) Source contacted when every operation is off — same as edge 7.
  - `[low]` `[reject]` (blind 10) `WeekOperation` repeats `SourceOperation` — a parity test keeps them equal; a functional enum loses static typing in Typer and mypy.
  - `[low]` `[patch]` (blind 11) Two cost precisions — same as edge 9.
  - `[maybe-false]` `[reject]` (blind 12) No-external-URL test scans run data and could fail on escaped URLs in future source text — would only be low; settle by checking whether any committed seed text contains `http` or `//` once later sections render source text.
  - `[low]` `[reject]` (blind 13) `write_run_report` is not atomic and uses default permissions — single-user local tool; a crash mid-write is rare and rerunning creates a new run.
  - `[low]` `[reject]` (blind 14) Sections re-sorted per operation — six sorts of a handful of items; negligible.
  - `[low]` `[patch]` (intent) Offline-ness checked only as strings; the CSP meta is not asserted — a render test now asserts `default-src 'none'`.
  - `[medium]` `[patch]` (intent) Failing operation and malformed records never driven through a run to the written page — added an application test with a finance timeout gap and a quarantined Work Item, rendered by the real renderer.
  - `[false]` `[reject]` (intent) Notices are per operation, not per source — Phase 1 has one MCP server whose operations stand for the per-source connectors (addendum); per operation is the more precise reading.
  - `[medium]` `[defer]` (intent) "Not traced" for replay keys on cost-less calls, and replay emits no events — the zero-call case is a code-only run and must not read "not traced"; the replay adapter emitting cost-less `agent_call` events is deferred (frontmatter).
  - `[false]` `[reject]` (intent) Scope added (`--disable-source`, Loaded data, README) — fits the AC's "one source is disabled" and NFR-5 counts; README tracks behaviour per the guidelines.
  - `[low]` `[defer]` (intent) Deferral bookkeeping missing — the folder deferral carried from 2.1 and the replay item are now in the frontmatter `deferred` list.

## Design Notes

Sections are discovered rather than listed, so parallel stories never edit the same line. Order numbers are reserved in `docs/run-report-sections.md`: 200 finance (2.4), 300 EVM (2.5), 400 contingency (2.6), 500 RAID (2.7), 600 data defects and 650 reopened Work Items (2.8), 800 unowned problems, 810 client-caused delays, 900 loaded data. Stories that need new run inputs (Fact Registry, Signals) add a field to `ReportInputs` with a default, so parallel additions merge as separate lines.

A replayed run emits no cost today; the replay adapter (Epic 7) must record `agent_call` events without cost so the page shows "Not traced".

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports && uv run pytest` -- expected: all pass, coverage gates hold.
- `uv run copilot run --program PRG-ERP --week 3 --disable-source get_transcripts --runs-dir <tmp>` -- expected: exit 0, report path printed, notice names Transcripts.

## Auto Run Result

Status: done. The run paused once at WIP commit b2ef6ec because the token budget ran out, then resumed.

**Summary.** Every Weekly Run now writes `review/run-report.html`, a self-contained Jinja2 page (autoescape, StrictUndefined, inline CSS, CSP `default-src 'none'`). It shows the Program, week, run ID, request, run cost, the synthetic-data and DM-only labels, a per-operation data-gap notice, the two Phase 2 placeholder sections and a Loaded data table. Sections are discovered from `domain/report_section_<key>.py` plus a partial, so Stories 2.4–2.8 each add two files and edit no shared file (`docs/run-report-sections.md`). A source operation can be turned off with `disabled_operations` or `--disable-source`. `run.json` records the source config and the config fingerprint.

**Files.** New: `domain/run_report.py`, `domain/report_section_{loaded_data,unowned_problems,client_caused_delays}.py`, `application/run_report.py`, `ports/artifact.py`, `adapters/run_report_html.py`, `adapters/templates/run_report/**`, `docs/run-report-sections.md`, plus mirrored tests. Changed: `program_config.py`, `runs.py`, `errors.py`, `source_mcp.py`, run store, `application/weekly_run.py`, `bootstrap/weekly_run.py`, `cli/main.py`, README, `pyproject.toml`, `uv.lock`.

**Findings.** 33 triaged: high 0, medium 7, low 19, false 6, maybe-false 1. All `[patch]` rows are applied; the 2 `[defer]` rows are in the frontmatter. On resume, patches 2–5 had already landed in the WIP commit. Patch 1's render-failure test, patch 6's real-renderer application test and patch 7's docs wording were finished on resume. A stale test that expected no render when the run folder already exists was relaxed: rendering now comes before the folder is created, by design.

**followup_review_recommended: true.** More than one medium finding was patched, and the resume added tests nobody has reviewed yet.

**Verification.** `ruff format --check`, `ruff check`, `mypy` (strict, 169 files), `lint-imports` (11 contracts kept) and `pytest` all pass: 1635 passed, 99.13% coverage.

**Residual risks.** Replayed runs show "No agent calls" until the replay adapter emits cost-less `agent_call` events (deferred). The default folders still come from the checkout (carried over from 2.1). The page has had no visual check in a browser in this session. No build-log row was added; the coordinator records waves.
