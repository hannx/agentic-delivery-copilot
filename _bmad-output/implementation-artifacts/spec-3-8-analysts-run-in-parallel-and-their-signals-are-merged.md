---
title: 'Story 3.8: Analysts run in parallel and their Signals are merged'
type: 'feature'
created: '2026-12-01'
status: 'done'
baseline_revision: '0dad05296a131df2bb2d53be82f4c27249362962'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: [oversized]
deferred:
  - summary: >-
      RAG proposals naming a Workstream or Milestone that is not configured or loaded are shown as proposed.
    evidence: |-
      Carried from Story 3.5's deferral (RAG subjects not checked against the inputs). Duplicates cannot occur (RiskAnalystOutput allows one RAG Status per subject). Checking subject and Citation existence is the verification gate's job (Story 3.9).
    location: >-
      src/delivery_copilot/domain/rag_gate.py
    severity: medium
  - summary: >-
      Work Item and utterance Citations of the Finance and Scope Analysts are still not checked against the run's records.
    evidence: |-
      Kept from Stories 3.6 and 3.7. The merge links Signals on anchors only; Citation existence is one check of the verification gate (Story 3.9, AD-7: each check lives once), so the merge is not the natural place for it.
    location: >-
      src/delivery_copilot/domain/run_signals.py
    severity: medium
  - summary: >-
      A failed analyst call, or a step whose build crashed, writes no Error Log entry; it shows only as a status and a data-gap notice.
    evidence: |-
      Kept from Story 3.5 (low). The fixed AD-17 error-type enum has no type for it and this story adds none; a new type needs an architecture decision.
    location: >-
      src/delivery_copilot/application/agent_steps.py
    severity: low
  - summary: >-
      The query session reaching the real SDK's in-process tool task is still unproven.
    evidence: |-
      Kept from Story 3.6 (medium, unverified). Builds and calls now run inside bind_query_session and a fake-model test proves a build sees it; the owner's first real run settles it: if the Finance Analyst section quotes "no Weekly Run is open for questions", the ContextVar did not reach the SDK's tool task.
    location: >-
      src/delivery_copilot/application/agent_steps.py
    severity: medium (unverified)
---

<intent-contract>

## Intent

**Problem:** The Risk, Finance and Scope Analysts (Stories 3.5-3.7) each work, but the default `copilot run` makes no model call, the analysts' Signals are numbered at render time (CR Candidate and Finance/Risk IDs can collide), they are never stored or linked with code Signals or across weeks, a missing data source can still leave a Green RAG Status, and the DM's `--request` never reaches an analyst.

**Approach:** Make the Weekly Run's fixed pipeline load and mark, compute facts and code Signals, run the three analysts as parallel independent calls, then merge and link in code: code turns each analyst output into Signals, merges cross-source duplicates with the one link function, continues all Signals across weeks (Story 2.9), and assigns every `signal_id` once (Risk ID and CR Candidate ID are their Signal's ID). Code sets "Cannot assess" on any RAG Status whose data is missing, passes the DM request to every analyst as a delimited instruction, and records run duration.

## Boundaries & Constraints

