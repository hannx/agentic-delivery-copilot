---
title: 'Story 3.6: Finance Analyst explains the numbers without writing any'
type: 'feature'
created: '2026-12-01'
status: 'in-progress'
baseline_revision: '73f312541cbee5668f075bf2dabdc7be7c795c01'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/adding-facts-and-signal-checks.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: [oversized]
deferred: []
---

<intent-contract>

## Intent

**Problem:** The Run Report shows margin, burn, EVM and contingency figures but nothing explains what drives them, and hours booked on the wrong open Work Item (a data defect only judgment can find) go unreported. Nothing yet checks that an agent wrote no number of its own (FR-13–FR-15, G-8, AD-5).

**Approach:** Add a Finance Analyst (prompt file, code-selected inputs, an output schema that extends 3.5's shared `AnalystOutput`) wired as an agent step through 3.2's runner, with the `hours_by_work_item` query tool. Add two pure domain checks, `no_literal_numbers` and `fact_ids_known`, returning `CheckResult`; the runner runs a step's output checks after its call, writes one Error Log entry per failed check, and a new Run Report section shows the explanations (fact tokens resolved by code) or, when a check failed, withholds them and names the failing check.

## Boundaries & Constraints

**Always:**
- The analyst refers to every quantity as `[[fact:<id>]]`; the page replaces each token with the fact's value from `resolve_fact`, linked to its source list. Literal digits are allowed only in: record IDs (`INT-830`, `TR-04-1-U08`, `SIG-005-002`, `MS-03`), text inside double quotes (verbatim quotes, checked word for word by Story 3.9), and the 1–5 rating anchor IDs `L1`–`L5`, `I1`–`I5`. Structured enum fields are never prose, so the check never sees them.
- Both checks are pure functions in `domain/number_checks.py` over prose texts (`ProseText(location, text)`); `analyst_prose(output)` collects every `Statement` text and `SuspectedInjection` reason of any `AnalystOutput` subclass, so Stories 3.7 and 3.9 reuse them unchanged.
- `no_literal_numbers` fails with `number_mismatch`; `fact_ids_known` fails with `wrong_citation` for a token or `FactCitation` whose ID is not in the run's Fact Registry, or a malformed token. Details are code-written: locations and well-formed fact IDs only, never the offending text.
- Every Finance Analyst Signal is category 7, anchored to at least one Work Item (the open Work Item the hours were wrongly logged on); code gives it level Low, as code data-defect Signals have.
- Each explanation has a topic (`margin`, `burn`, `evm`, `contingency`), a basis-labelled `Statement` with at least one Citation, and optional anchors (none = whole Program).
- Inputs are selected by code: finance, EVM and contingency facts (ID, value text, unit), code Signals, contingency drawdowns (amount as its fact ID), and the week's timesheets of people who logged hours on an open Work Item outside the Workstreams they are staffed on this week; a timesheet shows the role, staffed Workstreams and all that person's entries of the week, never a person ID or name.
- The prompt ends with `with_untrusted_data_rule`; prompt files hold no answer-key string (leakage test).

**Never:**
- No number written by the model reaches the page: a failing output's statements are withheld.
- No change to the shared `AnalystOutput` fields; no Signal IDs, merge, linking or parallel analysts (Story 3.8); no revise loop (Story 3.9); no scoring (Story 4.2).
- No real model call or API key in tests; the default CLI run stays code-only.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Clean output | text "Margin fell to [[fact:margin_vs_plan.program]] on INT-830" | both checks pass; page shows the resolved value | — |
| Literal number | "burn is 112%" | `no_literal_numbers` fails, location named | one `number_mismatch` entry; statements withheld, check named |
| Quote | `The PM said "we need 3 more weeks"` | passes | — |
| Anchor ID | "likelihood L4" | passes | — |
| Unknown fact | `[[fact:margin_vs_plan.ws_x]]` not registered | `fact_ids_known` fails naming the ID | one `wrong_citation` entry |
| Malformed token | `[[fact:Margin]]` | `fact_ids_known` fails, ID not echoed | one `wrong_citation` entry |
| Tool-registered fact | analyst cites `work_item_logged_hours.work_item.<slug>` it got from `hours_by_work_item` | passes (tool registered it in the run's registry) | — |
| Signal not category 7 or no Work Item anchor | category 3 Signal | output invalid | `LLMCallError` → step `failed` |
| Step not completed | failed / not run | one note names the status | — |

</intent-contract>

## Code Map

- `src/delivery_contracts/analyst_output.py` -- shared `Statement`, `AnalystSignal`, `SuspectedInjection`, `AnalystOutput`; extend, do not edit.
- `src/delivery_contracts/raid.py` -- pattern for a role output that restricts Signal categories.
- `src/delivery_contracts/signals.py` -- `FactCitation`, `FactId` pattern, `SignalProposal`.
- `src/delivery_contracts/error_log.py` -- `ErrorType.NUMBER_MISMATCH`, `WRONG_CITATION`.
- `src/delivery_copilot/domain/checks.py` -- `CheckResult`, `error_log_entry`.
- `src/delivery_copilot/domain/facts.py:109` -- `resolve_fact`, `ResolvedFact.anchor`.
- `src/delivery_copilot/domain/risk_analyst_inputs.py` -- input-selection pattern (`_records`, facts with value text, `_signal`, JSON render).
- `src/delivery_copilot/domain/raid_analyst_view.py` -- view pattern: part lookup, status note, NOT_VERIFIED text, `anchor_pairs`, source labels.
- `src/delivery_copilot/application/risk_analyst.py` -- step pattern; `agents/prompts.py` `load_prompt`; `agents/untrusted_data.py`.
- `src/delivery_copilot/application/agent_steps.py` -- runner; `_Recorder.record` writes entries. Add per-step output checks and bind the run's `QuerySession` around the steps.
- `src/delivery_copilot/domain/agent_run.py:46` -- `AgentPartResult` gains `failed_checks` (default empty).
- `src/delivery_copilot/agents/query_tools.py` -- `hours_by_work_item`, `bind_query_session`; `domain/query_session.py` `QuerySession(snapshot, registry)`.
- `src/delivery_contracts/model_roles.py`, `config/programs/PRG-ERP.toml:98` -- finance_analyst gets `allowed_tools = ["hours_by_work_item"]`.
- `src/delivery_contracts/work_items.py`, `program.py` (`StaffingRecord`), `finance.py` (`ContingencyDrawdown`) -- timesheet and drawdown inputs.
- `evals/answer_keys/42/answer_key.json` -- seeded "Hours on wrong Work Item" defect (week 8); tests only, never in prompts.
- `tests/delivery_copilot/bootstrap/test_bootstrap_risk_analyst.py` -- full-run pattern with the fake LLM.

## Tasks & Acceptance

**Execution:**
- `src/delivery_copilot/domain/number_checks.py` -- `FACT_TOKEN`, `ProseText`, `analyst_prose`, `no_literal_numbers`, `fact_ids_known`, `split_fact_tokens` -- the reusable checks and token splitter.
- `src/delivery_contracts/finance_analyst.py` -- `FinanceTopic`, `FinanceExplanation`, `FinanceAnalystOutput(AnalystOutput)` with Signal rules.
- `src/delivery_copilot/domain/finance_analyst_inputs.py` -- select and render inputs.
- `src/delivery_copilot/domain/finance_analyst_review.py` -- `FINANCE_PART`, `finance_signal_proposals(output, week)` (level Low), `check_finance_output(registry, output)` running both checks.
- `src/delivery_copilot/agents/prompts/finance_analyst.md` -- system prompt.
- `src/delivery_copilot/application/finance_analyst.py` -- `finance_analyst_step()` → `AgentStep(part="finance", checks=...)`.
- `src/delivery_copilot/application/agent_steps.py`, `domain/agent_run.py` -- optional `AgentStep.checks`; failed results written to the Error Log and kept on the part; `QuerySession` bound during the steps.
- `src/delivery_copilot/domain/report_section_finance_analyst.py` + `adapters/templates/run_report/sections/finance_analyst.html.j2` -- order 450.
- `src/delivery_contracts/model_roles.py`, `config/programs/PRG-ERP.toml` -- tool grant.
- `docs/run-report-sections.md`, `docs/adding-facts-and-signal-checks.md` -- order 450 row; "Checking analyst numbers" section.
- Tests mirror each file; a bootstrap test runs week 8 with the fake model.

**Acceptance Criteria:**
- Given week 8 of seed 42 and a canned Finance Analyst output, when the Weekly Run runs the Finance Analyst step with the fake LLM, then the Finance Analyst section shows each explanation with its topic, basis label and resolved fact values, and the category 7 proposal anchored to the answer key's "Hours on wrong Work Item" Work Item.
- Given a canned output with a literal number or an unknown fact ID, when the same run runs, then the section names the failing check and shows no statement text, and the run's Error Log holds one entry per failed check.
- Given the Finance Analyst step, when it builds its request, then the system prompt is the file's text plus the untrusted-data rule, the role is `finance_analyst`, the user prompt holds the selected records (the seeded wrong-Work-Item timesheet among them for week 8) and no person ID.
- Given the leakage test, when it scans the prompt file, then it passes.

## Spec Change Log

## Review Triage Log

## Design Notes

- Record ID allowance: a token `[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+` (letters first, at least one hyphen). Quotes: `"…"` or `“…”`. Fact tokens are removed before digits are searched.
- `failed_checks` on the part, not a new status: the call completed; the section decides what to withhold. Story 3.9 replaces "withhold" with revise-then-unverified.
- The query session is bound in the runner so the tool's facts join the run's registry before the checks run; the ContextVar reaching the SDK's tool task is unproven (6.1 deferred item) and only fake-tested here.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage thresholds hold
