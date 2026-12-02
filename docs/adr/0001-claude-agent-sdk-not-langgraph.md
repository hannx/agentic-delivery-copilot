# ADR 0001: Claude Agent SDK rather than LangGraph

- **Status:** Accepted, built
- **Date:** Decided 2026-11-25 (architecture spine); recorded 2026-12-02
- **Grounded in:** AD-1, AD-8, AD-9, AD-15 of the [architecture spine](../../_bmad-output/planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md); FR-71, FR-65

## Context

The copilot needs model calls with tools, subagents, Skills, guard hooks, structured output and a spend cap. Most of its work is a fixed sequence (the Weekly Run), so the framework does not have to plan the flow; code does that (AD-1). Only the Follow-up Run needs an agent that chooses its own path. The framework must also let us lock the runtime down: no built-in file, shell or web tools, no settings picked up from the developer's machine (AD-15).

## Decision

Use the Claude Agent SDK (Python), pinned exactly (`claude-agent-sdk==0.2.189` in [`pyproject.toml`](../../pyproject.toml)), behind LLMPort ([`ports/llm.py`](../../src/delivery_copilot/ports/llm.py)). One adapter, [`adapters/llm_claude_sdk.py`](../../src/delivery_copilot/adapters/llm_claude_sdk.py), builds every call's options:

- `setting_sources=[]` and an explicit system prompt; only the role's in-process tools, served by `create_sdk_mcp_server`;
- `output_format` with a JSON schema from a Pydantic model (AD-8);
- Skills only from the product's local plugin;
- PreToolUse `hooks`, `max_turns` and `max_budget_usd`;
- one `AgentDefinition` per configured subagent, never in the background.

Model and effort come per role from the Program config (AD-9). Step order lives in plain Python ([`application/weekly_run.py`](../../src/delivery_copilot/application/weekly_run.py)), not in a framework graph.

## Alternatives

- **LangGraph** (see the [technology research](../research/tech-research.md)). Strong for explicit state graphs, with checkpointing and multi-provider support. It lost because our graph is a fixed pipeline that plain Python expresses directly, so the graph layer adds a second way to describe flow without adding safety. Skills, PreToolUse hooks and the locked-down tool runtime would have to be rebuilt by hand.
- **Raw Messages API with our own tool loop.** Full control, no pre-1.0 dependency. It lost because we would re-implement the agent loop, subagents, Skills loading, hooks and budget stops, code with no product value.
- **Mastra (TypeScript).** Listed in the same research; rejected because the project is Python.

## Consequences

- The SDK mechanisms named in FR-71 (subagents, Skills, hooks, MCP) are real and visible in the code.
- The SDK is pre-1.0 with frequent releases: the exact pin makes upgrades deliberate. The adapter's offline tests catch option and type changes; runtime changes show up only in a real or recorded run.
- The agent runtime is Claude-only. The lock-in is contained: application, agents and hooks reach models only through LLMPort, and tests use a fake LLMPort ([`adapters/llm_fake.py`](../../src/delivery_copilot/adapters/llm_fake.py)) with no network.
- A record and replay adapter ([`adapters/llm_recording.py`](../../src/delivery_copilot/adapters/llm_recording.py)) exists; the offline demo built on it is Story 7.1, not yet built.
- Checkpointing and graph visualisation, which LangGraph gives for free, are not available; traces (Langfuse) and run folders serve that need.
