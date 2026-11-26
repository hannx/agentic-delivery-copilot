---
id: SPEC-agentic-delivery-copilot
companions:
  - ../../planning-artifacts/prds/prd-agentic-delivery-copilot-2026-11-24/prd.md
  - ../../planning-artifacts/prds/prd-agentic-delivery-copilot-2026-11-24/addendum.md
  - ../../planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md
  - ../../../docs/architecture/diagrams.md
  - ../../../docs/engineering-guidelines.md
sources: []
---

> **Canonical contract.** This SPEC and the files in `companions:` are the complete, preservation-validated contract for what to build, test, and validate. Source documents listed in frontmatter are for traceability — consult them only if you need narrative rationale or prose color this contract intentionally omits.

# Agentic Delivery Copilot (MVP)

## Why

**Pain + vision.** On large fixed-price ERP programs, delivery margin leaks quietly: scope creep never becomes a paid Change Request, overruns are noticed too late to recover, and status reports stay green too long. Meanwhile a Delivery Manager (DM) and Tech Leads spend much of each week on repetitive, error-prone status assembly. The copilot reads a Program's Work Items, finance, staffing and meeting Transcripts each week, surfaces Signals early enough to act on, and drafts the DM's SteerCo Pack, with people making every decision. It is also the author's public portfolio piece: proof she can put AI into a team's real workflow with governance, evals and a business case (hiring-manager journeys UJ-3 to UJ-5).

## Capabilities

FR numbers, journeys and glossary terms refer to the PRD companion; AD numbers refer to the architecture spine. Phase 1 is the build target; Phase 2 items are named so they are not built early.

- **CAP-1** Synthetic Program data (F1: FR-1–8, FR-72) — Phase 1
  - **intent:** The author can generate a reproducible 10-week ERP Program (Work Items with defects, finance, staffing, Transcripts with Speaker IDs, context data, seeded storylines) plus an answer key, from a seed, and the copilot can only read it.
  - **success:** The same seed yields byte-identical structured data; the held-out seed yields the same storyline types with different names, numbers and weeks; no agent tool can reach the answer key or write source data.

- **CAP-2** Weekly Run and analysis (F2: FR-9–17, FR-73) — Phase 1, except TCPI, VAC and burn extrapolation (FR-14)
  - **intent:** The DM starts one CLI command and gets categorised, cited Signals on risk, finance (margin, EVM, contingency) and scope, a Run Report page, continuity with earlier weeks, and can ask Follow-up questions against the same week (FR-10).
  - **success:** A UJ-1-size run finishes in 5–15 minutes; every Signal has exactly one Signal Category and at least one Citation; 100% of numbers trace to code output (SM-2); an ongoing Signal keeps its ID across weeks; Follow-up answers are cited and attached to their run.

- **CAP-3** Client-safe drafts (F3: FR-18–22) — Phase 1
  - **intent:** The copilot drafts a SteerCo Pack (.pptx on a template), a send copy without Citations and a cover message, in the tone each audience needs.
  - **success:** 0 internal financials in final packs and send copies (SM-3); in the final pack every Citation sits in speaker notes and none is visible on a slide, and the send copy has no Work Item ID, Speaker ID or quote anywhere (FR-20); every content slide has an action title, and anything missing is a bracketed placeholder, never an invented value (FR-19).

- **CAP-4** DM review in the CLI (F4: FR-23, FR-25–27) — Phase 1; FR-24 (re-reading manual .pptx edits) Phase 2
  - **intent:** The DM edits drafts conversationally, overrides proposals with reasons, and finalises only when readiness checks pass.
  - **success:** Every Override shows the copilot's original, carries a reason and is logged (G-4); each edit is a new version in an edit log; finalisation is blocked while a check fails, including a pack number that differs from source, unless the DM logs a justification (FR-27).

- **CAP-5** Tech Lead Signals in Slack (F5: FR-28–32) — Phase 2
  - **intent:** Tech Leads get a Digest after each Weekly Run and only critical, actionable Alerts, and can send Corrections the DM confirms.
  - **success:** A Digest follows every Weekly Run; a 3rd Alert in a Workstream routes to the DM instead; 0 Slack messages break the routing matrix or mention money (SM-10, G-2).

- **CAP-6** Standing Rules and lineage (F6: FR-33–37) — Phase 2
  - **intent:** The DM adds plain-language rules that the copilot structures, applies, reviews quarterly and suggests from repeated patterns.
  - **success:** Every rule has a golden-set case proving it is applied; conflicts go to the DM; the register shows author, date and rationale per rule.

- **CAP-7** Guardrails and verification (F7: FR-38–40, FR-42–47) — Phase 1; Critic (FR-41) and Slack check (FR-48) Phase 2
  - **intent:** Every model output the DM sees is checked automatically before review, and agents can do only what they are allowed to.
  - **success:** The misattribution trap and the seeded prompt injection are caught in every eval run (SM-6); a failing item is revised at most twice, then shown as unverified; every failed check writes an Error Log entry; no personal data or secrets appear in traces or logs; each run stays under its spend cap.

