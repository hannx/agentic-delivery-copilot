---
title: 'Story 2.7: Risk matrix banding and code-detected RAID Signals'
type: 'feature'
created: '2026-11-30'
status: 'in-progress'
baseline_revision: 'ca97e155416535eb86bafa9f56db71bd05ad8f0b'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/adding-facts-and-signal-checks.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: ['oversized']
deferred: []
---

<intent-contract>

## Intent

**Problem:** Risk levels must be computed by code from the Program's risk matrix, never guessed by an LLM, and a blocked Dependency on the critical path must be flagged without relying on an analyst noticing it (FR-12, G-8).

**Approach:** Pure domain functions in `domain/risk.py` for banding (point and range), impact from data anchors and evidence strength, with every threshold in the Program config as defaulted fields. A Signal-only compute step `compute_raid` (order 500) raises a category 5 Signal per blocked critical-path Dependency, and a RAID Run Report section (order 500) shows those Signals.

## Boundaries & Constraints

**Always:**
- Bands, the any-5 floor, impact-anchor thresholds, the likelihood of a blocked Dependency and the impact used when nothing is quantifiable come from `ProgramConfig.risk_matrix` (all defaulted to PRD values; the TOML keeps working).
- Band levels are `RiskLevel` values; level order is band order (ascending score).
- Table-driven tests written first and seen failing; expected values hand-checked from the PRD table, never from running the code.
- Shared-file edits stay small: `program_config.py` (RiskMatrix region only), the config TOML (append), nothing in `FACT_NAMESPACES`, `run_report.py` or the pipeline.

**Never:** No LLM; no new fact namespace; no change to Signal or link-function contracts; no likelihood/impact anchor texts or Risk Analyst work (Story 3.5); no Escalations; no edit to `sprint-status.yaml`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Point banding | L, I in 1..5 (25 cells) | score L×I, PRD band; 5×1, 1×5, 5×2, 2×5 lifted to High (flag `any_five_applied`) | L or I outside 1..5 → `ValueError` |
| Range inside band | L 1–2, I 1 | scores 1–2, Low–Low, not "DM to decide" | low > high → `ValueError` |
| Range across bands | L 3–4, I 4 | scores 12–16, Elevated–High, "DM to decide" | — |
| Range with a 5 | L 4–5, I 1 | scores 4–5, Medium–High (any-5 on the 5 corner), "DM to decide" | — |
| Impact, schedule | delay 14 days, thresholds (1,5,10,20) | impact 4, anchor schedule delay | negative delay counts as 0 → impact 1 |
| Impact, cost | exposure 11 000 of budget 220 000 (5%), thresholds (0.01,0.03,0.05,0.10) | impact 4, anchor cost exposure | budget 0 → anchor not quantifiable |
| Impact, money | penalty+bonus 30 750 of contract 1 025 000 (3%), thresholds (0.0025,0.005,0.01,0.025) | impact 5, anchor milestone penalty/bonus | contract 0 → not quantifiable |
| Impact, several | schedule → 3, money → 5 | highest wins (5, money); tie → schedule, cost, money order | nothing quantifiable → None |
| Evidence strength | 2 Work Item cits, 2 utterances same speaker (1 contradicts), 1 fact | independent 4, types {Work Item, Transcript, fact}, 3 corroborate, 1 contradicts, conflicting True | empty → 0, no types |
| Blocked critical-path Dependency | DEP-01 Blocked, INT-819 on critical path, MS-05 with penalty+bonus, contract value fact | one cat-5 Signal, anchors DEP-01/INT-819/MS-05, level Critical (L4×I5=20), cites INT-819 and `contract_value.program` | Dependency not blocked or not on critical path → no Signal |
| Finance facts absent | no `contract_value.program` | Signal still raised; impact from schedule only, else `unquantified_impact` | — |

</intent-contract>

## Code Map

