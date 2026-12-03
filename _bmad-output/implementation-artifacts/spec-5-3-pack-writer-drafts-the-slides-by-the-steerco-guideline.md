---
title: 'Story 5.3: Pack writer drafts the slides by the SteerCo guideline'
type: 'feature'
created: '2026-12-03'
status: 'done'
baseline_revision: '87f1533f0ec3f325d122ed6502fa805c1dba9bce'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/steerco-visual-standard.md'
  - '{project-root}/docs/engineering-guidelines.md'
warnings: [oversized]
deferred:
  - summary: >-
      Pack text and notes do not yet pass the Claim, people, number (raw digits) and client-safe (internal fact token) checks.
    evidence: |-
      check_pack_fact_tokens only asks whether a token is in the registry; an internal fact token or a typed digit passes. The model sees only client-safe facts, so a leak needs it to guess an internal fact ID. The intent puts the client-safe and number checks on the pack in Story 5.5, whose verification gate also runs the Claim and people checks on the pack.
    location: >-
      src/delivery_copilot/domain/pack_draft.py (check_pack_fact_tokens)
    severity: medium
  - summary: >-
      A failed rest call is only logged; no Error Log entry is written and the draft does not say why the slides are placeholders.
    evidence: |-
      write_steerco_pack catches LLMCallError and logs a warning; PackDraft.cut_slides looks the same for core_only and a failure. Writing the Error Log needs the run ID and ErrorLogPort, which come when the Pack writer is wired into a run (no wiring in this story).
    location: >-
      src/delivery_copilot/application/pack_writer.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** Story 5.2 renders a structured `SteercoPack`, but nothing drafts one: the DM has no slide text written to the SteerCo writing rules (FR-19, FR-22), no presenting notes (FR-20) and no list of what she still has to fill in.

**Approach:** A `steerco-guideline` Skill and a `pack_writer` prompt file drive the Pack writer role (Opus 5.5) through `LLMPort` in two structured calls: first the core slides (stop rule), then the rest, each with a Pydantic output schema. Code assembles 5.2's `SteercoPack` from them, puts in what must not come from the model (previous actions from state, the Benefits and KPIs placeholder), and computes the open-items list and the fact-token check.

## Boundaries & Constraints

**Always:** The model sees only client-safe facts (ID, value text, unit), never internal ones; numbers reach the pack only as `[[fact:<id>]]` tokens and code checks every token resolves in the Fact Registry. RAG Status, Risk Score and CR Candidate status stay out of the pack (5.2 looks them up); the model sees effective values (after Overrides) and skips Signals dismissed as false positive. Signal descriptions reach the prompt marked untrusted; the system prompt ends with the untrusted-data rule. Previous actions are copied by code from the last final pack's action list in state (empty in week 1); the model never writes them. Benefits and KPIs is a code placeholder slide (no source data exists). Open items are computed by code: every bracketed placeholder in pack text and notes, a missing risk or decision owner, an unresolved fact token, an ID not among the effective state's Review Items, an action title over 15 words. The core call runs first and alone makes a complete core (Executive summary, Decisions with detail notes, Milestones, Risks, Change requests, Cover notes); if the rest call fails or is skipped, the non-core slides become code placeholders listed as open items and the pack still renders. Tests use only `FakeLLM`.

**Never:** No real model or network call in tests; no API key read. No cover message (5.4), no client-safe or number check on the pack (5.5), no edits (5.6), no readiness checks, speaker-notes rendering or send copy (5.7), no CLI command or Weekly Run wiring (the epics give 5.3 none). No change to 5.2's pack model, deck builder or renderer behaviour. No personal skill from outside the repository is read or copied.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Full draft | core + rest outputs | `PackDraft` with assembled pack, notes for every slide but Read-back, open items, passed token check | none |
| Week 1 | no final run before the week | `previous_actions` empty | none |
| Later week | a final run before the week with recorded actions | those actions, in order, on the pack | none |
| Rest call fails | rest call raises `LLMError` | core intact; Budget, Actions, Appendix titles/claims and their notes are placeholders listed as open items; `cut_slides` names them | logged warning, no raise |
| Core only | `core_only=True` | one call; same placeholders as above | none |
| Core call fails | core raises `LLMError` | error propagates | caller handles |
| Unknown fact token | `[[fact:x.y]]` not in registry | failed check `pack_fact_tokens` (`number_mismatch`) naming it; open item | none |
| Missing owner | `RiskRow.owner` or `Decision.owner` None | open item `[Owner]` with location | none |
| Notes count mismatch | decision detail notes ≠ decisions | schema validation error (model output rejected) | `ValidationError` |
| Unknown subject ID | RAG/Risk/CR ID not a Review Item | open item naming the ID | none |

</intent-contract>

## Code Map

