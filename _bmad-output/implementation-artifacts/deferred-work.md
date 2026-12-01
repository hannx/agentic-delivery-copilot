# Deferred Work

- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-project-scaffold-with-enforced-quality-gates.md`
  summary: Forbid I/O and SDK packages in delivery_copilot.domain via import-linter include_external_packages.
  evidence: The domain contract checks only project modules; domain could import httpx/sqlite3/an SDK and all gates pass.
- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-project-scaffold-with-enforced-quality-gates.md`
  summary: Enforce that environment variables (secrets) are read only in delivery_copilot.bootstrap.
  evidence: AD-11 rule is documented but no lint rule or test checks os.environ/os.getenv use outside bootstrap.
- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-project-scaffold-with-enforced-quality-gates.md`
  summary: Pin GitHub Actions to commit SHAs.
  evidence: actions/checkout and astral-sh/setup-uv use movable tags; do it once the GitHub remote exists.
- source_spec: `_bmad-output/implementation-artifacts/spec-1-1-project-scaffold-with-enforced-quality-gates.md`
  summary: Prove the ruff, mypy and lint-imports pre-commit hooks block bad code, like the gitleaks hook test.
  evidence: Those hooks are only checked by id; CI still runs the same commands, so only the local half is unverified.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-1-llmport-locked-down-agent-runtime.md`
  summary: The offline Skill test drives the CLI from argv only, so the SDK's initialize request (which carries the `skills` filter) is not exercised.
  evidence: In that test the init listing still shows the CLI's built-in skills (e.g. code-review); they cannot run because `--tools ""` removes the Skill tool, but an end-to-end check through `query()` with a stub API would prove the filter too.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-1-llmport-locked-down-agent-runtime.md`
  summary: Built-in CLI plugins (telemetry, privacy, agents-md, plugin-authoring) still load next to `copilot-agents`.
  evidence: The `system/init` plugins list of the offline test; decide whether to disable them via settings in Story 3.2 or 3.3. Story 3.3 turned off CLI telemetry and error reporting through the child env (`DISABLE_TELEMETRY`, `DISABLE_ERROR_REPORTING`, `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`) and session persistence (`--no-session-persistence`); the plugins themselves still load.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-1-llmport-locked-down-agent-runtime.md`
  summary: Default effort per role (analysts medium, writer/orchestrator/editor high, verifier low) is a starting guess.
  evidence: AD-9 fixes models but not effort levels; confirm with the first eval run and move into Program config in Story 2.1.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-1-llmport-locked-down-agent-runtime.md`
  summary: The pytest secret guard covers `os.environ` and `os.getenv` only.
  evidence: Direct `posix.environ` access or reading a `.env` file from disk is not caught; the AD-11 bootstrap-only rule (deferred from Story 1.1) would close that.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-3-traces-and-logs-without-personal-data-or-secrets.md`
  summary: The redacting log filter sits on the handlers that exist when `install_log_redaction` runs.
  evidence: A handler added later (e.g. by a CLI that configures logging after bootstrap) is unfiltered; wire the call into the CLI's logging setup when Story 2.x adds the CLI, or add a test that every root handler carries the filter.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-3-traces-and-logs-without-personal-data-or-secrets.md`
  summary: `tool_call` events do not name the agent role that called the tool.
  evidence: Tools are wrapped once per adapter and shared by roles; parallel analysts (Story 3.8) may want the role on each tool event, e.g. by wrapping tools per call.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-3-traces-and-logs-without-personal-data-or-secrets.md`
  summary: The Langfuse trace layout (root span plus children on a seeded trace ID) is checked only against a fake client.
  evidence: Langfuse 5.2 marks every observation started with a `trace_context` as a root; the owner's `scripts/trace_smoke.py` run is the first check of how the trace looks in the Langfuse UI.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-3-traces-and-logs-without-personal-data-or-secrets.md`
  summary: `CHILD_ENV` is a blocklist: the SDK merges the parent environment first, so a secret not named there still reaches the CLI child.
  evidence: Kept by Story 3.2, whose acceptance criteria do not cover the child environment; an allowlist (only the Anthropic key and the variables the CLI needs) would close it.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-2-guarded-agent-calls-allow-list-write-guard-spend-cap-and-error-log.md`
  summary: Hook matchers run without `on_failure="block"`, so a hook callback that crashes inside the SDK counts as no decision.
  evidence: The callback catches every exception itself and denies (fail closed), so this only matters if the SDK fails to call it; `on_failure="block"` needs a CLI capability the offline tests cannot prove.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-2-guarded-agent-calls-allow-list-write-guard-spend-cap-and-error-log.md`
  summary: The guard hooks are tested by calling the callback directly; no test drives a tool call through the SDK control channel and sees it blocked.
  evidence: Review found that the CLI's own `StructuredOutput` tool also reaches the hook (now always allowed). Once Story 3.5 registers a real tool, a live or mocked control-channel run should confirm that a call off the allow-list is denied and logged.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-2-guarded-agent-calls-allow-list-write-guard-spend-cap-and-error-log.md`
  summary: The write guard is lexical and resolves relative strings against the run folder, while a tool may resolve them against its own working directory.
  evidence: No product tool takes a path yet. A path-taking tool (Story 3.5 or later) must resolve against the run folder, or the check should be narrowed to declared path arguments.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-2-guarded-agent-calls-allow-list-write-guard-spend-cap-and-error-log.md`
  summary: The hook's turn backstop counts tool calls against `max_turns`, while the SDK counts assistant turns, so parallel tool calls can trip the backstop early.
  evidence: Measure the analysts' tool-call counts in Stories 3.5–3.8, then raise the backstop or add a separate `max_tool_calls` setting.
- source_spec: `_bmad-output/implementation-artifacts/spec-6-1-deterministic-query-tools-that-register-their-results-as-facts.md`
  summary: The hours tool gives hours by Work Item in a Workstream, not by cause category.
  evidence: The source data has no cause field; splitting hours by cause from Work Item descriptions is a judgment for Story 6.2's Work Item reader, which can group the tool's per-Work-Item hours facts.
