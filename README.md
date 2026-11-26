# Agentic Delivery Copilot

A multi-agent delivery copilot built on the Claude Agent SDK (Python): reads a program's work items, budget and staffing, finds risks, forecasts margin, drafts the weekly status, and sends nothing without human approval. All data is synthetic.

Status: analysis phase (BMAD v6). See `_bmad-output/planning-artifacts/briefs/`.

## Layout

- `docs/research/` — technology research (input to the brief)
- `_bmad/`, `.claude/skills/`, `.agents/skills/` — BMAD method install (Claude Code and Cursor)
- `_bmad-output/` — BMAD artifacts: brief, PRD, architecture, stories
- `src/delivery_copilot/` — orchestrator, subagents, hooks
- `src/mcp_delivery_data/` — custom MCP server over synthetic data
- `data/synthetic/` — generated delivery data
- `evals/` — golden dataset and rubrics
- `tests/`
