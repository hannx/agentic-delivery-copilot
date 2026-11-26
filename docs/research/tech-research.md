# Agentic Delivery Copilot — technology research

Input for the BMAD analyst phase (project brief). Date: 24 Nov 2026.

## Goal of the project

A portfolio project for Paris roles (Head of Delivery / Operations, AI Operations Lead, AI Deployment, Engagement Manager at AI companies). It must prove hands-on, builder-level AI fluency, which 16 of 32 analysed job ads ask for, and show it on screen in an interview.

The product: a multi-agent "delivery copilot" that reads a program's work items, budget and calendar, finds risks, forecasts margin against plan, drafts the weekly status and steering-committee pack, and sends nothing without human approval. All data is synthetic (fictional company), because real project data is under NDA.

## What the job ads ask for

| Technology / practice | Where it appears | Use in the project |
|---|---|---|
| Claude: skills, MCP servers, agents | AI Operations Lead (DLG): "non-negotiable fluency in Claude (skills, MCP servers, agents)"; Dust AI Support Lead lists Claude Code | Core runtime: Claude Agent SDK with subagents and skills |
| Claude Agent SDK, LangGraph, Mastra | Lead engineer ads list them as the modern agent frameworks | Claude Agent SDK (Python) as the orchestrator |
| MCP implementations | Dust Solutions Engineer Lead (REST, webhooks, OAuth, MCP), DLG, lead engineer ads | Build a custom MCP server for delivery data; connect external MCP servers (Notion, Slack) |
| n8n (also Zapier, Make) | Dust, Spendesk AI Ops Engineer, Vibe People AI Ops Lead, DLG, Pennylane AI Ops Lead | Scheduling and the Slack approval loop |
| Notion API, Slack bots/workflows | DLG AI Operations Lead | Publish approved reports to Notion; approvals in Slack |
| Dust | Dust roles, Spendesk, Vibe, Pennylane | Optional: mirror one agent in Dust to show the no-code equivalent |
| Python or TypeScript, APIs, agent evaluation | Vibe People AI Ops Lead | Python codebase; eval suite |
| Evals and observability: Langfuse, LangSmith, Braintrust, DeepEval, promptfoo | Evals and AI quality roles, lead engineer ads | Langfuse for traces and scores; rubric-based LLM-as-judge on a golden dataset |
| Guardrails, responsible AI | AI quality roles; Sanofi Data & AI; Pennylane AI governance | Agent SDK hooks for tool allow-lists and approval gates; PII redaction; cost caps |
| SQL, Metabase | Qonto Strategic Ops | Synthetic delivery data in DuckDB or Postgres; KPI dashboard in Metabase |
| AI champions and training | Spendesk, Vibe | Not in code; already in the CV |
| Mistral (Paris) | Dust support roles list Mistral among models | Optional second model, e.g. as the judge, to show the system is model-agnostic |

## Claude Agent SDK — capabilities to use

- Agent loop, built-in tools, permissions, hooks, sessions and subagents, configured through one options object.
- Subagents defined in options and invoked via the Agent tool, each with its own context and tool permissions.
- Skills are filesystem artifacts in `.claude/skills/<name>/SKILL.md`, loaded via `setting_sources`; there is no programmatic skill API.
- Custom tools as in-process SDK MCP servers; can be mixed with external MCP servers.
- Hooks at PreToolUse, PostToolUse, UserPromptSubmit, Stop, SubagentStop, PreCompact; usable for guardrails and approval gates.
- Structured outputs for typed agent results.

## BMAD method

- Current line is v6 (releases into mid-2026), MIT-licensed, Node.js 20+.
- Install with `npx bmad-method install`; agents and workflows run inside the IDE or Claude Code.
- Four phases: analysis (brief, research), planning (PRD), solutioning (architecture), implementation (stories; SM, Dev, QA loop). This file is the research input for the brief.

## Proposed scope

MVP (fits plan weeks 4–5):
1. Orchestrator plus 4 subagents: Intake, Risk Analyst, Finance Analyst, Reporter; plus a Critic that scores drafts against the rubric.
2. Three skills: weekly status format, RAID risk-scoring rubric, steering-committee pack.
3. Custom MCP server over synthetic delivery data (work items, budget, staffing).
4. Guardrails via hooks: tool allow-list, nothing sent without approval, PII redaction, token budget, every claim must cite a work-item ID.
5. Human in the loop: approval step before anything leaves the system; escalation when a risk score passes a threshold.
6. Evals: golden dataset of ~20 synthetic weeks, rubric-based LLM-as-judge, risk-detection precision and recall, traces in Langfuse.
7. Deliverables: GitHub repo, README with architecture diagram, 2-minute demo video, eval report.

Stretch:
- n8n workflow for the weekly trigger and Slack approval buttons.
- Notion and Slack MCP servers for publishing.
- Metabase KPI dashboard over the synthetic data.
- Mistral as the judge model.
- The same agent rebuilt in Dust for a no-code comparison.

## Sources

- Claude Agent SDK: code.claude.com/docs/en/agent-sdk/claude-code-features; github.com/anthropics/claude-agent-sdk-python
- BMAD: github.com/bmad-code-org/BMAD-METHOD; docs.bmad-method.org
- Job ads: Dust (AI Support Engineer Lead, Solutions Engineer Lead), Spendesk (AI Operations Engineer, Paris), Vibe.co (People AI Operations Lead), DLG (AI Operations Lead), Qonto, Pennylane, Mistral (from the 23 Nov Paris vacancy analysis)
