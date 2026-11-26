---
title: "Input reconciliation: Product Brief vs PRD"
input: _bmad-output/planning-artifacts/briefs/brief-agentic-delivery-copilot-2026-11-24/brief.md (+ its .memlog.md)
compared_against: prd.md, addendum.md (PRD .memlog.md used only to tell deliberate changes from drops)
created: 2026-11-25
---

# Input reconciliation: Product Brief → PRD

Classification: **DROPPED-ACCIDENTALLY** (in the brief, missing or weakened in the PRD, no memlog decision explains it) · **CHANGED-DELIBERATELY** (memlog decision explains it) · **CAPTURED**. Contradictions are called out separately.

## 1. Top gaps (act on these before finalising)

1. **Build log dropped, while UJ-4 still relies on it.** Brief "What Makes This Different" and Should #6: a build log of how BMAD and Claude Code were used, as "a second, live example of setting up AI-assisted teamwork". No FR, no MVP-scope line, no Vision line. UJ-4's climax points to "the misattribution case, in the build log or eval report". FR-68 only requires one README sentence on how the code was written. No memlog decision drops it. → DROPPED-ACCIDENTALLY. Suggest an FR in F10 (e.g. `docs/build-log.md`) or remove the reference from UJ-4.
2. **The tech the brief promised to showcase is no longer a requirement.** Brief: the code proves the fluency "half of the 32 analysed Paris job ads ask for (Claude skills, MCP servers, subagents, guardrails, evals, observability)". The brief memlog records "Maximise job-ad tech" as Hanna's decision, and the brief's Must lists three Skills (weekly status format, RAID risk-scoring rubric, steering-committee pack). The PRD has no FR that makes the RAID rubric or the SteerCo format/writing rules a Claude Skill (SKILL.md), and never says "subagent". "Skills" appears only in UJ-4 ("he opens one SKILL.md"), FR-53 and NFR-1, which assume Skills exist without requiring any. MCP, hooks, evals and Langfuse are captured. → DROPPED-ACCIDENTALLY. The weekly-status Skill going away is deliberate (merged into the Run Report); the other two are not.
3. **The positioning claim now contradicts how the project is built.** Brief: "The code proves the hands-on fluency…; the operating model proves the judgment." PRD memlog: the author does not write code, Claude Code does, and FR-68 says so openly (deliberate). But nothing restates what the code then proves. FR-63 requires a three-line "What this proves" block without saying what goes in it, and UJ-4 still wants "proof the author can build" and to "connect an MCP server". → CONTRADICTION (deliberate change, positioning not reconciled). Suggest pinning the three lines in FR-63, e.g. specification, architecture decisions, governance and evals owned by the author, with AI-assisted building as itself the proof of the team-workflow message.
4. **The brief's demo criterion is broken, and demo mode now contradicts the run time.** Brief success: "one command runs a full week end-to-end, *including the approval step*, in under 3 minutes." The PRD moved the Weekly Run to 5–15 min, which is deliberate (memlog F2). But FR-67 demo mode replays all 10 weeks plus a Follow-up Run "in a few minutes". That cannot be true if each Weekly Run takes 5–15 min, unless the demo replays cached outputs, and the PRD does not say it does. FR-67 also leaves out the DM review → readiness checks → final step, which is the approval step the brief made part of the demo. → CONTRADICTION (internal) + approval step DROPPED-ACCIDENTALLY from the demo.
5. **The governance success criteria are missing from §7.** Brief: "100% of claims in approved drafts cite a work-item ID (enforced, not hoped for); zero outbound actions without approval in tests." §7 has metrics for numbers (SM-2), leaks (SM-3) and traps (SM-6), but no metric for Citation coverage of final Drafts and none for zero unapproved outbound actions. The mechanisms exist (FR-11, FR-27, FR-38, Non-Goals). Also, FR-27/FR-40 let a DM *justify* an unverified Claim into a final pack, which weakens "100%, enforced". → DROPPED-ACCIDENTALLY (as success metrics).

## 2. Full extract

### Positioning, motivation, tone

