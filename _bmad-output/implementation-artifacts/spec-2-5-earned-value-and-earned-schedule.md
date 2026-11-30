---
title: 'Story 2.5: Earned Value and Earned Schedule'
type: 'feature'
created: '2026-11-30'
status: 'in-review'
baseline_revision: 'ca97e155416535eb86bafa9f56db71bd05ad8f0b'
review_loop_iteration: 0
followup_review_recommended: false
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
| Late at completion | week 6 of a 4-week plan, every item Done | money SV = 0, SPI = 1; SV(t) = -2, SPI(t) = 0.6667; one category 5 Signal per Workstream citing ES facts only | none |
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

## Review Triage Log

## Design Notes

Formulas (generator-equal): CV = EV − AC; SV = EV − PV; CPI = EV/AC (undefined if EV or AC is 0); SPI = EV/PV (undefined if PV is 0); ETC = EAC − AC (only when EAC exists). ES (Lipke 2003, "Schedule is Different"): with cumulative PV C(0)=0..C(n) over the scope's whole plan, C = largest week with C(C) ≤ EV; ES = C + (EV − C(C)) / (C(C+1) − C(C)), capped at n. SV(t) = ES − AT, SPI(t) = ES / AT, AT = run week. Departure from the generator: no PV schedule at all → ES undefined (the generator gives 0, which would fake a slip); seed 42 never hits it.

Schedule Signal: category 5 per the PRD routing matrix ("forecast slip", advisory, DM). Default threshold 1 week behind: seed 42's worst SV(t) is −0.88, matching the answer key, which has no schedule Signals. Owner to confirm category, level and threshold.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check .` -- clean
- `uv run mypy && uv run lint-imports` -- no errors, contracts kept
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- pass, coverage holds
- `uv run copilot run --program PRG-ERP --week 7` -- page has the EVM section

## Paused (token budget, 2026-11-30)

State: implementation done and verified (ruff format/check, mypy, lint-imports 11 kept, pytest and `GITHUB_ACTIONS=true pytest` 1983 passed, coverage 99.19%; matrix test audit passed). Committed as a WIP commit. The step-04 review had just started; its four reviewers were stopped before reporting, so no findings exist yet and the Review Triage Log is empty.

Resume steps:
1. `cd /Users/hanna/Coding/adc-wt/story-2-5` (branch `story-2-5-evm`); confirm `git status` is clean.
2. Re-render bmad-build-auto (`uv run --no-cache _bmad/scripts/render_skill.py --project-root <worktree> --skill <worktree>/.claude/skills/bmad-build-auto`) and invoke it with this spec file: `status: in-review` routes straight to step-04.
3. Step-04: write the diff since `baseline_revision` (ca97e155416535eb86bafa9f56db71bd05ad8f0b) to a temp file and launch the four review layers (blind, edge-case with this spec as claims file, verification-gap, intent-alignment) in one message; triage, patch, log.
4. Finalize: Auto Run Result, `status: done`, delete this Paused section, rerun all six checks, commit (hooks on, no push, no merge). Do not touch `sprint-status.yaml`.
5. Owner walkthrough: `uv run copilot run --program PRG-ERP --week 7`, then open `runs/PRG-ERP/<run_id>/review/run-report.html`, section "EVM and Earned Schedule".
