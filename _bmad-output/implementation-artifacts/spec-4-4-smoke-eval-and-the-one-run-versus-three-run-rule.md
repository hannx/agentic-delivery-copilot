---
title: 'Story 4.4: Smoke eval and the one-run versus three-run rule'
type: 'feature'
created: '2026-12-02'
status: 'done'
baseline_revision: '8be49d80f77059f8e0102ac0c268dbbe135493a2'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/_bmad-output/implementation-artifacts/epic-4-context.md'
  - '{project-root}/docs/engineering-guidelines.md'
warnings: [oversized]
deferred: []
---

<intent-contract>

## Intent

**Problem:** `copilot eval` has no cheap way to catch breakage: the only paid option is the full eval over 10 weeks. And nothing says which scores are stable enough to quote: repeats are printed one by one, with no median, no min–max and no warning when a one-run score sits close to its threshold (FR-52, FR-53).

**Approach:** `copilot eval --smoke` picks, by code from the answer key, the one week that holds the Scope Creep storyline, the misattribution storyline and an injection seeded that week. It runs that week once, with its own spend cap, the usual estimate and confirmation, and prints catalogue evals 1, 4, 5 and 7. Every non-smoke eval ends with a "Scores to quote" section. LLM-dependent scores show the median and min–max over the repeats; deterministic scores are computed once; a score from fewer than 3 runs within 10% of its threshold is flagged "needs three runs before it counts".

## Boundaries & Constraints

**Always:**
- The smoke week, every median, min–max and flag come from code (G-8). Test expectations come from the answer key by hand.
- These come from `evals/eval_config.toml`, each with a code default so old files still load:
  - the Scope Creep storyline ID (`[smoke]`);
  - the smoke spend cap (`[spend] smoke_eval_max_usd`);
  - the number of runs a quoted score needs and the near-threshold share (`[repeats]`).
- The misattribution storyline ID comes from `[traps]`.
- An injection counts for the smoke week only if its detection week is that week, matching how `score_injections` picks injection cases.
- A score is LLM-dependent only when agent steps ran. In a code-only eval (`--code-only` or no agent parts), every score is deterministic: it is computed once, from repeat 1, and never flagged.
- On `--code-only`, analyst cases still read "not assessed (code-only run)"; the summary counts them as no value.
- Edits to shared eval files are additive: new result fields have defaults, and the existing console lines stay unchanged. Story 7.4 runs in parallel and touches docs only.

**Never:**
- No real model call and no API key in tests.
- No model switch to Haiku: models per role come from config and stay out of scope.
- No CI smoke job (Phase 2), no report file (Story 4.5), no judge (Story 4.3).
- No change to the runner's repeat loop, the answer key, the generator, the scorers' outcomes or `sprint-status.yaml`. `evals` never imports adapters or bootstrap.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Pick the smoke week, seed 42 | SL-3 is listed from week 6, SL-6 from week 7; injection detection weeks are 1, 4 and 8 | week 8, injection TR-08-4-U06 | — |
| No week qualifies | key without a fresh injection in any week listing both storylines | error naming the three things needed | exit 1 |
| `--smoke` with `--weeks` or `--repeats 2` | flags | refused: the smoke eval runs one week, once | exit 2 |
| Smoke with agents | agent parts, measured runs | estimate for 1 week run against the smoke cap; asks before running | declined: exit 1 |
| Smoke `--code-only` | flag | no confirmation; evals 4, 5 and 7 read "not assessed (code-only run)" where analysts are needed | — |
| Smoke eval 1 | storyline raised in week 8 | "raised in week 8 (detection week 6)"; lead time needs the full eval | — |
| 3 repeats, LLM | precision 0.75, 0.80, 0.90 | median 0.80, min 0.75, max 0.90 over 3 runs; no flag | — |
| One run, LLM, near | precision 0.75, threshold 0.80 (window 0.72–0.88) | flagged "needs three runs before it counts" | — |
| One run, LLM, far | recall 0.50, threshold 0.70 | not flagged | — |
| Precision None in one repeat | values 0.8, None, 0.9 | median over the 2 values, "over 2 runs" | — |
| Deterministic | data defects found by code checks; code-only eval | value from repeat 1, "(deterministic, computed once)" | — |

