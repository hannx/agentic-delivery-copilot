# Epic 5 Context: The DM reviews, edits and finalises a client-safe SteerCo Pack

<!-- Generated from planning artifacts. Regenerate with compile-epic-context if planning docs change. -->

## Goal

After a Weekly Run, the Delivery Manager (DM) stays in charge of everything the copilot proposes. She overrides RAG Statuses, Risk Scores, Signals and CR Candidates with a mandatory reason and sees the copilot's original next to her value. The copilot drafts a client-safe SteerCo Pack (.pptx) and a cover message from effective state. She edits the pack in conversation, with every version kept, and reports misses the checks did not catch. She can finalise only when every readiness check passes, and then gets a final pack and a send copy. The copilot never sends anything. This epic delivers the human-in-the-loop and client-safety guarantees (visible Overrides, no internal financials reaching the client).

## Stories

- Story 5.1: Overrides with a mandatory reason and effective state
- Story 5.2: SteerCo Pack rendered on a fictional template
- Story 5.3: Pack writer drafts the slides by the SteerCo guideline
- Story 5.4: Cover message
- Story 5.5: Client-safe and number checks on the pack
- Story 5.6: Conversational edits with versions and an edit log
- Story 5.7: Readiness checks, speaker notes and the send copy
- Story 5.8: The DM reports misses from the CLI

## Requirements & Constraints

- **Overrides:** four kinds: RAG Status, Risk Score, Signal (false positive), CR Candidate (accept or reject). No reason means the Override is not recorded and the DM is asked for one. Each Override stores the original, the new value, the reason, the role and the time. The original stays visible in the Run Report. Override direction (softening vs hardening) must be countable from the log, because it is a counter-metric for optimism bias.
- **Carry-forward:** an Override confirmed in week N stays in effect in N+1 unless the linked Signal gains a new anchor or its Risk Score changes. It then lapses, and the Run Report says so.
- **SteerCo Pack slide order:** Cover; Agenda and decisions sought; Executive summary; Decisions required; one detail slide per decision; Milestones vs baseline; Budget and forecast; Top risks and issues; Change requests; Benefits and KPIs; Previous actions and next period; Read-back (left empty); Appendix. Drop Change requests when there are no CRs or CR Candidates. Move Actions right after the Agenda when previous actions are overdue. Only the regular variant is in scope. The file must open in PowerPoint and Keynote without repair prompts. The template is fictional, with no real branding.
- **Writing rules:** every content slide has an action title (one sentence, at most ~15 words, a number where one exists). Comparisons are against the approved baseline. Decision slides have 2–3 options on the same rows (cost, timeline, risk), a marked Draft recommendation, a deadline, the cost of delay and an approval sentence. Every risk has an owner and either an ask or "for awareness". The footer shows source and as-of date on the left and the page number on the right. Nothing is invented: a missing value becomes a bracketed placeholder (`[Owner]`, `[€__]`) listed as an open item.
- **Tone:** English. The pack is diplomatic (business impact, way forward, no blame, refusals turned into options). The Run Report stays dry.
- **Citations:** the review Draft shows Citations next to Claims. The final version moves them to speaker notes, with 1–3 presenting sentences per slide. The send copy strips Citations from the notes. No Work Item ID, Speaker ID or quote may appear on a final slide, nor anywhere in the send copy.
- **Cover message:** plain text, three bullets: position against plan, where the business must help, items needing approval. Uses the same figures and statuses as the Executive summary slide, checked by code.
- **Client-safe (internal financials):** margin and Margin vs Plan, rate card, cost and Actual Cost, utilisation, contingency, CV, CPI, EAC, ETC, VAC, TCPI. The check also catches values derived from these, any number equal to one of them to rounding (compared only within the same unit type: money or percentage) and the terms themselves. It applies everywhere, speaker notes included. On a fixed-price contract the client budget slide shows only contract-level figures. A seeded leak (margin in a speaker note) must be caught.
- **Number check:** every numeric token (integers, decimals, percentages, currency, durations) in slide text, tables, charts, notes and the cover message is compared with its source fact. A mismatch is shown with the source value next to it. Dates and IDs are checked as Citations instead.
- **Versions:** every pack version is kept and openable until final. The edit log per Weekly Run holds the version count and short edit summaries, with no client document text. Edits that add internal financials, uncited Claims or placeholders are applied only with the warning shown.
- **Finalisation:** one CLI command. It is refused while any check fails, and it lists each failure with where to fix it: placeholders, Citation, Speaker ID or client-safe failures, unverified Claims, Overrides without a reason, style rules (order, titles, footer), and unjustified number mismatches. A DM-justified number mismatch is logged like an Override and stays visible in the Run Report. Finalisation is deterministic and makes no model call.
- **Misses:** the DM reports a miss from the CLI as an Error Log entry with caught-by = person and her role. Errors found by people are counted separately in the eval report.
- **Stop rule:** if the build runs over time, the pack is cut to its core slides first (Cover, Executive summary, Decisions, Milestones, Risks, Change requests), so build those first.

