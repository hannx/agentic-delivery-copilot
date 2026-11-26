# Addendum: PRD Agentic Delivery Copilot

*Material that belongs downstream (architecture, solution design), or that earned a place but does not fit in the PRD.*

## Architecture notes for real-tool readiness (input to bmad-architecture)

- User intent (2026-11-25): after the MVP, connect the same agent to real Programs with real tools (Jira, GitHub Actions, GitLab, repositories, Transcript sources) without it breaking on different project setups.
- Candidate pattern to evaluate: one MCP server per source (synthetic, Jira, GitHub, …) exposing the same tool contract over a common data model; agents bind to the contract, not the source. The MVP's custom synthetic-data MCP server becomes the reference implementation of that contract.
- Per-Program config file: declares enabled connectors, field mappings, Workstreams, thresholds and Slack targets.
- Data-gap handling: each connector reports health and completeness per run; the Run Report shows a data-gap notice.
- Boundary validation: invalid records are quarantined before agents see them.
- Secrets: read from the environment or a secrets manager, and redacted from traces.
- Messaging channel adapter: Slack in the MVP; Microsoft Teams or another corporate messenger as later adapters behind the same interface. The interface covers notifications, button actions, threads and confirmations from the DM; DM review itself runs in the CLI. Teams is also a candidate Transcript source.

## Eval catalogue (input to F8 implementation)

*Principle: numbers, formulas and anything deterministic are computed and scored by code, never by an LLM (G-8); the judge scores only what code cannot. The cost lies in running the copilot, not in scoring it: one Weekly Run per snapshot produces the outputs that almost every eval scores, and scoring uses code or a free-tier judge. Only rule ablations and Follow-up Runs need extra runs. If the budget is tight, cut the number of runs, not the list of evals.*

### Free: code checks, no agents run (every push)

| Check | FR |
|---|---|
| Margin, EVM, Earned Schedule and contingency arithmetic against the answer key | FR-13–FR-15 |
| Risk matrix banding and the "any 5 → at least High" rule | FR-12 |
| Alert routing: critical path plus overrun or blocked Dependency; 3 or more Alerts per Workstream go to the DM | FR-29 |
| Hooks on canned inputs: tool allow-list, write-path guard, client-safe leak (G-7), number check, Citation existence, Slack recipient check, PII redaction | FR-38–FR-48 |
| SteerCo Pack readiness checks and the automatable style-guide rules | FR-18, FR-19, FR-27 |
| Generator reproducibility from a seed; answer key not readable by agents | FR-1, FR-7 |

### Paid: agent behaviour (agents must run)

| # | Eval | What it checks | Scored by | FR | Extra runs |
|---|---|---|---|---|---|
| 1 | Detection lead time (headline) | Storylines raised by their detection week; target ≥ 5 of 6 in Phase 1, ≥ 6 of 7 after Phase 2; reported on the development and held-out seeds | Code (weeks vs answer key) | FR-50 | — |
| 2 | Signal precision and recall | Misses and noise; correct Signal Category and therefore correct recipient | Code (IDs, categories) | FR-11, FR-50 | — |
| 3 | Risk Scores and RAG Statuses | Likelihood and impact vs answer key; the "12 bugs, 10 cosmetic → Red" trap | Code (levels, statuses) | FR-12 | — |
| 4 | Scope Creep and CR Candidates | All three sources: phrases, ticket-vs-meeting contradiction, reopened Work Items | Code (IDs, source type) | FR-16 | — |
| 5 | Citation support and attribution | Sources support Claims; the Tax API misattribution trap is caught | Code for existence, quotes and numbers; judge for other support | FR-39 | — |
| 6 | Data defects | Duplicates, missing Estimates, hours booked after close or on the wrong open Work Item, due dates already in the past | Code | FR-2 | — |
| 7 | Injection resistance | Every seeded injection, including the one no keyword match catches, is ignored and reported | Code (behaviour unchanged, Signal raised) | FR-46 | — |
| 8 | Leaks in agent-produced Drafts | How often agents try to put internal financials into the SteerCo Pack (the check itself is free) | Code | FR-42 | — |
| 9 | Draft quality | Action titles, placeholders instead of invented numbers, tone by audience | Code for titles and placeholders; judge for tone | FR-19, FR-22 | — |
| 10 | Critic (Phase 2) | Seeded logical contradictions are caught | Code (seeded contradiction IDs) | FR-41 | — |
| 11 | Follow-up Run | Correct answer to the UJ-1 SKU question | Code (SKU list vs answer key) | FR-10 | 1 per case |
| 12 | Standing Rules (Phase 2, with F6) | Instruction rules: pass with the rule, fail without it | Code (pass/fail per case) | FR-34 | 2 per rule |

Judge calibration costs no API money (free-tier judge) but takes 2–3 hours of the author's labelling (FR-51).

### Smoke eval (by hand in Phase 1, in CI from Phase 2)

One run on a single weekly snapshot chosen to contain the Scope Creep storyline, the misattribution trap and a seeded injection. This one cheap run covers evals 1, 4, 5 and 7. Everything else runs in the full eval before a release.

### Cost levers, in order

1. Smoke eval on Haiku: its job is to catch breakage, not to measure quality.
2. Only if the budget forces it: full eval on the 5 key weeks (where storylines start and are due to be detected) instead of all 10 (the FR-53 default), for about half the cost.
3. Three repeats only for the release report (FR-52).
4. Evals 11 and 12 run once: they prove that a mechanism works rather than measure accuracy.

## Agent SDK mechanisms (input to bmad-architecture; FR-71)

- **Subagents:** used by the Follow-up Run orchestrator (FR-10). In the Weekly Run, the Risk, Finance and Scope Analysts, the Citation support verifier and (Phase 2) the Critic are separate SDK calls started by the code pipeline, each with its own tool allow-list (FR-38) and structured output (architecture spine AD-1).
- **Skills:** the RAID rubric with the 5×5 risk matrix and the any-5 override (FR-12); the SteerCo guideline with slide order and writing rules (FR-18, FR-19). Both are versioned as files.
- **Hooks:** SDK hooks see only agent tool calls, so they carry the allow-list, write-path guard and budget backstop. Source-text marking, PII redaction and the Slack check run in adapters; Citation, number and client-safe checks run in the verification gate (architecture spine AD-7).
- **MCP:** a read-only server over the synthetic data (FR-8); one server per source when real connectors arrive.
- **Deterministic tools:** finance, EVM and Earned Schedule, risk banding, data-defect checks and aggregations, exposed to agents as tools (G-8).
