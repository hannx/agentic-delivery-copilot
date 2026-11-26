---
type: reconcile-review
spine: ../ARCHITECTURE-SPINE.md
inputs:
  - prds/prd-agentic-delivery-copilot-2026-11-24/prd.md
  - prds/prd-agentic-delivery-copilot-2026-11-24/addendum.md
  - docs/engineering-guidelines.md
date: 2026-11-25
---

# Input reconciliation: PRD, addendum, engineering guidelines vs Architecture Spine

Classes: **CONTRADICTION** (spine says something the inputs contradict, or two spine rules collide over an input requirement), **MISSING** (a load-bearing input requirement no AD, convention, seed or Deferred entry lands), **OK-DEFERRED** (not landed, but consciously deferred or legitimately story-level). Items that land cleanly are summarised at the end.

Severity: **H** = will make separately built parts disagree or block a Phase 1 story; **M** = will cause rework or a quiet failure; **L** = should be noted, can be settled at story writing.

## Summary of the most important gaps

| # | Class | Sev | Gap | Spine ref | Input ref |
|---|---|---|---|---|---|
| 1 | CONTRADICTION | H | Eval matcher: FR-69 matches on overlap (≥1 shared Work Item or Transcript utterance ID, compatible category); AD-6 imposes the exact Signal key (category + full anchor set) on the matcher, and the anchor set has no Transcript utterance IDs | AD-6 | FR-69, FR-50, FR-16 |
| 2 | CONTRADICTION | H | Pack versions: AD-3 says run outputs are written once and never modified; FR-26 deletes intermediate versions after final, FR-24 has the DM edit the .pptx in place | AD-3 | FR-24, FR-26, FR-67 |
| 3 | CONTRADICTION | H | Source-text marking is placed in a PostToolUse hook, but in the Weekly Run code loads the snapshot and builds analyst prompts, so no tool call fires and Transcript text reaches agents unmarked | AD-7, AD-1 | FR-46, G-5, guidelines §2.8 |
| 4 | CONTRADICTION | M | Hooks write to the Error Log and traces (AD-7, conventions), but the dependency diagram allows `hooks → domain` only | AD-2 diagram, AD-7 | FR-45, FR-47, FR-54 |
| 5 | MISSING | H | Eval/run isolation of state: one SQLite per Program plus run history read by the next run; full eval runs 10 weeks × 3 repeats and the held-out seed, which would pollute or reuse the same history | AD-4, AD-3 | FR-73, FR-52, FR-49, FR-50 |
| 6 | MISSING | H | Demo replay mechanics: no rule for how replay wires bootstrap without API keys, whether the SQLite state is part of the recording, or how the DM review (Override, finalisation) is replayed | AD-3, AD-10 | FR-67, FR-26 |

## Detailed findings

### Guardrails G-1..G-8

| ID | Class | Sev | Finding |
|---|---|---|---|
| G-1 | MISSING | M | No check lands "no Signal names or evaluates a person". AD-7's hook and gate lists omit it; AD-6's anchor set (Work Item, Workstream, Milestone, Assumption, Dependency) helps structurally, but Citations carry Speaker IDs and agent prose can still name people. Add a G-1 check (person names from source data vs Signal text/fields) to the gate list, and to FR-48's Slack content check. |
| G-2 | MISSING | M (Phase 2) | AD-7 lists only the "Slack recipient check"; FR-48 also requires a content check (no currency, margin or forecast in Tech Lead messages). Name it, and reuse the G-7 fact classification (see G-7). |
| G-3 | OK | – | Two Keys covered by Speaker ID / Citation checks (AD-7) plus DM-only finalisation and AD-13 "no component sends to Stakeholders". |
| G-4 | MISSING | L | AD-4 lists Overrides but not the two other "like an Override" records: justified number mismatches (FR-27) and DM justifications of unverified Claims (FR-40). Add them to the append-only list so the readiness check and Run Report read one source. |
| G-5 | OK / see #3 | – | Error Log and checks-first land in AD-4/AD-7; marking gap under FR-46. |
| G-6 | OK | – | Alert rule (critical path + 1.5× or blocked Dependency, cap 3) is domain logic with thresholds in config (AD-7, AD-11). |
| G-7 | MISSING | M | FR-42 defines internal financials as named fields plus "any number that equals one of those values (to rounding)". AD-5's fact has ID, value, unit, source refs but no sensitivity class. Add a fact attribute (internal / client-safe) so the client-safe check, the G-2 Slack check and renderers use one classification. |
| G-8 | OK | – | AD-5 is a stronger form of guidelines §2.2. Note for stories: FR-12 (LLM proposes likelihood/impact, code bands) and FR-11 rule-based defect detection fit AD-5 without change. |

