---
title: 'Story 7.5: Traces a reviewer can open'
type: 'feature'
created: '2026-12-07'
status: 'done'
baseline_revision: '48445c5019240d98bdb5dc8e81ecc17927594dcc'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: [oversized]
deferred: []
---

<intent-contract>

## Intent

**Problem:** FR-66 / Story 7.5 wants the README to show a real Langfuse trace in which the verification gate catches a Claim and the analyst revises it, checked for credentials and personal data. Today a trace holds a `claim_revision` span but no record of what failed or whether the revision passed, nothing is kept locally to inspect or check, and there is no checker; the owner has not run the real traced run yet.

**Approach:** Make the gate's spans self-explanatory (what failed, then whether the re-check passed), add an opt-in local JSON export of the redacted trace (`copilot run --trace-export DIR`), a finder that lists fail→revise→re-check sequences in an export, a fake-model script that produces such a run offline, a deterministic publish checker (text, JSON, PNG metadata), and `docs/traces.md` plus a README "Traces" section with a marked slot for the owner's link or screenshots.

## Boundaries & Constraints

**Always:** numbers and checks by code (G-8); everything exported is the already-redacted event (RunTracer redacts before any sink); tracing never stops a run (NFR-4); checker findings never print the raw secret, only the redacted line; no API key read outside `bootstrap`; TDD with planted secrets built at runtime (no secret-shaped literal in the repo); README `## Demo` stays the last heading and the first screen is untouched.

**Never:** no real model call, network or key in tests; no OCR of image pixels (the doc states pixels need a human look); no committed real-names list (the checker takes an optional local file); no edits to `sprint-status.yaml` or `wave-plan.md`; no invented cost figure.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Fail then pass | Risk Analyst cites unknown Work Item, revision cites a real one | trace order: analyst `agent_call` → `claim_revision` (input: failing Claim text + failed check detail) → analyst `agent_call` → `claim_recheck` (passed location) | none |
| Fail twice | revision still wrong both rounds | two revisions, last recheck lists the location as still failing | Claim unverified as today |
| Export on | `--trace-export DIR` | `DIR/<run_id>.trace.json` written on flush with run ID, Langfuse trace ID if any, redacted events | write failure logged by type, run continues |
| Finder | export with/without revision | prints each sequence; exit 0 / exit 1 "no gate revision" | invalid file → error, exit 2 |
| Checker clean | redacted trace JSON, docs text, PNG without text chunks | "no findings", exit 0, reminder that pixels need a look | none |
| Checker leak | planted Langfuse/Anthropic key, email, `/Users/x`, pooled name, local names-file name, key in PNG `tEXt` | one finding per line+kind with redacted excerpt, exit 1 | unsupported binary (jpg) → finding "cannot check", exit 1 |

</intent-contract>

## Code Map

- `src/delivery_copilot/application/verification_gate.py` -- `_Gate.trace` (l.252) records `claim_revision`; `recheck` (l.~300) is where a `claim_recheck` event goes. `REVISION_EVENT` const.
- `src/delivery_copilot/domain/tracing.py` -- `TraceEvent`, `TraceKind.REVISION` (reuse for both gate events).
- `src/delivery_copilot/adapters/trace_run.py` -- `RunTracer(sink, redactor)`; add optional `export` sink so `tracer.sink` stays the Langfuse sink (`bootstrap/eval_run.trace_url` checks `isinstance(tracer.sink, LangfuseTraceSink)`).
- `src/delivery_copilot/bootstrap/tracing.py` -- `build_tracer` gains `export_dir`; `build_redactor` gains `extra_names`.
- `src/delivery_copilot/domain/redaction.py` -- `Redactor.from_name_pools` gains `extra_names`; placeholders reused by the checker.
- `src/delivery_copilot/bootstrap/weekly_run.py` (`run_weekly`, `default_tracer`) and `cli/main.py` (`run`, l.375) -- `--trace-export`.
- `scripts/demo_fake_run.py` -- `FakeAnalysts`, `run_demo_week`, `in_process_source`, `INT-819` real Work Item: reuse for the fake scenario.
- `tests/delivery_copilot/application/test_verification_gate.py` -- `_Gate`, `_Tracer`, `_risk`, `_revision` fixtures.
- `tests/test_readme.py` -- `## Demo` last; link resolution; no `/Users/`, emails or gendered pronouns.

