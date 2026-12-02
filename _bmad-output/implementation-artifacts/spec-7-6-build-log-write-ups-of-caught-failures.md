---
title: 'Story 7.6: Build-log write-ups of caught failures'
type: 'feature'
created: '2026-12-02'
status: 'done'
baseline_revision: '53f35b153162c7ae3b3c09c85a4e4d367d19b2be'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-7-context.md'
  - '{project-root}/docs/build-log.md'
warnings: ['oversized']
deferred:
  - summary: >-
      "The reference case" may mean a specific case inside the AMO blueprint; the build log credits the blueprint itself.
    evidence: |-
      The blueprint is not in the repository and has no public URL in the research files, so its case could not be named or cited. Settle by the owner naming the case and its public source.
    location: >-
      docs/build-log.md (Failure catalogue, Credit)
    severity: medium (unverified)
  - summary: >-
      No committed real-run Error Log entry or trace backs write-ups 2 and 3.
    evidence: |-
      Run folders and the state database are local and not committed; readable public traces are Story 7.5.
    location: >-
      docs/build-log.md (Caught failures)
    severity: low
---

<intent-contract>

## Intent

**Problem:** `docs/build-log.md` has rows for only 7 of the 37 finished stories, and no write-up of a caught failure or failure catalogue, so a hiring manager (UJ-4) cannot see how real failures were caught during the build (FR-70).

**Approach:** Extend `docs/build-log.md` with an entry per finished story and the two fixes (asked, built, what review or tests caught), write-ups of the Tax API misattribution case and three other real caught failures, and a failure catalogue table where every countermeasure links to the rule, test or acceptance criterion that enforces it. Every claim is taken from the spec triage logs and git history listed in this spec.

## Boundaries & Constraints

**Always:**
- Edit only `docs/build-log.md`. Keep the existing intro and the existing timeline table rows unchanged in substance; add a Story 7.6 timeline row in the same format.
- One entry per finished story: 1.1–1.9, 2.1–2.9, 3.1–3.9, 4.1, 4.2, 4.4, 5.1, 5.8, 6.1–6.3, 7.3, 7.4, plus the two fixes (storyline planting, eval scoring). Each entry: asked, built, caught (with the review count line in short form, e.g. "37 findings: 0 high, 5 medium, 21 low, 11 false"), and a relative link to the story's spec.
- Write-ups (each: what happened, how it was caught, the fix, links to the proving tests/spec, and what is still not proven): (1) Tax API misattribution; (2) strict output schema `discriminator` refused by the CLI on the owner's first real run; (3) swallowed error reason on the second real run; (4) eval undercounting fixed by "One rule for both" (one shared anchor is enough to link).
- Failure catalogue table with at least the seven modes from the epic: false-Green dashboard from an ID collision; a guess passed on as a fact; generated fields with no source; self-checking; a result overwritten by a document of the wrong type; unprovable savings; polished text with no substance. Each row: what goes wrong, this system's countermeasure, a link to the enforcing test/rule/AC, and outside evidence only where a public URL is in the repository's research files or docs (listed in Design Notes). Say plainly where a countermeasure is not built (cross-family judge, Story 4.3).
- Credit the reference case: the catalogue's framing comes from the AMO blueprint the owner reviewed on 2026-11-30 (see epics Story 7.6 AC and commits 7a4ac1a, 6a3c9e5). Do not invent its authors, URL or contents.
- Links are relative from `docs/` (e.g. `../tests/...`, `../_bmad-output/implementation-artifacts/spec-...md`, `operating-model.md#5-business-case`) and every one must resolve. Commits are cited as short hashes in plain text, not links.
- Roles, never personal names (the PRD personas are written as "the DM", "the Tech Lead"). Plain, short English; no filler. PRD glossary terms.
- Be honest about status: the misattribution is caught by the gate in tests on the seeded week-7 fixture; it has not yet been measured in a three-run eval on a real model (Story 7.2). The owner's real run was week 5, which does not contain the trap.

