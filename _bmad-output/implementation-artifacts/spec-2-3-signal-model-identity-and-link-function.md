---
title: 'Story 2.3: Signal model, identity and the link function (eval matcher)'
type: 'feature'
created: '2026-11-26'
status: 'done'
baseline_revision: '17d4e7be45aecc19e81e85a69b0b91ba0f5aace3'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/spec-1-2-common-program-data-model-with-boundary-validation.md'
warnings: []
deferred:
  - summary: >-
      Decide whether every specific anchor of a Signal must be backed by a matching Citation.
    evidence: |-
      A proposal anchored to INT-402 may cite only INT-999, so the link function could match on an anchor no Citation supports. Not checkable in this contract alone (Workstream, Milestone, Assumption and Dependency anchors have no Citation kind); belongs with the verification gate's Citation support check (AD-7, Epic 3). Settle by stating the rule in the gate spec and testing it there.
    location: >-
      src/delivery_contracts/signals.py (SignalProposal)
    severity: medium (unverified)
---

<intent-contract>

## Intent

**Problem:** Analysts, the Run Report and the eval need one shared idea of what a Signal is and when two Signals are "the same"; without it, a Signal can close when its evidence grows, distinct Risks in one Workstream can merge, and the eval can disagree with the Run Report (FR-11, FR-69, AD-6).

**Approach:** Add a Signal contract in `delivery_contracts` (category, anchors, Citations, week, level, description, plus a code-assigned `signal_id`), a pure domain module that assigns `signal_id` and holds the one link function (owner decision D2), and an eval matcher in `evals/` that is that link function plus "produced Signal week no later than the run's week".

## Boundaries & Constraints

**Always:**
- Reuse `SignalCategory`, `RiskLevel` (the Signal level) and `SignalAnchors` from `delivery_contracts.answer_key`; do not redefine them.
- The agent-facing model (`SignalProposal`) has no `signal_id`; `extra="forbid"` makes an agent-supplied `signal_id` a validation error. `Signal` = proposal fields + required `signal_id`, built only by the domain function.
- `signal_id` format `SIG-<week 3 digits>-<ordinal 3 digits>` (e.g. `SIG-003-001`), validated by pattern; week is the proposal's week (detection week of the chain's first Signal).
- At least one Citation. Citation is a discriminated union on `kind`: `work_item` (`work_item_id`), `utterance` (`utterance_id` + `speaker_id`), `fact` (`fact_id`, dotted lowercase, e.g. `finance.margin_vs_plan`, at least two segments).
- Link rule (D2): same category AND (shared specific anchor among Work Item, Milestone, Assumption, Dependency, utterance IDs, OR (neither side has any specific anchor AND a shared Workstream ID)).
- The link function accepts anything exposing `category` and `anchors` (a read-only Protocol), so it serves `Signal`, `SignalProposal` and `ExpectedSignal` alike.
- Strict TDD: every test below is written and run red before its production code exists; the red runs are recorded in the Spec Change Log / Auto Run Result.

**Never:**
- No anchor or Citation field that is a person or owner ID (Speaker ID appears only inside an utterance Citation as attribution). No name checking in text (verification gate, later story).
- No LLM, I/O, clock or randomness in domain or matcher. No merging/ongoing/closed lifecycle, precision/recall or report code (later stories). Do not touch `src/mcp_delivery_data/`, `sprint-status.yaml`, or the main checkout.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Shared specific anchor | cat 5 both, both cite `INT-402` | link = True | — |
| Same category, nothing shared | cat 5, `INT-402` vs `INT-403` | False | — |
| Different category, shared anchor | cat 2 vs cat 5, both `INT-402` | False | — |
| Two Risks in one Workstream | cat 5, both `WS-INT`, one `INT-402`, other `MS-CUT` | False | — |
| Workstream-only pair | cat 3, both only `WS-INT` | True | — |
| Workstream-only vs specific | cat 3, `WS-INT` vs `WS-INT`+`INT-402` | False | — |
| Transcript-only, different utterances | cat 6, `U-0101` vs `U-0207` | False | — |
| Matcher, produced week ≤ run week | link=True, produced week 4, run week 4 | match | — |
| Matcher, produced week > run week | link=True, produced week 5, run week 4 | no match | — |
| Matcher, early detection | link=True, expected detection week 6, run week 4 | match | — |
| Proposal with no Citation | `citations=()` | — | ValidationError |
| Proposal with `signal_id` or `person_ids` | extra field | — | ValidationError |
| Category 0 or 8 | invalid | — | ValidationError |
| Bad fact ID `Margin` / `margin` | invalid | — | ValidationError |
| Ordinal < 1 or > 999 | `assign_signal_id` | — | ValueError |

</intent-contract>

## Code Map

