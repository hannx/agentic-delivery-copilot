# Architecture Decision Records

Short records of the decisions a technical reviewer is most likely to question. Each is under one page and cites the decisions (AD-n) of the [architecture spine](../../_bmad-output/planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md) and the PRD requirements it rests on. New ADRs take the next number.

| ADR | Decision | Status |
|---|---|---|
| [0001](0001-claude-agent-sdk-not-langgraph.md) | Claude Agent SDK rather than LangGraph | Accepted, built |
| [0002](0002-mcp-as-the-source-interface.md) | MCP as the source interface | Accepted, built |
| [0003](0003-numbers-computed-by-code.md) | Numbers are computed by code, not the LLM (G-8) | Accepted, built |
| [0004](0004-judge-from-another-model-family.md) | A judge from another model family | Accepted; built, not yet calibrated |
| [0005](0005-dm-review-in-the-cli-slack-for-tech-leads.md) | DM review in the CLI, Slack for Tech Lead Signals | Accepted; CLI built, Slack in Phase 2 (Epic 8) |

Diagrams: [`docs/architecture/diagrams.md`](../architecture/diagrams.md).
