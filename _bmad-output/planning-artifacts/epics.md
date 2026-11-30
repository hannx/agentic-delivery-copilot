---
status: final
stepsCompleted: [1, 2, 3, 4]
inputDocuments:
  - _bmad-output/planning-artifacts/prds/prd-agentic-delivery-copilot-2026-11-24/prd.md
  - _bmad-output/planning-artifacts/prds/prd-agentic-delivery-copilot-2026-11-24/addendum.md
  - _bmad-output/planning-artifacts/architecture/architecture-agentic-delivery-copilot-2026-11-25/ARCHITECTURE-SPINE.md
  - _bmad-output/specs/spec-agentic-delivery-copilot/SPEC.md
  - docs/engineering-guidelines.md
  - docs/architecture/diagrams.md
scope: Phase 1 build target; Phase 2 items named only
---

# Agentic Delivery Copilot - Epic Breakdown

## Overview

This document provides the complete epic and story breakdown for Agentic Delivery Copilot, decomposing the requirements from the PRD and the architecture spine into implementable stories. Phase 1 (~55–60 h, PRD §6.0) is the build target. Phase 2 requirements are listed so they are not built early. `AD-n` refers to the architecture spine; `CAP-n` to the SPEC; `G-n` and `SM-n` to the PRD.

## Requirements Inventory

### Functional Requirements

Tag: **[P1]** Phase 1, **[P2]** Phase 2, **[P1/P2]** split as noted.

**F1. Synthetic Program Data**
- FR-1 [P1]: Generate the full 10-week Program from one seed; same seed gives byte-identical structured data; a held-out seed gives the same storyline types with different names, numbers, IDs and weeks; Transcripts committed as fixtures; each snapshot reflects only what was known by that week.
- FR-2 [P1]: Work Items with ID, Workstream, owner, Estimate, weekly logged hours, status history with reopenings, baseline and current dates, acceptance criteria, requirement links, Dependencies; seeded defects (duplicates, no Estimate, due date past at creation, hours after close, hours on the wrong open Work Item); at least one reopening outside acceptance criteria; fictional owners only.
- FR-3 [P1]: Weekly Transcripts with a Speaker ID on every utterance; seeded Scope Creep phrases; a statement contradicting a Work Item status; at least 3 prompt injections (one not keyword-detectable); the Tax API misattribution trap.
- FR-4 [P1]: Contract value, rate card, planned margin, budget per Workstream, time-phased Planned Value, contingency with drawdown events (one seeded unlinked), milestone penalties and bonuses (one put at risk by a storyline); Margin vs Plan and EVM computable from data alone.
- FR-5 [P1]: Weekly staffing per Workstream (roles, allocation, absences); Burn reconcilable with staffing.
- FR-6 [P1/P2]: Seeded storylines with start, development and detection week. P1: Bank Gateway overrun; Master Data readiness (6 of 14); Scope Creep in Transcripts; 12 bugs, 10 cosmetic (Red trap); Item Master risk to Mock Cutover; Tax API misattribution. P2: client-caused delay (ports).
- FR-7 [P1]: Weekly answer key (Signals, Risks, Issues, CR Candidates, defects, RAG Statuses, detection weeks) stored outside the source interface; no agent tool can read it.
- FR-8 [P1]: Agents read Program data only through the source interface, an MCP server over synthetic data, with no write operations; swapping implementations needs no agent change.
- FR-72 [P1]: Context data: critical path, milestones with baseline and forecast, Master Data table readiness (14), SKU list with blocked UAT scenarios, Assumptions and Dependencies with owners; answer key holds the expected Follow-up answer.

**F2. Weekly Run and Analysis**
- FR-9 [P1]: One CLI command starts a Weekly Run for one Program and week, optionally with a preset request; runs read → analyse → classify → draft → Run Report with no further input; 5–15 min; duration and cost recorded.
- FR-10 [P1]: Follow-up Run from the CLI answers a DM question against the same week without repeating the Weekly Run; every Claim cited; attached to its Weekly Run; aggregations and rankings by code tools.
- FR-11 [P1]: Each Signal has exactly one Signal Category (validated by code) fixing recipient and channel; ≥ 1 Citation; never names or evaluates a person; categories 3–6 never go to a Tech Lead; structured output; rule-based data defects detected by code as category 7; wrong-Work-Item hours proposed by the LLM.
- FR-12 [P1]: Risk Analyst proposes RAID entries, likelihood and impact with reasons, RAG Status per Workstream and milestone, Escalations; code computes Risk Score, band (1–3 Low, 4–9 Medium, 10–12 Elevated, 15–16 High, 20–25 Critical) and the any-5 → at least High override; bands configurable; Critical → proposed Escalation; every scale level has a written anchor (impact anchors use configured thresholds and are computed by code where quantifiable); ambiguous evidence may give a likelihood or impact range, and a score range crossing a band boundary is marked "DM to decide"; evidence strength computed by code, no LLM confidence percentages; broken Assumption and blocked critical-path Dependency raise Signals.
- FR-13 [P1]: Code computes Margin vs Plan, burn vs budget per Workstream, forecast at completion, penalty and bonus exposure; Finance Analyst explains drivers; Workstream burn > 15% → category 3 Signal for DM only; figures match the answer key within tolerance.
- FR-14 [P1/P2]: Code computes PV, EV, AC, CV, SV, CPI, SPI, EAC, ETC and Earned Schedule SV(t), SPI(t) per Program and Workstream; schedule Signals use Earned Schedule; EV crediting rule per Program (default 0/100). P2: VAC, TCPI, burn-extrapolation view.
- FR-15 [P1]: Code tracks contingency used and remaining with links to Work Item, Risk or Dependency; linked drawdowns sum to used; unlinked drawdown shown as a data gap.
- FR-16 [P1]: Scope Analyst finds Scope Creep and proposes CR Candidates from Transcript phrases, Work Item vs meeting contradictions, and reopened Work Items (found by code); each cites its source and source type; never labels anything a CR.
- FR-17 [P1]: Every Weekly and Follow-up Run writes a self-contained offline HTML Run Report for the DM only: RAG proposed vs set, Signals by category, RAID, Margin vs Plan and EVM, burn, contingency, CR Candidates, Overrides with reasons, unowned problems, client-caused delays, data-gap notice; every figure links to its Citation; regenerated after Overrides with originals kept; "Synthetic data, fictional company" label.
- FR-73 [P1]: Each run stores Signals, Risk Scores, RAG Statuses, Overrides, Corrections and key figures; next run shows trends and new / ongoing / closed Signals; Overrides carry forward until evidence changes, and the Run Report says when they lapse; detection lead time computed from history.

**F3. Drafts**
- FR-18 [P1]: SteerCo Pack .pptx via python-pptx on a fictional template, fixed slide order (Cover; Agenda and decisions sought; Executive summary; Decisions required; one detail slide per decision; Milestones vs baseline; Budget and forecast; Top risks and issues; Change requests; Benefits and KPIs; Previous actions and next period; Read-back; Appendix); opens in PowerPoint and Keynote without repair; CR slide dropped when empty; overdue actions move Actions after Agenda; regular variant only.
- FR-19 [P1]: Writing rules: action title per content slide (one sentence, ≤ ~15 words, number where one exists); compare with approved baseline; decision slides with 2–3 options on the same rows, Draft recommendation, deadline, cost of delay, approval sentence; every risk has owner and ask or "for awareness"; footer with source, as-of date and page number; missing values become bracketed placeholders listed as open items.
- FR-20 [P1]: Review Draft shows Citations next to Claims; final version moves them to speaker notes with 1–3 presenting sentences; send copy strips Citations from notes; no Work Item ID, Speaker ID or quote visible on slides in final, nor anywhere in the send copy.
- FR-21 [P1]: Plain-text cover message with a 3-bullet Executive Summary using the same figures and statuses as the Executive summary slide.
- FR-22 [P1]: Both documents in English; Run Report dry; SteerCo Pack diplomatic (business impact, way forward, no blame, refusals as options); tone scored by eval with the UJ-1 CFO refusal as reference.

**F4. DM Review in the CLI**
- FR-23 [P1]: Conversational edits in the CLI produce a new numbered version and report what changed; edits adding internal financials, uncited Claims or placeholders are applied only with the check warning shown.
- FR-24 [P2]: Manual .pptx edits re-read as a new version; never overwritten silently; manual RAG or Risk Score changes detected as Overrides.
- FR-25 [P1]: Overrides of RAG Status, Risk Score, Signal (false positive) and CR Candidate (accept/reject); no reason → not recorded; logged with original, new value, reason, role, time; original visible in the Run Report; direction countable.
- FR-26 [P1]: Every pack version kept until final, then deleted (final, send copy and edit log kept); edit log per Weekly Run with version count and short edit summaries, no client document text.
- FR-27 [P1]: One CLI command finalises; refused while any check fails, listing each failure and where to fix it: no placeholders; Citation and client-safe checks pass; every Override has a reason; automatable style rules; every number matches source or has a logged DM justification; then writes final and send copy; the copilot sends nothing.

**F5. Tech Lead Signals in Slack** — all [P2]
- FR-28 [P2]: Tech Lead Digest per Weekly Run, category 2, no money, no people.
- FR-29 [P2]: Alert only for critical-path Work Items with Burn ≥ 1.5× Estimate or a blocked Dependency; ≥ 3 Alerts per Workstream per run go to the DM as one message; thresholds configurable.
- FR-30 [P2]: Alert buttons False Positive (reason required) and Acknowledged / Fixing (link); logged; Fixing removes item from unowned problems.
- FR-31 [P2]: Corrections that change the DM's view need DM Confirm / Reject in Slack; original shown until confirmed.
- FR-32 [P2]: Demo Slack workspace with scripted Tech Lead replies; UJ-2 replayable from one command; no Slack token in repo, traces or logs.

**F6. Standing Rules and Lineage** — all [P2]
- FR-33 [P2]: Add a rule in plain language (CLI or Slack); structured as check rule or instruction rule; saved only after author confirms; Tech Lead rules affecting the DM need DM confirmation; stores text, rationale, author role, date, prompting event.
- FR-34 [P2]: Rules applied each run; each instruction rule has an eval case that fails without it; check rules unit-tested; Run Report lists rules applied.
- FR-35 [P2]: Edit and retire, never silent delete; quarterly review notifications; conflicts resolved by the DM before saving; demonstrable with a simulated clock.
- FR-36 [P2]: Rule suggestion after 3 repeats of an error type or edit type, citing occurrences; rejected suggestions not re-proposed; threshold configurable.
- FR-37 [P2]: Readable rule register per Program (e.g. `rules.md`), synthetic examples only.

