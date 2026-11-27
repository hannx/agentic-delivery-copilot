---
title: 'Story 1.8: Seed variability proven without exposing a held-out Program'
type: 'feature'
created: '2026-11-27'
status: 'done'
baseline_revision: '31149ba4686936d167feea9c7264245ba375843e'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/storylines/phase-1-storyline-scripts.md'
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/epic-1-context.md'
warnings: []
deferred: []
---

<intent-contract>

## Intent

**Problem:** Nothing proves that a seed other than the development seed (42) gives the same kinds of storylines and defects with different names, Work Item IDs, figures and weeks (FR-1), and nothing stops a held-out seed, Program or answer key from being committed before prompt freeze (owner decision D4, Story 7.2).

**Approach:** A pure comparison module in `mcp_delivery_data` profiles a generated Program plus its answer key and lists every way another seed fails to vary from the development seed. Tests run it on the development seed and five throwaway seeds built in memory, check that start weeks really vary over a seed sample, and scan git-tracked files for held-out data. Story 7.2 reuses the same comparison on the held-out seed.

## Boundaries & Constraints

**Always:**
- Throwaway seeds are built in memory inside tests (`build_program` + `build_answer_key`); nothing is written to the repository.
- Thresholds are named constants: at least `MIN_DIFFERENT_START_WEEKS = 4` of the 6 storyline start weeks differ; at most `MAX_SHARED_NAMES = 3` of the 30 person display names are shared; no storyline and no defect type shares a Work Item ID with the same storyline or defect type of the development seed; contract value, planned margin, contingency reserve and final-week Program budget at completion all differ.
- "Same kinds" means: storyline IDs and names are exactly SL-1..SL-6 with the script names, and every `DataDefectType` is in the final week's answer key, on both seeds.
- The comparison returns readable reasons (empty = varies enough), so a failure names what is shared.
- TDD: each behaviour has a test seen failing first. Default test run stays fast (no new slow test needed).

**Never:** choose, name or commit a held-out seed value; commit generated week folders or answer keys; change generator draws or storyline behaviour; touch `src/mcp_delivery_data/server*` or committed data (Story 1.9); edit `sprint-status.yaml`; an LLM call.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Throwaway seed | seed 42 vs each throwaway seed | no reasons | No error expected |
| Same seed | seed 42 vs seed 42 | reasons for names, every storyline/defect ID, every figure and start weeks | No error expected |
| Missing kind | profile without SL-6 or without a defect type | reason names the missing storyline or defect type | No error expected |
| Held-out file committed | tracked path containing held-out/heldout/held_out, a seed folder other than 42 under the data or answer-key folders, or `heldout_seed = <n>` in a tracked file | guard test fails naming the file | test failure |

</intent-contract>

## Code Map

- `src/mcp_delivery_data/snapshots.py:GeneratedProgram` -- `seed`, `structure.people` (`display_name`), `finance.contract` (`contract_value`, `planned_margin`), `finance.contingency_reserve.amount` (read-only).
- `src/mcp_delivery_data/answer_key_writer.py:build_answer_key` -- `AnswerKey.storylines` (`storyline_id`, `name`, `start_week`); `weeks[-1].data_defects` (`defect_type`, `work_item_ids`); `weeks[-1].finance.evm` (scope `PRG-ERP` first, `budget_at_completion`); Work Item anchors on signals, risks, issues, CR Candidates carrying `storyline_id` (read-only).
- `src/mcp_delivery_data/storylines/{bank_gateway,master_data,scope_creep,finance_bugs,item_master,tax_api}.py` -- `STORYLINE_ID`, `NAME` per Phase 1 storyline; SL-2 has no Work Item anchors.
- `src/delivery_contracts/answer_key.py:DataDefectType` -- the six defect types.
- `tests/mcp_delivery_data/storylines/test_storylines.py` -- `_build`, `CLOCK`, `SAMPLE_SEEDS = range(0, 1500, 25)` patterns to reuse (copy; importlib mode means test modules do not import each other).
- `tests/conftest.py:repo_root`, `tests/test_env_example.py` -- git subprocess pattern for the guard test.
- NEW `src/mcp_delivery_data/variability.py` -- `SeedProfile`, `profile_seed(program, key)`, `missing_kinds(profile)`, `variation_problems(dev, other)`.
- NEW `tests/mcp_delivery_data/test_variability.py` -- unit tests on hand-built profiles, dev vs throwaway seeds, sample distribution, held-out guard.

## Tasks & Acceptance

**Execution:**
- `tests/mcp_delivery_data/test_variability.py` -- failing tests first: same-seed and missing-kind reasons, throwaway seeds vary, answer-key storyline types match, start weeks vary over the sample, held-out guard -- the story's ACs.
- `src/mcp_delivery_data/variability.py` -- profile and comparison, named thresholds -- reusable by Story 7.2.

