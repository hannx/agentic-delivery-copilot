---
title: 'Story 3.1: Model access through LLMPort with a locked-down agent runtime'
type: 'feature'
created: '2026-11-26'
status: 'done'
baseline_revision: 'd61658acc8cb9f4e72f7ad2daadf660144e1179f'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-3-context.md'
warnings: ['oversized']
deferred:
  - summary: >-
      Replay key covers role, prompts and schema but not the role's model, effort, tools or Skills, so a role-setting change still replays old recordings.
    evidence: |-
      ports/llm.py input_key hashes only request fields; ReplayLLM has no ModelRoles. Story 7.1 needs a recorded call to miss after such a change; fold the resolved role settings into the key or check them on load.
    location: >-
      src/delivery_copilot/ports/llm.py
    severity: medium
  - summary: >-
      LLMPort returns only the validated model; cost, tokens, turns and session ID from ResultMessage are dropped.
    evidence: |-
      Story 3.2 (spend cap, recorded budget) and Story 3.3 (cost from traces) need them; plan an envelope or a usage callback there.
    location: >-
      src/delivery_copilot/adapters/llm_claude_sdk.py
    severity: medium
  - summary: >-
      Live calls inherit the parent environment and the CLI writes session transcripts (full prompts) under the real ~/.claude/projects.
    evidence: |-
      build_options sets no env and no transcript/session-persistence control; prompts carry synthetic source text only, but AD-15 isolation and the run-folder write rule argue for an explicit env and storage location in Story 3.2/3.3.
    location: >-
      src/delivery_copilot/adapters/llm_claude_sdk.py
    severity: medium
  - summary: >-
      No per-call timeout or max_turns; a CLI stream that never ends would hang a Weekly Run.
    evidence: |-
      _final_result awaits the stream with no limit. Turn limits and budget backstop belong to Story 3.2.
    location: >-
      src/delivery_copilot/adapters/llm_claude_sdk.py
    severity: medium
  - summary: >-
      Exceptions from the SDK stream other than ClaudeSDKError (OSError, ExceptionGroup) are not wrapped as LLMCallError.
    evidence: |-
      unverified: whether the SDK can raise these past its own ClaudeSDKError wrapping; settle by reading the 0.2.189 transport and query paths when Story 3.8 adds per-analyst failure isolation.
    location: >-
      src/delivery_copilot/adapters/llm_claude_sdk.py
    severity: medium (unverified)
  - summary: >-
      The skills filter travels in the SDK initialize request, which the offline argv-only CLI test never sends; CLI built-in skills still appear in init.
    evidence: |-
      They cannot run because tools=[] removes the Skill tool, and roles with Skills get Skill(copilot-agents:<name>) only; an end-to-end check through query() needs a live or mocked control channel.
    location: >-
      tests/delivery_copilot/adapters/test_agent_runtime_skills.py
    severity: low
  - summary: >-
      No import-linter contract keeps claude_agent_sdk out of everything except the SDK adapter and bootstrap.
    evidence: |-
      Same root as the Story 1.1 deferred external-import ban; add include_external_packages contracts together.
    location: >-
      pyproject.toml
    severity: medium
---

<intent-contract>

## Intent

**Problem:** Nothing in the copilot can call a model yet. Agents need one port to a model that tests can fake, the demo can replay offline, and that never picks up the author's Claude Code settings or Skills (AD-9, AD-15, FR-67).

**Approach:** Add `LLMPort` (typed request in, validated Pydantic model out) with four implementations: a Claude Agent SDK adapter that builds a locked-down `ClaudeAgentOptions` per call, a fake with canned outputs, a recording wrapper and a replay port keyed by role plus input hash. Per-role model, effort, tool allow-list and Skills live in `delivery_contracts/model_roles.py` until Story 2.1 folds them into the Program config. Product Skills load only as a local plugin from `delivery_copilot/agents/runtime/`.

## Boundaries & Constraints

