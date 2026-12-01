---
title: 'Story 2.4: Fact Registry with Margin vs Plan, burn and forecast'
type: 'feature'
created: '2026-11-29'
status: 'done'
baseline_revision: '87f818637dd51fbc11a96d47d234c56acef46428'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: ['oversized']
deferred:
  - summary: >-
      Answer-key tolerance is hardcoded in the test rather than read from an eval config.
    evidence: |-
      tests/delivery_copilot/application/test_finance_answer_key.py uses CENT = Decimal("0.01"); no eval config exists yet (Epic 4). Settled when the eval config is built.
    location: >-
      tests/delivery_copilot/application/test_finance_answer_key.py
    severity: medium (unverified)
  - summary: >-
      The code overspend Signal (Workstream anchor only) does not link by D2 to the answer key's SL-1 overspend Signal, which also has Bank Gateway Work Item anchors.
    evidence: |-
      evals/answer_keys/42/answer_key.json week 4 category 3 Signal anchors INT-830, INT-846, INT-862 and WS-INT; signals_link requires a shared specific anchor when either has one. Settled by the Epic 3 analyst merge or the Epic 4 matcher run. Settled 2026-12-01 (spec-fix-eval-scoring, owner decision "One rule for both"): the overspend Signal and the answer key's background overspend findings are both anchored to the Workstream plus its Work Items at local burn that week (logged at least alert_burn_ratio x a positive Estimate), so SL-1 links in week 4 on seed 42 and every background overspend on seeds 0-99 still links.
    location: >-
      src/delivery_copilot/domain/compute_finance.py
    severity: medium (unverified)
---

<intent-contract>

## Intent

**Problem:** The Weekly Run loads a week but computes no figures. The DM cannot see Margin vs Plan, Workstream burn, the forecast at completion or Milestone penalty and bonus exposure, and later stories (2.5–2.8) have no Fact Registry or code-Signal step to plug into.

**Approach:** Add a Fact contract and per-run Fact Registry (audience rule keyed by fact namespace) in `delivery_contracts`, one domain fact resolver that rounds only at rendering, a discovered compute step in the Weekly Run pipeline (fact producers, then Signal checks, with code-assigned Signal IDs), a finance compute module with its category 3 overspend check, and a Finance Run Report section (order 200).

## Boundaries & Constraints

**Always:** money is `Decimal`, stored unrounded, rounded once at rendering (money half-up to 0.01). Formulas match the answer key generator (`mcp_delivery_data/finance_figures.py`) — that file is the independent check and is never imported from `delivery_copilot`. Every fact has ≥1 source reference or derived-from fact. Audience is never chosen by a producer: it comes from the namespace table. Signal IDs only via `assign_signal_id`. A failing or data-starved compute step degrades (recorded failure, run continues), never crashes the run. Later stories add a compute module + optional section with no edit to shared files beyond one-line additions (a namespace row).

**Never:** VAC, TCPI, burn extrapolation, CV/SV/CPI/SPI/ETC/Earned Schedule facts, the 50/50 crediting rule (Story 2.5); drawdown breakdown and its Signal (2.6); writing facts to the run folder (2.9); fact-token (`[[fact:...]]`) parsing of agent text (Epic 3); any LLM call; importing `mcp_delivery_data` from `delivery_copilot`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Week 3, seed 42 | committed data | facts equal answer key week 3 within 0.01 / 0.1 pp; no category 3 Signal | none |
| Week 4, seed 42 | WS-INT AC/PV > 1.15 | one Signal `SIG-004-001`, category 3, level High, anchor WS-INT, cites burn/AC/PV facts | none |
| No Earned Value yet | EV = 0 or AC = 0 | `eac`, `forecast_margin`, `margin_vs_plan` not registered; page shows "Not defined yet" | none |
| Finance op missing | `get_finance` gap | finance step recorded as skipped (names missing datasets); section incomplete, shows no figures | no exception |
| Rate card lacks a role | Work Item role without rate | step recorded as failed with reason; run continues | `FactComputationError` caught by compute runner, logged |
| Duplicate fact ID / unknown namespace / audience mismatch | bad producer | `FactRegistryError` / validation error stops the run (programming error) | raised |
| Malformed compute module | no `COMPUTE`, wrong type or key | `ComputeStepError` naming the module | raised at discovery |

