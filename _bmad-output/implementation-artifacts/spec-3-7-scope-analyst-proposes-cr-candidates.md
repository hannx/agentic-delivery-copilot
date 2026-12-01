---
title: 'Story 3.7: Scope Analyst proposes CR Candidates'
type: 'feature'
created: '2026-12-01'
status: 'done'
baseline_revision: '73f312541cbee5668f075bf2dabdc7be7c795c01'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: [oversized]
deferred:
  - summary: >-
      CR Candidate Citations are not checked against the inputs (an invented utterance, Work Item or Speaker ID becomes a numbered CR Candidate).
    evidence: |-
      Only Citation types are checked by the schema; Citation existence and quote/Speaker ID checks are the verification gate (Story 3.9). Until then the section shows "Not yet verified".
    location: >-
      src/delivery_copilot/domain/scope_assessment.py
    severity: medium
  - summary: >-
      CR Candidate IDs are computed at render time and not stored, so Overrides cannot target them yet (AD-16).
    evidence: |-
      assess_scope_analyst_output is called only by the scope section; Story 3.8 merges analyst Signals into the stored Signals, links them across weeks and moves numbering into the merge.
    location: >-
      src/delivery_copilot/domain/report_section_scope.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** Unpriced work hides in meeting talk ("it's just a quick fix"), in Work Items that contradict what was said, and in delivered Work Items reopened for more. Nothing finds it yet, so the DM has no CR Candidates to take to the client (FR-16).

**Approach:** Add a Scope Analyst on top of Story 3.5's shared analyst output schema: code selects its inputs (this week's utterances with Speaker IDs, the Work Items they talk about, Story 2.8's reopened Work Items, approved Change Requests); the analyst proposes phrase and contradiction CR Candidates and judges each reopened Work Item only as outside or within its acceptance criteria and requirements; code turns those into CR Candidates, each carried by a category 4 Signal whose code-assigned `signal_id` is its CR Candidate ID, and shows them on the Run Report as proposals for the DM.

## Boundaries & Constraints

