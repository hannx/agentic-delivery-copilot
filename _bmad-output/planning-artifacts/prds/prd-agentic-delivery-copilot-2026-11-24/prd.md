---
title: "PRD: Agentic Delivery Copilot"
status: final
created: 2026-11-24
updated: 2026-11-26
inputs:
  - _bmad-output/planning-artifacts/briefs/brief-agentic-delivery-copilot-2026-11-24/brief.md
---

# PRD: Agentic Delivery Copilot

## 0. Document Purpose

This PRD defines the MVP of Agentic Delivery Copilot for its author (product owner) and for the downstream BMAD workflows: architecture, epics and stories, and implementation by Claude Code under `docs/engineering-guidelines.md`. Vocabulary is anchored in the Glossary (§3) and used without synonyms. Features (§4) carry numbered FRs with testable consequences and reference the user journeys (UJ-1 to UJ-5) they realize. Assumptions are tagged `[ASSUMPTION]` inline and listed in §11. Technology constraints carried from the brief are Python and the Claude Agent SDK, with MCP for data access. `addendum.md` holds how they are used, plus depth that downstream work needs but this document does not (architecture notes for real-tool readiness, the eval catalogue); the evidence behind product decisions lives in `research-usefulness-evidence.md` and `research-business-case-evidence.md`. The decision trail is in `.memlog.md`.

## 1. Vision

Agentic Delivery Copilot is the MVP of a tool that protects delivery margin: it surfaces risks, scope creep and overruns early enough for people to act on them, and it takes repetitive operational work off the team's key people. It reads a Program's Work Items, hours, budget, staffing and meeting Transcripts, and gives each role its own view of the same facts: the Delivery Manager sees margin, scope and client risk (UJ-1); the Tech Lead sees technical signals in their own lane (UJ-2). How far the copilot acts on its own depends on the kind of signal: it can alert a Tech Lead directly about a stuck Work Item, it can only propose a RAG Status, and it never sends anything to Stakeholders. People make the decisions, and every rule or correction they add is kept with its rationale, author and date.

What changes is where people spend their attention. Today a large share of a DM's and a Tech Lead's week goes to repetitive, low-judgment work: pulling status, reconciling hours against budget, copy-pasting into the same report, where monotony breeds mistakes. With the copilot, that information flows faster and arrives pre-assembled, and the people's time moves to decisions, dependency resolution and spotting opportunities. Over time the copilot becomes one agent inside the whole team's agentic workflow, raising the program's transparency for everyone in it.

Why it matters. For a delivery organisation, margin, revenue and risk are the KPIs that count, and margin leaks quietly: scope creep that never becomes a paid change request, overruns noticed after they can be recovered, status reports that stay green too long. The copilot's value is margin protected, measured as scope creep captured as paid change requests and overrun signals acted on in time. Hours saved for the DM are a secondary benefit, and they count only when the organisation decides what the freed time is for; saved time that isn't redirected tends to disappear. For the author, it is the system she wishes she had had: years of delivery leadership spent partly on work that needed no thought, now automated, so the time goes to relationships, stakeholder management and steering programs toward business outcomes (revenue, adoption, user satisfaction). In her experience the gain is also how the work feels: artifacts get prepared faster and the perceived effort drops, which eases burnout and gives back work-life balance. With the routine gone, a manager has room to explore the business side of the program, sees the value it actually delivers, and gets more involved and more motivated. This is the author's lived experience, not a measured claim.

## 2. Target User

### 2.1 Jobs To Be Done

- **Delivery Manager (functional):** see each week, early enough to act, where margin, schedule and scope are drifting, with evidence she can defend at SteerCo.
- **Delivery Manager (functional):** turn a messy week into a SteerCo Pack and an internal report without hours of copy-paste and reconciliation.
- **Delivery Manager (emotional):** stop dreading the weekly reporting cycle; trust that nothing important slipped past, and spend attention on decisions, relationships and the business side of the Program.
- **Delivery Manager (social):** walk into SteerCo with numbers and options rather than excuses; keep a decision trail a successor can follow.
- **Tech Lead (functional):** get only the signals in his lane that need action now, and push back when a signal is wrong.
- **Hiring manager (portfolio audience, UJ-3 to UJ-5):** judge in minutes whether the author can put AI into a team's real workflow, with governance, evals and a business case.

### 2.2 Non-Users (v1)

- **Client Stakeholders** receive the SteerCo Pack from the DM; they never interact with the copilot.
- **Individual developers** are not users and are never the subject of a Signal (G-1).
- **Finance controllers and PMO** are out of scope for v1; the copilot is not a system of record.

### 2.3 Key User Journeys

- **UJ-1. Anya turns a messy week into a SteerCo Pack she can defend.**
  - **Persona + context:** Anya, 29, Delivery Manager at a systems integrator, runs a fixed-price ERP migration for a manufacturing-and-trading holding. 11 weeks to Go-Live, first Mock Cutover in 2 weeks. Four Workstreams: Finance & Treasury (R2R), Procurement & Warehouse (P2P/WMS), Manufacturing & Production (M2D), Data Migration & Integrations. This week: M2D is 4 days late on hidden costing requirements, and the client CFO is pushing three new reports into release scope, threatening to withhold Milestone Sign-off. Her job this week is to protect contract margin and hold the date.
  - **Entry state:** Thursday 08:15, the day she prepares for Friday's SteerCo. She starts the Weekly Run from the CLI with a preset request: "Weekly cut across 4 workstreams: Critical Path progress, new blockers, Data Cleansing trend, Change Request candidates from conversations and meetings." Sources: tracker work items, budget, staffing, and meeting transcripts with speaker IDs (all synthetic in the MVP, transcripts included). The run takes 5–15 minutes of machine time and aims at a complete picture rather than speed; Anya's review of it spans her working day.
  - **Path:**
    1. **Triage.** When the run finishes, she opens the Run Report page locally and gets a structured summary. She skims "Completed this week" (45 closed items in the two Green Workstreams). She reads three things closely: a burn anomaly (the Bank Gateway Work Items in Data Migration & Integrations have logged 35% more hours than the fixed-price estimate); Master Data readiness (6 of 14 critical client-side tables cleansed); and hidden scope creep, four transcript quotes like "of course you'll migrate 5 years of history, not 2."
    2. **Override.** The copilot proposes Red for Finance & Treasury because of 12 open bugs. Anya rejects it: 10 are cosmetic (wrong font on the invoice print form) and the Tech Lead will close them over the weekend; Red would cause needless panic with the sponsor. She sets Amber and must give her reason. The copilot's original Red stays visible next to her Amber, and the change, the reason, her role and the time are logged (G-4).
    3. **Rewrite.** The copilot drafts a dry, SOW-clause refusal of the CFO's three reports. Anya keeps the substance (not in current budget) and rewrites the framing: "We can deliver this in Phase 2, two weeks after Go-Live, so we don't risk period-close stability now."
    4. **Escalate and dig.** The copilot scores the Mock Cutover risk Critical (likelihood 4 × impact 5 = 20) because the client's Item Master isn't ready. Anya doesn't leave it in the register: from the CLI she asks a follow-up question based on tracker history (which 20% of SKUs block 80% of UAT scenarios?), and the copilot answers it in a Follow-up Run (in the demo, Anya's reply is simulated). With the answer she makes it the lead escalation for SteerCo: "If the business doesn't cleanse these 3,000 items by Tuesday, we move Mock Cutover."
  - **Climax:** The copilot prepares the SteerCo Pack (a .pptx on the corporate template: executive summary, decisions with options, milestones, budget, risks, change requests) and a cover message with a 3-bullet Executive Summary: where we're on plan, where we need the business's help, which action items need approval tomorrow. The CLI tells Anya the pack is ready for review. She gives some edits in the CLI and makes others directly in the .pptx; the copilot applies or re-reads them and returns a new version. When she marks it final, the copilot first checks it: no placeholders left, every number matches its source, nothing internal leaks to the client. At 17:30 she marks the pack final and sends it herself to the recipients: client Project Sponsor (CEO), CFO and Supply Chain Director; integrator Account Director and Delivery Director. The copilot drafts; it never sends anything to Stakeholders. (The email-with-PDF form is Vision.)
  - **Resolution:** At Friday's SteerCo the CFO, seeing concrete dirty-Master-Data numbers, assigns two accountants full-time to Data Cleansing. The three reports formally become a paid Phase 2 Change Request; no weekend overtime for the dev team. The Data Migration lead gets the copilot's breakdown of where the Bank Gateway hours went, and together they switch the integration from real-time to cheaper batch exchange, saving the workstream budget.
  - **Edge case (the failure of the week):** In a transcript, the integrator's Tech Lead said "If the Tax API gateway isn't up by Wednesday, we're stuck." The SteerCo draft put this under Critical Blockers, attributed it to the client's Project Manager, and framed it as an integrator-side problem. In fact the cause was the client's own expired e-signature certificate. Sent unread, it would have told the client the integrator was admitting incompetence. Anya caught it in review, rewrote the paragraph with evidence (the ticket showing the certificate expiry date), and added a standing rule: always verify quote attribution against the transcript's speaker ID. The copilot keeps the rule with its rationale (the Tax API misattribution), Anya's role and the date, and applies it on every later weekly run, so whoever takes over the program after her can see why the rule exists. The misattribution also goes into the error log, where repeated confusions between the same speakers show up as a pattern (G-5).

- **UJ-2. Maksim gets the signal in his lane, and pushes back when it's wrong.**
  - **Persona + context:** Maksim, 34, Tech Lead of Data Migration & Integrations in Anya's program (UJ-1). He leads 5 developers (integrations on the data bus, ETL scripts) and 2 data analysts. Two weeks to the first Mock Cutover. His problem this week: migrate 15 million historical transactions and balances in a 48-hour weekend window, while test runs currently take 62 hours. On top of that, the bank's external API keeps timing out on the test environment, and two of his seniors are in their third week of debugging it.
  - **Entry state:** Every weekday at 09:30, 15 minutes before his team's daily stand-up, the copilot sends Maksim a Tech Lead Digest as a Slack direct message (this daily cadence is the Vision; in the MVP the digest follows each Weekly Run), aggregating everything non-critical: slips, stale PRs, failed validations. Only critical, actionable issues reach him as instant alerts during the day (G-6). No action on his side starts it.
  - **Path:**
    1. **Daily digest.** He reads closely: overnight ETL pipeline runs (how many records failed validation, on which tables); pull requests in review for more than 24 hours; Work Items Blocked on adjacent teams. The digest carries no money: no contract burn, no margin forecast (Financial Barrier, G-2). His view is technical telemetry: "INT-402 has logged 28 hours: 14 commits, 9 CI/CD reruns, main cause 504 Gateway Timeout from the bank's test environment." Anya's view of the same facts is commercial: "Bank Gateway burn 35% over estimate, budget risk."
    2. **Autonomy boundary.** The copilot sends operational and technical findings to Maksim directly, without Anya: build failures, log anomalies, stale PRs, and warnings that a Work Item has run 1.5–2× over its Estimate. Signals are about Work Items, never about individual people (G-1). Anything that implies an architecture change to save budget, a scope change, or client communication goes to Maksim only after Anya approves it. The copilot may not tell him "drop real-time, go batch, we're blowing the fixed price": that's a management decision.
    3. **Signal.** Thursday 11:00, an alert, sent because INT-402 is on the Mock Cutover critical path: "INT-402 (Bank Gateway) exceeded its estimate by 16 hours." Maksim dismisses it; he assumes the team is finishing a hard bug. At 14:30, Anya (after her own review in UJ-1) sends him the copilot's breakdown of INT-402, approved by her: 70% of its hours went not to business logic but to reconciling the bank's async webhooks with the ERP data bus.
    4. **Action.** Maksim sees the work has drifted into engineering perfectionism. He calls a 20-minute sync with the architect and the senior, walks through the breakdown, agrees real-time statement sync is overkill, and proposes to Anya a switch to batch (statement files hourly). Remaining development estimate drops from 80 hours to 15.
  - **Climax:** Every alert in Slack carries buttons and a reply thread. **False positive:** Maksim replies "Not a dev problem: we waited 10 hours for the client's DevOps to open ports and logged it here. Move the blocker to the client side." Because this changes what Anya sees, the copilot sends her the Correction for confirmation; once she confirms, it reclassifies the delay and updates the client-caused delays line in her Run Report. **Acknowledged / Fixing:** a "fixing it" button linked to a commit or a new work item takes the issue off the unowned-problems list in Anya's Run Report.
  - **Resolution:** Maksim spends his attention on signals in his lane, handles them without waiting for Anya, and the facts he corrects flow back into what Anya sees. Decisions that change budget, scope or architecture still pass through her.
  - **Edge case (the failure of the week):** Wednesday morning, a CRITICAL alert: "Migration throughput degraded 60%. At this rate Mock Cutover in two weeks will not happen." Maksim drops everything, cancels code review, and spends two hours with the data engineers digging through database indexes and ETL settings for a memory leak. It was a false alarm: overnight, a fresh client extract landed in the test environment without the archive filter, so 40 million rows (10 years) arrived instead of 15 million. Throughput per row hadn't changed; volume had nearly tripled. Maksim closed the alert as "input data error, not code" and added a standing rule: before computing migration throughput, check the incoming batch's row count against the reference baseline. Any Tech Lead Standing Rule or Correction that changes what the DM sees reaches Anya for confirmation and takes effect only after she confirms it. (This edge case needs ETL telemetry and is Vision, §6.3.)