**Always:**
- Pipeline order is fixed in code (`start_weekly_run`); analysts only see code Signals and facts computed before them; merge happens after every analyst call ended.
- Analyst steps run concurrently; results are kept in step order, never completion order. Each call's budget is the run's remaining cap split evenly over the steps launched. A failed, timed-out, over-cap or crashing step becomes a status; the other steps' Signals are kept.
- Merge: sources in fixed order code, risk, finance, scope. A Signal from a later source merges into the best-linking earlier merged Signal (`signals_link`; identical anchors, then most shared specific anchors, then earliest) that does not already hold that source; within one source nothing merges. The lead keeps its text; anchors and Citations are unions (lead first); level is the highest of the members.
- `signal_id`s come only from `continue_signals` over the merged list; every section and the eval read those IDs. Code Signals keep their ordinals ahead of analyst Signals.
- Analyst output whose checks failed (Finance) adds no Signal to the merge.
- RAG gate: a Workstream RAG depends on datasets `work_items`, `workstream_budgets`, `planned_value`, `rate_card` and compute steps `finance`, `evm`; a Milestone RAG on `milestones`, `dependencies`, `work_items` and compute step `raid`. If any is missing (a source gap) or not computed, the status shown is "Cannot assess" naming the gap, whatever was proposed. If the Risk Analyst did not complete, every configured Workstream and loaded Milestone is "Cannot assess" naming that. Quarantine alone does not trigger it.
- The DM request is appended to each analyst's user prompt in `<dm-request>` markers (marker look-alikes neutralised), outside any `<untrusted-data>` block, and a prompt rule file explaining it is appended to the system prompt; with no request, requests are byte-identical to today's.
- Tests use the fake LLM only; a session-wide test guard fails any test whose `ClaudeSdkLLM` would call the real SDK `query`.

**Never:**
- No number from a model; no change to Signal levels or Risk scoring rules; no Error Log type added.
- No verification gate (Story 3.9) and no Citation-existence checks.
- Do not edit `sprint-status.yaml`; no real model call; no API key read.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| All complete | three canned outputs, Risk on DEP-01 | Risk merged into the code DEP-01 Signal; Risk ID = that Signal ID; no ID used twice | — |
| Same-source pair | two Risks both on INT-819 | two Signals, two Risk IDs | — |
| Finance fails | fake raises `LLMCallError` for finance | risk and scope Signals stored; missing-analysis notice names Finance | status `failed` |
| Timeout | fake raises `LLMTimeoutError` | status `timed_out`, text "Stopped: the call timed out" | — |
| Build crashes | step build raises | that part `failed`; others run | logged by type only |
| Source off | `--disable-source get_finance`, RAG proposals WS + MS | WS rows "Cannot assess" naming the gap; MS row as proposed | — |
| Risk failed | risk step fails | each Workstream and loaded Milestone "Cannot assess" | — |
| Request | `request="Focus on cutover"` | every analyst's user prompt ends with the marked request; Signals whose statement has `answers_request` are listed as responding | blank request refused (exists) |
| Ongoing | week N+1 Risk links week N's final Risk Signal | same ID, `ongoing` | — |

</intent-contract>

## Code Map

- `src/delivery_copilot/application/agent_steps.py` -- `run_agent_steps` (sequential now); `_call`, `_check`, spend via `check_spend`; `bind_query_session` ContextVar must wrap the task group.
- `src/delivery_copilot/application/weekly_run.py:start_weekly_run` -- pipeline; today `continue_signals` runs once before agents and `ReportInputs` gets code-only history.
- `src/delivery_copilot/bootstrap/weekly_run.py` -- `weekly_agent_steps` (returns `()`), `run_weekly(agent_steps=...)` uses `tuple(agent_steps) or weekly_agent_steps(config)`.
- `src/delivery_copilot/bootstrap/eval_run.py` -- `EvalWeekRunner.run_week`, `weekly_agent_parts`; `evals/command.py:193` `_confirmed` already shows estimate and asks when parts are non-empty.
- `evals/runner.py:196` -- eval reads `started.computed.signals`; switch to the merged, continued Signals.
- `src/delivery_copilot/domain/history.py` -- `continue_signals`, `_match_key`, `_merged_anchors` (reuse for merge ordering and anchor union).
- `src/delivery_copilot/domain/signals.py` -- `signals_link`, `assign_signal_id`.
- `src/delivery_copilot/domain/raid_assessment.py:assess_risk_analyst_output` (numbers from `code_signals`), `scope_assessment.py:assess_scope_analyst_output(first_ordinal)`, `finance_analyst_review.py:finance_signal_proposals` -- produce provisional Signals; re-ID after merge.
- `src/delivery_copilot/domain/raid_analyst_view.py:_view`, `report_section_scope.py:_view` (`_risk_analyst_signal_count` hack), `report_section_finance_analyst.py:_view` -- render-time numbering to replace.
- `src/delivery_copilot/domain/report_section_signal_status.py` -- `FAILURE_NOTE` when compute failed; extend to incomplete analysts.
- `src/delivery_copilot/domain/run_report.py` -- `ReportInputs` (add fields with defaults), `AGENT_NOTICES_TITLE`, `RunReport` header fields; `adapters/templates/run_report/page.html.j2`.
- `src/delivery_copilot/domain/agent_run.py` -- `AgentPartStatus`, `STATUS_TEXTS`.
- `src/delivery_copilot/domain/runs.py:RunRecord` -- add `finished_at`.
- `src/delivery_contracts/analyst_output.py:Statement` -- add `answers_request: bool = False`.
- `src/delivery_copilot/domain/untrusted_text.py` -- marker pattern to mirror for `<dm-request>`; `agents/untrusted_data.py` -- prompt-rule pattern.
- `src/delivery_copilot/adapters/llm_claude_sdk.py:237` -- `query: QueryFn = query` keyword default (guard target); `tests/conftest.py` -- session guards.
- Tests calling `run_weekly`/`EvalWeekRunner` without steps (must become explicit code-only): `tests/delivery_copilot/bootstrap/test_bootstrap_weekly_run.py`, `test_bootstrap_eval_run.py`, `tests/evals/test_eval_dev_seed.py`; analyst bootstrap tests `test_bootstrap_{risk,finance,scope}_analyst.py` assert render-time IDs.