**Acceptance Criteria:**
- Given seed 42 and five throwaway seeds built in tests, when profiles are compared, then each contains SL-1..SL-6 and every defect type, the answer keys' storyline types (ID, name) are equal, and `variation_problems` is empty.
- Given the 60 sampled seeds, when start weeks are collected, then every storyline takes at least two different start weeks, and every sampled seed has all storyline and defect types.
- Given the repository's tracked files, when the guard test scans them, then no held-out path, no non-development seed folder in the data or answer-key folders, and no held-out seed assignment is found.

## Spec Change Log

## Review Triage Log

### 2026-11-27 — Review pass
- verdicts: 40 findings — high 0, medium 6, low 21, false 6, maybe-false 0 (7 intent-alignment observations logged as findings)
- findings:
  - Blind Hunter
    - `[medium]` `[patch]` Sample test never measures how often a seed passes `variation_problems`, so "not hand-picked" is unsupported — added a pass-rate assertion over the 60 sampled seeds with `MIN_SAMPLE_PASS_SHARE = 0.5` (observed 40/60).
    - `[medium]` `[patch]` Guard data roots hand-typed, can go stale — `DATA_ROOTS` now built from `generator.DEFAULT_OUT` / `DEFAULT_ANSWER_KEY_OUT` (+ `data/synthetic/`), with a test that both defaults are covered.
    - `[medium]` `[patch]` Guard catches only all-digit seed folders and nothing outside the roots — accepts `seed-<n>`/`seed_<n>`/`seed<n>` folders and flags any tracked path naming `seed<n>` with n != 42; only `transcripts_seed_42.json` matches today.
    - `[medium]` `[patch]` Held-out seed regex misses spaced and prose spellings — regex widened (space separator, plural, annotation, CLI form), positive and prose-negative cases added; scan over all tracked files still passes.
    - `[low]` `[patch]` `_bmad-output/` exemption covers any file type — now only `.md` files; `.json` positive case added.
    - `[low]` `[reject]` Guard has no planned exit for Story 7.2 — by design (D4): 7.2 commits the held-out Program after the tag and must relax this guard deliberately; recorded in the hand-over.
    - `[low]` `[reject]` Work Item IDs compared only within the same storyline/defect type — design choice in the spec; cross-storyline reuse of one ID does not let a model memorise a storyline-to-ID mapping, and the fix adds a new rule.
    - `[false]` `[reject]` Figures can differ by one cent — contract value and reserve are drawn in whole thousands/hundreds; the observed figures differ by thousands of euros.
    - `[low]` `[reject]` Name check never confirms 30 names — Story 1.3 tests already require unique display names; fix needs a new profile field.
    - `[low]` `[patch]` Start-week count inflated when dev lacks a storyline — counts only storylines in both profiles; test added.
    - `[low]` `[patch]` `variation_problems` decides dev validation by seed number — now `other is dev`; tests for same-seed-number profiles and single reporting added.
    - `[low]` `[patch]` Tests rebuild the same Programs repeatedly — `_build` wrapped in `functools.cache`.
    - `[low]` `[reject]` Code Map names `master_data.py` instead of `master_data_readiness.py` — fix edits this build's spec.
    - `[low]` `[reject]` `DEVELOPMENT_SEED` only in the test — Story 1.9 owns committed development-seed data and may define the constant; adding it here risks two sources of truth at merge.
    - `[low]` `[patch]` Self-comparison test only counts problems — now asserts 1 names, 5 storyline, 5 defect, 4 figure and 1 weeks reasons.
  - Verification Gap
    - `[medium]` `[patch]` Regex misses annotated assignments (a typed module constant) — grouped with the regex patch; annotated and `Final` cases added.
    - `[medium]` `[patch]` Planned-margin and contingency-reserve wiring never asserted — two equality assertions added; PRG-ERP found by scope_id.
    - `[medium]` `[patch]` Guard roots not tied to generator defaults — grouped with the DATA_ROOTS patch.
    - `[low]` `[patch]` Same-seed single-reporting branch untested — grouped with the `other is dev` patch; test added.
  - Intent Alignment
    - `[low]` `[patch]` (a) Throwaway seeds picked to pass; universal reading not shown — grouped with the pass-rate patch; Design Notes already state the per-seed reading.
    - `[false]` `[reject]` (b) "Same kinds" checked by label, not script behaviour — script behaviour is already checked for these seeds by `test_every_storyline_and_defect_is_planted_and_detected` (range(40) covers 3, 5, 9, 11, 13) and `_check_scripts` on the sample.
    - `[false]` `[reject]` (c) Transcripts not compared — speaker names come from the compared people; utterance IDs (`TR-WW-N-UNN`) are positional by Story 1.7 design and the AC names Work Item IDs only.
    - `[low]` `[reject]` (d) Definitions of "different" are design choices — stated in the spec; no harm named.
    - `[low]` `[reject]` (e) Default-run cost — about 5 s, reduced further by the build cache.
    - `[low]` `[patch]` (f) Guard only checks some path/text shapes — grouped with the guard patches above.
    - `[false]` `[reject]` (g) Committed throwaway seeds — fits D4; none is the held-out seed and the docstring forbids reusing them.
  - Edge Case Hunter
    - `[false]` `[reject]` Empty `key.weeks` gives IndexError — `AnswerKey.weeks` has `min_length=1`.
    - `[low]` `[patch]` Same seed number skips dev validation — grouped with the `other is dev` patch.
    - `[low]` `[reject]` Missing figure key silently skipped — `profile_seed` always fills all four keys; only hand-built profiles could omit one.
    - `[low]` `[patch]` Absent dev storyline inflates week count — grouped with the start-week patch.
    - `[low]` `[reject]` Duplicate names collapse in frozenset — grouped with the 30-names rejection.
    - `[medium]` `[patch]` Annotated assignment missed — grouped with the regex patch.
    - `[low]` `[patch]` Plural and CLI forms missed — grouped with the regex patch.
    - `[low]` `[patch]` Non-numeric seed folder names escape — grouped with the folder patch.
    - `[low]` `[patch]` Seed-named fixture outside roots escapes — grouped with the folder patch.
    - `[low]` `[patch]` Held-out JSON under `_bmad-output/` exempt — grouped with the `.md`-only patch.
    - `[low]` `[patch]` Non-UTF-8 tracked filenames crash the guard — decode with `surrogateescape`.
    - `[low]` `[patch]` Test assumes PRG-ERP is `evm[0]` — filter by scope_id.
    - `[false]` `[reject]` Claim: same-seed row promises reasons for "every" storyline/defect — SL-2 and the unlinked drawdown have no Work Item IDs, so 5+5 reasons is every comparable one.
    - `[low]` `[patch]` Claim: guard misses some assignment forms — grouped with the regex patch.