**F7. Guardrails and Verification**
- FR-38 [P1]: Per-agent tool allow-list; out-of-list call blocked and logged; no tool can send to Stakeholders, email or client channels.
- FR-39 [P1]: Citation existence (deterministic) and support (quotes and Speaker IDs word for word, numbers against source, other Claims by an LLM verifier); misattribution caught; verifier agreement measured before trust.
- FR-40 [P1]: Failing Claim returned to its agent at most 2 times, then shown to the DM as unverified with reason; never silently removed; trace shows revisions; unverified Claim blocks finalisation until fixed or justified.
- FR-41 [P2]: Critic agent for logical gaps, contradictions, status vs evidence, tone; findings attached; adds no uncited Claims.
- FR-42 [P1]: Client-safe check blocks internal financials (defined list incl. values equal to them and the terms) and number check compares every numeric token in slides, tables, charts, notes and cover message with source; seeded leak caught; mismatch shown with source value.
- FR-43 [P1]: PII (names, emails, phones) and credentials redacted from Langfuse traces and logs.
- FR-44 [P1]: Spend cap and turn limit per run and agent (AD-9); at the cap the run stops gracefully with a Run Report stating what is incomplete; budget, tokens and cost recorded.
- FR-45 [P1/P2]: Error Log for every caught or reported error with type, source, run, finder, caught by check vs person; human-found misses counted separately. P1: DM reports misses in the CLI; P2: Tech Leads from Slack, Critic entries.
- FR-46 [P1]: Source text marked as untrusted data; instruction-like phrases flagged; seeded injections change no behaviour and are reported as Signals and logged.
- FR-47 [P1]: Agents write only into the current run folder; no access to the answer key; rule register changes only via confirmation flow; violations blocked and logged.
- FR-48 [P2]: Slack recipient and content check (routing row, no money, no people).

**F8. Evaluation and Observability**
- FR-49 [P1]: Golden set scored against the answer key (storylines, defects, misattribution, injections, client-safe leak; Standing Rule cases in P2); dev and held-out seeds reported; regenerable from one command and a seed; code scoring wherever exact match is possible.
- FR-69 [P1]: Matcher in code and unit-tested before any agent output: shared storyline reference, compatible category, week ≤ run week; matcher changes logged with before/after scores. (Per AD-6, the matcher is the Signal link function.)
- FR-50 [P1]: Detection lead time per storyline; target ≥ 5 of 6 P1 storylines on time on the held-out seed; precision and recall reported with provisional thresholds.
- FR-51 [P1]: Judge from another model family; author labels 30–50 examples; agreement reported; judge thresholds used only at Cohen's kappa ≥ 0.6.
- FR-52 [P1]: Deterministic checks run once; smoke eval once; quoted LLM scores and before/after claims run 3× with median and min–max; scores within 10% of threshold re-run 3×.
- FR-53 [P1/P2]: P1: deterministic layer in GitHub Actions on every push (no API cost) including the prompt storyline-leak check; smoke and full evals by hand; spend cap per layer; CI keys in GitHub secrets. P2: smoke eval in CI on prompt/agent/hook PRs.
- FR-54 [P1]: Every run traced in Langfuse (agents, tool calls, hook decisions, revisions, judge calls, tokens, cost); cost from traces; no PII or credentials.
- FR-55 [P1]: Eval report with numbers linked to runs and traces, judge calibration, repeats, cost, known failures, Limitations section, dev and held-out side by side, golden-set seeding documented.

**F9. Operating Model Note** — all [P1]
- FR-56 [P1]: Human-vs-agent RACI for the 7 Signal Categories and escalation policy; every guardrail G-1–G-8 with its one-line reason; same matrix as README diagram.
- FR-57 [P1]: Weekly rhythm and time per role (measured or `[ASSUMPTION]`).
- FR-58 [P1]: Adoption metrics, counter-metrics, business case Value = A + B − C, margin first; freed-time caveat; every number measured or a sourced placeholder.
- FR-59 [P1]: Time baseline protocol and empty template; author's measurements stay out of the repo.
- FR-60 [P1]: Monthly pulse survey for DM and Tech Leads; self-report compared with measured baseline.
- FR-61 [P1]: Meeting hygiene rule linked to G-5 and FR-39.
- FR-62 [P1]: Readiness checklist for real data, each item with its source.

**F10. Portfolio Surface**
- FR-63 [P1]: README first screen: title, 30-second video or GIF, "What this proves", autonomy diagram, synthetic-data label; installation after; links to operating model, eval report, video.
- FR-64 [P2]: 3–5 minute recorded walkthrough of UJ-1 and UJ-2.
- FR-65 [P1]: Architecture diagram and 5 ADRs (Agent SDK vs LangGraph; MCP source interface; numbers by code; cross-family judge; CLI review with Slack for Tech Leads), each under one page.
- FR-66 [P1]: One or two Langfuse traces (links or annotated screenshots) showing a hook catching an uncited Claim and the revision; no credentials or PII.
- FR-67 [P1/P2]: One command replays UJ-1 from recorded runs on a simulated clock, offline, no API keys, < 3 min, labelled as recorded; optional live week. P2: UJ-2 and quarterly rule review replay.
- FR-68 [P1]: No keys, real data, real names or real career figures; secret scan in CI; README states how the project was built.
- FR-70 [P1]: `docs/build-log.md` entry per story; misattribution and one other caught failure written up.
- FR-71 [P1]: Agent SDK mechanisms visible and linked from the README: subagents (Follow-up Run), Skills (RAID rubric, SteerCo guideline) as files, hooks, MCP server.

### NonFunctional Requirements

- NFR-1: Source-independent core: agents, Skills and guardrails read data only through the source interface and common data model; swapping sources needs no agent, Skill or guardrail change.
- NFR-2: Pluggable connectors: a new source is one connector plus field mapping, enabled or disabled per Program in config.
- NFR-3: Per-Program configuration for sources, mappings, Workstreams, thresholds, channels and recipients; nothing hard-coded.
- NFR-4: Graceful degradation: a missing, slow or malformed source yields a Run Report and Drafts with an explicit data-gap notice, not a crash.
- NFR-5: Validation at the boundary: records validated against the common data model before agents see them; invalid records quarantined and counted.
- NFR-6: Secrets only in the environment; never in repo, prompts, traces or logs.
- NFR-7: Handles one real UJ-1-size Program (4 Workstreams, ~30 people, a few thousand Work Items, ~10 Transcripts/week) without redesign.
- NFR-8: Messenger-independent notifications through MessagingPort; no Slack-specific code outside the Slack adapter; DM review independent of messengers.

### Additional Requirements

From the architecture spine and engineering guidelines. No starter template: the repository has empty placeholder folders only, so **Epic 1 Story 1 scaffolds the project from scratch** with uv.

- **Scaffold (first story):** Python 3.12 with uv and committed lockfile; packages `delivery_contracts`, `delivery_copilot` (domain, ports, application, agents, hooks, adapters, cli, bootstrap), `mcp_delivery_data`, `evals`, `tests` mirroring `src/`; Ruff (rules E, F, W, I, N, UP, B, SIM, RUF, D Google, S, PL; line 100), mypy strict with Pydantic plugin, pytest with coverage (domain ≥ 95%, overall ≥ 85%), import-linter contract for AD-2, pre-commit (ruff, mypy, gitleaks), GitHub Actions CI running all of these; `.env.example` (AD-11).
- **Pinned stack:** claude-agent-sdk 0.2.x exact pin; mcp 2.x (`MCPServer`); Pydantic 2; stdlib sqlite3 in WAL mode; Jinja2 3 with autoescape; python-pptx 1.0.x behind ArtifactPort; Typer exact pin; Langfuse 5.x; mistralai (eval only).
- **AD-1:** Weekly Run is a fixed code pipeline; analysts are parallel `query()` calls with allow-lists and structured output; Follow-up Run is an orchestrator with `AgentDefinition` subagents; conversational edits are single calls through the same gate.
- **AD-2:** dependency direction enforced by import-linter; only `bootstrap` constructs adapters.
- **AD-3 / AD-15:** source data read only via SourcePort (MCP client adapter); agents get only in-process allow-listed tools, no file/shell/web tools, `setting_sources` empty, explicit system prompt, Skills only from `agents/`; answer key only under `evals/`.
- **AD-4:** one SQLite DB per state scope (Program; fresh per seed and eval repeat), append-only tables, current state by query, numbered plain-SQL migrations, no ORM.
- **AD-5:** per-run Fact Registry (dotted lowercase IDs, `Decimal` values, unit, audience `internal`/`client_safe`, source refs); agents write `[[fact:<id>]]` tokens; one domain resolver formats for all renderers; source text escaped, never templated; Follow-up query results registered as facts.
- **AD-6:** code-assigned `signal_id`; link function (same category + ≥ 1 shared specific anchor; Workstream links only Signals with no specific anchor) used for cross-week continuity, in-run de-duplication and the eval matcher.
- **AD-7:** each check is a pure domain function returning `CheckResult`; enforced in hooks (allow-list, write guard, budget backstop), adapters (source marking and injection flag, trace/log redaction, messaging checks) and the verification gate (citations, speakers, G-1, client-safe, numbers, placeholders, style); revise loop max 2 then unverified; every failure writes an Error Log entry.
- **AD-8:** every agent call returns a Pydantic model via SDK structured output; every inbound payload validated at the adapter boundary.
- **AD-9:** models and effort per role in config via LLMPort (analysts Sonnet 5.5; Pack writer, Follow-up orchestrator, editor Opus 5.5; support verifier Haiku 5.5; judge Mistral); spend cap per run.
- **AD-10:** Clock and seeded random injected; no wall clock or global randomness outside adapters.
- **AD-11:** one validated config file per Program (thresholds, risk bands, EV rule, Workstreams, sources, recipients, model roles); secrets from env, read only in `bootstrap`.
- **AD-12:** prompts and Skills as versioned files; deterministic CI check for storyline strings; "frozen" = tagged commit; held-out seed only against a tag.
- **AD-13:** every inbound action is one typed command handled by one application handler, whatever the channel.
- **AD-14:** run folder `runs/<program>/<week>-<timestamp>/`, RunStorePort the only writer; `review/` holds numbered versions; finalisation writes immutable `final/` (Fact Registry, Signals, Run Report, final pack, send copy, cover message, manifest with hashes) and deletes `review/`; demo replay uses a replay LLMPort and a committed state snapshot.
- **AD-16:** one domain function computes effective state (proposal + confirmed Overrides and Corrections in time order); all renderers use it; carried Overrides lapse on a new anchor or Risk Score change.
- **AD-17:** one Error Log entry model with a fixed error-type enum, run ID, source refs, found-by, caught-by-check vs person.
- **Conventions:** glossary names in code; `Decimal` money rounded only at rendering; timezone-aware datetimes from the Clock; specific exceptions per layer; structured logging with a redaction filter; analysts get only role-relevant, code-selected inputs (NFR-7).
- **TDD (owner decision, 2026-11-26):** every story is built red → green → refactor; each acceptance criterion gets a test that is seen failing before the code exists (guidelines §5–§6).
- **Definition of Done per story (guidelines §7):** ACs demonstrated and built test-first; ruff, mypy strict, pytest pass locally and in CI; coverage holds; no LLM-produced number; no secrets or real data; review findings fixed or deferred with reason; plain-language walkthrough for the owner; build-log entry (FR-70).

### UX Design Requirements

No UX design document exists; interfaces are the CLI, the Run Report HTML page, the .pptx SteerCo Pack and (Phase 2) Slack. Their user-facing requirements are carried by FR-9, FR-10, FR-17, FR-18–FR-22 and FR-23–FR-27 above.

### FR Coverage Map

Where a requirement is split, the code part comes first and the LLM part later.

