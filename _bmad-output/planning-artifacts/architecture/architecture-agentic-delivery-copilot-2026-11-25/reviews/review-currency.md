# Review: currency and reality-check of committed decisions

- **Artifact:** `ARCHITECTURE-SPINE.md` (draft, 2026-11-25)
- **Lens:** was every committed technology, version, and API behavior checked against the web or the live package, or only asserted?
- **Date of check:** 2026-11-25 (PyPI JSON API, GitHub API, and official docs, all fetched today)

## Verdict

**Pass with fixes.** Every named technology exists, is current, and runs on Python 3.12. The memlog does not record a web check for any stack row, though. The Stack line is marked "(decision) ... user accepted", which is an approval, not evidence. Today's check confirms most rows. Two committed decisions do not match how the libraries behave now:

1. **AD-1:** "analysts ... as Agent SDK subagent definitions invoked by code." In the current SDK, Claude chooses `AgentDefinition` subagents through the Agent tool. Code cannot call one directly, and a subagent cannot return `output_format`-validated output (this conflicts with AD-8).
2. **python-pptx 1.0.x:** the library is unmaintained. It has had no commit or release since August 2024.

Three smaller gaps:

- The MCP 2.x server class was renamed (`FastMCP` is now `MCPServer`).
- The Langfuse major version is not named, and legacy ingestion was removed on 2026-11-16.
- The judge and the verifier depend on SDKs that are missing from the Stack table.

## Memlog check: what was already verified

| Item | Memlog says | Web-verified before this review? |
| --- | --- | --- |
| Stack row as a whole | "(decision) Stack and environment (user accepted)" | No. No URL, version check, or date is recorded. |
| `@tool` + `create_sdk_mcp_server` | Named in the Fact Registry decision | No (asserted). Confirmed today. |
| AgentDefinitions "invoked by code" | Named in the paradigm decision | No (asserted). **Not supported as written** (see AD-1 below). |
| "official MCP Python SDK 2.x (not standalone fastmcp)" | Decision | No. Version exists, but the class name changed. |
| Model IDs (Sonnet, Opus, Haiku 5.5) | Decision | Out of scope here; current per the project reference. |

## Per technology