**Never:**
- No code, test, config or other doc changes. Do not edit `sprint-status.yaml`.
- No real names, client data, local folder paths, or the owner's career figures. No API cost figures other than the one recorded in the 3.8 spec for the owner's run (USD 0.1743, synthetic data).
- No outside figure without a public URL from the list in Design Notes; omit the diarization figures (no URL in the repo).
- Do not call the fix "one-anchor rule" as if that were the spec's term; the owner decision is named "One rule for both".

</intent-contract>

## Code Map

- `docs/build-log.md` -- the file to extend; existing timeline table (2.4, 2.5, 3.1, 3.2, 3.3, 7.3, 7.4 rows).
- Specs: `_bmad-output/implementation-artifacts/spec-<n>-*.md` (filenames in Design Notes) -- Review Triage Log count lines are the source of each "caught" line.
- Tax API trap: `docs/storylines/phase-1-storyline-scripts.md` (SL-6); `src/mcp_delivery_data/storylines/tax_api.py`; seed-42 week 7, meeting TR-07-3: U05 Process Owner (client, P-002) speaks about tax "by Wednesday" just before U06, the Integration Architect (integrator, P-018) quote "If the Tax API gateway isn't up by Wednesday, we're stuck."; answer key anchors Work Item INT-874 and TR-07-3-U06 only, detection week 7. The decoy is deliberately not anchored (spec 1.7 L164).
- Tax API tests: `tests/mcp_delivery_data/test_answer_key_writer.py` `test_tax_api_issue_and_signal_anchor_the_quote_not_the_decoy`; `tests/mcp_delivery_data/transcripts/test_transcripts.py` `test_tax_api_quote_follows_the_decoy`; `tests/delivery_copilot/domain/test_claim_checks.py` `test_the_tax_api_misattribution_fails_speaker_ids_match`; `tests/delivery_copilot/application/test_verification_gate.py` `test_the_tax_api_misattribution_is_sent_back_and_kept_unverified` (MAX_REVISIONS = 2, three wrong_speaker Error Log entries, "still failing after 2 revisions"); `tests/delivery_copilot/bootstrap/test_bootstrap_verification_gate.py` `test_a_misattribution_repeated_on_both_revisions_is_shown_unverified` and `test_a_misattribution_fixed_on_the_first_revision_is_shown_verified`; eval scoring `evals/attribution_scoring.py`, `tests/evals/test_attribution_scoring.py` (caught / slipped / not checkable outcomes). Check: `src/delivery_copilot/domain/claim_checks.py` `speaker_ids_match`; gate `src/delivery_copilot/application/verification_gate.py`.
- Schema bug (commit 76ebb3b, spec 3.8 "Follow-up fix 2026-12-01: CLI refused the output schema"): first real run of week 5 failed every analyst before any model call (no cost): the CLI checks `--json-schema` strictly and refused Pydantic's OpenAPI `discriminator` keyword on the Citation union. Fix `src/delivery_copilot/adapters/output_schema.py` `strict_output_schema`, sent for every role; Pydantic still validates the reply against the full model. Tests `tests/delivery_copilot/adapters/test_output_schema.py`: `test_each_analyst_schema_sent_is_strict_standard_json_schema`, `test_the_pydantic_schema_itself_holds_the_keyword_the_cli_refused`, `test_every_role_including_the_support_verifier_gets_the_strict_schema`. Lesson: fakes accepted the schema; only the real CLI refused it.
- Swallowed reason (commit 29cd2d7, spec 3.8 "Follow-up fix 2026-12-01: a failed call says why"): second real run failed all three analysts within a second; log said only `LLMCallError`, page "Failed: the agent call did not complete". Fix: one redacted reason line (secrets, name pools, home folders hidden, cut to 600 chars) on `LLMError.detail` to the warning log, one `agent_call_failed` Error Log entry per failed call, and the page notice. Tests `tests/delivery_copilot/adapters/test_llm_claude_sdk_failure_detail.py`, `tests/delivery_copilot/bootstrap/test_bootstrap_failed_call_reason.py` `test_a_rejected_call_shows_its_redacted_reason_in_log_error_log_and_page`. Error Log contract `src/delivery_contracts/error_log.py`. Then the cause (an invalid key) was diagnosed and the successful run 05-20261201T210058Z completed (spec 3.8 "Owner real run (2026-12-01)": 3 analysts, 26 s, USD 0.1743, 5 code Signals, 9 after merge, seeded keyword injection flagged).
- Eval undercount (`spec-fix-eval-scoring.md`; commits 5f64e00, 877570e): Story 4.1 eval scored "1 of 6 on time, precision 0.40, 28 false positives" because (1) the overspend Signal was anchored to the Workstream only and could never link to SL-1's expected Signal with Work Item anchors, and (2) category 7 Signals that matched data defects counted as false positives. Owner decision "One rule for both": product and answer-key generator anchor overspend to the Workstream plus Work Items at local burn (hours ≥ 1.5× Estimate); one shared anchor is enough to link (D2); a defect-matched Signal leaves the precision denominator. Result: 2 of 6 on time, precision 1.00 (23 of 23), recall 0.13, data defects 24 of 27, 0 false positives (dev seed, code-only Signals). Known gap kept visible: SL-1 detection week does not link on seeds 7 and 99. Tests `tests/evals/test_scoring.py` (`test_a_signal_that_flags_a_data_defect_is_not_a_false_positive`, `test_defect_matched_signals_leave_the_precision_denominator`), `tests/evals/test_overspend_anchor_agreement.py`, `tests/evals/test_eval_dev_seed.py`.
- Catalogue enforcement links (all verified to exist):
  - ID collision: `src/delivery_copilot/domain/id_collisions.py`; `tests/delivery_copilot/domain/test_id_collisions.py` `test_two_work_items_with_one_id_stop_the_run`; `tests/delivery_copilot/application/test_weekly_run.py` `test_an_id_collision_stops_the_run_before_any_run_folder`. Missing data: `src/delivery_copilot/domain/rag_gate.py`, `tests/delivery_copilot/domain/test_rag_gate.py`, `tests/delivery_copilot/bootstrap/test_bootstrap_analysts.py` `test_a_turned_off_finance_source_makes_workstream_rag_cannot_assess`.
  - Guess as fact: `tests/delivery_contracts/test_analyst_output.py` `test_a_fact_without_a_citation_is_invalid`; `tests/delivery_contracts/test_raid.py` `test_a_risk_description_stated_as_fact_without_a_citation_is_invalid_output`.
  - Fields with no source: `tests/delivery_copilot/domain/test_claim_checks.py` `test_an_unknown_citation_fails_citations_exist`, `test_a_quote_said_nowhere_fails_as_a_wrong_citation`; numbers `src/delivery_copilot/domain/number_checks.py`, `tests/delivery_copilot/domain/test_number_checks.py` `test_a_literal_number_fails_naming_its_location`, `test_an_unknown_fact_citation_fails`; Follow-up numbers `tests/delivery_copilot/domain/test_query_session.py` `test_the_ranking_registers_every_number_as_a_fact`.
  - Self-checking: deterministic checks in code (`claim_checks.py`, gate); judge from another model family `docs/adr/0004-judge-from-another-model-family.md` — accepted, not built (Story 4.3).
  - Wrong-type overwrite: `tests/delivery_contracts/test_boundary.py` `test_wrong_type_is_quarantined_with_field_path`; `tests/delivery_copilot/adapters/test_run_store_files.py` `test_an_existing_final_folder_is_never_overwritten`, `test_final_files_are_read_only`; collision is "a blocking error, never an overwrite" (test above); write guard `tests/delivery_copilot/domain/test_guards.py` `test_strings_that_escape_the_run_folder_fail`, `test_protected_segments_fail_even_inside_the_run_folder`.
  - Unprovable savings: `docs/operating-model.md` sections "5. Business case" (`#5-business-case`) and "6. Time-baseline protocol" (`#6-time-baseline-protocol`): net hours = frequency × (time now − time with the copilot − review time) − upkeep; zero or negative net hours is a cost.
  - Polished text with no substance: gate marks failing Claims "Unverified: <reason>", never drops them (bootstrap gate test above); eval scores against the answer key by code (`tests/evals/test_eval_dev_seed.py`).
  - Optional extra rows (also enforced): prompt injection in source text (`tests/delivery_copilot/domain/test_injections.py` `test_a_keyword_injection_fails_the_check_naming_its_patterns`; the keyword-free injection is only reported, not flagged — spec 4.2 deferral); agent acting outside its lane (`test_guards.py` `test_a_tool_that_could_reach_people_is_refused`, `test_unmeasured_spend_fails_closed_whatever_the_amount`); silent Override (`tests/delivery_copilot/domain/test_override_commands.py` `test_a_missing_or_blank_reason_is_refused`).

