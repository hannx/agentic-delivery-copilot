---
title: 'Story 2.7: Risk matrix banding and code-detected RAID Signals'
type: 'feature'
created: '2026-11-30'
status: 'done'
baseline_revision: 'ca97e155416535eb86bafa9f56db71bd05ad8f0b'
review_loop_iteration: 0
followup_review_recommended: true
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

### 2026-11-30 — Review pass
- verdicts: 24 findings — high 0, medium 4, low 13, false 7, maybe-false 0
- findings:
  - `[false]` `[reject]` Intent (a): "DM to decide" only at function level, no run caller — the AC asks for the banding function; Story 3.5 is the caller (epics.md: "code computes each Risk Score and level with the Story 2.7 function").
  - `[false]` `[reject]` Intent (b): contradiction never produced in a run — code Signals carry no contradicting evidence; stance comes with analyst evidence in 3.5; the function and its tests cover it.
  - `[low]` `[reject]` Intent (c): cost-exposure anchor not fed from run data — a Dependency record has no cost exposure in the data; the anchor is for 3.5's analyst Risks; wiring needs new data, not a direct fix.
  - `[false]` `[reject]` Intent (d): code defaults for bands/any-5 — the task brief asks for "defaulted fields" in the Program config; the function reads only the config (test `test_bands_and_the_any_five_floor_come_from_the_config`).
  - `[medium]` `[patch]` Intent (e): no end-to-end test from seeded data to rendered RAID section — grouped with VG gap below. Applied in 9a91909 with tests.
  - `[false]` `[reject]` Intent (f): choices the intent does not state — descriptive list; each choice is recorded in Design Notes or config comments.
  - `[false]` `[reject]` Blind 1: RAID section shows every category 5 Signal — `ComputeResult.signals` holds code Signals only (compute step), so all category 5 there come from code; analyst Signals are a separate path (Epic 3).
  - `[low]` `[reject]` Blind 2: Dependency/Milestone records not cited — the Citation contract has no Dependency or Milestone kind; they are anchors; fixing needs a contract change or new facts.
  - `[medium]` `[patch]` Blind 3: on-time Milestone rates lower (Medium) than no Milestone (Elevated) — confirmed in `_consequence`; patched: schedule anchor used only when forecast late. Applied in 9a91909 with tests.
  - `[medium]` `[patch]` Blind 4: missing contract value silently lowers the level — confirmed; patched: description says the money anchor was not quantified. Applied in 9a91909 with tests.
  - `[low]` `[patch]` Blind 5: half-even rounding shows 0.25% as 0.2% — confirmed; patched with ROUND_HALF_UP. Applied in 9a91909 with tests.
  - `[low]` `[reject]` Blind 6: cost anchor never used in runs — same as Intent (c).
  - `[low]` `[reject]` Blind 7: contradicting display never triggers; contract value counted as evidence — template branch is for 3.5 evidence; counting the cited fact follows the AC ("number of independent Citations").
  - `[low]` `[patch]` Blind 8: any-5 lift not shown in description; `dm_to_decide` docstring — patched: description names the any-5 rule; docstring fixed. Unused `score_risk_range` is for 3.5 (see Intent (a)). Applied in 9a91909 with tests.
  - `[low]` `[reject]` Blind 9: score only in description text — Signal contract has no score field and the AC needs none; a structured Risk record is Story 3.5 (AD-16 Risk ID); adding fields widens a shared contract.
  - `[low]` `[reject]` Blind 10: `needed_by` ignored — FR-12 names Milestone delay, not needed-by slippage; would add a new anchor.
  - `[low]` `[reject]` Blind 11: config changes not documented outside TOML — the TOML is the commented config reference; band names were already exactly the RiskLevel values.
  - `[low]` `[reject]` Blind 12: answer-key test hard-codes Critical / separate harness — the hard-coded values equal the answer key; a shared fixture is refactoring across another story's file.
  - `[medium]` `[patch]` Edge 1: contract value absent lowers level silently — grouped with Blind 4. Applied in 9a91909 with tests.
  - `[low]` `[reject]` Edge 2: duplicate Dependency IDs give two Signals — unlikely in source data and the link function de-duplicates same-category Signals sharing a Dependency anchor.
  - `[low]` `[reject]` Edge 3: duplicate Milestone IDs, last wins — unlikely; a guard adds a new failure path.
  - `[low]` `[patch]` Edge 4: band levels accepted out of RiskLevel order — config validation at the boundary; patched with a validator and test. Applied in 9a91909 with tests.
  - `[false]` `[reject]` Edge 5: bool/non-int ratings — mypy strict types the callers as int and config ratings are strict ints; not reachable.
  - `[medium]` `[patch]` VG: no real-pipeline test of the week-5 RAID section — patched: bootstrap week-5 page test. Applied in 9a91909 with tests.