**Always:**
- `claude-agent-sdk` pinned exactly (`==0.2.189`, verified on PyPI 2026-11-25 and against the installed `ClaudeAgentOptions`).
- Every SDK call sets: non-empty string `system_prompt`; `setting_sources=[]`; `tools=[]` (or `["Skill"]` only when the role has Skills); `allowed_tools` = exactly the role's in-process tools as `mcp__copilot__<name>` plus `Skill(copilot-agents:<name>)` per role Skill; `mcp_servers` = only the in-process `copilot` server holding exactly the role's tools; `strict_mcp_config=True`; `model` and `effort` from the role; `thinking={"type": "adaptive"}` (never disabled, AD-9); `output_format={"type": "json_schema", "schema": <Model>.model_json_schema()}`; `plugins=[local runtime dir]`; `skills` = the role's qualified Skill names (an explicit list, so the SDK never defaults `setting_sources` to user+project); `cwd` = runtime dir.
- Structured output is validated with the request's Pydantic model; failures raise a specific error naming the role.
- Replay key = role + SHA-256 of canonical JSON (role, system prompt, user prompt, schema title and JSON schema). Records are one JSON file per call, so parallel completion order never matters.
- During pytest, reading any secret named in `.env.example` from `os.environ` raises; secrets are removed from the environment so subprocesses cannot inherit them.
- TDD: each behaviour's test is seen failing first.

**Never:**
- No real model call, no network in tests, no money spent.
- Do not edit Story 1.2 models in `delivery_contracts`, `sprint-status.yaml`, or package `__init__.py` files beyond what is required; no new Python sub-packages (flat modules only, so `tests/test_skeleton.py` is untouched).
- No spend cap, hooks, Error Log or tracing (Stories 3.2, 3.3).
- No silent fallback on a replay miss.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| SDK happy path | SDK yields `ResultMessage(subtype="success", structured_output={...})` | Returns `schema.model_validate(...)` | — |
| SDK error result | `is_error=True` or subtype not `success`, or no `ResultMessage` | — | `LLMCallError` naming role and subtype |
| Bad structured output | dict that fails the schema | — | `LLMCallError` naming role |
| Role tool not in toolbox | allow-listed name missing from the adapter's tools | — | `LLMConfigError` at adapter construction naming role and tool |
| Empty system prompt | `""` or whitespace | — | `ValueError` at request construction |
| Fake exhausted / wrong type | no canned output left for role, or canned type ≠ request schema | — | `FakeLLMError` naming role |
| Replay hit, any order | records written by parallel calls | each request gets its own response | — |
| Replay miss | key not recorded | — | `ReplayMissError` naming role and key |

</intent-contract>

## Code Map

- `pyproject.toml` -- add `claude-agent-sdk==0.2.189` to `dependencies`; no other edits.
- `src/delivery_contracts/model_roles.py` (new) -- `AgentRole` StrEnum (risk_analyst, finance_analyst, scope_analyst, pack_writer, followup_orchestrator, conversational_editor, support_verifier), `Effort` Literal (low, medium, high, xhigh, max = SDK `EffortLevel`), frozen `ModelRoleSettings(model, effort, allowed_tools, skills)`, `ModelRoles` mapping every role, `DEFAULT_MODEL_ROLES` per AD-9 (analysts `claude-sonnet-5-5`; writer, orchestrator, editor `claude-opus-5-5`; verifier `claude-haiku-5-5`). Imports only pydantic.
- `src/delivery_copilot/ports/llm.py` (new) -- `LLMRequest[T]` (role, system_prompt, user_prompt, output_schema; `input_key()`), `LLMPort` Protocol (`async call(request) -> T`), errors `LLMError`, `LLMCallError`, `LLMConfigError`, `ReplayMissError`.
- `src/delivery_copilot/adapters/llm_claude_sdk.py` (new) -- `ClaudeSdkLLM(roles, runtime_dir, tools=(), query=claude_agent_sdk.query)`; public `build_options(request)` for inspection; `call` consumes the message stream.
- `src/delivery_copilot/adapters/llm_fake.py` (new) -- `FakeLLM(canned: Mapping[AgentRole, Sequence[BaseModel]])`, records `requests`.
- `src/delivery_copilot/adapters/llm_recording.py` (new) -- `CallRecordStore(dir)` (`<dir>/<role>/<key>.json` with request summary and response), `RecordingLLM(inner, store)`, `ReplayLLM(store)`.
- `src/delivery_copilot/agents/runtime/` (new, data only) -- local plugin: `.claude-plugin/plugin.json` (name `copilot-agents`), `skills/.gitkeep`. Later Skill stories add `skills/<name>/SKILL.md`. Exposed as `AGENT_RUNTIME_DIR` from new `src/delivery_copilot/agents/runtime_dir.py`.
- `src/delivery_copilot/bootstrap/llm.py` (new) -- `build_llm_port(mode, recordings_dir, roles=DEFAULT_MODEL_ROLES, tools=())` for `live`/`record`/`replay`, wiring `AGENT_RUNTIME_DIR`.
- `tests/conftest.py` -- autouse secret guard (remove secrets, wrap `os.environ`).
- SDK facts (0.2.189): `_apply_skills_defaults` sets `setting_sources=["user","project"]` when `skills` is set and `setting_sources` is None; `--tools ""` removes built-ins; `plugins` → `--plugin-dir`; `SubprocessCLITransport(prompt, options)._build_command()` builds the CLI argv offline when `options.cli_path` is set; bundled CLI at `claude_agent_sdk/_bundled/claude`.