## Tasks & Acceptance

**Execution:**
- `docs/build-log.md` -- keep the intro and the timeline table; add a Story 7.6 timeline row; add sections in this order: "Story entries" (table: Story, Asked, Built, Caught by review or tests, Spec), "Caught failures" (four write-ups), "Failure catalogue" (table plus credit line), "Sources" (public URLs used) -- FR-70, Story 7.6 ACs.

**Acceptance Criteria:**
- Given `docs/build-log.md`, when read, then it has an entry for each of the 37 finished stories and the two fixes, each stating what was asked, what was built and what review or tests caught, with counts matching the spec triage logs.
- Given the "Caught failures" section, when read, then it has the Tax API misattribution write-up and at least one other, each linking to the tests and spec that prove it, and each claim matches the spec text and the commits named.
- Given the failure catalogue, when read, then it lists at least the seven named failure modes, each with a countermeasure and a link to its enforcing test, rule or AC, says which are not built, credits the AMO blueprint, and every outside figure has a public URL from the repository's research files.
- Given every relative link in the file, when resolved from `docs/`, then the target exists (and `#anchor` targets exist as headings).
- Given the file, when searched, then it holds no personal names, local paths, client data or career figures.

## Spec Change Log

## Review Triage Log

### 2026-12-02 — Review pass
- verdicts: 29 findings — high 0, medium 7, low 18, false 2, maybe-false 2 (layers: Blind Hunter 14, Edge Case Hunter 1, Verification Gap 0, Intent Alignment 5 divergences, Accuracy audit 9 non-confirming items; confirmations not counted)
- findings:
  - `[low]` `[patch]` (blind 1) planting-fix bracket implied the 3 notes were inside the 13 false — reworded "(3 more notes counted as false)".
  - `[medium]` `[patch]` (blind 2) "four real failures" though write-up 1 is a planted trap proven only in tests — timeline row and section intro now say one planted trap plus three real failures.
  - `[low]` `[patch]` (blind 3) eight Built cells only pointed to the timeline or write-up — each now states what was built.
  - `[medium]` `[patch]` (blind 4) real-run write-ups link no Error Log entry, trace or scorecard — added a note that run folders, the Error Log and `result.json` live in the uncommitted local `runs/` folder; traces are Story 7.5; tests and specs are the committed evidence.
  - `[low]` `[reject]` (blind 6) add a "proven how" column to the catalogue — new structure for a cosmetic gain; the not-built and not-measured rows are now labelled.
  - `[medium]` `[patch]` (blind 7) "Unprovable savings" read as enforced though no baseline was measured — added "Written, not measured".
  - `[low]` `[patch]` (blind 8) "Self-checking" linked no test — added `test_claim_checks.py` and `test_verification_gate.py`.
  - `[low]` `[patch]` (blind 9) recall 0.13 unexplained — added 23 of 176 expected Signals, no model calls, code-raised Signals only (spec-fix-eval-scoring L242, spec-4-1 L185 "$0.00").
  - `[low]` `[reject]` (blind 10) time cost missing — pre-existing intro and empty Time column in every earlier row; no time data recorded in the specs.
  - `[low]` `[reject]` (blind 11) human decisions scattered in the Story table — stylistic; decisions stay in the timeline's Human decision column.
  - `[low]` `[patch]` (blind 12) "crashed build" unclear — reworded from spec-3-8 L29 and L152.
  - `[low]` `[patch]` (blind 13) three `wrong_speaker` entries unexplained — added "one for the first answer and one per revision".
  - `[medium]` `[patch]` (blind 14) rows 2.5, 4.1 and the eval fix told public readers personal data had been committed (still in history) — clauses removed; flagged to the owner.
  - `[low]` `[patch]` (edge 1) 7.3 listed as finished but `review` in sprint-status — intro and row now say in owner review.
  - `[maybe-false]` `[defer]` (intent) no runtime Error Log entry or trace linked — grouped with blind 4 for the patch; a committed real trace needs Story 7.5.
  - `[maybe-false]` `[defer]` (intent) "the reference case" may mean a specific case inside the AMO blueprint, not the blueprint — the blueprint is not in the repository; settle by the owner naming the case and its public source.
  - `[low]` `[reject]` (intent) two catalogue modes mapped to this system's nearest mechanism — the AC asks for "the countermeasure in this system"; outside evidence marked "None cited" where no public URL exists.
  - `[false]` `[reject]` (intent) per-story entries in a new table rather than the timeline — the timeline rows are kept unchanged; the AC sets no format.
  - `[false]` `[reject]` (intent) link and privacy claims not verified — 94 links checked by script in review; privacy grep clean.
  - `[medium]` `[patch]` (accuracy 1) 2.3 "agents cannot set `signal_id`" was a rejected finding (spec-2-3 L106) — replaced with the patched `assign_signal_id` crash (L102).
  - `[low]` `[patch]` (accuracy 2) 1.5 Built said RAID — now Master Data tables, SKUs, SKU-to-UAT map, Assumptions, Dependencies.
  - `[medium]` `[patch]` (accuracy 3) "a Signal crediting the Process Owner gets no credit" wrong under D2 (INT-874 links) — now only a Signal anchored to the decoy alone gets none; attribution scored separately.
  - `[low]` `[patch]` (accuracy 4) eval outcomes per attempt, three listed — now per run, six outcomes (evals/attribution_scoring.py L28-38).
  - `[medium]` `[patch]` (accuracy 5) diagnosis credited to the reason line — spec-3-8 L241: bundled CLI, owner re-entered the key.
  - `[low]` `[patch]` (accuracy 6) "How it was caught" for the eval undercount inaccurate — now 2.4 deferred finding, 4.1 scorecard notes, first-fix high finding on seeds 10, 21, 30.
  - `[low]` `[patch]` (accuracy 7) "one shared anchor is enough (D2)" overstated — now "one shared Work Item anchor, under the unchanged D2".
  - `[low]` `[patch]` (accuracy 8) "maybe-false where non-zero" vs printed zeros — reworded.
  - `[low]` `[patch]` (accuracy 9) injection row links no test for the "marked untrusted" claim — added `test_untrusted_text.py`.
  - `[low]` `[patch]` (blind 5) 7.3 listed as finished while in owner review — same root cause as edge 1; fixed with it.

