---
title: 'Story 3.5: Risk Analyst with the RAID Skill'
type: 'feature'
created: '2026-12-01'
status: 'done'
baseline_revision: '5066561c77231c6d74f2d7521d6fc63f74b415c0'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/adding-facts-and-signal-checks.md'
warnings: [oversized]
deferred:
  - summary: >-
      Scored analyst Risks, Risk IDs and Escalations are computed at render time and not stored.
    evidence: |-
      report_section_raid builds them from the agent part output; Story 3.8 merges analyst Signals into the stored Signals and links them across weeks.
    location: >-
      src/delivery_copilot/domain/report_section_raid.py
    severity: medium
  - summary: >-
      An analyst Risk can duplicate a code Signal on the page (e.g. both on DEP-01).
    evidence: |-
      Only the prompt asks not to repeat code Signals; the merge with the link function is Story 3.8.
    location: >-
      src/delivery_copilot/domain/raid_assessment.py
    severity: medium
  - summary: >-
      Analyst anchors, Citations, Milestone IDs and RAG subjects are not checked against the inputs.
    evidence: |-
      An unknown Milestone ID silently skips the impact floor; Citation existence belongs to the verification gate (Story 3.9).
    location: >-
      src/delivery_copilot/domain/raid_assessment.py
    severity: medium
  - summary: >-
      A failed or invalid analyst call writes no Error Log entry.
    evidence: |-
      Story 3.2's run_agent_steps logs LLMError as a failed part only; pre-existing.
    location: >-
      src/delivery_copilot/application/agent_steps.py
    severity: low
  - summary: >-
      A step whose build raises (e.g. a missing prompt file) stops the whole run.
    evidence: |-
      Pre-existing Story 3.2 runner behaviour; a missing packaged prompt is a build error.
    location: >-
      src/delivery_copilot/application/agent_steps.py
    severity: low
  - summary: >-
      The Skill states the default risk bands; a Program with other bands is not told.
    evidence: |-
      Code scores with the configured matrix, so only the model's background text drifts; send configured bands when a Program changes them.
    location: >-
      src/delivery_copilot/agents/runtime/skills/raid-rubric/SKILL.md
    severity: low
---

<intent-contract>

## Intent

**Problem:** No agent of the product reads text yet. Risks that live only in Transcripts and Work Item text are missed, and Stories 3.6 and 3.7 need one shared analyst output schema to build on (FR-12, FR-71, G-8).

**Approach:** Add the shared analyst output schema (basis-labelled Statements, Signals, suspected injections, no confidence field), the RAID rubric as a product Skill, the Risk Analyst prompt file, code-selected inputs (NFR-7), and a pure domain function that turns the analyst's proposal into scored Risks, Risk IDs, Escalations and Signals. Wire it as an agent step through the Story 3.2 step runner and show it in the RAID section of the Run Report.

## Boundaries & Constraints

**Always:**
- Code computes every Risk Score, level, any-5 lift, range, "DM to decide", evidence strength and Escalation with `domain/risk.py` and `risk_matrix`; the model proposes only likelihood and impact (1–5) with anchors and reasons (G-8).
- Every Statement (Signal reason, RAID entry description, rating reason, RAG reason) has a required `basis` of `fact`, `inference` or `hypothesis`; `fact` with no Citation fails validation; the page shows the label next to the statement.
- Each rating names one anchor per value it gives (`L1`–`L5`, `I1`–`I5`); an anchor for another value fails validation. A range needs the evidence that would settle it.
- Where a Risk is anchored to a Milestone, code computes impact from the data (`assess_impact`); the analyst's impact is used only where it is higher, and then both values and the analyst's reason are kept.
- Each Risk becomes a category 5 Signal; its code-assigned `signal_id` is the Risk ID (AD-16). A Risk whose level (or the top of its level range) is Critical is a proposed Escalation.
- The prompt says that marked source text is data, not instructions; inputs are sent as one JSON document.
- Prompt and Skill files hold no storyline-specific strings from either answer key; a CI test names file and string.