## Technical Decisions

- **Effective state:** one pure domain function computes effective state from the proposal plus confirmed Overrides (and later Corrections) in time order. Every renderer (Run Report, pack, cover message) uses it and shows the original next to the effective value. Overrides target stable IDs: `signal_id`, Risk ID (= the category 5 Signal's `signal_id`), Workstream ID, and CR Candidate ID (= the category 4 Signal's `signal_id`).
- **Commands:** every CLI review action (override, edit, finalise, report-miss) is validated into one typed command handled by one application handler, so a Slack channel can reuse it later.
- **State:** SQLite per state scope behind StatePort, append-only. Overrides, edit-log entries, justifications and Error Log entries are inserted, never updated; triggers block UPDATE and DELETE. Schema changes are numbered plain-SQL migrations, with no ORM.
- **Facts:** agents write only `[[fact:<id>]]` tokens, never computed figures. One domain resolver formats values for all renderers. A fact's audience (`internal` or `client_safe`) drives the client-safe check. Charts are built from facts. Source and agent text is escaped, never templated.
- **Checks:** each check is a pure domain function returning `CheckResult`, run by the verification gate in `application` on the pack, the cover message and conversational edits. The revise loop runs at most 2 times, then the item is marked unverified. Each failure writes an Error Log entry (fixed error-type enum, e.g. `internal_financial_leak`, `number_mismatch`; run ID, source refs, found-by, caught-by check vs person).
- **Agents and models:** the Pack writer and the conversational editor run on `claude-opus-5-5`, configured per role and reached only through LLMPort. Each returns a Pydantic-validated structured pack model or structured change. The SteerCo guideline is a Skill file, and the prompts are files under `agents/`, with no storyline strings in them. Spend caps apply.
- **Rendering:** python-pptx 1.0.x behind the ArtifactPort pptx adapter. Jinja2 with autoescape renders the Run Report.
- **Run folder:** `runs/<program>/<run_id>/`, written only through RunStorePort. Pack versions are numbered files in `review/`. Finalisation writes an immutable `final/` (Fact Registry, Signals, Run Report, final pack, send copy, cover message, edit log, manifest with hashes) and deletes `review/`.
- **Conventions:** glossary names in code (Override, Signal, CRCandidate, Work Item). Money is `Decimal`, rounded only when rendered. Time comes from the injected Clock. TDD with ruff, mypy strict and pytest green.

## Cross-Story Dependencies

- Builds on Epic 2: the Fact Registry, StatePort and RunStorePort, the Run Report renderer, the link function, and `copilot finalise` (Story 2.9, which has no pack checks yet; this epic adds them).
- Builds on Epic 3: the verification gate and revise loop, the Error Log model, and Signal IDs for Risks and CR Candidates (Stories 3.5 and 3.7).
- 5.1 (effective state) comes before 5.2–5.4, which render from it.
- 5.2 (renderer, pack model) comes before 5.3 (Pack writer fills the model).
- 5.3 comes before 5.4 (the cover message matches the Executive summary).
- 5.5's checks are reused by 5.6 (edit warnings) and 5.7 (readiness).
- 5.7 extends 2.9's finalisation.
- The Epic 4 eval runner finalises weeks in eval mode with no Overrides and no pack checks, so pack checks must not break that path.
- Story 5.5 feeds evals 8 and 9 (leak attempts, titles and placeholders, tone judge).
- Story 5.8 feeds the eval report's human-caught count.
- The Epic 7 demo replays an Override and the pack finalisation.
