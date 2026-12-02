---
title: 'Story 6.3: Follow-up eval case'
type: 'feature'
created: '2026-12-02'
status: 'done'
baseline_revision: '6533a63822106ed0cad020e00eafe43c326f0c0a'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: []
deferred:
  - summary: >-
      The Follow-up is asked whenever the week runs left the full-eval cap unreached, so its paid call can take total spend past the cap.
    evidence: |-
      _followup_case checks only execution.cap_reached; the Follow-up has its own per-run spend cap from the Program config but no projected check against the remaining full-eval budget. Its cost is now shown in the Spend total, so an overshoot is visible, not prevented.
    location: >-
      evals/command.py (_followup_case)
    severity: medium
---

<intent-contract>

## Intent

**Problem:** `copilot eval` scores the Weekly Runs only; nothing checks that the Follow-up Run (Story 6.2) answers the UJ-1 question correctly (catalogue eval 11), so the mechanism is shown to run, not to work.

**Approach:** After the eval's week runs, ask the answer key's Follow-up question once, on repeat 1's last run, through the product's `ask_weekly`. Code compares the SKU IDs named in the gated answer with `follow_up.pareto_sku_ids`, reports pass or fail plus whether every Claim was cited and verified, and puts the case, with its trace link or "no trace", in the console report and `result.json`.

## Boundaries & Constraints

**Always:** expected SKUs come only from the answer key; set comparison (order ignored), extracted by code with the pattern `SKU-<digits>` from every Claim of the gated answer; "every Claim cited" = the answer has Claims, each has at least one Citation and none was left unverified by the gate; one Follow-up per eval (not per repeat); its cost shown in the case; the confirmation before a paid eval mentions the Follow-up; tests use fake LLMPorts only.

**Never:** a fail on a `--code-only` run (it reads "not assessed (code-only run)"); an LLM judging the SKU set; `evals` importing adapters or bootstrap; editing `sprint-status.yaml`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Pass | answer names exactly the 8 key SKUs, all Claims verified | `pass`; every Claim cited: yes (n of n) | none |
| Wrong set | answer misses SKU-63907, adds SKU-00001 | `fail`; missing and extra SKUs listed | none |
| Unverified Claim | right set, one Claim unverified | `pass` for the set; every Claim cited: no (n-1 of n) | none |
| No answer | Follow-up status not completed | `fail`, "no answer" with the status text; cited: no | none |
| Code-only | `--code-only` | `not assessed (code-only run)`; asker never called | none |
| Cap reached / no runs | shortfall left repeat 1 without runs, or spend cap reached | `not run` with the reason; asker not called | none |
| Ask raises | `CopilotError` from the asker | `fail` with the error text; eval still writes `result.json` | caught in the case |
| Trace | Langfuse sink | its trace URL; in-memory sink: "no trace" | none |

</intent-contract>

## Code Map

- `evals/command.py` -- `_run` (after `execute_eval`, before `EvalResult`), `_confirmed`/`_estimate_text` (cost text), `_report` (console), `EvalCollaborators` (add optional `followup_asker`).
- `evals/result.py` -- `EvalResult`: add `followup: FollowupCase | None = None` (old results stay readable).
- `evals/risk_scoring.py:38` -- `NOT_ASSESSED_TEXT` to reuse.
- `evals/runner.py` -- `scope_folder`, `EvalExecution.runs/shortfall/cap_reached`.
- `src/delivery_contracts/answer_key.py:336` -- `FollowUpAnswer(question, pareto_sku_ids)`; `AnswerKey.follow_up`.
- `src/delivery_copilot/domain/followup.py` -- `FollowupRecord` (status, status_text, answer, unverified, agent_budget, followup_id).
- `src/delivery_copilot/bootstrap/followup.py` -- `ask_weekly(..., tracer_factory, llm_factory, source_factory, clock)` returns `AnsweredFollowup.followup`.
- `src/delivery_copilot/adapters/trace_langfuse.py:185` -- `LangfuseTraceSink.trace_url()`; `RunTracer.sink` in `adapters/trace_run.py`.
- `src/delivery_copilot/bootstrap/eval_run.py` -- home of `EvalWeekRunner`; add the asker beside it.
- `src/delivery_copilot/cli/main.py:84` -- `evaluate` wires collaborators.
- `scripts/demo_fake_followup.py` -- `FakeOrchestrator` (calls the real SKU ranking tool) for the dev-seed test.
- `tests/evals/test_command.py`, `tests/evals/test_eval_dev_seed.py` -- fakes and in-process MCP source to reuse.

## Tasks & Acceptance