## Tasks & Acceptance

**Execution:**
- `tests/delivery_contracts/test_model_roles.py`, then `src/delivery_contracts/model_roles.py` -- roles, validation (all roles present, tool/Skill name pattern `^[a-z][a-z0-9_-]*$`, model starts `claude-`), AD-9 defaults.
- `tests/delivery_copilot/ports/test_llm_port.py`, then `src/delivery_copilot/ports/llm.py` -- request validation; key stable, order-independent of dict ordering, changes with any input part and role.
- `tests/delivery_copilot/adapters/test_llm_claude_sdk.py`, then `src/delivery_copilot/adapters/llm_claude_sdk.py` -- options inspection test failing if any AD-15 setting is missing; argv test through the SDK's own transport (`--setting-sources=` present, `--tools ""`, `--plugin-dir` = runtime dir, `--json-schema`, `--effort`, `--model`); fake `query` for result handling and errors.
- `tests/delivery_copilot/adapters/test_llm_fake.py`, `test_llm_recording.py`, then the two adapters -- matrix rows; parallel record then replay with `asyncio.gather` in reverse order.
- `tests/delivery_copilot/adapters/test_agent_runtime_skills.py` -- offline CLI test: build argv from the adapter's options, run the bundled CLI with a temp `HOME` holding `.claude/skills/home-only`, `ANTHROPIC_BASE_URL=http://127.0.0.1:9`, dummy key, 60 s timeout; read the `system/init` message: no `home-only`, no `bmad-*` (the repo's real `.claude/skills`), `copilot-agents` plugin loaded from the runtime dir. Skip with a reason if the bundled CLI is absent.
- `tests/delivery_copilot/bootstrap/test_bootstrap_llm.py`, then `src/delivery_copilot/bootstrap/llm.py` -- mode wiring.
- `tests/test_secret_guard.py`, then `tests/conftest.py` -- reading `ANTHROPIC_API_KEY` via `os.environ[...]`, `.get` or `os.getenv` fails during pytest.
- `docs/build-log.md` -- spike row; `_bmad-output/implementation-artifacts/deferred-work.md` -- deferred findings.

**Acceptance Criteria:**
- Given any role's request, when `build_options` runs, then a test fails if system prompt, empty `setting_sources`, disabled built-ins, role-only tools, role model and effort, or the JSON schema output format is missing.
- Given unit tests, when pytest runs, then no network call is made and reading a real API key fails a test.
- Given a recording run of parallel calls, when replayed in a different order, then each call gets its own response; a miss raises `ReplayMissError` naming the role.
- Given the repo's `.claude/skills` and a user-level skill, when the bundled CLI starts with the adapter's options, then neither loads and the product plugin does; the build log records the chosen way.

## Spec Change Log

## Review Triage Log