## Tasks & Acceptance

**Execution:**
- `verification_gate.py` -- `claim_revision` input = failing Claims (text, failed check names and details); new `claim_recheck` event after each re-check (attempt, passed, still_failing) -- the trace alone shows fail → revise → result.
- `src/delivery_copilot/domain/gate_trace.py` -- `find_gate_revisions(events)` pairs each `claim_revision` with the analyst call before it, the revision call after it and its `claim_recheck`; `describe` renders plain lines -- pure, used by both scripts.
- `src/delivery_copilot/adapters/trace_file.py` -- `JsonTraceFileSink` (atomic write on flush) and `read_trace_file` (Pydantic-validated, `TraceFileError`).
- `trace_run.py`, `bootstrap/tracing.py`, `bootstrap/weekly_run.py`, `cli/main.py` -- wire the export.
- `src/delivery_copilot/domain/publish_check.py` -- `scan_text(text, redactor)` → findings (line, kind, redacted excerpt): redactor placeholders + home paths + private-key blocks.
- `src/delivery_copilot/adapters/publish_files.py` -- read a file for checking: UTF-8 text, PNG text chunks (`tEXt`, `zTXt`, `iTXt`), else "cannot check".
- `scripts/check_publishable.py`, `scripts/find_gate_revision.py`, `scripts/gate_revision_trace.py` -- thin CLIs with exit codes.
- `docs/traces.md`, `README.md` (Traces section before Demo, Where-it-stands bullet, Read more), `docs/command-guide.md` pointer, `docs/media/traces/.gitkeep` -- owner procedure and slot.
- `tests/test_traces_doc.py` -- README section and slot, doc links, every file in `docs/traces.md` + `docs/media/traces/` passes the checker.

**Acceptance Criteria:**
- Given `uv run python scripts/gate_revision_trace.py`, when it ends, then it writes a trace JSON and prints a fail → revise → passed sequence for the Risk Analyst, with no key and no network.
- Given a real run with `--trace-export`, when the owner runs `find_gate_revision.py` on the export, then it names the Langfuse trace ID and the spans to open, or says none occurred.
- Given a file with a planted credential or personal data, when `check_publishable.py` runs, then it exits 1 and names line and kind without printing the value.
- Given the README, when read, then a "Traces" section links `docs/traces.md` and shows a marked owner slot, and all README tests pass.

## Spec Change Log

## Review Triage Log