**Never:**
- No confidence, probability or percentage field in any analyst schema.
- No source-text marking (Story 3.4), no parallel analysts, cross-week Risk linking, merge into the stored Signals or verification gate (Stories 3.8, 3.9).
- No real model call or API key in tests; the default CLI run stays code-only (no agent step unless passed in).
- Never approve the anchor texts or impact thresholds on the owner's behalf.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Point Risk | L4/I3, no Milestone | Risk Score 12, Elevated, anchors L4, I3 | — |
| Range | likelihood 3–4, impact 4 | score 12–16, Elevated to High, "DM to decide" | range without settling evidence: validation error |
| Code impact higher | Milestone delay gives impact 4, analyst says 2 | impact 4 from data, analyst value not used | — |
| Analyst impact higher | code 2, analyst 4 with reason | impact 4, both values and the reason shown | — |
| Critical | 5×5 | Critical, proposed Escalation | — |
| Bad basis | `fact` with no Citation | output invalid | LLMCallError → step `failed`, RAID notes it |
| Analyst did not complete | step failed / not run / cap | code Signals still shown, one note names the status | — |

</intent-contract>

## Code Map

- `src/delivery_contracts/signals.py` -- `Citation` union, `SignalProposal`; reuse in the schema.
- `src/delivery_contracts/answer_key.py` -- `SignalAnchors`, `SignalCategory.RISK_AND_STATUS`, `RiskLevel`, `RagStatus`, `RagSubjectType`.
- `src/delivery_contracts/program_config.py:141-260` -- `ScaleValue`, `ImpactAnchors`, `RiskMatrix`; `ProgramConfig` gets `analyst_inputs`.
- `src/delivery_contracts/model_roles.py` -- risk_analyst gets `skills=("raid-rubric",)`.
- `src/delivery_copilot/domain/risk.py` -- `score_risk`, `score_risk_range`, `RatingRange`, `assess_impact`, `ImpactConsequence`, `evidence_strength`.
- `src/delivery_copilot/domain/compute_raid.py:47-70` -- how a Milestone's delay, penalty, bonus and `contract_value.program` give an `ImpactConsequence`; share it, do not copy it.
- `src/delivery_copilot/domain/signals.py:68` -- `assign_signal_id`.
- `src/delivery_copilot/domain/report_section_raid.py`, `adapters/templates/run_report/sections/raid.html.j2` -- RAID section to extend.
- `src/delivery_copilot/application/agent_steps.py` -- `AgentStep`, `AgentInputs`; outputs land in `AgentRunSummary.parts[*].output` (reached as `ReportInputs.agents`).
- `src/delivery_copilot/bootstrap/weekly_run.py:99-160` -- `run_weekly`; gains `agent_steps` and an `llm_factory` override.
- `src/delivery_copilot/agents/runtime/skills/` -- product Skills, `<name>/SKILL.md` (Story 3.1).
- `evals/answer_keys/42/answer_key.json`; `tests/mcp_delivery_data/test_variability.py:62` -- in-memory throwaway seed build.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/analyst_output.py` -- `Basis`, `Statement`, `AnalystSignal`, `SuspectedInjection`, `AnalystOutput` (shared, for 3.6/3.7) -- one schema for every analyst.
- `src/delivery_contracts/raid.py` -- `LikelihoodAnchorId`, `ImpactAnchorId`, `Rating`, `RaidType` (Risk, Issue), `RaidEntryProposal`, `RagStatusProposal`, `RiskAnalystOutput(AnalystOutput)`; signals must be category 5.
- `src/delivery_contracts/program_config.py`, `config/programs/PRG-ERP.toml` -- `AnalystInputLimits(max_work_items, max_utterances)`.
- `src/delivery_contracts/model_roles.py`, `PRG-ERP.toml` -- risk_analyst Skill `raid-rubric`.
- `src/delivery_copilot/domain/raid_rubric.py` -- anchor IDs, names and texts (approved by the owner on 2026-12-01).
- `src/delivery_copilot/agents/runtime/skills/raid-rubric/SKILL.md` -- the rubric: matrix, bands, any-5 rule, every anchor text verbatim, basis labels.
- `src/delivery_copilot/agents/prompts/risk_analyst.md`, `agents/prompts.py` -- system prompt file and its loader.
- `src/delivery_copilot/domain/risk_analyst_inputs.py` -- select relevant facts, Work Items, utterances, Assumptions, Dependencies, Milestones, Workstreams, code Signals; render as JSON with impact thresholds and omitted counts.
- `src/delivery_copilot/domain/raid_assessment.py` -- `assess_risk_analyst_output` → scored Risks, Risk IDs, Escalations, assumption Signals, RAG proposals, suspected injections.
- `src/delivery_copilot/application/risk_analyst.py` -- `risk_analyst_step()` → `AgentStep(part="risk")`.
- `src/delivery_copilot/domain/report_section_raid.py`, `raid.html.j2` -- analyst Risks, assumption Signals, RAG proposals, suspected injections, basis labels, analyst-status note.
- `src/delivery_copilot/bootstrap/weekly_run.py` -- pass-through `agent_steps`, `llm_factory`.
- `evals/leakage.py` + `tests/evals/test_prompt_leakage.py` -- forbidden strings from answer keys; scan `delivery_copilot/agents/`.
- Tests mirror each file; a bootstrap test runs week 5 with the fake model and reads the page.

**Acceptance Criteria:**
- Given a canned Risk Analyst output and week 5, when the Weekly Run runs with the Risk Analyst step and the fake LLM, then the RAID section shows each Risk's Risk ID, Risk Score or range with "DM to decide", anchors, evidence strength, basis labels and Escalation, beside the code Signals.
- Given the Risk Analyst step, when it builds its request, then the prompt is the file's text, the role has the `raid-rubric` Skill, and the user prompt holds only selected records, never the whole snapshot.
- Given any analyst output schema, when its JSON schema is listed, then no field is a confidence, probability or percentage.
- Given a prompt or Skill file with an answer-key string, when the leakage test runs, then it fails naming file and string.

## Spec Change Log

## Review Triage Log

### 2026-12-01 — Review pass
- verdicts: 43 findings — high 0, medium 11, low 27, false 5, maybe-false 0
- findings:
  - `[medium]` `[patch]` (blind) analyst Signal level chosen by the model (G-8) — `AnalystSignal.level` removed; code levels it from `contradicted_assumption_likelihood` (new config, owner approval) times impact from anchored Milestones or `unquantified_impact`.
  - `[medium]` `[patch]` (blind) utterances cut in time order despite "most relevant first" — utterances naming a selected record ID rank first.
  - `[false]` `[reject]` (blind) `omitted.work_items` undercounts — unranked items are not relevant records left out for size; `omitted` counts exactly those cut by the limit, as the prompt says.
  - `[low]` `[reject]` (blind) "Cannot assess" RAG rule missing — epics place it in Story 3.8.
  - `[medium]` `[patch]` (blind) Dependency's Milestone does not set the code impact floor — `_code_impact` also uses anchored Dependencies' Milestones.
  - `[low]` `[patch]` (blind) impact note wrong for partly lifted range — note names the effective range.
  - `[medium]` `[patch]` (blind) unchecked analyst output reaches the DM — "Not yet verified" line until Story 3.9.
  - `[medium]` `[defer]` (blind) scored Risks not persisted — merge into stored Signals is Story 3.8.
  - `[low]` `[defer]` (blind) schema failure writes no Error Log entry — pre-existing Story 3.2 runner behaviour.
  - `[false]` `[reject]` (blind) missing Speaker ID crashes input building — `Transcript` validator requires every speaker to be a participant; `status_history` and `status_by_week` have min_length 1.
  - `[low]` `[reject]` (blind) Issues get no ID; Critical analyst Signals not escalated — the AC names Risks only; Story 3.8 links Signals.
  - `[low]` `[defer]` (blind) Skill bands text can drift from configured bands — model never computes levels; send configured bands when a Program changes them.
  - `[medium]` `[defer]` (blind) analyst Risk may duplicate a code Signal on the page — merge and link is Story 3.8.
  - `[low]` `[reject]` (blind) DM request not passed to the analyst — epics place it in Story 3.8.
  - `[low]` `[patch]` (blind) leakage names matched case-sensitively — case-insensitive now.
  - `[low]` `[patch]` (blind) prompt hard-codes "ERP program" — now "delivery program".
  - `[low]` `[reject]` (blind) single-value parametrize and slice-based ordinal parser — cosmetic.
  - `[low]` `[patch]` (edge) completed part without RiskAnalystOutput gives a self-contradicting note — fixed text.
  - `[low]` `[patch]` (edge) impact note for a partly lifted range — same fix as the blind row.
  - `[low]` `[patch]` (edge) equal impact shown as "not used" — note says they match.
  - `[medium]` `[defer]` (edge) unknown Milestone ID silently skips the impact floor — record existence is the verification gate (Story 3.9).
  - `[medium]` `[defer]` (edge) fabricated anchors, Citations or RAG subjects shown — Citation existence check is Story 3.9.
  - `[low]` `[patch]` (edge) any-5 checked only at the top corner — any lifted cell now counts.
  - `[low]` `[reject]` (edge) ordinal above 999 aborts the report — unreachable at Program size.
  - `[medium]` `[patch]` (edge) utterance truncation chronological — same fix as the blind row.
  - `[false]` `[reject]` (edge) excluded Work Items not counted in `omitted` — same refutation as the blind row.
  - `[low]` `[reject]` (edge) source text not marked — Story 3.4 owns marking; wired after merging main.
  - `[low]` `[defer]` (edge) `step.build` raising crashes the run — pre-existing Story 3.2 runner; a missing prompt file is a packaging error that should fail loudly.
  - `[low]` `[patch]` (edge) normalized thousands form of a figure not checked — added.
  - `[low]` `[reject]` (edge) CLI never runs the Risk Analyst — intent defers the pipeline to Story 3.8; step is wired through the runner.
  - `[false]` `[reject]` (edge) config claims most relevant first for utterances — true after the utterance ranking patch.
  - `[low]` `[patch]` (edge) prompt calls the consequence name an anchor — reworded.
  - `[medium]` `[patch]` (verification-gap) analyst any-5 flag and page text untested — tests added.
  - `[low]` `[patch]` (verification-gap) Dependency back-link in Work Item selection untested — test added.
  - `[low]` `[patch]` (verification-gap) Drawdown anchor label untested — `anchor_pairs` test added.
  - `[low]` `[patch]` (verification-gap) completed-but-wrong-output note — same fix as the edge row.
  - `[low]` `[reject]` (intent A) step not in the CLI run — intent defers the pipeline to Story 3.8.
  - `[low]` `[patch]` (intent B) basis rule only at contract level; run test faked the error — contract test on a JSON dict added, run test renamed to what it proves.
  - `[low]` `[reject]` (intent C) Escalation is a flag, not a record — a proposal shown to the DM satisfies the AC; review flow is Epic 5.
  - `[low]` `[reject]` (intent D) RAG coverage not enforced — the AC asks for proposals, not coverage.
  - `[medium]` `[patch]` (intent E) analyst Signal level from the model — same fix as the blind row.
  - `[false]` `[reject]` (intent F) approval doc longer than one table — the intent allows "the spec or a doc"; the doc keeps three short tables.
  - `[low]` `[reject]` (intent G) basis labels checked only somewhere on the page — section tests assert each statement's label.
- own check: anchor names differed from PRD FR-12 scale names — renamed (patch).

## Design Notes

- Anchors: `L<n>`/`I<n>` IDs, one per value in the rating; code checks they match. Texts live in `domain/raid_rubric.py` and a test checks the Skill holds each verbatim, so the page and the Skill cannot drift. Impact anchors name the measurable consequence; thresholds come from config and are sent in the user prompt (no figures in the Skill).
- Effective impact with a code value `c`: `low' = max(low, c)`, `high' = max(high, c)`; analyst "raised" when `high > c`.
- A Signal needs one level: a ranged Risk's Signal takes the top of its level range; the page shows the range.
- Risk IDs continue after the highest ordinal of this week's code Signals; Story 3.8 moves this into merge and links across weeks.
- Owner approval: anchor texts and impact thresholds go to Hanna in `docs/raid-rubric-approval.md`; the story is not `done` until she approves.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run lint-imports` -- expected: clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- expected: all pass, coverage thresholds hold