- `src/delivery_contracts/answer_key.py` -- READ-ONLY. `SignalCategory` (IntEnum 1–7), `RiskLevel` (Low…Critical), `SignalAnchors` (six `UniqueIds` tuples, at least one required), `ExpectedSignal` (category, anchors, level, detection_week).
- `src/delivery_contracts/base.py` -- READ-ONLY. `ContractModel` (frozen, extra=forbid), `SourceId`, `Text`, `Week` (strict int ≥ 1).
- `src/delivery_contracts/transcripts.py:19` -- `Utterance` has `utterance_id` and `speaker_id`; utterance Citation mirrors these names.
- `src/delivery_contracts/signals.py` -- NEW. `FactId`, `SignalId`, Citation union, `SignalProposal`, `Signal`.
- `src/delivery_copilot/domain/signals.py` -- NEW. `Linkable` Protocol, `SPECIFIC_ANCHOR_FIELDS`, `signals_link`, `assign_signal_id`.
- `evals/matcher.py` -- NEW. `matches(produced, expected, *, run_week)`. Note: the `evals` package is at the repo root (pyproject wheel packages), not `src/evals`.
- `pyproject.toml` -- import-linter already allows domain→contracts and evals→domain/contracts; no change expected.
- `scripts/check_domain_coverage.py` -- gate becomes active (95%) once domain has statements; run on `coverage.json`.

## Tasks & Acceptance

**Execution:**
- `tests/delivery_contracts/test_signals.py` -- write first (red): field set, category 1–7, Citation kinds, ≥1 Citation, no person/owner field, rejected `signal_id` on proposal, `SignalId`/`FactId` patterns.
- `src/delivery_contracts/signals.py` -- implement the contract until green.
- `tests/delivery_copilot/domain/test_signals.py` -- write first (red): the seven link cases from the matrix (each named for its case), symmetry, `ExpectedSignal` accepted, `assign_signal_id` format/bounds/field copy.
- `src/delivery_copilot/domain/signals.py` -- implement until green.
- `tests/evals/test_matcher.py` -- write first (red): matcher cases from the matrix plus one non-linking pair.
- `evals/matcher.py` -- implement by calling `signals_link`, never re-implementing the rule.

**Acceptance Criteria:**
- Given the Signal model, when validated, then it has exactly one category 1–7, anchors, ≥1 Citation (Work Item / utterance + Speaker / fact), week, level and a code-only `signal_id`; no person or owner field exists.
- Given two Signals, when `signals_link` compares them, then every matrix link case returns the stated result, and the tests were seen failing before the function existed.
- Given a produced Signal and an answer-key entry, when `matches` runs, then it is `signals_link` AND produced week ≤ run week.
- Given the full change, when the gates run, then ruff format --check, ruff check, mypy, lint-imports, pytest (overall ≥ 85%) and domain coverage ≥ 95% pass.

## Spec Change Log

## Review Triage Log

### 2026-11-26 — Review pass
- verdicts: 19 findings — high 0, medium 1, low 10, false 7, maybe-false 1 (edge-case 5, blind 10, intent-alignment 4 divergences; verification-gap: 0 gaps)
- findings:
  - `[low]` `[patch]` edge: `assign_signal_id` given a `Signal` raises TypeError (duplicate `signal_id` kwarg) — build from SignalProposal fields only; test added.
  - `[false]` `[reject]` edge: Signal ID week may differ from `week` — by design: the ID keeps the detection week of the chain's first Signal (AD-6), so later linked Signals carry a later `week`; a validator would be wrong.
  - `[low]` `[patch]` edge: `matches` accepts bool/float `run_week` — validated with the strict `Week` type; bool/float cases added.
  - `[maybe-false]` `[defer]` edge: anchors not backed by Citations — rule belongs to the verification gate's Citation support check; deferred (medium, unverified).
  - `[low]` `[reject]` edge: `Signal` can be built directly with any `signal_id` — Analysts return `SignalProposal` (extra=forbid), so the agent boundary is closed; blocking direct construction in-process needs a factory/token mechanism (added complexity) for a misuse no caller makes yet.
  - `[low]` `[patch]` blind: same root cause as the first edge finding (assign_signal_id on a Signal) — shares that patch.
  - `[false]` `[reject]` blind: ID/week mismatch — same refutation as above.
  - `[medium]` `[patch]` blind: duplicate Citations allowed — would inflate the Citation count that evidence strength uses (Story 2.7); citations now required unique, test added. Anchor/Citation cross-check part is the deferred item above.
  - `[false]` `[reject]` blind: `speaker_id` not pinned to a format — `transcripts.Utterance.speaker_id` is a plain `SourceId`; no Speaker ID format exists to reuse, and the Citation mirrors the contract.
  - `[low]` `[patch]` blind: `run_week` looser than `Week` — same patch as the edge finding.
  - `[low]` `[patch]` blind: matcher docstring silent on `level` — docstring states level is not compared (FR-69); mismatched-level test added.
  - `[false]` `[reject]` blind: no evidence of red runs — red runs are recorded under Auto Run Result (written at finalize, which this review pass preceded); the fix is a spec edit.
  - `[low]` `[patch]` blind: `match="<field name>"` rejection tests cannot fail for the wrong reason — now match the actual error message/type.
  - `[low]` `[patch]` blind: `SignalAnchors` docstring says "expected finding" only — one docstring line in answer_key.py widened to cover produced Signals.
  - `[low]` `[reject]` blind: week cap 999 in ID but not in `Week` — a Program runs tens of weeks; capping `Week` changes a shared Story 1.2 type for a case no Program reaches; `assign_signal_id` already fails loudly.
  - `[false]` `[reject]` intent: matcher under `evals/` not `src/evals/` — the `evals` package is at the repo root by configuration (pyproject packages, AD-3); `src/evals` would not be importable as `evals`.
  - `[false]` `[reject]` intent: work not committed — the diff is a pre-commit snapshot; commits are made at finalize.
  - `[false]` `[reject]` intent: link cases built on `SignalProposal`, not `Signal` — `Signal` subclasses `SignalProposal` and `signals_link` reads only `category` and `anchors`; `test_link_accepts_signal_proposal_and_expected_signal` passes a real `Signal`.
  - `[low]` `[reject]` intent: extra `run_week >= 1` guard beyond the AC — kept as part of the strict `Week` validation patched above; harmless and tested.

