---
title: 'Story 5.1: Overrides with a mandatory reason and effective state'
type: 'feature'
created: '2026-12-01'
status: 'in-review'
baseline_revision: 'aa74884fae441202178511ca7ddebc79fe7370a2'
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

**Problem:** The copilot proposes RAG Statuses, Risk Scores, Signals and CR Candidates, but the DM cannot change any of them: there is no Override, no record of her reason or of the copilot's original, nothing carries her decision into the next week, and the Run Report cannot show her value (FR-25, FR-17, FR-73, G-4, AD-16).

**Approach:** Store each run's overridable proposals ("Review Items") in StatePort when the run is recorded. A `copilot override <kind>` CLI command is validated into one typed Override command and handled by one application handler: it refuses a missing reason, records the Override append-only (original, DM value, reason, role, time, direction) and regenerates the Overrides section of the run's review Run Report. One pure domain function computes effective state from Review Items plus Overrides in time order, carrying a final week's Overrides into the next run unless the evidence changed (then they lapse, and the page says so).

## Boundaries & Constraints

**Always:**
- Four kinds, each targeting a stable ID: `rag_status` (Workstream or Milestone ID; value Red/Amber/Green), `risk_score` (Risk ID; likelihood 1-5 and impact 1-5, score = L × I computed by code), `signal` (Signal ID; value: false positive), `cr_candidate` (CR Candidate ID; accepted or rejected).
- A blank or missing reason is refused (`MissingReasonError`) and nothing is recorded; the CLI prompts for the reason when `--reason` is not given and refuses an empty answer.
- Only a recorded run in review accepts Overrides; the target must be one of that run's Review Items (error lists the valid IDs of that kind).
- Overrides and Review Items live in new append-only tables (migration `0003_overrides.sql`) whose UPDATE and DELETE triggers abort, like every other state table.
- Each Override stores: Program, run, week, kind, target ID, copilot original (text), DM value (text), reason, role `Delivery Manager`, recorded time (Clock), direction.
- Direction is computed by code at record time: `softening`, `hardening`, `unchanged` or `not_comparable` (RAG rank Green < Amber < Red; from "Cannot assess" is not comparable; Risk Score below the original range softens, above hardens, inside is unchanged; false positive softens; CR accepted hardens, rejected softens).
- `effective_state` (domain, pure) is the only place effective values are decided; the run-time page and the regenerated page both render the Overrides section through it.
- Carry-forward: a run's carried Overrides are those in effect in its previous final run (own Overrides of that run plus those it carried, latest per target wins). One lapses when its target is missing from the new run, a Signal-based target (signal, risk_score, cr_candidate) gained an anchor or its Risk Score range changed, or a RAG subject's copilot proposal changed. The page lists lapsed Overrides with why.
- CLI output that tests check is compared as plain text (Typer colours output on CI).

