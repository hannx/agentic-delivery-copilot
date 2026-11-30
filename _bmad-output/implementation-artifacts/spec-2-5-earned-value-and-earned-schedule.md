---
title: 'Story 2.5: Earned Value and Earned Schedule'
type: 'feature'
created: '2026-11-30'
status: 'done'
baseline_revision: 'ca97e155416535eb86bafa9f56db71bd05ad8f0b'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/adding-facts-and-signal-checks.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: ['oversized']
deferred: []
---

<intent-contract>

## Intent

**Problem:** The Run Report shows PV, EV, AC and EAC (Story 2.4) but not the rest of the EVM set or Earned Schedule, so the DM cannot see cost and schedule drift, and near completion money-based SV/SPI hide a late project (FR-14). Earned Value ignores the Program's crediting rule: the finance step fails on 50/50.

**Approach:** Make 2.4's Earned Value follow the configured crediting rule (0/100 default, 50/50 option); add a pure `domain/evm.py` (CV, SV, CPI, SPI, ETC, Lipke's Earned Schedule, SV(t), SPI(t)); a discovered compute step `evm` (order 300) that reads 2.4's facts from the registry and registers the 2.5 namespaces for the Program and each configured Workstream, with a schedule Signal check on SV(t); and a Run Report section `evm` (order 300).

## Boundaries & Constraints

**Always:** numbers only from domain code, `Decimal`, unrounded in the registry (G-8). PV, EV, AC, EAC and budget are read from the registry, never registered again. Formulas match the generator's `mcp_delivery_data.finance_figures` (`evm_figures`, `earned_schedule`), used only as an independent oracle in tests, never imported from `delivery_copilot`. Schedule Signals use only SV(t)/SPI(t) facts. Threshold from Program config (defaulted field). Shared-file edits are minimal (one-line namespace/config additions; 2.4's EV gains the rule parameter).

**Never:** VAC, TCPI, burn-extrapolation view (Phase 2); new namespaces beyond the 2.5 rows already in `FACT_NAMESPACES`; editing `sprint-status.yaml`; Signals anchored to a person; Program-level Signals (no Program anchor exists).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Hand-checked week 3 | `finance_week_hand_checked.json` | CV, SV, CPI, SPI, ETC, ES, SV(t), SPI(t) equal fixture `expected.evm` for PRG-HC, WS-A, WS-B | none |
| 50/50 rule | same week, config 50/50 | EV WS-A 4000, WS-B 1600, Program 5600; ES WS-A 2.4, WS-B 3.0, Program 2.6667 (by hand) | none |
| No EV or AC | EV = 0 | CPI and ETC not registered; CV, SV, SPI, ES registered | none |
| No PV schedule for a scope | no PV entries | SPI and ES, SV(t), SPI(t) not registered | none |
| EV ≥ total PV | all done | ES = last planned week | none |
| Late at completion | 4-week plan, last items Done in week 6, run week 8 | money SV = 0, SPI = 1; Actual Time stops at completion week 6: SV(t) = -2 (not -4), SPI(t) = 0.6667; one category 5 Signal per Workstream citing ES facts only | none |
| Finished on time, later run | every item Done by week 4, run week 6 or 8 | SV(t) = 0, SPI(t) = 1 for every scope; no schedule Signal | none |
| Finance facts missing | finance step failed/skipped | `evm` step recorded failed or skipped with a readable reason; section says why | `FactComputationError` |
| Seed 42, weeks 1–10 | real MCP source | facts match the answer key (money 0.01, ratio/weeks 0.0001); no schedule Signal (slip < 1 week) | none |

</intent-contract>

## Code Map

