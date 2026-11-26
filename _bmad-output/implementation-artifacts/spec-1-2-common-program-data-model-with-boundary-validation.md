---
title: 'Story 1.2: Common Program data model with boundary validation'
type: 'feature'
created: '2026-11-26'
status: 'done'
baseline_revision: 'd61658acc8cb9f4e72f7ad2daadf660144e1179f'
review_loop_iteration: 1
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
warnings: ['oversized']
deferred: []
---

<intent-contract>

## Intent

**Problem:** `delivery_contracts` is empty, so the generator (Stories 1.3–1.8), the MCP server (1.9) and the eval (Epic 4) have no shared shapes, and nothing guarantees that invalid source records are caught and counted instead of silently dropped (NFR-1, NFR-5, AD-8).

**Approach:** Add Pydantic v2 models for the Program source data, one generic boundary validator that splits a raw batch into valid models and quarantined records with reasons and counts, and the answer-key schema, all in `src/delivery_contracts/`, each built test-first from the Story 1.2 acceptance criteria.

## Boundaries & Constraints

**Always:** Pydantic 2 models, frozen, `extra="forbid"`; money is `Decimal` (finite, float input rejected); hours are non-negative `Decimal`; datetimes are timezone-aware (`AwareDatetime`), calendar dates are `date`; source IDs are non-empty strings without whitespace and are never transformed (`INT-402` stays `INT-402`); weeks are integers ≥ 1; Estimate is optional; glossary names in code (WorkItem, Transcript, Speaker ID, Assumption, Dependency, Milestone, CR Candidate, RAG Status, Signal Category); every quarantined record carries its index, source name and reasons; valid + quarantined always equals the batch size; quarantine reasons and logs contain field paths and messages, never record values (FR-43).

**Never:** `delivery_contracts` imports from any project package (AD-2); I/O, clock or randomness in this package; the full Signal model, `signal_id` or the link function (Story 2.3); Risk Score banding or any business check (domain, Epic 2); business-defect detection in the validator (duplicates, missing Estimate, past due date at creation, hours after close, hours on the wrong Work Item stay valid); editing `src/delivery_contracts/model_roles.py` (Story 3.1) or `sprint-status.yaml`; re-exports in `delivery_contracts/__init__.py`; real names or real figures in tests.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| All valid | 3 valid Work Item dicts | 3 models, 0 quarantined, counts 3/3/0 | none |
| Missing required field | Work Item dict without `workstream_id` | quarantined, reason names `workstream_id` and "missing" | logged as warning, no values |
| Wrong type | `logged_hours` is `"lots"` | quarantined with field path | same |
| Negative hours | weekly hours `-4` | quarantined, reason names the hours field | same |
| Not a mapping | raw record is a string or `None` | quarantined with "not an object" reason | same |
| Naive datetime | status change without timezone | quarantined | same |
| Money as float | contract value `1000.5` (float) | quarantined | same |
| FR-2 defects | duplicate pair, no Estimate, due date before creation, hours after close, hours on wrong item | all valid, none quarantined | none |
| ID form | `"INT-402"` | stored exactly as `"INT-402"` | `" INT-402"`, `""` quarantined |

</intent-contract>

## Code Map

