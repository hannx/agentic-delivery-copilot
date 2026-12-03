---
title: 'Story 5.4: Cover message'
type: 'feature'
created: '2026-12-03'
status: 'done'
baseline_revision: '51cba54f760999d2562f338fa3fb036079b13fc2'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: [oversized]
deferred:
  - summary: >-
      Numbers written as words ("two weeks") pass the cover message check.
    evidence: |-
      The digit rule sees only decimal digits, like the analysts' no_literal_numbers check, whose documented limit is the same; the prompt forbids number words. Every numeric token in the cover message is Story 5.5's number check.
    location: >-
      src/delivery_copilot/domain/cover_message.py (_text_problems)
    severity: medium
  - summary: >-
      Fact values show unrounded, e.g. "1.5000 weeks", in the client-facing plain text.
    evidence: |-
      The cover message reuses resolve_fact text, the same formatting the deck already shows; the rounding of duration facts is pre-existing and not caused by this story.
    location: >-
      src/delivery_copilot/domain/facts.py (format_value)
    severity: medium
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

### 2026-12-03 — Review pass
- verdicts: 30 findings — high 0, medium 9, low 16, false 5, maybe-false 0
- findings:
  - `[low]` `[patch]` (verification gap) Decision values sent to the model never asserted — test now asserts the first decision's marked question and approval exactly.
  - `[low]` `[patch]` (verification gap, other) Status comparison cannot fail inside assemble_cover_message — docstrings now say statuses are the slide's by construction; the check guards RAG words and caller-passed statuses.
  - `[medium]` `[patch]` (blind) Internal or unregistered slide fact passes the figure check — allowed set is now the slide's registered client-safe facts, one helper shared with the inputs; tested.
  - `[low]` `[patch]` (blind) Circular status check — same root as above; docstrings narrowed.
  - `[medium]` `[defer]` (blind) Number words pass — documented limit of the digit checks; Story 5.5's number check; see frontmatter.
  - `[low]` `[reject]` (blind) Names with digits (S/4HANA, Wave 2) fail — the DM edits the draft; an allow-list adds config surface for a rare case.
  - `[low]` `[reject]` (blind) Every failure typed number_mismatch — ErrorType is the fixed AD-17 enum shared with 5.5; no closer type exists, adding one changes a contract.
  - `[medium]` `[patch]` (blind) Deadline sent though digits are forbidden — deadline dropped from inputs and prompt.
  - `[low]` `[patch]` (blind) No guidance with no decisions or asks — prompt now says what to write.
  - `[low]` `[reject]` (blind) One sentence per bullet not enforced — a sentence counter adds code for a style rule the DM sees at review.
  - `[low]` `[patch]` (blind) BULLET_LABELS not tied to the output model — test asserts keys equal the model fields in order.
  - `[medium]` `[defer]` (blind) "1.5000 weeks" in client text — pre-existing fact formatting; see frontmatter.
  - `[low]` `[patch]` (blind) README says only Workstreams; spec date and line anchor differ — README fixed; spec edits rejected (fix edits this build's spec).
  - `[low]` `[patch]` (blind) README paragraph too long — cover message now its own paragraph.
  - `[low]` `[patch]` (intent) Statuses not compared with the rendered slide — same root as the circular check; docstrings narrowed; subject_statuses mirrors DeckValues.label/rag.
  - `[false]` `[reject]` (intent) Subset vs equality of fact tokens — the note "uses" the slide's figures; requiring all of them in three one-sentence bullets is not asked; no bad outcome.
  - `[false]` `[reject]` (intent) "Action items" vs decisions — the items needing approval at the meeting are the decisions sought; previous actions need no approval.
  - `[false]` `[reject]` (intent) Separate cap vs the Pack writer's split cap — the call takes its own cap on the Pack writer role as the intent asks; write_steerco_pack is left untouched for 5.5.
  - `[low]` `[reject]` (intent) Failure paths tested only at domain level — write_cover_message only passes the output to assemble_cover_message, which is fully tested.
  - `[false]` `[reject]` (intent) Failed check not consumed anywhere — wiring and gating are excluded by the intent (5.5, coordinator).
  - `[medium]` `[patch]` (edge) Internal slide fact passes — same root as blind; patched.
  - `[low]` `[reject]` (edge) Text still resolves an off-slide value when the check fails — the failure is reported on the message; blocking is the verification gate's job (5.5).
  - `[medium]` `[patch]` (edge) Line break forges extra bullets — check fails on \n or \r; tested.
  - `[medium]` `[defer]` (edge) Number words — same as blind; deferred.
  - `[low]` `[patch]` (edge) Half-formed token passes the check — leftover `[[fact:` is malformed; tested.
  - `[medium]` `[patch]` (edge) Unregistered slide token passes — same root as internal facts; patched and tested.
  - `[medium]` `[patch]` (edge) Deadline copied fails the digit check — same as blind; patched.
  - `[false]` `[reject]` (edge) Record IDs in status labels — the labels are exactly what the slide's status table shows; an unknown subject is also an open item.
  - `[low]` `[reject]` (edge) RAG-word false positives ("green-field") — accepted: a flagged bullet only asks the DM to reword; narrowing needs a phrase grammar.
  - `[low]` `[patch]` (edge) Status comparison circular — same root; docstrings narrowed.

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

## Auto Run Result

Status: done

**Summary:** The Pack writer drafts the cover message (FR-21) with a third call through LLMPort on the `pack_writer` role, its own spend cap, and a new `cover_message` prompt ending with the untrusted-data rule. Inputs come from the drafted pack: the Executive summary's client-safe facts, title and Claims, its statuses, each decision's question and approval, and the asks of non-dismissed Risks (pack text marked untrusted, no Citations). The model returns three bullets (on plan, business help, approvals). Code puts the slide's statuses (effective values after Overrides) at the start of bullet one, resolves fact tokens, and writes the whole note as one plain-text string `CoverMessage.text` for Story 5.5. It lists placeholders, unknown statuses and unresolved tokens as open items, and the check `cover_message_matches_summary` fails on a fact not among the slide's client-safe facts, a malformed token, a typed digit, a RAG word, a line break, or statuses other than the slide's. The sample script prints the note.

**Files:**
- `src/delivery_contracts/cover_message.py` -- the three-bullet output schema.
- `src/delivery_copilot/agents/prompts/cover_message.md` -- the prompt.
- `src/delivery_copilot/domain/cover_message_inputs.py` -- the model's JSON inputs from the pack.
- `src/delivery_copilot/domain/cover_message.py` -- statuses, plain text, open items, check, assembly.
- `src/delivery_copilot/application/cover_message_writer.py` -- request and `write_cover_message`.
- `scripts/sample_pack_draft.py`, `README.md` -- the sample prints the cover message.
- tests for each.

**Review:** 30 findings (high 0, medium 9, low 16, false 5). Patched entries: medium 3 (client-safe allowed set, line breaks, deadline), low 6 (decision value test, status docstrings, no-input guidance, labels test, half token, README). Deferred 2 (medium): number words (5.5 number check), unrounded fact text (pre-existing formatting). Rejected the rest with reasons in the triage log.

**Follow-up review recommended: true.** Three medium entries were patched in one pass. Unverified risk: the prompt has never met a real model, so whether Opus keeps to the slide's fact tokens, types no digit or RAG word and writes one line per bullet is untested until a real call or eval.

**Verification:** ruff format/check clean; mypy strict clean (476 files); lint-imports 11 kept; pytest 4208 passed, 99.47% coverage; `GITHUB_ACTIONS=true` pytest 4208 passed; slow 2 passed; sample script ends with "Cover message check passed"; no local user paths in the tree.

**Residual risks:** no real-model run; not wired into the Weekly Run; the client-safe and number checks on the note come with Story 5.5; the check is reported, not gating.
