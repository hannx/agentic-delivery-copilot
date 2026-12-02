---
title: 'Story 4.5: Eval report generated from runs'
type: 'feature'
created: '2026-12-02'
status: 'done'
baseline_revision: '53f35b153162c7ae3b3c09c85a4e4d367d19b2be'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: ['oversized']
deferred:
  - summary: >-
      Week runs store no trace URL, so every week-run number reads "no trace"; only the Follow-up case can link a trace.
    evidence: |-
      EvalRun has no trace_link; EvalWeekRunner.run_week does not capture the run's tracer (bootstrap/eval_run.py). Excluded by this spec's Never list. Fix: capture the Langfuse trace URL per week run like EvalFollowupAsker does and store it on EvalRun.
    location: >-
      src/delivery_copilot/bootstrap/eval_run.py, evals/runner.py EvalRun
    severity: medium
  - summary: >-
      Matcher changes are listed only from a hand-kept changelog; nothing detects a change to the matcher after results exist.
    evidence: |-
      The report reads evals/matcher_changes.json (spec design). Detection would need each result.json to record a matcher version or hash and the report to compare them. The Limitations section now says the changelog is kept by hand.
    location: >-
      evals/matcher_changes.py, evals/result.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** Eval results live only as `eval_runs/<eval_id>/result.json` files and console output; the repository has no eval report, so no quality claim can be traced back to the run that produced it or regenerated (FR-55, FR-69).

**Approach:** A new command `copilot eval-report` reads every stored `result.json` under the eval root, the dev answer key and a committed matcher changelog, and writes `evals/report.md` entirely from them: metrics, repeats, cost, Follow-up case, human-caught count, known failures, dev and held-out columns, judge calibration status, golden-set seeding, matcher changes and limitations. Every number carries a link to its eval ID and its trace ("no trace" when none is stored).

## Boundaries & Constraints

**Always:**
- Every number in the report is computed by code from stored results or the answer key (G-8); fixed prose (limitations, why each case type was chosen) is constant text in code.
- Every number cell names its source: a link `[eval-…](#eval-…)` to that eval's section, plus the trace link or `no trace`.
- The quoted eval per seed is the latest stored full (non-smoke) eval that called the model; if none did, the latest code-only one. The report says which rule picked it and, for a code-only eval, says the report is code-only and analyst cases are not assessed.
- Held-out column reads `not run yet (prompts are frozen in Story 7.2)` when no held-out result exists. Judge calibration reads `not run yet (Story 4.3)`; no judge value is ever invented.
- Output is deterministic: same stored results give a byte-identical report (no wall-clock time, sorted inputs). No absolute or local paths in the report: eval folders are named by eval ID only.
- Unreadable or invalid result files are skipped and listed by folder name in the report, never fatal.
- Exit codes: 0 when the report is written (also with no results), 1 on a broken answer key or changelog (one `Error:` line).

**Never:**
- No model call, no network, no API key. No change to how `copilot eval` runs or scores.
- No hand-typed number in `evals/report.md`; no editing of `sprint-status.yaml`.
- Week-run trace URLs are not added to `result.json` in this story (deferred; week runs show `no trace`).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Happy path | one code-only dev full eval stored | report with all sections; dev column filled, held-out `not run yet`; "code-only" note | exit 0 |
| No results | eval root missing or empty | report written; every results section says "No stored eval results" and gives the command to make one; static sections still present | exit 0 |
| Paid and code-only stored | older paid eval, newer code-only eval | paid eval is quoted | — |
| Smoke only | only a smoke result | metrics say no full eval stored; Smoke section shows it | — |
| Invalid file | one `result.json` is not JSON | listed under "Skipped results" by eval folder name | warning logged |
| Matcher changelog empty | `[]` | "No matcher change since results exist." | — |
| Matcher change | entry with before/after eval IDs | before and after scores read from those stored results; missing one reads `result not stored` | — |
| Broken changelog / answer key | invalid file | one `Error:` line | exit 1 |
| Follow-up with trace | `followup.trace_link` set | trace URL shown as link | — |