## Tasks & Acceptance

**Execution:**
- `tests/conftest.py` + `tests/test_model_call_guard.py` -- session guard: `ClaudeSdkLLM`'s default `query` fails the test; test it.
- `src/delivery_copilot/domain/agent_run.py` -- `TIMED_OUT` status and text.
- `src/delivery_copilot/domain/dm_request.py`, `agents/dm_request.py`, `agents/prompts/dm_request.md` -- mark the request; `with_dm_request(request, dm_request)` returns the request unchanged for None.
- `src/delivery_copilot/application/agent_steps.py` -- parallel task group, split budget, timeout status, build failure as `failed`, DM request applied to every step.
- `src/delivery_contracts/analyst_output.py` -- `answers_request` on `Statement`.
- `src/delivery_copilot/domain/signal_merge.py` -- `SignalSource`, `MergedSignal`, `merge_signals(groups)`.
- `src/delivery_copilot/domain/run_signals.py` -- `RunSignals` (history, merged, risk/scope assessments and finance Signals re-IDed, responding Signal IDs, code Signals with final IDs) and `build_run_signals(...)`; `run_signals_of(inputs)` returns `inputs.run_signals` or builds it.
- `src/delivery_copilot/domain/rag_gate.py` -- `GatedRag` and `gate_rag_statuses(...)`; used by `raid_analyst_view`.
- `src/delivery_copilot/application/weekly_run.py` -- pipeline: agents, then `build_run_signals`, `finished_at`, pass `run_signals` to `ReportInputs`, record merged history in state; `StartedRun.computed.signals` = code Signals with final IDs.
- Sections: `raid_analyst_view.py`, `report_section_scope.py`, `report_section_finance_analyst.py` read IDs from `run_signals_of`; new `report_section_signals.py` + `sections/signals.html.j2` (order 120, "Signals by Signal Category": per category, ID, status, level, raised by, description, Citations, "Responds to the request"); signal status note for incomplete analysts; notice title "Data-gap notice: missing analysis"; header shows duration.
- `src/delivery_copilot/bootstrap/weekly_run.py`, `eval_run.py`, `evals/runner.py` -- three steps by default; `agent_steps: Sequence | None = None` (None = default, `()` = code-only); eval runner passes steps and reads merged Signals.
- `docs/run-report-sections.md`, `README` run section -- order 120, merge, Cannot assess, request.
- Tests mirroring each file; `tests/delivery_copilot/bootstrap/test_bootstrap_analysts.py`: seed 42 with all three fake analysts.