**Execution:**
- `evals/followup_scoring.py` -- new: `FollowupOutcome` (pass, fail, not assessed, not run), `FollowupCase` model, `score_followup(record, expected, trace_link, cost)`, `followup_lines(case)`; pure code.
- `evals/command.py` -- `FollowupAsker` protocol `ask(*, program_id, run_id, runs_dir, question) -> tuple[FollowupRecord, str | None]`; run the case once; add it to the report, `result.json` and the cost text.
- `evals/result.py` -- `followup` field.
- `src/delivery_copilot/bootstrap/eval_run.py` -- `EvalFollowupAsker` dataclass calling `ask_weekly`, capturing the tracer to read the Langfuse trace URL.
- `src/delivery_copilot/cli/main.py` -- wire `EvalFollowupAsker(env=env, clock=clock)`.
- `tests/evals/test_followup_scoring.py`, `tests/evals/test_command.py`, `tests/evals/test_eval_followup_dev_seed.py`, `tests/delivery_copilot/bootstrap/test_bootstrap_eval_run.py` -- matrix rows, command wiring, and one dev-seed eval with the fake orchestrator.

**Acceptance Criteria:**
- Given the dev seed and a fake orchestrator calling the real SKU ranking tool, when `copilot eval` runs week 10 without `--code-only`, then the console and `result.json` show the Follow-up case as pass, every Claim cited, and "no trace".
- Given `--code-only`, when the eval runs, then the Follow-up case line reads "not assessed (code-only run)" and no Follow-up is asked.

## Spec Change Log

## Review Triage Log

### 2026-12-02 — Review pass
- verdicts: 32 findings — high 0, medium 7, low 15, false 10, maybe-false 0
- findings:
  - `[medium]` `[patch]` (verification-gap) Repeat-1 run selection not pinned: fake run IDs equal across repeats — fake runner IDs now differ per repeat; test asserts the asked run is repeat 1's last and differs from repeat 2's.
  - `[low]` `[reject]` (verification-gap other) Follow-up cost outside spend accounting — same root as the edge-case spend rows below; patched there.
  - `[low]` `[reject]` (verification-gap other) result.json code_only true after a Follow-up call — the field's documented meaning is "no agent steps ran", still true; the case's own outcome shows the call.
  - `[medium]` `[patch]` (blind 1) Follow-up cost left out of Spend total and cap — Spend line now adds the Follow-up's cost ("week runs $A, Follow-up $B"); cap overshoot deferred.
  - `[low]` `[reject]` (blind 2) No cost figure for the Follow-up in the confirmation — the text says it is not in the estimate; a measured estimate adds machinery for a single call.
  - `[low]` `[reject]` (blind 3) code_only true after a model call — as above.
  - `[medium]` `[patch]` (blind 4) Only CopilotError caught, result.json lost on other errors — now catches Exception with a type-only log; test with RuntimeError.
  - `[false]` `[reject]` (blind 5) Scorer hard-codes the gate's location format — the product's own renderers (domain/followup.py:230, followup_report.py:179) key unverified reasons on the same exact `claims[i]`.
  - `[low]` `[patch]` (blind 6) Loose SKU regex — now `(?<![\w-])SKU-\d+(?![\w-])`; test for XSKU-/SKU-…-B/SKU-…x. Lowercase and negated mentions rejected: SKU IDs are written as in the data; a negated mention is still a named SKU (spec rule).
  - `[false]` `[reject]` (blind 7) Untested zero-Claim and no-Citation answers — FollowupAnswer requires at least one Claim and a Citation on every Claim (contracts/followup.py), so neither can reach the scorer.
  - `[false]` `[reject]` (blind 8) Key SKUs copied into tests — expected values are written by hand from the answer key by rule (guidelines §5); the dev-seed test reads the real key.
  - `[low]` `[reject]` (blind 9) Failed case shows Cost unknown — honest: the cost of a raised Follow-up is not known; zero would be a guess.
  - `[false]` `[reject]` (blind 10) Exit code ignores a Follow-up fail — consistent with every other case: the eval's exit code reports whether it ran, scores never change it.
  - `[low]` `[reject]` (blind 11) Tests depend on the demo script's FakeOrchestrator — established Story 6.2 pattern; a duplicate fake would drift.
  - `[low]` `[reject]` (blind 12) Small test fragilities (trace ID slice, NOT_ASSESSED value, sort order) — cosmetic; NOT_ASSESSED reuses the shared text on purpose so all cases read the same.
  - `[low]` `[reject]` (intent 1) Eval report = Story 4.5 report.md — 4.5 is backlog; the case is stored in result.json, which 4.5 reads.
  - `[low]` `[reject]` (intent 2) Trace link checked only through fakes — no API key by rule; the URL path is tested with a fake Langfuse client.
  - `[false]` `[reject]` (intent 3) `not run` is a fourth state — intended: a capped or unwired eval must not report a fail it never tested.
  - `[false]` `[reject]` (intent 4) "Cited" also requires verified — spec choice; the line shows n of m so the reader sees it.
  - `[false]` `[reject]` (intent 5) Integration tests beyond "hand-built outputs" — the fake LLMPort drives the real pipeline, no model call; scoring is tested with hand-built records.
  - `[false]` `[reject]` (intent 6) Case tied to the eval's week range — the Pareto set is the same every week (Story 6.1 test on seed 42).
  - `[medium]` `[patch]` (edge 1) Non-CopilotError crashes the eval — same root as blind 4.
  - `[medium]` `[defer]` (edge 2) Follow-up can push spend past the full-eval cap — deferred (frontmatter).
  - `[medium]` `[patch]` (edge 3) Follow-up cost missing from Spend; unknown cost not fail-closed — same root as blind 1; unknown Follow-up cost now prints the unknown-cost line and exits 1.
  - `[medium]` `[patch]` (edge 4) Exit 0 with unknown Follow-up cost — same root as edge 3.
  - `[false]` `[reject]` (edge 5) Cap reached in repeat 2 leaves the case not run — intended fail-closed: no further paid call once the cap is reached.
  - `[low]` `[reject]` (edge 6) Failed case loses cost and trace link — the error text is shown; carrying partial cost through an exception adds a new error type.
  - `[low]` `[reject]` (edge 7) Cost unknown when the error precedes any call — as blind 9.
  - `[low]` `[patch]` (edge 8) SKU matched inside longer tokens — same root as blind 6.
  - `[low]` `[reject]` (edge claim 1) "no trace" shown for a failed Follow-up — as edge 6.
  - `[low]` `[patch]` (edge claim 2) Spend line does not cover the Follow-up — same root as blind 1.
  - `[false]` `[reject]` (verification-gap test gap: repeat-1 without runs and cap not reached) — a shortfall always sets cap_reached (runner.py execute_eval), so that state cannot occur.