- `src/delivery_contracts/facts.py:69-77` -- 2.5 namespaces already present with audience; no edit.
- `src/delivery_contracts/program_config.py:185-188` -- `EarnedValue.crediting_rule`; add `CreditingRule` alias. `Thresholds` (line 122): add `schedule_slip_weeks` (default `1`).
- `src/delivery_copilot/domain/finance.py:113-117` -- `earned_value`: add `rule`; 50/50 = half PV once the Work Item has left To Do, full PV when Done. `scope_totals` passes `rule`.
- `src/delivery_copilot/domain/compute_finance.py:42,312-322` -- drop the 0/100 guard, pass config rule. Reuse `DATASETS`, `PROGRAM_SCOPE`, `workstream_scope`.
- `src/delivery_copilot/domain/compute.py` -- `ComputeStep`, `ComputeInputs.records`, `FactComputationError` degrade path.
- `src/delivery_copilot/domain/report_section_finance.py` -- pattern (`_Shown`, failure handling) for the EVM section. Finance already lists PV/EV/AC/EAC/budget sources; the EVM source list holds only 2.5 facts so page anchors stay unique.
- `src/mcp_delivery_data/finance_figures.py:81-124` -- oracle formulas (read-only).
- `tests/mcp_delivery_data/fixtures/finance_week_hand_checked.json` -- hand-checked EVM/ES values (week 3).
- `tests/delivery_copilot/application/test_finance_answer_key.py` -- answer-key harness to mirror.
- `tests/delivery_copilot/domain/test_compute_finance.py:221` -- "50/50 not computed" test becomes "50/50 changes EV".

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/program_config.py` -- `CreditingRule` alias; `Thresholds.schedule_slip_weeks` (> 0, default 1) -- config, not code.
- `src/delivery_copilot/domain/finance.py`, `compute_finance.py` -- EV by crediting rule -- AC 1.
- `src/delivery_copilot/domain/evm.py` -- pure formulas; Lipke ES cited in docstring.
- `src/delivery_copilot/domain/compute_evm.py` -- `COMPUTE` (key `evm`, order 300): facts per scope; Signal check: category 5 (`RISK_AND_STATUS`), level High, anchor Workstream, cites `schedule_variance_time`, `spi_time`, `earned_schedule` when SV(t) ≤ −threshold.
- `src/delivery_copilot/domain/report_section_evm.py` + `adapters/templates/run_report/sections/evm.html.j2` -- table per Program and Workstream of the 11 metrics, crediting rule, schedule Signals, source list, Phase 2 note.
- `config/programs/PRG-ERP.toml` -- one line `schedule_slip_weeks = "1"`.
- Tests: `tests/delivery_copilot/domain/test_evm.py`, `test_compute_evm.py`, `test_report_section_evm.py`, `test_finance.py` and `test_compute_finance.py` (50/50), `tests/delivery_contracts/test_program_config.py`, `tests/delivery_copilot/application/test_evm_answer_key.py`, adapter render test and bootstrap page test.
- `docs/adding-facts-and-signal-checks.md`, `docs/build-log.md` -- crediting rule and schedule check; build-log entry.

**Acceptance Criteria:**
- Given PV, Work Item status history and AC for a week, when the compute step runs, then PV, EV, AC, CV, SV, CPI, SPI, EAC, ETC, SV(t), SPI(t) are facts for the Program and each Workstream, matching hand-checked values; switching the config to 50/50 changes EV as hand-checked.
- Given a late project near completion, when schedule is assessed, then schedule Signals cite SV(t)/SPI(t) facts, not `schedule_variance`/`spi`, and ES follows Lipke (docstring cites it).
- Given `copilot run --program PRG-ERP --week 7`, when the DM opens `review/run-report.html`, then the EVM section shows those metrics for the Program and each Workstream; VAC, TCPI and burn extrapolation are absent.

## Spec Change Log

### 2026-11-30 — Owner decision: Actual Time stops at completion
- Trigger: the deferred review finding (a fully earned Workstream past its last planned week got a worse SV(t) and a new schedule Signal every week); the owner approved fixing it (see Owner review).
- Amended: the "Late at completion" matrix row (Done in week 6, run week 8, SV(t) = -2) and a new "Finished on time, later run" row; Design Notes (AT rule). The item is removed from `deferred`.
- Known-bad state avoided: a Workstream that finished on time raising a High schedule Signal every week after its plan ends.
- KEEP: AT = run week while the scope is not fully earned, so seed 42 still matches the answer key; schedule Signals keep citing only time-based facts.

## Review Triage Log

### 2026-11-30 — Review pass
- verdicts: 25 findings — high 0, medium 4, low 10, false 8, maybe-false 3
- findings:
  - `[medium]` `[patch]` (verification-gap) No test renders the EVM partial's Schedule Signals block or its signals_failed note — render test added with a schedule Signal and a signals_failed failure.
  - `[low]` `[reject]` (intent) The answer-key Signal filter would miss a schedule Signal citing money SV/SPI — test_compute_evm asserts the check cites only time-based facts; the filter now uses the shared `is_schedule_signal`.
  - `[low]` `[patch]` (intent) "Near completion" is tested only at the end point (SPI exactly 1) — added a near-but-not-complete hand-worked test.
  - `[low]` `[reject]` (intent) The week 7 page test checks no figure values — values are checked against the answer key (registry) and in section tests; the page test checks structure and links.
  - `[false]` `[reject]` (intent) Lipke's formula is in the module docstring, not the function's — the AC asks for "the formula cited in the docstring"; evm.py's docstring cites it and the function points to Lipke 2003.
  - `[maybe-false]` `[reject]` (intent) PRD row 5 examples anchor slips to Milestones, the code to Workstreams — the story asks for Program and Workstream figures; anchor is part of the owner decision already recorded (category, level, threshold). If true, low.
  - `[false]` `[reject]` (intent) FR-14 "Finance Analyst interprets them" is not built — Story 2.5's ACs do not include it; the Finance Analyst arrives in Epic 3.
  - `[medium]` `[defer]` (edge) A fully earned Workstream past its last planned week gets an ever worse SV(t) and a Signal every week — grouped with the blind finding below; see `deferred` (needs the owner's decision; it contradicts the spec's own late-at-completion row).
  - `[low]` `[reject]` (edge) An all-zero plan gives ES = n — no seed or fixture has a scope with only zero-PV entries; the fix adds a guard branch.
  - `[false]` `[reject]` (edge) Leading zero-PV weeks give ES = k with EV 0 — this is Lipke's definition and the generator's; the hand-checked fixture expects WS-B ES 2.0000.
  - `[medium]` `[patch]` (blind) The spec's Paused section committed the owner's real first name in a local path — section removed at finalisation.
  - `[medium]` `[defer]` (blind) A finished Workstream raises a schedule Signal every week — same root cause as the edge finding; deferred with it.
  - `[low]` `[patch]` (blind) The Finance section change (Program PV, EV, AC rows) is not recorded — added to the build-log row; it gives every EVM link a target.
  - `[false]` `[reject]` (blind) EVM links break when the Finance section is absent — the evm step needs the finance facts (it fails without them, and a failed finance step registers nothing), so whenever the EVM table renders the Finance section shows the Program and Workstream PV, EV, AC and EAC; the week 7 page test checks every link resolves.
  - `[low]` `[patch]` (blind) Schedule-Signal recognition is duplicated by prefix match — one public `is_schedule_signal` in compute_evm, used by the section and the answer-key test.
  - `[low]` `[patch]` (blind) 50/50 by latest status is untested for Blocked, In Review, Reopened — parametrized tests added; the latest-status rule itself is the documented choice (Reopened behaves as under 0/100).
  - `[low]` `[patch]` (blind) The DM-facing failure reason reads as cut off and lists fact IDs — reworded as a full sentence naming the figures.
  - `[maybe-false]` `[reject]` (blind) No Program-level slip Signal — no Program anchor exists (G-1 anchor set); the Program SV(t) is on the page; if true, low.
  - `[false]` `[reject]` (blind) Signal text has no figures and a fixed level — descriptions are number-free by the 2.4 review decision (numbers live in the cited facts, G-8); the level is part of the owner decision already recorded.
  - `[low]` `[patch]` (blind) The page never says what the numbers mean — one dry legend line added.
  - `[false]` `[reject]` (blind) ES jumps over mid-plan zero-PV weeks — same convention as Lipke and the generator: with nothing planned in the gap, the end of the gap is on plan.
  - `[low]` `[reject]` (blind) `_Facts` duplicated with compute_finance, dead None branch in estimate_to_complete — cosmetic; sharing a helper would edit 2.4's module during a parallel wave.
  - `[maybe-false]` `[reject]` (blind) The absence test for VAC, TCPI and burn extrapolation checks acronyms only — the section's METRICS has no such rows and no namespace exists; if true, low.
  - `[false]` `[reject]` (blind) 50/50 values have one hand-checked source — the AC asks for hand-checked values; the generator has no 50/50 mode to compare with.
  - `[false]` `[reject]` (blind) Definition of Done not met, README not updated — the review is this step; the README already lists "thresholds" and the "Earned Value rule" among config contents.

## Design Notes

Formulas (generator-equal): CV = EV − AC; SV = EV − PV; CPI = EV/AC (undefined if EV or AC is 0); SPI = EV/PV (undefined if PV is 0); ETC = EAC − AC (only when EAC exists). ES (Lipke 2003, "Schedule is Different"): with cumulative PV C(0)=0..C(n) over the scope's whole plan, C = largest week with C(C) ≤ EV; ES = C + (EV − C(C)) / (C(C+1) − C(C)), capped at n. SV(t) = ES − AT, SPI(t) = ES / AT; AT = run week, or, once the scope has earned its whole plan, the week its last value-earning Work Item became Done (Lipke; owner decision 2026-11-30). Then SV(t)/SPI(t) also cite the Work Items. Departure from the generator: no PV schedule at all → ES undefined (the generator gives 0, which would fake a slip); seed 42 never hits it.

Schedule Signal: category 5 per the PRD routing matrix ("forecast slip", advisory, DM). Default threshold 1 week behind: seed 42's worst SV(t) is −0.88, matching the answer key, which has no schedule Signals. Owner to confirm category, level and threshold.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check .` -- clean
- `uv run mypy && uv run lint-imports` -- no errors, contracts kept
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- pass, coverage holds
- `uv run copilot run --program PRG-ERP --week 7` -- page has the EVM section

