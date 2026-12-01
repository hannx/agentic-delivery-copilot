---
title: 'Story 3.2: Guarded agent calls: allow-list, write guard, spend cap and Error Log'
type: 'feature'
created: '2026-12-01'
status: 'done'
baseline_revision: '7f262cd0f7144bbe592d26ced527fda828d65d3d'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-3-context.md'
warnings: ['oversized']
deferred:
  - summary: >-
      The guard hooks are proven only by calling the callback directly; no test drives a tool call through the SDK control channel and sees it blocked.
    evidence: |-
      Unverified: the deny-output format and the PreToolUse input fields rest on the pinned SDK 0.2.189 source. To settle it, run a live call, or one against a mocked control channel, once Story 3.5 registers a real tool, and check that a call outside the allow-list is denied and logged. The StructuredOutput finding shows the CLI's built-in tools can surprise the hook.
    location: >-
      src/delivery_copilot/hooks/guards.py
    severity: medium (unverified)
  - summary: >-
      The write guard is lexical: it resolves relative strings against the run folder, but a tool may resolve them against its own working directory.
    evidence: |-
      Unverified, because no product tool takes a path yet. The SDK child runs with cwd set to the runtime directory, and in-process tools run in the parent's cwd. Story 3.5 and later should make any path-taking tool resolve against the run folder, or limit the check to declared path arguments.
    location: >-
      src/delivery_copilot/domain/guards.py
    severity: medium (unverified)
  - summary: >-
      The hook's turn backstop counts tool calls against max_turns, while the SDK counts assistant turns, so parallel tool calls can trip the backstop before the SDK limit.
    evidence: |-
      One assistant turn may hold several tool calls. To settle it, measure the analysts' real tool-call counts in Story 3.5-3.8, then either set the backstop above max_turns or add a separate max_tool_calls setting.
    location: >-
      src/delivery_copilot/hooks/guards.py
    severity: medium (unverified)
---

<intent-contract>

## Intent

**Problem:** Agent calls have no guards: nothing blocks a tool outside a role's allow-list, a path outside the run folder or into `evals/`, a run that spends past a cap, or a call that never ends; and there is no Error Log to record failed checks (FR-38, FR-44, FR-45, FR-47, AD-7, AD-17).

**Approach:** Pure domain checks returning one `CheckResult`; an Error Log entry model in `delivery_contracts` stored in a new append-only StatePort table; a PreToolUse SDK hook (built per run in `hooks`, passed to the SDK adapter by bootstrap) that runs the allow-list, turn and path checks, writes an entry and a `hook_decision` trace event, and denies; per-call `max_budget_usd`, `max_turns` and a timeout in the adapter; an application step runner that runs agent steps under the run's spend cap from config, stops gracefully at the cap, and feeds the Run Report and run record.

## Boundaries & Constraints