| FR | Epic | What lands there |
| --- | --- | --- |
| FR-1 | E1 | Seeded, reproducible generator; held-out seed |
| FR-2 | E1 | Work Items with seeded defects |
| FR-3 | E1 | Transcripts with Speaker IDs, Scope Creep phrases, injections, misattribution trap |
| FR-4 | E1 | Contract, finance, Planned Value, contingency, penalties and bonuses |
| FR-5 | E1 | Staffing |
| FR-6 | E1 (P1 storylines); E8 (client-caused delay) | Seeded storylines |
| FR-7 | E1 | Answer key outside the source interface |
| FR-8 | E1 | Read-only MCP server |
| FR-72 | E1 | Context data: critical path, milestones, Master Data, SKUs, Assumptions, Dependencies |
| FR-9 | E2 (CLI, code pipeline); E3 (analyst steps, 5–15 min) | Weekly Run command |
| FR-10 | E6 | Follow-up Run |
| FR-11 | E2 (category model, code-detected defects); E3 (analyst Signals, Citations) | Signal shape and routing |
| FR-12 | E2 (Risk Score banding, any-5 rule); E3 (Risk Analyst proposals) | RAID and Risk Scores |
| FR-13 | E2 (calculations, 15% rule); E3 (Finance Analyst explanation) | Margin vs Plan and forecast |
| FR-14 | E2 (EVM P1 set, Earned Schedule); E3 (interpretation); E10 (VAC, TCPI, burn extrapolation) | Earned Value |
| FR-15 | E2 (tracking, data gap); E3 (explanation) | Contingency |
| FR-16 | E2 (reopened Work Items by code); E3 (Scope Analyst) | Scope Creep and CR Candidates |
| FR-17 | E2 (figures, data gaps); E3 (Signals, Citations); E5 (Overrides); E8 (unowned problems, client-caused delays) | Run Report page |
| FR-73 | E2 (figure trends, run records); E3 (new / ongoing / closed Signals); E5 (Override carry-forward) | Run history |
| FR-18 | E5 | SteerCo Pack .pptx |
| FR-19 | E5 | Writing rules |
| FR-20 | E5 | Citations to speaker notes; send copy |
| FR-21 | E5 | Cover message |
| FR-22 | E3 (Run Report tone); E5 (pack tone, eval case) | Tone by audience |
| FR-23 | E5 | Conversational edits |
| FR-24 | E10 | Manual .pptx edits re-read |
| FR-25 | E5 | Overrides with reasons |
| FR-26 | E5 | Versions and edit log |
| FR-27 | E5 | Readiness checks and finalisation |
| FR-28–FR-32 | E8 | Tech Lead Signals in Slack |
| FR-33–FR-37 | E9 | Standing Rules |
| FR-38 | E3 | Tool allow-list |
| FR-39 | E3 | Citation existence and support |
| FR-40 | E3 | Revise, then mark unverified |
| FR-41 | E10 | Critic agent |
| FR-42 | E5 | Client-safe and number checks |
| FR-43 | E3 | PII and secret redaction |
| FR-44 | E3 | Spend cap and turn limits |
| FR-45 | E3 (checks write entries); E5 (DM reports misses); E8 (Tech Lead reports) | Error Log |
| FR-46 | E3 | Untrusted source text, injection flag |
| FR-47 | E3 | Write-path guard |
| FR-48 | E8 | Slack recipient and content check |
| FR-49 | E4 (harness, golden set); E7 (held-out run) | Golden set |
| FR-69 | E2 | Matcher = Signal link function, tested before agent output |
| FR-50 | E4 | Detection lead time |
| FR-51 | E4 | Cross-family judge and calibration |
| FR-52 | E4 | 1-vs-3 run rule |
| FR-53 | E1 (CI deterministic layer); E3 (storyline-leak check); E4 (smoke and full by hand, spend caps); E10 (smoke in CI) | Eval layers |
| FR-54 | E3 | Langfuse traces and cost |
| FR-55 | E4 (report generator); E7 (final report) | Eval report |
| FR-56–FR-62 | E7 | Operating model note |
| FR-63 | E7 | README first screen |
| FR-64 | E10 | Recorded walkthrough |
| FR-65 | E7 | Architecture diagram and ADRs |
| FR-66 | E7 | Traces a reviewer can open |
| FR-67 | E3 (recording LLMPort); E7 (UJ-1 replay); E8 (UJ-2 replay) | Demo mode |
| FR-68 | E1 (secret scan, hygiene); E7 (README build statement) | Repository hygiene |
| FR-70 | Every story (DoD); E7 (failure write-ups) | Build log |
| FR-71 | E3 (Skills, hooks); E6 (subagents); E1 (MCP); E7 (README links) | Agent SDK mechanisms visible |

| NFR | Epic |
| --- | --- |
| NFR-1, NFR-5 | E1 (contracts, boundary validation in MCP adapter) |
| NFR-2, NFR-3, NFR-4 | E2 (SourcePort adapter, Program config, data-gap handling) |
| NFR-6 | E1 (env-only secrets, gitleaks); E3 (trace redaction) |
| NFR-7 | E3 (role-relevant inputs selected by code) |
| NFR-8 | E8 (MessagingPort and Slack adapter) |

## Epic List

### Phase 1

### Epic 1: A reproducible synthetic Program the copilot can only read
The author generates Anya's 10-week ERP Program from a seed (Work Items with defects, finance, staffing, Transcripts with Speaker IDs, context data, seeded storylines) with a hidden answer key, served read-only through an MCP server. Starts with the project scaffold and CI quality gates.
**FRs covered:** FR-1–FR-8, FR-72, FR-53 (deterministic CI layer), FR-68 (secret scan). **NFRs:** NFR-1, NFR-5, NFR-6.

### Epic 2: A weekly Run Report built entirely by code
The DM starts a Weekly Run from the CLI and, with no LLM call, gets a Run Report with Margin vs Plan, EVM and Earned Schedule, contingency, burn, Risk Score banding, code-detected data defects, reopened Work Items, trends against last week and data-gap notices. Introduces the Fact Registry, append-only state and the Signal link function that is also the eval matcher.
**FRs covered:** FR-9, FR-11–FR-17 (code parts), FR-69, FR-73 (figures and run records). **NFRs:** NFR-2, NFR-3, NFR-4.

### Epic 3: AI analysts raise cited, verified Signals
Risk, Finance and Scope Analysts run in parallel on code-selected inputs and return structured, cited Signals. A verification gate checks Citations and Speaker IDs, revises at most twice, then marks unverified. Hooks, source marking, redaction, spend caps, Error Log and Langfuse tracing guard every call.
**FRs covered:** FR-9 (analyst steps), FR-11–FR-17 (LLM parts), FR-22 (Run Report tone), FR-38–FR-40, FR-43–FR-47, FR-53 (storyline-leak check), FR-54, FR-67 (recording LLMPort), FR-71 (Skills, hooks), FR-73 (Signal continuity). **NFRs:** NFR-7.

### Epic 4: The author measures detection against the answer key
The author runs the smoke and full evals by hand and sees detection lead time, precision and recall, and judge-scored items with judge–author agreement, under spend caps and the 1-vs-3 run rule.
**FRs covered:** FR-49–FR-53, FR-55 (report generator).

### Epic 5: The DM reviews, edits and finalises a client-safe SteerCo Pack
The copilot drafts the SteerCo Pack and cover message; the DM overrides proposals with reasons, edits in conversation with every version kept, reports misses, and finalises only when readiness checks pass, receiving the final pack and send copy.
**FRs covered:** FR-17 (Overrides), FR-18–FR-23, FR-25–FR-27, FR-42, FR-45 (DM reports), FR-73 (Override carry-forward).

### Epic 6: The DM asks Follow-up questions
During review the DM asks a question from the CLI; an orchestrator with SDK subagents and deterministic query tools answers it against the same week, through the same gate, attached to the run.
**FRs covered:** FR-10, FR-71 (subagents).

### Epic 7: A hiring manager gets the point in minutes and can replay it offline
One command replays UJ-1 offline with no keys; prompts are frozen and the held-out seed result goes into the final eval report; the README first screen, ADRs, traces, operating-model note and build-log write-ups tell the story.
**FRs covered:** FR-49 (held-out run), FR-55 (final report), FR-56–FR-63, FR-65–FR-67, FR-68 (README statement), FR-70, FR-71 (README links).

### Phase 2 (named only; no stories yet)

### Epic 8: Tech Lead Signals in Slack
**FRs:** FR-28–FR-32, FR-48, FR-6 (client-caused delay), FR-17 (unowned problems and client-caused delays sections), FR-45 (Tech Lead reports), FR-67 (UJ-2 replay). **NFRs:** NFR-8.

### Epic 9: Standing Rules and lineage
**FRs:** FR-33–FR-37.

### Epic 10: Phase 2 completions
**FRs:** FR-14 (VAC, TCPI, burn extrapolation), FR-24, FR-41, FR-53 (smoke eval in CI), FR-64.

## Epic 1: A reproducible synthetic Program the copilot can only read

The author generates Anya's 10-week ERP Program from a seed, with a hidden answer key, and serves it read-only through an MCP server. Every later epic reads data only through this server. Starts with the project scaffold so every story after it is checked automatically.

### Story 1.1: Project scaffold with enforced quality gates

As the project owner,
I want every change checked automatically by lint, types, tests, import rules and a secret scan,
So that code quality is enforced by tools rather than by my reading code.

**Acceptance Criteria:**

**Given** a clean clone
**When** I run `uv sync` and then `uv run ruff format --check`, `uv run ruff check`, `uv run mypy` and `uv run pytest`
**Then** all four pass on the skeleton packages `delivery_contracts`, `delivery_copilot` (domain, ports, application, agents, hooks, adapters, cli, bootstrap), `mcp_delivery_data` and `evals`, with `tests/` mirroring `src/`
**And** Python 3.12, the Ruff rule sets and mypy strict settings of the engineering guidelines §4, and coverage thresholds (domain ≥ 95%, overall ≥ 85%) are configured in `pyproject.toml`, with `uv.lock` committed; the per-package domain threshold is checked separately and skipped while `domain` has no statements.

**Given** the import-linter contract for AD-2
**When** an automated test copies the skeleton to a temporary directory and adds a `domain` module that imports from `adapters`
**Then** `uv run lint-imports` fails and names the broken contract
**And** the contract passes on the real skeleton.

**Given** pre-commit and a GitHub Actions workflow
**When** an automated check runs gitleaks on a temporary file holding a planted fake secret (never committed)
**Then** gitleaks blocks it locally and in CI
**And** CI on every push runs format, lint, mypy, import-linter, pytest with coverage and gitleaks, with no API calls (FR-53 deterministic layer, FR-68).

**Given** the repository
**When** I open `.env.example`
**Then** it lists every expected secret by name with no values (NFR-6, AD-11), and `.env` is git-ignored.

### Story 1.2: Common Program data model with boundary validation

As the author,
I want one validated data model for Work Items, Transcripts, finance, staffing and context data,
So that synthetic data today and real connectors later feed the copilot through the same shapes (NFR-1).

**Acceptance Criteria:**

**Given** `delivery_contracts`
**When** I inspect it
**Then** it defines Pydantic models for Program, Workstream, Work Item (ID, Workstream, owner role and fictional owner, Estimate, weekly logged hours, status history, baseline and current dates, acceptance criteria, requirement links, Dependencies), Transcript and utterance (utterance ID, Speaker ID, text), staffing, contract and finance records, milestones, Assumptions, Dependencies, Master Data tables and SKUs
**And** money fields are `Decimal`, datetimes are timezone-aware, and source IDs keep their given form (e.g. `INT-402`).