| # | Technology (spine claim) | Status | Live fact (2026-11-25) | Evidence | Suggested fix |
| --- | --- | --- | --- | --- | --- |
| 1 | Python 3.12 | Confirmed (note) | 3.12.16 latest. Security-only support since 2025-04-02; EOL 2028-10-31. Every stack package accepts 3.12. The highest floor is `>=3.11` (Typer, Langfuse 5, pre-commit, import-linter). | https://endoflife.date/python | Keep. Optionally state 3.12 or 3.13 in `requires-python` and say why 3.12 (it is security-only). |
| 2 | `claude-agent-sdk` 0.2.x | Confirmed, risky churn | 0.2.189, released 2026-11-25. Classifier is "3 - Alpha". The bundled Claude Code CLI must be 2.1.257 or later. 189 patch releases inside 0.2.x. | https://pypi.org/project/claude-agent-sdk/ , https://github.com/anthropics/claude-agent-sdk-python | Pin an exact version in `uv.lock` and treat upgrades as deliberate (re-run evals). State `0.2.x (alpha; exact pin)` in the Stack. |
| 2a | Subagents via `agents` + `AgentDefinition` | Confirmed exists. **Outdated as used in AD-1.** | `AgentDefinition` fields are camelCase (`disallowedTools`, `mcpServers`); snake_case raises `TypeError`. Each definition can set `model`, `effort`, and `tools`. Docs: "Claude invokes subagents through the `Agent` tool". Explicit invocation means naming the agent in the prompt. Subagents run in the background by default. Structured output (`output_format` producing `structured_output`) belongs to the query result, not to a subagent's report. | https://code.claude.com/docs/en/agent-sdk/subagents , https://code.claude.com/docs/en/agent-sdk/structured-outputs | Change AD-1. The Weekly Run runs each analyst as its own `query()` call: own `system_prompt`, `tools`, `model`, `effort`, and `output_format` (Pydantic `model_json_schema()`). Code runs them in parallel (`asyncio.gather`). Keep `AgentDefinition` for the Follow-up orchestrator, where Claude choosing is the intent. Set `disallowed_tools=["Agent"]` on analyst queries. On the orchestrator, set `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH=1` and `max_budget_usd`. |
| 2b | In-process tools via `@tool` + `create_sdk_mcp_server` | Confirmed | Both exist: `tool(name, description, input_schema, annotations=None)` and `create_sdk_mcp_server(name, version, tools)`. | https://code.claude.com/docs/en/agent-sdk/python | Keep. |
| 2c | Hooks for AD-7 checks | Confirmed, with gaps | Python supports `PreToolUse`, `PostToolUse`, `PostToolUseFailure`, `UserPromptSubmit`, `Stop`, `SubagentStart`, `SubagentStop`, `PreCompact`, `PermissionRequest`, and `Notification`. These are TypeScript-only: `SessionStart`/`SessionEnd`, `PostToolBatch`, `StopFailure`, `PreModelSwitch`, and others. `PostToolUse` can replace output with `updatedToolOutput`, so source-text marking works. No hook meters tokens. The budget cap is `max_budget_usd` (USD, client-side estimate). Hooks run for both `query()` and `ClaudeSDKClient`. | https://code.claude.com/docs/en/agent-sdk/hooks | In AD-7, map "token budget" to `max_budget_usd` per query plus a check in the pipeline, not a hook. The "Slack recipient check" hook applies only if sending is an agent tool. If MessagingPort is called by application code, make it a plain domain check there. |
| 2d | (Implicit) settings isolation | Risky (not addressed) | `setting_sources` defaults to `None`, which means CLI defaults: all user, project, and local settings, CLAUDE.md, and settings hooks load. The author's `~/.claude` config would leak into product runs. | https://code.claude.com/docs/en/agent-sdk/python | Add to AD-10 or AD-11: every query passes `setting_sources=[]` and an explicit `system_prompt`, so runs depend only on (seed, clock, config). |
| 3 | `mcp` 2.x (read-only server) | Confirmed version. **Class renamed.** | 2.3.0, released 2026-10-02, Production/Stable. v2 renamed `FastMCP` to `MCPServer` (`from mcp.server.mcpserver import MCPServer, Context`). There is no alias: `mcp.server.fastmcp` raises `ModuleNotFoundError`. Context comes as a parameter; `get_context()` was removed. Transport settings moved to `run()`, and `MCP_*` environment variables are no longer read. Decorators `@mcp.tool()` and `@mcp.resource()` are unchanged. | https://pypi.org/project/mcp/ , https://py.sdk.modelcontextprotocol.io/migration/ | Keep 2.x. Add a note to the first story: use `MCPServer`, not v1/FastMCP tutorials, and mark tools read-only with tool annotations. (The standalone `fastmcp` package is now 4.2.6, so it differs too; the spine's choice to avoid it holds.) |
| 4 | Pydantic 2.x | Confirmed | 2.14.4, released 2026-11-19. | https://pypi.org/project/pydantic/ | Keep. |
| 5 | SQLite via stdlib `sqlite3` | Confirmed | Bundled with Python. | stdlib | Keep. |
| 6 | Jinja2 3.x | Confirmed (low activity) | 3.1.6, released 2025-03-05. The repo was last pushed 2025-06. Mature and stable; no 3.2 release yet. | https://pypi.org/project/Jinja2/ , https://github.com/pallets/jinja | Keep. Enable autoescape for the HTML Run Report. |
| 7 | python-pptx 1.0.x | **Risky: unmaintained** | 1.0.2 is the latest, released 2024-08-07. The last commit is 2024-08-06, with 543 open issues and no activity for about 27 months. Classifiers list Python up to 3.12 (fine for 3.12). Active forks exist, for example `power-pptx` 2.16.1 (MIT), released 2026-11-23, which describes itself as an actively maintained fork. | https://pypi.org/project/python-pptx/ , https://github.com/scanny/python-pptx , https://pypi.org/project/power-pptx/ | Make the choice explicit. Either (a) keep python-pptx 1.0.2 as "frozen, stable, behind ArtifactPort; accepted risk" in the Stack, or (b) evaluate `power-pptx` (or a similar fork) at the pptx-template story. ArtifactPort already contains the swap, so this does not block the spine, but the "1.0.x" row implies a maintained line that is not there. |
| 8 | Typer "current" | Confirmed | 0.29.2, released 2026-11-18, `>=3.11`. Still 0.x (Beta). | https://pypi.org/project/typer/ | Write `0.29.x` (pin), not "current". |
| 9 | Langfuse Python SDK "current major, Langfuse Cloud" | Confirmed, with a version-pinning risk | 5.2.0, released 2026-11-05. v5 (released 2026-10-14) needs Python 3.11 or later and works with Langfuse Cloud or self-hosted v4.59.0 or later. Legacy APIs and ingestion were removed on 2026-11-16. Pre-v4 tutorials and decorators no longer apply. | https://pypi.org/project/langfuse/ , https://langfuse.com/changelog/2026-10-14-python-sdk-v5-js-sdk-v6 , https://langfuse.com/docs/compatibility | Write `langfuse 5.x (OTel-based)` in the Stack. The TracePort adapter must use v5 APIs only. |
| 10 | Slack Bolt for Python (Phase 2) | Confirmed | `slack-bolt` 1.30.0, released 2026-07-15. Repo active (pushed 2026-11-24). | https://pypi.org/project/slack-bolt/ | Write `1.x`. Re-check when Phase 2 starts. |
| 11 | uv | Confirmed | 0.13.10, released 2026-11-24. | https://pypi.org/project/uv/ | Keep. Pin the version in CI (`astral-sh/setup-uv` with a version). |
| 12 | Ruff | Confirmed | 0.17.6, released 2026-11-19. | https://pypi.org/project/ruff/ | Keep. |
| 13 | mypy (strict) | Confirmed | 2.4.1, released 2026-10-28, `>=3.10`. Now a 2.x major. | https://pypi.org/project/mypy/ | Write `mypy 2.x --strict`. Check strict-flag changes at scaffold. |
| 14 | pytest | Confirmed | 9.2.0, released 2026-10-27. | https://pypi.org/project/pytest/ | Keep. |
| 15 | pre-commit | Confirmed | 4.7.0, released 2026-10-12, `>=3.11`. | https://pypi.org/project/pre-commit/ | Keep. |
| 16 | gitleaks | Confirmed | v8.30.1, released 2026-03-21. Repo active (pushed 2026-11-25). | https://github.com/gitleaks/gitleaks | Keep. Pin the action or hook version. |
| 17 | import-linter (AD-2) | Confirmed (not in Stack) | 2.17, released 2026-11-18, `>=3.11`. The repo moved to `github.com/import-linter/import-linter`. | https://pypi.org/project/import-linter/ | Add an `import-linter 2.x` row to the Stack, since AD-2 relies on it. |
| 18 | Mistral judge, "free tier" (AD-9) | Risky / partly unverifiable | The free "Experiment" plan exists and activates with phone verification. Mistral's help center says Experiment-plan API data may be used for training unless you opt out in Admin Console, then Privacy. Rate limits are shown only in the Admin Console; third-party figures are unverified. The SDK (`mistralai` 3.9.0) is not in the Stack. | https://help.mistral.ai/en/articles/450104-how-can-i-try-the-api-for-free-with-the-experiment-plan , https://help.mistral.ai/en/articles/455207-can-i-opt-out-of-my-input-or-output-data-being-used-for-training , https://pypi.org/project/mistralai/ | Add `mistralai 3.x` to the Stack. Record the training opt-out in setup docs (the data is synthetic, so the risk is low, but say so). Confirm rate limits in the console before sizing eval runs. |
| 19 | Direct API client for verifier and judge via LLMPort | Gap | If the Haiku Citation verifier runs outside the Agent SDK, it needs `anthropic` (2.14.0). Only `claude-agent-sdk` is listed. | https://pypi.org/project/anthropic/ | State whether LLMPort uses the Agent SDK for all Claude calls or the `anthropic` SDK for single-shot calls, and add the row if needed. |
| 20 | Model IDs `claude-sonnet-5-5` / `claude-opus-5-5` / `claude-haiku-5-5` | Confirmed (per project reference; not re-checked by instruction) | `AgentDefinition.model` and `ClaudeAgentOptions.model` accept full model IDs or aliases. | https://code.claude.com/docs/en/agent-sdk/subagents | Use full IDs in config (AD-9), not aliases. An alias can move under you and break eval comparability. |