### 2026-12-07 — Review pass
- verdicts: 38 findings — high 0, medium 14, low 21, false 3, maybe-false 0 (several rows share one root cause and one fix)
- findings:
  - `[low]` `[patch]` Blind: README still listed the Story 7.1 demo as not built and "coming" — removed the stale mentions in Where it stands, Read more and Architecture.
  - `[medium]` `[patch]` Blind: `GateRevision.passed` true for an empty or malformed re-check — now requires every sent-back location in `passed` and no error; tests for empty, malformed, missing lists.
  - `[medium]` `[patch]` Blind: a crashed re-check left no `claim_recheck` and the finder gave the wrong reason — the gate records an errored `claim_recheck` (CRASH_NOTE); the finder says "re-check crashed".
  - `[medium]` `[patch]` Blind: the procedure never checked the trace export before a public link — publish step now checks the export, screenshots, the doc and README, and warns a public trace shows every span.
  - `[medium]` `[patch]` Blind: README (where the link goes) never run through the checker — added to the doc step and to `tests/test_traces_doc.py`.
  - `[medium]` `[patch]` Blind: no test showed the new span input/output reaching Langfuse — sink test added (grouped with the verification-gap finding).
  - `[medium]` `[patch]` Blind: the doc lists credential kinds beyond the tests, env literal values never tested — env-value script test added (grouped with the verification-gap finding); other shapes are tested in `test_redaction.py`.
  - `[medium]` `[patch]` Blind: PNG `eXIf` ignored, iTXt language/translated keyword dropped — eXIf printable runs and both iTXt fields are now checked; tests with planted emails.
  - `[low]` `[reject]` Blind: home-path gaps (`/Users/[PERSON]` reported as person, `~/`, `$HOME`) — the pooled-name case is still reported (as a person name); `~` and `$HOME` name no user; not worth new patterns.
  - `[low]` `[patch]` Blind: CLI names an export that was never written — prints it only if the file exists, otherwise points at the warning; test added.
  - `[low]` `[patch]` Blind: sample output hard-codes `#` numbers — labelled as an excerpt whose numbers depend on the run.
  - `[low]` `[patch]` Blind: "attempt 2" unexplained — one sentence in `docs/traces.md`.
  - `[low]` `[reject]` Blind: `trace_export` silently ignored with a custom `tracer_factory` — documented in the docstring; only tests and the demo script pass a factory, and the demo forwards the export; a guard adds a branch for no real caller.
  - `[low]` `[patch]` Blind: failed write leaves `.partial` — unlinked on OSError and re-raised; test added.
  - `[low]` `[patch]` Blind: stray constant assertion in an unrelated gate test — removed.
  - `[low]` `[patch]` Blind: `trace_export_file` indirection — docstring now says it keeps the CLI from importing an adapter (import contract).
  - `[medium]` `[patch]` Gap: env credential values not tested through the script — `test_a_credential_value_set_in_the_environment_is_a_finding`-style test added.
  - `[medium]` `[patch]` Gap: revision span input/output not tested through `LangfuseTraceSink` — test added.
  - `[low]` `[patch]` Gap (other): CLI names an unwritten export — same fix as above.
  - `[medium]` `[patch]` Edge: one-line JSON-escaped private key printed in the excerpt — excerpt cut at the marker with `[PRIVATE KEY]`; test added.
  - `[low]` `[patch]` Edge: CLI announces an unwritten export — same fix as above.
  - `[medium]` `[patch]` Edge: crashed re-check leaves no result — same fix as above.
  - `[medium]` `[patch]` Edge: `passed` true on malformed re-check — same fix as above.
  - `[low]` `[patch]` Edge: revision-call search ran past the role's next `claim_revision` — search bounded; two tests.
  - `[low]` `[patch]` Edge: empty folder gives "No findings in 0 files", exit 0 — now "no files to check", exit 2; test added.
  - `[low]` `[patch]` Edge: macOS `.DS_Store` in `docs/media/traces` fails the check — skipped when walking folders; test added.
  - `[low]` `[reject]` Edge: zlib decompression bomb in a PNG text chunk — the owner checks their own screenshots; unlikely, and a bounded decompressor adds complexity.
  - `[false]` `[reject]` Edge: Decimal in event input/output changes type on read-back — gate and SDK events carry no Decimal inside input/output/metadata (cost and budget are typed fields restored as Decimal); the export text is exact.
  - `[low]` `[reject]` Edge: redaction-failed fallback hides a revision round from the finder — redaction of plain strings has never failed in tests; the fallback deliberately keeps no text; rare and the run report still lists the revision.
  - `[low]` `[patch]` Edge: `.partial` left on failure — same fix as above.
  - `[false]` `[reject]` Edge (claim): unknown credential shapes are echoed in another finding's excerpt — a finding prints the redacted line; an unknown shape is equally unfound without a finding, so the excerpt adds no exposure beyond the file itself; the doc lists exactly what is found.
  - `[medium]` `[patch]` Edge (claim): no `claim_recheck` after a crashed re-check — same fix as above. When the revision call itself fails, the round ends before any re-check and the finder says so correctly.
  - `[medium]` `[patch]` Edge (claim): private key body printed — same fix as above.
  - `[low]` `[reject]` Intent (a): README shows a slot, not a real trace — the delegating session scoped the real run to the owner; `docs/traces.md` is the procedure.
  - `[low]` `[patch]` Intent (b): Langfuse rendering untested — sink test added (see above).
  - `[low]` `[patch]` Intent (c): README not checked, hosted view not checkable — README added to the check; the doc tells the owner to look at the hosted view and every image.
  - `[low]` `[patch]` Intent (d): wrong citation shown instead of "uncited" — the doc now says the Claim cites a Work Item that does not exist, so it has no real source; a Claim with basis `fact` and no Citation at all is refused earlier, by the output schema (`analyst_output.Statement._fact_needs_a_citation`), so it never reaches the gate; a Citation to a record that does not exist is the uncited Claim the gate catches.
  - `[false]` `[reject]` Intent (e): surfaces exercised — descriptive list, no defect.

## Design Notes