## Design Notes

The case runs on repeat 1's last run because the generator's Pareto set is the same in every week (Story 6.1 test). Console example:

```
Follow-up case (UJ-1): pass
  Question: Which 20% of SKUs block 80% of UAT scenarios?
  Run 10-...; SKUs 8 of 8 match the answer key; every Claim cited: yes (2 of 2)
  Cost $0.16; trace: no trace
```

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` and `uv run pytest -m slow --no-cov` -- pass
- `uv run copilot eval --seed dev --weeks 1-10 --code-only` -- Follow-up case "not assessed (code-only run)"

## Auto Run Result

Status: done

**Summary:** `copilot eval` now asks the answer key's Follow-up question once, on repeat 1's last run, through the product's `ask_weekly`. Code compares the SKU IDs named in the gated answer with `follow_up.pareto_sku_ids` (pass/fail, missing and extra SKUs), reports whether every Claim was cited and verified (n of m), and shows the cost and the trace link or "no trace" in the console and `result.json`. `--code-only` reads "not assessed (code-only run)".

**Files:**
- `evals/followup_scoring.py` -- new: Follow-up case model, scorer, console lines.
- `evals/command.py` -- asks and scores the case; Spend line includes its cost; unknown cost exits 1; confirmation mentions it.
- `evals/result.py` -- `followup` field (old results still load).
- `src/delivery_copilot/bootstrap/eval_run.py` -- `EvalFollowupAsker` (wraps `ask_weekly`, reads the Langfuse trace URL).
- `src/delivery_copilot/cli/main.py` -- wires the asker.
- Tests: `tests/evals/test_followup_scoring.py`, `tests/evals/test_eval_followup_dev_seed.py` (new); `tests/evals/test_command.py`, `tests/evals/test_eval_dev_seed.py`, `tests/delivery_copilot/bootstrap/test_bootstrap_eval_run.py`, `tests/delivery_copilot/cli/test_main.py` (extended).

**Review:** 32 findings. Patched 4 roots (medium 3: non-CopilotError crash, Follow-up cost in Spend and fail-closed, repeat-1 run pinning test; low 1: SKU pattern). Deferred 1 (cap overshoot). Rejected the rest with reasons in the triage log.

**Follow-up review recommended:** false (no high patched; medium patches are small and tested).

**Verification:** ruff format/check, mypy, lint-imports clean; pytest 3797 passed (99.44%), same with GITHUB_ACTIONS=true; slow 2 passed; `uv run copilot eval --seed dev --weeks 1-10 --code-only` prints "Follow-up case (UJ-1): not assessed (code-only run)".

**Residual risks:** not run against a real model or live Langfuse; the Follow-up's paid call is not checked against the remaining full-eval budget (deferred).