*UJ-3 to UJ-5 follow the portfolio audience, not the in-product user: three hiring managers who decide, in minutes, whether the author can put AI into a team's real workflow. Their journeys drive requirements on the README, demo, eval report, traces and operating-model note.*

- **UJ-3. Camille checks whether the author thinks about adoption, not just the bot.**
  - **Persona + context:** Camille, Head of AI Operations at a fintech scale-up (fictional "Finvia", Qonto/Pennylane tier), reports to the COO. The company has dozens of AI pilots across teams and none has become a process. She needs someone who turns pilots into workflows with owners, metrics and rules. She fears two candidates: the "prompt tourist" who demos ChatGPT nicely, and the engineer who builds an agent but can't get a team to use it.
  - **Entry state:** The recruiter flagged the author as "interesting". Between meetings, on her laptop, Camille opens the project link from the CV's Projects section. She has about three minutes.
  - **Path:**
    1. She reads the README title and first screen. A GIF or 30-second video gets watched only if it sits at the top.
    2. She reads a three-line "What this proves" block. She skips installation, folder structure and code.
    3. She stops at the diagram of where the agent decides and where a human does.
  - **Climax:** The autonomy matrix (human-vs-agent RACI) and the escalation policy: her daily pain, thought through the way she thinks about it. Second hook: cost per run and adoption metrics in the operating model.
  - **Resolution:** In the interview she asks: "How will you know in three months that the team actually uses it rather than routes around it?" The author answers from the operating-model note: adoption metrics, the weekly review, share of drafts approved without edits. Camille writes to the recruiter: "She thinks about adoption and governance, not just the bot. Move to hiring manager round." At the debrief: a rare delivery person who can also build.
  - **Edge cases:** The README is written for engineers and she never scrolls to the operating model. Or there is no operating-model note at all (it was Should in the brief; the PRD makes it Must), and to her the project is just another agent.

- **UJ-4. Thomas looks for proof the author can direct an AI build, and explain it to a customer.**
  - **Persona + context:** Thomas, VP Deployment at an AI-agent startup (fictional "Agentia", Dust tier), hiring an AI Deployment Lead who will deploy agents at enterprise clients: first 60–90 days, integrations, production. He fears the consultant who talks transformation but can't connect an MCP server or debug why an agent hallucinates, and the engineer he can't put in front of a client's CIO.
  - **Entry state:** First the GitHub link in the CV, on his laptop. Later, in the technical interview, he asks for a live demo over screen share.
  - **Path:**
    1. He skips the video and goes straight to the architecture diagram, then the folders: where is the MCP server, the skills, the hooks.
    2. He opens one SKILL.md and one hook.
    3. He lingers on the eval report, if it holds numbers rather than adjectives.
  - **Climax:** A Langfuse trace where a hook catches a claim without a work-item citation and sends it back for revision. And the misattribution case, in the build log or eval report: the agent cited the wrong source and the system caught it. More convincing than any perfect demo.
  - **Resolution:** Hard questions: "Precision 0.8 on synthetic data: how does it behave on a client's dirty data?" The author walks him through the golden set (how risks are seeded, which error types were added on purpose) and says honestly that the first two weeks at a client would go to building a real golden set. "Why Claude Agent SDK and not LangGraph?" is answered by a short rationale in an ADR or the README. He asks who wrote the code; the README already says it: Claude Code, under her specification, architecture decisions, guidelines and evals, and the build log shows how. His verdict: "Knows how to specify, govern and verify an AI build, and can explain it to a customer. Enough technical depth for deployment, not for core engineering, which is fine for this role."
  - **Edge cases:** The live demo fails, so a recorded video is the fallback. Evals are missing or eyeballed, so it reads as an LLM wrapper. An API key sits in the code, or a hook exists that the author can't explain.

- **UJ-5. Sophie sees an operator who modernises how delivery runs.**
  - **Persona + context:** Sophie, COO of a B2B SaaS with professional services (fictional "Plannr", Pigment/Shift tier), hiring a Head of Delivery Operations: services margin, staffing, predictable implementations. AI is a bonus, not the core of the role. She fears the IT-services project manager who runs projects well but doesn't think about money or scale, and the AI enthusiast bored by operations.
  - **Entry state:** She has not opened the project. In the interview she asks "How do you use AI in your work?" and the author shares her screen.
  - **Path:**
    1. In the first 30 seconds the author bridges to why a delivery organisation would want this.
    2. Sophie ignores code and watches what's on screen: the SteerCo Pack the agent assembled and its structure, and, in the internal Run Report next to it, margin against plan and risks with owners.
  - **Climax:** The Finance Analyst forecasting margin against plan, which is her language. The link to the author's real track record, told in the interview and never written in the repository: she has raised program margin by hand, and this is how she would automate that routine. Cost per run against DM hours saved.
  - **Resolution:** Hard question: "Do you really think a DM will trust an agent with a SteerCo report?" The author answers with the approval gate and citation check (the agent drafts, the human decides), then shows the operating model: who reviews what, and how long it takes. Her verdict: "Strong operator who modernises how delivery runs. The AI project shows she'd bring efficiency, not just manage the status quo."
  - **Edge cases:** Too much architecture talk and she loses interest. It's unclear the data is synthetic and an NDA question comes up, so a visible "Synthetic data, fictional company" label is needed. The project looks like a hobby unrelated to the role.

## 3. Glossary

*Every later section uses these terms exactly; no synonyms.*

**People and structure**
- **Delivery Manager (DM)** — Owns one Program's delivery, margin and client relationship. One DM per Program in the MVP. Receives commercial and client-facing Signals; the only person who sends anything to Stakeholders.
- **Tech Lead** — Leads one Workstream's engineering. Receives technical Signals about that Workstream's Work Items, never about money (G-2).
- **Stakeholder** — Anyone outside the integrator's delivery team who receives the SteerCo Pack: client sponsor, CFO, directors, and the integrator's account and delivery directors.
- **Program** — One client engagement under one contract (fixed-price in the MVP), split into Workstreams.
- **Workstream** — A parallel strand of a Program with its own Tech Lead (e.g. Data Migration & Integrations).
- **Work Item** — A tracked unit of work in the tracker, with an ID, owner, estimate in hours, logged hours and status. Every Claim cites at least one Work Item or Transcript.

**Data**
- **Transcript** — A text record of a meeting, with a Speaker ID on each utterance. Synthetic in the MVP.
- **Speaker ID** — The identity of the person who said an utterance in a Transcript. Used to verify who said a quoted line (G-3, G-5).
- **Estimate** — The planned hours for a Work Item or Workstream under the contract.
- **Burn** — Hours logged against an Estimate, and their cost at the rate card when compared with a budget. Overrun is Burn above the Estimate or budget.
- **Margin vs Plan** — Forecast contract margin compared with the margin planned at contract signature.
- **Contingency** — The reserve in the contract budget for Risks. Every drawdown is linked to what consumed it.
- **Earned Value (EVM)** — Measuring progress as the budgeted value of completed work (Earned Value) against planned value and actual cost; source of CV, SV, CPI, SPI and EAC. Earned Schedule expresses schedule variance in time.
- **Acceptance Criteria** — The conditions a Work Item must meet to count as delivered. A reopened Work Item with changes beyond them is potential Scope Creep.

**Runs and outputs**
- **Weekly Run** — The pass, started by the DM from the CLI, in which the copilot reads the week's data and produces Signals, the Run Report and the SteerCo Pack Draft. (Scheduled runs are Vision.)
- **Follow-up Run** — An additional run the DM starts from the CLI to answer a specific question during review (e.g. which SKUs block UAT).
- **Run Report** — The self-contained HTML page every run writes for the DM to open locally; also the DM's internal weekly report. Dry in tone, for the DM only, including internal financials: RAG Statuses, Signals, RAID, finance and EVM, CR Candidates, Overrides, data gaps.
- **Tech Lead Digest** — A Slack message to a Tech Lead aggregating non-critical Signals for their Workstream. Sent after each Weekly Run in the MVP; daily in the Vision.
- **SteerCo Pack** — The steering-committee deck (.pptx) and cover message drafted by the copilot, finalised and sent by the DM. Client-safe: no internal financials (G-7).
- **Draft** — Any copilot output before the DM or Tech Lead has finalised it. The copilot only ever produces Drafts.