**Acceptance Criteria:**
- Given seed 42 week 5 and three canned analyst outputs on the fake LLM, when `run_weekly` runs, then all three calls are in flight together, the stored Signals hold code and analyst Signals with no duplicate `signal_id`, the Risk on DEP-01 carries the code DEP-01 Signal's ID, CR Candidate IDs equal their Signals' IDs, and the page shows Signals by Signal Category with Citations, RAID with RAG proposals, CR Candidates, the Finance explanations, duration and cost.
- Given week 6 after final week 5 with the same Risk, then that Risk keeps its week-5 ID and is `ongoing`.
- Given the Finance call fails, then risk and scope Signals are stored and the page's data-gap notice names the missing Finance analysis.
- Given `--disable-source get_finance`, then Workstream RAG rows read "Cannot assess" naming the gap and the Milestone row shows the analyst's proposal.
- Given a request, then each analyst's user prompt holds it in `<dm-request>` markers outside marked source text, the page lists the responding Signals; without a request every request equals today's.
- Given the repository config, then `weekly_agent_steps` returns risk, finance, scope and `copilot eval` on it prints an estimate and asks for confirmation before any run.

## Spec Change Log

## Review Triage Log

### 2026-12-01 — Review pass
- verdicts: 33 findings — high 0, medium 4, low 21, false 3, maybe-false 0 (5 duplicates share verdicts with their group)
- findings:
  - `[low]` `[reject]` (intent 1) owner run steps missing from the spec — the fix edits this spec; the steps are written in "Owner steps" below as part of finalising, not as a code patch.
  - `[low]` `[reject]` (intent 2) analyst deferrals not given a recorded disposition — spec edit; recorded in the frontmatter `deferred` list and "Deferrals closed" below.
  - `[false]` `[reject]` (intent 3) a failed Finance or Scope Analyst does not gate Workstream RAG — RAG data is code's (datasets and compute steps, both gated); the Finance Analyst only explains code facts and the Scope Analyst raises CR Candidates, so neither failure changes the data a RAG Status rests on.
  - `[low]` `[reject]` (intent 4) no test drives `copilot run` to show it uses the three steps — `weekly_agent_steps` returns them (tested) and `test_the_weekly_run_and_the_eval_read_one_agent_step_list` shows `run_weekly` passes that list; the CLI calls `run_weekly` without steps.
  - `[low]` `[patch]` (intent 5) duration only checked for presence — bootstrap test now asserts the exact `<dd>{seconds} s</dd>` from the run record.
  - `[low]` `[patch]` (blind 1) Signals section docstring claimed responding Signals are listed first — claim deleted.
  - `[medium]` `[patch]` (blind 2) "Responds to the request" could show without a request — `build_run_signals` takes the request and returns no responding IDs without one; test with a flagged statement and no request.
  - `[low]` `[reject]` (blind 3) `answers_request` changes every call's output schema — intended additive schema field; the "unchanged without a request" rule concerns the prompts, which a test compares byte for byte.
  - `[medium]` `[patch]` (blind 4) merge before continuation can move a code Signal's ID — `continue_signals(first_claim=)` lets code-led merged Signals claim open Signals first; test of the DEP-01 case seen red first.
  - `[low]` `[patch]` (blind 5) a code Signal showed code-only level/anchors in RAID but merged ones in the Signals section — `code_signals` are now the code-led merged Signals.
  - `[low]` `[patch]` (blind 6) Signal status read `inputs.history` when `run_signals` was unset — now `run_signals_of(inputs).history`.
  - `[low]` `[patch]` (blind 7) `_final_ids` zipped with `strict=False` — `strict=True`.
  - `[medium]` `[patch]` (blind 8) RAG gate hid configured/loaded subjects the analyst skipped, even with missing data — such subjects with a gap get a "Cannot assess" row naming it; tested.
  - `[low]` `[patch]` (blind 9) `analyst_missing` None printed "(None)" — parenthesis only with a reason; the caller passes it only when proposals are missing.
  - `[low]` `[reject]` (blind 10) Error Log entry order follows completion order — entries carry their step label; buffering adds machinery for an order nobody reads; part results stay in step order.
  - `[low]` `[reject]` (blind 11) a crashed build writes no Error Log entry — needs a new AD-17 error type; kept deferred (frontmatter). Its at-cap misreport is patched under edge 5.
  - `[low]` `[patch]` (blind 12) `STOPPED_AT_CAP` text said the run's cap was reached — now "the call reached its share of the run's spend cap"; the even-split policy itself is the spec's and stays.
  - `[low]` `[reject]` (blind 13) duration stamped before report render; negative clamp — rendering takes milliseconds next to minutes of agent calls; the clamp guards display only.
  - `[low]` `[patch]` (blind 14) "Responds to the request" column always rendered — shown only with a request; unused `responding` key removed.
  - `[low]` `[reject]` (blind 15) run Signals rebuilt per section when not stored — production stores them on `ReportInputs`; only hand-built test inputs rebuild.
  - `[low]` `[patch]` (blind 16) requests built outside `bind_query_session` — built inside the block; test that a build reaches the hours tool.
  - `[low]` `[patch]` (verification-gap 1) eval's switch to merged Signals not pinned — test with differing `computed.signals` and `signals`.
  - `[medium]` `[patch]` (verification-gap other) code Signal can lose its ID to a standalone analyst Signal — same root cause as blind 4; same fix.
  - `[medium]` `[patch]` (edge 1) analyst Signal with identical anchors steals the open Signal — same as blind 4.
  - `[medium]` `[patch]` (edge 2) skipped subjects get no Cannot assess row — same as blind 8.
  - `[medium]` `[defer]` (edge 3) unknown subject IDs pass through; duplicates — duplicates are refused by the schema; unknown IDs carried from Story 3.5's deferral to the gate (frontmatter).
  - `[low]` `[patch]` (edge 4) "(None)" gap text — same as blind 9.
  - `[low]` `[patch]` (edge 5) a crashed build reported `not_run` at the cap — reported `failed`; tested.
  - `[low]` `[reject]` (edge 6) crashed build has no Error Log entry — same as blind 11.
  - `[low]` `[patch]` (edge 7) responding Signals not sorted first — same as blind 1 (claim removed).
  - `[low]` `[reject]` (edge 8) Unicode or entity look-alikes in the DM request — the request is the DM's own text, not untrusted source, and the source-text marker uses the same pattern; normalising adds code for a case the DM controls.
  - `[false]` `[reject]` (edge 9) idempotence claim on continued code Signals — after the first-claim fix code-led Signals relink as before; the claim holds.
  - `[false]` `[reject]` (edge 10) "code Signals keep their ordinals ahead" — after the fix the ongoing link stays with the code Signal; new ones are numbered in list order, code first.