| Brief item | Status | Where / why |
|---|---|---|
| Main message: not "I can call an LLM" but "I know how to embed AI into a real delivery workflow and set up how a team works with it" | CAPTURED (diffuse) | JTBD hiring manager §2.1; UJ-3 "prompt tourist" fear; F9/F10. Never stated as one sentence in the PRD; FR-63 "What this proves" content unspecified (see gap 3). |
| Code proves hands-on fluency; operating model proves judgment | CONTRADICTION | See gap 3. Author no longer writes code (memlog event + FR-68 decision). |
| Job-ad tech showcase (skills, MCP, subagents, guardrails, evals, observability) | DROPPED-ACCIDENTALLY (skills, subagents) / CAPTURED (rest) | See gap 2. |
| Why now: target roles hiring now; tooling matured; NDA → synthetic, open-source build is the only public option | CAPTURED (synthetic, public) / DROPPED (why-now framing) | No "why now" in PRD; low impact. |
| Honest tone: "not a product with a moat"; difference is who built it and how | CAPTURED (spirit) | FR-55 Limitations, synthetic label, FR-68 build disclosure. "No moat" candour itself not carried; low impact. |
| Domain truth: encodes how a real DM works (RAID scoring, margin vs plan, steerco structure) | CAPTURED, strengthened | FR-12 risk matrix, FR-13–15 EVM, FR-18/19 SteerCo guideline. |
| Workflow and team design, not just a bot | CAPTURED | Routing matrix §8, F9. |
| Governance first, not chat first | CAPTURED | §8, G-1..G-8, F7. |
| Measured, not claimed: quality is a number, not an adjective | CAPTURED | FR-55 "numbers, not adjectives". |
| Built the way it recommends teams work (BMAD + Claude Code) + build log | DROPPED-ACCIDENTALLY (build log) / weakened to one README line | See gap 1. |

### Audience

| Brief item | Status | Where / why |
|---|---|---|
| Primary: hiring managers for AI Ops Lead, AI Deployment, Head of Delivery/Ops, **Engagement Manager** roles in **Paris** (named companies) | CAPTURED mostly | UJ-3 (AI Ops), UJ-4 (AI Deployment), UJ-5 (Head of Delivery Ops). Engagement Manager role and Paris market not carried; no memlog decision. Minor DROPPED-ACCIDENTALLY. |
| Demo leads with workflow integration and team operating model, then drops into mechanics | CAPTURED, slightly weakened | FR-63 order puts the autonomy diagram on the first screen, but the 30-s video specified first (Weekly Run → Run Report → SteerCo Pack) is mechanics-first. Consider opening the video on the human/agent split. |
| ~2 min demo + 5 min README attention budget | CAPTURED (tightened) | UJ-3 "about three minutes"; FR-63. |
| In-product persona: fictional consultancy, **9-month** ERP migration, **logistics** client, 25–30 people, 4 workstreams, fixed price with margin target | CHANGED (unlogged) | PRD: systems integrator, **manufacturing-and-trading holding**, ~30 people, 4 workstreams, 10 simulated weeks to Go-Live; program length not stated. It came from Hanna's UJ-1 narrative (memlog event), but the brief memlog records an explicit decision to *keep* the logistics client, and the PRD memlog never logs the switch. Log it so the brief and the PRD don't look inconsistent. |
| Secondary: author herself, interview material at two altitudes (mechanics; business transformation) | CAPTURED | UJ-5 bridge, Vision author paragraph, F9 business case. |

### Problem

| Brief item | Status | Where / why |
|---|---|---|
| DM spends hours pulling status, reconciling burn, chasing owners, rewriting decks; risks surface late; margin drift at month-end | CAPTURED | Vision ¶2–3, JTBD. |
| Generic AI chat: confident summaries without traceability | CAPTURED | Citations, G-5, FR-39. |
| 3–5 h/week reporting `[ASSUMPTION]` | CHANGED-DELIBERATELY | Open Q6, FR-59 baseline protocol (research P5). |
| Teams "using AI" = individuals pasting into chat; no workflow, approval policy, quality bar or measure | CAPTURED | F9, UJ-3. |
| Portfolio problem: no inspectable artifact | CAPTURED | F10. |