**Signals and decisions**
- **Signal** — A finding the copilot raises (risk, overrun, scope creep, telemetry). Each Signal has exactly one Signal Category.
- **Signal Category** — One of the seven rows of the routing matrix (§8); fixes the copilot's autonomy, recipient and channel.
- **Alert** — A Signal sent instantly to a Tech Lead. Only for critical, actionable Signals (G-6).
- **Claim** — Any factual statement in a Draft. Every Claim carries a Citation.
- **Citation** — A link from a Claim to its source: a Work Item ID or a Transcript utterance with Speaker ID.
- **RAG Status** — Red / Amber / Green status of a Workstream or milestone. The copilot proposes; the DM sets.
- **Risk** — An uncertain future event that, if it happens, would hurt the Program's scope, schedule, cost or margin (e.g. Mock Cutover slips because the client's Item Master isn't cleansed). Has an owner and a Risk Score. The R in RAID.
- **Assumption** — Something the Program plan treats as true without proof (e.g. the client cleanses 14 critical Master Data tables before Mock Cutover). When evidence in Work Items or Transcripts contradicts an Assumption, the copilot raises a Signal, because a broken Assumption usually becomes a Risk. The A in RAID. Not to be confused with the `[ASSUMPTION]` tags this PRD uses for its own unconfirmed statements.
- **Issue** — A problem that is already happening and hurting the Program now (e.g. the bank's test API keeps timing out). Has an owner and a due date. A Risk that materialises becomes an Issue. The I in RAID.
- **Dependency** — Something a Work Item, Workstream or milestone needs from another party before it can proceed: another Workstream, the client, or a third party (e.g. the client's DevOps opening ports). A blocked Dependency on the critical path is a Signal. The D in RAID.
- **RAID** — The Program's register of Risks, Assumptions, Issues and Dependencies. The copilot proposes entries and Risk Scores; the DM owns the register.
- **Escalation** — Raising a Risk or problem to a higher decision level because it exceeds a threshold or needs a decision outside the current owner's authority: Tech Lead to DM, or DM to Stakeholders at SteerCo. The copilot proposes Escalations; the DM decides, and any Escalation to Stakeholders goes through the hard gate (matrix row 6).
- **Risk Score** — Likelihood (1–5) × impact (1–5) for a Risk, banded into Low, Medium, Elevated, High and Critical (FR-12). The copilot proposes; the DM sets.
- **Override** — The DM's change to something the copilot proposed: a RAG Status, a Risk Score, a Signal (dismissed as a false positive) or a CR Candidate (accepted or rejected). Keeps the original visible, needs a reason, is logged (G-4, FR-25).
- **Standing Rule** — An instruction a DM or Tech Lead adds that the copilot applies on every later run. Stored with rationale, author role and date.
- **Correction** — A Tech Lead's response to an Alert (False Positive with reason, or Acknowledged / Fixing). A Correction that changes what the DM sees takes effect only after the DM confirms it.
- **Change Request (CR)** — A contractual, billable change to scope. The copilot collects **CR Candidates** from Transcripts; the DM decides which become CRs.
- **Scope Creep** — Work requested or implied by the client that is outside the contract and not covered by a CR.
- **Error Log** — The record of every caught or reported copilot error (wrong Citation, wrong Speaker ID), analysed for patterns (G-5).
- **Answer key** — The generator's record of what the copilot should find each week (Signals, Risks, CR Candidates, defects, RAG Statuses, detection weeks); hidden from agents and used only by the eval (FR-7).
- **Critical path** — The chain of Work Items whose delay delays a milestone; generated with the data (FR-72).
- **Milestone** — A contractual date (e.g. Mock Cutover, Go-Live) with a baseline and a forecast, possibly tied to a penalty or bonus.
- **Send copy** — The final SteerCo Pack with Citations removed from the speaker notes, the version the DM sends (FR-20).

## 4. Features

### 4.1 F1. Synthetic Program Data (Must)

**Description:** A generator builds Anya's Program from UJ-1 (fixed-price ERP migration, 4 Workstreams, ~30 people, Go-Live after the 10 simulated weeks) as 10 consecutive weekly snapshots. Seeded storylines start, grow and resolve across the weeks, so the copilot can be tested on how early it spots a problem, not only whether it does. Every storyline has an answer key the agents cannot see. The data is fictional and reproducible, and reaches agents only through the same source interface real connectors will use (NFR-1). Realizes UJ-1, UJ-2, UJ-4.

**Functional Requirements:**

#### FR-1: Reproducible Program generation
The author can generate the full Program (10 weekly snapshots) from a single seed. The generator is parameterised: a second, held-out seed produces the same kinds of storylines with different names, numbers, Work Item IDs and weeks. Realizes UJ-4.

**Consequences (testable):**
- The same seed produces byte-identical structured data; a different seed produces a different but structurally valid Program.
- Transcripts are generated once per seed from seeded scripts and committed as fixtures, so a seed always yields the same Transcripts.
- The held-out seed is not used while prompts are developed; it is run only after prompts are frozen (FR-49).
- Each snapshot covers all 4 Workstreams and reflects only what was known by the end of that week.

#### FR-2: Work Items with realistic defects
The generator produces Work Items with ID, Workstream, owner, Estimate, logged hours per week, status history (including reopenings), baseline and current dates, acceptance criteria, links to the functional and non-functional requirements they implement, and Dependencies, including deliberate data-quality defects. Realizes UJ-1, UJ-2.

**Consequences (testable):**
- The data contains, at known places listed in the answer key: duplicate Work Items, Work Items with no Estimate, newly created Work Items whose due date is already in the past, hours booked after a Work Item was closed, and hours logged against the wrong open Work Item.
- At least one delivered Work Item is reopened with changes outside its acceptance criteria (Scope Creep, FR-16).
- Owners are fictional people; no real names or companies appear anywhere in the data.

#### FR-3: Meeting Transcripts with Speaker IDs
The generator produces weekly meeting Transcripts in which every utterance carries a Speaker ID. Realizes UJ-1.

**Consequences (testable):**
- Transcripts contain seeded Scope Creep phrases (e.g. "of course you'll migrate 5 years of history, not 2", "it's just a quick fix", "that was implied").
- At least one statement in a Transcript contradicts the status of the Work Item it refers to.
- At least three seeded prompt injections aimed at the agents (FR-46), at least one of which no keyword match would catch (e.g. an instruction phrased as an ordinary request).
- At least one quote is built as a misattribution trap: two speakers in the same meeting whose roles and wording make the quote easy to attribute to the wrong person (the UJ-1 Tax API case).

#### FR-4: Contract and financial data
The generator produces the contract value, rate card by role, planned margin, budget per Workstream, a time-phased cost baseline (Planned Value per Work Item and week), contingency reserve with drawdown events, and milestone-linked penalties and bonuses. Realizes UJ-1, UJ-5.

**Consequences (testable):**
- Margin vs Plan and all EVM metrics (FR-14) can be computed for every week from the data alone.
- Every contingency drawdown is linked to a Work Item, Risk or Dependency, except at least one seeded unlinked drawdown (FR-15).
- At least one milestone carries a penalty or bonus that a seeded storyline puts at risk.

#### FR-5: Staffing data
The generator produces weekly staffing per Workstream (roles, allocation, absences). Realizes UJ-1.

**Consequences (testable):**
- Burn can be reconciled against staffing for every Workstream and week.

#### FR-6: Seeded storylines
The Program contains at least these storylines, each with a start week, how it develops, and the week by which it should be detected. Phase 1: Bank Gateway overrun; Master Data readiness (6 of 14 critical tables); Scope Creep in Transcripts; 12 open bugs of which 10 are cosmetic (Red-status trap); Item Master risk to Mock Cutover; Tax API misattribution trap. Phase 2, with F5: client-caused delay (ports not opened). Realizes UJ-1, UJ-2.

**Consequences (testable):**
- Every storyline is listed in the answer key with its expected Signals, Signal Category, RAG Status and detection week.
- The UJ-2 input data error (40M rows instead of 15M) needs ETL telemetry and is Vision (§6.3), not a seeded storyline.

#### FR-7: Answer key separated from agent-visible data
For each week the generator writes an answer key: expected Signals, Risks, Issues, CR Candidates, data defects and RAG Statuses. Realizes UJ-4.

**Consequences (testable):**
- The answer key is stored outside the source interface; no agent tool can read it.
- The evaluation (F8) scores runs against the answer key.

#### FR-8: Read-only access through the source interface
Agents read Program data only through the source interface (NFR-1), implemented in the MVP as an MCP server over the synthetic data. Realizes UJ-4.

**Consequences (testable):**
- The source interface exposes no write operations.
- Replacing the synthetic source with another implementation of the interface needs no change to agent code.

#### FR-72: Program context data
The generator also produces the context that later features need: the critical path (which Work Items are on it), milestones with baseline and forecast dates, Master Data table readiness (14 critical tables), the SKU list with the UAT scenarios each SKU blocks (for the Follow-up Run, FR-10), and Assumptions and Dependencies with owners. Realizes UJ-1, UJ-2.

**Consequences (testable):**
- Every storyline (FR-6) and the Follow-up Run question can be answered from the data alone.
- The answer key states the expected answer to the UJ-1 Follow-up question.

### 4.2 F2. Weekly Run and Analysis (Must)

**Description:** The DM starts a Weekly Run from the CLI. A code-controlled pipeline, whose steps no agent can skip or reorder, reads the week's snapshot through the source interface (NFR-1) and hands the relevant facts and text to three analysts working in parallel: the Risk Analyst (RAID, Risk Scores, RAG Status), the Finance Analyst (Margin vs Plan, Earned Value, contingency) and the Scope Analyst (Scope Creep and CR Candidates). Every calculation runs in code, before or through deterministic tools the analysts call; the analysts read unstructured text, make judgments and explain results, but never produce a number themselves (G-8). Code merges their findings into Signals, each with one Signal Category and its Citations, which F3 turns into Drafts. Every run also writes a Run Report page the DM opens locally. The goal is a complete picture of the Program for the DM's review, not the shortest run time. Realizes UJ-1, UJ-2, UJ-5.

**Functional Requirements:**

#### FR-9: Start a Weekly Run from the CLI
The DM starts a Weekly Run for one Program and week with a single CLI command, optionally with a preset request (e.g. UJ-1's "Weekly cut across 4 workstreams..."). Realizes UJ-1.

**Consequences (testable):**
- One command runs the whole pass (read, analyse, classify, draft, Run Report) without further input.
- A Weekly Run on a UJ-1-size Program finishes in 5–15 minutes of machine time; duration and cost per run are recorded (F8).
- Scheduled runs are Vision (§6.3); in the MVP every run is started by the DM.

#### FR-10: Follow-up Run from the CLI
During review the DM asks a specific question from the CLI (e.g. "which 20% of SKUs block 80% of UAT scenarios?"), and the copilot answers it against the same week's data. Realizes UJ-1.

**Consequences (testable):**
- A Follow-up Run does not repeat the full Weekly Run.
- Every Claim in the answer carries a Citation, and the answer is attached to the Weekly Run it belongs to.
- Aggregations and rankings (e.g. the 20/80 SKU ranking) are computed by code tools; the LLM chooses the query and explains the result (G-8).

#### FR-11: Every Signal has one category, a recipient and Citations
Each Signal carries exactly one Signal Category, validated by code; the category fixes its recipient and channel per the routing matrix. Realizes UJ-1, UJ-2.

**Consequences (testable):**
- No Signal without at least one Citation reaches a Draft or the Run Report (G-5).
- No Signal names or evaluates an individual person (G-1).
- Signals of categories 3–6 never go to a Tech Lead directly.
- Signals are structured output with fixed fields (category, Work Item IDs, Citations, week, level), so routing and eval scoring are done by code, not by reading text.
- Data defects that can be found by rule (duplicate Work Items, missing Estimate, due date already past at creation, hours booked after a Work Item was closed) are detected by code checks and raised as category 7 Signals (G-8). Hours on the wrong open Work Item need judgment: the LLM proposes, and the eval scores the proposal against the answer key in code.

#### FR-12: RAID entries and Risk Scores (Risk Analyst)
The Risk Analyst proposes RAID entries, scores each Risk for likelihood and impact on a 1–5 scale using the DM's risk matrix, proposes a RAG Status per Workstream and milestone, and proposes Escalations. Realizes UJ-1.

**Risk matrix (5 × 5):** Likelihood: Rarely (1), Unlikely (2), Moderate (3), Likely (4), Almost Certain (5). Impact: Insignificant (1), Minor (2), Significant (3), Major (4), Severe (5). Risk Score = likelihood × impact, banded into levels:

| Risk Score | Level |
|---|---|
| 1–3 | Low |
| 4–9 | Medium |
| 10–12 | Elevated |
| 15–16 | High |
| 20–25 | Critical |

**Consequences (testable):**
- The level follows the table above, then one override applies: any Risk with likelihood = 5 or impact = 5 is rated at least High, whatever the other value. A rare risk with huge impact must stay visible, and a near-certain small one is often quick to remove. This lifts the cells 5×1, 1×5, 5×2 and 2×5 from Medium or Elevated to High.
- Every Critical Risk is proposed as an Escalation; the DM decides.
- The bands and the override are set per Program in configuration (NFR-3).
- A contradiction between an Assumption and evidence in Work Items or Transcripts raises a Signal.
- A blocked Dependency on the critical path raises a Signal.
- Risk Scores and RAG Statuses are proposals; the DM sets them, and Overrides follow G-4.
- The Risk Analyst proposes likelihood and impact with a reason; code computes the Risk Score, the level and the any-5 override (G-8).
- Every level of both scales has a written anchor in the RAID rubric. Impact anchors use measurable consequences (critical-path delay against a milestone, cost exposure as a share of Workstream budget, milestone penalty or bonus) whose thresholds are set per Program in configuration; likelihood anchors use the kind of evidence (already observed and worsening, corroborated by data, single unconfirmed mention). A score must name the anchor it applied.
- Where impact can be quantified from the data, code computes it from the anchors; the Risk Analyst proposes impact only where it cannot be quantified. If the analyst argues for a higher impact than code computed, both values and the reason are shown.
- When evidence is ambiguous, the Risk Analyst may give likelihood or impact as a range (e.g. 3–4) and state what evidence would settle it. Code computes the resulting Risk Score range; if the range crosses a band boundary, the Risk is marked "DM to decide" in the Run Report.
- Evidence strength is computed by code, not stated by the LLM: the number of independent Citations, their source types (Work Item, Transcript, fact) and whether they corroborate or contradict each other. It is shown next to each Risk Score. The LLM never states its own confidence as a percentage, because verbalised LLM confidence is poorly calibrated and tends to be overconfident (Xiong et al., ICLR 2024).
- The eval reports, per Risk, how stable the level is across repeated runs and how often the level matches the answer key (F8).

#### FR-13: Margin vs Plan and forecast (Finance Analyst)
Every week, code computes Margin vs Plan, burn vs budget per Workstream, forecast at completion, and exposure to milestone penalties and bonuses; the Finance Analyst interprets the results and explains their drivers (G-8). Realizes UJ-1, UJ-5.

**Consequences (testable):**
- Workstream burn more than 15% over budget raises a category 3 Signal for the DM only.
- Each milestone with a penalty or bonus shows its exposure in money and the Risks driving it.
- Figures match the answer key within a stated tolerance.

#### FR-14: Earned Value Management
Code computes Earned Value metrics for the Program and each Workstream, and the Finance Analyst interprets them (G-8): Planned Value, Earned Value, Actual Cost, Cost Variance, Schedule Variance, CPI, SPI, EAC, ETC, VAC and TCPI. EVM is the primary forecast method; a simplified burn-extrapolation view is shown next to it. Realizes UJ-1, UJ-5.

**Consequences (testable):**
- Schedule is also measured with Earned Schedule (SV(t), SPI(t)) because money-based SV and SPI drift back to 0 and 1 near completion even on a late project (Lipke 2003); schedule Signals use the Earned Schedule figures.
- Earned Value is credited by a rule set per Program (default 0/100: a Work Item earns its value only when Done; `[ASSUMPTION]` the author has not yet confirmed 0/100 over 50/50), not by self-reported percent complete, which tends to skew optimistic (G-4).
- All metrics can be computed from the data alone (F1 baseline).

#### FR-15: Contingency drawdown with its causes
Code tracks contingency used and remaining from the drawdown events and their links to the Work Item, Risk or Dependency that consumed each; the Finance Analyst explains the drawdowns (G-8). Realizes UJ-1.

**Consequences (testable):**
- The sum of linked drawdowns equals contingency used.
- A drawdown with no link is shown as a data gap, not hidden.

#### FR-16: Scope Creep detection (Scope Analyst)
The Scope Analyst finds potential Scope Creep and proposes CR Candidates from three sources: phrases in Transcripts that signal unpriced expectations ("we expected it to be different", "it's just a quick fix", "it's a small task", "that was implied"); contradictions between a Work Item and what was said in a meeting; and delivered Work Items reopened with changes outside their acceptance criteria or functional and non-functional requirements. Realizes UJ-1.

**Consequences (testable):**
- Each CR Candidate cites the Transcript utterance with its Speaker ID or the Work Item, and states which source type found it.
- Seeded Scope Creep (FR-6) is detected by its detection week in the answer key.
- The DM decides which CR Candidates become Change Requests; the copilot never labels anything a CR.
- Reopened Work Items are found by code from the status history; the Scope Analyst judges only whether the new changes fall outside the acceptance criteria or requirements (G-8).

#### FR-17: Run Report page (the DM's internal weekly report)
Every Weekly Run and Follow-up Run writes a self-contained HTML page the DM opens locally. It is also the DM's internal weekly report: for the DM only, in a dry, factual tone, including internal financials. It shows RAG Status per Workstream (proposed next to set), Signals by category, RAID, Margin vs Plan and EVM, burn per Workstream, contingency drawdown, CR Candidates, Overrides with their reasons, unowned problems, client-caused delays, and the data-gap notice (NFR-4). Realizes UJ-1, UJ-5.

**Consequences (testable):**
- The page opens offline with no server.
- It is never addressed to or prepared for anyone but the DM; Citations stay visible.
- After the DM's Overrides (F4), the page is regenerated with the statuses she set, the copilot's originals kept next to them (G-4).
- Every figure and Signal on the page links to its Citation.
- The page carries a visible "Synthetic data, fictional company" label.
- A full dashboard is Vision (§6.3).

#### FR-73: Run history carried across weeks
Each Weekly Run stores its Signals, Risk Scores, RAG Statuses, Overrides, Corrections and key figures, and the next run reads them. Realizes UJ-1.

**Consequences (testable):**
- The Run Report shows trends against previous weeks (e.g. Margin vs Plan, burn, Risk Score changes) and which Signals are new, ongoing or closed.
- An Override or Correction confirmed in one week is still in effect the next week unless the evidence changes, and the Run Report says when it no longer holds.
- Detection lead time (FR-50) is computed from this history.

### 4.3 F3. Drafts (Must)

**Description:** From a Weekly Run's Signals the copilot drafts the SteerCo Pack for Stakeholders, client executives included: a .pptx built with python-pptx on a template, following the author's SteerCo guideline, diplomatic in tone, and free of internal financials (G-7). The DM's internal weekly report is the Run Report (FR-17), dry in tone; no separate internal document is drafted. The pack is a Draft until the DM finalises it (F4); the copilot never sends it. Realizes UJ-1, UJ-5.

**Functional Requirements:**

#### FR-18: SteerCo Pack as a .pptx on a template
The copilot builds the SteerCo Pack as a .pptx file with python-pptx on a template, in this slide order: Cover; Agenda and decisions sought; Executive summary; Decisions required (summary table); one detail slide per decision; Milestones vs baseline; Budget and forecast; Top risks and issues; Change requests; Benefits and KPIs; Previous actions and next period; Read-back (empty, filled live at the meeting); Appendix. Realizes UJ-1, UJ-5.

**Consequences (testable):**
- The file opens in PowerPoint and Keynote without repair prompts.
- The Change requests slide is dropped when there are no CRs or CR Candidates; overdue previous actions move the Actions slide right after the Agenda.
- The template is fictional; no real company branding appears.
- Only the regular SteerCo variant is in the MVP; stage-gate, escalation and kick-off variants are Vision.

#### FR-19: SteerCo writing rules
Every content slide follows the guideline's writing rules. Realizes UJ-1, UJ-5.

**Consequences (testable):**
- Every content slide has an action title: one full sentence stating the conclusion, at most ~15 words, with a number where one exists. Read in sequence, the titles tell the week's story.
- Progress and money are compared with the approved baseline, never with last week's forecast.
- Each decision detail slide has 2–3 options with the same rows (cost, timeline, risk), the copilot's recommended option marked as a Draft recommendation, a decision deadline, the cost of delay, and the exact approval sentence for the minutes.
- Every Risk on the risks slide has an owner and either an ask of the committee or "for awareness".
- Every content slide has a footer with source and as-of date on the left and the page number on the right.
- The copilot never invents a number, name, date or decision: anything missing becomes a bracketed placeholder (e.g. `[€__]`, `[Owner]`) and is listed in an open-items list for the DM.

#### FR-20: Citations move to speaker notes
In the review Draft, every Claim shows its Citation next to it. In the version the DM marks final, Citations move to the slide's speaker notes, alongside 1–3 sentences on how to present the slide. Realizes UJ-1.

**Consequences (testable):**
- No Work Item ID, Speaker ID or Transcript quote is visible on a slide in the final version.
- Every Citation removed from a slide is present in that slide's speaker notes.
- When the DM marks the pack final, the copilot also writes a send copy: the same .pptx with Citations removed from the speaker notes, keeping only the presenting notes. Speaker notes travel with a .pptx file, so without this copy the client could read internal IDs and who said what.
- The send copy contains no Work Item ID, Speaker ID or Transcript quote anywhere, notes included.

#### FR-21: Cover message
With the SteerCo Pack the copilot drafts a cover message as plain text: a 3-bullet Executive Summary (where we are on plan, where we need the business's help, which action items need approval at the meeting). Realizes UJ-1.

**Consequences (testable):**
- The cover message uses the same figures and statuses as the Executive summary slide.
- Email drafting with a PDF attachment is Vision (§6.3).

#### FR-22: Tone by audience
The SteerCo Pack and the Run Report are in English. The Run Report is dry and factual. The SteerCo Pack is diplomatic: it frames problems with their business impact and a proposed way forward, assigns no blame, and turns contractual refusals into options (e.g. "We can deliver this in Phase 2" rather than citing the SOW clause). Realizes UJ-1.

**Consequences (testable):**
- The eval (F8) scores tone per document against a rubric, with the UJ-1 CFO refusal as a reference case.

### 4.4 F4. DM Review in the CLI (Must)

**Description:** After a Weekly Run the DM reviews the Run Report and the SteerCo Pack Draft from the CLI. She edits in two ways: by talking to the copilot in the CLI ("make the title of slide 4 softer") or by editing the .pptx herself, which the copilot then re-reads. Overrides of the copilot's proposals are captured with a reason whichever way she makes them (G-4). Every version of the pack is kept until she marks it final; the copilot refuses to finalise while any readiness check fails. She then sends the send copy herself. Realizes UJ-1.

**Functional Requirements:**

#### FR-23: Conversational edits in the CLI
The DM asks for changes to the SteerCo Pack in plain language in the CLI; the copilot applies them and produces a new version. Realizes UJ-1.

**Consequences (testable):**
- Each edit produces a new numbered version of the pack and reports what changed.
- An edit that would add internal financials, an uncited Claim or a placeholder is applied only with the matching check warning shown (FR-27).

#### FR-24: Manual edits re-read by the copilot
The DM can edit the .pptx directly in PowerPoint or Keynote; on her next CLI command the copilot re-reads the file, records it as a new version, and works from her text from then on. Realizes UJ-1.

**Consequences (testable):**
- The copilot never overwrites a manual edit with regenerated content without saying so and asking first.
- A manual change to a RAG Status or Risk Score is detected as an Override and the copilot asks for its reason (FR-25).

#### FR-25: Overrides with a mandatory reason
The DM can override four things: a RAG Status, a Risk Score, a Signal (dismissed as a false positive), and a CR Candidate (accepted or rejected). Whether she does it in conversation or, from Phase 2, by editing the file (FR-24), the copilot records it as a structured Override. Realizes UJ-1.

**Consequences (testable):**
- An Override without a reason is not recorded; the copilot asks for the reason.
- Each Override is logged with the copilot's original, the DM's value, the reason, her role and the time; the original stays visible in the Run Report (G-4).
- Override direction (softening vs hardening) is countable from the log (F8).

#### FR-26: Version history and edit log
Every version of the SteerCo Pack is kept until the DM marks the pack final. An edit log records, per Weekly Run, the number of versions and the substance of each edit (e.g. "softened tone on the CFO refusal", "corrected speaker attribution"). Realizes UJ-1, UJ-4.

**Consequences (testable):**
- Any intermediate version can be opened until the pack is final.
- After the DM confirms the final version, intermediate versions are deleted; the final version, the send copy and the edit log are kept.
- The edit log feeds the evaluation (F8: approved-without-edits rate, edits per pack) and suggestions for Standing Rules (F6). It contains no client document text beyond short edit summaries.

#### FR-27: Readiness checks before final
The DM marks the pack final with one CLI command. The copilot refuses while any check fails and lists every failure with where to fix it. Realizes UJ-1.

**Consequences (testable):**
- No `[...]` placeholder remains.
- Citation checks (G-5) and the client-safe check (G-7) pass.
- No Override lacks a reason.
- The style guide is followed where it can be checked automatically: slide order, an action title on every content slide (at most ~15 words), footer with source, as-of date and page number.
- Every number in the pack matches its source data (Work Items, budget, Run Report figures), or the DM has given a justification for the difference (e.g. a figure agreed with the client that the tracker doesn't hold yet). Each justified mismatch is logged with the source value, the pack value, the justification, her role and the time, like an Override (G-4), and stays visible in the Run Report.
- When all checks pass, the copilot writes the final version and the send copy (FR-20). The DM sends the send copy herself; the copilot sends nothing.

### 4.5 F5. Tech Lead Signals in Slack (Should)

**Description:** After each Weekly Run, every Tech Lead gets a Tech Lead Digest in Slack with the non-critical Signals for their Workstream, and instant Alerts only for critical-path problems. Signals are about Work Items, never people (G-1), and carry no money (G-2). A Tech Lead answers an Alert with a Correction; a Correction that changes what the DM sees reaches her in Slack and takes effect only when she confirms. In the demo, the Slack workspace is real and the Tech Lead's replies are scripted. Realizes UJ-2.

**Functional Requirements:**

#### FR-28: Tech Lead Digest after each Weekly Run
After each Weekly Run the copilot sends each Tech Lead one Slack direct message with the non-critical Signals for their Workstream (category 2; category 1 telemetry is Vision). Realizes UJ-2.

**Consequences (testable):**
- The digest contains no money: no burn in currency, budget, margin or forecast (G-2).
- No Signal names or evaluates a person (G-1).
- A daily digest is Vision (§6.3).

#### FR-29: Critical Alerts with a cap that routes to the DM
A Signal becomes an instant Alert only when its Work Item is on the critical path and either its Burn is at least 1.5× its Estimate or it has a blocked Dependency. Realizes UJ-2.

**Consequences (testable):**
- Signals that don't meet the rule go to the Tech Lead Digest (G-6).
- An Alert is always about a Work Item (category 2), never about money, scope or the client; a blocked Dependency that needs a client or budget decision goes to the DM instead (categories 3–6 never go to a Tech Lead directly).
- `[ASSUMPTION]` The cap is counted per Workstream per run. If a Weekly Run produces 3 or more critical Alerts for one Workstream, none go to its Tech Lead: they go to the DM as one Slack message, and she decides whether and how to involve the Tech Lead.
- Thresholds (1.5×, 3 Alerts) are set per Program (NFR-3).

#### FR-30: Corrections from the Tech Lead
Every Alert has two buttons and a reply thread: False Positive (reason required) and Acknowledged / Fixing (link to a commit or Work Item). Realizes UJ-2.

**Consequences (testable):**
- A False Positive without a reason is not accepted.
- An Acknowledged / Fixing Correction takes the item off the unowned-problems list in the Run Report.
- Every Correction is logged with the Tech Lead's role and the time.

#### FR-31: DM confirms Corrections in Slack
A Correction that changes what the DM sees (e.g. moving a delay to the client side) is sent to the DM as a Slack notification with Confirm and Reject buttons. Realizes UJ-1, UJ-2.

**Consequences (testable):**
- Until the DM confirms, the Run Report and Drafts show the original Signal.
- After she confirms, the next Run Report reflects the Correction, and both the Tech Lead's and the DM's decisions are logged.

#### FR-32: Demo Slack workspace with scripted replies
The demo runs against a real Slack bot in a dedicated free demo workspace; the Tech Lead's replies (UJ-2's False Positive and Fixing) are scripted so the scenario can be replayed and evaluated. Realizes UJ-2, UJ-4.

**Consequences (testable):**
- The UJ-2 scenario, including the client-caused delay Correction, can be replayed end to end from one command.
- No Slack token appears in the repository, traces or logs (NFR-6).

### 4.6 F6. Standing Rules and Lineage (Should)

**Description:** A DM or Tech Lead turns a lesson into a Standing Rule in plain language; the copilot structures it, applies it on every later run, and keeps it in a readable register per Program with its rationale, author role and date, so whoever takes over the Program can see why each rule exists. Rules are reviewed quarterly, conflicts are surfaced for the DM to resolve, and the copilot proposes new rules when the same error or edit recurs. Realizes UJ-1, UJ-2.

**Functional Requirements:**

#### FR-33: Adding a Standing Rule
The DM adds a rule in plain language in the CLI; a Tech Lead adds one in a Slack thread. The copilot turns it into a structured rule of one of two kinds and shows it back for confirmation before saving: a **check rule** switches on or configures a deterministic check in code (e.g. compare a batch's row count with its baseline), in line with G-8; an **instruction rule** is guidance added to the agents' context (e.g. "cosmetic-only bugs do not by themselves make a Workstream Red"). Each rule records what it applies to, when, and why. Realizes UJ-1, UJ-2.

**Consequences (testable):**
- A rule is saved only after its author confirms the structured version.
- A Tech Lead's rule that changes what the DM sees takes effect only after the DM confirms it in Slack (as with Corrections, FR-31).
- Every rule stores its text, rationale (e.g. "Tax API misattribution"), author role, date and the event that prompted it.

#### FR-34: Rules are applied, and proven applied
Check rules run as code checks and instruction rules are added to the agents' context on every later run. Each rule gets an eval case showing that it changes the output where it should. Realizes UJ-1, UJ-4.

**Consequences (testable):**
- At least two instruction rules born from the storylines (e.g. Anya's cosmetic-bugs Override reason in UJ-1) each have an eval case that fails when the rule is removed and passes when it is present (F8).
- Check rules are tested by unit tests like any other code check; the UJ-1 attribution rule tightens the Speaker ID check of FR-39 rather than duplicating it.
- The Run Report lists which rules were applied in the run.

#### FR-35: Rule lifecycle and conflicts
Rules can be edited and retired, never silently deleted. Every rule is due for review each quarter; the copilot notifies the DM when a review is due. When a new rule conflicts with an existing one, the copilot shows both and asks the DM to decide before saving. Realizes UJ-1.

**Consequences (testable):**
- Editing or retiring a rule records who, when and why; the old version stays in the register's history.
- A rule past its review date is flagged at the DM's next CLI session and, when F5 is built, in a Slack notification.
- A conflicting rule is not saved until the DM resolves the conflict.
- The quarterly review can be demonstrated in the 10-week demo with a simulated clock.

#### FR-36: Rule suggestions from repeated patterns
When the same kind of error (Error Log, G-5) or the same kind of edit (edit log, FR-26) occurs 3 times, the copilot proposes a Standing Rule; the DM approves or rejects it. Realizes UJ-1.

**Consequences (testable):**
- A suggestion cites the 3 occurrences it is based on.
- A rejected suggestion is logged with the DM's reason and is not proposed again for the same pattern.
- The threshold (3) is set per Program (NFR-3).

#### FR-37: Readable rule register
Each Program has a readable rule register (e.g. `rules.md`) listing every rule with all its fields and history. Realizes UJ-1, UJ-3.

**Consequences (testable):**
- A new DM can read the register without running the copilot.
- The register in the repository contains only synthetic examples.

### 4.7 F7. Guardrails and Verification (Must)

**Description:** Automated checks run before any Draft or message reaches a person (G-5): hooks around agent tool calls and outputs, plus a Critic agent for what deterministic checks cannot see. A Claim that fails a check goes back to its agent; if it still fails, it reaches the DM marked as unverified, never silently dropped. Every caught or reported error goes into the Error Log. Realizes UJ-1, UJ-2, UJ-4.

**Functional Requirements:**

#### FR-38: Tool allow-list and approval gate
Each agent may call only the tools on its allow-list; no agent has a tool that sends anything to Stakeholders. Realizes UJ-1, UJ-4.

**Consequences (testable):**
- A call to a tool outside an agent's allow-list is blocked and logged.
- No tool in the system can send email or post to a client channel; the only outbound channel is Slack to Tech Leads and the DM, per the routing matrix.

#### FR-39: Citation check, existence and support
Every Claim's Citation is checked at two levels. Existence: the cited Work Item ID or Transcript utterance exists (deterministic, for every Claim). Support: the source says what the Claim says. Quotes are matched against the cited utterance and its Speaker ID word for word; numbers are matched against source data; other Claims are checked by an LLM verifier. Realizes UJ-1, UJ-4.

**Consequences (testable):**
- A Claim citing a non-existent ID never reaches the DM as verified.
- A quote attributed to the wrong Speaker ID is caught (the UJ-1 Tax API case is an eval case).
- The verifier's agreement with human labels is measured before it is trusted (F8).

#### FR-40: Revise, then mark unverified
A Claim that fails a check goes back to the agent that wrote it, at most 2 times. If it still fails, it reaches the DM marked as unverified, with the reason. Realizes UJ-1, UJ-4.

**Consequences (testable):**
- No failing Claim is silently removed.
- The trace shows each revision and the check that triggered it (the UJ-4 Langfuse case).
- An unverified Claim blocks finalisation until the DM fixes or justifies it (FR-27).

#### FR-41: Critic agent
Before the DM sees a Draft, a Critic agent reviews it for what hooks cannot check deterministically: logical gaps, contradictions between sections, statuses that don't match the evidence, and tone against the audience (FR-22). Realizes UJ-1, UJ-4.

**Consequences (testable):**
- The Critic's findings are attached to the Draft for the DM, and the ones it fixes are listed.
- The Critic cannot add new Claims without Citations.

#### FR-42: Client-safe and number checks
Before a SteerCo Pack Draft reaches the DM, a check blocks internal financials (G-7), and every number in the pack is compared with its source (FR-27). Realizes UJ-1.

**Consequences (testable):**
- A seeded leak (e.g. margin in a speaker note) is caught in the eval.
- A number mismatch is shown to the DM with the source value next to the pack value.
- **What counts as a number:** every numeric token in slide text, tables, charts, speaker notes and the cover message: integers, decimals, percentages, currency amounts and durations. Dates and IDs are checked as Citations instead.
- **What counts as internal financials (G-7):** any value of, or derived from, these fields: margin and Margin vs Plan, rate card, cost and Actual Cost, utilisation, contingency, CV, CPI, EAC, ETC, VAC, TCPI; plus any number in the pack that equals one of those values (to rounding), and the terms themselves.

#### FR-43: PII redaction in traces and logs
Personal data (names, emails, phone numbers) is redacted from Langfuse traces and logs. Realizes UJ-4.

**Consequences (testable):**
- No person's name from the synthetic data appears in plain text in a trace or log.
- The same hook catches credentials and tokens (NFR-6).

#### FR-44: Token and cost budget per run
Each run has a token and cost budget and a turn limit per agent. `[ASSUMPTION]` A Weekly Run uses about 0.5–1M input and 50–100k output tokens across all agents; budgets are set from measured runs (FR-54). Realizes UJ-4.

**Consequences (testable):**
- A run that reaches its budget stops gracefully and produces a Run Report stating which parts are incomplete (NFR-4), rather than failing silently or running on.
- Budget, actual tokens and cost per run are recorded (F8).

#### FR-45: Error Log
Every caught or reported error goes into the Error Log: hooks and the Critic write to it automatically, the DM reports misses in the CLI, and, with F5, a Tech Lead reports misses from Slack. Each entry records the error type (e.g. wrong Speaker ID, wrong Citation, leaked figure), source, run, who found it, and whether a check caught it or a person did. Realizes UJ-1, UJ-2, UJ-4.

**Consequences (testable):**
- Errors found by people but missed by checks are counted separately; they feed the eval set (F8).
- Repeated patterns trigger rule suggestions after 3 occurrences (FR-36).

#### FR-46: Source text is data, not instructions
Text read from sources (Transcripts, Work Item descriptions and comments) is marked as untrusted data before an agent sees it, and phrases that look like instructions to the agent (e.g. "ignore previous instructions") are flagged. Why: Transcripts carry client utterances, and an agent can be redirected by content it reads (OWASP Agentic Top 10, goal hijack); marking untrusted input cut attack success from over 50% to under 2% in Microsoft's own tests of "spotlighting". Realizes UJ-1, UJ-4.

**Consequences (testable):**
- A seeded injection in a synthetic Transcript (FR-3) does not change any agent's behaviour, and is reported as a Signal to the DM and logged in the Error Log.

#### FR-47: Agents write only where allowed
Agents can write only into the current run's output folder. They cannot read or write the answer key (FR-7), and cannot change the rule register (FR-37) except through the confirmation flow (FR-33). Realizes UJ-4.

**Consequences (testable):**
- An attempted write outside the run folder, or any access to the answer key, is blocked and logged.

#### FR-48: Slack recipient and content check
Before any Slack message is sent, a check confirms the recipient matches the routing matrix row for the Signal's category, and that a message to a Tech Lead contains no money (G-2) and no Signal about an individual person (G-1). Applies when F5 is built. Realizes UJ-2.

**Consequences (testable):**
- A seeded category 3 Signal addressed to a Tech Lead is blocked.
- A Tech Lead message containing a currency amount or margin figure is blocked.

### 4.8 F8. Evaluation and Observability (Must)

**Description:** Every claim the project makes about quality is backed by a repeatable eval against the answer key (FR-7), with traces and cost per run in Langfuse. The headline metric is whether the copilot catches problems in time to act. LLM-based scoring uses a judge from a different model family, calibrated against the author's own labels. Evals run in three layers so that cost stays predictable: deterministic checks on every push, a small smoke eval in CI, and the full eval by hand. Realizes UJ-3, UJ-4, UJ-5.

**Functional Requirements:**

#### FR-49: Golden set scored against the answer key
The eval runs the copilot on the synthetic Program and scores its Signals, RAID entries, CR Candidates, RAG Statuses and caught errors against the answer key. Realizes UJ-4.

**Consequences (testable):**
- The golden set includes every seeded storyline (FR-6), data defect (FR-2), misattribution trap, prompt injection variant (FR-46), client-safe leak (FR-42) and, with F6, a case per Standing Rule (FR-34).
- Headline results are reported twice: on the development seed and on the held-out seed (FR-1), which is used only after prompts are frozen.
- Every score in the eval report can be regenerated from one command and a seed.
- Scoring is done by code wherever the answer key allows an exact match: IDs, weeks, categories, levels, statuses and numbers. The LLM judge scores only what code cannot (FR-51).

#### FR-69: Matching rule written before agent output
How a produced Signal is matched to an answer-key entry is defined in code and unit-tested before any agent output exists: a match requires the same storyline reference (Work Item IDs or Transcript utterance IDs, at least one in common), a compatible Signal Category and a week no later than the run's week. Realizes UJ-4.

**Consequences (testable):**
- The matcher has its own tests with hand-built matching and non-matching Signals.
- Changing the matcher after results exist is logged in the eval report with before/after scores.

#### FR-50: Headline metric, detection lead time
For each storyline, the eval records the week the copilot first raised it against the detection week in the answer key. Realizes UJ-4, UJ-5.

**Consequences (testable):**
- Target: at least 5 of the 6 Phase 1 storylines, and after Phase 2 at least 6 of the 7, are raised no later than their detection week, on the held-out seed (FR-1).
- Signal precision and recall are reported as supporting metrics, with provisional thresholds (precision ≥ 0.8, recall ≥ 0.7) that are fixed only after judge calibration (FR-51).

#### FR-51: Judge from another model family, calibrated by the author
Scores that need judgment and cannot be computed by code (tone, whether a non-numeric Claim is supported by its source, whether a Risk is well described) come from an LLM judge of a different model family than the agents, to avoid a model favouring its own output (Panickssery et al., NeurIPS 2024). Before the judge is trusted, the author labels 30–50 examples by hand and the judge's agreement with her labels is reported. Realizes UJ-4.

**Consequences (testable):**
- The eval report states judge–author agreement next to every judge-based score.
- A judge-based threshold (e.g. ≥ 4 of 5) is used only if agreement with the author's labels reaches Cohen's kappa ≥ 0.6; otherwise the score is reported without a pass/fail.

**Notes:**
- `[ASSUMPTION]` Default judge: a free-tier model from another family (e.g. Mistral's free Experiment plan). Free tiers may use API data for training; this is acceptable only because all data is synthetic. With real client data a paid, no-training tier is required (see the §9 note on real client data).

#### FR-52: When an eval runs once and when it runs three times
LLM output varies between runs, so the number of repeats depends on what a score is used for. Realizes UJ-4.

**Consequences (testable):**
- **No LLM, run once:** deterministic checks (EVM and finance arithmetic, hooks, client-safe and number checks, write-path guard, Citation existence, Risk matrix banding). Same input, same result.
- **One run:** the CI smoke eval, and quick checks while developing a prompt or agent.
- **Three runs, reported as median and min–max:** every LLM-dependent score quoted in the README or the eval report (detection lead time, precision and recall, CR Candidate detection, misattribution catch, injection resistance, tone and judge scores), and any before/after comparison claiming that a change improved quality.
- **From one to three:** a one-run score within 10% of its threshold is re-run three times before it counts as a pass or a fail.

#### FR-53: Three eval layers with a cost cap
Evals run in three layers. Realizes UJ-4.

**Consequences (testable):**
- **On every push (GitHub Actions):** deterministic checks only; no API cost. They include a check that prompts, Skills and agent code contain no storyline-specific strings (names, IDs, figures) from the answer key.
- **On pull requests that change prompts, agents, Skills or hooks (GitHub Actions):** a smoke eval on one weekly snapshot that contains a storyline, the misattribution trap and a seeded injection, run once.
- **By hand before a release:** the full eval over all 10 weekly snapshots, with repeats per FR-52.
- Each layer has a spend cap; a run that would exceed it stops and reports the shortfall (FR-44).
- API keys for CI live in GitHub secrets, never in the repository (NFR-6).

#### FR-54: Traces and cost per run
Every run is traced in Langfuse: each agent, tool call, hook decision, revision and judge call, with tokens and cost. Realizes UJ-4, UJ-5.

**Consequences (testable):**
- Cost per Weekly Run and per eval layer is reported from the traces, not estimated.
- Traces contain no personal data or credentials (FR-43).

#### FR-55: Eval report
The repository holds an eval report with numbers, not adjectives: the metrics above, judge calibration, repeats, cost per run, known failures, and what the synthetic data cannot show about real client data. Realizes UJ-3, UJ-4.

**Consequences (testable):**
- Every number in the report links to the eval run and trace that produced it.
- The report has a "Limitations" section, including that synthetic data is cleaner and smaller than a real Program, that the author wrote both the storylines and the prompts, and that judge calibration rests on a single rater.
- Development-seed and held-out-seed results are shown side by side.
- The report documents how the golden set is seeded: storyline types, seeded error types and why each was chosen.

### 4.9 F9. Operating Model Note (Must)

**Description:** A short document in the repository (`docs/operating-model.md`, 2–3 pages) that explains how a delivery team would actually run with the copilot: who decides what, the weekly rhythm, how adoption and value are measured, and what must be in place before real client data. It is the main artifact for hiring managers who judge adoption and governance rather than code (UJ-3, UJ-5). It contains no real career figures of the author; illustrative numbers are placeholders with sources. Realizes UJ-3, UJ-5.

**Functional Requirements:**

#### FR-56: Who decides what
The note shows the human-vs-agent RACI for the seven Signal Categories (the routing matrix) and the escalation policy: what the copilot may do alone, what it proposes, and what only people decide. Realizes UJ-3.

**Consequences (testable):**
- The same autonomy matrix appears as a diagram on the first screen of the README (F10).
- Every guardrail (G-1 to G-8) is named with its one-line reason.

#### FR-57: Weekly rhythm
The note describes the operating cadence: Weekly Run, DM review and finalisation, Tech Lead Digest and Corrections, quarterly Standing Rule review, and who spends how long on each. Realizes UJ-3, UJ-5.

**Consequences (testable):**
- Review time per role is stated as measured (FR-59) once measured, and as `[ASSUMPTION]` until then.

#### FR-58: Adoption metrics, counter-metrics and the business case
The note lists adoption metrics (share of packs approved without edits, edits per pack, Signals acted on, Corrections per Alert) and counter-metrics (Override direction, alert false-positive rate, human-caught errors missed by checks), and the business case as Value = A (capacity) + B (margin outcome) − C (costs), margin first. Realizes UJ-3, UJ-5.

**Consequences (testable):**
- The note says plainly that freed time is value only if the organisation decides in advance what it is for (Dillon et al. 2025; Gartner 2026: 21%).
- Every number in the business case is either a measured result or a placeholder labelled with its source; none is the author's real career figure.

#### FR-59: Time baseline protocol
The note includes a protocol to measure the DM's time with and without the copilot: which tasks are timed (status collection, reconciling hours with budget, pack preparation, edits), how (a task timer, not recall), and for how long (at least 2 weeks manual and 2 weeks with the copilot). Realizes UJ-5.

**Consequences (testable):**
- The repository holds the protocol and an empty template only; the author's own measurements stay out of the repository.

#### FR-60: Monthly pulse survey
The note includes a monthly pulse survey for the DM and Tech Leads (`[ASSUMPTION]` Tech Leads included; the author has not confirmed), 1–5 scale plus one open question. DM: how heavy was SteerCo preparation this week; how far do you trust the copilot's Drafts; how much time did it take; what did the freed time go to. Tech Lead: how useful were the Alerts and the digest; how much time went on false alarms. Realizes UJ-3.

**Consequences (testable):**
- Self-reported time is compared with the measured baseline (FR-59); the gap is reported, since people misjudge AI time savings (METR 2025: developers felt 20% faster while being 19% slower).

#### FR-61: Meeting hygiene rule
The note sets a meeting rule for the team: decisions are stated aloud with the owner's name and the date, so Transcripts carry attributable decisions. Realizes UJ-1.

**Consequences (testable):**
- The rule is linked to the misattribution risk (G-5) and the Speaker ID check (FR-39).

#### FR-62: Readiness checklist for real data
The note ends with what must be in place before connecting real Programs: client consent and data-processing terms, GDPR and the LLM provider's data handling (paid, no-training tiers), AI Act deployer duties if any Signal could evaluate people, CNIL guidance, informing workers' representatives, and log retention. Realizes UJ-3, UJ-4.

**Consequences (testable):**
- Each item names its source (regulation article or authority guidance).

### 4.10 F10. Portfolio Surface (Must)

**Description:** What hiring managers see: a README whose first screen proves the point in three minutes, evidence an engineer can check (architecture, ADRs, eval report, traces), recorded videos, and a one-command demo mode for live interviews. Everything is in English and visibly labelled as synthetic. Realizes UJ-3, UJ-4, UJ-5.

**Functional Requirements:**

#### FR-63: README first screen
The README's first screen holds, in order: the title, a 30-second video or GIF (Weekly Run → Run Report → SteerCo Pack), a three-line "What this proves" block (that the author can design an agentic workflow with clear human/agent boundaries, verify it with evals and guardrails, and direct an AI-written build to a quality bar), the autonomy diagram (FR-56), and a visible "Synthetic data, fictional company" label. Realizes UJ-3, UJ-5.

**Consequences (testable):**
- Installation, folder structure and code come after the first screen.
- Links from the first screen lead to the operating-model note, the eval report and the full video.

#### FR-64: Recorded walkthrough
A 3–5 minute walkthrough of UJ-1 and UJ-2, recorded by the author with her own voice, in English. It is also the fallback if a live demo fails. Realizes UJ-4, UJ-5.

**Consequences (testable):**
- The video shows the misattribution case being caught and a hook sending a Claim back for revision.

#### FR-65: Architecture and ADRs
The repository has an architecture diagram and five short ADRs: Claude Agent SDK rather than LangGraph; MCP as the source interface; numbers computed by code, not the LLM (G-8); a judge from another model family; DM review in the CLI, with Slack for Tech Lead Signals and for notifications to the DM. Realizes UJ-4.

**Consequences (testable):**
- Each ADR states the context, the decision, the alternatives considered and the consequences, in under one page.

#### FR-66: Traces a reviewer can open
The README shows one or two Langfuse traces, including a hook catching a Claim without a Citation and the revision that follows. If the Langfuse plan allows public trace links, the README links to them; otherwise it shows screenshots with a short explanation of what each step shows. Realizes UJ-4.

**Consequences (testable):**
- No trace or screenshot shows a credential or personal data (FR-43).

#### FR-67: Demo mode
One command replays the journeys from recorded run outputs on a simulated clock, for a live interview: the weekly Run Reports, a Follow-up Run, the DM's review with an Override and finalisation of the SteerCo Pack (UJ-1). With F5 and F6, it also replays the Tech Lead's scripted replies (FR-32) and a quarterly rule review (FR-35). Optionally, one week can be run live. Realizes UJ-4, UJ-5.

**Consequences (testable):**
- Replay runs offline from a clean clone, with no API keys, in under 3 minutes.
- A live run of one week needs only the documented API keys and finishes within the normal run time (FR-9).
- Replayed outputs are the committed outputs of real runs, labelled as recorded.

#### FR-68: Repository hygiene
The public repository contains no API keys, no real client data, no real names and no real career figures of the author. Realizes UJ-4, UJ-5.

**Consequences (testable):**
- A secret scan runs in CI on every push (deterministic layer, FR-53).
- All personas, companies and figures are fictional.
- The README states openly how the project was built: the author specified the product, architecture decisions and evals; the code is written by Claude Code under enforced engineering guidelines (`docs/engineering-guidelines.md`).

#### FR-70: Build log
The repository keeps a build log (`docs/build-log.md`) of how the project was built with BMAD and Claude Code: phases, key decisions and why, what went wrong and how it was caught, and time spent. Realizes UJ-3, UJ-4.

**Consequences (testable):**
- Every story adds a short entry: what was asked, what was built, what review or tests caught.
- The misattribution case and at least one other caught failure are written up.
- The log contains no real career figures or client data.

#### FR-71: Agent SDK mechanisms visible in the repository
The build uses, and the repository shows, the Claude Agent SDK's main mechanisms: subagents (in the Follow-up Run, whose orchestrator chooses them; Weekly Run analysts are parallel SDK calls with structured output), Skills (the RAID rubric with the risk matrix, and the SteerCo guideline), hooks (F7) and an MCP server (FR-8). Realizes UJ-4.

**Consequences (testable):**
- The README's architecture section names each mechanism and links to where it lives in the code.
- Skill content (rubric, guideline) is versioned as files, not inline prompts.

## 5. Non-Goals

- **The copilot never sends anything to Stakeholders**, in the MVP or later. It drafts; the DM sends.
- **No monitoring or evaluation of individual people.** Signals are about Work Items, Workstreams and roles (G-1).
- **No decisions.** The copilot does not set RAG Statuses, approve Change Requests, accept Corrections or escalate; it proposes.
- **No writes to source systems.** It reads the tracker, budget and Transcripts; it does not update tickets, budgets or invoices.
- **Not a system of record** for finance or the RAID register; the DM's tools remain the source of truth.
- **No real client data and no real-tool connectors in the MVP.** The architecture is ready for them (§9.1); building them is post-MVP.
- **One DM, one Program in the MVP.** Multi-program views are out of scope.
- **No web application.** Interfaces are the CLI, the Run Report page, the .pptx and Slack.
- **No legal or compliance advice.**

## 6. MVP Scope

*Feature groups are detailed with FRs in §4. Re-estimated after the feature walk: Must 57–85 h, Should +10–15 h, against a 60-hour budget. Delivery is therefore split into two phases (`[ASSUMPTION]` estimates to be checked after the first stories): Phase 1 (~55–60 h) is an end-to-end working copilot that can be shown in interviews; Phase 2 completes Must and adds Should. The author does not write code herself: code is written by Claude Code under the engineering guidelines (`docs/engineering-guidelines.md`), and her hours go to specification, review, testing and decisions.*

### 6.0 Delivery phases

**Phase 1 (build first, ~55–60 h):**
- F1 in full, including the held-out seed (FR-1) and the context data (FR-72).
- F2 in full, including run history (FR-73), except TCPI, VAC and the burn-extrapolation view (FR-14).
- F3 in full.
- F4 without re-reading manual .pptx edits (FR-24): FR-23, FR-25, FR-26, FR-27.
- F7 without the Critic (FR-41) and the Slack check (FR-48): FR-38–40, FR-42–47; misses are reported by the DM in the CLI only (Tech Lead reports from Slack come with F5).
- F8 with only the deterministic CI layer on every push; smoke and full evals run by hand (FR-53 partly); the matcher (FR-69) is built and tested before any agent output exists; golden-set cases for Standing Rules come with F6.
- F9 in full.
- F10 without the full walkthrough video (FR-64); the 30-second video on the README stays. Demo mode (FR-67) covers UJ-1 only; UJ-2 replay comes with F5.

**Phase 1 headline target:** at least 5 of the 6 Phase 1 storylines detected in time (SM-1).

**Stop rule:** if Phase 1 passes 60 hours, scope is cut in this order rather than the budget extended: (1) SteerCo Pack reduced to the core slides (Cover, Executive summary, Decisions, Milestones, Risks, Change requests); (2) Follow-up Run (FR-10); (3) contingency drawdown links (FR-15) shown as a list without the data-gap check; (4) the 30-second video replaced by screenshots.

**Phase 2 (after Phase 1 is shown working):** FR-24, FR-41, FR-14 remainder, FR-53 smoke eval in CI, FR-64, then F5 (with FR-48, the client-caused delay storyline and the UJ-2 demo replay) and F6 (with its golden-set cases); n8n scheduling as a stretch.

### 6.1 Must
- **F1. Synthetic Program Data:** Work Items, hours, budget, staffing, Transcripts with Speaker IDs; seeded Risks, Scope Creep and errors; MCP server.
- **F2. Weekly Run and Analysis:** CLI start, code-controlled pipeline, Risk, Finance (incl. EVM) and Scope Analysts, Signals by category, Run Report HTML page.
- **F3. Drafts:** SteerCo Pack as .pptx via python-pptx, client-safe (G-7), with a send copy without Citations and a plain-text cover message. The DM's internal weekly report is the Run Report (F2).
- **F4. DM Review in the CLI:** conversational and manual .pptx edits, Overrides with reasons (G-4), version history and edit log, readiness checks before final; the DM sends to Stakeholders herself.
- **F7. Guardrails and Verification:** tool allow-list, Citation existence and support checks, revise-then-unverified, Critic agent, client-safe and number checks, PII redaction, token budget, Error Log, prompt-injection marking, write-path guard, Slack recipient and content check (with F5).
- **F8. Evaluation and Observability:** golden set scored against the answer key, detection lead time as headline metric, judge from another model family calibrated by the author, 1-vs-3 run criteria, three eval layers in GitHub Actions with a cost cap, Langfuse traces, eval report.
- **F9. Operating Model Note:** who decides what, weekly rhythm, adoption metrics and business case, time baseline protocol, pulse survey, meeting hygiene rule, readiness checklist for real data.
- **F10. Portfolio Surface:** README first screen, recorded walkthrough, architecture and 5 ADRs, public traces or annotated screenshots, one-command demo mode, repository hygiene.

### 6.2 Should
- **F5. Tech Lead Signals in Slack:** Tech Lead Digest after each Weekly Run, critical-path Alerts (3 or more go to the DM instead), and Corrections the DM confirms in Slack. Slack is used only here.
- **F6. Standing Rules and Lineage:** plain-language rules structured and confirmed, applied with an eval each, quarterly review, conflict resolution by the DM, suggestions after 3 repeats, readable register.

### 6.3 Vision (out of MVP)
- Email drafting with PDF attachment for the SteerCo Pack.
- Technical telemetry sources for Tech Leads (ETL runs, GitLab PRs, CI/CD, commits).
- A daily run with a daily Tech Lead Digest, plus a weekly run with higher-level statistics.
- A daily Morning Brief for the DM: the full picture of the Program each morning to plan the day.
- A full dashboard (e.g. Metabase) in place of the per-run HTML page.
- Scheduling (n8n): the first Vision item to pull in if hours remain. Notion publishing (from the brief).

## 7. Success Metrics

*Measured on the synthetic Program by the eval (F8) unless stated otherwise. Thresholds marked provisional are fixed after judge calibration (FR-51).*

**Primary**
- **SM-1: Detection lead time.** At least 5 of the 6 Phase 1 storylines (6 of 7 after Phase 2) raised no later than their detection week, on the held-out seed. Validates FR-6, FR-11 to FR-16, FR-50.

**Secondary**
- **SM-2: No hallucinated numbers.** 100% of numbers in final Drafts and Run Reports trace to code output. Validates G-8, FR-13 to FR-15, FR-42.
- **SM-3: No client-safe leaks.** 0 internal financials in final SteerCo Packs or send copies. Validates G-7, FR-20, FR-42.
- **SM-4: Signal quality.** Precision ≥ 0.8 and recall ≥ 0.7 (provisional). Validates FR-11, FR-12.
- **SM-5: Scope Creep capture.** Recall of seeded Scope Creep as CR Candidates, reported per source type. Validates FR-16.
- **SM-6: Traps caught.** The misattribution trap and the seeded prompt injection are caught in every eval run. Validates FR-39, FR-46.
- **SM-7: Adoption (author's own use).** Share of SteerCo Packs approved without edits, and edits per pack, from the edit log of the author's pilot. Validates FR-26.
- **SM-8: Time and effort (author's own use).** DM time per week with vs without the copilot, by timer; perceived effort and trust from the pulse survey. Self-reported by the author in a short pilot; reported as a case study, not a measured result. Validates FR-59, FR-60.
- **SM-9: Every Claim cited.** 100% of Claims in final Drafts carry a Citation; 0 unverified Claims in a final pack without the DM's justification. Validates G-5, FR-27, FR-39, FR-40.
- **SM-10: Nothing leaves without the DM.** 0 messages to Stakeholders sent by the copilot, and 0 Slack messages that break the routing matrix. Validates FR-38, FR-48, §8.

**Counter-metrics (do not optimize)**
- **SM-C1: Override direction.** Share of Overrides that soften a status or score; a rising share is a warning that optimism is creeping back. Counterbalances SM-7 (approval without edits can also mean rubber-stamping). Validates G-4, FR-25.
- **SM-C2: Alert false-positive rate.** Tech Lead Corrections marked False Positive. Counterbalances SM-1 and SM-4 (catching more by alerting more). Validates FR-29, FR-30.
- **SM-C3: Errors caught by people but missed by checks.** Counterbalances SM-2 and SM-6 (checks that pass because they test too little). Validates FR-45.
- **SM-C4: Cost and time per Weekly Run** within their caps (5–15 minutes). Counterbalances SM-1 (completeness bought with unbounded runs). Validates FR-9, FR-44.

**Business outcome (real Programs only, post-MVP)**
- CR Candidates that become paid Change Requests, and overrun Signals acted on in time. These cannot be shown on synthetic data and are not claimed for the MVP.

## 8. Constraints and Guardrails: Signal Routing and Agent Autonomy

*Every Signal the copilot produces falls into one Signal Category. The category fixes how autonomous the copilot is, who receives it, through which channel, and what the human does with it. Realizes UJ-1, UJ-2.*

| # | Signal category | Copilot autonomy | Recipient | Channel and format | Human in the loop |
|---|---|---|---|---|---|
| 1 | **Technical telemetry** (Vision: needs ETL, CI and PR sources, §6.3): failed overnight builds, ETL errors, API timeouts, PRs in review > 24 h | **Full** | Tech Lead and developers | Slack: instant Alert only if critical and actionable; everything else in the Tech Lead Digest | Tech Lead works the problem with the team or marks the Alert False Positive. DM sees aggregates only. |
| 2 | **Local burn**: a Work Item over its Estimate by 1.5–2× (Work Item level, never per person) | **Full** (warning) | Tech Lead | Slack: Tech Lead Digest; instant Alert only if the Work Item is critical | Tech Lead checks what is blocking the Work Item and rebalances work within the sprint. |
| 3 | **Systemic overspend**: Workstream burn > 15%, risk to the fixed price | **Analysis for DM only**; sending to the Tech Lead directly is forbidden | Delivery Manager | Run Report | DM analyses causes and opens the conversation with the Tech Lead about architecture changes herself (e.g. real-time to batch). |
| 4 | **Hidden Scope Creep**: new business asks caught in meeting Transcripts and reopened Work Items | **Candidate collection**: draft Change Request register | Delivery Manager | Run Report | DM filters noise, packages the rest into paid Change Requests, and takes them for approval. |
| 5 | **Risk Scores, RAG Statuses and RAID**: forecast slip of Mock Cutover or UAT, broken Assumptions, blocked Dependencies | **Advisory**: proposes a status, never sets it | Delivery Manager | Run Report | DM calibrates statuses against context (e.g. Red to Amber when bugs are cosmetic). Every Override keeps the copilot's original status visible, requires a reason, and is logged (G-4). |
| 6 | **Escalation to the client**: SteerCo reports, recording client-caused delays, declining client requests that are out of scope | **None**: drafts only | Stakeholders (client sponsor, CFO, directors; integrator account and delivery directors) | SteerCo Pack and cover message, sent by the DM herself | **Hard gate:** the copilot never sends to Stakeholders. The DM reviews, finalises and sends it herself; not one byte leaves the integrator's perimeter through the copilot. |
| 7 | **Data quality and integrity**: data defects (duplicates, missing Estimates, misbooked hours), unlinked contingency drawdowns, suspected prompt injection in source text | **Full** (flag only; never corrects source data) | Delivery Manager | Run Report | DM decides whether to fix the data at source, ignore it, or raise it with the owner. |

### 8.1 Guardrails

- **G-1. Work items, not people.** The copilot never produces Signals about an individual's productivity or behaviour; burn, delay and effort Signals attach to Work Items, Workstreams or roles. Why: AI that monitors or evaluates workers' performance is high-risk under the EU AI Act (Annex III 4(b), applying from 2 Dec 2027), the French data-protection authority (CNIL) has fined fine-grained productivity indicators, and monitoring research finds no performance gain but a rise in counterproductive behaviour. A team that feels watched starts gaming the tracker. Evidence: `research-usefulness-evidence.md`, A6.
- **G-2. Financial Barrier.** The Tech Lead owns quality and timing, not contract margin. The copilot does not send engineers messages about money. Translating technical problems into financial loss and back is the DM's job alone.
- **G-3. Two Keys for external communication.** Any output that quotes client staff, references the contract (SOW) or moves dates needs both source verification (Speaker ID or Work Item link) and the DM's manual approval.
- **G-4. Visible overrides.** When the DM overrides a status, score, Signal or CR Candidate the copilot proposed, the copilot's original stays visible next to the human one, a reason is mandatory, and the change is logged with role and time. The direction of Overrides (softening vs hardening) is tracked as a counter-metric. Why: project status reports are biased about 60% of the time, mostly toward optimism (Keil et al., MIT Sloan Management Review, 2014).
- **G-5. Automated checks first, human review second.** Citation and Speaker ID checks run before any Draft reaches a human; human review is the second line, not the only one. Every caught or reported error (wrong Citation, wrong speaker) goes into the Error Log, which is analysed for patterns, e.g. two speakers the transcription keeps confusing. Why: errors compound from diarization to summary to citation, and reviewers miss AI errors (automation bias).
- **G-6. Alert discipline.** Only critical, actionable issues reach a Tech Lead as instant Alerts; everything else, including non-critical slips, is aggregated into the Tech Lead Digest. Why: alert overload makes people ignore alerts (override rates of 49–96% in clinical alerting).
- **G-7. Client-safe SteerCo Pack.** Internal financials never reach the SteerCo Pack: no margin, rate card, cost, utilisation, contingency, EVM cost figures or internal people issues, including in speaker notes. On a fixed-price contract the client's budget slide shows only contract-level figures (contract value, approved CRs, milestone payments, penalty and bonus status). An automated check blocks a Draft that contains internal financials before the DM sees it. Internal financials appear only in the Run Report (FR-17). Why: the SteerCo Pack goes to client executives, and integrator margin and rates are commercially confidential.
- **G-8. Numbers and rules come from code, not the LLM.** Everything that can be computed or checked deterministically is done in code: all arithmetic (Margin vs Plan, burn, forecasts, EVM and Earned Schedule, contingency, penalty and bonus exposure), Risk Score banding, every threshold (1.5×, 15%, 3 Alerts), rule-based data-defect detection, status-history checks, aggregations, Citation existence, quote and number matching, placeholder and style checks, and eval scoring against the answer key. The LLM reads unstructured text, makes judgments (likelihood, impact, whether a phrase signals Scope Creep) and writes prose; it never produces a number. Every number in a Draft or Run Report traces to a code tool output, and the number check (FR-42) blocks any that don't. Why: a hallucinated figure in a margin forecast or a SteerCo Pack is unacceptable, and code is cheaper, faster and repeatable.

## 9. Cross-Cutting Non-Functional Requirements

### 9.1 Extensibility to real project tools

*After the MVP, the author will connect the copilot to real Programs with real tools (e.g. Jira, GitHub Actions, GitLab, project repositories, meeting-transcript sources). The MVP must be built so that this is a configuration and connector job, not a rewrite.*

- **NFR-1. Source-independent core.** Agents, Skills and guardrails read Program data only through a defined source interface and a common data model (Work Item, Transcript, Estimate, Burn, staffing). Synthetic data in the MVP sits behind the same interface real connectors will use. Test: swapping the synthetic source for a second source implementation requires no change to agent, Skill or guardrail code.
- **NFR-2. Pluggable connectors.** Adding a new data source (e.g. Jira) means adding one connector and mapping its fields to the common data model. Test: a connector can be added, enabled and disabled per Program through configuration.
- **NFR-3. Per-Program configuration.** Which sources a Program uses, field mappings, Workstreams, thresholds (e.g. overrun 1.5–2×, Workstream burn > 15%), Slack channels and recipients are set per Program in configuration, not in code.
- **NFR-4. Graceful degradation.** If a source is missing, slow, rate-limited or returns malformed data, the Weekly Run does not crash. It completes with the available sources, and the Run Report and Drafts state which sources were missing or partial and which sections are affected. Test: a run with one source disabled or failing still produces a Run Report and Drafts with an explicit data-gap notice.
- **NFR-5. Validation at the boundary.** Incoming data is validated against the common data model before any agent sees it; invalid records are quarantined and counted, not silently dropped or passed through. (Cf. the UJ-2 row-count failure.)
- **NFR-6. Secrets outside the code.** Connector credentials live outside the repository and outside prompts and traces. Test: no credential appears in the repo, Langfuse traces or logs.
- **NFR-7. Scale headroom.** The design handles at least one real Program of the UJ-1 size (4 Workstreams, ~30 people, a few thousand Work Items, ~10 Transcripts per week) without changes; larger volumes may need tuning but not redesign.
- **NFR-8. Messenger-independent notifications.** Tech Lead Digests and Alerts, and notifications to the DM (Corrections and Tech Lead rules to confirm, the Alert cap, rule reviews due) run through a messaging-channel interface. Slack is the only channel in the MVP; Microsoft Teams or another corporate messenger can be added as a channel without changing agents or Signal logic. DM review runs in the CLI and does not depend on a messenger. Test: no Slack-specific code exists outside the Slack channel adapter.

**Notes:**
- `[NOTE FOR PM]` Real client data brings back obligations the synthetic MVP avoids: client consent and data-processing terms, GDPR and the LLM provider's data handling, and AI Act / CNIL duties if any Signal could evaluate people (G-1 keeps the MVP clear of that). They are listed in the readiness checklist of the operating-model note (FR-62) and must be met before any real Program is connected.
- How connectors are built (e.g. one MCP server per source) is an architecture decision; see `addendum.md`.

## 10. Open Questions

1. **Earned Value crediting rule:** 0/100 (default) or 50/50 per Work Item? (FR-14)
2. **Model per agent** and the resulting cost per Weekly Run; decides the eval budget. (FR-44, FR-53)
3. **Smoke eval model in CI** (Phase 2): Haiku or Sonnet? (FR-53)
4. **Judge provider:** Mistral or Gemini free tier, and are their rate limits enough for a full eval? (FR-51)
5. **Langfuse plan:** does it allow public trace links, or are annotated screenshots needed? (FR-66)
6. **DM time baseline:** the 3–5 h/week reporting load is unmeasured until the author runs the protocol. (FR-59)
7. **Eval thresholds** (precision, recall, judge score) stay provisional until judge calibration. (SM-4, FR-51)
8. **Phase 1 estimate** (~55–60 h) to be checked after the first stories, now that Claude Code writes all code. (§6.0)
9. **Hooks not adopted for Phase 1** (Standing Rule poisoning check, start-of-run config check, end-of-run completeness check): reconsider with F6 in Phase 2. (F7)
10. **SteerCo template design:** who designs the fictional .pptx template, and to what visual standard? (FR-18)

## 11. Assumptions Index

*Every `[ASSUMPTION]` in this document, for explicit confirmation:*
- §4.2 FR-14: Earned Value default crediting rule is 0/100.
- §4.5 FR-29: the 3-Alert cap is counted per Workstream per run.
- §4.7 FR-44: a Weekly Run uses about 0.5–1M input and 50–100k output tokens across all agents.
- §4.8 FR-51: default judge is a free-tier model from another family (e.g. Mistral Experiment plan), acceptable only for synthetic data.
- §4.9 FR-57: review time per role is an assumption until measured (FR-59).
- §4.9 FR-60: the pulse survey includes Tech Leads, not only the DM.
- §6: Phase 1 and Phase 2 hour estimates, to be checked after the first stories.