## Design Notes

- Merge before continuation keeps "Signals within one run are never merged" true per source while removing cross-source duplicates; continuation then numbers code Signals first, so code IDs match the pre-agent IDs the analysts saw.
- `run_signals_of(inputs)` lets section unit tests that build `ReportInputs` by hand keep working: building is pure and idempotent on already-continued code Signals.
- Budget split: with cap USD 5 and three steps each call gets about USD 1.67; the run-level hook backstop still reads the summed trace cost.
- Finance Work Item / utterance Citation existence stays deferred to the verification gate (Story 3.9): the merge only links on anchors, and checking Citations is the gate's job (AD-7 checks live once).

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage thresholds hold

## Owner steps (Hanna only)

The real run on the development seed is the owner's. Claude never reads or uses the API key.

1. Open a terminal in the repository folder (on `main` once this branch is merged).
2. Set the key for this terminal only (paste your own key after the `=`; do not save it in any file in the repo):
   `export ANTHROPIC_API_KEY=` followed by your key. Optional: also set `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY` and `LANGFUSE_HOST` to see traces in Langfuse.
3. Run one week: `uv run copilot run --program PRG-ERP --week 5`
   Optionally with a request: `uv run copilot run --program PRG-ERP --week 5 --request "Focus on the cutover rehearsal"`
