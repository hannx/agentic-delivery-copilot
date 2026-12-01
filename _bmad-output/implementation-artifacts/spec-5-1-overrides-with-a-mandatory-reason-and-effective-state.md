---
title: 'Story 5.1: Overrides with a mandatory reason and effective state'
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
      Run Report sections other than "Overrides (DM review)" (RAID RAG Statuses and Risk Scores, Signals, CR Candidates) still show only the copilot's proposal after an Override.
    evidence: |-
      FR-17 and AD-16 say every renderer renders from effective state. This story regenerates only the Overrides section (spliced into the review page), because the rest of the page needs inputs that are not stored (loaded week, analyst outputs) and Story 3.9 edits those sections in parallel; the invocation asked for additive shared-file edits. The Overrides section sits at the top of the page and shows the DM's value next to the original. Settle it when Story 5.2 renders the pack from effective_state: store what a full re-render needs, or have each section read ReportInputs.review.
    location: >-
      src/delivery_copilot/domain/report_section_overrides.py
    severity: medium
  - summary: >-
      An Override cannot be withdrawn; a Signal dismissed as a false positive by mistake stays dismissed for that run.
    evidence: |-
      The tables are append-only and there is no "reinstate" command. A RAG Status or Risk Score can be set back by a second Override (counted as unchanged), but the signal kind has only one value. A withdrawal is a new Override kind and new CLI surface, outside this story's four kinds.
    location: >-
      src/delivery_copilot/domain/override_commands.py
    severity: medium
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

### 2026-12-01 — Review pass
- verdicts: 31 findings — high 0, medium 5, low 19, false 7, maybe-false 0
- findings:
  - `[medium]` `[defer]` (intent) Sections other than Overrides keep the copilot's proposal; only the new section renders from effective_state — the invocation asked for additive shared-file edits (new section) while Story 3.9 edits those sections; deferred to Story 5.2 with the store-what-a-re-render-needs note.
  - `[medium]` `[patch]` (intent) A false positive on a Risk's Signal does not lapse when its Risk Score changes, though the story names "its Risk Score changes" — Signal items now carry the Risk's score range and the score check applies to every Signal-based kind; domain test added.
  - `[false]` `[reject]` (intent) Lapse rules "target gone" and "RAG proposal changed" go beyond the story — they are the spec's Design Notes reading of "unless the evidence changes" (FR-73) for targets with no linked Signal; documented, not a defect.
  - `[low]` `[reject]` (intent) Direction counted per run, not across weeks — each row stores its direction, so SM-C1 is countable from the log as required; an aggregate view is not asked for.
  - `[medium]` `[patch]` (verification gap) Handler carry-forward path untested: no Override is recorded on a run whose previous final week has Overrides — bootstrap test now records an Override on week 6 and checks carried, lapsed and new rows on the page.
  - `[low]` `[patch]` (verification gap, other) record_override runs before write_run_report; docstring overstates the guarantee — docstring corrected to the real order and the self-healing next write.
  - `[low]` `[reject]` (edge) Review Items recorded in a second transaction after record_run — a write failure between the two is unlikely on a local SQLite file, and the fix changes record_run's signature, shared with Story 3.9; a new run of the week recovers.
  - `[low]` `[reject]` (edge) A finalise racing an override — one DM on one laptop runs one command at a time; a guard needs new SQL triggers.
  - `[low]` `[reject]` (edge) Two concurrent overrides can leave the page missing one — same single-user reasoning; the next Override rebuilds the section from state.
  - `[low]` `[patch]` (edge) Page write failing after the record — grouped with the docstring patch above.
  - `[medium]` `[patch]` (edge) Latest-wins uses recorded_at, so a simulated Clock (FR-67) can let an older Override win — order is now the recording order from state; domain test added.
  - `[low]` `[patch]` (edge) _chain stops silently on a missing run or a cycle — now logs a warning with run IDs; test added.
  - `[false]` `[reject]` (edge) A chained final run without Review Items lapses carried Overrides falsely — Overrides can only be recorded on runs with Review Items, so such a run carries none in; a carried one reaching it needs a failed record_review_items mid-chain (rejected above).
  - `[low]` `[reject]` (edge) Overrides on a review run replaced by a newer run of the same week are not carried — by design (Design Notes: only final weeks carry); refusing stale runs adds a new guard for a rare case.
  - `[low]` `[reject]` (edge) A stored JSON row that no longer matches the model raises ValidationError — only a future schema change could cause it; that change would come with its own migration.
  - `[false]` `[reject]` (edge) CLI prints a traceback on ValueError from FileRunStore — the run record comes from state (validated simple names) and the Program ID is checked in bootstrap before any folder is built; parse errors are InvalidOverrideError (CopilotError).
  - `[low]` `[reject]` (edge) A Signal escalating its level without a new anchor keeps its false-positive Override — the story names two lapse triggers (new anchor, Risk Score change); a Risk's level follows its score, now covered by the patch above.
  - `[false]` `[reject]` (edge) handle_override signature differs from the spec's — the spec's Tasks named the parameters loosely; the extra program_id keyword is required by the composition root, and fixing it would mean editing the spec.
  - `[low]` `[patch]` (blind) A run made before Story 5.1 gets "valid: none" instead of the "made before Overrides" message — the page markers are now checked before the target; test added.
  - `[low]` `[patch]` (blind) Failed page write after recording — grouped with the docstring patch.
  - `[low]` `[reject]` (blind) Review Items not atomic with the run — duplicate of the edge finding above.
  - `[low]` `[reject]` (blind) Concurrent commands and finalise race — duplicate of the edge findings above.
  - `[low]` `[reject]` (blind) Stale review runs still accept Overrides — duplicate of the edge finding above.
  - `[medium]` `[defer]` (blind) An Override cannot be withdrawn; a mistaken false positive is permanent for the run — real, but a withdrawal is a fifth kind and new CLI surface; deferred.
  - `[low]` `[reject]` (blind) Overriding with the copilot's own value is recorded as unchanged — it is a recorded DM confirmation with a reason, and `unchanged` exists for it; harmless.
  - `[low]` `[patch]` (blind) Latest-wins by timestamp — grouped with the edge ordering patch.
  - `[low]` `[reject]` (blind) More lapse conditions (level change, stale original shown, data-gap week lapsing permanently) — the story fixes the triggers; a lapse is conservative (the DM re-overrides), and the Risk Score part is patched.
  - `[false]` `[reject]` (blind) Override model does not enforce per-kind fields — only make_override builds it and the CHECK constraints guard the stored columns; a validator would duplicate make_override.
  - `[false]` `[reject]` (blind) No foreign key from overrides to review_items — the handler refuses unknown targets before insert, and the append-only triggers are the AD-4 rule; a composite FK adds nothing a reachable path needs.
  - `[low]` `[patch]` (blind) _chain silently truncated — grouped with the edge logging patch.
  - `[false]` `[reject]` (blind) The reason is not marked as untrusted text and has no length limit — it is the DM's own text, autoescaped on the page, and never reaches a prompt in this story; Story 5.2 marks text it sends to an agent.

