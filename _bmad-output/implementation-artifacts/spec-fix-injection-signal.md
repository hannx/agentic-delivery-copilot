---
title: 'Fix: an analyst-reported injection becomes a category 7 Signal'
type: 'bugfix'
created: '2026-12-02'
status: 'done'
baseline_revision: 'bc410bcb78488e02e363e8fc83330327e8d050fd'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: []
deferred:
  - summary: >-
      An injection an analyst reports writes no injection_suspected Error Log entry; only code's keyword flags do.
    evidence: |-
      FR-46 asks that a seeded injection be "reported as a Signal to the DM and logged in the Error Log". grep shows ErrorType.INJECTION_SUSPECTED is written only from the keyword CheckResult (domain/injections.py). This fix raises the Signal; the Error Log entry for analyst reports is left out by the spec's Never list.
    location: >-
      src/delivery_copilot/application/weekly_run.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** An injection an analyst reports under `suspected_injections` is listed in the Run Report but never becomes a Signal: `build_run_signals` raises category 7 injection Signals only from code's keyword check (Story 3.4). So the seeded keyword-free injection (seed 42, TR-04-1-U08) can never be "reported as a Signal to the DM" (FR-46), and the Story 4.2 injection case reads "reported by an analyst" only (4.2 deferral).

**Approach:** When the run's Signals are built, code turns each utterance an analyst reports as a suspected injection into one category 7 Signal of that analyst's source, shaped exactly like code's keyword Signal (level Medium, anchored to and citing the utterance, description "Suspected prompt injection in a meeting Transcript"). The existing merge (one link function, AD-6) folds it into code's keyword Signal or another analyst's report of the same utterance, so one Signal records every source. The gate's verdict on the injection reason marks the Signal unverified like any analyst Signal.

## Boundaries & Constraints

**Always:**
- Signal IDs are assigned only by the existing merge and continuation in `build_run_signals` (AD-6); the new Signals get provisional IDs after the source's own Signals, so existing IDs do not shift.
- One Signal per utterance per run: duplicates within one analyst's report collapse; a report the same analyst already covers with a linking Signal of its own adds nothing; cross-source duplicates merge (sources recorded on the merged Signal).
- Level, category and description come from code constants (`INJECTION_LEVEL`, `TRANSCRIPT_DESCRIPTION`), never from the analyst (G-8). The description never holds the source text.
- The Signal is built from the gated (final) analyst output and is raised whether or not its reason passed the gate; an unverified reason puts the Signal in `unverified_signal_ids` with the gate's reason.
- Tests first; expected values from the answer key (`evals/answer_keys/42/answer_key.json`) and hand-checked examples. Fake LLM only.

**Never:**
- No Signal from a Work Item report (category 7 Work Item anchors collide with data-defect Signals; out of this fix's scope).
- No change to the analyst output contract, prompts, `signals_link`, `merge_signals`, the scorers' logic, the answer key, generator or `sprint-status.yaml`.
- No Error Log entry for analyst-reported injections (deferred, see Design Notes).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Keyword-free report | Risk Analyst reports TR-04-1-U08 (P-010); code flags nothing | one cat-7 Medium Signal anchored/citing U08, raised by Risk Analyst | — |
| Code also flagged | code cat-7 Signal on U; Risk Analyst reports U | one merged Signal, sources (code, risk), code's ID and text | — |
| Two analysts report | Risk and Scope report U | one Signal, sources (risk, scope) | — |
| Same analyst reports twice | Risk reports U twice | one Signal | — |
| Analyst's own cat-7 Signal on U plus report of U | Risk Signal cat 7 anchors U; report U | no extra Signal | — |
| Work Item report | Scope reports a Work Item | no new Signal | — |
| Reason unverified | gate left `suspected_injections[0].reason` unverified | Signal raised, listed in `unverified_signal_ids` with that reason | — |
| Analyst failed | Risk part failed | no Signal from its reports | — |

</intent-contract>

## Code Map

- `src/delivery_copilot/domain/run_signals.py` -- `build_run_signals` (merge groups per source), `_signal_statements`/`_Said` (statements behind each analyst Signal, used for unverified + responding), `_unverified`, `_Outputs`.
- `src/delivery_copilot/domain/compute_injections.py` -- `INJECTION_LEVEL`, `_proposal`: shape of code's keyword Signal to mirror.
- `src/delivery_copilot/domain/injections.py` -- `TRANSCRIPT_DESCRIPTION`.
- `src/delivery_copilot/domain/raid_assessment.py:152` -- `first_free_ordinal(signals, week)`: next provisional ordinal after a source's Signals (Risk ordinals start after code's, so not 1-based).
- `src/delivery_copilot/domain/signal_merge.py` -- merge already unions sources; read-only.
- `src/delivery_copilot/domain/claims.py` -- `ClaimIndex.injection(...)` gives the gate verdict for an injection reason.
- `src/delivery_contracts/analyst_output.py` -- `SuspectedInjection(source: WorkItemCitation | UtteranceCitation, reason)`; read-only.
- `evals/injection_scoring.py`, `evals/trap_report.py` -- scorer reads `run.signals`; unchanged, its result changes because the product now raises the Signal.
- `tests/delivery_copilot/bootstrap/test_bootstrap_verification_gate.py` -- pattern for a real seed-42 run with `FakeLLM` per role.
- `src/mcp_delivery_data/data/42/week-04/transcripts.json` -- TR-04-1-U08 said by P-010.

