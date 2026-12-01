---
title: 'Story 3.9: Verification gate with revise-then-unverified'
type: 'feature'
created: '2026-12-01'
status: 'done'
baseline_revision: 'aa74884fae441202178511ca7ddebc79fe7370a2'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: [oversized]
deferred:
  - summary: >-
      The gate's outcome is not persisted: run.json and the Program state keep no count of checked, revised or unverified Claims, and a Signal resting on an unverified Claim is stored and continued next week as an ordinary Signal.
    evidence: |-
      unverified_signal_ids lives only in the in-memory RunSignals; state.record_run stores the merged Signals without a mark. Persisting it belongs with finalisation, where FR-27/FR-40 say an unverified Claim blocks the final pack until the DM fixes or justifies it (Epic 5).
    location: >-
      src/delivery_copilot/application/weekly_run.py
    severity: medium
  - summary: >-
      Quotes in single quotes or guillemets are not checked word for word, so a misattributed quote written that way escapes quotes_match.
    evidence: |-
      quoted_spans matches straight and curly double quotes only; single quotes collide with apostrophes. The prompts now require double quotes, and speaker_ids_match still checks every utterance Citation. A model-based support verdict (Story 3.10) is the backstop; would be settled by an eval case using a single-quoted misattribution.
    location: >-
      src/delivery_copilot/domain/number_checks.py
    severity: medium (unverified)
  - summary: >-
      RAG proposals naming a Workstream or Milestone that is not configured or loaded are still shown as proposed (carried from Stories 3.5 and 3.8).
    evidence: |-
      The gate checks Citations, not RAG subject IDs; the spec kept this out of scope.
    location: >-
      src/delivery_copilot/domain/rag_gate.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** Analyst Claims reach the Run Report labelled "Not yet verified": nothing checks that a Citation exists, that a quote matches the cited utterance and its Speaker ID (the Tax API misattribution), that no person is named or evaluated (G-1), and only the Finance Analyst's numbers are checked, by withholding its whole output.

**Approach:** A verification gate in `application`, run in the Weekly Run after merge and link, checks every Claim (each `Statement` and each suspected-injection reason) of each completed analyst with pure domain checks, reusing `no_literal_numbers` and `fact_ids_known`. Failing Claims go back to the analyst that wrote them in one revision call per round (at most 2 rounds), with the failing checks; code puts each revised Claim in place. Claims still failing are kept and shown as unverified with the reason. Every failure writes an Error Log entry and every revision a trace event. If the gate changed anything, Signals are merged and linked again from the gated outputs.

## Boundaries & Constraints