## Design Notes

Why splice: the full page needs inputs that are not stored (loaded week, analyst outputs), and re-running the pipeline would call the model again. The handler renders only the Overrides section (a one-section `RunReport` through the same `ArtifactPort`) and replaces the text between the section's fixed markers in the review page. Run data is autoescaped, so it cannot forge a marker. Sections other than Overrides show the copilot's proposals; the pack (Story 5.2) renders from `effective_state` directly.

Lapse rule for RAG Statuses (no linked Signal): the copilot's proposal for the subject changed. Overrides on a review run that is never finalised are not carried.

## Verification

**Commands:**
- `uv run ruff format --check .` / `uv run ruff check .` / `uv run mypy` / `uv run lint-imports` -- clean.
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- all pass, coverage thresholds hold.

## Auto Run Result

Status: done

**Summary:** The DM can override a RAG Status, a Risk Score, a Signal (false positive) or a CR Candidate (accept or reject) on a run in review with `copilot override rag-status|risk-score|false-positive|cr-candidate --run <id> --target <ID>`. Each call is parsed into one typed command (`parse_override_command`) and handled by one application handler (`handle_override`, AD-13). A missing reason makes the CLI ask for one; an empty answer is refused and nothing is recorded. Each Override is stored append-only (migration 0003: `review_items` and `overrides`, UPDATE/DELETE abort) with original, value, reason, role, time and a direction worked out by code. The Run Report's new "Overrides (DM review)" section (order 50) renders through `effective_state` and is spliced into the review page after every Override. A final week's Overrides carry into the next run, or lapse with the reason shown (new anchor, Risk Score range change, RAG proposal change, target gone). `scripts/demo_fake_run.py` runs a week with canned analyst outputs and no API key.

**Files:** domain `override_commands.py` (typed commands), `overrides.py` (Review Items, directions, carry-forward, `effective_state`), `report_section_overrides.py` (section, splice), `raid_analyst_view.py` (`gated_rag_statuses` extracted), `run_report.py` (`ReportInputs.review`), `errors.py`; application `overrides.py` (handler, chain walk), `weekly_run.py` (additive: items, review, record items); ports `state.py`, `run_store.py`; adapters `state_sqlite.py`, `run_store_files.py`, `state_migrations/0003_overrides.sql`, template `sections/overrides.html.j2`; bootstrap `weekly_run.py` (`override_weekly`); cli `override.py` + registration in `main.py`; `scripts/demo_fake_run.py`; tests per module; README and `docs/run-report-sections.md`.

**Review:** 31 findings. Patched 6 entries (medium 3: Risk Score lapse for Signal-based kinds, handler carry-forward untested, latest-wins by timestamp; low 3: old-run message order, docstring order, silent chain truncation). Deferred 2 (medium): other sections still show only the copilot's proposal; no way to withdraw an Override. Rejected 23 (7 false, 16 low) with reasons in the triage log.

**Follow-up review recommended: true.** Three medium entries were patched. Unverified risk: carry-forward and lapse are proven only on canned analyst outputs for weeks 5 and 6; on real consecutive weeks, analyst wording and anchor changes may lapse Overrides more often than the DM expects.

**Verification:** ruff format/check clean; mypy strict clean (357 files); lint-imports 11 kept; pytest 3440 passed, 99.48% coverage; `GITHUB_ACTIONS=true` pytest 3440 passed. Manual: demo week 5 without an API key, two Overrides recorded, empty reason refused, page shows original → value with reason and direction counts.

**Residual risks:** the page and state can disagree after a failed page write or two concurrent overrides (the next Override rebuilds the section); Review Items are recorded in a second transaction after the run; Overrides on a review run that is never finalised are not carried.
