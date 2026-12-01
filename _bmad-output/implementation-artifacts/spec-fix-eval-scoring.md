---
title: 'Fix eval scoring: overspend Signal anchors and data-defect scoring'
type: 'bugfix'
created: '2026-12-01'
status: 'done'
baseline_revision: '4fdb2accad2308db6e85569a39db09f951f1811a'
review_loop_iteration: 2
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/storylines/phase-1-storyline-scripts.md'
warnings: []
deferred:
  - summary: >-
      Lenient data-defect matching: several Signals on one defect all leave precision, one Work Item of a Duplicate is enough, and defect totals count weekly listings rather than distinct defects.
    evidence: |-
      Same D2 semantics as Signal matching; defensible for this minimal fix. Settle with defect precision, per-type and distinct-defect scoring in Story 4.2.
    location: >-
      evals/scoring.py
    severity: medium (unverified)
  - summary: >-
      Week-to-week continuity of an overspend Signal can break when its local-burn anchor set goes from empty to non-empty.
    evidence: |-
      history.continue_signals links by signals_link; a Workstream-only Signal and one with Work Items share no specific anchor. Not seen on seed 42 (anchored from its first week). Settle with a history test on seeds 10, 21 and 30.
    location: >-
      src/delivery_copilot/domain/history.py
    severity: medium (unverified)
  - summary: >-
      The generator's category 2 rule (detection.local_burn_weeks) counts a zero Estimate as local burn; the overspend anchor rule does not.
    evidence: |-
      Seed 42 has 5 Work Items with Estimate 0. Only category 2 expectations are affected; code raises no category 2 Signal yet. Settle when local burn Signals are built.
    location: >-
      src/mcp_delivery_data/detection.py
    severity: low
---

<intent-contract>

## Intent

**Problem:** The Story 4.1 eval undercounts two things code already catches. (1) The code overspend Signal (`compute_finance`) is anchored to the Workstream only, so by the link rule D2 it can never link to SL-1's expected overspend Signal, which carries Work Item anchors: SL-1 is scored "missed" and its Signals count as false positives. (2) Code-raised category 7 (data quality) Signals match entries the answer key lists under `data_defects`, but the scorer reads only `signals`, so every one is a false positive. Today: 1 of 6 on time, precision 0.40, 28 false positives.

**Approach:** (1) In the product, anchor the overspend Signal also to the Workstream's Work Items at local burn: hours logged up to the run week at least `thresholds.alert_burn_ratio` (1.5) times their Estimate. Source: storyline scripts "Shared rules" ("Local burn means a Work Item's logged hours are at least 1.5 times its Estimate") and SL-1 ("The lead Work Item passes 1.5 times its Estimate"); PRD routing matrix row 2 and FR-29 (1.5×, set per Program by NFR-3). (2) In the eval, score each produced Signal that matches no expected Signal against the week's `data_defects` too, by the same D2 link function; such a Signal is not a false positive and leaves Signal precision; data defects found / expected are reported separately.

## Boundaries & Constraints

**Always:**
- Anchors come from a product rule on the run's own data, never from the answer key.
- Defect matching reuses `signals_link` unchanged: a defect is viewed as a category 7 finding anchored to its Work Item or drawdown IDs.
- A produced Signal that matches an expected Signal stays a Signal true positive, even if it also matches a defect.
- Text output keeps today's lines unchanged when no Signal matched a defect.
- Numbers come from code; TDD with failing tests first; small edits to shared files (Stories 3.6/3.7 run in parallel).