## Greenfield starter defaults

The spine names no starter or template; scaffolding is `uv init` plus a hand-made layout. The live defaults it inherits implicitly:

- **`uv init`** pins the Python version it finds. Set `requires-python` and `.python-version` to 3.12 explicitly.
- **Agent SDK `setting_sources` default** loads all filesystem settings (row 2d). This is the one default that breaks a spine invariant (AD-10 reproducibility).
- **Subagent background default:** subagents run in the background unless Claude waits. This matters only for the Follow-up orchestrator.

## Top issues

1. **AD-1 is out of date:** SDK subagents cannot be "invoked by code" and cannot return `output_format`-validated output. Run each analyst as its own parallel `query()` with `output_format`, and keep `AgentDefinition` for the Follow-up orchestrator.
2. **python-pptx is dormant:** no release or commit since August 2024. Mark it as an accepted frozen dependency behind ArtifactPort, or evaluate a maintained fork at the template story.
3. **MCP 2.x renamed `FastMCP` to `MCPServer`, with no alias,** and moved transport settings to `run()`. The first story must not follow v1 tutorials.
4. **Agent SDK `setting_sources` defaults to loading the author's user and project settings.** Pin `setting_sources=[]` to keep AD-10 reproducibility.
5. **The Stack table is incomplete or vague:** "current" for Typer and Langfuse (should say Langfuse 5.x; legacy ingestion was removed 2026-11-16), and import-linter, `mistralai`, and possibly `anthropic` are missing. The Agent SDK is alpha with daily releases, so pin it exactly.