- **CAP-8** Evaluation and observability (F8: FR-49–55, FR-69) — Phase 1: deterministic CI layer on every push, smoke and full evals by hand
  - **intent:** The author can measure the copilot against the answer key, with a judge from another model family, and trace every run.
  - **success:** The matcher (FR-69) is unit-tested before any agent output exists; the eval report shows detection lead time on the development and held-out seeds side by side; the CI layer costs no API calls; every run's trace and cost are in Langfuse.

- **CAP-9** Operating model note (F9: FR-56–62) — Phase 1
  - **intent:** A reader learns who decides what, the weekly rhythm, adoption metrics and business case, the time-baseline protocol, the pulse survey, the meeting-hygiene rule and the readiness checklist for real data.
  - **success:** The note covers all seven topics and links each metric to an SM in the PRD.

- **CAP-10** Portfolio surface (F10: FR-63, FR-65–68, FR-70, FR-71) — Phase 1; full walkthrough video (FR-64) Phase 2
  - **intent:** A hiring manager understands the project in minutes and can run it without keys.
  - **success:** From a clean clone, one command replays UJ-1 offline from recorded runs with no API keys in under 3 minutes (FR-67); the README first screen holds the title, a 30-second video, "What this proves", the autonomy diagram and a synthetic-data label (FR-63); 5 ADRs, the build log and a CI secret scan exist; Agent SDK subagents, Skills, hooks and the MCP server are visible as files (FR-71).

## Constraints

- **Guardrails G-1 to G-8 (PRD §8.1) are binding.** Most load-bearing: Signals attach to Work Items, Workstreams or roles, never to people (G-1); no money talk to engineers (G-2); visible Overrides (G-4); client-safe SteerCo Pack (G-7); every number and rule computed by code, never by an LLM (G-8).
- **The copilot never sends anything to Stakeholders** and never writes to source data; autonomy per Signal Category follows the routing matrix (PRD §8).
- **Architecture spine AD-1 to AD-17 is binding** for how; the PRD decides what. If PRD wording and the spine ever differ, the spine wins (e.g. FR-44's "token budget" is the spend cap and turn limits of AD-9).
- **Stack:** Python 3.12, Claude Agent SDK, MCP for data access, hexagonal ports and adapters (spine Stack section).
- **Synthetic data only, public repository:** no secrets, real names, real client data or the author's real career figures in code, fixtures, traces or docs.
- **Claude Code writes all code** under `docs/engineering-guidelines.md`; a story is done only when ruff, mypy strict and pytest pass, coverage holds (domain ≥ 95%, overall ≥ 85%), and the owner has had a plain-language walkthrough.
- **Phase 1 budget ~55–60 h.** Past 60 h, cut in this order: SteerCo Pack to core slides; Follow-up Run; contingency links as a plain list; video replaced by screenshots (PRD §6.0).
- **Extensibility (NFR-1 to NFR-8):** real sources and messengers must later be a connector and configuration job, not a rewrite.

## Non-goals

- Sending anything to Stakeholders, now or later; making decisions (RAG Status, CR approval, escalation).
- Monitoring or evaluating individual people.
- Writing to source systems; being a system of record for finance or RAID.
- Real client data, real-tool connectors (Jira, GitHub, Teams), scheduling (n8n) and hosting in the MVP.
- More than one DM and one Program; a web application; legal or compliance advice.
- Vision items: email with PDF, technical telemetry (Signal Category 1), daily runs and Morning Brief, a full dashboard, Notion publishing.

## Success signal

- On the held-out seed, after prompts are frozen, the copilot raises at least 5 of the 6 Phase 1 storylines no later than their detection week (SM-1), with 0 untraceable numbers (SM-2) and 0 internal financials in the SteerCo Pack (SM-3).
- A reviewer with no API keys runs one demo command and watches UJ-1 end to end: Weekly Run, Signals, Run Report, SteerCo Pack, DM review and finalisation.

## Assumptions

- Earned Value crediting is 0/100 until the author confirms otherwise.
- The 3-Alert cap is counted per Workstream per run (Phase 2).
- A Weekly Run uses about 0.5–1M input and 50–100k output tokens.
- A free-tier judge from another family (Mistral) is acceptable because data is synthetic.
- Phase 1 (~55–60 h) and Phase 2 hour estimates hold until checked after the first stories.
- Review time per role is unmeasured until the time-baseline protocol runs (FR-59).

## Open Questions

- Earned Value crediting rule: config defaults to 0/100; the owner confirms it or switches to 50/50 before Story 2.5.
- Are Mistral free-tier rate limits enough for a 3× full eval?
- Does the Langfuse plan allow public trace links, or are annotated screenshots needed (FR-66)?
- Eval thresholds (precision, recall, judge score) stay provisional until judge calibration (FR-51).
- Phase 2: which model runs the smoke eval in CI, and are the deferred hooks (rule poisoning, start-of-run config, end-of-run completeness) adopted with F6?