4. Expected time: 5 to 15 minutes. Expected cost: at most USD 5.00, the run's spend cap in `config/programs/PRG-ERP.toml`; each of the three analysts may use at most about USD 1.67 (an even share). With Sonnet a week is likely well under the cap.
5. Open the Run Report the command names (`runs/PRG-ERP/<run_id>/review/run-report.html`) and check:
   - Header: **Duration** (5-15 minutes is the target) and **Spend cap** line (cost and tokens).
   - **Data-gap notice**: no "missing analysis" notice. If one appears, that analyst failed or timed out; the others' Signals must still be there.
   - **Signals by Signal Category**: each Signal with its ID, who raised it (Code, Risk/Finance/Scope Analyst), level and Citations. No ID appears twice.
   - **RAID**: the Risk Analyst's Risks with Risk IDs and scores, and the RAG Status per Workstream and Milestone. Any "Cannot assess" must name a missing dataset or step.
   - **Finance Analyst**: explanations with figures filled in by code. If it says "no Weekly Run is open for questions", report it (a known open risk).
   - **Scope Creep and CR Candidates**: CR Candidate IDs matching their Signal IDs.
   - With `--request`: the request in the header and "Yes" in the "Responds to the request" column for the Signals that answer it.
6. If a real run fails, read the `Error:` lines the command printed before "Command failed": they name the cause (the first real run showed the CLI refusing the output schema, fixed in the follow-up commit). A failed analyst never stops the run; its Run Report section and the data-gap notice say which one failed.
7. Optional eval with the model: `uv run copilot eval --seed dev --weeks 1-10` now prints a cost estimate and asks for confirmation before any call; answer `n` to stop.

## Deferrals closed by this story

- Story 3.5: scored Risks and Risk IDs computed at render time and not stored — closed: Risks are numbered once in the merge and stored with the run's Signals.
- Story 3.5: an analyst Risk duplicating a code Signal (DEP-01) — closed: merged by the link function; the Risk carries the code Signal's ID.
- Story 3.5: a step whose build raises stops the whole run — closed: that step is `failed`, the others run.
- Story 3.7: CR Candidate IDs not stored, so Overrides cannot target them — closed: stored as their Signals' IDs.
- Stories 3.6/3.7: Signal ID collisions between analysts — closed: one numbering for the run.

## Auto Run Result

Status: done

**Summary:** The default Weekly Run now runs the Risk, Finance and Scope Analysts as parallel calls after code computes facts and Signals. Code turns their outputs into Signals, merges cross-source duplicates with the one link function, continues all Signals across weeks (code Signals claim their old IDs first) and assigns every `signal_id` once; Risk IDs and CR Candidate IDs are their Signals' IDs. A failed or timed-out analyst becomes a status and a "missing analysis" data-gap notice while the others' Signals are kept. Code sets "Cannot assess" on any RAG Status whose data is missing. The DM request reaches every analyst in `<dm-request>` markers; the page lists the Signals that answer it. The run records its end time and the page shows duration and cost. Tests can never reach the real SDK.

**Files:** application `agent_steps.py` (parallel runner, budget split, DM request), `weekly_run.py` (pipeline, merged history); domain `signal_merge.py`, `run_signals.py`, `rag_gate.py`, `dm_request.py`, `history.py` (first claim), `agent_run.py` (timed out), `runs.py` (`finished_at`), `run_report.py`, sections RAID/scope/finance/signal status and new `report_section_signals.py`; agents `dm_request.py` + `prompts/dm_request.md`; contracts `analyst_output.py` (`answers_request`); bootstrap `weekly_run.py` (three analysts by default), `eval_run.py`; `evals/runner.py`; templates; docs and README; tests incl. `tests/conftest.py` model-call guard and `test_bootstrap_analysts.py`.