**Never:**
- Change `signals_link` (D2), `evals/matcher.matches`, or move answer-key entries between sections.
- Read the answer key to pick anchors.
- Deep trap/detail scoring of defects (Story 4.2).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Overspent, one item at local burn | WS-B over 15%, B-1 logged 60 h of Estimate 40 | anchors `work_item_ids=("B-1",)`, `workstream_ids=("WS-B",)` | none |
| Exactly at ratio | logged = 1.5 × Estimate | Work Item anchored | none |
| Overspent, no item at local burn | burn > 1.15, all items below 1.5× | anchors Workstream only (today's behaviour) | none |
| No / zero Estimate | Estimate missing or 0 | not anchored (no ratio defined) | none |
| Hours after run week | entries with week > run week | not counted | none |
| Other Workstream at local burn | item in WS-A at 2× | not anchored on WS-B's Signal | none |
| Ratio from config | `alert_burn_ratio = 3` | an item at 2× is not anchored | none |
| Defect matched | category 7 Signal on SCM-594, key week lists Missing Estimate SCM-594 | not a false positive; defect found; excluded from precision denominator | none |
| Defect not raised | key lists Hours on wrong Work Item, no Signal | counted in defect misses | none |
| Non-category-7 on a defect Work Item | category 5 Signal on SCM-594 | still a false positive | none |
| No defects expected | key weeks without `data_defects` | defect line shows "0 of 0 found", precision as before | none |

</intent-contract>

## Code Map

- `src/delivery_copilot/domain/compute_finance.py` -- `_overspend` builds the category 3 proposal (anchors line ~`SignalAnchors(workstream_ids=...)`); `_Records.work_items`, `inputs.week`, `inputs.config.thresholds.alert_burn_ratio` available via `ComputeInputs`.
- `src/delivery_copilot/domain/finance.py` -- pure finance helpers; add `is_local_burn(logged, estimate, ratio)` / logged-to-week helper here (pure, tested in `tests/delivery_copilot/domain/test_finance.py`).
- `src/delivery_contracts/program_config.py:135` -- `Thresholds.alert_burn_ratio` (default 1.5, FR-29). Read-only.
- `src/delivery_copilot/domain/signals.py` -- `signals_link`, `Linkable` protocol. Read-only.
- `evals/matcher.py` -- `matches`; add `matches_data_defect(produced, defect, *, run_week)` that adapts the defect to a `Linkable` (category `DATA_QUALITY`, anchors from its IDs) and calls `signals_link`.
- `evals/scoring.py` -- `score_eval`, `Scorecard`; add defect scoring fields.
- `evals/command.py:129` -- `_scorecard_lines`; add the data-defect line and precision clause.
- `src/delivery_contracts/answer_key.py:176` -- `ExpectedDataDefect` (defect_type, work_item_ids, drawdown_ids, detection_week). Read-only.
- Tests: `tests/delivery_copilot/domain/test_compute_finance.py` (fixture `finance_week_hand_checked.json`: week 3, B-1 Estimate 40 h, B-2 Estimate 10 h), `tests/evals/test_matcher.py`, `tests/evals/test_scoring.py`, `tests/evals/test_command.py`.
- Docs: `docs/adding-facts-and-signal-checks.md:80` (overspend example), deferred notes in `spec-2-4-*.md` and `spec-4-1-*.md`.

## Tasks & Acceptance

**Execution:**
- `tests/delivery_copilot/domain/test_finance.py`, `src/delivery_copilot/domain/finance.py` -- test first: `local_burn_work_item_ids(items, workstream_id, *, week, ratio)` returns IDs (sorted) of the Workstream's Work Items whose hours logged up to `week` are ≥ ratio × Estimate, Estimate present and > 0 -- the rule is pure and checkable.
- `tests/delivery_copilot/domain/test_compute_finance.py`, `src/delivery_copilot/domain/compute_finance.py` -- test first: overspend anchors add those Work Items; existing test keeps Workstream-only anchors -- fixes Problem 1 in the product.
- `tests/evals/test_matcher.py`, `evals/matcher.py` -- test first: `matches_data_defect` -- one place for the defect comparison.
- `tests/evals/test_scoring.py`, `evals/scoring.py` -- test first: `Scorecard` gains `defect_matched_count`, `expected_defect_count`, `found_defect_count`, `defect_misses`; precision = matched / (produced − defect-matched) -- fixes Problem 2.
- `tests/evals/test_command.py`, `evals/command.py` -- test first: "Data defects: F of E found (scored apart from Signal precision and recall)" line; precision clause "; D more matched a data defect" when D > 0.
- `docs/adding-facts-and-signal-checks.md`, `spec-2-4-*.md` / `spec-4-1-*.md` notes -- record the new anchor rule and that the deferral is settled.

**Acceptance Criteria:**
- Given `copilot eval --seed dev --weeks 1-10`, when it runs, then no code-raised category 7 Signal that matches a `data_defects` entry of its week is listed as a false positive, and the output shows data defects found / expected.
- Given the same run, when SL-1's detection week arrives, then SL-1 is scored by the unchanged matcher (result reported, whether on time or not).
- Given a Program config with `alert_burn_ratio` changed, when the overspend Signal is raised, then its Work Item anchors follow the configured ratio.

## Spec Change Log

### 2026-12-01 — Owner decision after the first review (intent gap resolved)
- Trigger: the high intent-gap finding. The answer key anchors background (no-storyline) Workstream overspend to the Workstream only and SL-1's overspend to the Workstream plus Work Items; under D2 one product Signal cannot match both, so local-burn anchors made SL-1 link on seed 42 but turned every background Testing overspend week on seeds 10, 21 and 30 into a false positive plus a miss.
- Decision (owner, 2026-12-01, "Ship defect scoring only"): Problem 1 is dropped from this change. The overspend Signal stays anchored to the Workstream only; SL-1 is left to the Finance Analyst (Story 3.6). The Problem 1 parts of the intent contract, the I/O rows on overspend anchors and the local-burn tasks no longer apply; the contract text is kept as written.
- Amended outside the contract: only the eval scoring parts of attempt 1 were reapplied (`evals/`, `tests/evals/`), plus the patch rows of the first triage (Scorecard field defaults, precision wording when every Signal flagged a defect, a "Data defects not found" line, an exact precision assert in the dev-seed test). The `Decimal("3")` row is moot (its test was in the dropped part).
- Known-bad state avoided: a product anchor rule that fixes the dev seed by breaking matches on other seeds.
- KEEP: `matches_data_defect` reusing `signals_link` unchanged; the precision denominator excluding defect-matched Signals; a Signal that matches an expected Signal stays a Signal match.

## Spec Change Log (continued)

### 2026-12-01 — Owner decision revised: "One rule for both"
- Trigger: the owner, asked directly after a conflicting relay, chose "One rule for both" over the earlier "Ship defect scoring only".
- Amended outside the contract: Problem 1 is back in. The overspend Signal is anchored to the Workstream plus its Work Items at local burn (`finance.local_burn_work_item_ids`, ratio `thresholds.alert_burn_ratio`). The answer-key generator anchors background overspend findings by the same rule, week by week (`detection.local_burn_work_item_ids`, `expected_findings._background_overspend`). SL-1's finding keeps its Bank Gateway Work Items. Branch merged with main (Stories 3.6, 3.7) first.
- Evidence: regenerating seed 42 with the generator gives byte-identical data and key (seed 42 has no background overspend), so no committed file changed. Seeds 10, 21, 30: every background overspend week links (`tests/evals/test_overspend_anchor_agreement.py`). Seeds 0-99 (slow): of 752 expected overspend listings, only SL-1's detection week on seeds 7 and 99 does not link (Bank Gateway items reach local burn one week after Integrations passes 15%); pinned in the slow test and recorded in the storyline scripts, not hidden.
- KEEP: one written rule; the key regenerated by code, never by hand; D2 and `matches` unchanged.

## Review Triage Log

### 2026-12-01 — Review pass
- verdicts: 27 findings — high 1, medium 2, low 11, false 11, maybe-false 2
- findings:
  - `[high]` `[intent_gap]` (edge) Product overspend Signal with local-burn Work Item anchors no longer links to a Workstream-only expected overspend — verified: the answer key anchors background (no-storyline) overspend findings to the Workstream only (`mcp_delivery_data/expected_findings.py` `_overspend(workstream_id, week, ())`). On seeds 10, 21 and 30, WS-TST is overspent from week 3 or 4 and in every one of those weeks has 3-5 Work Items at local burn, so under D2 (specific anchor on one side only) each of those weeks becomes a false positive plus a miss. Before this change they matched. Seed 42 is unaffected. No product rule can tell a storyline overrun from a background one without the answer key, and D2, the matcher and the key are off limits, so this needs an owner decision.
  - `[medium]` `[intent_gap]` (edge) Week-to-week continuity breaks when an overspend Signal goes from Workstream-only to Workstream plus Work Items — same root cause (D2 asymmetry with the new anchors); `history.continue_signals` uses `signals_link`, so the old Signal closes and a new ID opens. Not seen on seed 42 (anchored from the first week).
  - `[false]` `[reject]` (edge) Burning set changes week to week with no overlap — hours only accumulate and Estimates are fixed in the data, so a Work Item at local burn stays there; history also merges anchors.
  - `[low]` `[patch]` (edge, blind, verification-gap) "0 of 0 produced Signals matched" text when every produced Signal flagged a defect, with no command-level test — moot this pass (intent gap); reapply with a clearer wording and a command test on resume.
  - `[low]` `[bad_spec]` (edge, blind) Product excludes Estimate 0 from local burn while the answer-key oracle (`detection.local_burn_weeks`) counts it — real divergence; the spec chose "positive Estimate". Settle together with the intent gap.
  - `[medium]` `[patch]` (blind, verification-gap) New required `Scorecard` fields make earlier `result.json` files fail validation in `earlier_runs`, dropping their spend from cost history — moot this pass; on resume give the new fields defaults.
  - `[low]` `[defer]` (blind) Work Item anchors are not cited and not named in the description — anchors are records, not numbers (G-8 holds); readability point for the resume.
  - `[low]` `[reject]` (blind) Spec says lines unchanged yet a data-defect line is always added — fix would edit this spec.
  - `[low]` `[patch]` (blind) Missed data defects are not shown in the text output — moot this pass; add a "Data defects not found: N (listed in result.json)" line on resume.
  - `[low]` `[reject]` (blind) "27 data defects" counts defect-weeks — same per-week convention as expected Signals (176); consistent with 4.1.
  - `[low]` `[reject]` (blind, intent) `found_defect_count` and `defect_matched_count` follow different rules — intended and tested (`test_a_signal_matching_an_expected_signal_stays_a_signal_match`).
  - `[maybe-false]` `[defer]` (blind) Lenient defect matching (one Duplicate Work Item suffices, several Signals per defect, extra anchors) can inflate precision — same D2 semantics as Signal matching; settle in Story 4.2 with defect precision; medium if true.
  - `[low]` `[patch]` (blind) Dev-seed test does not assert the precision value — moot this pass; assert "Precision: 1.00 (23 of 23" on resume.
  - `[low]` `[reject]` (blind) Command recomputes the precision denominator — one subtraction from two Scorecard fields; no caller can diverge today.
  - `[low]` `[patch]` (blind) Ratio test passes an int through `model_copy` — moot this pass; use `Decimal("3")` on resume.
  - `[false]` `[reject]` (blind) Spec status/logs unfinished — review was in progress.
  - `[false]` `[reject]` (blind) No ADR updated — no ADR covers eval scoring fields; the signal-check doc was updated.
  - `[low]` `[reject]` (blind) Spec does not list duplicates/partial anchors as deferred — covered by the maybe-false defer row above.
  - `[maybe-false]` `[reject]` (verification-gap other) Earlier result files and cost history — duplicate of the medium patch row above.
  - `[false]` `[reject]` (intent 1) Local-burn anchors include Integrations items beyond the Bank Gateway — by the cited rule, documented.
  - `[false]` `[reject]` (intent 2) Local-burn rule reused for category 3 — cited from the storyline script and FR-29.
  - `[false]` `[reject]` (intent 3) Precision drops defect-matched Signals — the intent says "separately from Signal precision".
  - `[false]` `[reject]` (intent 4) All false positives cleared incl. drawdown — CD-018 is in `data_defects` as the unlinked drawdown; seed 42 raises no injection Signals.
  - `[false]` `[reject]` (intent 5) Defects compared by D2 — required: matcher and D2 reused unchanged.
  - `[false]` `[reject]` (intent 6) Order of checks shapes counts — same as the low reject above.
  - `[false]` `[reject]` (intent 7) Status and docs — descriptive, no defect.
  - `[false]` `[reject]` (intent summary) No test pins product anchors on real data — `test_eval_dev_seed` pins the outcome; unit tests pin the rule.

Attempted change was saved as a patch in commit 1979784 and reapplied later; the patch file is removed.

### 2026-12-01 — Review pass 2 (defect scoring only)
- verdicts: 34 findings — high 0, medium 0, low 13, false 14, maybe-false 7
- findings (grouped by claim; each reviewer row is one finding):
  - `[low]` `[patch]` (blind, edge, intent x2) Defect totals count weekly listings, not distinct defects — patched: the line now says "each counted in every week it is listed"; distinct-defect counting deferred to 4.2.
  - `[maybe-false]` `[defer]` (blind, edge) Duplicate flags of one defect all leave precision — deferred (4.2, medium if true).
  - `[maybe-false]` `[defer]` (blind, intent) One Work Item of a Duplicate is enough to match — deferred with the row above.
  - `[low]` `[patch]` (blind, intent) Dev-seed test does not check result.json defect fields — patched: asserts the 3 misses are FIN-503 Hours on wrong Work Item, weeks 8-10.
  - `[low]` `[patch]` (blind) Recall not pinned in the dev-seed test — patched: exact recall line asserted.
  - `[low]` `[reject]` (blind) Missed defects only counted on the console — listed in result.json like missed Signals; console stays short.
  - `[low]` `[reject]` (blind) No data-defect target — no PRD target exists; Story 4.2 sets one.
  - `[low]` `[reject]` (blind) Scorecard field order and docstring placement — cosmetic.
  - `[low]` `[reject]` (blind) Old result files read as 0 of 0 — only read for cost history, which ignores defect fields.
  - `[false]` `[reject]` (blind) Seeds 10/21/30 claim unverified — now proven by a test (pass 3).
  - `[low]` `[reject]` (blind) No README update — eval scoring is documented in module docstrings and specs; no README section covers eval output.
  - `[low]` `[patch]` (blind) 4.1 note out of date — notes updated with the final outcome.
  - `[low]` `[reject]` (edge) "0 of 0 found" without n/a — unambiguous as written.
  - `[low]` `[reject]` (edge) Fake runner drops registry and failures — the scorer reads only Signals.
  - `[maybe-false]` `[reject]` (edge) found vs matched counts diverge — intended and tested; documented in the module docstring.
  - `[false]` `[reject]` (verification-gap) no gaps found.
  - `[false]` `[reject]` (intent 1-8) descriptive readings: A1/B1/C1/D2/F2 implemented; divergences 1-2 patched above, 3-8 match the intent or are out of scope (injection Signals: none on seed 42; other seeds' defects: not asked).

### 2026-12-01 — Review pass 3 (one rule for both)
- verdicts: 23 findings — high 0, medium 3, low 12, false 5, maybe-false 3
- findings:
  - `[medium]` `[patch]` (blind) Real name in a public doc — patched: "Owner-approved 2026-12-01" without the name (CLAUDE.md).
  - `[medium]` `[patch]` (blind, edge claim) Note claimed one rule for every overspend — patched: SL-1 keeps its own anchors; seeds 7 and 99 lag one week, stated in the note.
  - `[medium]` `[patch]` (blind, edge x2) Ratio can drift between config and generator — patched: test pins `PRG-ERP.toml` `alert_burn_ratio` to `detection.LOCAL_BURN_RATIO`; agreement test uses the generator constant.
  - `[low]` `[patch]` (blind) FR-29 cited as the rule's source — patched: cites the storyline local-burn rule and routing matrix row 2, FR-29 only for the 1.5x value.
  - `[low]` `[patch]` (edge) Generator rule did not de-duplicate IDs — patched: set before sort.
  - `[low]` `[patch]` (blind) `_overspend` defaulted to SL-1 — patched: `storyline_id` required.
  - `[low]` `[patch]` (blind, edge) Test helper overwrote only the first hours entry — patched: replaces the whole list.
  - `[low]` `[reject]` (blind) Rule exists in three places — the generator may not import the product (import contracts); the agreement test checks they agree on 100 seeds.
  - `[false]` `[reject]` (blind) Generator sums all snapshot hours — a snapshot renders hours only up to its week (`snapshots.render`).
  - `[maybe-false]` `[defer]` (blind) Week-to-week continuity — deferred (frontmatter).
  - `[low]` `[reject]` (blind) Background entries carry the first week as detection week — intended: detection week is when the finding is first sufficient.
  - `[low]` `[reject]` (blind) Writer test assumes burning items every week — true on seed 10; the agreement test covers the empty case through D2's Workstream fallback on all seeds.
  - `[low]` `[defer]` (blind) Description does not name the anchored Work Items — readability; anchors are shown in the Run Report.
  - `[false]` `[reject]` (blind) Spec not updated — updated in this pass.
  - `[false]` `[reject]` (blind) Test docstring contradicts behaviour — rewritten for the final decision.
  - `[low]` `[reject]` (blind) Wording of defect line has no doc — the line explains itself.
  - `[low]` `[reject]` (blind) No independent check that INT-830 burns by week 4 — measured from seed 42 data (2.98x in week 3) and pinned by the dev-seed outcome.
  - `[maybe-false]` `[defer]` (edge claim) Zero Estimate counted by the category 2 rule only — deferred (frontmatter).
  - `[false]` `[reject]` (edge claim) SL-1 lag — real, recorded and pinned; not a defect of this change's rule.
  - `[maybe-false]` `[reject]` (edge) Fixture item with no hours — helper now replaces the list; no IndexError path.
  - `[false]` `[reject]` (blind) Old FR-29 config comment — config text unchanged and still true for Alerts.

## Design Notes

Why local burn, not drawdown links: on seed 42 drawdowns link to many background Work Items in every Workstream (by week 8, 20+ items), while local burn picks the few Integrations items that actually ran over; it is also the PRD's own per-Work-Item overrun rule. Extra anchors never hurt a correct match (D2 needs one shared anchor), but they must be explainable: "these Work Items ran at least 1.5× their Estimate".

Precision: a defect-matched Signal is neither a Signal true positive nor a false positive; it leaves the Signal precision denominator and is counted in the data-defect line. Signal recall is unchanged (its denominator is the `signals` section).

Left for Story 4.2: per-defect-type scoring, trap cases, defect precision, the "Hours on wrong Work Item" detector (code does not raise it yet, so it shows as a defect miss).

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage thresholds hold
- `uv run copilot eval --seed dev --weeks 1-10 --eval-root <scratch>` -- expected: category 7 false positives gone; data-defect line shown; SL-1 status reported

## Auto Run Result

Status: blocked
Blocking condition: intent gap

**Measured with the attempt applied (dev seed, weeks 1-10):** before 1 of 6 on time, precision 0.40 (19/47), recall 0.11 (19/176), 28 false positives; after 2 of 6 on time (SL-1 on time in week 4), precision 1.00 (23/23, 24 more matched a data defect), recall 0.13 (23/176), data defects 24 of 27 found (misses: Hours on wrong Work Item, weeks 8-10), 0 false positives. All checks passed (3095 tests, coverage 99.40%).

**Unresolved question for the owner:** the answer key anchors background (no-storyline) Workstream overspend to the Workstream only, but SL-1's overspend to the Workstream plus Work Items. Under D2 one product Signal cannot match both shapes. With local-burn anchors, SL-1 links on seed 42, but on seeds 10, 21 and 30 every background Testing overspend week turns from a match into a false positive plus a miss. Options:
1. Accept that and defer it (held-out scoring is refused until Story 7.2), recording the regression.
2. Change the answer-key generator so background overspend findings also carry the Work Items at local burn (the same rule the product uses), with a logged reason.
3. Keep the product Workstream-only and leave SL-1 to the Finance Analyst (Story 3.6); ship only the data-defect scoring.

Problem 2 (data-defect scoring) had no blocking finding and does not depend on this question.

**Resume steps:** answer the question; record it in Design Notes; `git apply _bmad-output/implementation-artifacts/fix-eval-scoring-attempt-1.patch` (drop the compute_finance/finance parts for option 3); apply the patch rows of the triage log (Scorecard field defaults, precision wording and command test, defect-miss line, exact precision assert, `Decimal("3")`); set status `in-progress` and re-run step 3 verify and step 4.

### Final result (2026-12-01, after the owner's "One rule for both")

Status: done

**Summary:** (1) the code overspend Signal is anchored to the Workstream plus its Work Items at local burn; the answer-key generator anchors background overspend by the same rule, week by week. (2) The eval scores Signals that flag a data defect apart from Signal precision and reports data defects found / expected and not found.

**Files changed:** `src/delivery_copilot/domain/finance.py`, `compute_finance.py` (anchor rule); `src/mcp_delivery_data/detection.py`, `expected_findings.py` (same rule in the answer key); `evals/matcher.py`, `scoring.py`, `command.py` (defect scoring and output); tests under `tests/evals/`, `tests/mcp_delivery_data/`, `tests/delivery_copilot/domain/`; docs `docs/storylines/phase-1-storyline-scripts.md`, `docs/adding-facts-and-signal-checks.md`; notes in spec-2-4 and spec-4-1. No committed data or answer-key file changed (regeneration is byte-identical for seed 42).

**Scorecard, dev seed weeks 1-10:** before 1 of 6 on time, precision 0.40 (19/47), recall 0.11 (19/176), 28 false positives, data defects not scored. After 2 of 6 on time (SL-1 and SL-5), precision 1.00 (23/23; 24 more matched a data defect), recall 0.13 (23/176), data defects 24 of 27 listings found (the 3 misses are FIN-503 "Hours on wrong Work Item", weeks 8-10: no code check yet), 0 false positives.

**Review findings:** three passes. Patched 1 medium + 4 low (pass 2), 3 medium + 4 low (pass 3); deferred 3 (frontmatter); the rest rejected with reasons above. Pass 1's intent gap was resolved by the owner.

**Follow-up review recommendation:** false (no high patched; the medium patches are wording, a test and a name).

**Verification:** ruff format --check, ruff check, mypy strict, lint-imports (11 kept), pytest and GITHUB_ACTIONS=true pytest (3242 passed, coverage 99.43%), slow sweep (`pytest -m slow`) passed, dev eval as above.

**Residual risks:** SL-1 lags one week on seeds 7 and 99; continuity of an overspend Signal whose anchors appear later (deferred); left for Story 4.2: per-type, distinct-defect and defect-precision scoring, trap cases, and a check for "Hours on wrong Work Item".