## Design Notes

The weeks criterion is per seed, against the development seed. About 60% of seeds meet it (SL-2 has only weeks 2-3), so it is a property the held-out seed must have, not one every seed has; Story 7.2 picks a held-out seed that passes `variation_problems`. The sample test shows the weeks really are drawn per seed, so the throwaway seeds are not hand-picked outliers. The five throwaway seeds are fixed in the test for reproducibility; Story 7.2 must not pick one of them, since they are visible.

## Verification

**Commands:**
- `uv run pytest tests/mcp_delivery_data/test_variability.py` -- expected: pass
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports && uv run pytest` -- expected: all pass

## Auto Run Result

Status: done

**Summary:** New pure module `variability.py` profiles a generated Program plus its answer key (storyline types, start weeks, storyline and defect Work Item IDs, person names, four key figures) and lists every way another seed fails to vary from the development seed. Tests compare seed 42 with five throwaway seeds built in memory, check the answer keys' storyline types match, show over 60 sampled seeds that every kind is present, start weeks vary and at least half of seeds pass, and scan git-tracked files for held-out paths, foreign seed folders and held-out seed assignments.

**Files:**
- `src/mcp_delivery_data/variability.py` — `SeedProfile`, `profile_seed`, `missing_kinds`, `variation_problems`, named thresholds; reusable by Story 7.2.
- `tests/mcp_delivery_data/test_variability.py` — 33 tests: hand-built profiles, dev vs throwaway seeds, seed sample, held-out guard.

**Review:** 40 findings; 27 rows patched (grouped into 12 fixes: 6 medium, the rest low), 0 deferred, 13 rejected with reasons in the triage log.

**Follow-up review recommended:** true — four medium entries were patched (pass-rate test, guard roots, folder/name guard, regex widening); the widened held-out regex was not re-reviewed for false positives on future docs (prose that names the seed with a bare number after it now trips it, intentionally).

**Verification:** `ruff format --check .`, `ruff check .`, `mypy` (127 files), `lint-imports` (11 kept), `pytest` (1353 passed, 1 slow deselected, coverage 99.16%) — all pass.

**Residual risks:**
- Story 7.2 must relax the guard deliberately when it commits the held-out Program, and must not pick 3, 5, 9, 11 or 13 (visible throwaway seeds).
- About a third of seeds fail the 4-of-6 start-week rule against seed 42; 7.2 must pick a held-out seed that passes `variation_problems`.