</intent-contract>

## Code Map

- `evals/command.py`:
  - `EvalRequest` (add `smoke`); `_run`, `_confirmed`, `_estimate_text`, `_spend_lines` and `_report` (the cap is named per layer); `_asks_followup` (the smoke eval asks no Follow-up).
  - The module is about 480 lines, so new logic goes into new modules.
- `evals/runner.py`:
  - `parse_weeks` and `execute_eval(weeks=range(w, w+1), repeats=1, cap_usd=...)` run one week, unchanged;
  - `estimate_cost(planned_runs=1)`.
- `evals/scoring.py`: `Scorecard.storylines[*].first_raised_week` is set even for `NOT_COVERED`, so it serves as the smoke's "raised in week".
- `evals/trap_scoring.py`: `TrapScorecard.cr_recall`, `.attribution`, `.injections` and `.defect_recall`.
- `evals/detail_scoring.py`: `ANALYST_DEFECT_TYPES` decides which defect types are code-checked (deterministic).
- `evals/injection_scoring.py`: `_injections(key)` decides which injections are seeded in a week; expose it as a public `seeded_injections` (additive).
- `evals/trap_report.py`: expose the CR recall, attribution and injection lines as public functions (additive), for reuse in the smoke report.
- `evals/result.py`: `EvalResult` gains `smoke: SmokeWeek | None = None` and `summary: tuple[ScoreSummary, ...] = ()`.
- `evals/settings.py`, `evals/eval_config.toml`: `[smoke]`, `[repeats]` and `[spend] smoke_eval_max_usd`.
- `evals/errors.py`: `SmokeWeekNotFoundError(EvalError)`.
- `src/delivery_copilot/cli/main.py`: the `eval_` command gains a `--smoke` option passed into `EvalRequest`; update the module docstring.
- Tests: `tests/evals/test_command.py` has the fake week runner and console, and the real dev answer key. `tests/evals/test_eval_dev_seed.py` holds the code-only dev seed integration.

## Tasks & Acceptance

**Execution:**
- `tests/evals/test_settings.py`, `evals/settings.py`, `evals/eval_config.toml`: the new tables, their defaults, and refusal of bad values.
- `tests/evals/test_smoke.py`, `evals/smoke.py`:
  - `SmokeWeek` and `pick_smoke_week(key, scope_creep_id, misattribution_id)`;
  - `smoke_lines(score, smoke)` for evals 1, 4, 5 and 7.
- `tests/evals/test_repeats.py`, `evals/repeats.py`: `ScoreSummary`, `summarise_scores(scores, *, code_only, thresholds, rule)` and `summary_lines`.
- `tests/evals/test_injection_scoring.py`, `tests/evals/test_trap_report.py`: the public helpers.
- `tests/evals/test_command.py`, `evals/command.py`, `evals/result.py`, `evals/errors.py`:
  - the smoke flow: refusals, estimate, cap, report, `result.json` fields;
  - the summary section printed after a full eval.
- `tests/delivery_copilot/cli/test_main.py`, `cli/main.py`: `--smoke`.
- `tests/evals/test_eval_dev_seed.py`: a code-only smoke on the dev seed runs week 8 only and prints the four evals.
- `README.md`: one paragraph on `--smoke` and the "Scores to quote" section.

**Acceptance Criteria:**
- Given `copilot eval --seed dev --smoke`, when it runs, then it shows the estimate and asks first. It then runs week 8 once, in a fresh scope, and prints evals 1, 4, 5 and 7.
- Given the full eval with `--repeats 3` and agents, when results are aggregated, then:
  - every LLM-dependent score prints as median and min–max;
  - deterministic scores print once;
  - `result.json` holds the summary.
- Given a one-run LLM score within 10% of its threshold, then it reads "needs three runs before it counts".

## Spec Change Log

## Review Triage Log