**Always:**
- Checks are pure functions in `domain` returning `CheckResult`; hooks, adapter and application only call them (AD-7). Every failed check with a run writes exactly one `ErrorLogEntry` (caught_by `check`).
- Entries never hold raw tool argument values or paths (they may carry the user's home path or secrets): only tool name, role, argument key path and a fixed code-written detail.
- The hook never raises: an internal failure denies the call (fail closed) and is logged.
- Error Log table: `0002_error_log.sql`, UPDATE/DELETE-abort triggers, no foreign key to `runs` (entries are written before the run is recorded).
- Spend cap and timeout from `ProgramConfig.run_budget`; `max_turns` per role in `ModelRoleSettings`; values written into `config/programs/PRG-ERP.toml` with comments.
- Spent cost is read from the run's `TracePort.cost_summary()` (trace data, FR-54); a call gets `max_budget_usd = cap - spent`.
- SDK facts come from the pinned `claude-agent-sdk==0.2.189` source (see Code Map).
- TDD; fake LLMPort only; no real model, key or network.

**Never:**
- No analyst, prompt, Skill or real tool (Stories 3.5–3.8); no injection flagging (3.4); no revise loop (3.9).
- No `on_failure="block"` on hook matchers (needs a CLI capability the offline tests cannot prove).
- No edits to `sprint-status.yaml`; no new sub-packages; no local paths in committed files.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Allowed tool | risk_analyst calls `mcp__copilot__<allowed>` | `{}` (allow); `hook_decision` event allow | — |
| Tool off list | role calls `Bash` or another role's tool | deny with reason; entry `tool_not_allowed`, found_by `tool_allow_list` | — |
| Path escapes | arg `../../evals/x`, `/etc/x`, `~/x` | deny; entry `write_outside_run_folder` | — |
| Protected path | arg `evals/answer_key.json` even inside run folder | deny; entry `protected_path_access` | — |
| Harmless slash | arg `A/B testing` | allow (resolves inside run folder) | — |
| Turn backstop | tool calls in one session > role `max_turns` | deny; entry `turn_limit_reached` | — |
| Hook fails inside | Error Log write raises `StateError` | deny anyway; error logged | not raised |
| Cap reached between steps | spent ≥ cap before a step | that and later steps `not run`; one entry `budget_exhausted` | — |
| SDK budget stop | result subtype `error_max_budget_usd` (as result or then `ResultError`) | `LLMBudgetExceededError`; runner stops, later steps `not run` | entry `budget_exhausted` |
| SDK turn stop | subtype `error_max_turns` | `LLMTurnLimitError`; that step incomplete, others run | entry `turn_limit_reached` |
| Call hangs | stream exceeds `call_timeout_seconds` | `LLMTimeoutError`; step `failed` | traced as error |
| Outbound tool | toolbox holds `send_email` / `post_to_slack` | adapter construction refuses | `LLMConfigError` |

</intent-contract>

## Code Map

- `src/delivery_contracts/error_log.py` (new) -- `ErrorType` StrEnum (AD-17 seven + `tool_not_allowed`, `write_outside_run_folder`, `protected_path_access`, `turn_limit_reached`, `budget_exhausted`), `CaughtBy` (`check`, `person`), `ErrorLogEntry(ContractModel)`: program_id, run_id (SimpleName), error_type, source_refs tuple[Text], found_by Text, caught_by, detail Text, recorded_at AwareDatetime.
- `src/delivery_contracts/model_roles.py` -- add `max_turns` (int, 1..50, default 12) to `ModelRoleSettings`.
- `src/delivery_contracts/program_config.py` -- `RunBudget(max_budget_usd: ConfigDecimal = 5, call_timeout_seconds: float 1..3600 = 900)`, `ProgramConfig.run_budget: RunBudget = RunBudget()`.
- `src/delivery_copilot/domain/checks.py` (new) -- `CheckResult` (check, passed, error_type, detail, source_refs; `ok`/`failed` constructors, failed needs a type) and `error_log_entry(result, *, program_id, run_id, recorded_at)`.
- `src/delivery_copilot/domain/guards.py` (new) -- `check_tool_allowed`, `check_tool_is_internal` (name/description outbound words: email, mail, send, post, slack, teams, notify, message, stakeholder, webhook, publish), `check_tool_paths(tool_input, run_folder: PurePosixPath, protected=frozenset({"evals"}))` (every string value, recursively; lexical normpath; leading `~` or absolute outside folder fails), `check_spend(spent, cap)`, `check_turns(count, limit)`.
- `src/delivery_copilot/domain/agent_run.py` (new) -- `AgentPartStatus` (completed, not_run, stopped_at_cap, turn_limit, failed), `AgentPartResult`, `AgentRunSummary(max_budget_usd, cost: RunCost, parts)` with `incomplete_parts`; `format_budget_line`.
- `src/delivery_copilot/domain/runs.py` -- `AgentBudgetRecord` (cap, cost or None, calls, calls_without_cost, input/output/total tokens, incomplete parts); `RunRecord.agent_budget: AgentBudgetRecord | None = None`.
- `src/delivery_copilot/domain/run_report.py` -- `ReportInputs.agents: AgentRunSummary | None`, `ReportInputs.error_log: tuple[ErrorLogEntry, ...]`; `RunReport.agent_notices` (part, status text) and `budget_line`.
- `src/delivery_copilot/domain/report_section_error_log.py` (new, order 950) -- this run's entries: type, found by, caught by, source refs, detail; key `error_log`, no datasets.
- `src/delivery_copilot/ports/state.py` -- `ErrorLogPort(Protocol)`: `record_error(entry)`, `error_log(program_id, run_id)`; `StatePort` extends it. `ports/run_store.py` -- `run_folder(record) -> Path`.
- `src/delivery_copilot/ports/llm.py` -- `LLMRequest.max_budget_usd: Decimal | None = None` (not in `input_key`); `LLMBudgetExceededError`, `LLMTurnLimitError`, `LLMTimeoutError` (all `LLMCallError`).
- `src/delivery_copilot/adapters/state_sqlite.py` + `state_migrations/0002_error_log.sql` -- insert/select entries in order.
- `src/delivery_copilot/adapters/run_store_files.py` -- public `run_folder` (wraps `_folder`).
- `src/delivery_copilot/adapters/llm_claude_sdk.py` -- `ClaudeSdkLLM(..., hooks: HookFactory | None, call_timeout_seconds: float | None)`; `HookFactory = Callable[[AgentRole], dict[HookEvent, list[HookMatcher]]]`; options add `hooks`, `max_turns`, `max_budget_usd`; `anyio.fail_after` around the stream; subtype mapping on result and on exception-after-result; toolbox checked with `check_tool_is_internal`.
- `src/delivery_copilot/adapters/llm_fake.py` -- `FakeLLM(canned, tracer=None, usage=None, cost_usd=None)`: canned items may be exceptions to raise; with a tracer each call records an `agent_call` event.
- `src/delivery_copilot/hooks/guards.py` (new) -- `AgentGuards(program_id, run_id, run_folder, roles, error_log, tracer, clock)`; `for_role(role)` → `{"PreToolUse": [HookMatcher(hooks=[callback])]}`; allowed names = `mcp__copilot__<tool>` + `Skill` when the role has Skills; tool-call count per `session_id`; deny output `{"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": ...}}`.
- `src/delivery_copilot/agents/toolbox.py` (new) -- `PRODUCT_TOOLS: tuple[SdkMcpTool[Any], ...] = ()`, the registry of every product tool.
- `src/delivery_copilot/application/agent_steps.py` (new) -- `AgentInputs`, `AgentStep(part, role, build)`, `AgentRunContext`, `LLMFactory`, `run_agent_steps(...) -> AgentRunSummary` (sequential; Story 3.8 makes them parallel).
- `src/delivery_copilot/application/weekly_run.py` -- optional `agent_steps=()`, `llm_factory=None`; after compute: run steps, put summary and the run's Error Log into `ReportInputs`, `agent_budget` into the record.
- `src/delivery_copilot/bootstrap/llm.py` -- `build_llm_port(..., hooks=None, call_timeout_seconds=None)`, default tools `PRODUCT_TOOLS`; `build_guarded_llm(context, *, config, state, clock, mode, recordings_dir)`. `bootstrap/weekly_run.py` -- passes it as `llm_factory`.
- `src/delivery_copilot/adapters/templates/run_report/page.html.j2`, `sections/error_log.html.j2` -- spend-cap row in the header; "Incomplete agent work" notices after data gaps.
- SDK 0.2.189 facts: `ClaudeAgentOptions.hooks: dict[HookEvent, list[HookMatcher]] | None`, `max_turns`, `max_budget_usd` (float); `HookMatcher(matcher, hooks, timeout, on_failure)`; callback `(input, tool_use_id, context) -> HookJSONOutput`; `PreToolUseHookInput` has `session_id`, `tool_name`, `tool_input`; result subtypes `error_max_turns`, `error_max_budget_usd`; after an error result the stream raises `ResultError` (a `ClaudeSDKError`) with `.subtype`.

## Tasks & Acceptance

**Execution:**
- `tests/delivery_contracts/test_error_log.py`, then `error_log.py`; extend `test_model_roles.py`, `test_program_config.py` -- shapes and validation.
- `tests/delivery_copilot/domain/test_checks.py`, `test_guards.py`, `test_agent_run.py`, `test_report_section_error_log.py`, extend `test_runs.py`, `test_run_report.py` -- every matrix check row, budget line, notices.
- `tests/delivery_copilot/adapters/test_state_sqlite.py` -- entries round-trip, append-only triggers refuse UPDATE/DELETE, other runs filtered.
- `tests/delivery_copilot/hooks/test_guards.py`, then `hooks/guards.py` -- matrix hook rows through the real callback with a fake error log, tracer and clock.
- `tests/delivery_copilot/adapters/test_llm_claude_sdk.py`, `test_llm_fake.py` -- options, subtype mapping, timeout, outbound refusal, fake costs.
- `tests/delivery_copilot/application/test_agent_steps.py`, extend `test_weekly_run.py`, `tests/delivery_copilot/bootstrap/test_bootstrap_llm.py` -- runner rows and the AC fake run.
- `tests/delivery_copilot/test_no_outbound_tools.py` -- enumerate registered tools and every role's options.
- `config/programs/PRG-ERP.toml`, `docs/build-log.md`, `deferred-work.md` -- config values, row, close/keep items.

**Acceptance Criteria:**
- Given a failed `CheckResult` from any guard, when it is recorded, then exactly one `ErrorLogEntry` in the AD-17 shape is in the StatePort table and the table refuses UPDATE and DELETE.
- Given the PreToolUse hook for a role, when a tool outside the allow-list, a path outside the run folder, or an `evals/` path is requested, then the hook returns deny, writes one entry and a `hook_decision` event; and given every registered tool and every role's SDK options, then no tool can send email, post to a channel or reach Stakeholders.
- Given a Weekly Run with three fake agent steps, a cap of USD 1.00 and a fake costing USD 0.60 per call, when it runs, then the third step is not run, the Run Report names it as incomplete with the spend cap reason and shows cap, cost and tokens, `run.json` and the state run record hold the agent budget, and one `budget_exhausted` entry is written.

## Spec Change Log

## Review Triage Log

### 2026-12-01 — Review pass
- verdicts: 33 findings — high 1, medium 8, low 10, false 8, maybe-false 6
- findings:
  - `[false]` `[reject]` (intent 1) Production Weekly Run passes no agent steps — the AC places the spend-cap run "in a test with a fake LLMPort"; analysts arrive in Stories 3.5–3.8, and bootstrap already wires the guarded factory.
  - `[maybe-false]` `[defer]` (intent 2) Hooks never driven through the SDK — needs a live or mocked control-channel run; deferred as medium (unverified).
  - `[low]` `[reject]` (intent 3) Outbound enumeration loops over an empty registry — by design until Story 3.5; adapter construction enforces the same check on every tool at runtime.
  - `[maybe-false]` `[defer]` (intent 4) Lexical path guard vs a real write target — same root as blind 5, deferred.
  - `[false]` `[reject]` (intent 5) Existing checks do not write entries — AD-7 lists checks as hooks, adapter marking/redaction/messaging and the gate; ID collisions and quarantine are boundary validation (AD-8), not AD-7 checks. No other AD-7 check exists yet.
  - `[false]` `[reject]` (intent 6) Spend ends above the cap in the AC test — the AC asks for a graceful stop at the cap; in live calls each call gets `cap - spent` as the SDK's `max_budget_usd`, and the AC test's fake ignores it on purpose.
  - `[false]` `[reject]` (intent 7) Turn stop not in the AC run — covered by its own runner and adapter tests; the AC does not ask for it in the same run.
  - `[high]` `[patch]` (blind 1) Hook denies the CLI's `StructuredOutput` tool, so every real call would fail — confirmed in the bundled CLI (`name:Da`, `Da="StructuredOutput"`, read-only tool). Fixed: always allowed, no turn count, no path check; test added.
  - `[medium]` `[patch]` (blind 2) Model-supplied tool name copied into the Error Log and Run Report — fixed: the name is shown only if it matches a safe pattern, else a fixed text; test added.
  - `[false]` `[reject]` (blind 3) Hook can raise if the tracer raises — the TracePort contract says `record` never raises, and `RunTracer.record` (the only implementation) is fully guarded (Story 3.3).
  - `[medium]` `[patch]` (blind 4) Unknown-cost calls count as free against the cap — fixed: an unknown spend counts as the cap reached (fail closed), with one `budget_exhausted` entry; test added.
  - `[maybe-false]` `[defer]` (blind 5) Path base mismatch (cwd vs run folder) — no tool takes a path yet; deferred as medium (unverified).
  - `[medium]` `[patch]` (blind 6) Turn limit: one entry per denied call; tool calls vs turns — fixed: one turn-limit entry per session. The calls-vs-turns semantics are deferred as medium (unverified). The extra SDK-stop entry comes from a different check, so it stays.
  - `[medium]` `[patch]` (blind 7) Timeout catches any TimeoutError and leaves the stream open — fixed with `move_on_after` and `cancelled_caught`, and the stream is closed after a timeout; tests added.
  - `[low]` `[reject]` (blind 8) `build` raising or role mismatch crashes the run — a programming error that fails loudly; not a model failure, which is what NFR-4 and the docstring promise to survive.
  - `[low]` `[reject]` (blind 9) Timeout has no status or entry of its own; NOT_RUN text hard-coded — the spec matrix makes a timeout a traced `failed` step, and the NOT_RUN branch with no model is unreachable (no model is built only when there are no steps).
  - `[low]` `[reject]` (blind 10) Path check could block prose (`~10%`) — product tools take IDs, and narrowing the check adds key-level rules; revisit with the first real tool (see the deferred path-base item).
  - `[medium]` `[patch]` (blind 11) Outbound word list misses synonyms — same root as edge 7, fixed there.
  - `[low]` `[reject]` (blind 12) USD rounding repeated in three modules — each is display formatting in its own module; consolidating is a refactor, not a defect anyone meets.
  - `[low]` `[patch]` (blind 13) Missing tests (StructuredOutput, incomplete cost, timeout) — added with the related fixes.
  - `[maybe-false]` `[reject]` (verification-gap other 1) Unknown-cost calls are free — same root as blind 4, patched.
  - `[low]` `[reject]` (verification-gap other 2) Hook allows any Skill — the SDK `allowed_tools` lists only `Skill(copilot-agents:<role skill>)`, and the `skills` option loads only the role's own Skills; a hook branch would only repeat that.
  - `[medium]` `[patch]` (verification-gap other 3) Any TimeoutError treated as the deadline — same root as blind 7, fixed.
  - `[medium]` `[patch]` (edge 1) Undercounted spend passes the cap — same root as blind 4, fixed.
  - `[maybe-false]` `[patch]` (edge 2) A timed-out call's cost is lost — the fail-closed rule from blind 4 now stops the run when the spend is unknown.
  - `[low]` `[reject]` (edge 3) `build` raising after spend crashes the run — same as blind 8.
  - `[false]` `[reject]` (edge 4) `llm_factory` raising loses the run — the factory runs before any spend and raises on a configuration error, which should fail loudly.
  - `[false]` `[reject]` (edge 5) Hook raises when the tracer raises — same refutation as blind 3.
  - `[low]` `[reject]` (edge 6) Any Skill passes the hook — same as verification-gap other 2.
  - `[medium]` `[patch]` (edge 7) camelCase `sendEmail` passes the outbound check — confirmed: lowercasing before `[a-z]+` makes it one word. Fixed: camelCase split plus more synonyms; tests added.
  - `[low]` `[patch]` (edge 8) `Evals/` passes the protected check on macOS — fixed: segments compared in lower case; test added.
  - `[maybe-false]` `[patch]` (edge 9) Agent-supplied tool name in an entry — same root as blind 2, fixed.
  - `[false]` `[reject]` (edge 10, claim) "No tool can send" rests on a weak word match — the blocklist gap is real and patched (edge 7). The claim is also enforced by `tools=[]`, strict MCP config and a registry with only reviewed product tools.

## Design Notes

Deferred items: closes 3.1 "cost dropped" (recorded via `agent_budget`), 3.1 "no timeout/max_turns", 3.3 "hook decisions not emitted" (revisions stay with 3.9). Keeps 3.3 CHILD_ENV blocklist deferred: no AC covers the child environment.

Path check is lexical: `normpath(run_folder / value)` must stay under `run_folder` and contain no protected segment. Product tools take IDs, not paths, so any escaping string is suspicious; relative strings like `A/B` resolve inside and pass.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: all pass
- `uv run pytest && GITHUB_ACTIONS=true uv run pytest` -- expected: pass, coverage ≥ 85%, domain ≥ 95%

## Auto Run Result

**Summary:** Every agent call now runs behind guards:
- A PreToolUse hook per role. It blocks tools that are off the allow-list, paths that leave the run folder or reach `evals/` (case-insensitive), and tool calls past the turn backstop. The CLI's own `StructuredOutput` tool is always allowed.
- A per-call `max_budget_usd` (what is left of the run's cap), `max_turns` and a wall-clock timeout.
- A step runner that stops gracefully at the run's spend cap from config. It fails closed when spend cannot be measured.

Every failed check writes one AD-17 Error Log entry into a new append-only StatePort table, and each hook decision is traced. The Run Report shows the spend-cap line (cap, cost, tokens), which agent parts are incomplete and why, and this run's Error Log. `run.json` and the state run record keep the agent budget. Construction refuses any tool whose name or description could reach people.

**Files:**
- `src/delivery_contracts/error_log.py`: Error Log entry, error types, caught-by.
- `src/delivery_contracts/model_roles.py`, `program_config.py`, `config/programs/PRG-ERP.toml`: `max_turns` per role, `run_budget` (USD 5 cap, 900 s timeout).
- `src/delivery_copilot/domain/checks.py`, `guards.py`: `CheckResult` and its entry; the allow-list, outbound, path, spend and turn checks; safe tool names.
- `src/delivery_copilot/domain/agent_run.py`, `runs.py`, `run_report.py`, `report_section_error_log.py`: step outcomes, budget line, `AgentBudgetRecord`, report inputs and notices, Error Log section.
- `src/delivery_copilot/ports/state.py`, `run_store.py`, `llm.py`: `ErrorLogPort`, `run_folder`, per-call budget and the stop errors.
- `src/delivery_copilot/adapters/state_sqlite.py`, `state_migrations/0002_error_log.sql`: append-only Error Log table.
- `src/delivery_copilot/adapters/llm_claude_sdk.py`, `llm_fake.py`, `run_store_files.py`, templates: hooks, limits and timeout in the options; subtype mapping; fake costs and canned errors; report markup.
- `src/delivery_copilot/hooks/guards.py`: `AgentGuards`, the PreToolUse hook.
- `src/delivery_copilot/agents/toolbox.py`: `PRODUCT_TOOLS` registry (empty until 3.5).
- `src/delivery_copilot/application/agent_steps.py`, `weekly_run.py`: step runner under the cap; Weekly Run wiring.
- `src/delivery_copilot/bootstrap/llm.py`, `weekly_run.py`: `build_guarded_llm` and the run's factory.
- Tests for each module, including `tests/delivery_copilot/hooks/test_guards.py`, `application/test_agent_steps.py`, `test_no_outbound_tools.py` and the AC run in `application/test_weekly_run.py`; `docs/build-log.md`, `docs/run-report-sections.md`, `deferred-work.md`.

**Review:** 33 findings. Patched 7 roots: high 1 (StructuredOutput denied), medium 5 (agent-supplied tool name, unmeasured spend, repeated turn entries, timeout detection and stream close, camelCase outbound names), low 1 (case-insensitive `evals`). Deferred 3 (frontmatter): SDK round-trip of the hooks, path base, and tool calls vs turns. Every rejected finding is in the triage log with its reason.

**Follow-up review recommendation:** true, because one high and five medium entries were patched in one pass. The named unverified risk is the hook's behaviour inside a real CLI session. The StructuredOutput miss shows the CLI can route built-in tools through the hook in ways the offline fakes do not. A fresh pass should check the hook against real PreToolUse inputs once Story 3.5 registers a tool.

**Verification:** passed: `ruff format --check`, `ruff check`, `mypy` (strict, 249 files), `lint-imports` (11 kept), `pytest` 2600 passed, `GITHUB_ACTIONS=true pytest` 2600 passed, coverage 99.36%, domain 99.8%. No real model call or API key was used.

**Residual risks:**
- Spend cap, timeout and turn defaults (USD 5, 15 minutes, 12) are guesses until the first measured run.
- The outbound check is a word list, backed by `tools=[]` and strict MCP config.
- The Weekly Run passes no agent steps until the analyst stories.