### 2026-11-26 — Review pass
- verdicts: 41 findings — high 0, medium 14, low 15, false 4, maybe-false 8
- findings:
  - `[medium]` `[patch]` (verification-gap) build_llm_port roles/tools pass-through untested — added a live/record bootstrap test with custom roles and a tool; seen failing against a copy that drops them.
  - `[medium]` `[patch]` (verification-gap other) corrupt record escapes as JSONDecodeError/KeyError — load now wraps them as LLMCallError naming role and path; tests for truncated and response-less records.
  - `[maybe-false]` `[defer]` (edge) non-ClaudeSDKError from query() not wrapped — settle by reading SDK 0.2.189 error paths; deferred (medium, unverified).
  - `[false]` `[reject]` (edge) SDK ValueError on skill names — Skill names are validated by NAME_PATTERN in ModelRoleSettings and the plugin name is read from our own manifest, so the SDK validator cannot reject them.
  - `[medium]` `[patch]` (edge) role Skill without SKILL.md accepted silently — construction raises LLMConfigError naming role and Skill.
  - `[low]` `[patch]` (edge) duplicate toolbox names override silently — construction raises LLMConfigError.
  - `[medium]` `[defer]` (edge) no timeout/max_turns — turn limits and budget backstop are Story 3.2.
  - `[low]` `[patch]` (edge) blank user_prompt accepted — rejected in __post_init__.
  - `[patch]` same root as verification-gap other: (edge) corrupt record file — fixed above. Verdict medium.
  - `[low]` `[reject]` (edge) record key/role mismatch after copying files — files are addressed by role/key path; a hand-copied file is unlikely and needs an extra guard.
  - `[low]` `[patch]` (edge) orphaned .tmp on failed save — save unlinks the temporary file and re-raises.
  - `[low]` `[reject]` (edge) save failure after a paid call — OSError surfacing loudly is acceptable; a wrap adds code for a disk-full case.
  - `[false]` `[reject]` (edge) identical request twice overwrites record — identical input gives the same replay key by design; replay returning one recorded answer for identical input is the intended deterministic behaviour.
  - `[low]` `[reject]` (edge) .env.example parsing of `export` lines — the file is project-controlled and has no such lines.
  - `[maybe-false]` `[reject]` (edge) monkeypatch.setenv on a secret name fails — intended: tests must not set secrets in os.environ; would be low if real.
  - `[maybe-false]` `[reject]` (edge) copying environ after a test sets a secret — same policy as above; low if real.
  - `[low]` `[patch]` (edge) non-JSON CLI stdout line crashes the Skill test — non-JSON lines skipped; stderr captured into the assertion.
  - `[low]` `[patch]` (edge) control run's --setting-sources substitution unasserted — assertion added.
  - `[medium]` `[patch]` (edge) per-role baseline test omits tools/allowed_tools — exact tools, allowed_tools and skills asserted for every role.
  - `[medium]` `[patch]` (intent 1) options checked at build_options, not at query() — call() test asserts the fake query received the lockdown fields.
  - `[low]` `[defer]` (intent 2) skills filter in the initialize request not exercised offline — deferred with mitigation noted.
  - `[medium]` `[patch]` (intent 3) "no network" not enforced — session-wide guard fails any AF_INET/AF_INET6 connect; tests/test_network_guard.py.
  - `[false]` `[reject]` (intent 4) "real API key" guard scope — the guard fails any read of the secret names and strips them for subprocesses, which is the AC.
  - `[maybe-false]` `[reject]` (intent 5) recording per call instead of at run end — per-call saving is a superset of end-of-run saving; nothing to settle in this story.
  - `[maybe-false]` `[reject]` (intent 6) author's real ~/.claude not used — a planted HOME skill plus the repo's real .claude/skills proves the mechanism; using the real HOME would make the test machine-dependent.
  - `[maybe-false]` `[reject]` (intent 7) docs verification not visible in diff — SDK docs were read before coding (recorded in the build log row).
  - `[medium]` `[patch]` (blind) no network enforcement — same root as intent 3, fixed there.
  - `[medium]` `[defer]` (blind) replay key omits model/effort/tools — deferred; needs ReplayLLM to know role settings.
  - `[medium]` `[defer]` (blind) cost/tokens/session ID dropped — Story 3.2/3.3.
  - `[medium]` `[defer]` (blind) env and transcripts not isolated in live calls — deferred to Story 3.2/3.3.
  - `[low]` `[reject]` (blind) offline test seeds only Skills, not CLAUDE.md/hooks/MCP — setting_sources=[] covers all settings layers and is asserted in options and argv; AC4 is about Skills.
  - `[low]` `[patch]` (blind) control test uses parents[3] — now uses the repo_root fixture; the bmad dependency is committed in the repo.
  - `[false]` `[reject]` (blind) CLI tests slow and unmarked — the three CLI launches finish in about 1–2 s locally; stderr capture added.
  - `[medium]` `[patch]` (blind) recording-store failures escape LLMError — same root as verification-gap other, fixed.
  - `[maybe-false]` `[defer]` (blind) non-ClaudeSDKError not wrapped — same as edge row, deferred.
  - `[medium]` `[patch]` (blind) missing Skills not checked at construction — same root as edge row, fixed.
  - `[medium]` `[defer]` (blind) no import-linter contract for claude_agent_sdk — deferred with the Story 1.1 external-import item.
  - `[false]` `[reject]` (blind) uv.lock missing — the review diff excluded uv.lock on purpose; the lockfile is updated and committed.
  - `[low]` `[reject]` (blind) spec frontmatter deferred empty — fixing it edits this build's spec; filled at finalize.
  - `[low]` `[reject]` (blind) Story 2.1 order contradiction — the coordinator's brief sets model_roles.py as a temporary home because 2.1 runs later in the wave plan.
  - `[low]` `[reject]` (blind) duplicated secret-name parser; plugin data packaging; reverse-order replay unasserted — parser duplication is test-only; packaging: hatch ships non-Python files in package dirs; replay order assertion was added (patched) as part of the completion-order fix.