### Solution mechanics

| Brief item | Status | Where / why |
|---|---|---|
| Weekly run triggered from CLI | CAPTURED | FR-9. |
| Custom MCP server over synthetic data | CAPTURED | FR-8, NFR-1, addendum. |
| Risk Analyst scores RAID against a rubric **skill**; Finance Analyst margin/burn vs plan | CAPTURED (logic) / DROPPED (as Skill) | FR-12–15; Scope Analyst added deliberately. Skill packaging: gap 2. |
| Reporter drafts weekly status and SteerCo pack, each in a fixed format defined as a skill | CHANGED-DELIBERATELY (weekly status → Run Report) / DROPPED (Skill packaging) | Memlog: Weekly Status Report merged into Run Report. |
| Critic scores drafts against the rubric; low score → one revision | CHANGED-DELIBERATELY | Memlog F7: Critic kept for logic, contradictions, status vs evidence, tone; FR-40 revision loop (max 2) is per Claim. Critic moved to Phase 2 (§6.0). The rubric-score trigger is gone; nothing in the memlog explicitly drops it. |
| Hooks: tool allow-list, citation check, PII redaction, token budget | CAPTURED, extended | FR-38–48. |
| Human approves, edits **or rejects** | CAPTURED mostly | F4 edits/Overrides/finalise. Rejecting a whole Draft (discard and re-run) is not an explicit flow; minor. |
| Risks above threshold escalated explicitly | CAPTURED | FR-12 Critical → Escalation proposal. |
| Only approved output is written out | CHANGED-DELIBERATELY | Copilot never sends; DM sends herself (memlog reversal). Send copy written only after readiness checks (FR-27). |
| Langfuse traces; eval of precision/recall + rubric scores on a golden set with seeded risks | CAPTURED, changed | Headline is now detection lead time (memlog F8). |
| Operating model: RACI, approval/escalation policy, weekly review, quality/cost monitoring, **rollout and adoption** | CAPTURED mostly / weakened (rollout) | F9 FR-56–62. "How it is rolled out" (pilot, onboarding, sequencing for a team) has no FR; FR-62 covers only data readiness. Minor DROPPED-ACCIDENTALLY. |

### Success criteria

| Brief item | Status | Where / why |
|---|---|---|
| Demo: one command, full week incl. approval step, < 3 min | CHANGED-DELIBERATELY (time) + CONTRADICTION + approval step dropped | See gap 4. |
| Precision ≥ 0.8, recall ≥ 0.7 | CAPTURED (provisional) | SM-4, FR-50. |
| Mean critic rubric score ≥ 4/5 | CHANGED-DELIBERATELY | FR-51: judge threshold only if judge–author agreement is acceptable. |
| 100% of claims in approved drafts cite a work-item ID | DROPPED-ACCIDENTALLY (as metric) | See gap 5. |
| Zero outbound actions without approval in tests | DROPPED-ACCIDENTALLY (as metric) | See gap 5. Mechanism in FR-38 and Non-Goals. |
| Weekly run cost under a cap, in the eval report | CAPTURED | FR-44, FR-54, SM-C4; cap value Open Q2. |
| Operating model readable in one page | CAPTURED (loosened) | F9 is 2–3 pages; the autonomy matrix appears on the README first screen. |
| Used as an interview walkthrough; README understandable by a non-engineer in 5 min | CAPTURED | FR-63, FR-64, FR-67, UJ-3. |

### Scope, budget, stack, deliverables