</intent-contract>

## Code Map

- `evals/result.py` -- `EvalResult` (read-only input): `request.seed`, `code_only`, `agent_parts`, `execution.runs[]` (`run_id`, `week`, `repeat`, `cost_usd`, `agent_calls`), `execution.spent_usd/cap_usd/spend_unknown/shortfall`, `scorecards[]` (`Scorecard`, `TrapScorecard`), `summary` (`ScoreSummary`), `followup`, `human_caught`, `smoke`. `RESULT_FILE`.
- `evals/repeats.py` -- `ScoreSummary`, `ScoreKind`, `ScoreName`, `RATE_SCORES`: metrics and repeats table source.
- `evals/scoring.py` -- `Scorecard`, `StorylineStatus`, misses, false positives, defect misses: known failures.
- `evals/trap_report.py:137` `trap_lines`, `evals/smoke.py:94` `smoke_lines`, `evals/followup_scoring.py` `followup_lines`, `NO_TRACE_TEXT`; `evals/human_caught.py` `human_caught_lines`: reuse for case text.
- `evals/injection_scoring.py` `seeded_injections`; `evals/answer_key_store.py` `load_answer_key`, `DEFAULT_ANSWER_KEYS_DIR`; `evals/runner.py` `SEED_FOLDERS`, `DEV_SEED`, `HELDOUT_SEED`: golden-set section.
- `evals/plan.py` `FULL_LAYER`, `SMOKE_LAYER`: layer names.
- `src/delivery_copilot/cli/main.py` -- add `eval-report` command and `eval_reporter` injectable, like `eval`.
- `src/delivery_copilot/bootstrap/eval_run.py:46` `DEFAULT_EVAL_ROOT`; `bootstrap/weekly_run.py` `REPO_ROOT`.
- `pyproject.toml` -- import-linter contract "Copilot never imports evals": add declared edge `delivery_copilot.cli.main -> evals.report_command`.

## Tasks & Acceptance

**Execution:**
- `evals/matcher_changes.py` + `evals/matcher_changes.json` -- `MatcherChange` (date, description, reason, before_eval_id, after_eval_id) and loader; committed file starts `[]`.
- `evals/report.py` -- pure builder `build_report(results, skipped, key, changes) -> str` (sections below); split helpers into `evals/report_sections.py` if over ~400 lines.
- `evals/report_text.py` -- constant prose: limitations, why each golden-set case type was chosen, selection rule.
- `evals/report_command.py` -- `run_report_command(request, collaborators) -> int`: load results (sorted by eval ID, skipping invalid), answer key, changelog; write output; echo the path.
- `src/delivery_copilot/cli/main.py` -- `copilot eval-report [--eval-root] [--output]`; default output `evals/report.md`.
- `pyproject.toml` -- declared import edge.
- `tests/evals/test_report*.py`, `tests/cli/...` -- hand-built `EvalResult` fixtures covering every matrix row; CLI test with a fake reporter and one with the real one on a temp eval root.
- `evals/report.md` -- generated from `copilot eval --seed dev --weeks 1-10 --code-only` then `copilot eval-report`.
- `README.md` -- one paragraph after the smoke-eval paragraph.

**Acceptance Criteria:**
- Given stored eval results, when I run `copilot eval-report`, then `evals/report.md` has sections: Evals read, Headline metrics (dev | held-out), Detection lead time per storyline, Repeats, Judge calibration, Cost per run and per layer, Follow-up case, Errors caught by people (SM-C3), Known failures, Trap and detail cases, Smoke eval, Matcher changes, How the golden set is seeded, Limitations, Eval runs (one anchored section per eval with its week runs).
- Given any number cell in those sections, then it links to an eval ID section and states its trace or `no trace`.
- Given the report, then Limitations names synthetic data cleaner and smaller, author wrote storylines and prompts, judge calibration on one rater; golden-set section lists storylines with detection weeks and seeded case counts by type, computed from the answer key.
- Given the same stored results, when I run the command twice, then the two files are byte-identical.

