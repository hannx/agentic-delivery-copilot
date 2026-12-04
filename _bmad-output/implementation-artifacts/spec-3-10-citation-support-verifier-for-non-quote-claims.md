---
title: 'Story 3.10: Citation support verifier for non-quote Claims'
type: 'feature'
created: '2026-12-04'
status: 'done'
baseline_revision: '6eca55e3a4f9e15d946aa6918edd6b7d70f45d98'
review_loop_iteration: 0
followup_review_recommended: true
context: ['{project-root}/docs/engineering-guidelines.md']
warnings: ['oversized']
deferred: []
---

<intent-contract>

## Intent

**Problem:** The verification gate (Story 3.9) proves that a Citation exists, not that it supports the Claim. A Claim with a real but irrelevant Citation passes as verified (FR-39).

**Approach:** A cheap model (role `support_verifier`, Haiku 5.5) judges each non-quote, non-number Claim against the text it cites, inside the existing revise loop. The author's 1-5 `claim_support` labels from Story 4.3's tool also measure the verifier's agreement; until then the Run Report calls its verdicts provisional.

## Boundaries & Constraints

**Always:**
- Calls go through `LLMPort` with a structured verdict (supported, or not supported with a reason). Claim text and source text are marked as untrusted data.
- Only non-quote, non-number Claims that passed the code checks go to the model. "Not supported" Claims enter the 3.9 loop (at most 2 revisions, then unverified), with an Error Log entry (`unsupported_claim`) per failure.
- The run's spend cap is checked before each call; Claims are batched. A failed call, a missing verdict or the cap leaves the Claims shown as not checked, with the reason. They never pass silently, are not sent back for revision, and never crash the run.
- Error Log details are code-written: no model text, no source text.
- One evidence text: what the verifier reads, what the author labels and what the judge reads are built by the same function.
- The labelled pairs are real Claims from the same stored eval run that the 4.3 guide asks for. Labels are only what the author types.
- Product code never imports `evals`. Tests use a fake `LLMPort`; no network, no key, no paid call.
- Work only in this worktree. Never read or touch another checkout of the project (no `runs/` elsewhere). Small Conventional Commits with hooks on, ending `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. New text uses role names or they/them, and holds no real name, figure or local user path.

**Never:** No push, merge or bypassed hook. No edit to `sprint-status.yaml` or `wave-plan.md`. No second labelling tool. No invented model output or label presented as real. The verifier does not cover the SteerCo Pack: its text never enters this gate, it has its own code checks and revise loop (5.5, 5.7).

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Supported | Claim, cited text says it | Claim verified, no revision | none |
| Not supported | Real but irrelevant Citation | Error Log `unsupported_claim`; sent back; re-checked by code then model | after 2 revisions: kept, shown unverified with the reason |
| Not for the model | Only a quote; has a number or fact token; cites a fact; cites nothing; suspected-injection reason; failed a code check | Not in any verifier call | none |
| Quote plus own words | `Cutover is at risk: "..."` | Sent: code proves only the quoted words | none |
| Spend cap reached or spend unknown | before a verifier call | No call; its Claims shown not checked | one `budget_exhausted` entry |
| Call fails, times out, crashes | any `LLMError` or exception | That call's Claims shown not checked; run continues | Error Log as for other agent calls |
| Missing, duplicate or unknown Claim ID in the answer | partial answer | Claims without exactly one verdict are not checked; extras ignored | count logged |
| Agreement not measured for this verifier version | no file, invalid file, or other model, effort or prompt | Verdicts marked provisional | invalid file: warning, run continues |
| Agreement measured | file of the current version | Run Report shows agreed / compared pairs, no "provisional" | none |
| Too few labelled pairs | fewer than 20 | Command says how many are missing and makes no call; verdicts stay provisional | exit with a clear message |

</intent-contract>

## Code Map

- `src/delivery_copilot/application/verification_gate.py` -- `SupportVerifier` slot, `_Gate.check`, `_Analyst.result`, `first_check`, `_rounds`. Fill the slot; the protocol may change to fit (the verifier needs the run's llm, tracer, recorder and cap, which exist only inside the gate).
- `src/delivery_copilot/application/agent_steps.py` -- `call_step` (turns every stop and failure into a status and an entry), `Recorder`, `AgentRunContext`. Reuse.
- `src/delivery_copilot/domain/guards.py` `check_spend`; `domain/checks.py` `CheckResult`; `domain/claims.py` `UnverifiedClaim` (an empty `failed` plus a note already renders as a reason everywhere, the Follow-up page included).
- `src/delivery_copilot/domain/agent_run.py` -- `AgentPartResult`, `AgentRunSummary`: where support outcomes travel to the report.
- `src/delivery_copilot/domain/report_section_verification_gate.py` and its template `adapters/templates/run_report/sections/verification_gate.html.j2` -- today says support is not checked.
- `evals/judge/items.py` -- `_evidence_by_id`, `_support_evidence`: move to a domain module and reuse from both sides.
- `src/delivery_copilot/application/weekly_run.py`, `application/followup.py` -- already accept `support_verifier`; `bootstrap/weekly_run.py`, `bootstrap/followup.py` -- pass None today. `bootstrap/eval_run.py` uses both, so evals get it.
- `src/delivery_copilot/agents/claim_revision.py`, `agents/prompts/`, `agents/untrusted_data.py` -- patterns for a request builder and its prompt file. Prompts must hold no storyline string (leakage test).
- `src/delivery_contracts/model_roles.py`, `config/programs/PRG-ERP.toml` -- role already configured.
- `evals/judge/{examples,collecting,labelling,calibration,cli}.py`, `evals/outputs.py`, `evals/settings.py`, `evals/eval_config.toml`, `evals/rubrics/claim_support.md` -- collection, labels, kappa, commands. `evals.judge.cli` may import only `delivery_copilot.bootstrap.judge` from bootstrap; evals may import application, domain and contracts (import-linter in `pyproject.toml`).
- `tests/delivery_copilot/application/test_verification_gate.py` -- gate harness. Tests and `scripts/demo_fake_*.py` that run the product with `FakeLLM` now also meet `support_verifier` calls; give them honest canned verdicts.
- `tests/evals/judge/test_guide.py` -- checks every command in the guide.

## Tasks & Acceptance

**Execution (test first, each behaviour red then green):**
- `src/delivery_contracts/support_verifier.py` -- the verdict schema: per Claim ID one enum value carrying verdict and reason together (supported; says less; other subject; says the opposite), so they cannot contradict; and `SupportAgreement` (verifier version, pairs compared, agreed, unsupported by the author, of those caught).
- `src/delivery_copilot/domain/claim_support.py` -- which Claims need a support verdict and their evidence text (moved from `evals/judge/items.py`, which then imports it); fixed code-written reason per verdict.
- `src/delivery_copilot/agents/support_verifier.py` + `agents/prompts/support_verifier.md` -- the batched request; "supported" means levels 4-5 of `claim_support.md`.
- `src/delivery_copilot/application/support_verifier.py` -- batches of at most 20 pairs, one function shared by the gate and the evals; the verifier version (model, effort, prompt and schema).
- `verification_gate.py`, `agent_run.py` -- run it on Claims that passed code; keep not-checked Claims apart from failing ones; keep every judged pair (text, evidence, verdict) on the step's result.
- `weekly_run.py`, `followup.py` and both bootstraps -- switched on for every Weekly Run and Follow-up with model calls; the stored agreement is read from `config/support_agreement.json`.
- Run Report section and template -- per analyst: Claims the model judged, not supported, not checked; provisional or measured agreement; says the SteerCo Pack's text is checked by code only. Inline reasons of unsupported Claims also say provisional while it holds.
- `evals/outputs.py`, `evals/judge/collecting.py`, `examples.py`, `cli.py`, settings -- collect 24 `claim_support` examples (others stay 16), up to 8 of them Claims the verifier rejected before revision, so the labels hold both kinds. Rejected Claims are never scored as final output. The labelling order must not give away which are which.
- `evals/judge/verifier.py`, `cli.py`, `bootstrap/judge.py` -- `copilot-judge verifier`: run the verifier on the labelled pairs (label of 4 or 5 = supported, current rubric text only), cost cap shown and confirmed first, print agreement (count, kappa through the existing function, how many unsupported Claims it caught) and each disagreement, save `config/support_agreement.json`.
- `docs/judge-calibration-guide.md`, `README.md`, `docs/adr/0004-*.md`, `docs/operating-model.md` -- one sequence of steps with commands and costs; "not built" statements corrected, saying it is not yet measured.

**Acceptance Criteria:**
- Given a Weekly Run with a fake model, when an analyst cites a real but irrelevant record, then the Run Report page shows the Claim as unverified with the reason and "provisional", and the Error Log lists it.
- Given a stored eval with model output, when the owner runs `collect`, `label` and `verifier`, then one eval run and one labelling session serve both the judge and the verifier, and the next Run Report shows the measured agreement.
- Given the model, effort or verifier prompt changes, when the next run is made, then verdicts are provisional again.

## Spec Change Log

## Review Triage Log

### 2026-12-04 — Review pass
- verdicts: 31 findings — high 0, medium 11, low 12, false 8, maybe-false 0
- findings:
  - (intent 1) `[low]` `[reject]` uncited and fact-citing Claims get no verdict — chosen in the spec: nothing readable is cited, or code checks the figure; the Run Report says which Claims the model judges.
  - (intent 2) `[false]` `[reject]` quote plus own words is sent — specified: code proves only the quoted words.
  - (intent 3) `[false]` `[reject]` any measured agreement ends "provisional" — the story asks for exactly this; the counts are shown instead.
  - (intent 4) `[low]` `[patch]` the labelled set is not neutral — the caveat now stands wherever "caught" is shown.
  - (intent 5) `[medium]` `[patch]` the guide's step 2 total left out the extra cost — it is now one range.
  - (intent 6) `[low]` `[reject]` AD-1 draws a second gate after the pack — today's pack has its own checks; the Run Report states the limit.
  - (intent 7) `[low]` `[patch]` README demo sentence outside the allowed edits — removed.
  - (intent 8) `[false]` `[reject]` evidence text changed for the judge too — intended: one text for author, judge and verifier; nothing is labelled yet.
  - (blind 1) `[medium]` `[patch]` one timed-out call made the run's spend unknown and cancelled revisions and the pack — small call budget, counted when no cost is reported.
  - (blind 2) `[medium]` `[patch]` a rejected Claim could escape by adding a figure — kept as not checked.
  - (blind 3) `[low]` `[patch]` docs overstated coverage — corrected.
  - (blind 4) `[medium]` `[patch]` no reporting date in the evidence — added.
  - (blind 5) `[false]` `[reject]` no minimum agreement — as intent 3.
  - (blind 6) `[low]` `[patch]` "caught" without caveat — as intent 4.
  - (blind 7) `[low]` `[patch]` "caught 0 of the 0" — own sentence.
  - (blind 8) `[low]` `[reject]` version does not cover how evidence is rendered — rare, developer-only, and re-measuring costs a cent.
  - (blind 9) `[low]` `[reject]` some not-checked Claims leave no Error Log entry — same rule as every timed-out agent call; the Run Report shows them.
  - (blind 10) `[low]` `[reject]` no retry for a missing verdict — shown as not checked; a retry adds calls for a rare slip.
  - (blind 11) `[medium]` `[patch]` each call inherited 15 minutes — 120 seconds.
  - (blind 12) `[medium]` `[patch]` a call could spend all that is left — as blind 1.
  - (blind 13) `[false]` `[reject]` the cap is logged more than once — each entry names different work not done.
  - (blind 14) `[false]` `[reject]` Dependency text untrusted — the whole evidence block is neutralised and marked in the request.
  - (edge 1) `[medium]` `[patch]` as blind 1.
  - (edge 2) `[medium]` `[patch]` as blind 2.
  - (edge 3) `[medium]` `[patch]` LLMConfigError ended in a traceback — normal error message.
  - (edge 4) `[false]` `[reject]` pairs needed above examples collected — only by editing the settings so; the shipped values fit.
  - (edge 5) `[false]` `[reject]` a Claim citing a record and a fact is not judged — specified, as in Story 4.3.
  - (gap 1) `[medium]` `[patch]` unjudged revised Claim untested — test added.
  - (gap 2) `[medium]` `[patch]` name masking after a crash untested — test added.
  - (gap 3) `[low]` `[patch]` re-check order untested — test added.
  - (gap 4) `[low]` `[patch]` trace flush untested — test added.

## Design Notes

- Fixed reasons instead of free text: a reason written by a model could carry a number (G-8), a person's name (G-1) or injected text into the report, the Error Log or the analyst's revision.
- Claims that cite a figure count as number Claims, as in Story 4.3: code checks the figure.
- Suspected-injection reasons stay out: their source is by definition text that tries to steer a model, and it would sit beside other Claims in the same call.
- Cost, list prices of 2026-11 (Haiku 5.5: $0.10 in, $0.50 out per million tokens): about 3 to 9 calls a run, well under $0.02. A "not supported" verdict costs more: each revision is another analyst call (Sonnet), about $0.06, at most two per analyst.

## Verification

**Commands** (uv is at `~/.local/bin/uv`):
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage thresholds hold
- `uv run pytest -m slow --no-cov` -- expected: pass
- `git grep /Users/ HEAD` -- expected: no local path holding a user name

## Auto Run Result

**Summary:** The verification gate now asks a Haiku model whether the cited text supports each Claim in the analyst's own words. Rejected Claims enter the 3.9 revise loop. Claims it could not judge are shown as not checked. `copilot-judge verifier` measures it against the author's `claim_support` labels; until then the Run Report says provisional.

**Main files:** `application/support_verifier.py`, `domain/claim_support.py`, `agents/support_verifier.py` and its prompt, `application/verification_gate.py`, `domain/report_section_verification_gate.py`, `evals/judge/verifier.py`, `evals/judge/cli.py`, `docs/judge-calibration-guide.md`.

**Review:** 31 findings from four independent reviewers; 0 high. Every `patch` row in the triage log is fixed; every `reject` row holds its reason; nothing deferred.

**Follow-up review: recommended.** More than two medium findings were patched. The unreviewed risk: `domain/tracing.py` now counts a call that reported no cost at its own budget when that is at most USD 0.05, which changes the run-wide spend rule for such calls.

**Verification:** ruff format and check, mypy and import-linter clean; pytest 4853 passed, also with `GITHUB_ACTIONS=true`; slow 2 passed; coverage 99.44%, domain 99.8%; no model call made.

**Residual risks:** never run on a real model, so the rate of wrong rejections is unknown, and each one costs a revision call (about $0.06). Claims that cite nothing, a figure or a suspected injection get no model verdict. `verification_gate.py` and `evals/judge/cli.py` are over the 400-line guideline.