## Auto Run Result

**Summary:** Earned Value follows the Program's crediting rule (0/100 default; 50/50 credits half once a Work Item's latest status is not To Do). New pure EVM and Earned Schedule formulas (Lipke), an `evm` compute step (order 300) that reads 2.4's PV, EV, AC and EAC facts and registers CV, SV, CPI, SPI, ETC, ES, SV(t) and SPI(t) for the Program and each Workstream, a category 5 schedule Signal per Workstream when SV(t) is at least `schedule_slip_weeks` behind (cites only time-based facts), and the "EVM and Earned Schedule" Run Report section with a reading guide and a Phase 2 note.

**Files changed:**
- `src/delivery_contracts/program_config.py`, `config/programs/PRG-ERP.toml` -- `CreditingRule` alias; `thresholds.schedule_slip_weeks` (default 1).
- `src/delivery_copilot/domain/finance.py`, `compute_finance.py` -- EV by crediting rule; the 0/100-only guard removed.
- `src/delivery_copilot/domain/evm.py` -- pure formulas, Lipke cited.
- `src/delivery_copilot/domain/compute_evm.py` -- `evm` step, schedule Signal check, `is_schedule_signal`.
- `src/delivery_copilot/domain/report_section_evm.py`, `adapters/templates/run_report/sections/evm.html.j2` -- EVM section.
- `src/delivery_copilot/domain/report_section_finance.py` -- Program rows for PV, EV, AC so every EVM link has a target.
- `docs/adding-facts-and-signal-checks.md`, `docs/build-log.md` -- crediting rule, schedule check, build-log row.
- Tests: `test_evm.py`, `test_compute_evm.py`, `test_report_section_evm.py`, `test_evm_answer_key.py` (new); `test_finance.py`, `test_compute_finance.py`, `test_report_section_finance.py`, `test_program_config.py`, `test_run_report_html.py`, `test_bootstrap_weekly_run.py` (extended).

