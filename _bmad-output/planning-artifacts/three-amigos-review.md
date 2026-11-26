---
title: Three amigos review of Phase 1 stories
date: 2026-11-26
input: epics.md (51 Phase 1 stories, Epics 1–7)
---

# Three amigos review: Phase 1 stories

Each story was reviewed from three angles: **PO** (does it deliver the FR and the user value), **Dev** (is it buildable in one session, are the technical choices pinned), **QA** (can every acceptance criterion be tested, what edge case is missing). "Applied" means the fix is now in `epics.md`. "Decision" means the owner decides; see the end of this file.

## Epic 1: A reproducible synthetic Program the copilot can only read

| Story | PO | Dev | QA | Outcome |
| --- | --- | --- | --- | --- |
| 1.1 Scaffold | OK | A planted bad import or fake secret must not live in the real tree | Domain coverage threshold is vacuous on an empty package | Applied: negative checks run in a temp dir; domain threshold skipped while empty |
| 1.2 Data model | OK | Estimate must be optional | **Seeded defects (duplicates, no Estimate) would be quarantined and never reach the Epic 2 checks** | Applied: defects are valid records |
| 1.3 Structure | Program size unstated | Byte-identity needs stable serialisation | "Known by end of week" needs a test; a denylist alone cannot prove names are fictional | Applied: stable JSON, week-end test, name pools + `example.com`. Decision D3 (size) |
| 1.4 Finance | **Budget slide (G-7) needs milestone payments and approved CRs, which were not generated** | — | **Answer-key figures computed with the domain code would make finance tests circular** | Applied: payment schedule and approved CR register; independent formulas in the generator; hand-checked week |
| 1.5 Context | OK | **"Smallest SKU set ≥ 80%" is set cover, not well defined** | Expected answer must be reproducible | Applied: one primary blocking SKU per scenario; Pareto ranking with tie-break |
| 1.6 Storylines | Red trap's expected RAG Status unclear | Duplicate rule must match the Epic 2 check | Detection week needs a written rule | Applied: severity field, duplicate rule, detection-week rule reviewed by owner. Decision D1 |
| 1.7 Transcripts | OK | Scripts must be parameterised for other seeds | Meeting count unstated | Applied: parameterised scripts, ~4 meetings/week `[ASSUMPTION]` |
| 1.8 Held-out seed | — | — | **A committed held-out Program is visible to Claude Code while it writes prompts, which breaks FR-1's "not used while prompts are developed"** | Decision D4 (decided); held-out option's error message moved to 4.1 at sprint planning |
| 1.9 MCP server | OK | Transport unstated | Path traversal and out-of-range weeks untested | Applied: stdio, `../` test, clear error for bad week |

## Epic 2: A weekly Run Report built entirely by code

| Story | PO | Dev | QA | Outcome |
| --- | --- | --- | --- | --- |
| 2.1 CLI and config | OK | Config format unstated; preset request has no consumer yet | Unknown Program or bad week | Applied: TOML via `tomllib`, clear errors, request stored for later steps |
| 2.2 Run Report | OK | — | "Offline" needs a test | Applied: no external URL test |
| 2.3 Signal model | OK | "Person as subject" cannot be validated by a schema | Citation shape unstated; "compatible category" ambiguous | Applied: no person anchor type, Citation shape, same category. **Decision D2 (Workstream anchor over-merges)** |
| 2.4 Fact Registry | Forecast method unstated | Who sets a fact's audience? | Tolerance unstated | Applied: EAC by CPI, audience by namespace rule, default tolerance |
| 2.5 EVM | OK | Earned Schedule method unstated | — | Applied: Lipke's method cited |
| 2.6 Contingency | OK | — | OK | No change |
| 2.7 Risk banding | OK | OK | Covered by table-driven tests (risk-scoring update) | No change |
| 2.8 Data defects | OK | Duplicate rule undefined | False positives need a rule | Applied: duplicate = same normalised title and acceptance criteria in one Workstream |
| 2.9 Finalise and trends | OK | Append-only needs enforcement in SQLite | First week with no previous week; two final runs for one week | Applied: triggers, no-previous-week and duplicate-final cases |

## Epic 3: AI analysts raise cited, verified Signals

| Story | PO | Dev | QA | Outcome |
| --- | --- | --- | --- | --- |
| 3.1 LLMPort | OK | **Replay "in the same order" breaks with parallel calls; Skill loading with `setting_sources` empty is unverified** | Replay miss must not fail silently | Applied: replay keyed by role + input hash, loud miss, Skill-loading spike |
| 3.2 Guards and Error Log | OK | Large but cohesive; kept as one story | OK | No change |
| 3.3 Traces | OK | Redaction needs a name source | Langfuse cannot run in unit tests | Applied: redaction from name pools + patterns; fake TracePort; one manual check |
| 3.4 Source marking | OK | OK | Behaviour change is measured in Epic 4 | No change |
| 3.5 Risk Analyst | Anchor texts need the owner's expertise | Risk ID for Overrides undefined | — | Applied: Risk ID = `signal_id`; owner approves anchors and thresholds |
| 3.6 Finance Analyst | OK | Forward dependency on the gate (3.9) | — | Applied in validation: shared `no_literal_numbers` check built here |
| 3.7 Scope Analyst | OK | CR Candidate ID undefined | — | Applied: CR Candidate ID = `signal_id` |
| 3.8 Parallel run | OK | One analyst failing | Real 5–15 min run costs money | Applied: partial-failure data gap; owner starts the real run |
| 3.9 Gate | OK | G-1 text check undefined | — | Applied: names from pools, people by role |
| 3.10 Support verifier | Needs 20–30 owner labels | OK | OK | No change |