**Never:**
- No model call anywhere in this story; tests use fakes only.
- No change to how sections other than the new Overrides section render (they keep showing the copilot's proposal, G-4); no edits to Story 3.9's verification gate.
- Never update or delete a state row; never read a run folder back as history (only the run's own review page is re-read, to splice the regenerated section in).
- No pack, Corrections or Slack channel (later stories).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| RAG override | run in review; WS-FIN proposed Green; `--status Red --reason "..."` | Override recorded, direction hardening; page shows Green → Red with reason | none |
| Cannot assess | MS-05 is "Cannot assess" | override to Amber recorded, direction not_comparable; both shown | none |
| False positive | Signal ID of the run | recorded, softening | none |
| Missing reason | no `--reason`, empty prompt answer | nothing recorded, exit 1, `Error: an Override needs a reason ...` | `MissingReasonError` |
| Unknown target | ID not among the run's items of that kind | nothing recorded, exit 1, names valid IDs | `UnknownOverrideTargetError` |
| Final run | run already final | nothing recorded, exit 1 | `RunAlreadyFinalError` |
| Unknown run | run not in state | exit 1 | `UnknownRunError` |
| Carried | week N final with an Override; week N+1 same anchors and score | N+1 page shows the Override as carried from week N | none |
| Lapsed | week N+1 Signal gained an anchor / score changed / RAG proposal changed / target gone | page lists it as lapsed with the reason; not in effect | none |
| Old page | review page has no Overrides markers | Override not recorded, exit 1 | `RunReportRegenerationError` |

</intent-contract>

## Code Map

- `src/delivery_copilot/adapters/state_migrations/0001_initial.sql`, `0002_error_log.sql` -- pattern for tables and abort triggers; new `0003_overrides.sql`.
- `src/delivery_copilot/adapters/state_sqlite.py` -- `SqliteState`; add `record_review_items`, `review_items`, `record_override`, `overrides` (insert/select only, `_existing`/`_transaction` helpers).
- `src/delivery_copilot/ports/state.py` -- `StatePort`; add the four methods (Protocol). Test fakes of StatePort: grep `tests` for classes implementing `previous_final`.
- `src/delivery_copilot/domain/history.py` -- `StoredRun.previous_run_id`, `.status` (review/final) for the chain walk; `merged_anchors` semantics (continued Signals take the union, so "gained an anchor" = new set ⊄ old set).
- `src/delivery_copilot/domain/run_signals.py` -- `RunSignals.signals`, `.risk.risks[*].risk_id/.rating (min_score,max_score)`, `.scope.cr_candidates[*].cr_candidate_id`; `run_signals_of(inputs)`.
- `src/delivery_copilot/domain/raid_analyst_view.py:261` -- `rag_status_rows` builds `GatedRag`s inline; extract `gated_rag_statuses(inputs) -> tuple[GatedRag, ...]` and reuse (behaviour unchanged).
- `src/delivery_copilot/domain/rag_gate.py` -- `GatedRag`, `CANNOT_ASSESS`.
- `src/delivery_copilot/domain/raid_assessment.py` -- `score_text(rating)` shows `12` or `12–16`.
- `src/delivery_copilot/domain/run_report.py` -- `ReportInputs` (add `review: RunReview | None = None`), `RunReport`, `ReportSection`.
- `src/delivery_copilot/application/weekly_run.py` -- pipeline; after `build_run_signals` build Review Items and carried Overrides into `ReportInputs.review`; after `state.record_run` call `state.record_review_items`. Keep edits additive (3.9 edits this file too).
- `src/delivery_copilot/application/finalise.py` -- pattern for an application use case and its errors.
- `src/delivery_copilot/ports/run_store.py`, `adapters/run_store_files.py` -- add `read_run_report(record) -> str` (raises `RunNotInReviewError` when absent).
- `src/delivery_copilot/bootstrap/weekly_run.py` -- composition root; add `override_weekly(...)`, reuse `_program_of_run`.
- `src/delivery_copilot/cli/main.py` -- Typer app; add `override` sub-app (`rag-status`, `risk-score`, `false-positive`, `cr-candidate`) with an injectable `overrider`.
- `src/delivery_copilot/domain/errors.py` -- `CopilotError` hierarchy; add new errors.
- `tests/delivery_copilot/cli/test_main.py` -- `create_app` fakes pattern, plain-text comparison; `tests/delivery_copilot/bootstrap/test_bootstrap_analysts.py` -- canned analyst outputs for seed 42 week 5 (RAG WS-FIN Green, MS-05 Amber, Risks, CR Candidate) with in-process MCP source.
- `docs/run-report-sections.md` -- reserve order 50; document `ReportInputs.review`.

## Tasks & Acceptance

**Execution:**
- `src/delivery_copilot/domain/overrides.py` -- `OverrideKind`, `OverrideDirection`, `ReviewItem` (kind, target_id, label, original text, rag rank or None, score min/max or None, anchors or None), `Override` model, `review_items(inputs)`, `make_override(command, item, ...)`, `RunReview`, `carry_overrides(chain)`, `effective_state(review)`, `direction_counts(overrides)` -- the single effective-state function and all rules (G-8: numbers by code).
- `src/delivery_copilot/domain/override_commands.py` -- typed commands, a discriminated union, and `parse_override_command(raw)` raising `MissingReasonError`/`InvalidOverrideError` -- AD-13 one typed command.
- `src/delivery_copilot/domain/report_section_overrides.py` + `adapters/templates/run_report/sections/overrides.html.j2` -- section order 50 "Overrides (DM review)", built only through `effective_state`; partial wraps content in fixed begin/end comment markers; domain `replace_marked_region(page, fresh)`.
- `src/delivery_copilot/application/overrides.py` -- `handle_override(command, *, state, run_store, renderer, clock)`; `run_review(state, program_id, run_id, items)` walks the chain via `previous_run_id`.
- migration, port, adapter, run store, pipeline, bootstrap, CLI changes as in the Code Map.
- `scripts/demo_fake_run.py` -- owner demo: a week with canned (fake) analyst outputs, no API key, through `run_weekly`; tested.
- tests mirroring each file; docs and README updated.

**Acceptance Criteria:**
- Given a run in review, when `copilot override rag-status|risk-score|false-positive|cr-candidate` runs with a valid target and reason, then one Override is stored with original, value, reason, role, time and direction, and the review Run Report's Overrides section shows the value next to the original with the reason.
- Given the state database, when SQL tries UPDATE or DELETE on the new tables, then it aborts.
- Given recorded Overrides, when counted, then `direction_counts` gives softening/hardening/unchanged/not_comparable counts, shown on the page.
- Given week N final with Overrides, when week N+1 runs, then the page shows unchanged ones as carried and changed ones as lapsed with the reason.

## Spec Change Log

## Review Triage Log

## Design Notes

Why splice: the full page needs inputs that are not stored (loaded week, analyst outputs), and re-running the pipeline would call the model again. The handler renders only the Overrides section (a one-section `RunReport` through the same `ArtifactPort`) and replaces the text between the section's fixed markers in the review page. Run data is autoescaped, so it cannot forge a marker. Sections other than Overrides show the copilot's proposals; the pack (Story 5.2) renders from `effective_state` directly.

Lapse rule for RAG Statuses (no linked Signal): the copilot's proposal for the subject changed. Overrides on a review run that is never finalised are not carried.

## Verification

**Commands:**
- `uv run ruff format --check .` / `uv run ruff check .` / `uv run mypy` / `uv run lint-imports` -- clean.
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- all pass, coverage thresholds hold.
