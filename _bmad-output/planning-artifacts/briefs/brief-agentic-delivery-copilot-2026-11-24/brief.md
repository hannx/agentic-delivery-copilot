---
title: "Product Brief: Agentic Delivery Copilot"
status: final
created: 2026-11-24
updated: 2026-11-24
mode: fast-path
inputs:
  - docs/research/tech-research.md
---

# Product Brief: Agentic Delivery Copilot

> Final, revision 3. Remaining `[ASSUMPTION]` tags are provisional numbers to be confirmed by the first baseline run or revisited in the PRD.

## Executive Summary

Agentic Delivery Copilot is a multi-agent system that does the weekly grind of a delivery manager: it reads a program's work items, budget and staffing, finds risks, forecasts margin against plan, and drafts the weekly status and the steering-committee pack. Every claim it makes cites a work-item ID, a critic scores each draft against a rubric, and nothing leaves the system without a human approval.

It is a portfolio project, and its main message is not "I can call an LLM". It is: **I know how to embed AI into a real delivery workflow and set up how a team works with it** — where agents act, where humans decide, how quality is measured, how cost and risk are governed, and how the team adopts it. The code proves the hands-on fluency that half of the 32 analysed Paris job ads ask for (Claude skills, MCP servers, subagents, guardrails, evals, observability); the operating model around it proves the judgment.

Why now: the target roles are hiring now, the tooling (Claude Agent SDK, MCP, Langfuse) has matured enough to build this in a few weeks of evenings, and real project data is under NDA, so a fully synthetic, open-source build is the only way to show this work publicly.

## The Problem

**For the in-product user (a delivery manager).** Each week a DM spends several hours pulling status from the tracker, reconciling burn against budget, chasing owners and rewriting the same status deck. Risks surface late because nobody reads every ticket; margin drift is noticed at month-end, when it is expensive to fix. Generic AI chat makes this worse in one way: it produces confident summaries with no traceability, which no steering committee should accept. `[ASSUMPTION]` 3–5 hours per week per program on reporting.

**For the team adopting AI.** Most teams that "use AI" have individuals pasting data into chat. There is no agreed workflow, no approval policy, no quality bar and no measure of whether it helps. That is the gap AI Operations and AI Deployment roles are hired to close.

**For the author (the portfolio problem).** The CV shows nine years of delivery leadership and AI adoption work, but no artifact a hiring manager can open and inspect.

## The Solution

**The system.** A weekly run, triggered from the command line in the MVP:

1. The orchestrator pulls the week's data through a custom MCP server over synthetic delivery data.
2. Specialist subagents analyse it: a Risk Analyst scores RAID items against a rubric skill; a Finance Analyst forecasts margin and burn against plan.
3. A Reporter drafts the weekly status and the steering-committee pack, each in a fixed format defined as a skill.
4. A Critic scores the drafts against the rubric; low scores trigger one revision.
5. Hooks enforce the rules: tool allow-list, citation check on every claim, PII redaction, token budget.
6. A human approves, edits or rejects. Risks above a threshold are escalated explicitly. Only approved output is written out.

Every run is traced in Langfuse; an eval suite measures risk-detection precision/recall and rubric scores on a golden dataset of synthetic weeks with seeded risks.

**The operating model around it.** A short, explicit design of how a delivery team works with the copilot: who owns which decision (human vs agent RACI), the approval and escalation policy, what the team reviews each week, how quality and cost are monitored, and how it is rolled out and adopted. This is what turns a demo into something a firm could actually run.

## What Makes This Different

Honestly: this is not a product with a moat. The difference is in who built it and how.

- **Domain truth.** It encodes how a real delivery manager works (RAID scoring, margin vs plan, steerco structure), drawn from years running enterprise programs and a managed-output commercial model. Most agent demos are built by engineers guessing at the workflow.
- **Workflow and team design, not just a bot.** It shows where AI sits inside the weekly delivery cadence and how the team's process changes around it.
- **Governance first, not chat first.** Citations, approval gates, cost caps and evals are the core of the design.
- **Measured, not claimed.** It ships with an eval report and traces, so its quality is a number, not an adjective.
- **Built the way it recommends teams work.** The project itself is built with an AI-assisted method (BMAD agents for brief, PRD, architecture and stories, Claude Code for implementation). A short build log of that process is a second, live example of setting up AI-assisted teamwork.