## Design Notes

Outside sources allowed (URL present in repo research files or docs):
- Keil et al. 2014, MIT Sloan Management Review: status reports biased about 60% of the time, mostly optimistic — https://sloanreview.mit.edu/article/the-pitfalls-of-project-status-reporting
- Tang et al., TofuEval, NAACL 2024: 14.7%–24.0% of meeting summaries contain a factual error; GPT-4 as factuality judge 64–75% balanced accuracy — https://aclanthology.org/2024.naacl-long.251
- Liu et al. 2023: only 51.5% of generated sentences fully supported by their citations; 74.5% citation precision — https://arxiv.org/abs/2304.09848
- Panickssery et al., NeurIPS 2024: LLM judges recognise and favour their own outputs — https://arxiv.org/abs/2404.13076
- METR 2025: experienced developers 19% slower with AI while believing they were 20% faster — https://metr.org/blog/2025-07-10-early-2025-ai-experienced-os-dev-study/
- Dillon et al. 2025: Copilot in 66 firms, about 2 hours/week less on email, no broader change — https://arxiv.org/abs/2504.11436

Per-story digest (counts: total; high, medium, low, false, maybe-false). Spec filenames are `spec-<id>-<slug>.md` in `_bmad-output/implementation-artifacts/` (list with `ls`).
- 1.1 scaffold (uv, Ruff, mypy strict, pytest, import-linter, pre-commit, gitleaks, CI). No count line (24 triage rows). Caught: only the domain layering rule was proven to fail when broken (now one planted violation per contract, 11); copilot could import `evals` (answer key) — new contract; domain coverage gate passed when no path matched.
- 1.2 data model + quarantine validator. Pass 1: 36; 1,16,16,3,0 → sent back (bad spec: models missed data later stories need); loop 1: 36; 0,4,29,3,0. Caught: raw quarantined record leaked through `model_dump()`; empty source name crashed batch; money accepted negatives.
- 1.3 seeded structure. 44; 0,7,30,7,0. Milestone forecast used largest single slip so every milestone slipped on every seed; estimates unrelated to hours; duplicate titles looked like false duplicates.
- 1.4 finance data. 35; 0,3,27,5,0. ETC/VAC/forecast margin rounded twice; milestone payments/penalties never cross-checked; TCPI computed past budget.
- 1.5 context data. 23; 0,1,15,7,0. Readiness could finish after UAT start with the Assumption still Open; repeated SKU descriptions.
- 1.6 storylines + answer key. 61; 0,14,35,12,0. SL-1 could be "detected" before its start week; planted bugs with Estimate 0; hours-after-close never planted on seeds 20 and 36.
- 1.7 transcripts + traps. 42; 1,4,29,8,0. `Snapshot.transcripts` defaulted to empty (silent no-Transcripts); injection planted in same meeting as the contradiction. High deferred: re-review found ~6% of seeds could not be generated → fix below. Owner approved meeting wording.
- Fix storyline planting. 28; 0,1,11,13,0. 91 of seeds 0–1499 failed; now all 1500 generate; full sweep now checks storyline scripts on every seed.
- 1.8 seed variability. 40; 0,6,21,6,0. No pass rate measured (now 40 of 60 sampled seeds); held-out guard missed non-digit seed folders.
- 1.9 MCP server (7 read-only tools, answer key refused). 29; 0,2,18,9,0. Contract tests encoded this server's own wording; stdio run had no timeout; answer-key guards case-sensitive on macOS.
- 2.1 config + `copilot run`. 37; 0,5,21,11,0. Broad `except` hid bugs as data gaps; ValidationError could echo input; unbounded thresholds.
- 2.2 Run Report page. 33; 0,7,19,6,1. Failed render left a folder with no page (now render first); every dataset marked incomplete.
- 2.3 Signal identity + link function. 19; 0,1,10,7,1. Duplicate Citations inflated evidence; agents cannot set `signal_id`.
- 2.4 Fact Registry, margin, burn, forecast. 41; 0,9,14,14,4. A failing Signal check hid every finance figure; a fact ID collision crashed the run.
- 2.5 EVM + Earned Schedule. 25; 0,4,10,8,3. Finished Workstream got worse SV(t) every week (fixed after owner review); a local path with the owner's first name was committed in the spec and removed.
- 2.6 contingency. 26; 0,4,9,10,0. Week-8 page and Signal list never rendered in tests.
- 2.7 risk matrix + RAID. 24; 0,4,13,7,0. On-time Milestone rated lower than none; missing contract value silently lowered level; half-even rounding showed 0.25% as 0.2%.
- 2.8 data defects + ID collisions. 34; 0,4,24,6,0. Collision check never run on seed weeks 1–10 (now all pass); Done→Reopened→Reopened counted twice.
- 2.9 finalise + trends. 41; 0,9,22,5,5. Earlier week could be finalised after a later one; `final/fact-registry.json` dropped sources.
- 3.1 LLMPort. 41; 0,14,15,4,8. "No network" not enforced in tests (now a session guard); corrupt record file escaped raw.
- 3.2 guarded calls. 33; 1,8,10,8,6. High: hook denied the CLI's own `StructuredOutput` tool, so every real call would fail; unknown-cost calls counted as free (now fail closed); camelCase `sendEmail` passed.
- 3.3 traces/redaction. 51; 0,21,17,9,4. Secret under a credential-named key not redacted; unseparated phone numbers leaked; tracing could stop a run.
- 3.4 untrusted text + injections. 29; 0,7,17,5,0. False positives ("prompt payment discount"); unterminated marker look-alike survived.
- 3.5 Risk Analyst + RAID Skill. 43; 0,11,27,5,0. The model chose the Signal level (breaks G-8) — code now sets it. Owner approved rubric.
- 3.6 Finance Analyst. 39; 0,14,20,4,1. Digits inside quotes bypassed G-8; any ID-shaped token (`EUR-1200`) was allowed.
- 3.7 Scope Analyst. 30; 0,3,20,7,0. Unjudged reopened Work Item vanished from page; "Test" matched inside "testing".
- 3.8 parallel analysts + merge. 33; 0,4,21,3,0. Merge could move a code Signal's ID to an analyst Signal; plus the two real-run fixes (write-ups).
- 3.9 verification gate. 34; 0,5,12,2,1. Unverified Claims showed person names (now masked); a revision removing every Citation passed as verified.
- 4.1 eval runner. 38; 0,1,12,21,4. Spend could pass cap by one run; `result.json` held absolute local paths with the user's name (now relative).
- 4.2 trap + detail scoring. 39; 0,4,22,11,2. Unknown true speaker scored as a pass (now "not checkable").
- 4.4 smoke eval. 31; 0,0,19,6,0. Uncheckable injections counted as 0 instead of no value.
- 5.1 Overrides. 31; 0,5,19,7,0. Simulated clock could let an older Override win (now recording order); false positive did not lapse on Risk Score change.
- 5.8 report misses. 37; 0,5,21,5,6. A failing state read lost `result.json`.
- 6.1 query tools. 29; 0,8,14,4,3. Same fact ID twice in one batch silently dropped; Pareto share could exceed 100%.
- 6.2 Follow-up orchestrator. 32; 0,9,13,3,7. Follow-up ID clash found only after the model was paid; truthy `run_in_background` passed the hook.
- 6.3 Follow-up eval. 32; 0,7,15,10,0. Non-Copilot errors crashed the eval and lost `result.json`; Follow-up cost missing from Spend.
- 7.3 operating model. 47; 1,13,25,8,0. High: misquoted source on the G-4 reason. Owner review pending.
- 7.4 ADRs. 24; 0,8,10,6,0 (corrected in 79cfe80). ADR 0005 described the unbuilt MessagingPort in present tense.
- Fix eval scoring: three passes — 27; 1,2,11,11,2 / 34; 0,0,13,14,7 / 23; 0,3,12,5,3. A real name in a public doc was caught.

