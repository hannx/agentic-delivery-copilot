---
title: 'Story 3.3: Traces and logs without personal data or secrets'
type: 'feature'
created: '2026-11-26'
status: 'done'
baseline_revision: 'b17c964d2349f9980375f44a5e11788dd808b0bc'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-3-context.md'
warnings: ['oversized']
deferred:
  - summary: >-
      No production code calls build_tracer, install_log_redaction, flush or cost_summary yet, and nothing creates a run ID; replayed runs are not traced.
    evidence: |-
      application/ and cli/ are empty; the Weekly Run command (Story 2.1) and Run Report (Story 2.2) must build the tracer per run, install log redaction, pass the tracer to build_llm_port, flush at run end and show cost_summary(); a replayed run should show cost as "not traced", which RunCost.complete=False already signals.
    location: >-
      src/delivery_copilot/bootstrap/tracing.py
    severity: medium
  - summary: >-
      hook_decision and revision events are defined and mapped to Langfuse types but never emitted.
    evidence: |-
      Hooks arrive in Story 3.2 and the revise loop in Story 3.9; each must call tracer.record(TraceEvent(kind=...)) for every decision and revision.
    location: >-
      src/delivery_copilot/domain/tracing.py
    severity: medium
  - summary: >-
      The CLI child process still inherits every parent credential not on the CHILD_ENV blank list (e.g. GITHUB_TOKEN, AWS_*).
    evidence: |-
      The SDK merges os.environ first and options.env over it, so only listed names can be blanked; an allowlist needs either an SDK option or blanking every *_KEY/*_TOKEN/*_SECRET name found at bootstrap.
    location: >-
      src/delivery_copilot/adapters/llm_claude_sdk.py
    severity: medium
  - summary: >-
      The log filter reaches only handlers present when install_log_redaction runs; later handlers and non-propagating third-party loggers are unfiltered.
    evidence: |-
      Also in deferred-work.md; wire install_log_redaction into the CLI's logging setup (Story 2.1) or use a LogRecord factory.
    location: >-
      src/delivery_copilot/bootstrap/tracing.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** Agent calls are not traced, their tokens and cost are dropped (3.1 deferred item), and nothing stops a synthetic person's name, an email, a phone number or a key from reaching Langfuse or a log line (FR-43, FR-54, NFR-6).

**Approach:** A pure `Redactor` in `domain` built from the committed name pools plus email, phone and credential patterns and literal secret values. A `RunTracer` (the `TracePort` adapter) redacts every trace event, tallies tokens and cost from the events, and forwards to a sink: Langfuse 5.x or in memory. The SDK adapter emits an `agent_call` event per call (with `ResultMessage` usage and `total_cost_usd`) and a `tool_call` event per tool run. A logging filter installed by bootstrap redacts every log record.

## Boundaries & Constraints

**Always:**
- Name pools move to `delivery_contracts/name_pools.py` (the one package both `delivery_copilot` and `mcp_delivery_data` may import); `mcp_delivery_data/name_pools.py` re-exports them unchanged so Story 1.3 code and parallel Stories 1.4/1.5 keep working.
- Redaction runs inside the process before a sink or handler sees data; Langfuse also gets the redactor as its `mask` (defence in depth).
- Placeholders: `[PERSON]`, `[COMPANY]`, `[EMAIL]`, `[PHONE]`, `[SECRET]`. Names match case-insensitively on word boundaries (over-redaction is acceptable, a leak is not). Dates, IDs, SHA-256 keys and UUIDs are not redacted.
- Cost is `Decimal`, summed by code from trace events only; calls with no cost are counted so the summary says it is incomplete.
- Secrets read only in `bootstrap`, from an explicit env mapping (default `os.environ`).
- Unit tests use the in-memory sink or a fake Langfuse client; no network.
- TDD: each behaviour's test seen failing first.

**Never:**
- No edits to `sprint-status.yaml`; no new sub-packages (flat modules).
- No hooks, Error Log or revision loop (3.2, 3.9): this story defines the `hook_decision` and `revision` event kinds those stories emit.
- No real Langfuse or model call in tests.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Full and partial names | `"Ada Larkspur said"`, `"ada's"`, `"LARKSPUR"` | `[PERSON]` for each | — |
| Company | `"Brightmoor Foods"` | `[COMPANY]` | — |
| Email | `ada.larkspur@example.com`, any `x@y.tld` | `[EMAIL]` | — |
| Phone | `+44 20 7946 0958`, `(555) 123-4567`, `555.123.4567` | `[PHONE]` | — |
| Not a phone | `2026-11-26`, `WI-1042`, a 64-hex key, a UUID | unchanged | — |
| Credential | `sk-ant-…`, `sk-lf-…`, `pk-lf-…`, `xoxb-…`, `xapp-…`, `ghp_…`, `AKIA…`, JWT, `Bearer <t>`, `api_key=<v>`, a literal secret value | `[SECRET]` | — |
| Nested value | dict/list/tuple with str keys and values | same shape, strings redacted, numbers/bools/None kept | — |
| Log record | msg with `%s` args, `extra` fields, exception text | formatted output has no sensitive string | — |
| SDK error result | `is_error=True` with cost | `agent_call` event with `is_error`, usage and cost still traced | `LLMCallError` as before |
| SDK raises | `ClaudeSDKError` | `agent_call` error event without usage | `LLMCallError` as before |
| Tool raises | handler exception | `tool_call` event with `is_error` | exception re-raised |
| No Langfuse keys | env lacks public/secret key | in-memory sink; one info log | — |

</intent-contract>

## Code Map

- `src/mcp_delivery_data/name_pools.py` -- current home of `FIRST_NAMES`, `LAST_NAMES`, `COMPANY_NAMES`, `EMAIL_DOMAIN`, `email_for`; imported by `structure.py` and three tests. Becomes a re-export.
- `src/delivery_contracts/name_pools.py` (new) -- moved pools; imports nothing from the project.
- `src/delivery_copilot/domain/redaction.py` (new) -- `Redactor(names, companies, secrets)`, `Redactor.from_name_pools(secrets=())`, `redact(str)`, `redact_value(JsonLike)`. Order: literal secrets, credential patterns, emails, phones, companies, full names, single names.
- `src/delivery_copilot/domain/tracing.py` (new) -- `TraceKind` (agent_call, tool_call, hook_decision, revision), frozen `Usage`, `TraceEvent`, `RunCost`, `summarize_cost(events)`.
- `src/delivery_copilot/ports/trace.py` (new) -- `TracePort` Protocol: `record(event)`, `cost_summary() -> RunCost`, `flush()`.
- `src/delivery_copilot/adapters/trace_run.py` (new) -- `TraceSink` Protocol, `RunTracer(sink, redactor)`, `InMemoryTraceSink`.
- `src/delivery_copilot/adapters/trace_langfuse.py` (new) -- `LangfuseTraceSink(client, run_id)`: root span on trace id `create_trace_id(seed=run_id)`; kind → `as_type` (agent_call→generation, tool_call→tool, hook_decision→guardrail, revision→span); `usage_details`, `cost_details`, `model`; `flush` ends root and flushes client. Client typed by a small Protocol.
- `src/delivery_copilot/adapters/log_redaction.py` (new) -- `RedactingLogFilter(redactor)`.
- `src/delivery_copilot/adapters/llm_claude_sdk.py` -- `ClaudeSdkLLM(..., tracer=None)`: `agent_call` event per call (ResultMessage `usage`, `total_cost_usd`, `num_turns`, `session_id`, durations); `traced_tools(tools, tracer)` wraps handlers; options add `extra_args={"no-session-persistence": None}` and `env` that turns off CLI telemetry/error reporting and blanks non-Anthropic secrets (closes 3.1 deferred items on cost and on transcripts/telemetry).
- `src/delivery_copilot/bootstrap/tracing.py` (new) -- `SECRET_ENV_NAMES`, `build_redactor(env)`, `build_tracer(run_id, env=None, client_factory=Langfuse)`, `install_log_redaction(redactor, logger=None)`.
- `src/delivery_copilot/bootstrap/llm.py` -- `build_llm_port(..., tracer=None)` passes the tracer to the live adapter.
- `scripts/trace_smoke.py` (new) -- owner's manual check: sends one redacted synthetic trace to Langfuse, prints the trace URL.
- SDK facts (0.2.189): `ResultMessage.usage` dict (`input_tokens`, `output_tokens`, `cache_creation_input_tokens`, `cache_read_input_tokens`), `total_cost_usd: float | None`; subprocess env = parent env updated by `options.env`; CLI has `--no-session-persistence`. Langfuse 5.2.0: `Langfuse(public_key, secret_key, base_url, mask=...)`, `start_observation(trace_context=, name=, as_type=, input=, output=, metadata=, model=, usage_details=, cost_details=, level=)`.

## Tasks & Acceptance

**Execution:**
- `tests/delivery_contracts/test_name_pools.py`, then `src/delivery_contracts/name_pools.py` + shim -- same objects from both paths.
- `tests/delivery_copilot/domain/test_redaction.py`, then `domain/redaction.py` -- every matrix row on redaction.
- `tests/delivery_copilot/domain/test_tracing.py`, then `domain/tracing.py` -- cost sums (Decimal), incomplete count, only `agent_call` counted as calls.
- `tests/delivery_copilot/adapters/test_trace_run.py`, `test_trace_langfuse.py`, `test_log_redaction.py`, then the adapters.
- `tests/delivery_copilot/adapters/test_llm_claude_sdk.py` -- events for success, error result, SDK raise; traced tool; new options in options and argv.
- `tests/delivery_copilot/bootstrap/test_bootstrap_tracing.py`, then `bootstrap/tracing.py`; extend `test_bootstrap_llm.py`.
- `tests/delivery_copilot/test_redacted_fake_run.py` -- the AC fake run.
- `tests/scripts/test_trace_smoke.py`, then `scripts/trace_smoke.py`.
- `pyproject.toml`/`uv.lock` -- `langfuse>=5.2,<6`. `docs/build-log.md` -- row. `deferred-work.md` -- close/keep items.

**Acceptance Criteria:**
- Given a fake Weekly-Run-shaped call (fake SDK `query`, a traced tool, log lines) whose prompts, outputs, tool args and log messages contain every pooled name, every company, their emails, a phone number and a fake key, when it runs through bootstrap-built tracer and log redaction, then no such string appears in captured trace events or log output.
- Given traced agent calls with cost, when `cost_summary()` is read, then tokens and cost equal the sums of the events' usage (from trace data), and a call with no cost marks the summary incomplete.
- Given Langfuse keys in the env, when `build_tracer` runs, then the Langfuse client gets the keys, host and a mask that redacts; without keys an in-memory sink is used.

## Spec Change Log

## Review Triage Log

### 2026-11-27 — Review pass
- verdicts: 51 findings — high 0, medium 21, low 17, false 9, maybe-false 4
- findings:
  - `[medium]` `[patch]` (blind 1) secret under a credential-named dict key not redacted — redact_value now blanks str values under api_key/password/token/... keys; tests added.
  - `[medium]` `[patch]` (blind 2) unseparated and long-group phones leak — `+`/leading-0 runs and groups up to 8 digits, still 9–15 digits; tests added.
  - `[low]` `[patch]` (blind 3) names joined by `_` or digits leak — letter-only boundaries; a follow-up fix keeps matches inside hex IDs (UUIDs, SHA-256) so they are not corrupted; tests added.
  - `[medium]` `[patch]` (blind 4) log filter can raise into the caller on bad %-args or a raising `__str__` — filter body guarded with redacted fallback; tests added.
  - `[medium]` `[patch]` (blind 5) tracing can stop a run (redaction outside the guard, tool wrapper record, Langfuse construction) — RunTracer.record fully guarded, TracePort documents no-raise, build_tracer falls back to memory; tests added.
  - `[low]` `[patch]` (blind 6) install_log_redaction keeps a stale redactor on re-install — reused filter gets the new redactor; the bare-handler/basicConfig part is documented ("call after logging is configured") and rejected as low.
  - `[low]` `[patch]` (blind 7) "never an estimate" wording overstates SDK cost — docstring now says SDK-reported cost summed by code.
  - `[low]` `[patch]` (blind 8) RunCost.complete true with zero calls — needs at least one agent call.
  - `[medium]` `[defer]` (blind 9) no production wiring, hook/revision never emitted — no run exists yet (Stories 2.1, 3.2, 3.9); deferred.
  - `[false]` `[reject]` (blind 10) --no-session-persistence untested on the real CLI — the offline CLI test builds argv from build_options, so the bundled CLI already starts with the flag and passes.
  - `[medium]` `[defer]` (blind 11) CHILD_ENV is a blocklist — SDK merges parent env first; deferred.
  - `[false]` `[reject]` (blind 12) diff omits uv.lock and the spec — excluded on purpose by the review setup; uv.lock resolves langfuse 5.2.0.
  - `[low]` `[patch]` (blind 13) sink overwrites metadata `kind`/`role`; zero-length observations and sibling nesting — keys renamed `event_kind`/`event_role`; layout already deferred in deferred-work.md for the owner's Langfuse check.
  - `[low]` `[patch]` (blind 14) smoke script/test ignore company redaction — docstring lists `[COMPANY]`, test asserts it.
  - `[medium]` `[patch]` (verification-gap) AC fake-run test never sees the tool's or adapter's log lines (`%(details)s` KeyError) — formatter defaults added, asserts "tool asked about" and "llm call" appear redacted.
  - `[medium]` `[patch]` (verification-gap other 1) schema-validation failure traced as success — traced after validation with is_error; test added.
  - `[medium]` `[patch]` (verification-gap other 2) non-ClaudeSDKError and late errors untraced or lose usage — BaseException traced with the last result, re-raised; tests added.
  - `[medium]` `[defer]` (verification-gap other 3) production never calls build_tracer — same root as blind 9.
  - `[medium]` `[defer]` (intent 1) run-level surface missing — same root as blind 9.
  - `[medium]` `[defer]` (intent 2) hook decisions/revisions not emitted — same root as blind 9.
  - `[false]` `[reject]` (intent 3) cost summed locally, not read back from Langfuse — the summed events are exactly the trace data sent; reading back would add a network dependency for the same numbers.
  - `[false]` `[reject]` (intent 4) AC test captures a dedicated logger, not root — root default is covered by test_install_log_redaction_defaults_to_root_logger.
  - `[false]` `[reject]` (intent 5) AC test captures upstream of Langfuse mask — redaction happens before any sink by design; the mask is tested directly in bootstrap and smoke tests.
  - `[false]` `[reject]` (intent 6) CLI child behaviour only checked as argv — same refutation as blind 10 for the flag; env merge read in SDK source by the verification reviewer.
  - `[false]` `[reject]` (intent 7) fake sink instead of fake TracePort — tests never reach Langfuse, which is what the AC requires; RunTracer is kept real so redaction is exercised.
  - `[false]` `[reject]` (intent 8) Langfuse sink sits under RunTracer — Langfuse is still behind TracePort; the wrapper guarantees no sink skips redaction.
  - `[false]` `[reject]` (intent 9) pools moved out of mcp_delivery_data — the contract forbids delivery_copilot importing it; the re-export keeps the named location working.
  - `[low]` `[reject]` (intent 10) 3.1 spec's deferred list still lists the closed cost and env items — the 3.1 spec is a done artifact; closure is recorded here, in the Code Map and the build log.
  - `[medium]` `[defer]` (intent 11) replay runs not traced — same root as blind 9; RunCost.complete is false for them.
  - `[low]` `[patch]` (edge 1) cancelled tool traced as success — BaseException flags the error; test added.
  - `[low]` `[reject]` (edge 2) non-dict tool result crashes the wrapper — SDK tool handlers must return a dict; the SDK fails on it anyway.
  - `[medium]` `[patch]` (edge 3) tracer.record raising in the tool wrapper `finally` — same root as blind 5.
  - `[maybe-false]` `[reject]` (edge 4) negative usage counts raise — the SDK reports token counts as non-negative; would be low if real.
  - `[medium]` `[patch]` (edge 5) validation failure traced as success — same root as verification-gap other 1.
  - `[medium]` `[defer]` (edge 6) child inherits ambient credentials — same root as blind 11.
  - `[medium]` `[patch]` (edge 7) getMessage raising in the filter — same root as blind 4.
  - `[medium]` `[patch]` (edge 8) Langfuse construction raising crashes bootstrap — same root as blind 5.
  - `[low]` `[patch]` (edge 9) stale redactor on re-install — same root as blind 6.
  - `[medium]` `[defer]` (edge 10) later or non-propagating handlers unfiltered — deferred.
  - `[low]` `[patch]` (edge 11) metadata key overwrite — same root as blind 13.
  - `[low]` `[reject]` (edge 12) send after flush parents to an ended root — flush is the run's last act; no caller sends after it.
  - `[low]` `[patch]` (edge 13) smoke script prints None and returns 0 — returns 1 with a message; test added.
  - `[low]` `[patch]` (edge 14) secret with surrounding whitespace — values stripped; test added.
  - `[low]` `[patch]` (edge 15) names joined by `_`/digits — same root as blind 3.
  - `[medium]` `[patch]` (edge 16) unseparated phones — same root as blind 2.
  - `[low]` `[patch]` (edge 17) secret_key=, private_key=, Basic auth — names and scheme added; tests added.
  - `[low]` `[patch]` (edge 18) quoted value with spaces partly kept — redacted to the closing quote; test added.
  - `[medium]` `[patch]` (edge 19) dict value under sensitive key — same root as blind 1.
  - `[maybe-false]` `[patch]` (edge 20) self-referencing value raises RecursionError out of record — guarded with blind 5; test with a cyclic dict.
  - `[maybe-false]` `[patch]` (edge 21, claim) non-SDK exceptions leave calls out of the trace — same root as verification-gap other 2.
  - `[maybe-false]` `[defer]` (edge 22, claim) "every log record" overstated — same root as edge 10.

## Design Notes

`RunTracer` is the only `TracePort` implementation; sinks only ship already-redacted events, so a new sink cannot forget redaction. Hook decisions and revisions get emitters in Stories 3.2 and 3.9 via `tracer.record(TraceEvent(kind=...))`. Langfuse observations are created after the fact, so their timestamps are send time; true durations go in metadata.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: all pass
- `uv run pytest && uv run python scripts/check_domain_coverage.py coverage.json` -- expected: pass, coverage ≥ 85%, domain ≥ 95%

**Manual checks (if no CLI):**
- Owner: `uv run --env-file .env python scripts/trace_smoke.py` prints a trace URL; the trace in Langfuse shows `[PERSON]`/`[SECRET]`, no names.

## Auto Run Result

**Summary:** Every live agent call and tool run is now traced through `TracePort` (`RunTracer`), with tokens and SDK-reported cost summed by code per run. Every trace event and log record is redacted in-process first: names and companies from the committed pools (moved to `delivery_contracts`), emails, phones, credential shapes and the run's own secret values. Langfuse 5.x is the real sink and also gets the redactor as its mask. The CLI child keeps no session transcript, sends no telemetry and sees no non-Anthropic secrets.

**Files:**
- `src/delivery_contracts/name_pools.py` (moved), `src/mcp_delivery_data/name_pools.py` (re-export) -- shared pools.
- `src/delivery_copilot/domain/redaction.py` -- `Redactor`.
- `src/delivery_copilot/domain/tracing.py` -- event kinds, `Usage`, `TraceEvent`, `RunCost`, `summarize_cost`.
- `src/delivery_copilot/ports/trace.py` -- `TracePort`.
- `src/delivery_copilot/adapters/trace_run.py`, `trace_langfuse.py`, `log_redaction.py` -- tracer, sinks, log filter.
- `src/delivery_copilot/adapters/llm_claude_sdk.py` -- `agent_call`/`tool_call` events, child env and no session persistence.
- `src/delivery_copilot/bootstrap/tracing.py`, `bootstrap/llm.py` -- wiring and secret reading.
- `scripts/trace_smoke.py` -- owner's manual Langfuse check.
- Tests for each module, plus `tests/delivery_copilot/test_redacted_fake_run.py` (AC fake run).
- `pyproject.toml`, `uv.lock` (langfuse 5.2.0), `docs/build-log.md`, `deferred-work.md`.

**Review:** 51 findings. Patched: 32 rows in 19 roots (medium 8 roots, low 11 roots), plus one follow-up fix so hex IDs are not hit by the letter-only name boundaries. Deferred: 4 roots (frontmatter). Rejected: 9 false, 4 low/maybe-false with reasons in the triage log.

**Follow-up review recommendation:** true — eight medium roots were patched in one pass. The named unverified risk is the widened redaction regexes (phones, letter boundaries, quoted assignments): a fresh review should hunt for new over- or under-redaction cases, especially in trace metadata and IDs.

**Verification:** `ruff format --check`, `ruff check`, `mypy` (strict, 92 files), `lint-imports` (11 kept), `pytest` 786 passed, coverage 99.85%, domain coverage 100%. No real model or Langfuse call made.

**Residual risks:** the Langfuse trace layout is checked only against a fake client until the owner runs `scripts/trace_smoke.py`; pooled names that are common words (Wren, Juniper, Kestrel) are over-redacted; tracing and log redaction take effect only once Story 2.1 wires them into a run.