## Spec Change Log

## Review Triage Log

### 2026-12-02 — Review pass

- verdicts: 44 findings — high 1, medium 13, low 13, false 9, maybe-false 0 (the remaining 8 duplicate an earlier row and share its verdict; each is still listed)
- Patches were applied directly by the orchestrator (the implementation subagent had finished), with tests added for each.
- findings:
  - `[medium]` `[patch]` B1 committed report cites a git-ignored eval ID and is not byte-reproducible across evals — INTRO and README now say eval folders are local, a new eval gets a new ID and a code-only eval gives the same numbers every time.
  - `[high]` `[patch]` B2 the data-defect and expected-Signal labels mixed units — each label now names its unit: headline "Data defects found by code checks (distinct seeded defects)"; "Recall (over expected Signal week listings)"; Repeats "Data defect week listings found"; Known failures "Expected Signal week listings not found" (also per storyline) and "Data defect week listings not found". A Units sentence in Repeats and Known failures explains week listings versus seeded cases. The committed report now adds up (24 of 27 found, 0 not found, 3 not assessed).
  - `[medium]` `[patch]` B3 the code-only report counted not-assessed items as failures — analyst-only defect types are counted and listed as "not assessed (code-only run)" in Known failures; headline cells read "not assessed (code-only run)" instead of "no value". Storylines that only analysts raise keep the scorer's "missed" status (Story 4.1 semantics); the code-only note explains them.
  - `[medium]` `[patch]` B4 "only a smoke eval" was printed when only a held-out full eval was stored — `missing_text` now returns NO_DEV_TEXT when a held-out eval exists (test added). The empty-scorecards part is false: see E5.
  - `[medium]` `[patch]` B5 a non-UTF-8 result.json crashed the command — `read_results` now catches UnicodeDecodeError (test added).
  - `[low]` `[reject]` B6 the folder name is not checked against eval_id — needs a copied or renamed eval folder by hand, which is unlikely; the fix adds a guard branch.
  - `[medium]` `[patch]` B7 numbers in the golden set, Eval runs and Evals read have no citation, and the README overclaimed — INTRO and README now say eval numbers cite their eval, rows under an eval's own heading belong to it, and golden-set counts come from the answer key.
  - `[low]` `[patch]` B8 hard-coded `answer_keys/42` and `seed 42` — GOLDEN_SET_TEXT now uses SEED_FOLDERS (test added). `--weeks 1-10` in the hint is a suggested command, not data; kept.
  - `[medium]` `[patch]` B9 untrusted text was rendered as Markdown — `escape` now collapses whitespace and backslash-escapes \ ` * _ [ ] < > |; `bullets` escapes every line; SKU lists are escaped (test plants a link, a heading and HTML in a false-positive description).
  - `[false]` `[reject]` B10 an eval that only asked the Follow-up counts as calling the model — it did call the model, and the per-seed code-only note now says its scores are code-only; test V1 pins the rule.
  - `[low]` `[patch]` B11 the smoke section printed the raw seed — now uses SEED_NAMES. The missing dev/held-out split is rejected: held-out cannot run before Story 7.2.
  - `[low]` `[patch]` B12 overclaiming text — "upper bound" became "likely higher"; the no-change text names the changelog, and Limitations says the changelog is kept by hand. The before/after order check is rejected as low: the changelog is written by hand and has no entries.
  - `[low]` `[patch]` B13 the per-eval spend line left out the Follow-up — now "Week-run spend … ; Follow-up …", and "repeat(s)" is singular or plural. Dev-only sections are rejected (see E3). `len((follow_up,))` is rejected: the schema has exactly one Follow-up, so the value is correct. A command test for held-out-only or smoke-only is rejected: covered by the build_report tests.
  - `[medium]` `[patch]` E1 UnicodeDecodeError — same as B5.
  - `[medium]` `[patch]` E2 missing_text with held-out only — same as B4.
  - `[low]` `[reject]` E3 sections read only ctx.dev — held-out evals cannot run before Story 7.2 (resolve_seed always refuses), and the story asks for side-by-side columns only in the metrics.
  - `[medium]` `[patch]` E4 the code-only note was global — it is now per seed ("The quoted dev eval is code-only"; test with a held-out eval).
  - `[false]` `[reject]` E5 empty scorecards in a quoted full eval — execute_eval always starts repeat 1 week 1 (the costliest run so far is 0), so a stored full eval always has at least one scorecard.
  - `[false]` `[reject]` E6 stability_lines with zero scorecards — unreachable, as E5.
  - `[false]` `[reject]` E7 a smoke result with empty scorecards — unreachable, as E5.
  - `[medium]` `[patch]` E8 unescaped false-positive descriptions — same as B9.
  - `[low]` `[patch]` E9 a trace_link containing `)` broke the link — now `[trace](<url>)` (tests updated).
  - `[low]` `[patch]` E10 escape covered only `|` and newlines — now escapes all Markdown-active characters (B9); run IDs are SimpleName and safe.
  - `[low]` `[reject]` E11 duplicate eval_id — same as B6.
  - `[low]` `[reject]` E12 non-atomic write — local generated file; running the command again rewrites it.
  - `[low]` `[reject]` E13 a miss whose storyline_id is not in the key — the key is committed and byte-identical to a generator run; needs a key change between eval and report.
  - `[medium]` `[patch]` E14 the "every number cell" claim — same as B7.
  - `[medium]` `[patch]` E15 "never fatal" claim — same as B5.
  - `[medium]` `[patch]` E16 global code-only note — same as E4.
  - `[low]` `[patch]` E17 hard-coded seed path — same as B8.
  - `[low]` `[reject]` E18 constant Follow-up count — same as B13.
  - `[medium]` `[patch]` V1 the Follow-up branch of called_model was untested — added test_a_code_only_eval_that_asked_the_followup_counts_as_calling_the_model.
  - `[medium]` `[patch]` V2 report_evals default paths were untested — added test_eval_report_defaults_to_eval_runs_and_evals_report_md.
  - `[medium]` `[patch]` V3 per-storyline miss rows were never asserted — extended the known-failures test with counts checked by hand from the key (SL-1 26, SL-5 6, no storyline 118).
  - `[low]` `[patch]` V4 the latest of several smoke evals was untested — added test_the_latest_of_several_smoke_evals_is_shown.
  - `[medium]` `[patch]` V5 — same as B4.
  - `[high]` `[patch]` V6 — same as B2.
  - `[medium]` `[defer]` I1 no week-run number has a real trace link — needs trace capture per week run; deferred (spec Never).
  - `[false]` `[reject]` I2 numbers link to the eval, not the week run_id — each eval's section lists its run IDs, so a number traces to its runs from there.
  - `[false]` `[reject]` I3 cost is not read from traces — EvalRun.cost_usd is the trace-derived agent cost from the run record (FR-54, runner.py).
  - `[medium]` `[defer]` I4 matcher changes are not detected — deferred with evidence; Limitations now states it.
  - `[false]` `[reject]` I5 held-out depends on a stored result, not prompt freeze — a held-out result can only exist after freeze, because resolve_seed refuses it until then.
  - `[false]` `[reject]` I6 no test on a real model-calling result — unit tests may not call a real model (engineering guidelines §5); paid results are covered by code_only=False fixtures.
  - `[high]` `[patch]` I7 — same as B2.

## Design Notes

Number cell example: `0.50 ([eval-20261202T120000Z](#eval-20261202t120000z), no trace)`. Anchor = eval ID lowercased (GitHub heading slug of `### eval-…`). Money via `Decimal.quantize(0.01, ROUND_HALF_UP)`, rates two decimals, counts as integers; rounding only at render.

Cost per layer: one row per stored eval, grouped by layer (full eval, smoke eval): week runs, week-run spend, Follow-up cost, total, cap, unknown-spend flag. Per-run table only for quoted evals. Costs come from run records (trace-derived agent cost, FR-54).

## Verification

**Commands:**
- `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run lint-imports` -- clean
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- pass
- `uv run copilot eval --seed dev --weeks 1-10 --code-only && uv run copilot eval-report` -- writes `evals/report.md`; rerun of `eval-report` gives no diff

## Paused — review findings to triage

Resolved on 2026-12-02: triaged in the Review Triage Log below, then patched, checked and committed.

Paused on 2026-12-02 at the owner's request, after all four review layers reported and before triage. Nothing below has been verified, patched or deferred yet. Line numbers like `report_sections.py:1134` are line numbers in the review diff file, not in the source file; locate the code by symbol.

### Resume steps

1. `cd` into the story-4-5 worktree, branch `story-4-5-eval-report`. The baseline is `baseline_revision` in this file's frontmatter. The WIP commit holds the implementation, the tests and a generated `evals/report.md`.
2. Re-run `bmad-build-auto` with this spec file as the argument. Status `in-review` routes it to step-04 (review). Either reuse the findings below as this pass's layer output, or launch the four layers again on a fresh diff (`git diff <baseline_revision>` with untracked files added via `git add -N .`).
3. Triage every finding below per step-04: one verdict and one route each, written as rows in `## Review Triage Log`.
4. Fix the patch findings, then re-run every check: `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run lint-imports`, `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov`.
5. Regenerate the report: run `uv run copilot eval --seed dev --weeks 1-10 --code-only`, then `uv run copilot eval-report`. Check that `evals/report.md` has no local paths.
6. Write `## Auto Run Result`, set `status: done`, and commit with hooks on. Do not push or merge.

Review layers: all four done (blind hunter, edge-case hunter, verification gap, intent alignment). What is left: triage, fixes, re-running the checks, regenerating the report and the final commit.

**Open question to settle first: the data-defect and expected-Signal unit clash.** Three reviewers flagged that the report uses one label for different units.
- "Data defects found by code checks" is 5 in the headline: distinct defect types, from `repeats._code_defects`.
- "Data defects found" is "24 of 27" in the Repeats table: defect-weeks, from `Scorecard.found_defect_count`.
- Known failures shows 3 not found (defect-weeks, of one type). The golden set shows 6 seeded (cases counted once in their detection week).
- Expected Signals: the golden set shows 36 (cases), while Known failures shows 153 not found (Signal-weeks; recall's denominator counts every week a Signal is listed).

The likely fix is to name the unit in every label (types / cases / week listings) and add one sentence that explains the difference.

### Blind hunter (N = 10)

- B1: the committed report's eval ID points to a git-ignored `eval_runs/` folder, so readers cannot follow it back. A re-run makes a new eval ID, so the report never comes out byte-identical. Either document that the report is a snapshot or commit the quoted result.
- B2: the data-defect and expected-Signal units clash (see the open question above).
- B3: the code-only report contradicts itself.
  - Known failures lists "Hours on wrong Work Item" misses that the trap section calls "not assessed".
  - Storylines only analysts can raise read "missed".
  - The headline shows "no value" instead of "not assessed".
- B4: `NO_FULL_EVAL_TEXT` ("only a smoke eval") is false when only a held-out full eval is stored, or when the dev eval has empty scorecards.
- B5: `read_results` does not catch `UnicodeDecodeError`, so a non-UTF-8 `result.json` crashes the command. The spec says such files are never fatal.
- B6: the folder name is never checked against `result.eval_id`. A duplicate `eval_id` gives duplicate headings, and anchors then point to the wrong eval.
- B7: number cells in "How the golden set is seeded", "Eval runs" and "Evals read" have no source citation. The test checks only `SECTIONS[1:12]`, and the README overclaims.
- B8: `report_text.py` hard-codes `answer_keys/42`, `seed 42` and `--weeks 1-10`.
- B9: untrusted text from models and source data goes into the Markdown unescaped (false-positive descriptions, `case.error`/`reason`, SKU lists, bullets). This goes against principle 8 / FR-46.
- B10: under `PAID_RULE`, an eval that only asked the Follow-up counts as having "called the model". The selection text then reads as if analysts ran.
- B11: the smoke section prints the raw seed string instead of `SEED_NAMES`, and has no dev/held-out split.
- B12: some text claims more than the data supports.
  - Limitations says synthetic scores are "an upper bound"; this is not proven.
  - "No matcher change" is printed without any check that the matcher is unchanged.
  - The changelog loader does not check that the before and after evals differ or are in order.
- B13: smaller gaps.
  - The per-eval "Spend of cap" line leaves out the Follow-up cost.
  - Lead time, Repeats and Known failures are shown for dev only.
  - `len((key.follow_up,))` is always 1.
  - There is no command-level test for an eval root with only held-out or only smoke results.

### Edge-case hunter

- E1: `report_command.read_results` does not catch `UnicodeDecodeError` (same as B5).
- E2: `ReportContext.missing_text` says "only a smoke eval" when a held-out full eval exists (same as B4).
- E3: the sections read only `ctx.dev`, so a stored held-out eval never shows outside the headline and cost tables.
- E4: the code-only note is global. A paid dev eval plus a code-only held-out eval labels the whole report code-only.
- E5: a quoted full eval with empty scorecards or summary (every run cut by the cap) renders tables with headers and no rows and no explanation.
- E6: `stability_lines(..., 0)` reports "n/a (one repeat)" for an eval with no scored repeat.
- E7: a smoke result with empty scorecards reads "No smoke eval stored".
- E8: false-positive descriptions and bullets are not escaped (same as B9).
- E9: a `trace_link` that contains `)` or spaces breaks the link. Use `[trace](<url>)`.
- E10: `escape` handles only `|` and newlines. `run_id`, SKU ids and `error_type` are not escaped.
- E11: duplicate `eval_id`s across folders (same as B6).
- E12: the report file is written in place without an atomic temp-file-and-rename step, so a failed write leaves a truncated file.
- E13: a miss whose `storyline_id` is not in the key gets no row, so the per-storyline rows do not add up to the total.
- E14 (claim, medium): the acceptance criterion "every number cell links" is broken in Evals read, Eval runs and the golden set (same as B7).
- E15 (claim, high): the spec says invalid files are never fatal, but `UnicodeDecodeError` escapes (same as B5).
- E16 (claim, medium): the code-only note is global (same as E4).
- E17 (claim, low): `seed 42` and its path are hard-coded (same as B8).
- E18 (claim, low): `len((key.follow_up,))` is a constant (same as B13).

### Verification gap

- V1 (proposed patch): `report_context.called_model`'s Follow-up branch (`code_only=True` with `followup_id` set) has no test. Add `test_a_code_only_eval_that_asked_the_followup_counts_as_calling_the_model`. B10 asks whether that rule is right at all; settle that first.
- V2 (proposed patch): the default paths of the real `report_evals` (`eval_runs/`, `evals/report.md`) are untested. Add a test that monkeypatches `delivery_copilot.cli.main.run_report_command`.
- V3 (proposed patch): the per-storyline "Expected Signals not found: <SL>" and "no storyline" rows are never asserted. Extend `test_known_failures_list_missed_storylines_and_false_positives` with hand-checked counts.
- V4 (proposed patch): choosing the latest of several smoke evals (`stored[-1]`) has no test. Add `test_the_latest_of_several_smoke_evals_is_shown`.
- V5 (other): `missing_text` says "only a smoke eval" when only a held-out eval exists (same as B4).
- V6 (other): the data-defect units clash (same as B2).

### Intent alignment (descriptive)

The diff implements these readings: number cells cite the eval, plus "trace or no trace"; cost comes from the stored run-record `cost_usd`; judge calibration is a placeholder; matcher changes come from a curated changelog; held-out depends on whether a result exists; the committed report comes from a code-only eval. It diverges from the stricter readings in these ways:
- I1: no week-run number has a real trace link; the test accepts the text `no trace`.
- I2: numbers link to the eval, not to the week `run_id`.
- I3: cost is read from the stored `cost_usd`, not from the traces themselves.
- I4: matcher changes are listed only when an entry is added to the JSON by hand; nothing detects a change.
- I5: the held-out column depends on whether a result exists, not on prompt-freeze state.
- I6: no test runs the report on a real model-calling result.
- I7: the data-defect units clash (same as B2).

## Auto Run Result

Status: done

**Summary:** `copilot eval-report` writes `evals/report.md` only from stored `eval_runs/*/result.json`, the dev answer key and `evals/matcher_changes.json`. It calls no model and needs no API key. Each label names its unit. Every eval number cites its eval ID and trace (or `no trace`). The committed report comes from a code-only dev eval (weeks 1-10) and says so.

**Files changed:**
- `evals/report.py` — assembles the report; Evals read, Judge, Matcher changes, Golden set, Limitations and Eval runs sections.
- `evals/report_sections.py` — headline, lead time, repeats, cost, Follow-up, SM-C3, trap and smoke sections.
- `evals/report_failures.py` — the Known failures section (split out to keep modules under 400 lines).
- `evals/report_context.py` — picks the quoted eval per seed; text for missing evals.
- `evals/report_format.py` — sources, number formatting, escaping of untrusted text, tables.
- `evals/report_text.py` — the fixed prose.
- `evals/report_command.py` — reads results, skips invalid ones, writes the file.
- `evals/matcher_changes.py` and `evals/matcher_changes.json` — the matcher changelog (empty).
- `evals/errors.py` — MatcherChangelogError, ReportWriteError.
- `src/delivery_copilot/cli/main.py` — the `eval-report` command; the `eval` command moved into `_add_eval` (no behaviour change).
- `pyproject.toml` — declared import edge `cli.main -> evals.report_command`.
- `README.md` — one paragraph on the command.
- `evals/report.md` — generated.
- Tests: `tests/evals/conftest.py`, `test_report.py`, `test_report_command.py`, and `tests/delivery_copilot/cli/test_main.py` (report tests).

**Review findings:** 44 in total.
- Patched: B1, B2/V6/I7 (unit clash), B3, B4/E2/V5, B5/E1/E15, B7/E14, B8/E17, B9/E8/E10, B11, B12, B13 (spend line), E4/E16, E9, V1, V2, V3, V4.
- Deferred: I1 (week-run trace links), I4 (matcher change detection).
- Rejected, each with its reason in the triage log: B6/E11, B10, E3, E5, E6, E7, E12, E13, E18, I2, I3, I5, I6, plus the rejected parts of B8, B11, B12 and B13.

**Patched counts by verdict:** high 1 (the unit clash group), medium 9 groups, low 7.

**Follow-up review recommended:** true. A high finding (the unit clash) was patched on a first pass. The specific risk not yet re-verified by an independent reviewer is that the new unit labels and the code-only "not assessed" split in Known failures read correctly on a paid eval with analyst output.

**Verification:**
- `ruff format --check`, `ruff check`, `mypy` (439 files) and `lint-imports` (11 kept) are clean.
- `pytest`: 3961 passed, 99.43% coverage; the same with `GITHUB_ACTIONS=true`.
- `pytest -m slow --no-cov`: 2 passed.
- `evals/report.md` was regenerated from a fresh code-only eval. Two runs of `eval-report` were byte-identical, and the report holds no local paths.

**Residual risks:**
- The tests for the patches were written alongside the fixes rather than seen failing first.
- The committed report cites a local, git-ignored eval ID.
- Held-out sections beyond the headline will need a pass when Story 7.2 makes held-out runs possible.