## Verification

**Commands:**
- `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run lint-imports`, `uv run pytest` -- expected: all pass (no code changed).
- A link check: for each relative link in `docs/build-log.md`, the target exists from `docs/`; `#anchors` match headings -- expected: zero missing.

**Manual checks (if no CLI):**
- `grep` the file for local paths (`/Users`), and confirm no persona or real names appear.

## Auto Run Result

Status: done

**Summary.** `docs/build-log.md` now has an entry per finished story (37, with 7.3 marked in owner review) and the two fixes, four caught-failure write-ups (the Tax API planted trap, proven in tests; three real failures: the CLI refusing the `discriminator` schema, the swallowed error reason, the eval undercount), a failure catalogue of ten modes with enforcing links and cited outside evidence, a credit to the AMO blueprint, and a Sources list. A Story 7.6 timeline row was added; earlier rows are unchanged.

**Files changed.**
- `docs/build-log.md` -- story entries, write-ups, catalogue, sources.
- `_bmad-output/implementation-artifacts/spec-7-6-build-log-write-ups-of-caught-failures.md` -- this spec.

**Review.** 29 findings: 21 patched (7 medium, 14 low), 2 deferred (reference case identity; no committed real-run evidence), 6 rejected with reasons in the triage log. An accuracy audit confirmed all 41 verdict lines against the specs, 30 test names, 6 outside figures and their URLs, and the commit hashes.

**Follow-up review recommended:** true -- seven medium entries were patched; the patched wording of write-ups 1, 3 and 4 has not had a second accuracy pass.

**Verification.** ruff format --check (529 files), ruff check, mypy strict (428 files), lint-imports (11 kept), pytest 3908 passed, coverage 99.42%. Link script: 0 broken relative links or anchors. Grep: no local paths, persona or owner names.

**Residual risks.** The AMO blueprint has no public link in the repository; the owner should add one or confirm the credit wording. Committed specs 3.5 and 3.8 (pre-existing, outside `docs/`) contain the owner's first name, and git history holds earlier local paths with it.