| Brief item | Status | Where / why |
|---|---|---|
| ~20 h budget | CHANGED-DELIBERATELY | 60 h; Phase 1/Phase 2 (memlog). |
| Must: synthetic data generator + MCP server | CAPTURED | F1. |
| Must: Intake folded into orchestrator | CAPTURED | F2 description. |
| Must: three skills | See above | Gap 2. |
| Must: hooks, CLI approval, threshold escalation | CAPTURED | F4, F7. |
| Must: ~10-week golden set, P/R + LLM-as-judge, Langfuse | CAPTURED | F8. |
| Must: README with architecture diagram | CAPTURED | FR-63, FR-65. |
| Should #1: operating-model note | CHANGED-DELIBERATELY (promoted to Must) | Memlog MVP scope decision. |
| Should: Critic with one revision loop | CHANGED-DELIBERATELY | F7 Must, but Phase 2 per §6.0. |
| Should: Slack approval, "clearest visual proof the copilot lives inside the team's real workflow" | CHANGED-DELIBERATELY | Memlog F2: DM review in CLI; Slack only for Tech Leads (F5, Should, Phase 2). Consequence not addressed: **Phase 1 ships with no Slack at all**, so the brief's main visual proof of workflow integration is missing from the first demoable version. Worth a conscious note in §6.0. |
| Should: PII redaction and token-budget hooks | CAPTURED (promoted to Must) | FR-43, FR-44. |
| Should: golden set extended to 20 weeks | CHANGED-DELIBERATELY | Memlog: one continuous 10-week Program. |
| Should: eval report | CAPTURED | FR-55. |
| Should: 2-minute demo video | CHANGED-DELIBERATELY | 30-s README video + 3–5 min walkthrough (memlog F10). |
| Should: build log | DROPPED-ACCIDENTALLY | Gap 1. |
| Stretch: n8n, Notion, Metabase | CAPTURED | §6.3. |
| Stretch: Mistral as judge | CHANGED-DELIBERATELY (pulled into MVP) | FR-51, memlog F8. |
| Stretch: Dust rebuild | DROPPED-ACCIDENTALLY (minor) | Not in §6.3; no memlog entry. |
| Constraint: synthetic data only (NDA) | CAPTURED | Non-Goals, FR-2, FR-68. |
| Constraint: **Python and Claude Agent SDK** | WEAKENED | Not stated as a PRD constraint; appears only as an ADR topic (FR-65) and python-pptx. It lives in CLAUDE.md and the engineering guidelines. Consider one line in §8 or §9. |
| Constraint: public GitHub repo | CAPTURED | FR-68. |

### Vision

| Brief item | Status | Where / why |
|---|---|---|
| Stretch layer turns the demo into an operating workflow (n8n, Slack approvals, Notion, Metabase adoption KPIs) | CAPTURED partly / CHANGED-DELIBERATELY | §6.3; Slack approvals for the DM deliberately removed. |
| Mistral judge shows the system is model-agnostic | CHANGED-DELIBERATELY | Rationale is now self-preference bias (FR-51); the model-agnostic claim is gone. |
| Reference pattern for consulting conversations: how to introduce agentic automation into a delivery organisation with operating model, governance, evals and cost control from day one | DROPPED (Vision rewritten) | The PRD Vision was redrafted from Hanna's words (memlog) around margin protection and the author's lived experience; the consulting reference-pattern ambition was not carried or explicitly rejected. Low impact; restore one sentence if it still matters. |

### Open questions from the brief

| Brief item | Status |
|---|---|
| Reporting time saved | CAPTURED: Open Q6, FR-59 |
| Success thresholds | CAPTURED: Open Q7 |
| Cost cap | CAPTURED: Open Q2 (cap value not fixed) |
| Intake folded into orchestrator | CAPTURED: resolved in F2 |

## 3. Brief promises the PRD now contradicts

- **"Code proves hands-on fluency"** vs Claude Code writing all code (gap 3).
- **"< 3 min end-to-end including approval"** vs 5–15 min runs. Inside the PRD, FR-67 says 10 weeks replay "in a few minutes" (gap 4).
- **"Only approved output is written out" / Slack approval as the proof of workflow integration** vs CLI review and no Slack in Phase 1. Deliberate, but it weakens the brief's main message in the first demo.
- **Logistics client, 9-month program** (kept by explicit brief decision) vs manufacturing-and-trading holding, 10 simulated weeks. Unlogged.
- **"100% of claims cite… enforced"** vs FR-27/FR-40 letting the DM justify unverified Claims or mismatched numbers into the final pack.