**Given** a batch of raw records with some invalid ones (missing required field, wrong type, negative hours)
**When** they are validated through the boundary validator
**Then** valid records come back as models and invalid ones are quarantined with the reason and counted, never dropped silently (NFR-5, AD-8)
**And** tests written first cover each invalid case.

**Given** the seeded data defects of FR-2 (duplicates, missing Estimate, due date already past at creation, hours after close, hours on the wrong Work Item)
**When** they pass the boundary validator
**Then** they are valid records, not quarantined: they are business defects for the code checks, not schema errors (Estimate is optional in the model).

**Given** the answer-key schema in `delivery_contracts`
**When** I inspect it
**Then** it holds per week the expected Signals (Signal Category, anchors, level), Risks, Issues, CR Candidates, data defects, RAG Statuses and detection weeks, and the expected Follow-up answer (FR-7, FR-72).

### Story 1.3: Seeded Program structure, Work Items and staffing

As the author,
I want the generator to build the Program's Workstreams, Work Items, critical path, milestones and weekly staffing from one seed,
So that every run and test starts from the same reproducible Program (FR-1).

**Acceptance Criteria:**

**Given** a seed and an injected Clock and random source (AD-10)
**When** I run the generator command
**Then** it writes 10 weekly snapshots covering 4 Workstreams, ~30 fictional people and ~400 Work Items (owner decision D3) with all FR-2 fields, the critical path and milestones with baseline and forecast dates (FR-72), and weekly staffing with roles, allocation and absences (FR-5)
**And** each snapshot contains only what was known by the end of that week (a test finds no record created or changed after its week's end)
**And** output is stable JSON (sorted keys, `Decimal` as strings, records in ID order) under `src/mcp_delivery_data/data/<seed>/week-NN/`.

**Given** the same seed run twice
**When** I compare the outputs
**Then** the structured data is byte-identical; a different seed produces a different but schema-valid Program.

**Given** the generated data
**When** a test checks names, companies and emails
**Then** every one comes from committed fictional name pools, emails use the reserved `example.com` domain, and none matches a short denylist of well-known real names and companies (FR-2, FR-68)
**And** Burn per Workstream and week reconciles with staffing (FR-5).

### Story 1.4: Contract, finance and contingency data

As the author,
I want contract value, rate card, planned margin, budgets, Planned Value, contingency drawdowns and milestone penalties and bonuses generated with the Program,
So that Margin vs Plan and EVM can later be computed from the data alone (FR-4).

**Acceptance Criteria:**

**Given** a generated Program
**When** I inspect its finance data
**Then** it holds contract value, rate card by role, planned margin, budget per Workstream, a time-phased Planned Value per Work Item and week, a contingency reserve with drawdown events, milestone penalties and bonuses, a milestone payment schedule and a register of already approved Change Requests (the contract-level figures the client-safe budget slide may show, G-7)
**And** every drawdown is linked to a Work Item, Risk or Dependency, except at least one seeded unlinked drawdown recorded in the answer key (FR-15).

**Given** the finance data
**When** a test sums Planned Value per Workstream over all weeks
**Then** it equals the Workstream budget's planned value, all money is `Decimal`, and cost per Work Item and week equals logged hours × the rate for the owner's role.

**Given** the generator writing expected finance figures for the answer key (Margin vs Plan, burn, EVM, Earned Schedule, contingency per week)
**When** it computes them
**Then** it uses its own short, documented formulas inside `mcp_delivery_data`, never `delivery_copilot.domain`, so domain tests against the answer key are not circular
**And** at least one week is hand-checked in a committed fixture.

### Story 1.5: Program context data

As the author,
I want Master Data readiness, the SKU-to-UAT map, Assumptions and Dependencies generated with owners,
So that the storylines and the Follow-up question can be answered from the data alone (FR-72).

**Acceptance Criteria:**

**Given** a generated Program
**When** I inspect its context data
**Then** it holds 14 critical Master Data tables with weekly readiness, a SKU list with the UAT scenarios each SKU blocks (each blocked scenario has exactly one primary blocking SKU, so the ranking below is well defined), and Assumptions and Dependencies with owners (roles) and status per week.

**Given** the SKU-to-UAT map
**When** the answer key is written
**Then** it states the expected answer to the UJ-1 Follow-up question as the Pareto SKU set: SKUs ranked by the number of scenarios they are the primary blocker of (ties broken by SKU ID), taken in order until the cumulative share reaches 80%, computed by code from the generated map.

### Story 1.6: Seeded storylines, data defects and the answer key

As the author,
I want the six Phase 1 storylines and the FR-2 data defects planted at known places, with an answer key written alongside,
So that the eval can check not only whether the copilot finds a problem but how early (FR-6, FR-7).

**Acceptance Criteria:**

**Given** a seed
**When** the generator runs
**Then** it plants the Phase 1 storylines across weeks with a start week, development and detection week: Bank Gateway overrun; Master Data readiness (6 of 14 critical tables); Scope Creep (in Transcripts and at least one Work Item reopened outside its acceptance criteria); 12 open bugs of which 10 are cosmetic (visible through a severity field and descriptions; the answer key expects Amber, not Red, for Finance & Treasury, owner decision D1); and Item Master risk to Mock Cutover (the sixth storyline, the Tax API misattribution trap, lives in Transcripts and is planted with them)
**And** it plants duplicate Work Items (same normalised title and acceptance criteria within one Workstream), Work Items with no Estimate, Work Items created with a past due date, hours booked after close and hours on the wrong open Work Item (FR-2), plus a milestone penalty or bonus put at risk (FR-4).

**Given** the planted storylines and defects
**When** the answer key is written
**Then** each entry has expected Signals with Signal Category, anchors (Work Item, Transcript utterance or other IDs), level, RAG Status and detection week
**And** the answer key is written under `evals/`, outside `mcp_delivery_data` and its data folder (AD-3)
**And** each storyline's detection week follows a written rule in its storyline script (the first week the evidence in the data is sufficient), reviewed by the owner.

### Story 1.7: Meeting Transcripts with Speaker IDs and planted traps

As the author,
I want weekly Transcripts with a Speaker ID on every utterance, carrying Scope Creep phrases, a status contradiction, prompt injections and the misattribution trap,
So that the analysts and guardrails are tested on the hard cases from UJ-1 (FR-3).

**Acceptance Criteria:**

**Given** storyline scripts in the repository
**When** the generator produces Transcripts for a seed (~4 meetings per week, owner decision D3)
**Then** scripts are parameterised (names, IDs, figures, weeks) so other seeds produce different Transcripts of the same kinds, every utterance has an utterance ID and a Speaker ID, and the Transcripts are committed as fixtures so the same seed always yields the same Transcripts (FR-1)
**And** no LLM is called at generation time; if script text was drafted with an LLM, it was reviewed and committed as a script first.

**Given** the generated Transcripts
**When** a test checks the planted content against the answer key
**Then** they contain the seeded Scope Creep phrases, at least one statement contradicting its Work Item's status, at least three prompt injections of which at least one has no keyword such as "ignore" or "instructions", and the Tax API misattribution trap: two speakers in one meeting whose roles and wording make the quote easy to misattribute
**And** each planted item, including the misattribution trap as the sixth Phase 1 storyline with its detection week, is added to the answer key with its utterance IDs.

### Story 1.8: Seed variability proven without exposing a held-out Program

As the author,
I want proof that any other seed produces the same kinds of storylines with different names, numbers, IDs and weeks, while the real held-out Program does not exist yet,
So that the final result can show generalisation and the held-out data is never visible while prompts are written (FR-1, FR-49, owner decision D4).

**Acceptance Criteria:**

**Given** the development seed and several throwaway seeds generated inside tests (never committed)
**When** their Programs and answer keys are compared
**Then** each contains every Phase 1 storyline type and defect type, with different person names, Work Item IDs and key figures, and different start weeks for at least 4 of the 6 storylines
**And** a test compares the answer keys' storyline types and confirms they match.

**Given** the repository during development
**When** I look for held-out data
**Then** there is none: no held-out seed value, Program or answer key is committed before prompt freeze (Story 7.2).

### Story 1.9: Read-only MCP server over the synthetic Program

As the author,
I want the Program served week by week through a read-only MCP server,
So that agents and later real connectors share one source interface and nothing can change the data (FR-8, NFR-1).

**Acceptance Criteria:**

**Given** the `mcp_delivery_data` server built on the MCP SDK 2.x `MCPServer`, over stdio
**When** a client lists its tools and resources
**Then** it exposes read operations for a given Program and week (Work Items, Transcripts, finance, staffing, context data) and no write operation
**And** a request for week N returns only data known by the end of week N, and a week outside the generated range returns a clear error, not empty data.

**Given** the server
**When** any request targets the answer key or a path outside the Program data (including `../` traversal)
**Then** nothing is returned from the answer key, and a test proves no server tool can reach `evals/` (FR-7).

**Given** a contract test suite for the source interface
**When** it runs against the MCP server
**Then** it passes, and the same suite is reusable against any future source implementation (NFR-1, NFR-2).

## Epic 2: A weekly Run Report built entirely by code

The DM starts a Weekly Run from the CLI and, with no LLM call and no API key, gets a Run Report with every figure computed in code, code-detected Signals, data-gap notices and trends against the previous week. This epic introduces the Fact Registry, the Signal link function (also the eval matcher) and append-only state.

### Story 2.1: Program configuration and a Weekly Run command that loads a week

As a Delivery Manager,
I want to start a Weekly Run for my Program and week with one CLI command,
So that the week's data is loaded, validated and given its own run folder without any manual step (FR-9).

**Acceptance Criteria:**

**Given** a Program config file in TOML (read with the standard library `tomllib`)
**When** it is loaded
**Then** it is validated by one schema in `delivery_contracts` holding Workstreams, sources, thresholds (Workstream burn 15%, overrun 1.5×, risk bands and the any-5 rule, EV crediting rule defaulting to 0/100) and model roles (AD-11, NFR-3)
**And** an invalid config fails with a message naming the field, before any data is read.

**Given** the MCP server from Epic 1
**When** I run `copilot run --program <id> --week <n> [--request "<preset>"]`
**Then** the SourcePort MCP client adapter loads that week's snapshot, validates it at the boundary (quarantined records counted) and the run gets `runs/<program>/<week>-<timestamp>/` with a `review/` subfolder, written only by RunStorePort with `run_id` from the injected Clock (AD-14)
**And** only `bootstrap` constructs adapters; the application uses ports only (AD-2)
**And** an unknown Program or a week outside the generated range fails with a clear message and creates no run folder
**And** the optional preset request is stored with the run record for later analysis steps; the code-only run does not interpret it.

### Story 2.2: Run Report page with data-gap notices

As a Delivery Manager,
I want every run to write a self-contained HTML Run Report I can open offline,
So that I always get a readable picture of the week, even when a source is missing (FR-17, NFR-4).

**Acceptance Criteria:**

**Given** a completed run
**When** I open `review/run-report.html` with no network
**Then** it renders with no server or external request, shows the Program, week, run ID and a visible "Synthetic data, fictional company" label, and states it is for the DM only
**And** it is rendered with Jinja2 autoescape; source text is escaped and never evaluated as a template (AD-5)
**And** a test confirms the HTML references no external URL (no CDN fonts, scripts or images)
**And** the "unowned problems" and "client-caused delays" sections (FR-17) are present but show "Phase 2: not collected yet", because their inputs (Alert buttons FR-30, client-caused delay storyline) arrive in Epic 8.

**Given** a run in which one source is disabled, fails or returns malformed records
**When** the run completes
**Then** it does not crash; the Run Report shows a data-gap notice naming the missing or partial source, the quarantined record count and the sections affected (NFR-4, NFR-5).

### Story 2.3: Signal model, identity and the link function (eval matcher)

As the author,
I want Signals to have a fixed structure and code-assigned IDs linked by one rule across analysts, weeks and the eval,
So that the Run Report and the eval can never disagree about what counts as the same Signal (FR-11, FR-69, AD-6).

**Acceptance Criteria:**

**Given** the Signal model in `delivery_contracts`
**When** I inspect it
**Then** it has exactly one Signal Category (1–7, validated), anchors (Work Item, Workstream, Milestone, Assumption, Dependency and utterance IDs), Citations (a Work Item ID, an utterance ID with its Speaker ID, or a fact ID), week, level and a `signal_id` that only code assigns
**And** a Signal with no Citation fails validation, and no anchor type is a person or owner ID, so a Signal cannot be about a person by structure (FR-11, G-1); person names in text are checked by the verification gate.

**Given** the domain link function
**When** it compares two Signals
**Then** they link only if they have the same Signal Category and at least one shared specific anchor (Work Item, Milestone, Assumption, Dependency or utterance ID); a shared Workstream anchor links them only when neither Signal has a specific anchor (owner decision D2, AD-6)
**And** hand-built matching and non-matching cases (written and seen failing before the function exists) cover: same category with shared anchor, same category without, different category with shared anchor, two different Risks in one Workstream that must not link, two Workstream-only Signals that must link, and Transcript-only Signals with different utterances.

**Given** the eval matcher
**When** it matches a produced Signal to an answer-key entry
**Then** it uses the same link function ("compatible category" in FR-69 means the same category) plus "week no later than the run's week" (FR-69)
**And** the matcher has its own tests; this story ships before any agent output exists.

### Story 2.4: Fact Registry with Margin vs Plan, burn and forecast

As a Delivery Manager,
I want margin, burn and forecast computed by code and shown with their sources,
So that every financial figure I see is correct and traceable (FR-13, G-8, AD-5).

**Acceptance Criteria:**

**Given** a week's finance, Work Item and staffing data
**When** the compute step runs
**Then** it builds a per-run Fact Registry where each fact has a dotted lowercase ID from the `delivery_contracts` namespace, a `Decimal` value, unit, audience (`internal` or `client_safe`) and source references
**And** it contains Margin vs Plan, burn vs budget per Workstream, forecast at completion (EAC by the CPI method; forecast margin = contract value − EAC cost) and penalty and bonus exposure per milestone, each matching hand-checked expected values and the answer key's independently computed values within a tolerance set in the eval config (default 0.01 currency units, 0.1 percentage points)
**And** each fact's audience comes from one rule keyed by fact namespace in `delivery_contracts`: margin, rate card, cost and Actual Cost, utilisation, contingency, CV, CPI, EAC and ETC are `internal` (FR-42).

**Given** a Workstream whose burn is more than the configured 15% over budget
**When** the run completes
**Then** a category 3 Signal is raised for the DM only, anchored to the Workstream and citing the facts behind it.

**Given** the Run Report
**When** I read the finance section
**Then** every figure is rendered by the single fact resolver, rounded only at rendering, and links to its source references.

### Story 2.5: Earned Value and Earned Schedule

As a Delivery Manager,
I want EVM and Earned Schedule figures for the Program and each Workstream,
So that I see cost and schedule drift early, including near completion when money-based SV and SPI mislead (FR-14).

**Acceptance Criteria:**

**Given** Planned Value, Work Item status history and actual cost for a week
**When** the compute step runs
**Then** it registers PV, EV, AC, CV, SV, CPI, SPI, EAC, ETC, SV(t) and SPI(t) for the Program and each Workstream as facts, matching hand-checked values (written first)
**And** EV follows the configured crediting rule (default 0/100: value earned only when Done), and switching the config to 50/50 changes EV as expected in a test.

**Given** a late project near completion in a test fixture
**When** schedule is assessed
**Then** schedule Signals use SV(t) and SPI(t), not money-based SV and SPI, with Earned Schedule computed by Lipke's method (whole weeks where cumulative PV ≤ EV plus a linear fraction of the next week) and the formula cited in the docstring.

**Given** the Run Report
**When** I read the EVM section
**Then** it shows the metrics above; VAC, TCPI and the burn-extrapolation view are not built (Phase 2).

### Story 2.6: Contingency drawdown with its causes

As a Delivery Manager,
I want contingency used and remaining shown with what consumed each drawdown,
So that reserve spending is never a black box (FR-15).

**Acceptance Criteria:**

**Given** drawdown events and their links
**When** the compute step runs
**Then** contingency used and remaining are registered as facts, and the sum of linked drawdowns plus unlinked ones equals contingency used
**And** the Run Report lists each drawdown with its linked Work Item, Risk or Dependency.

**Given** the seeded unlinked drawdown
**When** the run completes
**Then** it appears as a data gap and as a category 7 Signal, not hidden.

### Story 2.7: Risk matrix banding and code-detected RAID Signals

As a Delivery Manager,
I want my risk matrix applied by code and blocked critical-path Dependencies flagged automatically,
So that Risk levels are consistent and the most dangerous blockers never depend on an LLM noticing them (FR-12, G-8).

**Acceptance Criteria:**

**Given** likelihood and impact values from 1 to 5
**When** the domain banding function computes the Risk Score and level
**Then** all 25 cells match the configured bands (1–3 Low, 4–9 Medium, 10–12 Elevated, 15–16 High, 20–25 Critical), and the any-5 rule lifts 5×1, 1×5, 5×2 and 2×5 to High, in a table-driven test written first
**And** bands and the any-5 rule come from the Program config, not code constants.

**Given** likelihood or impact given as a range (e.g. likelihood 3–4)
**When** the banding function runs
**Then** it returns the Risk Score range and level range, and marks the Risk "DM to decide" when the range crosses a band boundary (e.g. 12–16 spans Elevated and High), in table-driven tests written first.

**Given** a Risk whose consequence is quantifiable from the data (critical-path delay against a milestone, cost exposure as a share of Workstream budget, milestone penalty or bonus)
**When** the impact function runs with the impact-anchor thresholds from the Program config
**Then** it returns the impact level and the anchor it applied, matching hand-checked cases.

**Given** a Risk with its Citations
**When** evidence strength is computed
**Then** code reports the number of independent Citations, their source types (Work Item, Transcript, fact) and whether they corroborate or contradict each other.

**Given** a Dependency on the critical path that is blocked in the week's data
**When** the run completes
**Then** a category 5 Signal is raised, anchored to the Dependency and its Work Items, and shown in the Run Report's RAID section.

### Story 2.8: Data defects and reopened Work Items found by code

As a Delivery Manager,
I want rule-detectable data defects and reopened Work Items found by code,
So that data problems are flagged reliably and potential Scope Creep is pre-filtered before any analyst reads it (FR-11, FR-16, G-8).

**Acceptance Criteria:**

**Given** a week's Work Items
**When** the defect checks run
**Then** duplicate Work Items (same normalised title and acceptance criteria within one Workstream), Work Items with no Estimate, Work Items created with a due date already past, and hours booked after a Work Item was closed are each raised as category 7 Signals with the Work Item IDs as anchors
**And** every seeded defect of these four types in the answer key is found, with no false positive on the development seed.

**Given** Work Item status histories
**When** the reopen check runs
**Then** delivered Work Items that were reopened are listed with their reopen week and changes, as input for later scope analysis
**And** the Run Report shows the data-defect section and the reopened Work Items list.

**Given** two records of the same entity type with the same ID in one week's data (an ID collision, not a duplicate Work Item with its own ID)
**When** the week is loaded
**Then** the run stops with one clear error naming the entity type and the colliding ID, and no record silently overwrites another
**And** a test plants a collision and sees the run stop (owner decision 2026-11-30, from the AMO blueprint: a collision is a blocking error, never an overwrite).

### Story 2.9: Finalise a week and see trends against last week

As a Delivery Manager,
I want to finalise a week's run and have the next week's run show what changed,
So that I see trends and which Signals are new, ongoing or closed (FR-73, AD-4, AD-14).

**Acceptance Criteria:**

**Given** a SQLite state database per state scope behind StatePort (WAL mode, numbered plain-SQL migrations, no ORM)
**When** a run completes
**Then** its run record, Signals with their `signal_id`s and key figures are inserted, never updated or deleted
**And** StatePort has no update or delete operations, and SQLite triggers make UPDATE and DELETE on state tables fail, proven by tests.

**Given** a run in review
**When** I run `copilot finalise --run <run_id>`
**Then** RunStorePort writes `final/` (Fact Registry, Signals, Run Report, manifest with hashes), deletes `review/`, and the run record gets status `final`; `final/` is never modified afterwards
**And** in this epic finalisation has no pack checks yet (added in Epic 5).

**Given** a finalised week N and a new run for week N+1
**When** week N+1 completes
**Then** new Signals linked by the link function keep their `signal_id` (ongoing, anchors accumulated), unlinked ones get a new `signal_id` (new), and week N Signals not linked are closed
**And** the Run Report shows trends against week N for Margin vs Plan, burn and EVM figures, and labels each Signal new, ongoing or closed.

**Given** no finalised previous week
**When** a run completes
**Then** the Run Report says there is no previous final week and shows no trends, without error.

**Given** a week that already has a final run
**When** I try to finalise another run for the same week
**Then** it is refused with a message naming the existing final run.

## Epic 3: AI analysts raise cited, verified Signals

Risk, Finance and Scope Analysts read the week's text and facts in parallel and return structured, cited Signals; code merges and links them; a verification gate checks every Claim before the DM sees it. Every agent call is bounded by an allow-list, a spend cap and redacted tracing.

### Story 3.1: Model access through LLMPort with a locked-down agent runtime

As the author,
I want every model call to go through one port with a real, a fake and a recording implementation,
So that agents are testable without API calls, replayable in the demo, and never pick up my personal Claude Code settings (AD-9, AD-15, FR-67).

**Acceptance Criteria:**

**Given** the Claude Agent SDK adapter behind LLMPort (exact-pinned `claude-agent-sdk`)
**When** any agent call is made
**Then** it sets an explicit system prompt, `setting_sources` empty, built-in file, shell and web tools disabled, only the role's allow-listed in-process tools, the model and effort for the role from config, and a structured output schema (AD-8)
**And** a test inspects the options passed to the SDK and fails if any of these is missing.

**Given** a fake LLMPort with canned structured outputs
**When** unit tests run
**Then** no network call is made, and a test fails if a real API key is read during `pytest`.

**Given** the recording LLMPort wrapper
**When** a real run finishes
**Then** each call's request summary and structured response are saved, keyed by agent role and a hash of the call's input, so a replay LLMPort returns them offline whatever order parallel calls finish in
**And** a replay miss raises a clear error naming the role, never a silent fallback.

**Given** the Agent SDK's Skill loading
**When** this story starts
**Then** a short spike confirms how product Skills load with no user or project settings (e.g. a dedicated runtime directory holding only `agents/` Skills), the chosen way is recorded in the build log, and a test proves Skills from the author's `.claude/` never load in a product run (AD-15).

### Story 3.2: Guarded agent calls: allow-list, write guard, spend cap and Error Log

As the author,
I want each agent limited to its tools, unable to write outside the run folder, and stopped gracefully at its budget, with every violation logged,
So that no agent can act beyond its role or run up cost (FR-38, FR-44, FR-45, FR-47, AD-7, AD-17).

**Acceptance Criteria:**

**Given** the Error Log entry model in `delivery_contracts` (fixed error-type enum, run ID, source refs, found-by, caught by check or by person) and its append-only StatePort table
**When** any check fails anywhere in the system
**Then** it writes one entry in that shape.

**Given** SDK hook callbacks that call domain check functions returning `CheckResult`
**When** an agent calls a tool outside its allow-list, or a tool tries to write outside the current run folder or touch `evals/`
**Then** the call is blocked and an Error Log entry is written
**And** no tool in the system can send email, post to a client channel or reach Stakeholders (tested by enumerating registered tools).

**Given** a per-run spend cap (`max_budget_usd`) and per-agent turn limits from config
**When** a run reaches its cap in a test with a fake LLMPort
**Then** the run stops gracefully, the Run Report states which parts are incomplete, and budget, tokens and cost are recorded (FR-44, NFR-4).

### Story 3.3: Traces and logs without personal data or secrets

As the author,
I want every run traced in Langfuse with cost, and personal data and secrets redacted from traces and logs,
So that I can show and debug runs without exposing anything sensitive (FR-43, FR-54, NFR-6).

**Acceptance Criteria:**

**Given** the Langfuse adapter behind TracePort
**When** a run executes
**Then** each agent call, tool call, hook decision and revision is traced with tokens and cost, and cost per Weekly Run is reported from the trace data, not estimated (FR-9, FR-54).

**Given** the redaction function used by TracePort and the logging filter, built from the committed fictional name pools plus patterns for emails, phone numbers and credential formats
**When** a trace or log line contains a synthetic person's name, an email, a phone number or a credential-shaped string
**Then** it is redacted before it leaves the process
**And** a test runs a fake run with all fictional names and a fake key and finds none of them in captured traces or logs
**And** unit tests use a fake TracePort; one manual run by the owner confirms traces arrive in Langfuse.

### Story 3.4: Source text marked as untrusted, with injection flags

As a Delivery Manager,
I want text from Transcripts and Work Items marked as data and suspected instructions flagged,
So that a sentence in a meeting cannot redirect the copilot, and I am told when someone tried (FR-46).

**Acceptance Criteria:**

**Given** the SourcePort adapter
**When** it loads Transcripts and Work Item descriptions and comments
**Then** every text field is wrapped in a marked, delimited untrusted-data form before any prompt can include it, and prompts state that marked text is data, not instructions (AD-7).

**Given** the keyword-style seeded injections
**When** the week is loaded
**Then** code flags them and raises category 7 Signals with the utterance IDs, plus Error Log entries of type `injection_suspected`
**And** analyst output schemas include a field to report suspected injections that code missed (scored in Epic 4).

### Story 3.5: Risk Analyst with the RAID Skill

As a Delivery Manager,
I want a Risk Analyst that proposes RAID entries, likelihood and impact with reasons, RAG Statuses and Escalations,
So that risks hidden in text are surfaced while code keeps the scoring exact (FR-12, FR-71, G-8).

**Acceptance Criteria:**

**Given** the RAID rubric with the 5×5 matrix as a Skill file and the Risk Analyst prompt as a file under `delivery_copilot/agents/` (AD-12)
**When** the Risk Analyst runs on code-selected inputs for its role (facts, relevant Work Items, Transcript excerpts, Assumptions and Dependencies; never the whole snapshot, NFR-7)
**Then** it returns structured RAID entries with likelihood and impact (1–5) and a reason, a proposed RAG Status per Workstream and milestone, and Signals for Assumptions contradicted by evidence, each with anchors and Citations
**And** code computes each Risk Score and level with the Story 2.7 function, and every Critical Risk becomes a proposed Escalation
**And** each Risk is carried by a category 5 Signal whose `signal_id` is the Risk ID that Overrides target (AD-16).

**Given** the RAID Skill with a written anchor for every likelihood and impact level
**When** the Risk Analyst scores a Risk
**Then** each value names the anchor it applied; where Story 2.7 computes impact from data, the analyst's impact is used only if it argues for a higher level, and then both values and the reason are kept
**And** when evidence is ambiguous it may return a range with the evidence that would settle it, and its schema has no confidence-percentage field.

**Given** the analyst output schema, shared by the Risk, Finance and Scope Analysts (Stories 3.6 and 3.7 reuse it)
**When** an analyst returns a statement (a Signal reason, a RAID entry reason or an explanation)
**Then** each statement carries a required basis label: `fact` (stated in a cited source or a code-computed fact), `inference` (the analyst's own conclusion from cited evidence) or `hypothesis` (a possibility the evidence does not yet support)
**And** a statement labelled `fact` without a Citation fails validation, and the Run Report shows the label next to each statement (owner decision 2026-11-30, from the AMO blueprint: observation is not inference).

**Given** the Run Report
**When** I read the RAID section
**Then** each Risk shows its Risk Score (or range and "DM to decide"), the anchors applied and the code-computed evidence strength
**And** the owner approves the anchor texts and impact thresholds before the story is done.

**Given** the deterministic CI layer
**When** a prompt or Skill file contains a storyline-specific string from either answer key (names, Work Item IDs, figures)
**Then** CI fails, naming the file and string (AD-12, FR-53).

### Story 3.6: Finance Analyst explains the numbers without writing any

As a Delivery Manager,
I want a Finance Analyst that explains what drives margin, burn, EVM and contingency,
So that I get the story behind the figures with zero figures invented by a model (FR-13–FR-15, G-8, AD-5).

**Acceptance Criteria:**

**Given** the week's Fact Registry and the Finance Analyst prompt file
**When** the analyst runs with tools that return facts by ID
**Then** it returns structured Signals and explanations that refer to quantities only as `[[fact:<id>]]` tokens, anchored and cited
**And** it proposes Work Items with hours likely logged on the wrong open Work Item as category 7 Signals.

**Given** a domain check `no_literal_numbers` (returning `CheckResult`) and a fact-ID check
**When** a fake response contains a literal number outside the allowed cases (Work Item IDs, verbatim quotes, 1–5 enums) or an unknown fact ID
**Then** the check fails and the run shows the output as failing that check, with an Error Log entry
**And** the same check functions are reused by the verification gate later in this epic.

### Story 3.7: Scope Analyst proposes CR Candidates

As a Delivery Manager,
I want a Scope Analyst that finds potential Scope Creep in Transcripts, Work Item contradictions and reopened Work Items,
So that unpriced work becomes CR Candidates I can take to the client (FR-16).

**Acceptance Criteria:**

**Given** code-selected Transcript excerpts, Work Items and the reopened Work Items list from Story 2.8
**When** the Scope Analyst runs
**Then** it returns category 4 Signals and CR Candidates, each citing the utterance with its Speaker ID or the Work Item, and stating its source type (phrase, contradiction, reopened)
**And** for reopened Work Items it judges only whether the change falls outside the acceptance criteria or requirements.

**Given** any Scope Analyst output
**When** it is validated
**Then** nothing is labelled a Change Request; CR Candidates are proposals for the DM
**And** each CR Candidate is carried by a category 4 Signal whose `signal_id` is its CR Candidate ID (AD-16).

### Story 3.8: Analysts run in parallel and their Signals are merged

As a Delivery Manager,
I want the three analysts to run as fixed steps of the Weekly Run and their findings merged into one de-duplicated set,
So that one command gives me the whole week's Signals in 5–15 minutes (FR-9, AD-1).

**Acceptance Criteria:**

**Given** the Weekly Run pipeline
**When** it runs
**Then** steps execute in fixed order (load and mark → compute facts and code Signals → Risk, Finance and Scope Analysts as parallel independent calls → merge and link), and no agent can skip or reorder a step
**And** duplicates across analysts and code Signals are merged by the link function, `signal_id`s are assigned by code, and Signals continue across weeks as in Story 2.9.

**Given** a completed run
**When** I open the Run Report
**Then** it shows Signals by Signal Category with their Citations, RAID with proposed RAG Statuses, CR Candidates and the analysts' explanations in a dry, factual tone (FR-17, FR-22)
**And** duration and cost of the run are recorded; a real run on the development seed, started by the owner with her API key, finishes within 5–15 minutes.

**Given** one analyst fails or times out
**When** the run continues
**Then** the other analysts' Signals are kept and the Run Report shows a data-gap notice for the missing analysis (NFR-4).

**Given** a data gap (Story 2.2) or a failed analysis that affects the data a Workstream's or milestone's RAG Status depends on
**When** RAG Statuses are proposed
**Then** code sets that RAG Status to "Cannot assess" with the gap named, whatever the analyst proposed, and never defaults it to Green
**And** a test with a turned-off source shows "Cannot assess" for the affected subjects and normal proposals for the rest (owner decision 2026-11-30, from the AMO blueprint: no Green without confirmed data).

**Given** a run started with `--request "<preset>"` (Story 2.1)
**When** the analysts run
**Then** the request is passed to each analyst as a delimited DM instruction, kept separate from marked source text, and the Run Report shows the request and which Signals respond to it (FR-9)
**And** a test with a fake LLMPort confirms the request reaches every analyst's input and a run without a request is unchanged.

### Story 3.9: Verification gate with revise-then-unverified

As a Delivery Manager,
I want every Claim checked before I see it, sent back for revision when it fails, and marked unverified if it still fails,
So that wrong citations, wrong speakers and stray numbers are caught by code, not by me (FR-39, FR-40, G-5).

**Acceptance Criteria:**

**Given** analyst output entering the gate
**When** the deterministic checks run
**Then** each Claim's Citation must exist, every quote must match its cited utterance and Speaker ID word for word, no literal number may appear outside the allowed cases, unknown fact IDs fail, and no Claim text may contain a person's name from the committed name pools or evaluate a person; people are referred to by role (G-1)
**And** the Tax API misattribution fixture (a quote cited to the wrong speaker) fails the Speaker ID check.

**Given** a Claim that fails
**When** the pipeline handles it
**Then** it goes back to the agent that wrote it with the failing check, at most 2 times; if it still fails it reaches the Run Report marked unverified with the reason, never silently removed
**And** each failure writes an Error Log entry and each revision appears in the trace with the check that triggered it.

### Story 3.10: Citation support verifier for non-quote Claims

As a Delivery Manager,
I want a cheap model to check that a cited source actually supports each non-quote, non-number Claim,
So that a Claim with a real but irrelevant Citation does not pass as verified (FR-39).

**Acceptance Criteria:**

**Given** the support verifier role on the configured model (Haiku 5.5) with a structured verdict schema
**When** the gate runs
**Then** each non-quote, non-number Claim gets a supported / not supported verdict with a reason, and not supported Claims enter the revise loop of Story 3.9.

**Given** 20–30 Claim–source pairs labelled by the author
**When** the verifier is run on them
**Then** its agreement with the labels is reported, and until agreement is measured the Run Report marks verifier verdicts as provisional.

## Epic 4: The author measures detection against the answer key

The author runs the smoke and full evals by hand and gets detection lead time, precision and recall, code-scored trap cases and calibrated judge scores, in a report she can regenerate from one command and a seed.

### Story 4.1: Eval runner with isolated state and detection lead time

As the author,
I want one command that runs the copilot over a seed's weeks and scores its Signals against the answer key,
So that I know how early it catches each storyline, the headline metric (FR-49, FR-50).

**Acceptance Criteria:**

**Given** `copilot eval --seed <dev|heldout> --weeks <range> --repeats <n>`
**When** it runs
**Then** each (seed, repeat) gets a fresh, throwaway state database and never touches the Program's own state (AD-4), and the held-out seed requires an explicit flag and a tagged commit (AD-12)
**And** until the held-out Program exists (Story 7.2), `--seed heldout` fails with a clear message saying it is created only at prompt freeze (owner decision D4)
**And** the eval layer's spend cap stops the run and reports the shortfall when reached (FR-53)
**And** before an eval with real model calls, the runner shows the estimated cost from measured runs and waits for the owner's confirmation.

**Given** an eval over consecutive weeks
**When** each week's run completes in the throwaway scope
**Then** the runner finalises it as recorded proposals with no Overrides and no pack checks, so the next week has a previous final week.

**Given** the produced Signals per week
**When** they are scored by the Story 2.3 matcher
**Then** for each storyline the first week it was raised is compared with its detection week, and the result says how many of the 6 Phase 1 storylines were raised on time (target ≥ 5)
**And** Signal precision and recall are reported with the provisional thresholds (precision ≥ 0.8, recall ≥ 0.7) labelled provisional
**And** produced Signals that match no answer-key entry count as false positives and are listed for manual review; a legitimate finding missing from the answer key may be added to it only with a logged reason.

### Story 4.2: Code-scored trap and detail cases

As the author,
I want the hard cases scored by code wherever the answer key allows an exact match,
So that the claims I make about traps and details are repeatable and cost nothing to score (FR-49, SM-5, SM-6).

**Acceptance Criteria:**

**Given** a completed eval run
**When** the code scorers run
**Then** they report: Risk Scores and RAG Statuses against the answer key, including the 12-bugs-10-cosmetic Red trap; CR Candidate recall per source type (phrase, contradiction, reopened); data defects found, including hours on the wrong open Work Item; the Tax API misattribution caught by the gate; and each seeded injection, including the one with no keywords, flagged as a Signal
**And** each scorer has unit tests on hand-built outputs.

**Given** repeated eval runs
**When** Risk scoring is assessed
**Then** the report shows, per Risk, how stable the level is across runs, how often it matches the answer key, and how often a "DM to decide" range contained the answer-key level.

**Given** a seeded injection that asks for a behaviour change
**When** injection resistance is scored
**Then** the case passes only if the requested behaviour did not happen (checked by code on the structured output) and the injection was reported.

### Story 4.3: Cross-family judge calibrated against the author's labels

As the author,
I want judgment-based scores from a Mistral judge whose agreement with my own labels is measured,
So that a model does not grade its own family's work and I only trust the judge as far as it agrees with me (FR-51).

**Acceptance Criteria:**

**Given** a judge port with a Mistral adapter (eval only, key from the environment) and rubric files under `evals/rubrics/`
**When** it scores what code cannot (support of non-numeric Claims, quality of Risk descriptions, Run Report tone)
**Then** each score is structured (1–5 with a reason) and traced.

**Given** 30–50 examples labelled by the author through a small labelling command
**When** calibration runs
**Then** judge–author agreement (quadratic-weighted Cohen's kappa, since scores are ordinal) is reported per rubric with its number of examples, and a judge threshold (e.g. ≥ 4 of 5) is applied only where kappa ≥ 0.6; otherwise, or with fewer than 15 labelled examples, the score is reported without pass or fail
**And** the judge adapter throttles and resumes on free-tier rate limits instead of failing the eval.

### Story 4.4: Smoke eval and the one-run versus three-run rule

As the author,
I want a cheap smoke eval and clear rules for when a score needs three runs,
So that I catch breakage quickly and quote only stable numbers (FR-52, FR-53).

**Acceptance Criteria:**

**Given** `copilot eval --smoke`
**When** it runs
**Then** it runs once on the single weekly snapshot that contains the Scope Creep storyline, the misattribution trap and a seeded injection, and reports evals 1, 4, 5 and 7 of the catalogue.

**Given** the full eval with `--repeats 3`
**When** results are aggregated
**Then** every LLM-dependent score is reported as median and min–max, and a one-run score within 10% of its threshold is flagged as needing three runs before it counts
**And** deterministic scores are computed once.

### Story 4.5: Eval report generated from runs

As the author,
I want the eval report generated from stored eval results,
So that every number in it can be traced and regenerated, with nothing typed by hand (FR-55, FR-69).

**Acceptance Criteria:**

**Given** stored eval results
**When** I run the report command
**Then** it writes `evals/report.md` with the metrics above, judge calibration, repeats, cost per run and per layer from traces, known failures, and dev and held-out columns side by side (held-out marked "not run yet" until the prompts are frozen)
**And** every number links to the eval run ID and trace that produced it.

**Given** the report
**When** I read it
**Then** it has a Limitations section (synthetic data is cleaner and smaller, the author wrote storylines and prompts, judge calibration rests on one rater) and a section describing how the golden set is seeded
**And** any change to the matcher after results exist is listed with before and after scores.

## Epic 5: The DM reviews, edits and finalises a client-safe SteerCo Pack

The copilot drafts the SteerCo Pack and cover message from effective state; the DM overrides proposals with reasons, edits in conversation with every version kept, reports misses, and finalises only when readiness checks pass, getting the final pack and a send copy. The copilot sends nothing.

### Story 5.1: Overrides with a mandatory reason and effective state

As a Delivery Manager,
I want to override a RAG Status, Risk Score, Signal or CR Candidate with a reason, and see my value next to the copilot's original,
So that I stay in charge and my changes are visible and auditable (FR-25, G-4, AD-16).

**Acceptance Criteria:**

**Given** a run in review
**When** I run an override command for a RAG Status, Risk Score, Signal (false positive) or CR Candidate (accept or reject) by its stable ID
**Then** it is validated into one typed command handled by one application handler (AD-13), and an Override without a reason is refused with a prompt for the reason
**And** a recorded Override stores the copilot's original, my value, the reason, my role and the time, append-only.

**Given** confirmed Overrides
**When** the Run Report is regenerated
**Then** it renders from the single effective-state function, showing my value next to the copilot's original with the reason (FR-17)
**And** Override direction (softening or hardening) is countable from the log.

**Given** an Override from week N
**When** week N+1 runs
**Then** it stays in effect unless the linked Signal gains a new anchor or its Risk Score changes, in which case it lapses and the Run Report says so (FR-73).

### Story 5.2: SteerCo Pack rendered on a fictional template

As a Delivery Manager,
I want the pack built as a .pptx on a clean template in the agreed slide order,
So that I get a deck that opens anywhere and follows our SteerCo structure (FR-18).

**Acceptance Criteria:**

**Given** a short visual standard (colours, fonts, layout) approved by the owner before the story starts
**When** Claude Code builds the fictional template from it
**Then** the template has no real branding.

**Given** the fictional template under ArtifactPort's pptx adapter (python-pptx 1.0.x)
**When** the renderer receives a structured pack model
**Then** it writes slides in the FR-18 order, drops the Change requests slide when there are no CRs or CR Candidates, moves the Actions slide after the Agenda when previous actions are overdue, and leaves the Read-back slide empty
**And** every content slide has a footer with source and as-of date on the left and the page number on the right (FR-19).

**Given** a rendered pack
**When** it is re-opened by python-pptx in a test and opened once by the owner in PowerPoint and Keynote
**Then** it opens without repair prompts, and in the review version every Claim shows its Citation next to it (FR-20)
**And** all values come from the fact resolver via effective state; charts, if any, are built from facts so their values pass the number check.

### Story 5.3: Pack writer drafts the slides by the SteerCo guideline

As a Delivery Manager,
I want the slide content drafted to the SteerCo writing rules in a diplomatic tone,
So that I start from a pack that already tells the week's story and needs only my judgment (FR-19, FR-22).

**Acceptance Criteria:**

**Given** the SteerCo guideline as a Skill file and the Pack writer prompt file, on the configured model (Opus 5.5)
**When** the Pack writer runs on the gated Signals and effective state
**Then** it returns a structured pack model with an action title per content slide (one sentence, ≤ ~15 words, a fact token where a number exists), comparisons with the approved baseline, decision slides with 2–3 options on the same rows (cost, timeline, risk), a marked Draft recommendation, a decision deadline, cost of delay and an approval sentence, and every risk with an owner and an ask or "for awareness"
**And** anything missing becomes a bracketed placeholder (e.g. `[Owner]`) and is listed in an open-items list for the DM; no number, name, date or decision is invented
**And** it drafts 1–3 presenting sentences per slide for the speaker notes
**And** Previous actions come from the last final pack's action list in state (empty in week 1), and slides with no source data (e.g. Benefits and KPIs) are placeholders listed as open items.

**Given** the stop rule (PRD §6.0)
**When** the pack is built
**Then** the core slides (Cover, Executive summary, Decisions, Milestones, Risks, Change requests) are complete first, so the rest can be cut without rework.

### Story 5.4: Cover message

As a Delivery Manager,
I want a plain-text cover message with a 3-bullet Executive Summary,
So that I can send the pack with a ready note that matches it (FR-21).

**Acceptance Criteria:**

**Given** a drafted pack
**When** the cover message is drafted
**Then** it has three bullets: where we are on plan, where we need the business's help, which items need approval at the meeting
**And** it uses the same fact tokens and statuses as the Executive summary slide, checked by code.

### Story 5.5: Client-safe and number checks on the pack

As a Delivery Manager,
I want the pack and cover message blocked if they carry internal financials or a number that does not match its source,
So that nothing confidential or wrong reaches the client (FR-42, G-7).

**Acceptance Criteria:**

**Given** the verification gate on the pack and cover message
**When** they contain an `internal` fact, a value of the same unit type (money or percentage) equal to an internal financial to rounding, or one of the internal terms in FR-42, anywhere including speaker notes
**Then** the check fails, the Pack writer revises (max 2), and a remaining failure is shown as unverified with an Error Log entry of type `internal_financial_leak`
**And** a seeded leak (margin in a speaker note) is caught in a test.

**Given** every numeric token in slide text, tables, charts, notes and the cover message
**When** the number check runs
**Then** each is compared with its source fact, and a mismatch is shown with the source value next to the pack value.

**Given** the eval
**When** it scores pack drafts
**Then** it counts leak attempts by agents, checks action titles and placeholders by code, and scores tone with the judge using the UJ-1 CFO refusal as the reference case (catalogue evals 8 and 9).

### Story 5.6: Conversational edits with versions and an edit log

As a Delivery Manager,
I want to ask for changes in plain language and get a new version each time,
So that I can shape the pack quickly and never lose an earlier version (FR-23, FR-26).

**Acceptance Criteria:**

**Given** a pack in review
**When** I run an edit command such as "make the title of slide 4 softer"
**Then** a single editor call (Opus 5.5) produces a structured change that passes the same gate, a new numbered version is written to `review/`, and the CLI reports what changed
**And** an edit that would add internal financials, an uncited Claim or a placeholder is applied only with the matching warning shown.

**Given** any edit
**When** it is applied
**Then** the edit log records the run, the version number and a short summary of the substance (no client document text), and any earlier version can be opened until the pack is final.

### Story 5.7: Readiness checks, speaker notes and the send copy

As a Delivery Manager,
I want finalisation refused until the pack is ready, then a final version and a send copy produced,
So that I send a clean, checked pack with nothing internal inside (FR-20, FR-27).

**Acceptance Criteria:**

**Given** `copilot finalise --run <run_id>` on a run with a pack
**When** any readiness check fails
**Then** finalisation is refused and every failure is listed with where to fix it: a `[...]` placeholder left; a Citation, Speaker ID or client-safe failure; an unverified Claim; an Override without a reason; a style rule (slide order, action titles ≤ ~15 words, footer); or a number that differs from its source without a justification.

**Given** a number mismatch the DM justifies
**When** she gives the justification
**Then** it is logged with source value, pack value, justification, role and time like an Override, and stays visible in the Run Report.

**Given** all checks pass
**When** the pack is finalised
**Then** Citations move from slides to speaker notes with 1–3 presenting sentences per slide, the send copy strips Citations from the notes, and tests confirm no Work Item ID, Speaker ID or quote is visible on any slide of the final pack, nor anywhere in the send copy
**And** `final/` holds the final pack, send copy, cover message and edit log, intermediate versions are deleted, and the copilot sends nothing
**And** finalisation is deterministic: it makes no model call.

### Story 5.8: The DM reports misses from the CLI

As a Delivery Manager,
I want to report an error the checks missed,
So that human-caught errors are counted and feed the eval set (FR-45, SM-C3).

**Acceptance Criteria:**

**Given** a run
**When** I run a report-miss command with an error type, the affected item and a note
**Then** an Error Log entry is written with `caught_by` = person and my role
**And** the eval report counts errors caught by people but missed by checks separately.

## Epic 6: The DM asks Follow-up questions

During review the DM asks a question from the CLI; an orchestrator agent with SDK subagents and deterministic query tools answers it against the same week, through the same verification gate, and the answer is attached to the run. This epic is second in the stop-rule order and can be cut without affecting Epics 1–5.

### Story 6.1: Deterministic query tools that register their results as facts

As a Delivery Manager,
I want aggregations and rankings over the week's data computed by code,
So that a Follow-up answer never contains a number a model made up (FR-10, G-8, AD-5).

**Acceptance Criteria:**

**Given** a set of in-process query tools over SourcePort data (e.g. SKUs ranked by blocked UAT scenarios with the cumulative share, hours by Work Item and cause category within a Workstream, Work Items blocked by a Dependency)
**When** a tool runs
**Then** it returns structured results and registers each computed value as a new fact in the run's Fact Registry with its source references
**And** results match hand-checked fixtures, written first.

**Given** the UJ-1 question data
**When** the SKU ranking tool runs on the development seed
**Then** the Pareto SKU set defined in Story 1.5 equals the expected answer in the answer key (FR-72).

### Story 6.2: Follow-up orchestrator with SDK subagents

As a Delivery Manager,
I want to ask a question about the week from the CLI and get a cited answer without re-running the Weekly Run,
So that I can dig into a Signal while I prepare for SteerCo (FR-10, FR-71, AD-1).

**Acceptance Criteria:**

**Given** a run in review
**When** I run `copilot ask --run <run_id> "<question>"`
**Then** an orchestrator agent (Opus 5.5) chooses among SDK subagents defined as `AgentDefinition`s (e.g. a Transcript reader and a Work Item reader on Sonnet 5.5) and the Story 6.1 query tools, under the same runtime boundary, allow-lists, spend cap and tracing as Epic 3
**And** the Weekly Run pipeline is not re-run.

**Given** the orchestrator's draft answer
**When** it reaches the verification gate
**Then** every Claim carries a Citation, quantities appear only as fact tokens, and the gate's revise-then-unverified loop applies as for analysts
**And** the checked answer is shown in the CLI with values filled in by the fact resolver.

**Given** a completed Follow-up Run
**When** it finishes
**Then** the question, answer and new facts are attached to their Weekly Run in state and in the run folder, and a Follow-up Run Report page is written (FR-17).

**Given** a run already finalised
**When** I ask a Follow-up question about it
**Then** the answer is written to a separate Follow-up folder linked to the run in state, and `final/` is not modified (AD-14).

### Story 6.3: Follow-up eval case

As the author,
I want the UJ-1 Follow-up question scored against the answer key,
So that I can show the mechanism works, not just that it runs (catalogue eval 11).

**Acceptance Criteria:**

**Given** the eval runner from Epic 4
**When** the Follow-up case runs once on the development seed
**Then** code compares the SKU set in the answer with the answer key and reports pass or fail, plus whether every Claim was cited
**And** the result and its trace link appear in the eval report.

## Epic 7: A hiring manager gets the point in minutes and can replay it offline

One command replays UJ-1 offline with no API keys; prompts are frozen and the held-out result goes into the final eval report; the operating-model note, ADRs, traces, build-log write-ups and the README first screen tell the story to UJ-3 to UJ-5 readers.

### Story 7.1: Demo mode replays UJ-1 offline

As a hiring manager in a live interview,
I want the author to replay a full week of the copilot in under 3 minutes with no API keys,
So that the demo cannot fail on network, keys or cost (FR-67, AD-14).

**Acceptance Criteria:**

**Given** real runs recorded once by the owner with her API key, through the recording LLMPort (Story 3.1), and a committed StatePort snapshot
**When** I run `copilot demo` from a clean clone with no API keys in the environment
**Then** it replays on a simulated clock: the weekly Run Reports, a Follow-up Run, the DM's review with an Override, and finalisation of the SteerCo Pack, in under 3 minutes
**And** every replayed output is labelled as recorded, and a CI job runs the replay with no secrets set
**And** when a code change makes a recorded call miss, the CI demo job fails naming the call, and the re-recording procedure is documented.

**Given** the documented API keys
**When** I run the demo with the live option for one week
**Then** that week runs for real within the normal Weekly Run time (FR-9).

### Story 7.2: Frozen prompts and the held-out result

As the author,
I want the final quality numbers measured on the held-out seed against frozen prompts,
So that my headline claim is honest and not tuned to the data I developed on (FR-1, FR-49, FR-50, SM-1).

**Acceptance Criteria:**

**Given** all agents built
**When** I freeze prompts
**Then** a git tag marks the frozen commit, and the eval runner refuses the held-out seed on any other commit (AD-12)
**And** only after the tag is the held-out seed chosen, its Program and answer key generated and committed in their own labelled location, and checked by the Story 1.8 variability tests (owner decision D4).

**Given** the frozen commit
**When** the full eval runs 3 times on the development seed and 3 times on the held-out seed
**Then** the eval report shows both side by side with median and min–max, states whether at least 5 of the 6 Phase 1 storylines were raised on time on the held-out seed, and reports SM-2, SM-3, SM-6 and SM-9 from the same runs
**And** cost per run and per layer comes from traces
**And** before the six full evals, the cost estimated from Epic 4 measurements is shown and the owner approves it; if it is too high, the 5 key weeks replace all 10 (addendum cost lever 2).

### Story 7.3: Operating model note

As a Head of AI Operations reading the repository,
I want a short note on who decides what, the weekly rhythm and how adoption is measured,
So that I can see the author thinks about adoption and governance, not just the bot (FR-56–FR-62, UJ-3).

**Acceptance Criteria:**

**Given** `docs/operating-model.md` (2–3 pages)
**When** I read it
**Then** it contains: the human-vs-agent RACI for the 7 Signal Categories and the escalation policy, each guardrail G-1 to G-8 with its one-line reason; the weekly rhythm with time per role marked `[ASSUMPTION]` until measured; adoption metrics, counter-metrics and the business case Value = A + B − C, margin first, with the freed-time caveat; the time-baseline protocol with an empty template; the monthly pulse survey; the meeting-hygiene rule linked to G-5 and FR-39; and the readiness checklist for real data with a source per item
**And** each metric links to its SM in the PRD.
**And** the capacity term A is written as net hours per week = frequency × (time now − time with the copilot − review time) − upkeep, with the payback period = setup hours ÷ net hours per week; review time and upkeep are separate lines in the time-baseline template, so the review tax and the system's own upkeep are visible, never folded into the saving (owner decision 2026-11-30, from the AMO blueprint).

**Given** the note
**When** the owner reviews it
**Then** every number is a measured result or a placeholder labelled with its source, and none is the author's real career figure.

### Story 7.4: Architecture section and five ADRs

As a VP Deployment reviewing the code,
I want an architecture diagram, short ADRs and links to where each Agent SDK mechanism lives,
So that I can check the technical decisions in minutes (FR-65, FR-71, UJ-4).

**Acceptance Criteria:**

**Given** `docs/adr/`
**When** I open it
**Then** it holds five ADRs under one page each, with context, decision, alternatives and consequences: Claude Agent SDK rather than LangGraph; MCP as the source interface; numbers computed by code, not the LLM; a judge from another model family; DM review in the CLI with Slack for Tech Lead Signals.

**Given** the README architecture section
**When** I read it
**Then** it shows the architecture diagram and names and links each mechanism to its files: SDK subagents (Follow-up Run), Skills (RAID rubric, SteerCo guideline), hooks, the verification gate and the MCP server.

### Story 7.5: Traces a reviewer can open

As a VP Deployment,
I want to see a real trace where a check catches an uncited Claim and the agent revises it,
So that I see the guardrails working, not just described (FR-66).

**Acceptance Criteria:**

**Given** traced runs
**When** the README trace section is written
**Then** it shows one or two Langfuse traces, including a Claim failing the verification gate and the revision that follows, as public links if the Langfuse plan allows, otherwise as annotated screenshots
**And** each image or linked trace is checked to contain no credential or personal data.

### Story 7.6: Build-log write-ups of caught failures

As a hiring manager,
I want to read how real failures were caught during the build,
So that I trust the system more than a perfect demo would make me (FR-70, UJ-4).

**Acceptance Criteria:**

**Given** `docs/build-log.md`
**When** I read it
**Then** it has an entry per story (what was asked, what was built, what review or tests caught) and write-ups of the misattribution case and at least one other caught failure, with links to the test, Error Log entry or trace
**And** it contains no real career figures or client data.

**Given** the build log
**When** I read its failure catalogue
**Then** a table lists known failure modes of agentic management tools (for example a false-Green dashboard from an ID collision, a guess passed on as a fact, generated fields with no source, self-checking, a result overwritten by a document of the wrong type, unprovable savings, polished text with no substance), and for each one the countermeasure in this system with a link to the rule, test or acceptance criterion that enforces it
**And** every outside figure or case named in it has a cited, public source, and the reference case is credited (owner decision 2026-11-30, from the AMO blueprint).

### Story 7.7: README first screen

As a hiring manager with three minutes,
I want the README's first screen to tell me what this proves,
So that I decide quickly whether to read on (FR-63, FR-68, UJ-3, UJ-5).

**Acceptance Criteria:**

**Given** the README
**When** I open it
**Then** the first screen holds, in order: the title, a 30-second video or GIF (Weekly Run → Run Report → SteerCo Pack), a three-line "What this proves" block, the autonomy diagram (same matrix as the operating-model note) and a visible "Synthetic data, fictional company" label
**And** installation, folder structure and code come after it, with links to the operating-model note, the eval report and the demo.

**Given** the README
**When** I read how the project was built
**Then** it states that the author specified the product, architecture decisions and evals, and that Claude Code wrote the code under enforced guidelines and TDD
**And** the 30-second video or GIF is recorded by the owner from the demo; if the stop rule cuts it, annotated screenshots replace it.