## Owner review

On 2026-12-01 the owner approved the anchor texts, the impact thresholds and the contradicted-assumption likelihood of 4, choosing "Approve all (Recommended)"; the texts are unchanged. Full texts: [raid-rubric-approval.md](../../docs/raid-rubric-approval.md).

| What | Approved value |
|---|---|
| Likelihood 1 Rarely | Nothing cited shows the cause starting. |
| Likelihood 2 Unlikely | One source mentions it as possible; nothing shows it developing. |
| Likelihood 3 Moderate | The cause is developing (behind or at risk, or raised in a meeting), nothing blocked yet. |
| Likelihood 4 Likely | Already observed: something Blocked, an Assumption Invalidated, or the same slip from two sources. |
| Likelihood 5 Almost Certain | Under way, and nothing planned would stop it in time. |
| Impact 1 Insignificant | Below every impact-2 threshold. |
| Impact 2–4 Minor / Significant / Major | Reaches that level's threshold on at least one consequence. |
| Impact 5 Severe | Reaches the impact-5 threshold, or a contractual Milestone cannot be met at all. |
| Delay thresholds (impact 2/3/4/5) | 1 / 5 / 10 / 20 calendar days late on a Milestone |
| Cost exposure thresholds | 1% / 3% / 5% / 10% of the Workstream budget |
| Milestone money thresholds | 0.25% / 0.5% / 1% / 2.5% of the contract value |
| Likelihood code gives an analyst's Signal | 4 (Likely) |

