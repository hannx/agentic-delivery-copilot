---
title: 'Story 5.3: Pack writer drafts the slides by the SteerCo guideline'
type: 'feature'
created: '2026-12-03'
status: 'ready-for-dev'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/steerco-visual-standard.md'
  - '{project-root}/docs/engineering-guidelines.md'
warnings: [oversized]
deferred: []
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

## Design Notes

Two calls make the stop rule real: the core is a self-sufficient draft; the rest is an add-on that can fail or be cut. The rest call receives the core JSON so the story stays consistent. Speaker notes stay in `PackDraft` (5.7 renders them). `PreviousAction` rows will be recorded at finalisation by 5.7; this story adds the table and read.

## Verification

**Commands:**
- `uv run ruff format --check`, `uv run ruff check`, `uv run mypy`, `uv run lint-imports` -- clean.
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- pass, coverage holds.