## Epic 4: The author measures detection against the answer key

| Story | PO | Dev | QA | Outcome |
| --- | --- | --- | --- | --- |
| 4.1 Eval runner | Real eval spends money | **Week N+1 needs a final week N, but finalisation later needs a pack** | Precision undefined when the answer key misses a legitimate finding | Applied: cost confirmation, eval-mode finalisation, logged answer-key additions |
| 4.2 Trap cases | OK | OK | OK | No change |
| 4.3 Judge | OK | Free-tier rate limits | Plain kappa is wrong for 1–5 scores; small n | Applied: weighted kappa, n ≥ 15 per rubric, throttling |
| 4.4 Smoke eval | OK | OK | OK | No change |
| 4.5 Eval report | OK | OK | OK | No change |

## Epic 5: The DM reviews, edits and finalises a client-safe SteerCo Pack

| Story | PO | Dev | QA | Outcome |
| --- | --- | --- | --- | --- |
| 5.1 Overrides | OK | IDs now defined in 3.5 and 3.7 | OK | No change |
| 5.2 Template | Who designs it was open | Charts must use facts | Manual PowerPoint and Keynote check | Applied: owner approves a visual standard first; charts from facts |
| 5.3 Pack writer | **Previous actions and Benefits and KPIs have no data source** | Presenting notes must exist before finalisation | — | Applied: actions from state, placeholders where no data, notes drafted here |
| 5.4 Cover message | OK | OK | OK | No change |
| 5.5 Client-safe check | OK | — | **"Equal to an internal value" would flag unrelated numbers** | Applied: compare only within the same unit type |
| 5.6 Edits | OK | OK | OK | No change |
| 5.7 Finalisation | OK | Large but cohesive | Must be repeatable | Applied: deterministic, no model call |
| 5.8 Report miss | OK | OK | OK | No change |

## Epic 6: The DM asks Follow-up questions

| Story | PO | Dev | QA | Outcome |
| --- | --- | --- | --- | --- |
| 6.1 Query tools | OK | — | Same Pareto definition as 1.5 | Applied |
| 6.2 Orchestrator | OK | A Follow-up on a final run would modify immutable `final/` | — | Applied: separate Follow-up folder |
| 6.3 Eval case | OK | OK | OK | No change |

## Epic 7: A hiring manager gets the point in minutes and can replay it offline

| Story | PO | Dev | QA | Outcome |
| --- | --- | --- | --- | --- |
| 7.1 Demo | Owner records once | **Recorded calls go stale when code changes** | CI must catch it | Applied: owner records; CI fails on a replay miss; re-record procedure |
| 7.2 Held-out result | Six full evals are the largest spend | — | — | Applied: cost approval, 5-key-week fallback. Depends on D4 |
| 7.3 Operating model | Real figures cannot be detected by a script | — | — | Applied: owner review instead of a scan |
| 7.4 ADRs | OK | OK | OK | No change |
| 7.5 Traces | OK | OK | OK | No change |
| 7.6 Build log | OK | OK | OK | No change |
| 7.7 README | The video is the owner's task | — | — | Applied |

## Decisions for the owner

All four were decided by the owner on 2026-11-26 as recommended and applied to `epics.md`, the spine (AD-6) and the PRD.

- **D1. Red-status trap.** What does the Phase 1 answer key expect for Finance & Treasury with 12 bugs, 10 of them cosmetic? **Decided: Amber**, with severity visible in the data, so the copilot is scored on reading severity. The Phase 2 Standing Rule then hardens it.
- **D2. Workstream as a linking anchor (spine AD-6).** Two different category-5 Risks in the same Workstream share the Workstream anchor and would merge into one Signal. **Decided:** amend AD-6 so the Workstream links two Signals only when neither has a more specific anchor (Work Item, Milestone, Assumption, Dependency, utterance).
- **D3. Synthetic Program size.** **Decided:** ~400 Work Items and ~4 meetings per week, enough for every storyline and cheap to run; NFR-7's real scale (a few thousand Work Items) is argued from the design, not generated.
- **D4. When the held-out Program is generated.** **Decided:** Story 1.8 proves seed variability with throwaway seeds in tests; the held-out seed is chosen, generated and committed only at prompt freeze (Story 7.2), so it is never visible while prompts are written.