### NFR-1..8

| ID | Class | Sev | Finding |
|---|---|---|---|
| NFR-1 | MISSING | M | "Common data model" is not located. The addendum's candidate is one MCP server per source exposing the same tool contract; the spine has SourcePort and AD-8 domain models but does not say who owns the MCP tool contract (schemas) that every future connector must implement, or that the copilot's domain models are that contract. State it in AD-3 or a new AD, otherwise `mcp_delivery_data` and `delivery_copilot.domain` will define Work Item twice. |
| NFR-2 | MISSING | L | Per-connector enable/disable is in config (AD-11), but the addendum's per-run connector health and completeness report (input to the data-gap notice) has no home in SourcePort. |
| NFR-3 | OK | – | AD-11. |
| NFR-4 | OK | – | Conventions (Errors row), FR-44 graceful stop via token-budget hook. |
| NFR-5 | OK | – | AD-8. |
| NFR-6 | OK | – | AD-11, gitleaks, CI secrets. |
| NFR-7 | MISSING | M | Scale headroom (a few thousand Work Items, ~10 Transcripts/week) is not addressed. AD-1 "load snapshot → analysts" implies the snapshot goes into context; with FR-44's 0.5–1M input-token assumption, the spine should say what reaches each analyst (Fact Registry + filtered slices + query tools) rather than the whole snapshot. |
| NFR-8 | OK (Phase 2 seam partial) | L | AD-13. But FR-30/FR-31 button actions and threads need a long-running Slack listener (e.g. Socket Mode) that the structural seed (CLI-only laptop) does not show. Name the Phase 2 bot process as a seam; AD-4 already anticipates its concurrent writes. |

### Named topics

| Topic | Class | Sev | Finding |
|---|---|---|---|
| FR-24 vs AD-3 | CONTRADICTION | M (Phase 2) | FR-24: the DM edits the .pptx directly and the copilot re-reads it as a new version. If she edits the file in the run folder, AD-3's "never modified" breaks. Spine needs a rule: the DM edits a working copy outside the immutable set (or a designated `review/` area), and ingest writes the next numbered version. FR-24's "never overwrite a manual edit without asking" also needs that working-copy concept. |
| FR-26 vs AD-3 | CONTRADICTION | H | FR-26: after the DM confirms final, intermediate versions are deleted; final, send copy and edit log are kept. AD-3: every pack version is written once and never modified. Either (a) intermediate versions live in a review area that is not part of the immutable run output and is purged on final, or (b) AD-3 states the one sanctioned deletion. Also affects FR-67: replay cannot show intermediate versions, only the edit log. |
| FR-46 | CONTRADICTION | H | See #3. Marking must happen in the code that assembles analyst inputs (and in the Follow-up Run's tool results), as a domain function the pipeline calls, with the hook as the second path for tool reads. Also not landed: a flagged injection becomes a category 7 Signal and an Error Log entry. |
| FR-62 | OK-DEFERRED | L | Real-data readiness is a docs deliverable (F9) and Deferred covers "real client data handling". Note for later: AD-4 "never deleted" and AD-3 "never modified" will collide with log retention and erasure duties FR-62 names; AD-9's free-tier Mistral judge is acceptable only with synthetic data (FR-51 note). Worth one line in Deferred so nobody reads append-only-forever as a settled real-data policy. |
| Phase 1/2 split | MISSING | M | Spine claims "Phase 2 seams named", but two are not: (1) the Critic agent (FR-41) has no step in AD-1's fixed pipeline (between merge/gate and render?) and no model role in AD-9; (2) the Slack listener process (NFR-8 row). Standing Rules (F6) are mapped. FR-23's conversational editor is also an LLM loop that AD-1 ("no other flow uses a free-running orchestrator") and AD-9 do not name; it is Phase 1. |
| Demo replay | MISSING | H | See #6. FR-67: offline, no API keys, clean clone, < 3 min, replays Run Reports, a Follow-up Run, the DM review with an Override and finalisation, on a simulated clock; outputs labelled as recorded. Spine says only "demo replay reads these folders". Missing: whether the per-Program SQLite (Overrides, history) is recorded and committed, how bootstrap wires a no-network replay (recorded LLMPort/TracePort or pure artifact playback), how review interactions are captured for replay, and the "recorded" label. |
| Held-out seed | MISSING | M | AD-12 says the held-out seed runs only after prompts are frozen, but not how: where held-out data and its answer key live (AD-3 says generated source data is committed, so the dev agent and author can read it during prompt work), and what "frozen" means (prompt-file hash or git tag recorded in the eval report, FR-55 side-by-side). Also the AD-12 storyline-string CI check must cover both seeds' answer keys. |
| Error Log | CONTRADICTION (structural) | M | See #4. Also FR-45 fields (type, source, run, who found, check vs person) and the DM's "report a miss" CLI command are story-level and fine. |
| Run history | MISSING | H/M | (a) See #5: eval repeats and seeds need isolated state (state DB per eval run or per (seed, run-set)). (b) Two homes: Fact Registry and Signals are in the run folder (AD-3) and run history is in StatePort (AD-4); spine should say which one the next run reads (StatePort) and that run folders are an export. (c) "Until the evidence changes" (FR-73, AD-6 carry-over) is undefined; with exact-key identity, adding one Work Item to a Signal's references closes the old Signal, drops its Override and opens a "new" one. |
| Signal identity vs FR-69 | CONTRADICTION | H | See #1. FR-69: same storyline reference (≥1 shared Work Item or Transcript utterance ID), compatible category, week ≤ run week. AD-6: matcher uses the exact key; anchor set has no utterance IDs, so transcript-only Scope Creep Signals have an empty or Workstream-only anchor. Either let the matcher use its own overlap rule (and drop "used for the eval matcher" from AD-6) or extend the anchor set and define the overlap rule as a domain function. Same brittleness affects week-to-week status, which feeds detection lead time (FR-50). |
| Follow-up Run outputs | MISSING | L | FR-10 says the answer is attached to the Weekly Run it belongs to; FR-17 says Follow-up Runs write a Run Report; FR-47 limits writes to the "current run's output folder". Spine should say whether a Follow-up Run gets its own folder linked to the Weekly Run (fits AD-3) or appends to it (breaks "written once"). |