**Always:**
- Reuse `delivery_contracts/analyst_output.py` (`Statement`, `AnalystSignal`, `SuspectedInjection`, `AnalystOutput`) and `CRSourceType` from `answer_key.py`; the scope schema is a new, additive module.
- Every CR Candidate cites its evidence and states its source type: a Transcript phrase cites at least one utterance (Speaker ID required by `UtteranceCitation`); a Contradiction cites an utterance and a Work Item; a Reopened Work Item cites that Work Item.
- Reopened Work Items come only from code (`reopened_work_items`, Story 2.8). The analyst gives one judgement per reopened Work Item: outside or within its acceptance criteria or requirements, with a basis-labelled reason citing the Work Item. Code makes a Reopened Work Item CR Candidate only from an "outside" judgement on a listed Work Item; a judgement on any other Work Item is ignored and shown as ignored.
- Each CR Candidate becomes a category 4 Signal: code assigns its `signal_id` (= CR Candidate ID), sets its level (named constant Medium, as in the storyline scripts), and anchors it to the cited Work Items and utterances.
- Inputs are one JSON document of selected records only (NFR-7), capped by `analyst_inputs`, with omitted counts and missing datasets; source text stays in its marked `<untrusted-data>` form and the prompt ends with `with_untrusted_data_rule`.
- The prompt holds no storyline-specific string from either answer key (3.5's CI leakage test scans it).

**Never:**
- No schema field, enum value or page label names anything a Change Request; the page calls them CR Candidates and says the DM decides which become Change Requests.
- No number from the model: no effort, cost, hours or level field; no hours sent for reopened Work Items.
- No parallel run, merge into stored Signals, cross-week linking or verification gate (Stories 3.8, 3.9); default CLI run stays code-only; no real model call in tests.
- No edits to 3.5's shared schema; registry/toolbox edits are one-line additions.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Phrase | utterance citation, source "Transcript phrase" | CR Candidate + category 4 Signal, ID after code Signals | — |
| Phrase without utterance | only a Work Item citation | — | validation error → step `failed`, one note |
| Contradiction | utterance + Work Item | CR Candidate, anchors both | missing either: validation error |
| Reopened outside | judgement "outside" on a listed Work Item | Reopened Work Item CR Candidate on it | — |
| Reopened within | judgement "within" | no CR Candidate; listed as judged within scope | — |
| Unknown judgement | Work Item not on the reopened list | no CR Candidate; listed as ignored | — |
| Analyst proposes "Reopened Work Item" itself | source_type reopened in `cr_candidates` | — | validation error |
| Not completed | step failed / not run / cap | one note names the status; reopened list still shown in its own section | — |

</intent-contract>

## Code Map

- `src/delivery_contracts/analyst_output.py` -- shared schema to extend (read-only).
- `src/delivery_contracts/answer_key.py:56` -- `CRSourceType`; `:143` `ExpectedCRCandidate` evidence rule to mirror on Citations.
- `src/delivery_contracts/signals.py` -- `UtteranceCitation` (speaker_id), `WorkItemCitation`, `SignalProposal`, `Signal`.
- `src/delivery_contracts/finance.py:106` -- `ApprovedChangeRequest` (id, title; never value/hours).
- `src/delivery_copilot/domain/data_defects.py:187` -- `reopened_work_items(work_items, start_date)` → `ReopenedWorkItem`.
- `src/delivery_copilot/domain/risk_analyst_inputs.py` -- pattern: `_records`, `_mentions`, `_utterances` ranking, JSON render.
- `src/delivery_copilot/domain/raid_assessment.py` -- `first_free_ordinal`, `RISK_PART`; Risk IDs = Signal IDs after code Signals.
- `src/delivery_copilot/domain/raid_analyst_view.py` -- `anchor_pairs`, `StatementView`, part lookup and note pattern.
- `src/delivery_copilot/domain/signals.py` -- `assign_signal_id`.
- `src/delivery_copilot/application/risk_analyst.py` -- step pattern (`AgentStep`, `load_prompt`, `with_untrusted_data_rule`).
- `src/delivery_copilot/domain/report_section_reopened_work_items.py` -- section pattern; `docs/run-report-sections.md` order table.
- `tests/delivery_copilot/bootstrap/test_bootstrap_risk_analyst.py` -- fake-LLM run pattern; `tests/delivery_contracts/test_analyst_output.py:147` -- schema-wide forbidden-field test.
- Seed 42 facts: week 5 TR-05-1-U08 names SCM-565 (Done); week 6 FIN-481 Reopened, TR-06-2-U05/U06 about it; ~25 utterances and ~250–290 Work Items per week.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/scope.py` -- `ScopeVerdict`, `ReopenedJudgement`, `CRCandidateProposal` (phrase/contradiction only, evidence rule on citations), `ScopeAnalystOutput(AnalystOutput)` (signals category 4; unique judgements).
- `src/delivery_copilot/domain/scope_analyst_inputs.py` -- `select_scope_analyst_inputs(snapshot, config)` and `render_scope_analyst_inputs`: reopened Work Items (no hours), Work Items named by ID or title in this week's utterances (not reopened ones; capped, ranked by mentions), this week's utterances with Speaker ID and role (those naming a selected record first; capped), approved Change Requests (ID, title), omitted counts, missing datasets.
- `src/delivery_copilot/domain/scope_assessment.py` -- `SCOPE_PART`, `CR_CANDIDATE_LEVEL`, `assess_scope_analyst_output(output, *, week, reopened_ids, first_ordinal)` → `ScopeAssessment` (CR Candidates reopened-first, within-scope and ignored judgements, analyst Signals numbered after, suspected injections).
- `src/delivery_copilot/domain/report_section_scope.py` + `adapters/templates/run_report/sections/scope.html.j2` -- "Scope Creep and CR Candidates" (order 660): proposals note, not-verified line, each CR Candidate with ID, source type, basis, Citations (utterance with Speaker ID), judgements; status note when the step did not complete; nothing in a code-only run. First ordinal after code Signals and the Risk Analyst's Signals.
- `src/delivery_copilot/agents/prompts/scope_analyst.md` -- system prompt file.
- `src/delivery_copilot/application/scope_analyst.py` -- `build_scope_analyst_request`, `scope_analyst_step()` (part `scope`).
- `docs/run-report-sections.md` -- one row for order 660 and one line on the `scope` part.
- Tests mirror each file; `tests/delivery_contracts/test_analyst_output.py` forbidden-field test covers `ScopeAnalystOutput` and "change request"; leakage test asserts the scope prompt is scanned; a bootstrap test runs weeks 5 and 6 of seed 42 with the fake model.

**Acceptance Criteria:**
- Given seed 42 week 6 and the Scope Analyst step with a canned output, when the Weekly Run runs with the fake LLM, then the scope section shows each CR Candidate with its CR Candidate ID (= its category 4 Signal's ID), source type, basis label and Citation (utterance with Speaker ID or Work Item), and the request's user prompt lists the reopened Work Item and selected records only.
- Given the step builds its request, then the system prompt is the prompt file plus the untrusted-data rule, the role is `scope_analyst`, and Transcript and Work Item text in the user prompt is marked.
- Given any Scope Analyst output schema or Run Report scope section, then no field, enum value or label is a Change Request; CR Candidates are labelled CR Candidates and the page says the DM decides.
- Given the scope prompt holds an answer-key string, when the leakage test runs, then it fails naming file and string.

## Spec Change Log

## Review Triage Log

### 2026-12-01 — Review pass
- verdicts: 30 findings — high 0, medium 3, low 20, false 7, maybe-false 0
- findings:
  - `[low]` `[patch]` (verification-gap) the analyst's own Signals rows on the page were untested — section test now renders one and asserts heading, `SIG-006-007 (Medium)` label, statement and Citations.
  - `[low]` `[patch]` (verification-gap) a CR Candidate's "Signal level … Anchors: …" line was not asserted — full line asserted, reopened Work Item leading.
  - `[low]` `[reject]` (blind) step not wired into the default run — epics give the fixed pipeline to Story 3.8; same decision as Story 3.5.
  - `[false]` `[reject]` (blind) missing speaker raises KeyError — the `Transcript` contract requires every utterance's speaker to be a participant.
  - `[low]` `[patch]` (blind) titles matched as plain substrings — whole-word match; test for "Test" inside "testing" (seen red first).
  - `[low]` `[reject]` (blind) phrase-only utterances cut first under the cap — seed weeks hold about 25 utterances against a cap of 60; re-ranking by phrase cues adds heuristics for a case not met in use.
  - `[medium]` `[defer]` (blind) proposal Citations not checked against the inputs — Citation existence is the verification gate (Story 3.9); deferred in frontmatter.
  - `[false]` `[reject]` (blind) the same work can get two CR Candidates — the answer key expects exactly this: a Reopened Work Item CR Candidate and a Transcript phrase CR Candidate on the same Work Item; Story 3.8's link function merges duplicate Signals.
  - `[low]` `[reject]` (blind) approved Change Requests not filtered by date — every seeded one is approved before the Program starts; a date filter adds a branch for a case not in the data.
  - `[low]` `[reject]` (blind) with the program dataset missing, judgements show as "ignored" — the section declares `program`, so the page already marks it "Incomplete: see data-gap notice".
  - `[low]` `[reject]` (blind) CR numbering re-derives the Risk Analyst's count — tested (`test_ids_follow_the_risk_analysts_risks_and_signals_when_it_completed`); Story 3.8 moves numbering into the merge.
  - `[low]` `[patch]` (blind) number-field test checked names only — the test now walks the whole JSON schema and refuses any integer or number that is not an enum.
  - `[low]` `[patch]` (blind) Change Request test flagged any "change" — one phrase pattern; parametrised test shows `changed_at` passes.
  - `[low]` `[patch]` (blind) analyst Signals reused `CR_CANDIDATE_LEVEL` — own named constant `SCOPE_SIGNAL_LEVEL`.
  - `[false]` `[reject]` (blind) empty anchors render "Anchors: ."; zip mismatch; limit 0; two program records — every CR Candidate cites a Work Item or utterance; Signals map one to one by construction; `Limit` is ge=1; `ComputeInputs.record` reads the single program record.
  - `[false]` `[reject]` (blind) missing tests for the same edge cases — same refutation as the row above.
  - `[low]` `[reject]` (edge) an ordinal above 999 aborts the report — unreachable at Program size; same decision as Story 3.5.
  - `[medium]` `[patch]` (edge) a reopened Work Item the analyst did not judge vanished — `ScopeAssessment.unjudged` and a "did not judge" list on the page (tests seen red first).
  - `[false]` `[reject]` (edge) phrase or Contradiction citing a reopened Work Item double counts — same refutation as the blind row: the answer key expects both.
  - `[low]` `[patch]` (edge) approved Change Request titles reached the prompt unmarked — wrapped with `mark_untrusted`; prompt lists them as marked (test seen red first).
  - `[low]` `[reject]` (edge) program record quarantined but not named missing — quarantine already shows as a data gap on the page; the analyst gets an empty reopened list in a case not met in use.
  - `[low]` `[patch]` (edge) short title inside a longer word — same fix as the blind row.
  - `[low]` `[reject]` (edge) an ID followed by a hyphenated suffix is not detected — not in the seed's wording; title matching still finds the Work Item.
  - `[low]` `[reject]` (edge) reopened list has no cap — a handful per week at most; Program size keeps it small.
  - `[false]` `[reject]` (intent a) the model does not itself return reopened CR Candidates — FR-16 says code finds reopened Work Items and the analyst judges only scope; the step plus code returns all three source types.
  - `[medium]` `[defer]` (intent b) CR Candidate IDs not persisted for Overrides — Story 3.8 stores and links analyst Signals; deferred in frontmatter.
  - `[low]` `[reject]` (intent c) not in the default Weekly Run — Story 3.8.
  - `[low]` `[reject]` (intent d) analyst free text could call something a Change Request — the label is structural (schema, page, prompt), and the reason text may legitimately say "no Change Request"; wording of Claims is checked by the verification gate (Story 3.9).
  - `[low]` `[reject]` (intent e) detection recall not tested — real-model recall is the eval layer (Epic 4, SM-5); unit tests use the fake model by rule.
  - `[false]` `[reject]` (intent f) reopened judgement criterion — the auditor found no divergence.

## Design Notes

- Why judgements, not reopened CR Candidates from the model: FR-16 says code finds reopened Work Items and the analyst judges only scope. Code keeps the list; the model cannot invent a reopened Work Item.
- CR Candidate anchors are derived by code from the Citations, so they cannot disagree.
- Signal ordinals: until Story 3.8's merge, CR Candidate IDs follow this week's code Signals and then the Risk Analyst's Signals (its Risks, then its own Signals) when that part completed. Story 3.6 (Finance Analyst) may number in the same space; the coordinator reconciles at merge, and 3.8 moves numbering into the merge.
- Schema change is additive only: new `delivery_contracts/scope.py`; `analyst_output.py` unchanged.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage thresholds hold

## Auto Run Result

Status: done

**Summary:** Scope Analyst on Story 3.5's shared analyst schema. Code selects its inputs (reopened Work Items from Story 2.8 without hours, Work Items named in this week's meetings, this week's utterances with Speaker IDs and roles, approved Change Requests by ID and marked title) as one JSON document. The analyst proposes Transcript phrase and Contradiction CR Candidates and judges each reopened Work Item outside or within its acceptance criteria or requirements. Code turns those into CR Candidates, each a category 4 Signal at level Medium whose code-assigned `signal_id` is its CR Candidate ID, anchored from its Citations. The Run Report section "Scope Creep and CR Candidates" (order 660) shows them as proposals for the DM, never as Change Requests.

**Schema change (additive, for the coordinator):** new `src/delivery_contracts/scope.py`; `analyst_output.py` unchanged. CR Candidate IDs number after this week's code Signals and the Risk Analyst's Signals; Story 3.6's Finance Analyst may number in the same space until Story 3.8 moves numbering into the merge.

**Files:** contracts `scope.py`; domain `scope_analyst_inputs.py`, `scope_assessment.py`, `report_section_scope.py`; template `scope.html.j2`; prompt `agents/prompts/scope_analyst.md`; application `scope_analyst.py`; docs `run-report-sections.md` (order 660, `scope` part); tests for each, plus edits to `test_analyst_output.py` (Change Request and number checks), `test_prompts.py`, `test_prompt_leakage.py`, and a seed-42 bootstrap test for weeks 5 and 6 with the fake model.

**Review:** 30 findings. Patched 9 rows (medium 1, low 8; 8 fixes, the title fix covering two rows). Deferred 2 medium (frontmatter). Rejected 19 with reasons in the triage log (7 false, 12 low). Follow-up review recommended: false (no high, one medium patched).

**Verification:** ruff format/check clean, mypy strict clean (298 files), lint-imports 11 kept, pytest 3041 passed (99.42% coverage), `GITHUB_ACTIONS=true` pytest 3041 passed. Bug-fix tests seen failing against the pre-patch code.

**Residual risks:** CR Candidate Citations are not checked against the inputs until Story 3.9; IDs are not stored or linked until Story 3.8; ID collisions with Story 3.6's Finance Analyst until 3.8; the prompt has not met a real model.