- `src/delivery_contracts/program_config.py` -- `RiskBand`, `RiskMatrix` (lines ~130-175): change level fields to `RiskLevel`, default bands/any-5, add `ImpactAnchors`, `blocked_dependency_likelihood`, `unquantified_impact`; `ProgramConfig.risk_matrix` gets a default.
- `src/delivery_contracts/answer_key.py:38` -- `RiskLevel`, `SignalAnchors`, `SignalCategory` (category 5 = Risk/RAID).
- `src/delivery_contracts/context.py` -- `Dependency` (status, work_item_ids, milestone_id), `Milestone` (baseline/forecast, penalty, bonus).
- `src/delivery_contracts/work_items.py:85` -- `WorkItem.on_critical_path`.
- `src/delivery_contracts/signals.py` -- `SignalProposal`, citation kinds (work_item, utterance with speaker, fact).
- `src/delivery_copilot/domain/compute.py` -- `ComputeStep`, `ComputeInputs.records`; discovered by module name `compute_<key>`.
- `src/delivery_copilot/domain/compute_finance.py` -- pattern for a Signal check; registers `contract_value.program` (order 200, so it is in the registry at order 500).
- `src/delivery_copilot/domain/report_section_finance.py` + `adapters/templates/run_report/sections/finance.html.j2` -- section pattern, compute failure notes.
- `tests/delivery_copilot/application/test_finance_answer_key.py` -- end-to-end pattern: real MCP source in process + discovered steps + answer key JSON.
- `evals/answer_keys/42/answer_key.json` -- SL-5: weeks 5-10, cat-5 Signal, anchors DEP-01, MS-05, INT-819, level Critical.

## Tasks & Acceptance

**Execution:**
- `tests/delivery_copilot/domain/test_risk.py` -- table-driven tests first: 25 cells, ranges, impact anchors, evidence strength.
- `tests/delivery_contracts/test_program_config.py` -- defaults, threshold validation (4 ascending positive values), levels must be RiskLevel.
- `src/delivery_contracts/program_config.py` -- config fields above.
- `src/delivery_copilot/domain/risk.py` -- `score_risk`, `score_risk_range`, `RatingRange`, `assess_impact`, `ImpactConsequence`, `ImpactAnchor`, `evidence_strength`, `EvidenceItem`, `Stance`.
- `tests/delivery_copilot/domain/test_compute_raid.py` then `src/delivery_copilot/domain/compute_raid.py` -- Signal-only step, datasets `dependencies`, `work_items`, `milestones`.
- `tests/delivery_copilot/domain/test_report_section_raid.py` then `src/delivery_copilot/domain/report_section_raid.py` + `adapters/templates/run_report/sections/raid.html.j2` -- shows each category 5 code Signal (ID, level, description, anchors, evidence strength); a note when the step was skipped or failed; "No blocked critical-path Dependency this week." otherwise.
- `tests/delivery_copilot/application/test_raid_answer_key.py` -- SL-5 end to end for weeks 1-10 of seed 42: Signal exactly in weeks 5-10, matching category, anchors and level.
- `config/programs/PRG-ERP.toml` -- add the impact-anchor block with comments.
- `docs/adding-facts-and-signal-checks.md` -- one line naming the RAID step.

**Acceptance Criteria:**
- Given the PRG-ERP config, when `copilot run --program PRG-ERP --week 5` runs, then the Run Report's RAID section shows a Critical category 5 Signal for DEP-01 anchored to INT-819 and MS-05.
- Given a config without `risk_matrix`, when it is loaded, then the PRD bands, any-5 = High and default impact thresholds apply.

## Spec Change Log

## Review Triage Log

## Design Notes

- Score/level ranges are computed over every integer cell of the range, so the any-5 floor is honoured on range corners; "DM to decide" = lowest level ≠ highest level.
- Impact thresholds are four minimums for impact 2, 3, 4 and 5; below the first is impact 1. Money anchor uses the Milestone's penalty + bonus terms (what is at stake if it slips), not 2.4's exposure facts, which are 0 until the forecast is late.
- Independent Citations: distinct Work Items, distinct facts, and utterances counted once per Speaker ID (one person repeating is not independent evidence).
- Signal description carries the code-computed score, e.g. "Dependency DEP-01 is Blocked on the critical path (Work Items INT-819) for Milestone MS-05: Risk Score 20 = likelihood 4 × impact 5, Critical. Impact anchor: milestone penalty and bonus at stake, 3.0% of contract value."
- Epic 2 context was not recompiled: the planning changes after it touched Stories 2.8, 3.5, 3.8 and 7.x only, and the shared file would conflict with the parallel 2.5/2.6/2.8 branches.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean.
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage thresholds hold.
- `uv run copilot run --program PRG-ERP --week 5` -- expected: RAID section shows the DEP-01 Signal.