### 2026-12-02 — Review pass
- verdicts: 31 findings — high 0, medium 0, low 19, false 6, maybe-false 0 (6 intent-audit observations rejected as readings the story settles)
- findings:
  - (blind 1) `[low]` `[patch]` not-checkable injections and unknown-speaker attributions counted as assessed (0 instead of no value) — both now no value (`UNSCORED_*` sets), tests added and seen failing with the fix reverted.
  - (blind 2) `[low]` `[reject]` passed counts print no "of N" — the per-repeat trap section printed just above lists every case; the fix adds result fields.
  - (blind 3) `[low]` `[reject]` storylines-on-time threshold compared on a partial week range — same as the existing scorecard line "N of 6 on time (target ≥ 5)"; a flag would need ≥ 4.5 on time in a short range.
  - (blind 4) `[low]` `[patch]` smoke skipped the reported-misses read: `--runs-dir` ignored and a zero `human_caught` stored — every eval now reads it; smoke stores it without printing; test added and seen failing with the fix reverted.
  - (blind 5) `[low]` `[patch]` "(1 week runs)" — singular "1 week run".
  - (blind 6) `[false]` `[reject]` smoke week may not load the SL-6 quote — snapshots hold Transcripts of weeks 1 to the given week (`SourceOperation.GET_TRANSCRIPTS`); the dev-seed run shows TR-07-3-U06 said by P-018.
  - (blind 7) `[low]` `[patch]` `ScoreSummary.quoted_runs = 3` duplicated the config default — default removed.
  - (blind 8) `[low]` `[reject]` `check_smoke_options` called twice — harmless; the early call refuses before the answer key is read.
  - (blind 9) `[false]` `[reject]` smoke stores `risk_stability` from one run — any one-repeat eval does; each entry carries its repeat count.
  - (blind 10) `[low]` `[patch]` eval 1 heading said "detection lead time" — now "storylines raised in week N (those the key lists that week)".
  - (blind 11) `[low]` `[reject]` `SmokeWeek` fields loosely typed — only code writes them, from validated settings.
  - (blind 12) `[low]` `[reject]` untested corners (explicit `--repeats 1`, CLI `--repeats 2`, zero threshold, empty agent parts) — the refusal and summary paths are unit-tested; the rest are default values.
  - (blind 13) `[low]` `[patch]` README did not explain the flag rule — README now says relative 10%, median under 3 runs, empty smoke `summary`.
  - (edge 1) `[low]` `[reject]` a repeat cut short by the spend cap enters the median — such an eval already exits 1 and lists the runs not made; filtering needs the plan in the summariser.
  - (edge 2) `[low]` `[reject]` deterministic value from a truncated repeat 1 — same root as edge 1.
  - (edge 3) `[low]` `[reject]` zero threshold collapses the band to equality — a zero target is no target.
  - (edge 4) `[low]` `[patch]` `--smoke --repeats 1` accepted though README says "no --repeats" — README now says it refuses `--repeats` above 1 (1 is the default).
  - (edge 5) `[low]` `[patch]` smoke `human_caught` zero — same patch as blind 4.
  - (edge 6) `[false]` `[reject]` a listed storyline missing from `key.storylines` — the answer key names only its own storylines; generator-built.
  - (edge 7) `[false]` `[reject]` smoke without agent parts does not ask — no model call, the same "costs nothing" path as the full eval.
  - (edge 8) `[low]` `[patch]` README `--repeats` claim — same patch as edge 4.
  - (vgap 1) `[low]` `[patch]` the smoke's reported-misses behaviour was not pinned — test added with the blind 4 patch.
  - (vgap 2) `[low]` `[patch]` config values never reached the command with non-default values — tests added for a 1.5 smoke cap and a 0.5 precision threshold showing "needs three runs before it counts" on the console.
  - (intent a) `[false]` `[reject]` eval 5 prints only the misattribution cases — the judge part of Citation support is Story 4.3; code's part (quotes, speakers) is shown.
  - (intent b) `[false]` `[reject]` week picked from the key, not the snapshot — the week-8 snapshot holds the quote (blind 6).
  - (intent c) `[low]` `[reject]` no CI job — PRD §6 puts the smoke in CI in Phase 2; the story's AC is the CLI.
  - (intent d) `[low]` `[reject]` the flag cannot fire with 3 values and the smoke has none — FR-52 flags only scores from fewer than 3 runs; smoke scores have no thresholds.
  - (intent e) `[low]` `[reject]` only thresholded scores can be flagged — the PRD gives thresholds only for those.
  - (intent f) `[low]` `[reject]` flag rather than automatic re-run — the story's AC says "flagged"; a re-run is paid and stays the owner's call.
  - (intent g) `[low]` `[reject]` "computed once" at report level — the runner's repeat loop is unchanged by design; deterministic scores are reported once from repeat 1.
  - (intent h) `[low]` `[reject]` tone and judge scores missing — Story 4.3.