</intent-contract>

## Code Map

- `src/delivery_contracts/signals.py` -- reuse `FactId`, `FactCitation`, `SignalProposal`, `Signal`.
- `src/delivery_contracts/answer_key.py` -- `SignalCategory.SYSTEMIC_OVERSPEND`, `RiskLevel.HIGH`, `SignalAnchors`; `ExpectedFinanceFigures` shape of the answer key.
- `src/delivery_contracts/finance.py`, `context.py` (`Milestone`), `program.py` (`Program.start_date`), `work_items.py` (`WorkItem.logged_hours`, `status_history`, `owner_role`) -- finance inputs.
- `src/delivery_contracts/program_config.py` -- `Thresholds.workstream_overspend` (0.15), `config.workstreams`.
- `src/delivery_copilot/domain/signals.py` -- `assign_signal_id(proposal, ordinal=)`.
- `src/delivery_copilot/domain/run_report.py` -- `ReportInputs` (add one defaulted field), `SectionSpec`.
- `src/delivery_copilot/domain/runs.py` -- `WeekSnapshot` (datasets absent when a gap), `SourceGap`.
- `src/delivery_copilot/application/run_report.py` -- `discover_sections` pattern to mirror for compute steps.
- `src/delivery_copilot/application/weekly_run.py` -- pipeline: insert compute between load and report; extend `StartedRun`.
- `src/delivery_copilot/adapters/templates/run_report/sections/` -- partial per section key.
- `src/mcp_delivery_data/finance_figures.py`, `detection.py:22,41` -- reference formulas (burn = AC / PV to date, > 1.15).
- `evals/answer_keys/42/answer_key.json` -- expected figures per week (test oracle, read as JSON).
- `tests/delivery_copilot/bootstrap/test_bootstrap_weekly_run.py:41` -- in-process MCP source pattern for loading real weeks in tests.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/facts.py` -- new: `FactAudience`, `FactUnit` (money, ratio, percent, hours, weeks), `SourceReference` (dataset, record_ids, workstream_id), `Fact` (audience filled from and checked against the rule), `FACT_NAMESPACES` table (includes 2.5/2.6 namespaces), `audience_for`, `fact_id(namespace, *scope)` slug helper, `FactRegistry` (unique IDs, derived-from must exist, currency, `get`). -- AD-5 contract shared by all renderers and the later client-safe check.
- `src/delivery_copilot/domain/errors.py` -- add `FactRegistryError`, `FactComputationError`, `ComputeStepError`.
- `src/delivery_copilot/domain/facts.py` -- new: `ResolvedFact` and `resolve_fact(registry, fact_id)`: the only place values are rounded and formatted.
- `src/delivery_copilot/domain/compute.py` -- new: `ComputeInputs` (snapshot, config, typed record access, missing-dataset check), `ComputeStep` (key, order, datasets, facts, signals), `ComputeFailure`, `ComputeResult`, `run_compute(inputs, steps)`.
- `src/delivery_copilot/domain/finance.py` -- new: pure formulas (cost rate, scope totals, EAC by CPI, planned/forecast margin, Margin vs Plan, Milestone exposure, burn vs plan).
- `src/delivery_copilot/domain/compute_finance.py` -- new: `COMPUTE` step registering finance facts and the category 3 overspend check.
- `src/delivery_copilot/domain/report_section_finance.py` + `adapters/templates/run_report/sections/finance.html.j2` -- new Finance section, order 200, every figure via `resolve_fact`, linked to its source list.
- `src/delivery_copilot/application/discovery.py`, `application/compute.py`, `application/run_report.py` -- shared module discovery; `discover_compute_steps()`.
- `src/delivery_copilot/application/weekly_run.py` -- run compute, pass `ComputeResult` to `ReportInputs.computed` and `StartedRun`.
- `docs/adding-facts-and-signal-checks.md`, `docs/run-report-sections.md` -- how a later story adds facts and a Signal check; ownership of namespaces.
- Tests mirroring each module; answer-key integration test over weeks 1–10 via the in-process MCP source.

**Acceptance Criteria:**
- Given a week's finance, Work Item and staffing data, when the compute step runs, then the Fact Registry holds Margin vs Plan, burn vs budget per Workstream, forecast at completion and per-Milestone penalty and bonus exposure, each with a dotted lowercase ID, `Decimal` value, unit, audience from the namespace rule and source references, matching hand-checked values and the answer key within 0.01 currency / 0.1 percentage points for every week of seed 42.
- Given a Workstream with burn more than the configured 15% over plan to date, when the run completes, then a category 3 Signal for the DM is on the run, anchored to the Workstream and citing its facts.
- Given `copilot run --program PRG-ERP --week 3`, when the DM opens `review/run-report.html`, then the Finance section shows every figure rendered by `resolve_fact`, each linking to its source references.

## Spec Change Log

## Review Triage Log

### 2026-11-29 — Review pass
- verdicts: 41 findings — high 0, medium 9, low 14, false 14, maybe-false 4
- findings:
  - `[medium]` `[patch]` (verification-gap) Finance partial's Signals block and derived-from links never rendered by a test — added week-4 page test (SIG-004-001, High, burn link) and derived-link assertion on week 3.
  - `[medium]` `[patch]` (verification-gap other) Signal-check failure hides computed figures — signal-phase failures get their own status; section still shows figures.
  - `[low]` `[reject]` (blind) Spec stale Paused section with a local path — fixed directly by removing the section (not a code change).
  - `[medium]` `[patch]` (blind) Burn compared to answer key only through Signals; 0.1 pp never exercised — burn_vs_plan now PERCENT and compared to answer-key AC/PV within 0.1 pp; budget.program compared.
  - `[low]` `[reject]` (blind) Per-Milestone exposure not oracle-checked — answer key holds only totals; hand-checked tests in test_finance/test_compute_finance cover late Milestones.
  - `[medium]` `[patch]` (blind) Failing Signal check hides every finance figure — same root cause as the verification-gap other finding; same patch.
  - `[low]` `[patch]` (blind) Burn shown as ratio next to a percent threshold — burn_vs_plan unit PERCENT; Signal description number-free.
  - `[medium]` `[patch]` (blind) Data-derived fact ID collision crashes the run — `_Facts.add` raises FactComputationError on duplicates and invalid IDs.
  - `[low]` `[reject]` (blind) FactRegistryError/ValidationError not CopilotError, traceback in CLI — after the patch, data conditions become FactComputationError (degrade); what remains are programming errors, where a traceback is acceptable; contracts cannot import domain errors.
  - `[false]` `[reject]` (blind) Quarantined data not flagged — the Finance section declares work_items/planned_value etc., so the data-gap notice marks it "Incomplete" (domain/run_report.py data_gap_notices).
  - `[low]` `[reject]` (blind) Registry mutable after compute — no caller adds facts after run_compute; sealing adds surface for an unlikely misuse.
  - `[false]` `[reject]` (blind) Program and Workstream totals disagree for unconfigured Workstreams — the answer key computes the Program over all Work Items the same way; matches the oracle.
  - `[low]` `[patch]` (blind) Docs omit signal-failure recording and wrong-week ComputeStepError — one sentence each added.
  - `[low]` `[patch]` (blind) Week-4 Signal test checks one citation — asserts all three and that they resolve.
  - `[medium]` `[patch]` (edge) Signal-check failure blanks section — grouped with the finding above.
  - `[medium]` `[patch]` (edge) Slug collision raises FactRegistryError and aborts — grouped with the collision patch.
  - `[low]` `[patch]` (edge) Source ID without ASCII letters/digits raises ValueError — converted to FactComputationError.
  - `[medium]` `[patch]` (edge) Repeated drawdown/CR/budget IDs fail UniqueIds validation — record IDs de-duplicated.
  - `[low]` `[patch]` (edge) Two Milestones with one ID — duplicate fact becomes FactComputationError.
  - `[low]` `[patch]` (edge) Several budget records for one Workstream — FactComputationError when not exactly one.
  - `[false]` `[reject]` (edge) AC with zero PV never raises an overspend Signal — the answer key leaves burn undefined without PV too (detection.workstream_burn returns None).
  - `[maybe-false]` `[reject]` (edge) PV entries for absent Work Items understate PV — would need a seed with quarantined Work Items; the data-gap notice already marks the section incomplete; if true, low.
  - `[low]` `[reject]` (edge) Burn barely above threshold renders as 115.0% — description is now number-free; table rounding at 0.1 is expected.
  - `[low]` `[reject]` (edge) Other steps' category 3 Signals listed in Finance — only the finance step raises category 3; design keeps category 3 there.
  - `[low]` `[reject]` (edge) More than 999 Signals raise ValueError — unrealistic for one run; existing assign_signal_id guard is clear.
  - `[low]` `[reject]` (edge) ImportError in discovery escapes raw — same behaviour as existing section discovery; a broken module is a programming error.
  - `[false]` `[reject]` (edge claim) FactRegistryError not in errors.py — contracts may not import domain (AD-2), so it lives in delivery_contracts/facts.py.
  - `[false]` `[reject]` (edge claim) No burn-vs-budget fact — Design Notes define burn vs plan (AC/PV), matching the answer key and FR-13 detection; budget is shown alongside.
  - `[false]` `[reject]` (edge claim) Staffing omitted — Actual Cost is logged hours × rate as in the answer key; staffing is not an input of any finance figure.
  - `[maybe-false]` `[defer]` (intent 3.1) Tolerance hardcoded in the test, not in eval config — eval config arrives with Epic 4; if true, medium.
  - `[false]` `[reject]` (intent 3.2) Burn vs plan instead of vs budget — answer key is the stated independent check (Design Notes).
  - `[false]` `[reject]` (intent 3.3) Forecast formula differs from the epic shorthand — follows the answer key, recorded in Design Notes.
  - `[false]` `[reject]` (intent 3.4) No DM-only attribute on the Signal — the Signal Category fixes the recipient (PRD routing matrix); category 3 goes to the DM only.
  - `[low]` `[reject]` (intent 3.5) No namespaces for rate card, utilisation — no such facts exist yet; unknown namespaces fail closed and the story adding them adds one line.
  - `[low]` `[patch]` (intent 3.6) Rounded figure stored in Signal description at compute time — description is now number-free.
  - `[false]` `[reject]` (intent 3.6) Answer-key test compares rounded value — comparing the rendered value is what the tolerance is about; registry values stay unrounded.
  - `[medium]` `[patch]` (intent 3.7) Signal-only steps impossible — `facts` defaults to a no-facts producer; test and doc added.
  - `[false]` `[reject]` (intent 3.7) 2.8 cannot reach quarantined records — `ComputeInputs.snapshot` exposes the full ValidationResult.
  - `[false]` `[reject]` (intent 3.7) Other categories not rendered — each later story adds its own section by design.
  - `[maybe-false]` `[reject]` (intent 3.8) Oracle is the JSON, not generator functions — the JSON is the generator's output; if true, low.
  - `[maybe-false]` `[defer]` (intent) Code overspend Signal does not link to the answer key's SL-1 Signal (no Work Item anchors) — would be settled by the Epic 3 analyst merge or Epic 4 matcher run; if true, medium.

## Design Notes

Formulas follow the answer key, which differs slightly from the epic's shorthand: income = contract value + approved Change Requests; planned margin = income − sum of Workstream budgets − contingency reserve; EAC = BAC × AC / EV (CPI method, BAC/CPI); forecast margin = income − EAC − contingency remaining; Margin vs Plan = forecast − planned. Burn vs plan = AC / PV to date (the 15% rule compares this to 1 + threshold, strictly greater). AC = logged hours × the cost rate of the Work Item's `owner_role` effective on the Monday of the logged week.

Fact IDs: `<namespace>.program`, `<namespace>.workstream.<slug>`, `<namespace>.milestone.<slug>`; slug = lowercased ID with non-alphanumerics as `_`. Audience follows G-7 (money EVM figures, budget, cost, margin, contingency are internal; contract value, CRs, penalty, bonus, SPI-type ratios are client-safe).

Ownership to avoid duplicate IDs across parallel stories: 2.4 registers `planned_value`, `earned_value` (0/100), `actual_cost`, `budget`, `eac` per scope and contingency reserve/used/remaining for the Program, because the forecast needs them; 2.5 adds the other EVM facts and 50/50; 2.6 adds drawdown breakdown facts. Steps run by `order` then key; a step's `facts` receives the registry built so far, so 2.5 can read 2.4's facts.

The code overspend Signal is anchored to the Workstream only (story AC). The answer key's SL-1 Signal also carries Bank Gateway Work Item anchors, so by D2 they do not link; recorded as deferred for Epic 3/4. Settled 2026-12-01 (spec-fix-eval-scoring): the Signal now also carries the Workstream's Work Items at local burn as anchors.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check .` -- clean
- `uv run mypy && uv run lint-imports` -- no errors, contracts kept
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- all pass, coverage thresholds hold
- `uv run copilot run --program PRG-ERP --week 3` -- Finance section on the page with Margin vs Plan EUR -182,234.70