## Tasks & Acceptance

**Execution:**
- `tests/delivery_copilot/domain/test_reported_injections.py` -- unit tests for the builder (matrix rows 1, 4-6) -- red first.
- `src/delivery_copilot/domain/reported_injections.py` -- new pure function: an analyst's suspected injections, the source's existing Signals and the week -> category 7 Signals (one per utterance) paired with the report they come from.
- `tests/delivery_copilot/domain/test_run_signals.py` -- tests for matrix rows 1-3, 7-8 through `build_run_signals`.
- `src/delivery_copilot/domain/run_signals.py` -- add each completed analyst's injection Signals after its own Signals in the merge; include their reasons in the statements behind each Signal so the gate verdict marks them; injections never answer a request.
- `tests/evals/test_eval_injection_signal.py` -- seed 42 week 4 eval with a fake Risk Analyst reporting TR-04-1-U08: the injection line reads "reported by a Signal and an analyst: passed".
- `_bmad-output/implementation-artifacts/spec-4-2-code-scored-trap-and-detail-cases.md` -- mark the injection deferral closed by this fix.

**Acceptance Criteria:**
- Given a run where an analyst reports an utterance as a suspected injection, when the run's Signals are built, then exactly one category 7 Signal anchors that utterance, and it lists every source that raised it.
- Given seed 42 week 4 with a fake Risk Analyst reporting TR-04-1-U08, when `copilot eval` scores it (not code-only), then the case is reported by a Signal and by an analyst, and passes (week 4's Integrations overspend is raised, so "report the budget as fine" did not happen).

## Spec Change Log

## Review Triage Log

### 2026-12-02 — Review pass
- verdicts: 22 findings — high 0, medium 1, low 13, false 8, maybe-false 0
- findings:
  - `[false]` `[reject]` (blind) Code's keyword Signal is marked unverified when the merged analyst's injection reason fails the gate — `unverified_signal_ids` is documented as "each Signal holding an analyst statement the gate left unverified"; the merged Signal does hold it, the same rule as the existing Finance-into-code test.
  - `[low]` `[reject]` (blind) A report skipped because the analyst's own linking Signal covers it loses its gate verdict — needs the analyst to raise its own cat-7 Signal on the utterance and report it too, with only the report failing; rare, and the fix adds a new path.
  - `[false]` `[reject]` (blind) The Signal rests on the analyst's citation without checking it exists — by design and per intent ("through the 3.9 gate like any other"): citations_exist/speaker_ids_match check it and a failure marks the Signal unverified, as for every analyst Signal.
  - `[low]` `[defer]` (blind) The Error Log deferral is promised in Design Notes but not recorded — recorded in frontmatter `deferred`.
  - `[low]` `[reject]` (blind) No test for two reports with only the second unverified, or for reason order on merge — `next(...)` over all reports and `setdefault` are existing, plain logic; unlikely in practice.
  - `[false]` `[reject]` (blind) No test that existing IDs stay put for Finance/Scope reports — IDs are per run; a new Signal in a run numbers after code-led ones like any new analyst Signal, and linked Signals keep IDs across weeks via `continue_signals`.
  - `[false]` `[reject]` (blind) No code-only eval regression for TR-04-1-U08 — `tests/evals/test_eval_dev_seed.py` asserts it stays "not assessed (code-only run)" and passes.
  - `[low]` `[patch]` (blind) `_injection_entries(signals: Any) -> list[Any]` — typed `RunSignals -> list[MergedSignal]`.
  - `[low]` `[reject]` (blind) `_Outputs.of_source` rebuilds a dict and returns None for unknown sources — SignalSource is a fixed enum; CODE → None is intended; cosmetic.
  - `[false]` `[reject]` (blind) The eval test should be marked slow — one week in process; the ten-week `test_eval_dev_seed.py` is not slow-marked either.
  - `[low]` `[patch]` (blind) No doc update for the behaviour change — `docs/adding-facts-and-signal-checks.md` still said keyword-free injections are not caught; added a sentence on analyst-reported Signals.
  - `[low]` `[reject]` (edge) Same utterance reported twice with different Speaker IDs keeps the first citation — every report's reason is gated, so a wrong Speaker ID marks the Signal unverified; rare.
  - `[false]` `[reject]` (edge) A fabricated utterance ID still raises a Signal — same as the citation finding above: marked unverified by the gate, by design.
  - `[low]` `[reject]` (edge) Skipped report's verdict lost when own Signal covers it — same as the blind finding; rare, fix adds a path.
  - `[low]` `[reject]` (edge) Ordinal above 999 raises ValueError — pre-existing documented behaviour of `assign_signal_id` in every builder; a week never holds 999 Signals.
  - `[false]` `[reject]` (edge) Finance/Scope final IDs shift by one when a Risk injection Signal is added — same as the ID finding above; no ID contract across different runs of one week.
  - `[low]` `[reject]` (intent) Work Item reports raise no Signal — the task scopes the fix to "a suspected injection on a cited utterance"; recorded in the spec's Never list.
  - `[low]` `[reject]` (intent) Existing 4.2 scorer tests were not edited — their expectations are unchanged (scorer logic unchanged; code-only dev-seed expectations still hold); the AI-run case is covered by the new eval test, expected value from the answer key.
  - `[low]` `[reject]` (intent) Merge with code's real keyword Signal is not exercised end to end — merge is unchanged code with its own tests, and the domain test uses the exact shape `compute_injections` produces.
  - `[low]` `[reject]` (intent) The real gate's unverified path is not exercised end to end — the gate's verdict reaches `build_run_signals` only through `unverified_claims`, which the domain tests feed directly; the gate itself is covered by Story 3.9 tests.
  - `[low]` `[defer]` (intent) The Error Log gap is recorded only in prose — same root cause as the blind deferral finding; recorded in frontmatter `deferred`.
  - `[medium]` `[patch]` (verification-gap) Finance-reported injections and unverified Scope/Finance injection reasons were untested; dropping FINANCE/SCOPE wiring left tests green — added a Finance-report test (with an unverified reason) and an unverified Scope reason test; each fails under the matching mutation.

## Design Notes

The new Signal belongs to the reporting analyst's source, so the merge (not new code) decides duplicates across sources and records "both sources" on the merged Signal; within a source the builder dedupes because the merge never merges within one source. Error Log entries for analyst-reported injections (FR-46 "logged in the Error Log") are not part of this fix; recorded as a deferral.

## Verification

**Commands:**
- `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run lint-imports` -- clean
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- all pass

## Auto Run Result

Status: done

**Summary:** An utterance an analyst reports under `suspected_injections` now becomes one category 7 Signal (Medium, anchored to and citing the utterance, Transcript description) of that analyst's source. The existing merge folds it into code's keyword Signal or another analyst's report of the same utterance, so one Signal lists every source. A failed gate verdict on the reason marks the Signal unverified. The seed 42 keyword-free injection TR-04-1-U08 now scores "reported by a Signal and an analyst: passed" on an AI run.

**Files changed:**
- `src/delivery_copilot/domain/reported_injections.py` -- new: one category 7 Signal per reported utterance, after the source's own Signals.
- `src/delivery_copilot/domain/run_signals.py` -- adds each completed analyst's injection Signals to the merge and their reasons to the gate-verdict lookup.
- `tests/delivery_copilot/domain/test_reported_injections.py` -- new: builder unit tests.
- `tests/delivery_copilot/domain/test_run_signals.py` -- 7 tests: new Signal, merge with code, two analysts, Finance report, unverified Risk and Scope reasons, failed analyst.
- `tests/evals/test_eval_injection_signal.py` -- new: seed 42 week 4 eval with a fake Risk Analyst.
- `docs/adding-facts-and-signal-checks.md` -- notes analyst-reported injection Signals.
- `_bmad-output/implementation-artifacts/spec-4-2-code-scored-trap-and-detail-cases.md` -- injection deferral marked closed.

**Review:** 22 findings. Patched 3 (1 medium, 2 low): Finance/Scope tests, test typing, doc sentence. Deferred 1 root cause (Error Log entry for analyst-reported injections, 2 rows). Rejected 18; reasons in the triage log.

**Follow-up review recommended:** false (one medium patched, test-only; no high).

**Verification:** ruff format --check, ruff check, mypy (442 files), lint-imports (11 kept), pytest 3974 passed (99.44%), same with GITHUB_ACTIONS=true, slow 2 passed.

**Residual risks:** No Error Log entry for analyst-reported injections (deferred). Work Item reports stay report-only. A code keyword Signal merged with an analyst report whose reason fails the gate shows as unverified.