**Always:**
- Checks per Claim, each a pure domain function returning `CheckResult` (AD-7): `citations_exist` (Work Item and utterance Citations are records of the run; `wrong_citation`), `speaker_ids_match` (an utterance Citation's Speaker ID is the utterance's; `wrong_speaker`), `quotes_match` (every double-quoted span is word for word, case and apostrophe style ignored, in a cited utterance or a cited Work Item's title or description, compared unmarked; if it is word for word in another utterance of the week by a speaker the Claim did not cite, `wrong_speaker`, else `wrong_citation`), the reused `no_literal_numbers` (per-step options: Finance keeps quotes and anchor IDs off) and `fact_ids_known`, `no_person_named` (a first or last name of the committed pools, as a capitalised word, quotes included; new type `person_named`) and `no_person_evaluated` (a fixed list of person-judging phrases outside quotes; new type `person_evaluated`).
- Details are code-written: locations, record IDs and Speaker IDs, never the Claim's or the source's text or the matched name.
- Revise loop: up to `MAX_REVISIONS = 2` rounds per analyst. Before each round the run's spend is checked against the cap; at the cap no revision call is made, one `budget_exhausted` entry is written and the Claims stay unverified "not revised: the run's spend cap was reached". A revision call's budget is what is left of the cap shared evenly by the analysts being revised. A revision call that fails, times out or stops is written as for an analyst call and ends that analyst's loop.
- The revision request is the analyst's own request (rebuilt, with the DM request) plus a rule file and a `<claim-revision>` block listing each failing Claim (location, text, Citations, failed checks); look-alike markers are neutralised. Output schema `ClaimRevisionOutput` (location, text, Citations per Claim). Code applies a revision only at a failing location, keeps the Claim's basis, and drops a revision whose result does not validate; a Claim the model left out stays as it was.
- Each failed check of each attempt writes one Error Log entry (found-by = check name, detail naming part, location and attempt). Each revision round records one `revision` trace event naming the attempt, the failing locations and the check names.
- A Claim never disappears: the gated output keeps every location, and `AgentPartResult` carries `unverified_claims` (Claim, failed checks, note) and `revisions`.
- Run Report: unverified Claims are marked inline ("Unverified: <reason>") in RAID, Finance Analyst, Scope and Signals sections; a new "Verification gate" section lists per analyst the Claims checked, revisions made and every unverified Claim with its reason, and says Citation support is not yet checked by a model. The three "Not yet verified ... (Story 3.9)" labels are removed.
- The Finance step's own output checks are removed (AD-7: the gate runs them once); its statements are no longer withheld, and its Signals are merged whether or not their Claims verified.
- A `SupportVerifier` protocol (Story 3.10) is an optional gate argument: its failed results for Claims that passed the code checks join the same revise loop.

**Never:**
- No model-based support verdicts (3.10); no check of RAG subject IDs (kept deferred); no change to code Signals, scoring or merge rules.
- No edit of `sprint-status.yaml`; no real model call; no API key read; no local path in committed files.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Tax API misattribution | week 7 seed 42, Claim quotes U06's words citing `TR-07-3-U06` with Speaker ID `P-002` | `speaker_ids_match` fails, `wrong_speaker` with refs U06, P-002, P-018 | entry per attempt |
| Quote cited to the wrong utterance | quote of U06 citing `TR-07-3-U05`/`P-002` | `quotes_match` fails `wrong_speaker`, naming U06 and P-018 | — |
| Unknown Citation | `WorkItemCitation("INT-999")` not loaded | `citations_exist` fails `wrong_citation` | — |
| Fixed on revision | first output fails, revision fixes it | Claim replaced, verified, `revisions == 1`, one entry, one trace event | — |
| Still failing | fails three times | Claim kept, unverified with reason, 3 entries, `revisions == 2` | — |
| At the cap | spend ≥ cap after analysts | no revision call, `budget_exhausted` entry, Claim unverified with the cap note | — |
| Revision call fails | fake raises `LLMCallError` | `agent_call_failed` entry, Claim unverified | logged |
| All pass | clean outputs | no revision call, nothing unverified | — |

</intent-contract>

## Code Map

- `src/delivery_copilot/domain/number_checks.py` -- reuse `no_literal_numbers`, `fact_ids_known`, `ProseText`, `record_ids`; add a public `quoted_spans(text)` from `_QUOTED`.
- `src/delivery_copilot/domain/untrusted_text.py` -- `unmark` before matching source text.
- `src/delivery_contracts/error_log.py` -- add `PERSON_NAMED`, `PERSON_EVALUATED` (AD-17's list is open: 3.2 and 3.8 added types).
- `src/delivery_contracts/name_pools.py` -- `FIRST_NAMES`, `LAST_NAMES`.
- `src/delivery_copilot/application/agent_steps.py` -- `_call` error mapping (reuse for revision calls), `_build` (make public), `_Recorder`; remove `OutputChecks`/`checks`/`_check`; add `claim_rules` to `AgentStep`.
- `src/delivery_copilot/application/finance_analyst.py` -- drop `check_finance_analyst_output`; step sets Finance claim rules. `domain/finance_analyst_review.py:check_finance_output` removed.
- `src/delivery_copilot/domain/agent_run.py` -- `AgentPartResult.failed_checks` replaced by `unverified_claims`, `revisions`.
- `src/delivery_copilot/domain/run_signals.py` -- `_Outputs.of` finance `checked` gate removed; `_responding` generalised to Signal statements, giving also `unverified_signal_ids`.
- `src/delivery_copilot/application/weekly_run.py` -- after `build_run_signals`, run the gate, rebuild if changed, then the budget record.
- Sections: `raid_analyst_view.py` (`StatementView`, `_statement`), `report_section_scope.py`, `report_section_finance_analyst.py` (withheld path goes), `report_section_signals.py`; templates `sections/{raid,scope,finance_analyst,signals}.html.j2`.
- `src/delivery_copilot/agents/prompts/` -- new `claim_revision.md`; analyst prompts get the quote and G-1 rules if missing.
- Tests: `tests/delivery_copilot/application/test_agent_steps.py`, `test_finance_analyst.py`, `domain/test_finance_analyst_review.py`, `test_run_signals.py`, `test_report_section_finance_analyst.py`, `test_report_section_raid.py`; prompt leakage test `tests/evals/test_prompt_leakage.py`; strict schema test of 3.8.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/error_log.py` -- two error types.
- `src/delivery_contracts/claim_revision.py` -- `RevisedClaim`, `ClaimRevisionOutput`.
- `src/delivery_copilot/domain/claims.py` -- `Claim`, `analyst_claims(output)`, `apply_claim_revisions(output, revisions, locations)`, `UnverifiedClaim`, `ClaimIndex`/`unverified_index(part)`.
- `src/delivery_copilot/domain/claim_checks.py` -- `ClaimRecords.from_snapshot`, `ClaimRules`, the four new checks, `check_claim(claim, records, rules)`.
- `src/delivery_copilot/domain/people_checks.py` -- `no_person_named`, `no_person_evaluated` and the phrase list.
- `src/delivery_copilot/domain/claim_revision.py` + `agents/claim_revision.py` + `agents/prompts/claim_revision.md` -- marked revision block and the revision request.
- `src/delivery_copilot/application/verification_gate.py` -- `SupportVerifier`, `MAX_REVISIONS`, `run_verification_gate(...)`.
- `agent_steps.py`, `finance_analyst.py`, `finance_analyst_review.py`, `agent_run.py`, `run_signals.py`, `weekly_run.py` -- as in the Code Map.
- Sections and templates, new `report_section_verification_gate.py` + `sections/verification_gate.html.j2` (order 125); `docs/run-report-sections.md` and README note.
- Tests mirroring each file, the I/O matrix in `tests/delivery_copilot/application/test_verification_gate.py`, and `tests/delivery_copilot/bootstrap/test_bootstrap_verification_gate.py`: seed 42 week 7 through `run_weekly` with fake analysts carrying the misattributed quote.

**Acceptance Criteria:**
- Given seed 42 week 7 and a fake Risk Analyst whose Claim quotes "If the Tax API gateway isn't up by Wednesday, we're stuck." citing `TR-07-3-U06` with Speaker ID `P-002`, and two revisions that repeat it, when `run_weekly` runs, then the Error Log holds three `wrong_speaker` entries found by `speaker_ids_match`, the trace holds two `revision` events naming that check, and the Run Report shows the Claim with "Unverified" and the reason naming U06 and Speaker ID P-018, in its section and in the Verification gate section.
- Given the same run whose first revision cites `P-018`, then the Claim shows without an Unverified mark, one revision is counted, and one `wrong_speaker` entry exists.
- Given any run with analysts, then no section shows "Not yet verified: the verification gate is not built yet (Story 3.9)."

## Spec Change Log

- 2026-12-01 (review patch, not a loopback): unverified Claims that name a person are masked ("[PERSON]") in the gated output, since G-1 is absolute while FR-40 foresees showing unverified numbers. KEEP: Claims are never dropped; revisions apply by location only.

## Review Triage Log

### 2026-12-01 — Review pass
- verdicts: 34 findings — high 0, medium 5, low 12, false 2, maybe-false 1 (14 intent-alignment readings rejected as descriptive or out of the story's scope)
- findings:
  - `[low]` `[reject]` (intent a2) gate as SDK hooks — AD-7 puts the gate in `application`; hooks are for tool calls only.
  - `[low]` `[reject]` (intent c2) a Claim with no Citation passes — the contract already refuses a `fact` or a Signal without a Citation; inference and hypothesis may be uncited by the shared schema (Story 3.5).
  - `[low]` `[reject]` (intent f2) misattribution as an eval case — code-scored trap cases are Story 4.2.
  - `[low]` `[reject]` (intent h2) revision not shown in Langfuse — the Langfuse adapter already maps `revision` events; no new surface.
  - `[low]` `[reject]` (intent b2) revision is a new call, not the same session — stateless calls by design; the block lists the failing Claims.
  - `[low]` `[reject]` (intent d2) Claims in Drafts — Drafts come with the SteerCo Pack (later epic) and will pass the same gate.
  - `[low]` `[reject]` (intent e2) evaluation check is a phrase list — the model backstop is Story 3.10 and the Critic.
  - `[low]` `[reject]` (intent i2) unverified Claims do not block finalisation — FR-27 is outside this story's AC; recorded with the persistence deferral.
  - `[false]` `[reject]` (intent g) Error Log granularity — "each failure writes an entry"; one per failed check per attempt matches it.
  - `[low]` `[reject]` (intent finance) Finance now shown, marked — the spec's chosen behaviour, required by "never silently removed".
  - `[medium]` `[patch]` (blind 1, edge 8) unverified Claims show person names — G-1 is absolute: unverified Claims failing `no_person_named` now have pool names masked as "[PERSON]" in the gated output (page and stored Signals), note "names masked". Numbers stay visible, marked, as FR-40/FR-27 foresee; their persistence is deferred (frontmatter).
  - `[medium]` `[patch]` (blind 2, edge 1) first check pass outside any try — wrapped; a crash keeps every Claim unverified "not checked: the gate crashed"; test with a raising verifier.
  - `[medium]` `[patch]` (blind 3, edge 2, edge 3) `_outside_quotes` removed quoted words everywhere, empty quotes broke matching — quotes now removed by position (`without_quotes`); tested.
  - `[medium]` `[defer]` (blind 4) single quotes or guillemets bypass the quote check; ellipsis quotes fail — prompts now say double quotes, whole words, no ellipsis; single-quote bypass deferred (frontmatter, unverified).
  - `[low]` `[patch]` (blind 5, edge 4) names in lower case, capitals or emails missed; a quote holding a name can never pass — case-insensitive whole-word match; prompts say paraphrase by role.
  - `[medium]` `[patch]` (blind 6, edge 9) revisions dropped silently; a revision removing all Citations passes as verified — such a revision is dropped; dropped revisions logged as a count. Counting rounds only when the call completed is kept.
  - `[low]` `[reject]` (blind 7) a revision can change an injection's source — a wrong or missing source is exactly what a revision must be able to fix; the new source is checked again.
  - `[medium]` `[defer]` (blind 8, edge 8) gate outcome not persisted; unverified Signals continue as ordinary — needs finalisation rules (FR-27); deferred (frontmatter).
  - `[false]` `[reject]` (blind 9a) code-led Signal marked unverified — the merged Signal carries the analyst member's Citations, so the mark is correct.
  - `[low]` `[patch]` (blind 9b, verification-gap other, edge 12) one index across analysts — lookup now per source part; tested.
  - `[low]` `[patch]` (blind 10, verification-gap gap) missing tests — added: Scope and RAID inline marks, cap between rounds, unmeasured spend, first-pass crash, quote overlap, citation-dropping revision, budget counting revisions.
  - `[low]` `[patch]` (blind 11) plural errors — fixed. Raw fact tokens and code locations in the gate section: rejected low; the inline marks show resolved text next to the row.
  - `[low]` `[patch]` (edge 5) marker neutralising crossed JSON strings — neutralised per string before serialising; tested.
  - `[low]` `[patch]` (edge 6) crash after a revision paired new text with old verdict — assigned only after the re-check; tested.
  - `[low]` `[patch]` (edge 7) round 2 could overwrite round 1's recording — attempt number in the block; tested.
  - `[maybe-false]` `[reject]` (edge 10) "Every Claim passed" for an ungated part — unreachable in production (every completed analyst part comes from a step the gate receives); would need a part without a step.
  - `[low]` `[reject]` (edge 11) `analyst_prose` now unused — kept: public 3.6 helper with its tests; removal is cosmetic.

## Design Notes

- The gate checks analyst outputs, not merged Signals, because a revision must reach the agent that wrote the Claim. It runs after the merge (AD-1 order); when it revised a Claim or left one unverified, the merge runs again on the gated outputs, so Signals and inline marks read one result. Merging is pure and cheap.
- Revising whole Claims by location, instead of re-asking for the whole output, means a revision cannot drop or reorder other Claims: "never silently removed" holds by construction.
- Equal Claim text and Citations give equal check results, so sections find a Statement's verdict by (text, Citations) without carrying locations.
- Error types: `person_named`/`person_evaluated` are added like `agent_call_failed` (3.8); quote misattribution reuses `wrong_speaker`.
- `no_person_evaluated` is a phrase list and catches only plain wording; the model-based verifier (3.10) and the Critic (Phase 2) are the backstop.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage thresholds hold

## Auto Run Result

Status: done

**Summary:** A verification gate now runs in every Weekly Run with analysts, after merge and link. It checks every analyst Claim (each Statement and suspected-injection reason) with pure domain checks: Citations exist, utterance Speaker IDs match, quotes are word for word in a cited source (a quote said by an uncited speaker is `wrong_speaker`), no literal numbers and only known fact IDs (reused from 3.6), no person named from the name pools and no person-judging phrase (new error types `person_named`, `person_evaluated`). Failing Claims go back to their analyst in one revision call per round, at most 2 rounds, within the spend cap; code puts revised Claims in place by location. Claims still failing are kept, shown "Unverified: <reason>" inline and in a new Verification gate section (names masked). Each failed check per attempt writes an Error Log entry; each round writes a `revision` trace event. Signals are merged again from the gated outputs. The three "Not yet verified (Story 3.9)" labels and the Finance step's own checks/withholding are gone. A `SupportVerifier` protocol is the place Story 3.10 plugs in.

**Files:** contracts `claim_revision.py`, `error_log.py`; domain `claims.py`, `claim_checks.py`, `people_checks.py`, `claim_revision.py`, `number_checks.py` (`quoted_spans`, `without_quotes`), `agent_run.py`, `run_signals.py`, `finance_analyst_review.py`, sections RAID/Scope/Finance/Signals and new `report_section_verification_gate.py`; agents `claim_revision.py`, prompts; application `verification_gate.py`, `agent_steps.py`, `finance_analyst.py`, `weekly_run.py`; templates; docs and README; tests for each, incl. `test_verification_gate.py` and `test_bootstrap_verification_gate.py` (seed 42 week 7, Tax API misattribution).

**Review:** 34 findings. Patched 14 rows (medium 4: name masking, first-pass crash, quote stripping, citation-dropping revisions; low 10). Deferred 2 new (persistence of the gate outcome, single-quote bypass) plus the carried RAG subject check. Rejected 17 with reasons (2 false, 1 maybe-false).

**Follow-up review recommended: true.** Four medium entries were patched. Unverified risk: real analyst output has never been through the gate; how often real Claims fail (and the revision cost) is unmeasured, and the case-insensitive name match may flag ordinary words that are also pool names ("wren", "juniper").

**Verification:** ruff format/check clean; mypy strict clean (362 files); lint-imports 11 kept; pytest 3425 passed, 99.46% coverage; `GITHUB_ACTIONS=true` pytest 3425 passed.

**Residual risks:** built code-and-tests together rather than strictly red-first (the implementer did not record red runs); no real model run yet (owner step: run week 7 and look for the Verification gate section); recordings made before this change have no revision calls, so a replayed run that needs a revision marks the Claims "not revised".
