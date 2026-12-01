---
title: 'Story 4.1: Eval runner with isolated state and detection lead time'
type: 'feature'
created: '2026-12-01'
status: 'in-progress'
baseline_revision: 'fd8c76f7ff61080415ee317e60f449550005e441'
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

**Problem:** Nothing yet runs the copilot over a seed's weeks and scores its Signals against the answer key, so the headline metric (detection lead time, FR-50) and Signal precision and recall cannot be measured (FR-49, FR-53, AD-4, AD-12).

**Approach:** A new `copilot eval --seed <dev|heldout> --weeks <a-b> --repeats <n>` command. For each repeat it gives a fresh throwaway state scope (its own runs folder and SQLite state), runs and finalises each week in order through the existing Weekly Run and finalise use cases, then scores the produced Signals with the Story 2.3 matcher: per storyline, the first week raised against its detection week; precision and recall with provisional thresholds; unmatched produced Signals listed as false positives. Today only code raises Signals (the analysts are not merged), so the result honestly covers only what code catches.

## Boundaries & Constraints

**Always:**
- Each (seed, repeat) uses a new folder `<eval_dir>/<seed>-r<n>/` as its runs root; the runner refuses an existing one. The Program's own `runs/` is never read or written.
- Weeks run in order; each week is finalised (recorded proposals, no Overrides, no pack checks) before the next, so the next run has a previous final week.
- Matching only through `evals.matcher.matches` (one link function, AD-6). Produced Signals of run week `w` are compared with the answer-key Signals of week `w`.
- All counts, rates and lead times are computed by code; rates are `Decimal`, rounded once for display (2 places).
- Thresholds (precision 0.8, recall 0.7, storylines on time 5) and the full-eval spend cap come from `evals/eval_config.toml` and are labelled provisional in output.
- Eval spend is the sum of each run's `agent_budget.cost_usd`; a run with calls but unknown cost counts as reaching the cap (fail closed). At the cap the eval stops; the output lists the (repeat, week) runs not made (the shortfall) and scores what ran.
- When the Weekly Run has agent steps, the command shows an estimated cost (mean measured cost per week run from earlier eval results of the same seed × planned runs; "no measured runs yet" with the cap as worst case otherwise) and waits for confirmation (`--yes` skips the prompt). With no agent steps it prints that the eval makes no model calls and costs nothing, and asks nothing.
- `--seed heldout`: refused without `--allow-heldout`; refused unless HEAD is a tagged commit; then, until Story 7.2, always fails with a message that the held-out Program is created only at prompt freeze (owner decision D4). Nothing held-out is read or written.
- Answer-key additions: optional `evals/answer_keys/<seed>/additions.json`; each entry needs a non-blank reason, a week range and an expected Signal; additions are merged into those weeks and printed with their reasons.
- The command's result (request, per-run IDs, produced Signals, costs, scorecards) is written to `<eval_dir>/result.json`. Default eval root `eval_runs/` (git-ignored).

**Never:**
- No real model calls or API keys in tests (fake runners or the in-process MCP server with no agent steps).
- No second matcher; no faked analyst output; no held-out seed, Program or answer key committed.
- `evals` imports only `application`, `domain`, `delivery_contracts` (and itself). Product code imports `evals` only at the single, declared CLI edge `delivery_copilot.cli.main -> evals.command`.
- No edits to `sprint-status.yaml`. Edits to `cli/main.py` and `bootstrap/weekly_run.py` stay additive.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Dev, full range | `--seed dev --weeks 1-10` | 10 runs and finalisations in a new scope; scorecard: each of the 6 storylines with detection week, first raised week and status; "N of 6 on time (target ≥ 5, provisional)"; precision, recall; false positives listed | exit 0 |
| Storyline early / on time | matched first in week ≤ detection week | status `on time`, weeks early shown | — |
| Storyline late | first match after detection week | `late` | — |
| Storyline never raised | no match in eval weeks; detection week within them | `missed` | — |
| Detection week after last eval week, not raised | `--weeks 1-3`, SL-3 detected week 6 | `not due` (excluded from on-time count, shown) | — |
| Detection week before first eval week | `--weeks 5-10`, SL-2 detected week 3 | `not covered` (excluded, shown) | — |
| No produced Signals / no expected | zero denominator | precision or recall shown `n/a` | — |
| Repeats | `--repeats 2` | two scopes `dev-r1`, `dev-r2`; one scorecard per repeat | — |
| Spend cap reached | cumulative cost ≥ cap after a run | stop; shortfall lists remaining (repeat, week); scorecard of runs made | exit 1 |
| Unknown cost | run with calls and `cost_usd` None | treated as cap reached | exit 1 |
| Bad weeks | `--weeks 0-3`, `5-2`, `x`, or outside Program/answer key | usage error message | exit 2 |
| Heldout without flag | `--seed heldout` | "needs --allow-heldout" | exit 1 |
| Heldout untagged | flag, HEAD not tagged | "runs only against a tagged commit" | exit 1 |
| Heldout tagged | flag and tag | "held-out Program does not exist yet: created only at prompt freeze (D4, Story 7.2)" | exit 1 |
| Existing scope | scope folder exists | refused, nothing run | exit 1 |
| Confirmation declined | agent steps present, answer no | "Eval cancelled; nothing was run." | exit 1 |
| Bad addition | blank reason or bad range | validation error naming the file | exit 1 |

