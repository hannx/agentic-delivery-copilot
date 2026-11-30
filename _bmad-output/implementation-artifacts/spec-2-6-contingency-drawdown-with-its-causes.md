---
title: 'Story 2.6: Contingency drawdown with its causes'
type: 'feature'
created: '2026-11-30'
status: 'done'
baseline_revision: 'ca97e155416535eb86bafa9f56db71bd05ad8f0b'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/adding-facts-and-signal-checks.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: [oversized]
deferred:
  - summary: >-
      The seed-42 answer key records the unlinked drawdown CD-018 only as a data defect, not as an expected category 7 Signal, so a future eval matcher may count the Signal as a false positive.
    evidence: |-
      src/mcp_delivery_data/expected_findings.py emits UNLINKED_CONTINGENCY_DRAWDOWN as ExpectedDataDefect; no ExpectedSignal has drawdown_ids. The eval matcher (Epic 4) is not built yet; settle by deciding there whether defects and category 7 Signals are matched together.
    location: >-
      src/mcp_delivery_data/expected_findings.py
    severity: medium
  - summary: >-
      A drawdown whose Work Item, Risk or Dependency ID does not exist in the loaded data still counts as linked.
    evidence: |-
      contingency.is_linked checks only that a link field is set. Seeded data has no dangling link, so it is unreachable today; a dangling-reference check fits Story 2.8's data defects.
    location: >-
      src/delivery_copilot/domain/contingency.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** The Run Report shows contingency reserve, used and remaining (Story 2.4) but not what consumed each drawdown, so reserve spending is a black box and the seeded unlinked drawdown is invisible (FR-15).

**Approach:** A compute step `contingency` (order 400) registers one fact per drawdown plus linked and unlinked totals, checks that linked + unlinked equals 2.4's `contingency_used`, and raises one category 7 Signal per unlinked drawdown. A Contingency Run Report section (order 400) lists each drawdown with its linked Work Item, Risk or Dependency and shows unlinked ones under a "Data gap" notice.

## Boundaries & Constraints

**Always:** Every figure is a fact shown through `resolve_fact`; money is `Decimal`, unrounded in facts. Read `contingency_reserve/used/remaining` from the registry (2.4 owns them). Register only namespaces `contingency_drawdown`, `contingency_linked`, `contingency_unlinked` (already in `FACT_NAMESPACES`). The category 7 Signal comes from the step's Signal check (code numbers it). Source text (drawdown reason) is autoescaped.

**Never:** Register 2.4's facts again; edit `sprint-status.yaml`, the global data-gap notice code, or other stories' modules; put a drawdown's reason text in a Signal description; compute or round a number in the section or template; build the Finance Analyst explanation (Epic 3).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Mixed links | CD-001 WI 200.00, CD-002 unlinked 150.00, CD-003 risk 75.50, CD-004 dependency 24.50; finance step registers used 450.00 | `contingency_drawdown.drawdown.cd_001`…`cd_004` registered; `contingency_linked.program` = 300.00 derived from cd_001/003/004; `contingency_unlinked.program` = 150.00 derived from cd_002; one category 7 Signal anchored to drawdown CD-002 | none |
| No drawdowns | empty `contingency_drawdowns` | linked 0 and unlinked 0, sourced from the dataset; no Signal | none |
| All linked | no unlinked drawdown | unlinked 0; no Signal; section shows no data gap | none |
| Totals disagree | registered `contingency_used.program` ≠ linked + unlinked | step failed, registers nothing; section shows "Not computed: …" | `FactComputationError` |
| Finance not computed | `contingency_used` absent | own facts still registered; no reconciliation; reserve/used/remaining rows show "Not computed for this run" | none |
| Duplicate drawdown ID | two records `CD-001` | step failed | `FactComputationError` |
| Dataset gap | `contingency_drawdowns` or `contract` missing | step skipped; section incomplete + "Not computed: missing datasets …" | recorded failure |

</intent-contract>

## Code Map