- `src/delivery_contracts/steerco_pack.py` -- 5.2's `SteercoPack` and parts; reused unchanged.
- `src/delivery_copilot/domain/steerco_deck.py`, `steerco_deck_values.py` (`BRACKETED`, `deck_date`, `OWNER_PLACEHOLDER`) -- deck builder; e2e target with `PptxSteercoRenderer`.
- `scripts/sample_steerco_pack.py` -- `sample_registry`, `sample_state`, `CONTEXT`: reusable fixtures for the e2e test.
- `src/delivery_copilot/application/risk_analyst.py` -- request pattern (`load_prompt`, `with_untrusted_data_rule`, `LLMRequest`).
- `src/delivery_copilot/domain/finance_analyst_inputs.py` -- JSON input pattern (`resolve_fact`, `json.dumps(indent=2)`).
- `src/delivery_copilot/domain/untrusted_text.py` -- `mark_untrusted`.
- `src/delivery_copilot/domain/number_checks.py` -- `split_fact_tokens`, `FactRef`, `FACT_TOKEN`.
- `src/delivery_copilot/domain/checks.py` -- `CheckResult`.
- `src/delivery_copilot/domain/overrides.py:437-497` -- `EffectiveState`, `FALSE_POSITIVE_TEXT`.
- `src/delivery_copilot/adapters/llm_fake.py` -- `FakeLLM(canned={role: [...]})`, `.requests`.
- `src/delivery_contracts/model_roles.py` -- `DEFAULT_MODEL_ROLES` pack_writer (add Skill); tests in `tests/delivery_contracts/test_model_roles.py`.
- `config/programs/PRG-ERP.toml` -- `[model_roles.roles.pack_writer]` skills.
- `src/delivery_copilot/agents/runtime/skills/` -- product plugin Skills (`copilot-agents`); `tests/delivery_copilot/agents/test_raid_rubric_skill.py` pattern.
- `src/delivery_copilot/ports/state.py`, `adapters/state_sqlite.py`, `adapters/state_migrations/` -- append-only state; `latest_final_before`.
- `README.md:173` -- Skills row says the guideline is not built.

## Tasks & Acceptance

**Execution:**
- `src/delivery_copilot/agents/runtime/skills/steerco-guideline/SKILL.md` -- the guideline from FR-18–FR-22, epics and visual standard, "Draft for owner review" at top.
- `src/delivery_contracts/model_roles.py`, `config/programs/PRG-ERP.toml`, `README.md` -- pack_writer gets `skills=("steerco-guideline",)`.
- `src/delivery_contracts/pack_writer.py` -- `NoteSentences` (1–3), `CoreNotes`, `RestNotes`, `PackCoreOutput` (validates one detail note per decision), `PackRestOutput`.
- `src/delivery_copilot/agents/prompts/pack_writer.md` -- the prompt (both parts).
- `src/delivery_copilot/domain/pack_writer_inputs.py` -- `PackWriterInputs`, `render_pack_writer_inputs(inputs, part, core=None)`.
- `src/delivery_copilot/domain/pack_draft.py` -- `SlideKey`, `PackDraft`, `OpenItem`, `assemble_pack_draft`, `check_pack_fact_tokens`, `pack_open_items`.
- `src/delivery_copilot/application/pack_writer.py` -- requests and `write_steerco_pack(llm, inputs, *, core_only=False, max_budget_usd=None)`; `previous_pack_actions(state, program_id, week)`.
- `src/delivery_copilot/ports/state.py`, `adapters/state_sqlite.py`, `adapters/state_migrations/0005_pack_actions.sql` -- `PackActionsStatePort` with `record_pack_actions(record, actions)` and `last_final_pack_actions(program_id, week)`; append-only.
- tests mirroring each file, plus `tests/delivery_copilot/application/test_pack_writer_e2e.py` (fake writer → `build_deck` → renderer → reopened titles and text).

**Acceptance Criteria:**
- Given the Pack writer role, when its request is built, then it uses role `pack_writer` (Opus 5.5 in config with the `steerco-guideline` Skill), the `pack_writer` prompt file ending with the untrusted-data rule, and inputs holding only client-safe facts and non-dismissed Review Items with effective values.
- Given canned core and rest outputs, when `write_steerco_pack` runs, then the core request goes first, the pack has the model's titles, decisions, risks, milestones and CRs, code's previous actions and Benefits placeholder, notes of 1–3 sentences per slide, and code-computed open items.
- Given a drafted pack, when it goes through `build_deck` and `PptxSteercoRenderer`, then the file reopens with FR-18 titles in order, resolved fact values and the placeholders shown.

## Spec Change Log

## Review Triage Log

