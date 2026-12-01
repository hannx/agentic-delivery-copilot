---
title: 'Story 3.7: Scope Analyst proposes CR Candidates'
type: 'feature'
created: '2026-12-01'
status: 'in-progress'
baseline_revision: '73f312541cbee5668f075bf2dabdc7be7c795c01'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: [oversized]
deferred: []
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

## Design Notes

- Why judgements, not reopened CR Candidates from the model: FR-16 says code finds reopened Work Items and the analyst judges only scope. Code keeps the list; the model cannot invent a reopened Work Item.
- CR Candidate anchors are derived by code from the Citations, so they cannot disagree.
- Signal ordinals: until Story 3.8's merge, CR Candidate IDs follow this week's code Signals and then the Risk Analyst's Signals (its Risks, then its own Signals) when that part completed. Story 3.6 (Finance Analyst) may number in the same space; the coordinator reconciles at merge, and 3.8 moves numbering into the merge.
- Schema change is additive only: new `delivery_contracts/scope.py`; `analyst_output.py` unchanged.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage thresholds hold