## Auto Run Result

**Summary:** Fact contract and per-run Fact Registry with the audience rule keyed by namespace; one fact resolver (rounding only at rendering); a discovered compute step in the Weekly Run (fact producers, then Signal checks, numbered by `assign_signal_id`, failures degrade); the finance compute step with the category 3 overspend check; the Finance Run Report section (order 200); docs for adding facts and Signal checks.

**Files changed:**
- `src/delivery_contracts/facts.py` -- Fact, FactRegistry, FACT_NAMESPACES audience rule, fact_id.
- `src/delivery_copilot/domain/facts.py` -- resolve_fact: the only rounding and formatting.
- `src/delivery_copilot/domain/compute.py` -- ComputeInputs, ComputeStep (facts and signals optional), ComputeResult, run_compute.
- `src/delivery_copilot/domain/finance.py` -- pure finance formulas.
- `src/delivery_copilot/domain/compute_finance.py` -- finance facts and overspend Signal check.
- `src/delivery_copilot/domain/report_section_finance.py`, `adapters/templates/run_report/sections/finance.html.j2` -- Finance section.
- `src/delivery_copilot/domain/errors.py` -- FactComputationError, ComputeStepError.
- `src/delivery_copilot/domain/run_report.py` -- `ReportInputs.computed` (defaulted).
- `src/delivery_copilot/application/discovery.py`, `compute.py`, `run_report.py` -- shared module discovery.
- `src/delivery_copilot/application/weekly_run.py` -- compute between load and report; `StartedRun.computed`.
- `docs/adding-facts-and-signal-checks.md`, `docs/run-report-sections.md`, `docs/build-log.md` -- extension guide, cross-link, build-log entry.
- Tests: contracts, domain (facts, compute, finance, compute_finance, finance section), application (compute discovery, answer key weeks 1-10), adapter rendering, weekly run, bootstrap pages for weeks 3 and 4.

**Review findings:** 41 findings from four layers. 16 patched (signal-failure status, Signal-only steps, data conditions degrade, burn as percent and number-free Signal text, wider answer-key and page tests, docs); 2 deferred (eval-config tolerance, SL-1 linking); the rest rejected with reasons in the triage log.

**Follow-up review recommendation:** true. Patched at entry verdict: high 0, medium 9 (grouped into 6 entries), low 7. Unverified risk: the patch changed `ComputeFailure` (new `signals_failed` status) and turned validation errors inside the finance step into recorded failures; tests cover them, but no reviewer has read the patched code.

**Verification:** `ruff format --check .`, `ruff check .`, `mypy` (185 files), `lint-imports` (11 kept) all clean; `pytest` and `GITHUB_ACTIONS=true pytest`: 1864 passed each, coverage 99.23%. `uv run copilot run --program PRG-ERP --week 3` writes a page showing Margin vs Plan EUR -182,234.70 and Integrations burn 113.3%, each linked to its sources.

**Residual risks:** a 50/50 crediting rule makes the finance step fail (Story 2.5 adds it); a context (milestones) gap also skips the finance step; namespace or audience mistakes inside the finance step now degrade instead of stopping the run.