## Paused (token budget), 2026-11-30 — resumed and finished the same day

State: implementation committed (`9b05751`); review pass 1 triaged (log above); all six patches applied and committed as WIP. The targeted tests for the patched files pass (186), and ruff passes. The full suite has not been re-run after the patches, and the Auto Run Result is not written yet.

Resume steps (in `/Users/hanna/Coding/adc-wt/story-2-7`, branch `story-2-7-raid`):
1. Check the patch tests exist in `tests/delivery_copilot/domain/test_compute_raid.py`: on-time Milestone gives `unquantified_impact`, money gap clause, half-up 0.25%, any-5 text. Also check `tests/delivery_contracts/test_program_config.py` has a band-order validator test. Add any that are missing.
2. Run `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run lint-imports`, `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`. All must pass.
3. Run `uv run copilot run --program PRG-ERP --week 5` and check that the RAID section shows the DEP-01 Critical Signal.
4. In the triage log, record each patch as applied. Write `## Auto Run Result`: patched 4 medium + 3 low (followup_review_recommended: true, because ≥2 medium were patched; the unverified risk is the on-time-Milestone rule change). Set `status: done`, commit (hooks on), no push or merge.
5. Give Hanna the plain-language walkthrough.

## Auto Run Result

Status: done

**Summary:** Code computes Risk Score and level from the Program's risk matrix (any-5 floor, ranges with "DM to decide"), impact from data anchors, and evidence strength. A Signal-only compute step raises a category 5 Signal for each blocked critical-path Dependency, shown in the new RAID section of the Run Report. Seed 42: DEP-01 gives a Critical Signal (4 × 5 = 20) in weeks 5–10, matching the answer key's SL-5.

**Files:**
- `src/delivery_copilot/domain/risk.py`: banding, ranges, impact anchors, evidence strength.
- `src/delivery_copilot/domain/compute_raid.py`: the blocked critical-path Dependency check (order 500).
- `src/delivery_copilot/domain/report_section_raid.py` and `adapters/templates/run_report/sections/raid.html.j2`: the RAID section.
- `src/delivery_contracts/program_config.py`: risk matrix defaulted, levels as `RiskLevel` in level order, impact anchors, blocked-Dependency likelihood, unquantified impact.
- `config/programs/PRG-ERP.toml`: the new settings, with comments.
- `docs/adding-facts-and-signal-checks.md`: names the RAID step.
- Tests: `test_risk.py`, `test_compute_raid.py`, `test_report_section_raid.py`, `test_raid_answer_key.py`, a week-5 page test in `test_bootstrap_weekly_run.py`, config tests. `test_finance_answer_key.py` now filters to category 3 (possible merge overlap with 2.5, 2.6 and 2.8).

**Review:** 24 findings. 7 patched (4 medium, 3 low) in 6 changes: the two "missing contract value" findings were one fix, and one pair of changes was shared. 17 rejected, with reasons in the triage log. Nothing deferred.

**Follow-up review recommended:** true (two or more medium findings patched). The unverified risk: an on-time Milestone now counts as "impact not quantifiable", so a blocked Dependency falls back to the configured impact 3 rather than impact 1. This is a rating rule to confirm with the owner when Story 3.5 approves the anchor texts.

**Verification:** ruff format --check, ruff check, mypy, lint-imports: clean. `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest`: 1987 passed, coverage 99.27%. `copilot run --program PRG-ERP --week 5`: the RAID section shows SIG-005-002, Critical, DEP-01 / INT-819 / MS-05.

**Residual risks:** the branch is cut from ca97e155416535eb86bafa9f56db71bd05ad8f0b and not rebased on main, which now has 2.6 and 2.8. The RAID tests filter to category 5, so the new category 7 Signals do not affect them. Expect a merge overlap in `test_finance_answer_key.py` and possibly `program_config.py`. Epic 2 context was not recompiled (see Design Notes).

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