### 2026-12-03 — Review pass
- verdicts: 38 findings — high 0, medium 6, low 15, false 17, maybe-false 0
- findings:
  - `[low]` `[defer]` (blind) Internal fact token passes the token check — real but the client-safe check on the pack is Story 5.5 (intent excludes it); the model only sees client-safe facts; deferred with the check group.
  - `[low]` `[reject]` (blind) No raw-digit check on pack text — the number check on the pack is Story 5.5, excluded by the intent.
  - `[medium]` `[defer]` (blind) Pack text skips the Claim and people checks — the verification gate on the pack is Story 5.5; deferred, see frontmatter.
  - `[medium]` `[patch]` (blind) Dismissed IDs in the pack not flagged — `known` now excludes dismissed Signal IDs; tested with SIG-005-003 as a risk_id.
  - `[medium]` `[patch]` (blind) Spend cap passed whole to both calls — each call now gets half the cap; tested.
  - `[medium]` `[defer]` (blind) Failed rest call recorded only in the log — needs run ID and ErrorLogPort from wiring; deferred, see frontmatter.
  - `[low]` `[patch]` (blind) Empty action list bypasses the already-recorded guard — an unrecorded run now raises StateError even for an empty list; empty records nothing (documented); tested.
  - `[false]` `[reject]` (blind) Previous actions silently vanish when the last final run has none recorded — nothing records actions before Story 5.7, so empty is the correct previous-actions list; a run finalised with a pack will have them.
  - `[low]` `[patch]` (blind) Owner-less previous action not an open item — PreviousAction added to the owner check; tested.
  - `[false]` `[reject]` (blind) Title "one sentence / no full stop" not checked — style rules on titles are Story 5.7 readiness checks (intent excludes); word-count part patched below.
  - `[low]` `[reject]` (blind) `_FACT_ID` copies the FactId pattern — deriving it from an Annotated constraint adds code; the two are the same today and a contract change would fail the malformed-token tests.
  - `[low]` `[reject]` (blind) Note limit counts items, not sentences — the schema caps items at three and the prompt asks for one sentence per item; splitting sentences in code adds a parser for a cosmetic gain.
  - `[low]` `[patch]` (blind) Core-slide lists disagree — README now names the Cover notes; the Skill lists the PRD's core slides (Agenda notes come with the core call only for convenience).
  - `[false]` `[reject]` (blind) Skill and prompt state the number rule differently — both forbid typed numbers and invented dates; meeting date and as-of are inputs the model may quote.
  - `[low]` `[patch]` (blind) Previous action owner not marked untrusted — now marked; tested. The string compare for dismissals matches 5.2's `false_positive` and is kept.
  - `[false]` `[reject]` (blind) Weak tests — the asserted counts are exact expected values; client-safe filtering is tested on the rendered input; the leak case belongs to Story 5.5.
  - `[low]` `[patch]` (blind) `previous_pack_actions` unused, README silent — README now says the list is read from state but recorded only once Story 5.7 finalises a pack.
  - `[medium]` `[patch]` (verification gap) Committed config's Pack writer Skill never asserted — test added in test_program_config (Skill setting and SKILL.md present).
  - `[medium]` `[patch]` (verification gap, other) Dismissed Risk not flagged — same root cause as the blind finding; patched there.
  - `[low]` `[patch]` (verification gap, other) Empty action list does not raise — same root cause as the blind finding; patched there.
  - `[low]` `[patch]` (edge) PreviousAction owner None — same as blind; patched.
  - `[medium]` `[patch]` (edge) Dismissed IDs accepted — same as blind; patched.
  - `[low]` `[reject]` (edge) Raw digits pass — Story 5.5 number check.
  - `[low]` `[reject]` (edge) Half-formed token `[[fact:x]` — it is caught by the bracket scan and listed as an open item, so the DM sees it; a second token grammar adds parsing for a rare model error.
  - `[low]` `[patch]` (edge) Malformed token with spaces overcounts title words — words counted after replacing each fact token with one word; tested.
  - `[low]` `[patch]` (edge) Empty action list for an unrecorded run — same as blind; patched.
  - `[false]` `[reject]` (edge) Last final run without recorded actions — same refutation as the blind finding.
  - `[medium]` `[patch]` (edge) Spend cap doubled — same as blind; patched.
  - `[medium]` `[patch]` (edge) Rest call swallows LLMConfigError and ReplayMissError — now catches only LLMCallError; replay miss propagates (tested).
  - `[false]` `[reject]` (intent) Inputs are a parameter, not built from a stored run — the intent names no wiring and forbids the CLI; the writer takes the gated Signals and effective state as arguments.
  - `[false]` `[reject]` (intent) Content properties shown only on canned output — inherent to the fake-only test rule in the intent; rules live in the Skill and prompt, tested by content.
  - `[false]` `[reject]` (intent) Open items are bracket-driven — every field that can be missing in the schema is optional only for owners (listed) and asks ("For awareness" by design); other fields are required by Pydantic.
  - `[false]` `[reject]` (intent) Token check reports but does not gate — the intent asks that code check it; gating is the readiness check of Story 5.7.
  - `[false]` `[reject]` (intent) Notes not in the .pptx — rendering notes is Story 5.7 (intent excludes readiness and send copy; the epic gives notes rendering to 5.7).
  - `[false]` `[reject]` (intent) Nothing records the actions list — recording happens at finalisation (Story 5.7); the read and table exist and are tested.
  - `[false]` `[reject]` (intent) Benefits always a placeholder — no source dataset has benefits or KPIs, so the example in the intent is the only such slide.
  - `[low]` `[patch]` (intent) Skill header names FR-21 — status line now names FR-18 to FR-20 and FR-22 as the story cites them.
  - `[false]` `[reject]` (intent) Skill loading tested only at config level — the runtime-skills test now asserts `copilot-agents:steerco-guideline` loads.