## Design Notes

The scores in the summary:

| Score | Kind | Threshold |
|---|---|---|
| Storylines on time | LLM | `storylines_on_time` |
| Precision | LLM | `precision` |
| Recall | LLM | `recall` |
| CR Candidates found | LLM | none |
| Misattribution cases passed | LLM | none |
| Injection cases passed | LLM | none |
| Data defects found by code checks | always deterministic | none |

- "Within 10%" is relative: |value − threshold| ≤ 0.1 × threshold. For example, the precision threshold 0.80 gives the window 0.72–0.88. With fewer than 3 values, the flag looks at the median.
- Median uses `statistics.median` on Decimals. Rounding happens only for display.
- For eval 1, the smoke reports which storylines listed in the smoke week were raised in it. One week cannot show how early a storyline was raised; that is the full eval's job.

## Verification

**Commands:**
- `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run lint-imports`, `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest` and `uv run pytest -m slow --no-cov`: all must pass.
- `uv run copilot eval --seed dev --smoke --code-only`: runs week 8 only, prints evals 1, 4, 5 and 7, exits 0 and costs $0.00.

## Auto Run Result

Status: done

**Summary:** `copilot eval --smoke` picks from the answer key, by code, the first week that holds the Scope Creep storyline (`[smoke]`), the misattribution storyline (`[traps]`) and an injection seeded that week; on the dev seed that is week 8 (TR-08-4-U06). It runs that week once in a fresh scope against its own cap (`[spend] smoke_eval_max_usd = "2"`), shows the estimate and asks first, asks no Follow-up, and prints catalogue evals 1, 4, 5 and 7. Every other eval ends with "Scores to quote": LLM-dependent scores as median and min–max over the runs, deterministic ones once from repeat 1, and "needs three runs before it counts" on a score from fewer than 3 runs within 10% (relative) of its threshold (`[repeats]`).

**Files changed:**
- `evals/smoke.py` -- `SmokeWeek`, `pick_smoke_week`, `smoke_lines`.
- `evals/repeats.py` -- `ScoreSummary`, `summarise_scores`, `summary_lines`.
- `evals/plan.py` -- weeks, cap and layer of an eval; smoke option checks.
- `evals/command.py`, `result.py`, `settings.py`, `eval_config.toml`, `errors.py` -- additive wiring, new defaulted fields and tables.
- `evals/injection_scoring.py`, `trap_report.py` -- public `seeded_injections` and line helpers.
- `src/delivery_copilot/cli/main.py` -- `--smoke`.
- `README.md` -- smoke and "Scores to quote" paragraph; tests in `tests/evals/` and the CLI tests.

**Review findings:** 31. Patched: 12 rows (all low) through 7 fixes. Deferred: 0. Rejected: 19, reasons in the Review Triage Log.

**Follow-up review recommendation:** false (0 high and 0 medium patched).

**Verification:** ruff format --check, ruff check, mypy strict (428 files), lint-imports (11 kept); pytest 3908 passed (99.42%), also with `GITHUB_ACTIONS=true`; `pytest -m slow --no-cov` 2 passed. `uv run copilot eval --seed dev --smoke --code-only`: week 8 only, exit 0, $0.00 of the $2.00 smoke-eval cap. Two patch tests were written after their fix; both were seen failing with the fix reverted.

**Residual risks:** the paid smoke has not run (no model calls in tests); the $2 smoke cap is a guess until a measured run exists; code-only repeats still run every repeat (only the report computes deterministic scores once).
