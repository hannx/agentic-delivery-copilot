# Epic 4 Context: The author measures detection against the answer key

<!-- Generated from planning artifacts. Regenerate with compile-epic-context if planning docs change. -->

## Goal

Give the author a repeatable, cost-bounded way to prove how well the copilot works. She runs the smoke and full evals by hand over a seed's weekly snapshots. The output covers detection lead time (the headline metric: was each seeded storyline raised by its detection week?), Signal precision and recall, code-scored trap and detail cases, and judge scores calibrated against her own labels. Everything lands in a report she can regenerate from one command and a seed. Every quality claim the project makes rests on this epic.

## Stories

- Story 4.1: Eval runner with isolated state and detection lead time
- Story 4.2: Code-scored trap and detail cases
- Story 4.3: Cross-family judge calibrated against the author's labels
- Story 4.4: Smoke eval and the one-run versus three-run rule
- Story 4.5: Eval report generated from runs

## Requirements & Constraints

- **Golden set** covers every seeded storyline, data defect, the misattribution trap, every prompt-injection variant and the client-safe leak. Standing Rule cases come later, in Phase 2. Results are scored against the answer key.
- **Code scores whatever allows an exact match**: IDs, weeks, categories, levels, statuses, numbers. The LLM judge scores only what code cannot (tone, support for non-numeric Claims, how well a Risk is described). No number in any eval output comes from an LLM.
- **Headline metric:** for each storyline, compare the first week it was raised with the answer-key detection week. Target: at least 5 of the 6 Phase 1 storylines on time, measured on the held-out seed. The six storylines are Bank Gateway overrun, Master Data readiness, Scope Creep in Transcripts, the 12-bugs-10-cosmetic Red trap, Item Master risk to Mock Cutover and the Tax API misattribution trap.
- **Precision ≥ 0.8 and recall ≥ 0.7** are provisional and must be labelled as such until judge calibration fixes them. Produced Signals with no answer-key match count as false positives and are listed for manual review. A legitimate finding may be added to the answer key only with a logged reason.
- **Matching** uses the same storyline reference (at least one shared Work Item or Transcript utterance ID), a compatible Signal Category, and a week no later than the run week. Any change to the matcher after results exist is reported with before and after scores.
- **Judge:** comes from a different model family (Mistral, eval only, key from the environment). Scores are structured (1–5 plus a reason) and traced. Calibration uses 30–50 examples the author labels. Agreement is quadratic-weighted Cohen's kappa, reported per rubric. A pass/fail threshold applies only where kappa ≥ 0.6 and there are at least 15 labelled examples. The adapter throttles and resumes on free-tier rate limits instead of failing.
- **Repeats:** deterministic checks run once and the smoke eval runs once. Any LLM-dependent score quoted publicly, and any before/after claim, needs 3 runs reported as median and min–max. A one-run score within 10% of its threshold is flagged as needing 3 runs.
- **Layers and cost:** each eval layer has a spend cap. A run that hits the cap stops and reports the shortfall. Before real model calls, show the estimated cost from measured runs and wait for the owner's confirmation. The smoke eval runs one weekly snapshot that holds the Scope Creep storyline, the misattribution trap and a seeded injection. It covers catalogue evals 1, 4, 5 and 7. Phase 1 runs smoke and full evals by hand only; CI runs only the deterministic layer.
- **Cost per run and per layer** comes from traces, not estimates.
- **Report:** written to `evals/report.md`. Every number links to the eval run ID and trace that produced it. Dev and held-out columns sit side by side, with held-out marked "not run yet" until prompts are frozen. The report has a Limitations section and a section on how the golden set is seeded.

## Technical Decisions

- **Isolated state:** each (seed, repeat) gets a fresh, throwaway SQLite state database. Evals never touch the Program's own state, and the held-out seed always gets its own scope. State stays append-only. "Last week" means the latest `final` run record in the same scope.
- **Held-out seed:** requires an explicit flag and a tagged commit, since "frozen" means a tagged commit. Until the held-out Program exists, `--seed heldout` fails with a clear message that it is created only at prompt freeze.
- **Consecutive weeks:** within the throwaway scope, the runner finalises each week as recorded proposals, with no Overrides and no pack checks, so the next week has a previous final week.
- **Matcher = Signal link function.** The domain link function also handles cross-week continuity and in-run de-duplication. Detection week is the week of the first Signal in a linked chain. Do not write a second matcher.
- **Answer key** lives under `evals/` and is read only by `evals`. Product agents have no path to it.
- **Dependency direction:** `evals` may import `application`, `domain` and `delivery_contracts`. Nothing in the product imports `evals`. The judge sits behind a port, with its Mistral adapter constructed in the composition root.
- **Models per role** come from config through LLMPort. A model change counts only after an eval re-run. The smoke eval may run on Haiku because its job is catching breakage.
- **Time and randomness are injected** (Clock, seeded random), so scoring is reproducible from (seed, clock). LLM outputs are reproducible only through recorded runs.
- **Eval assets** sit in their own folders: rubrics in `evals/rubrics/`, plus the golden set, matcher wiring, judge, runner and report under `evals/`.
- **Cost levers, in order if the budget is tight:** smoke eval on Haiku; then the full eval on the 5 key weeks instead of all 10; 3 repeats only for the release report; Follow-up and Standing Rule cases run once. Cut runs, not evals.

## Cross-Story Dependencies

- **Built before this epic:** the answer key and seeded storylines, defects, traps and injections from the generator (Epic 1); the Signal model and matcher/link function (Story 2.3); week finalisation and run records (Story 2.9); the analysts, verification gate, injection flags and Langfuse traces with cost (Epic 3).
- **Within this epic:** 4.1 supplies the runner, isolated scopes and stored per-week Signals. 4.2 scores on top of 4.1's results. 4.3 supplies the calibrated judge used for non-code scores. 4.4 reuses the runner for `--smoke` and adds repeat aggregation. 4.5 reads the stored results of 4.1–4.4.
- **Later epics:** Story 7.2 creates the held-out Program and frozen prompts, which unblocks held-out runs. The Follow-up eval case comes in Story 6.3. Smoke eval in CI and Standing Rule cases arrive in Phase 2.