## Design Notes

Two calls make the stop rule real: the core is a self-sufficient draft; the rest is an add-on that can fail or be cut. The rest call receives the core JSON so the story stays consistent. Speaker notes stay in `PackDraft` (5.7 renders them). `PreviousAction` rows will be recorded at finalisation by 5.7; this story adds the table and read.

## Verification

**Commands:**
- `uv run ruff format --check`, `uv run ruff check`, `uv run mypy`, `uv run lint-imports` -- clean.
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- pass, coverage holds.

## Auto Run Result

Status: done

**Summary:** The Pack writer drafts the SteerCo Pack through LLMPort on the Pack writer role (Opus 5.5) with a new `steerco-guideline` Skill (marked "Draft for owner review") and a `pack_writer` prompt file. It makes two structured calls: the core first (Executive summary, Decisions with a detail note per decision, Milestones, Risks, Change requests, Cover and Agenda notes), then Budget, Actions and Appendix with the core as context. If the second call fails or is skipped, those slides become placeholders and the core still renders (stop rule). The model sees only client-safe facts, effective values after Overrides, gated Signals (descriptions marked untrusted) and no dismissed items. Code assembles 5.2's `SteercoPack`, places the previous actions from state and the Benefits and KPIs placeholder, and computes the open items (bracketed placeholders, missing owners, unresolved fact tokens, IDs not among the Review Items, titles over 15 words) and the fact-token check. A new append-only `pack_actions` table holds a final pack's action list (recorded by Story 5.7). An end-to-end test runs the fake writer through `build_deck` and the pptx renderer.

**Files:**
- `src/delivery_copilot/agents/runtime/skills/steerco-guideline/SKILL.md` -- the guideline Skill (draft for owner review).
- `src/delivery_contracts/model_roles.py`, `config/programs/PRG-ERP.toml` -- Pack writer gets the Skill.
- `src/delivery_contracts/pack_writer.py` -- the two output schemas and notes.
- `src/delivery_copilot/agents/prompts/pack_writer.md` -- the prompt.
- `src/delivery_copilot/domain/pack_writer_inputs.py` -- the model's JSON inputs.
- `src/delivery_copilot/domain/pack_draft.py` -- assembly, notes, open items, fact-token check.
- `src/delivery_copilot/application/pack_writer.py` -- the two calls, stop rule, previous actions read.
- `src/delivery_copilot/ports/state.py`, `adapters/state_sqlite.py`, `adapters/state_migrations/0005_pack_actions.sql` -- the pack action list in state.
- `scripts/sample_pack_draft.py` -- owner demo with a fake model, writes `out/steerco-draft.pptx`.
- `README.md` -- Pack writer, Skill and demo.
- tests for each, including `tests/delivery_copilot/application/test_pack_writer_e2e.py`.

**Review:** 38 findings (high 0, medium 6, low 15, false 17). Patched entries: medium 4 (dismissed IDs, spend cap split, rest-call error scope, committed-config Skill test), low 7 (empty action list, owner-less previous action, title word count, owner marked untrusted, README core list and recording note, Skill header). Deferred 2 (medium): Claim, people, number and client-safe checks on the pack (Story 5.5); Error Log entry for a failed rest call (needs run wiring). Rejected the rest with reasons in the triage log.

**Follow-up review recommended: true.** Four medium entries were patched in one pass. Unverified risk: the prompt and Skill have never met a real model, so whether Opus follows the fact-token, placeholder and two-part rules is untested until the owner runs a real call or an eval.

**Verification:** ruff format/check clean; mypy strict clean (468 files); lint-imports 11 kept; pytest 4167 passed, 99.48% coverage; `GITHUB_ACTIONS=true` pytest 4167 passed; slow 2 passed; `git grep /Users/hanna HEAD` empty.

**Residual risks:** no real-model run; previous actions stay empty until Story 5.7 records them; the Pack writer is not wired into the Weekly Run; speaker notes are held in the draft until Story 5.7 renders them.