</intent-contract>

## Code Map

- `evals/matcher.py` -- `matches(produced, expected, *, run_week)`; reuse, never re-implement.
- `src/delivery_contracts/answer_key.py` -- `AnswerKey`, `Storyline`, `WeeklyAnswerKey.signals`, `ExpectedSignal.storyline_id`.
- `evals/answer_keys/42/answer_key.json` -- dev answer key (Program PRG-ERP, 6 storylines, weeks 1-10).
- `src/delivery_copilot/bootstrap/weekly_run.py` -- `run_weekly(program_id, week, runs_dir, env, source_factory, clock, tracer_factory, llm_mode)` returns `StartedRun` (`record.run_id`, `record.agent_budget`, `computed.signals`); `finalise_weekly(run_id, program_id, runs_dir, clock)`. `SqliteState(runs_dir)` keeps state at `<runs_dir>/<program>/state.sqlite3`, so a fresh `runs_dir` is a fresh state scope. Agent steps are not wired yet (`start_weekly_run(agent_steps=())`).
- `src/delivery_copilot/domain/runs.py:104` -- `AgentBudgetRecord.cost_usd` (None = unknown), `calls`.
- `src/delivery_copilot/cli/main.py` -- `create_app(...)` with injectable collaborators; add an `eval` command the same way.
- `pyproject.toml` `[tool.importlinter]` -- contract "Copilot never imports evals or the source server": add `ignore_imports = ["delivery_copilot.cli.main -> evals.command"]`.
- `tests/delivery_copilot/bootstrap/test_bootstrap_weekly_run.py` -- pattern for in-process MCP source (`_SourceFactorySpy`), ticking clock and `build_tracer(run_id, env={})`.

## Tasks & Acceptance

**Execution:**
- `tests/evals/test_scoring.py`, `evals/scoring.py` -- test first: pure `score_eval(produced: Mapping[int, Sequence[Signal]], key: AnswerKey, weeks: range, thresholds) -> Scorecard` with storyline outcomes (on time, late, missed, not due, not covered), precision, recall, false positives, misses -- hand-built Signals.
- `tests/evals/test_settings.py`, `evals/settings.py`, `evals/eval_config.toml` -- validated eval config (provisional thresholds, full-eval cap).
- `tests/evals/test_answer_key_store.py`, `evals/answer_key_store.py` -- load a seed's key and optional additions (reason required, merged into weeks).
- `tests/evals/test_runner.py`, `evals/runner.py` -- seed resolution and held-out gate, week-range parsing, scope creation, run-then-finalise order, spend cap and shortfall, cost estimate -- with a fake week runner.
- `tests/evals/test_command.py`, `evals/command.py` -- text of the scorecard and outcome lines, `result.json`, exit status; the single entry the CLI imports.
- `src/delivery_copilot/bootstrap/eval_run.py`, `tests/delivery_copilot/bootstrap/test_bootstrap_eval_run.py` -- week runner over `run_weekly`/`finalise_weekly` for a given runs root, the Weekly Run's agent parts, HEAD tag reader.
- `src/delivery_copilot/bootstrap/weekly_run.py` -- add `weekly_agent_steps(config) -> tuple[AgentStep, ...]` (empty today) and pass it to `start_weekly_run`, so the eval and the run read one list.
- `src/delivery_copilot/cli/main.py`, `tests/delivery_copilot/cli/test_main.py` -- additive `eval` command and `create_app` parameter.
- `pyproject.toml`, `.gitignore` -- import-linter edge; ignore `/eval_runs/`.
- `tests/evals/test_eval_dev_seed.py` -- integration: dev seed weeks 1-10 through the in-process MCP server, isolated scope, Program `runs/` untouched; storylines-on-time count asserted from the answer key by hand.

**Acceptance Criteria:**
- Given `copilot eval --seed dev --weeks 1-10`, when it runs, then each week is run and finalised in a new scope under the eval folder, the Program's `runs/` is untouched, and the output shows per-storyline lead time, "N of 6 on time (target ≥ 5)", precision and recall labelled provisional, false positives, and the no-cost line.
- Given the eval spend cap is reached, when the next run would start, then the eval stops, reports the shortfall and exits 1.
- Given `--seed heldout`, when run in any state today, then it fails clearly and no scope is created.

## Spec Change Log

## Review Triage Log

## Design Notes

The CLI is an entry point like the composition root: `cli.main` wires `bootstrap.eval_run` (adapters) into `evals.command` (scoring), so `evals` never imports adapters and agents still have no path to the answer key (AD-15). The week runner is a structural `Protocol` declared in `evals.runner` using application types (`StartedRun`, `FinalisedRun`); bootstrap satisfies it without importing `evals`.

Storyline first raised week = the earliest eval week in which any answer-key Signal of that storyline (that week's list) is matched by a produced Signal of that week.

## Verification

**Commands:**
- `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run lint-imports`, `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest` -- all pass.
- `uv run copilot eval --seed dev --weeks 1-10` -- scorecard printed, exit 0.
- `uv run copilot eval --seed heldout` -- clear D4 refusal, exit 1.
