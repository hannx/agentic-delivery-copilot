---
title: 'Story 1.4: Contract, finance and contingency data'
type: 'feature'
created: '2026-11-26'
baseline_revision: 'b17c964d2349f9980375f44a5e11788dd808b0bc'
status: 'done'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
warnings: ['oversized']
deferred: []
---

<intent-contract>

## Intent

**Problem:** The generated Program has Work Items, staffing and milestones but no money, so Margin vs Plan, Burn in cost, EVM, Earned Schedule and contingency cannot be computed from the data (FR-4, FR-13–FR-15), and Story 1.3's deferred "Burn cost side not reconciled" stays open.

**Approach:** New generator modules in `mcp_delivery_data` plan, from the injected `random.Random`, a fixed-price contract, a rate card by role, Workstream budgets, time-phased Planned Value per Work Item and week, a contingency reserve with drawdowns, milestone penalties, bonuses and payments, and approved Change Requests. Each week's snapshot gets eight new JSON files. A separate module computes the expected weekly finance figures for the answer key with short documented formulas, from a snapshot alone; it and the unlinked-drawdown defect stay on the Python side for Story 1.6 to write under `evals/`.

## Boundaries & Constraints

**Always:**
- Money is `Decimal` everywhere and dumps as JSON strings; ratios are exact `Decimal` quotients rounded once (money to 0.01, ratios to 0.0001, `ROUND_HALF_UP`).
- Cost of a Work Item in a week = its logged hours × the `hourly_cost_rate` of its `owner_role` (latest `effective_from` on or before that week's Monday). Client roles (Process Owner, UAT Coordinator) are client-provided: rate 0.
- Planned Value of a Work Item = its planned Estimate × its owner role's cost rate, spread over its baseline weeks in proportion to planned capacity, last week takes the rounding rest; `WorkstreamBudget.budget` = Σ its Work Items' PV, `budget_hours` = Σ their Estimates.
- Planned margin = contract value + approved Change Requests − Σ budgets − contingency reserve (CRs approved before Program start are in the baseline).
- Every drawdown links a Work Item, except exactly one seeded unlinked drawdown, returned as an `ExpectedDataDefect(UNLINKED_CONTINGENCY_DRAWDOWN)`; drawdowns never exceed the reserve.
- Snapshot N: contract, rate card, budgets, reserve, payments, CRs and milestone terms are static; PV only for Work Items known in week N; drawdowns with week ≤ N.
- Finance randomness draws from the injected rng after Story 1.3's draws, so 1.3 output is unchanged. `mcp_delivery_data` imports only `delivery_contracts` (AD-2), never `delivery_copilot.domain`.
- Generator edits are a minimal additive hook (one field on `GeneratedProgram` and `Snapshot`, extended `SNAPSHOT_FILES`, one line in `_write_snapshot`, milestone terms threaded through `MilestonePlan`); logic in new modules (Story 1.5 edits the generator in parallel).

**Never:** storylines that put a penalty at risk, Risk or Dependency links (no Risk records exist; Dependencies arrive in 1.5) — Story 1.6; writing the answer key or any expected figure into the data folder; edits to `sprint-status.yaml`; committing generated data.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Generate | seed 7, out dir | each week folder also has contract, rate_card, workstream_budgets, planned_value, contingency_reserve, contingency_drawdowns, milestone_payments, change_requests JSON | none |
| No Earned Value yet | EV = 0 | CPI, EAC, ETC, VAC, forecast margin and Margin vs Plan are `None` | none |
| Spent the budget | AC = BAC | TCPI `None` | none |
| EV past last PV week | EV ≥ total PV | Earned Schedule = last PV week | none |
| Rate missing for a role | owner role not in rate card | `KeyError` naming the role | raise |

</intent-contract>

## Code Map

- `src/delivery_contracts/finance.py` -- `Contract` (planned_margin ≤ contract_value), `RateCardEntry`, `WorkstreamBudget`, `PlannedValueEntry`, `ContingencyReserve`, `ContingencyDrawdown` (links optional), `MilestonePayment`, `ApprovedChangeRequest`. Read-only.
- `src/delivery_contracts/context.py:33` -- `Milestone.penalty`/`bonus` optional; filled here.
- `src/delivery_contracts/answer_key.py` -- `DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN`, `ExpectedDataDefect(drawdown_ids)`, `WeeklyAnswerKey`. Gains `ExpectedEvmFigures`, `ExpectedFinanceFigures` and an optional `WeeklyAnswerKey.finance` (additive).
- `src/mcp_delivery_data/generator.py` -- `GeneratedProgram`, `Snapshot`, `build_program`, `snapshot`, `SNAPSHOT_FILES`, `_write_snapshot`: hook points.
- `src/mcp_delivery_data/work_items.py` -- `WorkItemPlan` (`estimate_hours`, `start_week`, `baseline_end_week`, `actual_end_week`, `logged_hours`, `owner_role`), `is_known`.
- `src/mcp_delivery_data/structure.py` -- `WORKSTREAMS` roles, `CLIENT_ROLES`, `capacity_hours`, `PROGRAM_WEEKS`.
- `src/mcp_delivery_data/milestones.py` -- `MilestonePlan`, `forecast` (penalty/bonus left `None` today).
- `tests/mcp_delivery_data/test_generator.py` -- iterates `SNAPSHOT_FILES`, so new files are covered by stable-JSON, denylist and byte-identity tests.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/answer_key.py` + `tests/delivery_contracts/test_answer_key.py` -- add `ExpectedEvmFigures` (scope_id, PV, EV, AC, BAC, burn hours, CV, SV, CPI, SPI, EAC, ETC, VAC, TCPI, ES, SV(t), SPI(t)), `ExpectedFinanceFigures` (week, planned/forecast margin, Margin vs Plan, contingency used/remaining, penalty exposure, bonus at risk, evm per scope), `WeeklyAnswerKey.finance` with week check -- typed home for 1.6.
- `src/mcp_delivery_data/finance.py` -- rate card, PV, budgets, contract, CRs, payments, milestone terms, drawdowns; `FinancePlan`, `plan_finance(...)`, `FinanceSnapshot.files()`, `render_finance(plan, week, work_item_plans)`.
- `src/mcp_delivery_data/finance_figures.py` -- documented formulas: `cost_rate`, `evm_figures`, `earned_schedule`, `finance_figures(snapshot)`, `expected_finance(program, week)`.
- `src/mcp_delivery_data/milestones.py` -- `MilestonePlan` gains optional penalty/bonus, `forecast` passes them.
- `src/mcp_delivery_data/generator.py` -- additive hook.
- `tests/mcp_delivery_data/test_finance.py`, `test_finance_figures.py`, `fixtures/finance_week_hand_checked.json` -- written first.

**Acceptance Criteria:**
- Given seed 7, then every week folder holds all finance files, schema-valid with zero quarantined, sorted by ID, and every drawdown but the one seeded unlinked drawdown links a Work Item known that week.
- Given week 10, then Σ PV per Workstream = its budget, Σ PV = BAC, every money field is a JSON string, and cost per Work Item and week = hours × the written rate for the owner's role; Σ cost per Workstream-week = Σ staffed capacity × role rate (closes 1.3 deferred Burn cost side).
- Given the hand-checked fixture, then `finance_figures` reproduces every hand-computed figure exactly.
- Given generated weeks 1–10, then figures satisfy CV = EV − AC, SV = EV − PV, contingency used = Σ drawdowns, and Margin vs Plan = 0 when EAC = BAC and nothing was drawn.

## Spec Change Log

## Review Triage Log
### 2026-11-27 — Review pass
- verdicts: 35 findings — high 0, medium 3, low 27, false 5, maybe-false 0
- findings:
  - `[low]` `[reject]` intent: answer key and expected figures not persisted to disk — epics give writing the answer key under `evals/` to Story 1.6; 1.4 returns the typed figures and defect for it.
  - `[low]` `[reject]` intent: hand-checked week is a hand-built toy, not a generated week — the AC asks for a committed hand-checked fixture; a toy whose numbers can be worked by hand meets it, generated weeks get identity checks.
  - `[low]` `[reject]` intent: per-Work-Item cost not asserted directly — cost has no persisted surface; per-item rate lookup (rate change, client role 0) is checked in the hand fixture, Workstream-week sums against staffing on generated data.
  - `[false]` `[reject]` intent: drawdowns link only Work Items — AC allows "a Work Item, Risk or Dependency"; no Risk records exist and Dependencies arrive with 1.5.
  - `[low]` `[reject]` intent: no client-safe (G-7) marker on contract-level figures — the AC names them descriptively; the G-7 check is Story 3.x work.
  - `[low]` `[reject]` intent: 1.3 deferred Burn cost finding not marked closed in the 1.3 spec — closure recorded under Auto Run Result here; the 1.3 spec is left untouched to avoid a merge conflict.
  - `[false]` `[reject]` intent: import cycle finance_figures → generator → finance — `finance` does not import `finance_figures`; no cycle. `milestones.json` gaining penalty/bonus is the intended change.
  - `[medium]` `[patch]` vgap: penalty/bonus amounts never checked against their payments — test joins milestones to payments and checks 5%/10% shares and the last-payment rest.
  - `[low]` `[reject]` edge: PV last week can go negative after rounding — baselines span at most two weeks, so the single earlier share equals the total exactly; unreachable.
  - `[low]` `[reject]` edge: empty baseline range — baseline end ≥ start by construction; unreachable.
  - `[low]` `[reject]` edge: staffing KeyError for an unstaffed week — every person is staffed every week; loud failure on unreachable state.
  - `[low]` `[reject]` edge: role missing from ROLE_COST_RATES gives bare KeyError — the KeyError names the role; config error, fails loudly.
  - `[low]` `[reject]` edge: payments zip coupled to milestone count — `zip(strict=True)` fails loudly if the count changes.
  - `[low]` `[reject]` edge: unlinked drawdown could exceed a small reserve — reserve is 8–12% of a six-figure budget, unlinked at most 4,000; unreachable, guard only.
  - `[low]` `[reject]` edge: CR value could exceed cost + reserve — CRs are at most 48,000 against a six-figure cost; unreachable.
  - `[low]` `[patch]` edge: `_drawdowns` docstring says "while they fit" but loop skips and continues — docstring reworded.
  - `[low]` `[reject]` edge: `_scope_totals` KeyError for a Workstream without budget — every Workstream owns Work Items, so has a budget; unreachable.
  - `[low]` `[reject]` edge: `finance_figures` on a hand-built week-0 snapshot divides by zero — `snapshot()` refuses week 0; no caller builds one.
  - `[medium]` `[patch]` edge: ETC, VAC and forecast margin derived from the rounded EAC (double rounding) — now from the unrounded EAC, rounded once.
  - `[false]` `[reject]` edge: `_is_done` IndexError on empty status history — `WorkItem.status_history` has `min_length=1`.
  - `[low]` `[reject]` edge: logged week before the first rate effective date — rates are effective from the Program start Monday; unreachable.
  - `[low]` `[patch]` edge: generated-week test hard-codes penalty exposure 0 — now computed inline from late Milestones.
  - `[low]` `[reject]` blind: forecast-margin note wrong (CPI-extrapolated EAC) and unlinked drawdown raises forecast margin — fix would edit the spec note; the formula is the standard risk-adjusted cost (EAC + remaining contingency), and the unlinked drawdown is by design the FR-15 data defect.
  - `[low]` `[reject]` blind: CR added_hours never become cost and CRs lower contract value — spec places pre-start CRs inside the baseline; sizing the contract to the total target margin is intended.
  - `[low]` `[patch]` blind: TCPI computed when AC > BAC (meaningless negative) — `None` once AC ≥ BAC, test added.
  - `[false]` `[reject]` blind: past weeks' PV changes as new Work Items appear — a Work Item is created before its start week, so its PV only falls in weeks after it becomes known.
  - `[low]` `[reject]` blind: `_scope_totals` KeyError for a Workstream without Work Items — same as edge row above.
  - `[low]` `[reject]` blind: unlinked drawdown can exceed the reserve — same as edge row above.
  - `[low]` `[reject]` blind: drawdowns and AC price hours at different effective dates — the generated rate card has one entry per role; unreachable today.
  - `[low]` `[patch]` blind: zero-capacity PV test is vacuous (estimate 0) — non-zero estimate, asserts the full amount in the last week.
  - `[medium]` `[patch]` blind: Milestone payment and terms rules untested — same root cause as the vgap row; same test.
  - `[low]` `[reject]` blind: staffing lookup KeyError — same as edge row above.
  - `[false]` `[reject]` blind: `finance_figures` not independent — the independence AD requires is from `delivery_copilot.domain`; sharing the rate lookup with the generator is intended.
  - `[low]` `[patch]` blind: `spi_time` has no lower bound — `ge=0` added; identity validators rejected as added complexity.
  - `[low]` `[patch]` blind: leftover blank lines in two test functions — deleted.

## Design Notes

- Forecast margin = contract value + approved CRs − EAC − contingency remaining. An overrun covered by a drawdown raises EAC and lowers remaining by the same amount, so the margin holds — that is what contingency is for.
- EV is 0/100 (FR-14 default): a Work Item earns its full PV once its latest status is Done.
- Earned Schedule (Lipke): C = last week whose cumulative PV ≤ EV; ES = C + (EV − PV_C)/(PV_{C+1} − PV_C); SV(t) = ES − week; SPI(t) = ES / week.
- Linked drawdowns cover real overruns: slipped Work Items finished by week 10 whose hours exceed the Estimate, amount = extra hours × rate, drawdown week = finish week.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports && uv run pytest` -- expected: all pass.
- `uv run python -m mcp_delivery_data.generator --seed 7 --out <tmp>` -- expected: 14 JSON files per week folder.

## Auto Run Result

**Summary:** The generator now produces the Program's money side. From the injected random source (drawn after Story 1.3's draws, so 1.3's people, staffing and Work Items are unchanged) it builds a fixed-price EUR contract, a rate card by role (client roles cost 0), Workstream budgets, time-phased Planned Value per Work Item and week, a contingency reserve with drawdowns (linked ones cover real overruns, plus exactly one seeded unlinked drawdown), milestone payments, penalties and a bonus, and approved Change Requests. Each week folder gains 8 JSON files (14 in all). `finance_figures` computes the expected weekly figures (Margin vs Plan, burn, EVM, Earned Schedule, contingency, penalty exposure) from a snapshot alone with documented formulas; `unlinked_drawdown_defect` gives the FR-15 answer-key defect. Both stay in Python for Story 1.6 to write under `evals/`.

**Files changed:**
- `src/delivery_contracts/answer_key.py` -- `ExpectedEvmFigures`, `ExpectedFinanceFigures`, optional `WeeklyAnswerKey.finance` (same week).
- `src/mcp_delivery_data/finance.py` -- new: finance plan, `cost_rate`, `render_finance`, `FinanceSnapshot.files()`, `unlinked_drawdown_defect`.
- `src/mcp_delivery_data/finance_figures.py` -- new: answer-key formulas (`earned_schedule`, `evm_figures`, `finance_figures`, `expected_finance`).
- `src/mcp_delivery_data/milestones.py` -- `MilestonePlan` carries penalty/bonus; `forecast` passes them.
- `src/mcp_delivery_data/generator.py` -- additive hook: `finance` on `GeneratedProgram`/`Snapshot`, `FINANCE_FILES` in `SNAPSHOT_FILES`, one line in `_write_snapshot`, `plan_finance` call in `build_program`.
- `tests/...` -- `test_finance.py`, `test_finance_figures.py`, `fixtures/finance_week_hand_checked.json` (hand-worked week 3 of a small Program), extended `test_answer_key.py`, `test_milestones.py`.

**Story 1.3 deferred "Burn cost side not reconciled":** closed by `test_cost_per_workstream_week_equals_staffed_capacity_times_rate` (Σ hours × role rate per Workstream-week = Σ staffed capacity × role rate). The 1.3 spec was not edited, to avoid merge conflicts.

**Review findings:** 35 findings. 8 rows patched (entries: 2 medium — milestone terms test, single rounding of ETC/VAC/forecast margin; 5 low), 0 deferred, 27 rejected with reasons in the triage log.

**Follow-up review recommendation:** true. Two medium entries were patched. Unverified risk: the EAC rounding rework (`_eac` helper feeding ETC, VAC and forecast margin) and the new penalty/payment test were checked only by the implementer's own tests, not re-reviewed.

**Verification:** `ruff format --check`, `ruff check`, `mypy` (78 files), `lint-imports` (11 kept), `pytest` 739 passed, coverage 99.89%. `python -m mcp_delivery_data.generator --seed 7` writes 14 JSON files per week folder.

**Residual risks:**
- With 0/100 Earned Value, CPI-based EAC is extreme in early weeks (seed 7: Margin vs Plan about −798k in week 1, −52k in week 10). It follows FR-14's default but will look alarming; Story 1.6 / the owner may want 50/50 or a note in reports.
- Seed 7's overruns nearly use up the reserve (32 drawdowns, 66,086 of 66,400); Story 1.6 may want a bigger reserve or fewer linked drawdowns.
- Penalty exposure and bonus at risk are 0 in all generated weeks (critical path never slips until 1.6 storylines).
- Some Planned Value falls in week 11 (Work Items planned to end after week 10).
- Merge with Story 1.5: both edit `generator.py` (`GeneratedProgram`, `Snapshot`, `SNAPSHOT_FILES`, `build_program`); rng draw order after merge decides which story's seed output shifts.