## Who This Serves

- **Primary audience: hiring managers and interviewers** for AI Operations Lead, AI Deployment, Head of Delivery/Operations and Engagement Manager roles in Paris (Dust, Spendesk, Pennylane, Qonto, Vibe, DLG and similar). The demo leads with workflow integration and the team operating model, then drops into the mechanics. They give it about 2 minutes of demo and 5 minutes of README and repo. Success for them: "she knows how to put AI into a team's real workflow, and how to keep it safe and measurable."
- **In-product persona: a delivery manager** of a fictional program: a fictional consultancy running a 9-month ERP migration for a fictional logistics client, 25–30 people across 4 workstreams, fixed-price with a margin target.
- **Secondary: the author herself**, as interview material at two altitudes: delivery mechanics (how it works) and business transformation (why a firm would adopt it, what it costs, how to govern and roll it out).

## Success Criteria

- **Demo:** one command runs a full week end-to-end, including the approval step, in under 3 minutes. `[ASSUMPTION]`
- **Quality:** risk-detection precision ≥ 0.8 and recall ≥ 0.7 on the golden set; mean critic rubric score ≥ 4/5. `[ASSUMPTION]` thresholds to be set after the first baseline run.
- **Governance:** 100% of claims in approved drafts cite a work-item ID (enforced, not hoped for); zero outbound actions without approval in tests.
- **Cost:** a weekly run costs under a set cap, reported in the eval report. `[ASSUMPTION]` cap to be set after baseline.
- **Operating model:** a reader can see in one page who decides what, when a human must step in, and how adoption would be measured.
- **Career outcome:** used as a walkthrough in interviews; README understandable by a non-engineer hiring manager in 5 minutes.

## Scope

Budget: about 20 hours (2 weeks × 10 hours) as the baseline, extendable when needed. Must is planned to fit the baseline; Should is planned work, done in order, using extra hours if required.

**Must (the demo spine)**
- Synthetic data generator and a custom MCP server (work items, budget, staffing).
- Orchestrator with Risk Analyst, Finance Analyst and Reporter subagents; Intake folded into the orchestrator and MCP tools. `[ASSUMPTION]`
- Three skills: weekly status format, RAID risk-scoring rubric, steering-committee pack.
- Hooks: tool allow-list, approval gate, citation check.
- Human approval in the CLI; threshold-based escalation.
- Golden set of ~10 synthetic weeks with seeded risks; precision/recall plus rubric-based LLM-as-judge; Langfuse traces.
- README with architecture diagram.

**Should (in this order)**
- Operating-model note: human/agent RACI, approval and escalation policy, weekly review cadence, adoption and quality metrics. Cheap (no code) and central to the primary message.
- Critic subagent with one revision loop.
- Approval in Slack instead of the CLI, via n8n or a Slack MCP server. Promoted from stretch: it is the clearest visual proof that the copilot lives inside the team's real workflow.
- PII redaction and token-budget hooks.
- Golden set extended to 20 weeks; eval report; 2-minute demo video.
- Build log: how BMAD and Claude Code were used to build the project.

**Out of MVP (stretch)**
- n8n weekly scheduling; Notion publishing; Metabase dashboard; Mistral as judge; Dust rebuild.

**Constraints:** synthetic data only (NDA); Python and Claude Agent SDK; public GitHub repo.

## Vision

If the MVP lands, the stretch layer turns it from a demo into an operating workflow: n8n schedules the weekly run, approvals happen in Slack, approved reports publish to Notion, and a Metabase dashboard tracks delivery and adoption KPIs. A Mistral-as-judge variant shows the system is model-agnostic. Beyond the portfolio, it becomes a reference pattern for consulting conversations: how to introduce agentic automation into a delivery organisation with an operating model, governance, evals and cost control from day one.

## Open Questions

1. Provisional items to settle in the PRD or after the first baseline run: reporting time saved, success thresholds, cost cap, Intake folded into the orchestrator.