## Design Notes

Skill spike (offline, $0): bundled CLI 2.1.332 run with a temp `HOME`, a dead local `ANTHROPIC_BASE_URL` and a dummy key. `--setting-sources=` + `--plugin-dir <dir>` → init `skills` held the plugin's `copilot-agents:demo-skill` and the CLI's built-in skills, not the project or home skills; control runs with `user,project` loaded both author skills. Built-in CLI skills cannot be invoked because `tools=[]` removes the Skill tool, and when a role has Skills the explicit `skills` list allows only `Skill(copilot-agents:<name>)`.

## Verification

**Commands:**
- `uv run ruff format --check && uv run ruff check && uv run mypy && uv run lint-imports` -- expected: all pass
- `uv run pytest && uv run python scripts/check_domain_coverage.py coverage.json` -- expected: all pass, coverage ≥ 85%

## Auto Run Result

**Summary:** LLMPort with a locked-down Claude Agent SDK adapter (`claude-agent-sdk==0.2.189`), a fake, a recording wrapper and an order-independent replay port; per-role model, effort, tools and Skills in `delivery_contracts/model_roles.py`; product Skills load only as the local `copilot-agents` plugin in `delivery_copilot/agents/runtime/`; pytest fails on any read of a secret and on any internet connection.

**Files:**
- `pyproject.toml`, `uv.lock` -- exact SDK pin.
- `src/delivery_contracts/model_roles.py` -- roles, settings, AD-9 defaults.
- `src/delivery_copilot/ports/llm.py` -- request, replay key, port protocol, errors.
- `src/delivery_copilot/adapters/llm_claude_sdk.py` -- locked-down options and result handling.
- `src/delivery_copilot/adapters/llm_fake.py` -- canned outputs per role.
- `src/delivery_copilot/adapters/llm_recording.py` -- record store, recording and replay ports.
- `src/delivery_copilot/agents/runtime/`, `agents/runtime_dir.py` -- product plugin folder.
- `src/delivery_copilot/bootstrap/llm.py` -- live/record/replay wiring.
- `tests/conftest.py` -- secret and network guards; tests for every module above plus `tests/test_secret_guard.py`, `tests/test_network_guard.py`, the offline CLI Skill test.
- `docs/build-log.md`, `_bmad-output/implementation-artifacts/deferred-work.md` -- spike row, deferred items.

**Review:** 41 findings: 13 entries patched (medium 9 grouped into 6 roots, low 7), 7 deferred (see frontmatter), the rest rejected with reasons in the triage log.

**Follow-up review recommendation:** false — no high patched; the medium patches are test hardening and error wrapping, each covered by a test seen failing or checked against a broken copy.

**Verification:** `ruff format --check`, `ruff check`, `mypy` (strict), `lint-imports` (11 kept), `pytest` 145 passed, coverage 99.41%; domain gate skipped (no domain code yet). No real model call was made.

**Residual risks:** effort per role is a starting guess pending evals; tests use the SDK's private `SubprocessCLITransport._build_command`; CLI built-in skills are listed but not invocable.
