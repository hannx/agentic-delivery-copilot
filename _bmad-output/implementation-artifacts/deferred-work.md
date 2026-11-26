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
  evidence: The `system/init` plugins list of the offline test; decide whether to disable them via settings in Story 3.2 or 3.3.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-1-llmport-locked-down-agent-runtime.md`
  summary: Default effort per role (analysts medium, writer/orchestrator/editor high, verifier low) is a starting guess.
  evidence: AD-9 fixes models but not effort levels; confirm with the first eval run and move into Program config in Story 2.1.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-1-llmport-locked-down-agent-runtime.md`
  summary: Tools outside the allow-list rely on the CLI's default permission handling; there is no `can_use_tool` or PreToolUse guard yet.
  evidence: Story 3.2 adds the allow-list hook that blocks and logs such calls.
- source_spec: `_bmad-output/implementation-artifacts/spec-3-1-llmport-locked-down-agent-runtime.md`
  summary: The pytest secret guard covers `os.environ` and `os.getenv` only.
  evidence: Direct `posix.environ` access or reading a `.env` file from disk is not caught; the AD-11 bootstrap-only rule (deferred from Story 1.1) would close that.