## Design Notes

FR-69's "week no later than the run's week" is read as the produced Signal's week: reading it as the answer-key detection week would forbid early detection, which SM-1/FR-50 reward. FR-69's "compatible category" = same category (epic AC). `SignalAnchors` stays in `answer_key.py` for now (import, not copy); moving it to `signals.py` with a re-export is a later tidy-up.

```python
signals_link(a, b)  # a.category == b.category and (
#   shared(specific)  or  (no specific on both sides and shared(workstream_ids)))
```

## Verification

**Commands:**
- `uv run ruff format --check && uv run ruff check && uv run mypy && uv run lint-imports` -- expected: all pass
- `uv run pytest && uv run python scripts/check_domain_coverage.py coverage.json` -- expected: pass, domain ≥ 95%

## Auto Run Result

Status: done

**Summary:** Signal contract (`SignalProposal` for Analysts, `Signal` = proposal + code-assigned `signal_id`), the D2 link function and `signal_id` assignment in the domain, and the FR-69 eval matcher (link function + produced week ≤ run week).

**Files:**
- `src/delivery_contracts/signals.py` -- `SignalId`, `FactId`, Citation union (work_item / utterance+speaker / fact, unique, ≥1), `SignalProposal`, `Signal`.
- `src/delivery_contracts/answer_key.py` -- `SignalAnchors` docstring widened to produced Signals (one line).
- `src/delivery_copilot/domain/signals.py` -- `Linkable`, `SPECIFIC_ANCHOR_FIELDS`, `signals_link`, `assign_signal_id`.
- `evals/matcher.py` -- `matches(produced, expected, *, run_week)`; level and detection week not compared.
- `tests/delivery_contracts/test_signals.py`, `tests/delivery_copilot/domain/test_signals.py`, `tests/evals/test_matcher.py` -- contract, link-case, ID and matcher tests.

**TDD red runs (before production code existed):**
- `uv run pytest tests/delivery_contracts/test_signals.py --no-cov` -- `ModuleNotFoundError: No module named 'delivery_contracts.signals'`.
- `uv run pytest tests/delivery_copilot/domain/test_signals.py --no-cov` -- `ModuleNotFoundError: No module named 'delivery_copilot.domain.signals'` (all seven hand-built link cases red).
- `uv run pytest tests/evals/test_matcher.py --no-cov` -- `ModuleNotFoundError: No module named 'evals.matcher'`.
- Review patches: numbering a Signal red with `TypeError ... multiple values for keyword argument 'signal_id'`; run-week bool/float red with `DID NOT RAISE ValueError`; repeated Citation red with `DID NOT RAISE ValidationError`.

**Review:** 19 findings. Patched 7 (1 medium, 6 low): Signal renumbering, strict run week, unique Citations, level-not-compared docs + test, rejection tests matching real messages, `SignalAnchors` docstring. Deferred 1 (anchor/Citation cross-check → verification gate). Rejected 11, reasons in the Review Triage Log.

**Follow-up review recommended:** false (0 high, 1 medium patched).

**Verification:** ruff format --check, ruff check, mypy (strict), lint-imports (11 kept) pass; pytest 426 passed, total coverage 100%; `scripts/check_domain_coverage.py` domain 100% (threshold 95%).

**Residual risks:** `Signal` can still be constructed directly in-process with any valid `signal_id` (the agent boundary is closed via `SignalProposal`); `SignalAnchors` lives in `answer_key.py` and could move to `signals.py` with a re-export later.
