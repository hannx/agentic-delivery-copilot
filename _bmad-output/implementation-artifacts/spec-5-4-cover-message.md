---
title: 'Story 5.4: Cover message'
type: 'feature'
created: '2026-12-03'
status: 'in-progress'
baseline_revision: '51cba54f760999d2562f338fa3fb036079b13fc2'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: [oversized]
deferred: []
---

<intent-contract>

## Intent

**Problem:** The Pack writer (Story 5.3) drafts the SteerCo Pack, but the DM has no cover message to send with it: FR-21 asks for a plain-text note with a 3-bullet Executive Summary that uses the same figures and statuses as the Executive summary slide.

**Approach:** A third Pack writer call (role `pack_writer`, through `LLMPort`, own spend cap, new `cover_message` prompt file) drafts three bullets from a drafted pack's Executive summary, decisions and risk asks. Code adds the statuses (the Executive summary's RAG subjects with their effective values), resolves fact tokens into one plain-text string, lists placeholders as open items, and checks that the bullets use only the slide's fact tokens, no typed digits and no RAG words.

## Boundaries & Constraints

**Always:** Bullets carry numbers only as `[[fact:<id>]]` tokens, each one of the Executive summary slide's tokens (title and Claims). Statuses come only from code: the subjects are exactly the slide's `rag_subject_ids`, in slide order, each with its effective value after Overrides (uppercase, as on the slide; unknown ID shows `[Status]`). The plain text is one string (`CoverMessage.text`) easy to hand to Story 5.5's checks; the bullets with tokens stay available too. Pack text sent to the model is marked untrusted; the system prompt ends with the untrusted-data rule. Inputs hold only client-safe facts, and only those on the slide. Tests use only `FakeLLM`.

**Never:** No client-safe or number check against source values (5.5), no revise loop, no Error Log writing, no CLI or Weekly Run wiring, no change to `pack_writer.py`, `pack_draft.py` or the pack model. No Citations in the cover message (it goes to the client). No original-value review note in the text (the note is sent as is). No real model, network or API key.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Happy path | drafted sample pack + canned bullets | text: intro line with program and meeting date, "Executive Summary", three labelled bullets, statuses `Integrations: AMBER; Finance: GREEN; Testing: AMBER` in bullet 1, tokens resolved; check passed | none |
| Token not on slide | bullet uses a registered fact absent from the slide | check `cover_message_matches_summary` fails (`number_mismatch`) naming the fact ID and bullet | none |
| Typed digit | bullet text holds `3 weeks` outside a token | check fails naming the bullet | none |
| RAG word | bullet says "we are Green" | check fails: statuses come from code | none |
| Unknown token | token not in registry | text shows `[Missing figure]`; open item | none |
| Placeholder | bullet holds `[Owner]` | open item with bullet location | none |
| No RAG subjects | slide has none | bullet 1 without a status line | none |
| Call fails | `LLMError` | propagates | caller handles |

</intent-contract>

## Code Map

- `src/delivery_contracts/steerco_pack.py` -- `ExecutiveSummary` (title, claims, `rag_subject_ids`), `Decision`, `RiskRow.ask`; read only.
- `src/delivery_copilot/domain/pack_draft.py` -- `PackDraft`, `OpenItem`; reuse `OpenItem`; do not edit.
- `src/delivery_copilot/domain/pack_writer_inputs.py` -- `PackWriterInputs` (program name, meeting date, registry, state), `Json`, JSON pattern; reuse.
- `src/delivery_copilot/application/pack_writer.py` -- request pattern (`load_prompt`, `with_untrusted_data_rule`, `LLMRequest`, role); do not edit (5.5 changes it).
- `src/delivery_copilot/domain/number_checks.py` -- `FACT_TOKEN`, `split_fact_tokens`, `FactRef`.
- `src/delivery_copilot/domain/steerco_deck_values.py` -- `BRACKETED`, `MISSING_FIGURE`, `STATUS_PLACEHOLDER`, `deck_date`; `DeckValues.rag` (uppercase effective value).
- `src/delivery_copilot/domain/facts.py:109` -- `resolve_fact`.
- `src/delivery_copilot/domain/untrusted_text.py` -- `mark_untrusted`.
- `src/delivery_copilot/domain/checks.py` -- `CheckResult`.
- `src/delivery_copilot/adapters/llm_fake.py` -- `FakeLLM`.
- `scripts/sample_pack_draft.py`, `scripts/sample_steerco_pack.py` -- sample draft and fixtures; `tests/scripts/test_sample_pack_draft.py`.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/cover_message.py` -- `CoverMessageOutput(on_plan, business_help, approvals)`, each `Text`.
- `src/delivery_copilot/agents/prompts/cover_message.md` -- the prompt.
- `src/delivery_copilot/domain/cover_message_inputs.py` -- `render_cover_message_inputs(inputs, pack)`: JSON with program, meeting date, slide facts, slide title/claims (marked), statuses, decisions (question, approval, deadline; marked), risk asks (marked).
- `src/delivery_copilot/domain/cover_message.py` -- `CoverMessage`, `SubjectStatus`, `assemble_cover_message`, `check_cover_message_matches_summary`, `cover_message_open_items`.
- `src/delivery_copilot/application/cover_message_writer.py` -- `build_cover_message_request`, `write_cover_message(llm, inputs, draft, *, max_budget_usd=None)`.
- `scripts/sample_pack_draft.py` -- canned bullets; prints the cover message and its check.
- tests mirroring each file; `README.md` and `src/delivery_copilot/agents/prompts` list if any.

**Acceptance Criteria:**
- Given a drafted pack, when the cover message is drafted, then the request uses role `pack_writer`, the `cover_message` prompt ending with the untrusted-data rule, the given spend cap, and inputs built from the pack; the result has three bullets in order (on plan, business help, approvals).
- Given the drafted message, when it is checked, then code confirms its fact tokens are the slide's and its statuses are the slide's subjects with effective values.
- Given `uv run python scripts/sample_pack_draft.py`, then the output ends with the plain-text cover message and "Cover message check passed".

## Spec Change Log

## Review Triage Log

## Design Notes

Plain text shape (sample):

```
SteerCo Pack for <program>: meeting on 08 Dec 2026

Executive Summary
- Where we are on plan: Integrations: AMBER; Finance: GREEN; Testing: AMBER. <bullet>
- Where we need your help: <bullet>
- For approval at the meeting: <bullet>
```

Statuses by construction, plus a RAG-word guard, make "same statuses" checkable. The token rule is a subset rule: the note may use fewer figures than the slide, never others.

## Verification

**Commands:**
- `uv run ruff format --check`, `uv run ruff check`, `uv run mypy`, `uv run lint-imports` -- clean.
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- pass, coverage holds.
