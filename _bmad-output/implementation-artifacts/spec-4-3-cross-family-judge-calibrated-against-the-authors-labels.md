---
title: "Story 4.3: Cross-family judge calibrated against the author's labels"
type: 'feature'
created: '2026-12-04'
status: 'done'
baseline_revision: 'c65df20617b94959fd42d49ff140315f69539d24'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: ['oversized']
deferred:
  - summary: >-
      Calibration examples are only real output, so few may be poor; kappa can then be low or not measurable whatever the judge's quality.
    evidence: |-
      choose_examples spreads over stored output and adds no known-bad texts. Labelled, openly seeded negatives (for example a Claim paired with another Claim's evidence) would fix it, but that is the owner's decision. The limit is stated in the guide and the report.
    location: >-
      evals/judge/examples.py choose_examples
    severity: medium
  - summary: >-
      The held-out columns of the judge table have no test, and SteerCo Pack drafts are not filtered by seed when collected.
    evidence: |-
      No held-out Program exists until Story 7.2; the test and the filter belong there.
    location: >-
      evals/report_judge.py, evals/judge/collecting.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** Eval scores that need judgment (does the source support a non-numeric Claim, is a Risk well described, is the tone right) do not exist, and a Claude model should not grade Claude output (FR-51). The eval report says "not run yet".

**Approach:** An eval-only judge port with a Mistral adapter, draft rubrics, a command that collects real agent output from stored evals as examples, a labelling command for the author, and calibration in code (quadratic-weighted Cohen's kappa) that decides whether a judge threshold may be used. Everything is delivered up to the point where a person labels or an API key is needed.

## Boundaries & Constraints

**Always:**
- Product code cannot import the judge (enforced by import-linter). The key comes only from `MISTRAL_API_KEY`, read in `delivery_copilot.bootstrap` (AD-11).
- Every number is computed by code (G-8) with exact arithmetic; rounding only for display. A value is never displayed on the passing side of a threshold it fails.
- Scores are structured: an integer 1-5 and a reason, validated at the boundary. Every call (also a failed one) is a redacted trace event with tokens and cost.
- All text under judgment and its evidence is marked as untrusted data in the prompt (FR-46) and stripped of control characters when printed.
- A threshold is applied only where kappa >= 0.6 and there are >= 15 labelled examples; otherwise the score is reported without pass or fail, with the reason.
- The labelling command never reads or shows a judge score. Labels are written only from what a person types.
- Work is saved after every label and every judge score; a stopped command resumes where it stopped.
- Rubrics are marked "Draft for owner review".
- Tests use fakes only: no network, no model call, no API key.

**Never:**
- No invented model output presented as an example; no label written or guessed for the author.
- No model call or key use while building. No push, merge, or edit of `sprint-status.yaml` or `wave-plan.md`.
- No judge scoring of anything code can score. No change to `cli/main.py` or `bootstrap/weekly_run.py`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|---|---|---|---|
| Collect | stored paid eval with judge items | up to 16 examples per rubric saved, counts printed per rubric | existing examples and their labels are kept |
| Collect, nothing stored | no eval with judge items | says so and prints the exact `copilot eval` command with its measured cost | exit 1, nothing written |
| Label | one unlabelled example | the rubric, then evidence, text, prompt 1-5, for every example | any other answer asks again |
| Label, stop and resume | `q`, Ctrl-C or Ctrl-D, then run again | earlier labels kept; continues with the next unlabelled one | exit 0 |
| Calibrate | labels, key set | judge scores labelled examples without a score, prints kappa and n per rubric | — |
| Rate limited | HTTP 429 with or without `Retry-After` | waits, retries; after the retry limit saves and says how to resume | exit 0, "paused" |
| No API credit | HTTP 402 | one line: free mode has no API usage, add prepaid credit | exit 1, not retried |
| Bad reply | not JSON, score 6, blank reason | asked once more, then recorded as not scored | the run continues |
| Kappa | all labels and scores identical (no variation) | "not measurable"; no threshold | — |
| Too few labels | 14 examples, kappa 0.9 | score reported without pass or fail | — |
| Rubric text changed after labelling | stored rubric version differs | old labels and scores do not count; said in the output | — |
| Report, judge never run | no labels, no scores | reads "not run yet" and names the guide | — |

</intent-contract>

## Code Map

Existing (read before coding):
- `evals/outputs.py` `capture_run(started, key_week) -> RunOutputs` -- captured per eval run, stored in `result.json`. Add one field here.
- `evals/settings.py` + `evals/eval_config.toml` -- settings pattern; add `JudgeSettings` and `[judge]`.
- `evals/report.py` `judge()` section, `build_report`, `evals/report_context.py` `ReportContext`/`quoted_eval`, `evals/report_command.py`, `evals/report_text.py` `JUDGE_*`, `LIMITATIONS`; `evals/report_format.py` `Source`, `escape`, `table`.
- `src/delivery_copilot/domain/claims.py` `analyst_claims`; `domain/numeric_tokens.py` `numeric_tokens`; `domain/number_checks.py` `FACT_TOKEN`, `split_fact_tokens`, `without_quotes`; `domain/facts.py` `resolve_fact`; `StartedRun.computed.registry`; `domain/untrusted_text.py` `mark_untrusted`/`unmark`.
- `delivery_contracts/raid.py` `RiskAnalystOutput.raid_entries` (`RaidType.RISK`).
- `src/delivery_copilot/bootstrap/tracing.py` `build_tracer(run_id, env)`, `build_redactor`, `install_log_redaction`; `bootstrap/eval_run.py:143` `_trace_url`; `bootstrap/weekly_run.py` `configure_logging`.
- `domain/tracing.py` `TraceEvent`, `TraceKind.AGENT_CALL`, `Usage` -- cost is summed from `agent_call` events.
- `domain/pack_versions.py` `PackVersion` (stored as `<run folder>/review/pack/steerco-pack-v<n>.json`); `delivery_contracts/steerco_pack.py`.
- `tests/test_import_contracts.py` -- each import-linter contract has a planted violation; the count must match. `tests/conftest.py` fails tests that read secrets or open connections; `tests/evals/test_outputs.py` has a hand-built `StartedRun`.

Facts established (do not re-derive):
- Mistral API (official docs, read 2026-12-04): `POST https://api.mistral.ai/v1/chat/completions`, `Authorization: Bearer <key>`. Body: `model`, `messages`, `temperature`, `random_seed`, `max_tokens`, `response_format: {"type": "json_schema", "json_schema": {"name", "strict": true, "schema": {...}}}`. The wire key is `schema` (SDK alias of `schema_definition`); `additionalProperties: false`. Reply: `choices[0].message.content` (JSON string), `choices[0].finish_reason`, `usage.prompt_tokens`, `usage.completion_tokens`, `model`.
- Model: `mistral-large-4-0` ($0.70 in, $2.10 out per million tokens). `mistral-small-4-0-26-03` ($0.15, $0.60) is the cheaper option. `mistral-medium-*` is deprecated.
- **There is no free API tier any more**: free-mode keys get HTTP 402 (code 2314) until prepaid credit is added. The docs give no rate-limit numbers, no minimum top-up and no 429 text; the official SDK honours `Retry-After` (seconds or HTTP date) and `retry-after-ms`.
- Source pages: docs.mistral.ai/admin/billing-usage/usage-limits, docs.mistral.ai/models/mistral-large-4-0, docs.mistral.ai/inference/conversations/structured-output/custom, help.mistral.ai article 455207 (training opt-out: admin.mistral.ai, Privacy).
- The standard library is enough (`http.client.HTTPSConnection`; system CA certificates load): no new dependency.
- The only measured Weekly Run cost USD 0.1743 (week 5, spec 3-8); no paid eval is stored and run folders keep no structured analyst output, so examples need one new paid eval. Its measured estimate: 10 weeks x $0.17 = about $1.75, plus one Follow-up of unmeasured cost; cap $20.

## Tasks & Acceptance

**Execution (test first, small Conventional Commits with hooks on):**
- `evals/judge/` -- new package; every module under 400 lines:
  - `port.py` -- `JudgeScore` (`reason`, `score` strict int 1-5), `JudgeRequest`, `JudgeReply` (score, model, usage), `JudgePort` protocol, errors: rate limited (resumable), account (401/402), invalid reply, call failed.
  - `mistral.py` -- the adapter over a small injectable HTTP transport. Minimum pause between calls; on 429, 5xx, timeout or connection error waits `Retry-After`/`retry-after-ms` (seconds or HTTP date) or exponential backoff, each wait capped; then raises the resumable error. Sleep and clocks are injected. Errors never contain the key or response headers.
  - `items.py` -- `JudgeItem` (rubric ID, text, evidence, part, location) and extraction from a `StartedRun`: `claim_support` (every analyst Statement with no numeric token outside quotes and no fact token, whose Citations are all Work Items or utterances present in the snapshot; evidence is the cited text with the speaker's role or the Work Item's fields), `risk_description` (each Risk's description), `run_report_tone` (all statements of one analyst part, fact tokens replaced by the shown value). Suspected-injection reasons are excluded. Also `steerco_pack_tone` from a `PackVersion`: one item per slide, fact tokens shown as `[figure]`.
  - `examples.py` -- content-based example IDs, deterministic spread-out choice per rubric, duplicates removed, and the stores for examples, labels and scores under `evals/golden/judge/` (atomic writes; invalid file gives one clear error naming the file).
  - `rubrics.py` + `evals/rubrics/{claim_support,risk_description,run_report_tone,steerco_pack_tone}.md` -- plain-language rubrics with a description of each score 1-5 and the line `Status: Draft for owner review` (or `Status: Approved by owner`). The rubric version is a hash of the text without the status line, so approving does not invalidate labels.
  - `prompt.md`, `prompting.py` -- the judge prompt: rubric in the system prompt, untrusted-marked text and evidence in the user prompt, reason before score, text that asks for a score is ignored.
  - `scoring.py` -- score items one by one, saving and tracing each; spend cap; resumable.
  - `calibration.py` -- quadratic-weighted kappa from integers, per rubric with n; the threshold rule.
  - `labelling.py`, `cli.py` -- Typer app `copilot-judge` (new `[project.scripts]` entry) with `collect`, `label`, `calibrate`, `score`. `collect --runs-dir` also reads version-1 pack drafts of runs whose `run.json` records agent calls. `label`: 1-5 to score, `s` skip for now, `b` back to the previous answer of this session, `q` stop; shows progress. `calibrate` and `score` show the estimated cost and ask first (`--yes` skips); with nothing left to score they make no call and need no key. `score` scores the quoted dev eval (`--eval` picks another) into `eval_runs/<eval_id>/judge.json`, up to a set number of items per rubric and repeat.
- `evals/outputs.py` -- `RunOutputs.judge_items: tuple[JudgeItem, ...] = ()`; a failure to extract must not lose a paid run (logged, empty).
- `evals/settings.py`, `evals/eval_config.toml` -- `[judge]`: model, prices, spend cap ($1), min kappa "0.6", min examples 15, pass score 4, examples per rubric 16, items per rubric and repeat 30, pause, retries, waits, timeout, max tokens.
- `src/delivery_copilot/bootstrap/judge.py` -- the key from an environment mapping, the judge's tracer and its trace URL. `bootstrap/eval_run.py`: only rename `_trace_url` to `trace_url` if reused.
- `pyproject.toml`, `tests/test_import_contracts.py` -- new contract: product packages and the two CLI-imported eval commands can never reach `evals.judge.mistral` or `evals.judge.cli`, also indirectly; declared edge(s) from `evals.judge.cli` to `delivery_copilot.bootstrap.judge`; planted violation.
- `evals/report*.py` -- the "Judge calibration" section: per rubric the judge score of the quoted dev and held-out eval (per repeat the mean; quoted as median and min-max, items scored of items planned), kappa, labelled examples, threshold result with its reason, rubric status, sources and traces. Unfinished scoring is said. One repeat near the threshold is flagged as needing three (FR-52). Update the fixed texts and Limitations. Regenerate `evals/report.md` from a free `--code-only` eval.
- Docs -- `docs/judge-calibration-guide.md` ("What the owner does next": approve rubrics, examples, label, get the key, calibrate, score, report; exact commands, time and cost; no coding knowledge assumed); ADR 0004 status and Consequences (built, not yet calibrated; no free API tier; correct the decision text) and `docs/adr/README.md`; `docs/operating-model.md` and README status lines, minimal; a row in `docs/build-log.md`.

**Acceptance Criteria:**
- Given a fake transport, when the judge scores an item, then a validated score with a reason is stored and one redacted trace event holds model, tokens and cost.
- Given hand-checked label pairs, when kappa is computed, then it equals the value worked out by hand in the test's comment (perfect, chance-level, opposite and mixed cases).
- Given the owner has never coded, when they follow the guide top to bottom, then every command in it exists and works as printed (checked with `--help` and fakes).
- Given no judge data, when `copilot eval-report` runs, then the report says the judge has not run and every other section is unchanged.

## Spec Change Log

- 2026-12-04: the matrix said the rubric is shown once per group; the story's task says with each example. The row was corrected to the task (found by the intent audit).

## Review Triage Log

### 2026-12-04 — Review pass
- verdicts: 47 findings — high 2, medium 26, low 14, false 5, maybe-false 0
- findings:
  - `[medium]` `[patch]` Rubric shown only with the first example of its group (intent audit) — now shown with every example
  - `[medium]` `[patch]` Pass or fail possible on a draft rubric (intent audit) — blocked until approved
  - `[false]` `[reject]` Scoring pauses instead of finishing unattended — the adapter waits and retries first; pausing with everything saved is the matrix behaviour and fails no eval
  - `[false]` `[reject]` `collect` does not read ordinary run folders — they keep no structured analyst output, so there is nothing to collect honestly
  - `[false]` `[reject]` The new import rule names the adapter and the command only — the older rule already bars every product module from `evals` except the two declared edges
  - `[false]` `[reject]` `copilot eval` does not call the judge — a separate step over a stored eval meets the story and cannot fail the eval
  - `[false]` `[reject]` No examples exist yet — the task allows this when a paid run is needed; the command is written down
  - `[high]` `[patch]` Approving a rubric breaks the test suite (blind) — tests use fixture rubrics; checked by approving and rewording all four
  - `[medium]` `[patch]` One refused text blocks scoring for good (blind) — recorded as not scored; three in a row stop the command
  - `[low]` `[patch]` Second ask repeats an identical request (blind) — a reminder is added
  - `[medium]` `[patch]` Pass or fail ignores rubric approval (blind) — as above
  - `[medium]` `[patch]` `judge_version` misses the message layout (blind) — covered
  - `[medium]` `[patch]` `collect` ignores pack drafts without an eval (blind) — sources combined first
  - `[medium]` `[patch]` The last label cannot be corrected (blind) — Enter finishes, `b` corrects
  - `[medium]` `[patch]` A bad rubric or judge file stops the whole report (blind) — only the judge section says so
  - `[low]` `[reject]` Timed-out attempts are not counted to the cap (blind) — under a cent each against a $1 cap; the fix adds a counter through port and adapter
  - `[low]` `[patch]` "At most" is not an upper bound (blind) — "about"
  - `[medium]` `[patch]` A verdict can rest on one scored item (blind) — needs 90% of planned items
  - `[medium]` `[defer]` Calibration examples may hold no poor texts (blind) — owner decision; limit stated in guide and report
  - `[medium]` `[patch]` Kappa treated as exact on 15 examples (blind) — limitation stated
  - `[low]` `[patch]` Wrong message for `--eval` without judge items (blind) — names that eval
  - `[medium]` `[patch]` Verdict on few scored items (edge) — as above
  - `[medium]` `[patch]` Permanently refused item (edge) — as above
  - `[low]` `[reject]` Lost attempts not counted (edge) — as above
  - `[low]` `[reject]` One call's estimate above `max_usd` never progresses (edge) — needs a cap below one cent
  - `[medium]` `[patch]` Draft rubric verdict (edge) — as above
  - `[medium]` `[patch]` `collect` and pack drafts (edge) — as above
  - `[low]` `[patch]` `--eval` message (edge) — as above
  - `[low]` `[patch]` Next step printed after unfinished scoring (edge) — only when complete; a pause keeps exit code 0 by design
  - `[low]` `[patch]` Estimate wording (edge) — as above
  - `[medium]` `[patch]` Last label (edge) — as above
  - `[low]` `[reject]` Two label sessions at once overwrite each other (edge) — one person labels; a lock adds state
  - `[low]` `[reject]` A `Retry-After` above the wait cap is retried early (edge) — costs minutes, loses nothing
  - `[medium]` `[patch]` A 422 reason is not shown (edge) — `detail` is read too
  - `[low]` `[patch]` OverflowError on an odd retry date (edge) — falls back
  - `[low]` `[defer]` Held-out pack drafts are not filtered (edge) — no held-out Program until Story 7.2
  - `[medium]` `[patch]` One invalid `judge.json` stops the report (edge) — as above
  - `[low]` `[patch]` Rubric title not escaped (edge) — escaped
  - `[medium]` `[patch]` Old judge versions untested (verification) — tests added
  - `[medium]` `[patch]` Spend cap without usage untested (verification) — test added
  - `[medium]` `[patch]` CLI at the spend cap untested (verification) — test added
  - `[medium]` `[patch]` `score --eval` untested (verification) — test added
  - `[medium]` `[patch]` `collect` with pack drafts untested (verification) — test added
  - `[medium]` `[patch]` HTTPS transport untested (verification) — test added
  - `[medium]` `[patch]` Trace link untested (verification) — test added
  - `[medium]` `[defer]` Held-out judge columns untested (verification) — with Story 7.2
  - `[high]` `[patch]` Tests depend on committed rubric wording (verification) — as above

## Design Notes

- The judge has its own entry point because `copilot` is product code and must not reach the judge. `evals.judge.cli` is the eval-only composition root.
- Kappa for paired scores a, b of n examples: `1 - n * sum((a_i - b_i)^2) / sum_i sum_j (a_i - b_j)^2`; undefined when the denominator is 0.
- 16 examples x 3 rubrics = 48, inside the story's 30-50. Pack tone is added only when real pack drafts exist (none do until the pack is drafted in a run).
- Scoring only labelled examples during calibration keeps labels blind: an example has no judge score before its label.

## Verification

**Commands:** (`export PATH=$HOME/.local/bin:$PATH`)
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: pass, coverage thresholds hold
- `uv run pytest -m slow --no-cov` -- expected: pass
- search of the committed tree for the home folder path -- expected: empty (never write that path in a file)

## Auto Run Result

Status: done

- **Summary:** the eval judge is built up to the point where a person labels examples or an API key is needed. No model was called, no key used, no example or label invented.
- **Files:** `evals/judge/` (port, Mistral adapter, items, examples, labelling, scoring, calibration, `copilot-judge`), `evals/rubrics/` (four drafts), `evals/report_judge.py`, `src/delivery_copilot/bootstrap/judge.py` (key and tracer), settings, import rule, `docs/judge-calibration-guide.md`, ADR 0004.
- **Review:** 47 findings. Patched rows: 2 high, 24 medium and 8 low (several name the same defect); 3 deferred rows in two entries; 10 rejected, each with its reason in the triage log.
- **Follow-up review recommended:** yes. The unverified risk is the first real call: request format and model name follow the official documentation, but the live API has never been called.
- **Verification:** ruff, mypy, import-linter (12 contracts) clean; pytest 4640 passed, also with `GITHUB_ACTIONS=true`; slow tests 2 passed; coverage 99.46%, domain 99.9%.
- **Residual risks:** kappa on about 16 examples per rubric is uncertain, and real output may hold few poor texts. SteerCo Pack tone has no examples until a run drafts a pack.