**Review findings:** 25 findings from four layers. 9 patched (signals render test, shared `is_schedule_signal`, readable failure reason, 50/50 share tests, near-completion test, reading guide, build-log note, Paused section with a local path removed). 1 deferred (a fully earned Workstream keeps raising a schedule Signal after its last planned week; needs the owner's decision). 15 rejected with reasons in the triage log.

**Follow-up review recommendation:** true. Patched at entry verdict: high 0, medium 2, low 7. Unverified risk: `is_schedule_signal` is now the one definition of a schedule Signal, used by the section and the answer-key test, and Story 2.7's category 5 RAID Signals have not been run against it on a merged tree.

**Verification:** `ruff format --check .`, `ruff check .`, `mypy` (192 files), `lint-imports` (11 kept) clean; `pytest` and `GITHUB_ACTIONS=true pytest`: 1998 passed each, coverage 99.19%. `uv run copilot run --program PRG-ERP --week 7` writes a page whose EVM section shows Program CV EUR -74,942.00 and PV EUR 482,559.09, equal to the answer key.

**Residual risks:** schedule Signal category (5), level (High), anchor (Workstream) and threshold (1 week) await the owner's confirmation; the deferred completed-Workstream case; after merge with main (2.6, 2.8) and 2.7, Story 2.4's test `test_week_4_raises_one_overspend_signal_for_integrations` unpacks all Signals of week 4 and may need a category filter (not this branch's change).


## Owner review (2026-11-30)

Approved by the owner, as proposed:
- Schedule Signal: category 5 (Risk and status, "forecast slip"), level High, anchored to the Workstream, threshold `thresholds.schedule_slip_weeks` = 1 week behind (SV(t) <= -1).
- Deferred edge case is to be fixed now: once a scope is fully earned, Actual Time stops at its completion week (Lipke), so a finished Workstream past its last planned week no longer gets a worse SV(t) or a new schedule Signal each week. The spec's "late at completion" row changes accordingly.

## Follow-up: completion fix (2026-11-30)

Actual Time now stops at a scope's completion week once it has earned its whole plan (`evm.completion_week`, `evm.actual_time`, used by `compute_evm`), so a finished Workstream keeps its final SV(t) instead of growing one week each week; a scope finished on time shows SV(t) = 0 and raises no schedule Signal. Built test-first (red: SV(t) -4 instead of -2, -2 and -4 instead of 0, no Work Item source). All six checks pass (see the commit). The deferred item is closed.