- `src/delivery_contracts/__init__.py` -- package docstring only; leave untouched (shared with Story 3.1).
- `src/delivery_contracts/model_roles.py` -- owned by Story 3.1 in a parallel branch; do not create or edit.
- `pyproject.toml` -- `pydantic>=2.11` already a dependency (2.14.4 locked); mypy strict with the pydantic plugin; no change expected.
- `tests/conftest.py` -- fixtures `repo_root`, `venv_bin`; pytest runs `--import-mode=importlib`, so every test file needs a unique basename and no `__init__.py`.
- `tests/test_skeleton.py` -- checks packages have mirror dirs; adding modules (not packages) needs no change. `tests/delivery_contracts/` exists and is empty.
- `tests/test_import_contracts.py` -- AD-2 contract "delivery_contracts imports nothing from the project" already enforced.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/base.py` -- `ContractModel` base (frozen, forbid extra); `SourceId` (str, pattern `^\S+$`, kept as given); `UniqueIds` (tuple of `SourceId`, duplicates rejected); `Text` (must contain a non-whitespace character); `Money` (finite Decimal, float and bool rejected, may be negative only where a field says so) and `NonNegativeMoney` (Money ≥ 0); `Hours` (finite Decimal ≥ 0, float and bool rejected); `Week` (strict int ≥ 1, bool and float rejected) and `WeekCount` (strict int ≥ 1, for a number of weeks). One shared before-validator rejects float and bool for every Decimal quantity.
- `src/delivery_contracts/program.py` -- `Program` (ID, name, start date, `weeks: WeekCount`), `Workstream`, `Person` (fictional owner: ID, display name, role), `StaffingRecord` (week, Workstream, person, role, allocation 0–1 and absence days ≥ 0, both rejecting float and bool).
- `src/delivery_contracts/work_items.py` -- `WorkItem` (ID, Workstream, title, type, optional severity, owner role and owner ID, optional Estimate, weekly logged hours, status history ≥ 1 entry in non-decreasing `changed_at` order, created at, baseline and current start/due dates with no ordering rule, acceptance criteria, requirement links and Dependency IDs as `UniqueIds`, on critical path); `logged_hours` has at most one entry per (week, person). Severity is optional because only some Work Item types carry one (bugs; Story 1.6 needs it for the cosmetic-bug trap). Enums for status, type, severity.
- `src/delivery_contracts/transcripts.py` -- `Transcript` (ID, week, held at, participants ≥ 1 with Speaker ID and role, utterances in spoken order) and `Utterance` (utterance ID, Speaker ID, text); Speaker IDs and utterance IDs unique, every Speaker ID is a participant.
- `src/delivery_contracts/finance.py` -- `Contract` (contract value, currency, planned margin as `NonNegativeMoney` amount, signed on); `RateCardEntry` (role, hourly bill rate and hourly cost rate, so cost per Work Item and week = logged hours × rate; single currency = the contract's, documented); `WorkstreamBudget`; `PlannedValueEntry` per **Work Item** and week (FR-4: time-phased Planned Value per Work Item and week); `ContingencyReserve`; `ContingencyDrawdown` (amount > 0, optional link to Work Item, Risk or Dependency; unlinked is valid, FR-15); `MilestonePayment`; `ApprovedChangeRequest`. Every amount that cannot be negative uses `NonNegativeMoney` (all of them in this story).
- `src/delivery_contracts/context.py` -- `Milestone` (baseline and forecast dates, optional penalty and bonus as `NonNegativeMoney`); `Assumption` (ID, description, owner role, status per week: enum Open / Validated / Invalidated); `Dependency` (ID, description, owner role, provider type enum Workstream / Client / Third party, needed by, status enum Open / Blocked / Resolved, Work Item IDs and optional Milestone ID); `MasterDataTable` (ID, name, owner role, `critical: bool`, `readiness_pct` Decimal 0–100, readiness status enum Not started / In progress / Ready); `Sku` (ID, table ID, description, cleansing status); `UatScenario` (blocking SKU IDs as `UniqueIds`, primary blocking SKU must be among them).
- `src/delivery_contracts/boundary.py` -- `validate_records(model, raw, *, source)`; `source` must be non-empty `Text`, checked once at entry (raise `ValueError` before touching records). Returns `ValidationResult` (valid models, `QuarantinedRecord`s with index, source, reasons and the raw record kept for later inspection with `repr=False`, counts). Reasons never contain values or unknown key names: for an `extra_forbidden` error the path segment is replaced by `<unknown field>`. One warning logged per quarantined record, with structured `extra` fields `source`, `record_index`, `reasons`, and no record content.
- `src/delivery_contracts/answer_key.py` -- `SignalCategory` (1–7), `RiskLevel`, `RagStatus`, `CRSourceType` (FR-16), `DataDefectType` (FR-2 five types plus `Unlinked contingency drawdown`, FR-15); `SignalAnchors` with all AD-6 anchor types as `UniqueIds`: Work Item, Workstream, Milestone, Assumption, Dependency, utterance (at least one anchor of any type); `ExpectedSignal`, `ExpectedRisk`, `ExpectedIssue`, `ExpectedCRCandidate` (each with optional `storyline_id`, anchors, `detection_week`); `ExpectedDataDefect` (defect type, Work Item IDs and drawdown IDs as `UniqueIds`, at least one of the two non-empty, detection week); `ExpectedRagStatus` (subject type enum Workstream / Milestone, subject ID, status, optional storyline ID); `Storyline` (detection week ≥ start week); `WeeklyAnswerKey` (no item's detection week later than its `week`; one RAG Status per (subject type, subject ID)); `FollowUpAnswer` (question, unique Pareto SKU IDs ≥ 1); `AnswerKey` (≥ 1 week; unique weeks and storyline IDs; every item's `storyline_id` refers to a listed storyline; an item linked to a storyline is not detected before the storyline's start week).
- `tests/delivery_contracts/test_*.py` -- one test file per module, unique basenames, written and seen failing first; covers every matrix row and AC, every `min_length=1` rule (empty `AnswerKey.weeks`, empty `Transcript.participants`, `ExpectedDataDefect` with no IDs), every rule above, a `Transcript` and a `UatScenario` passed through `validate_records` (model-validator messages reach the reasons), an unknown key through the boundary (its name absent from reasons and logs), two records with the same `work_item_id` both valid (duplicates are business defects), and the log record's `extra` fields.

**Acceptance Criteria:**
- Given `delivery_contracts`, when a test inspects the models, then each listed entity exists with the listed fields, money fields are typed `Decimal`, datetime fields reject naive values, and source IDs round-trip unchanged.
- Given the answer-key schema, when a test builds a one-week answer key with an expected Signal (Signal Category, anchors, level, detection week), Risk, Issue, CR Candidate, data defect, RAG Status and the Follow-up answer (Pareto SKU set), then it validates; a category outside 1–7, an expected Signal with no anchor, or duplicate weeks fail.
- Given `uv run ruff format --check`, `ruff check`, `mypy`, `lint-imports`, `pytest`, then all pass with overall coverage ≥ 85%.

## Spec Change Log

### 2026-11-26 — Review loop 1 (bad_spec)
- **Triggering findings:** first pass missed FR data the later stories need (Planned Value per Work Item, planned margin, Master Data readiness and criticality, Assumption and Dependency owner and status, all AD-6 anchor types, unlinked-drawdown defect, Milestone RAG subject type) and lacked structural rules (non-negative money, float/bool rejection for all quantities, blank text, empty `source` crash, unknown key names in reasons, status-history order, duplicate IDs, answer-key cross-references); severity was required on every Work Item.
- **Amended:** `Tasks & Acceptance → Execution` (all module tasks and the test task).
- **Known-bad state avoided:** schemas that Stories 1.3–1.6 cannot fill without breaking changes; an answer key whose items can point at missing storylines or later weeks; a batch that crashes on an empty source name.
- **KEEP:** the first-pass implementation is saved at `/private/tmp/claude-501/-Users-hanna-Coding/e37915c5-29d6-439d-9570-db18c0ec4a69/scratchpad/story-1-2-pass1.patch` (applies to `baseline_revision` with `git apply`). Keep its module split, naming, `ContractModel`, `validate_records` signature and `ValidationResult` shape, `include_input=False` reasons, test style (one file per module, `_valid_*` dict fixtures, parametrised bad values) and all its passing tests unless an amended rule changes their expectation. Start from that patch, then add each amended rule test-first (see the new test fail, then implement).

## Review Triage Log

### 2026-11-26 — Review pass
- verdicts: 36 findings — high 1, medium 16, low 16, false 3, maybe-false 0
- findings:
  - `[medium]` `[bad_spec]` blind: Money accepts negative values on contract value, rates, budgets, payments, drawdowns — amended: `NonNegativeMoney` on every amount, drawdown > 0.
  - `[low]` `[bad_spec]` blind: Hours, allocation, absence days accept float and bool — amended: shared float/bool rejection for all Decimal quantities.
  - `[low]` `[bad_spec]` blind: `Text` accepts whitespace-only strings — amended: needs a non-whitespace character.
  - `[medium]` `[bad_spec]` blind: empty `source` makes the first invalid record raise and lose the batch (reproduced by edge hunter) — amended: check `source` at entry.
  - `[low]` `[bad_spec]` blind: `extra_forbidden` errors put the unknown key name (source content) into reasons and logs — amended: `<unknown field>` placeholder plus test.
  - `[medium]` `[bad_spec]` blind: answer key has no cross-reference checks (dangling `storyline_id`, detection week vs holding week, before storyline start) — amended: `WeeklyAnswerKey` and `AnswerKey` validators.
  - `[medium]` `[bad_spec]` blind: duplicate IDs inside ID lists (e.g. `UatScenario.blocking_sku_ids`) skew the Pareto count — amended: `UniqueIds`.
  - `[medium]` `[bad_spec]` blind: no status-history order or date-range rules — amended: `status_history` non-decreasing; date ranges rejected as a rule (real trackers allow inverted dates; they are for checks, not quarantine).
  - `[low]` `[bad_spec]` blind: `Program.weeks` reuses `Week` for a count; no upper bound — amended: `WeekCount`; range against Program length is cross-record and left to the loader (Story 1.9).
  - `[medium]` `[bad_spec]` blind: `ExpectedRagStatus.subject_id` cannot tell Workstream from Milestone — amended: subject type enum.
  - `[low]` `[reject]` blind: rate card currency/effective_to, utterance order, owner_role duplication, two-way Dependency links, severity vs RiskLevel — single currency is documented; JSON arrays keep utterance order; the rest are generator consistency concerns with no consumer yet; severity and risk level are different concepts.
  - `[medium]` `[bad_spec]` blind: validator tested only with `WorkItem`; missing tests for Expected* anchors, bad enums, log `extra` — amended: test task lists them.
  - `[medium]` `[bad_spec]` vgap: three `min_length=1` rules (`AnswerKey.weeks`, `ExpectedDataDefect.work_item_ids`, `Transcript.participants`) untested — amended: test task lists them.
  - `[medium]` `[bad_spec]` edge: empty `source` crash (same root cause as blind row 4).
  - `[false]` `[reject]` edge: non-`ValidationError` exceptions crash the batch — model validators raise `ValueError`, which Pydantic wraps; no reachable path raises `TypeError` on any input shape.
  - `[low]` `[reject]` edge: `raw` passed as one Mapping or str is iterated per key/char — developer misuse against the documented signature; a guard adds a branch for a case never seen.
  - `[low]` `[bad_spec]` edge: unknown key names in reasons (same root cause as blind row 5).
  - `[low]` `[bad_spec]` edge: whitespace-only `Text` (same as blind row 3).
  - `[low]` `[bad_spec]` edge: Hours accept float (same as blind row 2).
  - `[low]` `[bad_spec]` edge: allocation/absence accept float or bool (same as blind row 2).
  - `[low]` `[bad_spec]` edge: `week=True` read as week 1 — amended: strict `Week`.
  - `[medium]` `[bad_spec]` edge: negative or zero money (same as blind row 1).
  - `[low]` `[reject]` edge: inverted baseline/current date ranges — real tracker data can contain them; they are business defects for checks, not schema errors (see blind row 8).
  - `[medium]` `[bad_spec]` edge: `status_history` out of order makes the last entry wrong (same as blind row 8).
  - `[medium]` `[bad_spec]` edge: duplicate `WeeklyHours` per (week, person) double-count burn — amended: unique per (week, person).
  - `[medium]` `[bad_spec]` edge: item detection week differs from its week (same as blind row 6).
  - `[medium]` `[bad_spec]` edge: dangling storyline IDs (same as blind row 6).
  - `[low]` `[bad_spec]` edge: duplicate RAG subject in one week — amended: one RAG Status per subject.
  - `[low]` `[bad_spec]` edge: duplicate blocking SKU IDs (same as blind row 7).
  - `[false]` `[reject]` intent: models not re-exported from the package `__init__` — the task requires shared `__init__.py` changes to stay minimal (parallel Story 3.1); submodule imports satisfy "defines".
  - `[medium]` `[bad_spec]` intent: quarantine keeps only reasons, not the record, so nothing can be inspected later — amended: raw record kept on `QuarantinedRecord` (`repr=False`, never logged).
  - `[low]` `[reject]` intent: integer source IDs are rejected rather than kept — adapters hand strings to the contracts; JSON source IDs are strings; converting would itself change the given form.
  - `[low]` `[bad_spec]` intent: duplicate Work Item ID not shown valid at the boundary — amended: test that two records with one ID both pass.
  - `[medium]` `[bad_spec]` intent: answer-key RAG Status not tied to a storyline — amended: optional storyline ID on `ExpectedRagStatus`.
  - `[high]` `[bad_spec]` intent: FR-72/FR-4 data missing (Master Data readiness and criticality, Assumption/Dependency owner and status; coordinator also found Planned Value per Workstream instead of per Work Item, no planned margin, anchors limited to Work Item and utterance, no unlinked-drawdown defect type, severity required on all Work Items, rate card labelled daily) — amended module tasks.
  - `[false]` `[reject]` intent: TDD order unverifiable from the diff — the implementer reported the red run (all modules missing) before writing code; re-derivation repeats it for every new rule.

### 2026-11-26 — Review pass (loop 1)
- verdicts: 36 findings — high 0, medium 4, low 29, false 3, maybe-false 0
- findings:
  - `[medium]` `[patch]` vgap: detection-week and storyline rules not tested per category — parametrized per category; `issues` added to the unknown-storyline test.
  - `[false]` `[reject]` intent: quarantine lives in a return value, not at the adapter — AD-8 places persistence at the adapter boundary (SourcePort, Story 1.9/2.1); this story ships the shared mechanism.
  - `[low]` `[reject]` intent: more than the three named invalid kinds are quarantined — each extra rule is structural (unknown field, float money, duplicate IDs, history order), none matches an FR-2 business defect; the FR-2 test proves those stay valid.
  - `[low]` `[reject]` intent: JSON float amounts are rejected — deliberate (guidelines: money is Decimal, never float); adapters parse JSON with `parse_float=Decimal`.
  - `[low]` `[reject]` intent: IDs with whitespace are quarantined — carried from pass 1 (adapters hand string IDs; whitespace IDs are malformed).
  - `[false]` `[reject]` intent: calendar dates are naive — the AC says datetimes are timezone-aware; `date` has no time and no timezone.
  - `[low]` `[reject]` intent: Follow-up answer is per Program, not per week — there is one UJ-1 Follow-up question with one expected answer; the AC lists it next to, not inside, the per-week items.
  - `[low]` `[reject]` intent: TDD red run not visible in the diff — implementer reported red runs on both passes (pass 2: 33 failed + 3 import errors); recorded here.
  - `[false]` `[reject]` intent: FR-2 defects tested with hand-built stand-ins — the generator does not exist yet (Story 1.3+); stand-ins are the only possible surface.
  - `[low]` `[patch]` edge: non-string mapping keys leak via `invalid_key` loc — masked as `<unknown field>`.
  - `[low]` `[reject]` edge: a Mapping whose iteration raises aborts the batch — exotic custom Mapping, never produced by JSON parsing.
  - `[low]` `[reject]` edge: `QuarantinedRecord` holding a dict is unhashable — nothing hashes it.
  - `[low]` `[reject]` edge: caller mutating the raw record after validation — in-process caller-owned data; copying adds cost for a case never seen.
  - `[low]` `[reject]` edge: `category` accepts True/"4"/4.0 — strict enum mode would also reject plain JSON ints in python mode; low harm.
  - `[medium]` `[patch]` edge: defect type not tied to ID kind — validator per type.
  - `[low]` `[patch]` edge: `Duplicate` defect with one Work Item ID — needs ≥ 2.
  - `[low]` `[patch]` edge: bool fields coerce "yes"/0/1 — strict bools.
  - `[low]` `[patch]` edge: `absence_days` unbounded — capped at `DAYS_PER_WEEK = 7`.
  - `[low]` `[patch]` edge: `planned_margin` > `contract_value` accepted — validator.
  - `[low]` `[reject]` edge: zero-width-only text passes — unlikely in generated or tracker data; a Unicode-category check adds complexity.
  - `[low]` `[reject]` edge: severity not tied to type — spec makes severity optional; real trackers set severity inconsistently; Story 1.6 controls the trap data.
  - `[low]` `[patch]` edge: claim that reasons never hold key names fails for `invalid_key` (same root cause as edge row 1).
  - `[medium]` `[patch]` blind: `record` emitted by `model_dump()` — `exclude=True` plus test.
  - `[low]` `[patch]` blind: money-as-float matrix row not exercised through the boundary — test added.
  - `[low]` `[patch]` blind: money-field completeness test only checks a hard-coded length — derived from `model_fields`.
  - `[medium]` `[patch]` blind: defect type vs ID kind (same root cause as edge row 6).
  - `[low]` `[patch]` blind: CR source type not tied to anchors — phrase needs an utterance, reopened a Work Item, contradiction both (FR-16).
  - `[low]` `[patch]` blind: contract value 0, margin above value (same root cause as edge row 10) — contract value > 0 too.
  - `[low]` `[patch]` blind: rate-card cost rule ambiguous (which role, which effective date) — docstring states owner role and latest entry on or before the week.
  - `[low]` `[reject]` blind: Dependency provider not identified — the Dependency ID is the AD-6 anchor; provider identity has no consumer in Phase 1 stories.
  - `[low]` `[patch]` blind: weekly status handled unevenly — module docstring states the per-week snapshot design and why Assumption keeps its history.
  - `[low]` `[reject]` blind: answer-key week order/gaps and storyline coverage not checked — the eval looks weeks up by number; a week with nothing expected may be absent.
  - `[low]` `[patch]` blind: validator errors do not name the failing item — messages carry list name and index.
  - `[low]` `[patch]` blind: `absence_days` unbounded (same root cause as edge row 9).
  - `[low]` `[patch]` blind: no batch summary log line — one summary line with counts.
  - `[low]` `[patch]` blind: `PositiveMoney` defined in finance.py — moved to base.py.

## Design Notes

- **Signal level:** neither the PRD nor the epics define a Signal level scale. The answer key uses `RiskLevel` (Low, Medium, Elevated, High, Critical, the FR-12 bands) for both expected Signals and Risks; Story 2.3 should reuse `SignalCategory`, `RiskLevel` and `SignalAnchors` from `answer_key.py` (or move them to a shared module) rather than redefine them.
- The validator is a pure generic function in `delivery_contracts` so every adapter (MCP client, config, LLM output) uses the same quarantine shape (AD-8). It works on parsed Python objects, not JSON text.
- Quarantine reasons come from Pydantic error `loc` and `msg` only; `input` is never copied, so synthetic or future real personal data does not leak into logs.

## Verification

**Commands:**
- `uv run ruff format --check && uv run ruff check && uv run mypy && uv run lint-imports` -- expected: all exit 0
- `uv run pytest` -- expected: all pass, overall coverage ≥ 85%
- `uv run python scripts/check_domain_coverage.py coverage.json` -- expected: domain gate skipped (no domain statements)

## Auto Run Result

**Summary:** `delivery_contracts` now holds the Program source data model (Program, Workstream, Person, staffing, Work Items, Transcripts, contract and finance records, Milestones, Assumptions, Dependencies, Master Data tables, SKUs, UAT scenarios), one generic boundary validator that quarantines invalid records with reasons and counts, and the answer-key schema (per-week expected Signals, Risks, Issues, CR Candidates, data defects, RAG Statuses, storylines with detection weeks, and the Follow-up answer).

**Files:**
- `src/delivery_contracts/base.py` -- shared field rules: `ContractModel`, `SourceId`, `UniqueIds`, `Text`, `Money`/`NonNegativeMoney`/`PositiveMoney`, `Hours`, `Week`, `WeekCount`.
- `src/delivery_contracts/program.py` -- Program, Workstream, Person, StaffingRecord.
- `src/delivery_contracts/work_items.py` -- WorkItem with hours, status history and enums.
- `src/delivery_contracts/transcripts.py` -- Transcript, Participant, Utterance.
- `src/delivery_contracts/finance.py` -- contract, rate card, budgets, Planned Value, contingency, payments, approved CRs.
- `src/delivery_contracts/context.py` -- Milestone, Assumption, Dependency, MasterDataTable, Sku, UatScenario.
- `src/delivery_contracts/boundary.py` -- `validate_records`, `ValidationResult`, `QuarantinedRecord`.
- `src/delivery_contracts/answer_key.py` -- answer-key enums and models with cross-reference rules.
- `tests/delivery_contracts/test_*.py` -- one test file per module (316 tests in the full suite).

**Review findings:** pass 1 (36 findings) looped back once as bad_spec (spec amended, code re-derived from the saved patch, test-first). Pass 2 (36 findings): 15 patch entries applied (medium 3 entries: per-category answer-key tests, defect type vs ID kind, raw record in dumps; the rest low); 0 deferred; 18 rejected with reasons in the triage log.

**Follow-up review recommended:** true. Two or more medium entries were patched in pass 2. Unverified risk: the cross-field validators added in the patch round (`ExpectedDataDefect` type/ID rules, `ExpectedCRCandidate` source-type/anchor rules, position-bearing messages, batch summary log) were checked by tests but not by an independent reviewer.

**Verification:** `uv run ruff format --check`, `ruff check`, `mypy` (strict), `lint-imports` (11 kept) all pass; `uv run pytest` 316 passed, overall coverage 100%; domain coverage gate skipped (no domain statements). Red runs reported by the implementer: pass 1 all modules missing; pass 2 33 failed + 3 import errors; patch round every new test failed first except two that covered existing behaviour.

**Residual risks:** enum values and field names are this story's choices; Stories 1.3–1.7 must produce them exactly. `Week` is a strict int, so the generator must write weeks as JSON integers. Money and hours reject JSON floats, so adapters must parse with `parse_float=Decimal`. Signal level reuses `RiskLevel`; Story 2.3 should reuse `SignalCategory`, `RiskLevel` and `SignalAnchors`.