The finder matches by role and order, not by IDs: analysts run in parallel, so the failing call is the last `agent_call` of that role before the `claim_revision`, and the revision call the first one after it. Real SDK events use the role as name too (`llm_claude_sdk._agent_call_event`), so the same finder works on real exports. Langfuse gets the same new spans with no adapter change (`REVISION` → span).

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- pass, coverage thresholds hold
- `uv run pytest -m slow --no-cov` -- pass
- `uv run python scripts/gate_revision_trace.py --out out/traces` then `uv run python scripts/check_publishable.py out/traces/*.json` -- sequence printed; no findings

## Auto Run Result

Status: done

**Summary.** The verification gate's trace now explains itself: `claim_revision` carries the failing Claims (text, failed checks and details) and a new `claim_recheck` span says which revised Claims passed, still fail, could not be checked, or that the re-check crashed. `copilot run --trace-export DIR` keeps a local copy of the redacted trace (`<run_id>.trace.json`, with the Langfuse trace ID). A finder lists each fail → revise → re-check round in an export; a fake-model script produces such a run offline. A deterministic publish checker scans text, JSON and PNG metadata (`tEXt`, `zTXt`, `iTXt`, `eXIf`) for credentials, env credential values, emails, phones, pooled and local names, home paths and private keys, never printing the value. `docs/traces.md` holds the owner procedure; the README has a Traces section with a marked owner slot.

**Files.**
- `src/delivery_copilot/application/verification_gate.py` — span input for `claim_revision`; `claim_recheck` after each re-check, errored on a crash.
- `src/delivery_copilot/domain/gate_trace.py` — finder and plain-text description of revision rounds.
- `src/delivery_copilot/domain/publish_check.py` — line scan for credentials and personal data.
- `src/delivery_copilot/domain/redaction.py`, `bootstrap/tracing.py` — `extra_names`; `build_tracer(export_dir=)`.
- `src/delivery_copilot/adapters/trace_file.py` — JSON export sink (atomic, cleans up on failure) and validated reader.
- `src/delivery_copilot/adapters/trace_run.py` — optional export sink beside the main sink, failures isolated.
- `src/delivery_copilot/adapters/publish_files.py` — UTF-8 text or PNG text chunks, else "cannot check".
- `src/delivery_copilot/bootstrap/weekly_run.py`, `cli/main.py` — `--trace-export`; names the file only if written.
- `src/delivery_copilot/domain/errors.py` — `TraceFileError`.
- `scripts/check_publishable.py`, `scripts/find_gate_revision.py`, `scripts/gate_revision_trace.py`, `scripts/demo_fake_run.py` — CLIs and the fake run.
- `docs/traces.md`, `README.md`, `docs/command-guide.md`, `docs/build-log.md`, `docs/media/traces/.gitkeep` — procedure, Traces section and slot, stale Story 7.1 mentions removed.
- Tests: gate, finder, checker, PNG reader, export sink, tracer, bootstrap, CLI, Langfuse sink, scripts, `tests/test_traces_doc.py`.

**Review.** 38 findings (0 high, 14 medium, 21 low, 3 false): 30 rows patched (13 medium, 17 low), 5 low and 3 false rejected with reasons in the triage log, none deferred. Patched: re-check pass rule, crashed re-check span, bounded finder search, private-key excerpt, PNG eXIf and iTXt fields, `.DS_Store` and empty-folder handling, env-value and Langfuse-span tests, unwritten-export CLI message, `.partial` cleanup, doc publish step (checks the export and README, warns a public trace shows every span), stale README demo mentions.

**Follow-up review recommended: true.** More than one medium was patched (13). The specific unverified risk: the patches to the gate's crash path (`claim_recheck` with `is_error`) and the finder's pass rule and search window were not re-reviewed by an independent pass.

**Verification.** `ruff format --check`, `ruff check`, `mypy` (608 files), `lint-imports` (12 kept) clean. `uv run pytest`: 5091 passed, coverage 99.34%; `GITHUB_ACTIONS=true uv run pytest`: 5091 passed; `uv run pytest -m slow --no-cov`: 2 passed; domain coverage 99.8%. `scripts/gate_revision_trace.py` printed the fail → revise → passed sequence offline; `check_publishable.py` found nothing in the export, README and `docs/traces.md`, and flagged a planted key and home path without printing them.

**Residual risks.** No real traced run yet: a real model may make no gate mistake on the chosen week (the doc says to try another week, never to edit a trace). Image pixels are not checked; the owner must look at each screenshot. Whether the owner's Langfuse plan allows public links is not known.