### Other inputs

| Input | Class | Sev | Finding |
|---|---|---|---|
| FR-55 / FR-54 | MISSING | L | Every number in the eval report links to its eval run and trace: run folders should record trace IDs (TracePort) so the link exists without Langfuse lookups. |
| FR-53 spend caps per eval layer | OK-DEFERRED | L | Token budget lands in hooks; per-layer eval caps belong to the eval runner story. |
| FR-37 rule register | MISSING | L (Phase 2) | `rules.md` vs append-only SQLite rule versions: state that `rules.md` is generated from StatePort, not a second source. |
| FR-47 write guard | OK | – | Hooks guard write path and answer key (AD-7); renderers (code) write outputs, so agents may need no write tool at all, which is simpler. |
| FR-44 / AD-9 | OK | – | Per-role models and effort; addendum's "smoke eval on Haiku" fits config-per-role. |
| Guidelines §3 `config/` package | OK | – | Spine layers omit a `config` package; conventions put env reads in `bootstrap`. Guidelines say the architecture overrides §3, but the first story should state where config models live (domain vs bootstrap). |
| Guidelines §5 coverage, test-first | OK | – | Process rules in guidelines bind directly; no AD needed. |
| Addendum: Agent SDK mechanisms | OK | – | Subagents, Skills, hooks, MCP and in-process deterministic tools all land (AD-1, AD-5, AD-7, AD-12). Addendum maps Citation checks to PostToolUse; AD-7 moves them to the gate, which is a deliberate and better choice. |

## Lands cleanly

AD-1 (FR-9, FR-10, FR-71), AD-2 (guidelines §2.3), AD-5 (G-8, FR-13–15, FR-42 safety net), AD-8 (NFR-5), AD-9 (FR-51 judge family, FR-52 re-run rule), AD-10 (FR-1 reproducibility, FR-35 simulated clock), AD-11 (NFR-3, NFR-6, FR-43), AD-12 (FR-53 storyline-string check, FR-71 Skills as files), AD-13 (NFR-8, §5 non-goal "never sends to Stakeholders"). Deferred list covers EV crediting rule, pptx template, real connectors, hosting.