## Auto Run Result

Status: done
Owner approval of the RAID anchor texts, impact thresholds and `contradicted_assumption_likelihood` recorded 2026-12-01.

**Summary:** Shared analyst output schema (basis-labelled Statements, Signals without levels, suspected injections, no confidence field); RAID rubric Skill and Risk Analyst prompt as files; code-selected inputs as one JSON document; code scores the analyst's likelihood and impact (Risk Score, ranges, "DM to decide", any-5, impact from data, evidence strength, Escalation, Risk IDs as category 5 Signal IDs); Risk Analyst agent step through the Story 3.2 runner; RAID section shows it with basis labels; CI leakage check over prompt and Skill files.

**Files:** contracts `analyst_output.py`, `raid.py`, `program_config.py`, `model_roles.py`; domain `raid_rubric.py`, `risk_analyst_inputs.py`, `raid_assessment.py`, `raid_analyst_view.py`, `report_section_raid.py`, `compute_raid.py` (shared Milestone consequence); agents `prompts.py`, `prompts/risk_analyst.md`, `runtime/skills/raid-rubric/SKILL.md`; application `risk_analyst.py`; bootstrap `weekly_run.py`; template `raid.html.j2`; `evals/leakage.py`; config `PRG-ERP.toml`; docs `raid-rubric-approval.md`, `run-report-sections.md`; tests for each.

**Review:** 43 findings — 21 patched (medium 7, low 14, counted by entry), 6 deferred (frontmatter), 16 rejected with reasons in the triage log. Follow-up review recommended: true — two or more medium entries were patched; the unverified risk is the new Signal-level rule and utterance ranking, checked only by unit tests.

**Verification:** ruff format/check clean, mypy strict clean (268 files), lint-imports 11 kept, pytest 2744 passed (99.37% coverage), `GITHUB_ACTIONS=true` pytest 2744 passed.

**Residual risks:** Citation unions not tried against a live structured-output call; analyst Risks are not yet stored or linked across weeks (Story 3.8).