**Review:** 33 findings. Patched 13 entries (medium 3: code ID theft, responding without request, RAG for skipped subjects; low 10). Deferred 1 new (carried 3.5 RAG subject check) plus 3 kept from earlier stories, all in frontmatter. Rejected 12 with reasons in the triage log (3 false, 9 low).

**Follow-up review recommended: true.** Three medium entries were patched. Unverified risk: the merge and first-claim continuation are proven only with canned outputs; real analyst output on consecutive real weeks may link Signals in ways the fakes do not show (wrong merges hide a finding under another ID).

**Verification:** ruff format/check clean; mypy strict clean (341 files); lint-imports 11 kept; pytest 3310 passed, 99.46% coverage; `GITHUB_ACTIONS=true` pytest 3310 passed.

**Residual risks:** no real model call yet (owner step); 5-15 minute duration unmeasured; the even budget split may stop a costly analyst early while cap remains; the query-session ContextVar through the real SDK is unproven; Citation existence waits for Story 3.9.

### Follow-up fix 2026-12-01: CLI refused the output schema

The owner's first real run of week 5 failed every analyst before any model call (no cost): the Claude Code CLI checks `--json-schema` in strict mode and refused Pydantic's OpenAPI `discriminator` keyword on the Citation union. `adapters/output_schema.py` `strict_output_schema` now drops every keyword outside JSON Schema 2020-12 (property names untouched; the union keeps `oneOf` and each `kind` const), and `ClaudeSdkLLM.build_options` sends it for every role, so the support verifier (Story 3.10) gets it too. Pydantic still validates the returned JSON against the full model. Tests check each analyst's sent schema strictly (no CLI, no model) and were seen failing first with the CLI's exact complaint; the query tools' input schemas are already standard and are now guarded by a test.

### Follow-up fix 2026-12-01: a failed call says why

The owner's second real run failed all three analysts within a second, logged only `LLMCallError`, and the page said only "Failed: the agent call did not complete". The SDK adapter now builds one reason line from what the SDK reports: the error result's `subtype`, `api_error_status`, `errors` and `result` text; a `ResultError`'s same fields and exit code; a `ProcessError`'s exit code and stderr; a missing CLI named without its path; any other SDK error's type and text. It collapses whitespace, replaces home folders with `~`, redacts (name pools, key shapes and, from bootstrap, the run's literal secret values), and cuts to 600 characters. The reason travels on `LLMError.detail` into the warning log (`agent step <part> failed: <type>: <reason>`), one Error Log entry of the new type `agent_call_failed` per failed call (this closes the Story 3.5 deferral "a failed call writes no Error Log entry"; a crashed build still writes none), and the missing-analysis notice ("Reason reported: …"). Tests: adapter tests with fake error results, a `ResultError` and a `ProcessError` (seen red first, reproducing "SDK call failed" with no reason); runner, report and HTML tests; and a bootstrap test through the product's own guarded adapter with a fake SDK `query`, proving the reason reaches log, Error Log and page with a literal key value and a fictional name redacted (seen red without the bootstrap redactor).

## Owner real run (2026-12-01)

The owner ran week 5 on the development seed with her own API key (`copilot run --program PRG-ERP --week 5`).

- First attempts exposed two bugs, both fixed before the successful run: the CLI rejected the structured-output schema (`discriminator`, fixed in 76ebb3b), and a failed call's reason was lost (fixed in 29cd2d7). An invalid key, re-entered by the owner, was diagnosed with the bundled CLI.
- Successful run 05-20261201T210058Z: all three analysts completed in 26 s for USD 0.1743 (3 agent calls, 72,075 tokens, cap USD 5.00); 5 code Signals and 9 after the merge. The Risk Analyst's DEP-01 Risk merged into the code Signal (raised by "Code, Risk Analyst"), the Finance Analyst's figures were all filled in by code, the Scope Analyst proposed one CR Candidate, and the seeded keyword injection was flagged.
- The duration is below the 5-15 minute target; the AC's bound is met in the sense that the run completes well within it.