- `src/delivery_copilot/domain/compute_finance.py` -- pattern to mirror (`_Facts.add`, `PROGRAM_SCOPE`, `_unique`, overspend Signal); registers `contingency_used/remaining/reserve.program` at order 200.
- `src/delivery_copilot/domain/compute.py` -- `ComputeStep`, `ComputeInputs.records/record`, `FactComputationError` handling; producers see earlier steps' facts.
- `src/delivery_contracts/finance.py:83` -- `ContingencyDrawdown` (`drawdown_id, week, amount, reason, work_item_id, risk_id, dependency_id`).
- `src/delivery_contracts/facts.py:77` -- 2.6 namespaces already present (internal).
- `src/delivery_contracts/answer_key.py:82` -- `SignalAnchors` (needs ≥1 anchor; no drawdown type yet).
- `src/delivery_copilot/domain/signals.py:14` -- `SPECIFIC_ANCHOR_FIELDS` used by `signals_link`.
- `src/delivery_copilot/domain/report_section_finance.py` + `templates/run_report/sections/finance.html.j2` -- section/partial pattern, `_Shown` source list, "Not computed" messages; finance already lists reserve/used/remaining in its source list (anchor `fact-<id>`).
- `tests/mcp_delivery_data/fixtures/finance_week_hand_checked.json` -- hand-checked week: reserve 800.00, CD-001 (A-1) 200.00, CD-002 unlinked 150.00, used 350.00.
- `tests/delivery_copilot/application/test_finance_answer_key.py` -- seed-42 in-process MCP pattern; answer key: unlinked CD-018 from week 8.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/answer_key.py` -- add `drawdown_ids: UniqueIds = ()` to `SignalAnchors` and to the at-least-one check -- a drawdown is the only record an unlinked-drawdown Signal can be about.
- `src/delivery_copilot/domain/signals.py` -- add `"drawdown_ids"` to `SPECIFIC_ANCHOR_FIELDS` -- the Signal continues week to week on its drawdown.
- `src/delivery_copilot/domain/contingency.py` -- pure helpers: `is_linked(drawdown)`, `links(drawdown)` (labelled Work Item/Risk/Dependency IDs), `split_drawdowns` totals -- formulas in the domain, tested first.
- `src/delivery_copilot/domain/compute_contingency.py` -- `COMPUTE` (key `contingency`, order 400, datasets `contract`, `contingency_drawdowns`), facts, reconciliation, category 7 Signal (level Medium) citing the drawdown fact and `contingency_unlinked.program`.
- `src/delivery_copilot/domain/report_section_contingency.py` + `src/delivery_copilot/adapters/templates/run_report/sections/contingency.html.j2` -- title "Contingency", order 400, datasets step datasets + `contingency_reserve`; summary rows, drawdown table, "Data gap" notice, data-quality Signals, source list of this step's own facts only.
- `tests/...` -- unit tests for each file above (I/O matrix), seed-42 answer-key test (every week: unlinked Signal drawdown IDs == answer key defect IDs; linked + unlinked == used), HTML render test.
- `_bmad-output/planning-artifacts/architecture/.../ARCHITECTURE-SPINE.md` (AD-6 anchors) and `docs/adding-facts-and-signal-checks.md` -- one-line notes: drawdown anchor; a section's source list holds only its own step's facts.

**Acceptance Criteria:**
- Given seed 42 week 8, when `copilot run --program PRG-ERP --week 8` runs, then the Run Report's Contingency section lists every drawdown with its links, shows CD-018 under "Data gap", and lists a category 7 Signal for CD-018.
- Given any seed-42 week 1–10, when computed, then linked + unlinked equals `contingency_used.program` and unlinked Signals match the answer key's unlinked-drawdown defects.

## Spec Change Log

## Review Triage Log

### 2026-11-30 — Review pass
- verdicts: 26 findings — high 0, medium 4, low 9, false 10, maybe-false 0 (+3 grouped duplicates counted in their group's verdict)
- findings:
  - `[false]` `[reject]` Intent (a): "data gap" may mean the page-level source notice — the epic context (epic-2-context.md line 53) places it in the contingency section: "unlinked shown as data gap".
  - `[medium]` `[patch]` Intent (b): week-8 seeded page never rendered in tests — added test_week_8_page_shows_cd_018_as_a_data_gap_with_its_signal.
  - `[low]` `[patch]` Intent (c): reconciliation holds by construction — docstring now says it guards the two steps against disagreeing.
  - `[false]` `[reject]` Intent (d): used/remaining should be registered by this step — the story brief and docs/adding-facts-and-signal-checks.md assign them to 2.4; re-registering would be a duplicate-fact error.
  - `[medium]` `[defer]` Intent (e): answer key has no expected Signal for CD-018 — see deferred item 1.
  - `[low]` `[reject]` Edge: unreconciled totals when finance is absent — reserve/used/remaining already show "Not computed for this run"; adding a note adds a branch for a rare case.
  - `[false]` `[reject]` Edge: future-week drawdowns — the source filters drawdowns to week <= run week (mcp_delivery_data/finance.py:224), and 2.4 sums the same set.
  - `[false]` `[reject]` Edge: drawdown_fact_id may raise in the section — the section reaches it only when the step registered its facts from the same snapshot, so every ID already gave a fact ID.
  - `[false]` `[reject]` Edge: Finance section absent → broken links — finance facts and the Finance section's source list exist together (same producer, section always discovered).
  - `[medium]` `[defer]` Blind 1: no expected Signal for CD-018 — grouped with Intent (e).
  - `[low]` `[patch]` Blind 2: reconciliation never fails on real data — grouped with Intent (c).
  - `[false]` `[reject]` Blind 3: PRD says linked alone equals used — the story's own AC says linked plus unlinked.
  - `[medium]` `[defer]` Blind 4: dangling links count as linked — deferred item 2.
  - `[false]` `[reject]` Blind 5: section drops a drawdown without a fact — unreachable: the step registers a fact for every loaded drawdown or fails.
  - `[false]` `[reject]` Blind 6: drawdown week not checked — same refutation as the edge finding.
  - `[medium]` `[patch]` Blind 7: AC week-8 untested — grouped with Intent (b).
  - `[low]` `[patch]` Blind 8: links into Finance untested — Finance source-list test now asserts the three contingency facts.
  - `[low]` `[patch]` Blind 9: empty-drawdowns path untested — added test_no_drawdowns_says_so_and_shows_no_data_gap.
  - `[low]` `[reject]` Blind 10: gap row not linked to its Signal — cosmetic; both name the drawdown ID; would add plumbing.
  - `[low]` `[patch]` Blind 11: AD-6 half updated — both anchor lists now include contingency drawdown.
  - `[low]` `[patch]` Blind 12: `Any` without comment in tests — comments added.
  - `[low]` `[patch]` Blind 13: finance test lost its category guard — now drops drawdown-anchored Signals and keeps the category 3 assertion.
  - `[low]` `[patch]` Blind 14: level hard-coded — named UNLINKED_DRAWDOWN_LEVEL with its rationale.
  - `[medium]` `[patch]` Gap 1: rendered Signal list untested — added HTML test for heading, SIG id, level and cited-fact links.
  - `[low]` `[patch]` Gap 2: Finance source entries for contingency facts unchecked — grouped with Blind 8.
  - `[low]` `[patch]` Gap other: finance test guard — grouped with Blind 13.

## Design Notes

- **Data gap placement:** the epic context says "contingency (each drawdown …; unlinked shown as data gap)", so the gap is shown inside the Contingency section (a `notice`-styled block), not in the page-level source-operation notice, which is about sources failing.
- **Anchor decision:** `SignalAnchors` gains `drawdown_ids` (specific). Recorded in AD-6. Story 2.7 may add a sibling anchor line; merge both.
- **Duplicate HTML ids:** reserve/used/remaining link to the Finance section's source entries; this section's source list holds only `contingency_*` facts of this step.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage thresholds hold
- `uv run copilot run --program PRG-ERP --week 8` -- expected: report shows Contingency section with CD-018 data gap

## Auto Run Result

Status: done

**Summary:** New compute step `contingency` (order 400) registers one fact per drawdown and the linked and unlinked totals, checks they add up to 2.4's contingency used, and raises a category 7 Signal per unlinked drawdown. New Run Report section "Contingency" (order 400) lists every drawdown with its links and shows unlinked ones under "Data gap". Signals gain a `drawdown_ids` anchor (AD-6).

**Files:** `domain/contingency.py` (formulas), `domain/compute_contingency.py` (step), `domain/report_section_contingency.py` + `sections/contingency.html.j2` (section), `delivery_contracts/answer_key.py` + `domain/signals.py` (drawdown anchor), `evals/answer_keys/42/answer_key.json` (regenerated: only empty `drawdown_ids` added), AD-6 and `docs/adding-facts-and-signal-checks.md` (notes), tests for each plus a seed-42 answer-key test and a week-8 page test.

**Review:** 12 patch rows (2 medium, 10 low entries), 3 deferred rows (2 items), 11 rejected (10 false, 1 low not worth the extra branch).

**Follow-up review:** false — two medium entries patched (both test additions), no high; risk is low.

**Verification:** ruff format/check, mypy, lint-imports (11 kept), pytest and GITHUB_ACTIONS=true pytest: 1938 passed, coverage 99.26%. `copilot run --program PRG-ERP --week 8` shows CD-018 under Data gap with Signal SIG-008-001.

**Residual risks:** merge with 2.7 if it also adds an anchor field (regenerate the answer key, don't hand-merge); deferred items above.
