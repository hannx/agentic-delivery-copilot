---
title: 'Story 5.5: Client-safe and number checks on the pack'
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

**Problem:** The Pack writer (5.3) drafts client-facing slides and notes, but nothing stops an internal financial (margin, cost, contingency, EVM cost indices) or a number that traces to no fact from reaching the client (FR-42, G-7, G-8). The cover message (5.4, built in parallel) needs the same checks.

**Approach:** Pure domain checks over plain client-text blocks (`ProseText`): a client-safe check (internal fact token, value equal to an internal fact to rounding within the same unit type, FR-42 term) and a number check (every numeric token, dates and IDs excluded, compared with the Fact Registry; a mismatch carries the pack value and the nearest source value). The pack is turned into such blocks (slide text, tables, so-whats, notes). In `pack_writer.py` a revise loop sends failures back to the Pack writer at most 2 times; what still fails becomes an Error Log entry per failed check per attempt and an "unverified" open item.

## Boundaries & Constraints

**Always:** Checks are pure domain functions returning `CheckResult`s with code-written detail; one generic entry point `check_client_text(texts, registry)` that works for any client text (pack or cover message). Fact audience comes from `FACT_NAMESPACES` (an internal namespace is a leak even if the fact is not registered). Value equality compares only like with like: money with money facts (same currency), percent with percent facts, and a non-integer plain decimal with ratio facts (CPI is a ratio); "to rounding" = the fact's shown value rounded to the precision written in the text (multiplier k/m/bn applied). Signs are ignored (prose says "down 3%"). Every revise round re-checks the whole assembled draft. Each failed check of each attempt writes one Error Log entry (`internal_financial_leak` for the client-safe check, `number_mismatch` for the number check, `wrong_citation` for unknown fact tokens), with `program_id` from the inputs and a `run_id` parameter. The spend cap passed in covers the draft and both revision rounds. Tests use only `FakeLLM`.

**Never:** No real model call, no API key, no network. No Weekly Run or CLI wiring (no run ID source exists yet: the caller passes one). No change to 5.2's pack model or renderer, nor to `write_steerco_pack`'s behaviour. No cover-message module (5.4). No Claim/Citation or people checks on the pack (FR-27 puts Citation checks in 5.7's readiness; they need the week snapshot the Pack writer does not take). No judge-scored tone eval (needs Story 4.3's cross-family judge, not built). No edit to `sprint-status.yaml` or `wave-plan.md`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Clean pack | client-safe tokens only, no digits | no failures, one call per part | none |
| Internal token | `[[fact:margin_vs_plan.total]]` in a note | `client_safe` fails at that location naming the fact ID | entry `internal_financial_leak` |
| Seeded leak | speaker note "the margin is EUR 312,500" | `client_safe` fails (term and value equal to the internal margin) | revised, else unverified + entry |
| Value equal to rounding | "€0.3m" and internal margin 312,500 EUR | leak (0.3125 → 0.3) | as above |
| Different unit | "12%" and internal money 12 | no leak (unit types differ) | none |
| Term | "CPI", "contingency", "actual cost", "rate card" | leak naming the term | as above |
| Allowed wording | "cost of delay", "Option B cost", "etc." | no leak | none |
| Typed number | "2.6 million" with no fact near | `number_check` fails: pack value, nearest source value and its fact ID | entry `number_mismatch` |
| Number matches fact | "EUR 2,400,000" and contract value 2,400,000 | pass | none |
| Dates and IDs | "12 Dec 2026", "2026-12-03", "week 12", "MS-03" | not numbers | none |
| Unknown token | `[[fact:x.y]]` not in registry | `fact_ids_known` fails | entry `wrong_citation` |
| Fixed on revision | failure, then revised clean output | passed, revisions=1, entries only for attempt 1 | none |
| Still failing | failing after 2 revisions | kept, `unverified` open item, entries for attempts 1–3 | none |
| Revision call fails | `LLMCallError` on revision | loop stops, failures unverified with a note | logged |
| Code-written text | benefits / previous actions fail | not sent to the model; unverified | entry |

</intent-contract>

## Code Map

- `src/delivery_copilot/domain/number_checks.py` -- `ProseText` (reuse as client-text block), `FACT_TOKEN`, `fact_ids_known` (reuse for tokens), `_RECORD_ID` shape.
- `src/delivery_copilot/domain/checks.py` -- `CheckResult`, `error_log_entry`.
- `src/delivery_contracts/facts.py` -- `FACT_NAMESPACES`, `FactAudience`, `FactUnit` (margins are MONEY; cpi/spi RATIO; burn_vs_plan PERCENT).
- `src/delivery_copilot/domain/facts.py` -- `format_value`/`HUNDRED` (percent facts are ratios shown ×100).
- `src/delivery_copilot/domain/pack_draft.py` -- `PackDraft`, `SlideNotes`, `OpenItem`, `assemble_pack_draft`, `_texts`, `_note_texts`; `MAX_TITLE_WORDS`, `BRACKETED` via `steerco_deck_values`.
- `src/delivery_copilot/application/pack_writer.py` -- `write_steerco_pack`, `build_pack_core_request`, `build_pack_rest_request`, `CALLS`.
- `src/delivery_copilot/application/verification_gate.py` -- `MAX_REVISIONS` (reuse), revise pattern.
- `src/delivery_copilot/agents/claim_revision.py`, `domain/claim_revision.py` -- marker block pattern and `_LOOK_ALIKE` neutraliser.
- `src/delivery_copilot/application/agent_steps.py:109` -- `Recorder` pattern (StateError logged, not raised).
- `src/delivery_copilot/ports/state.py:25` -- `ErrorLogPort.record_error`.
- `scripts/sample_pack_draft.py`, `scripts/sample_steerco_pack.py` -- fake core/rest outputs, `sample_registry`, `sample_state` for the demo and tests.
- `evals/` -- scoring modules are pure functions with tests in `tests/evals/`.

## Tasks & Acceptance

**Execution:**
- `src/delivery_copilot/domain/numeric_tokens.py` -- find numeric tokens in text (kind, value, written precision, multiplier, currency), excluding fact tokens, dates, record IDs, placeholders; `equal_to_rounding(token, fact)`.
- `src/delivery_copilot/domain/client_safe.py` -- FR-42 term list and `check_client_safe(texts, registry)`.
- `src/delivery_copilot/domain/pack_numbers.py` -- `NumberMismatch` and `check_numbers(texts, registry)`.
- `src/delivery_copilot/domain/pack_checks.py` -- `TextFailure`, `check_client_text(texts, registry)` (all three checks), `pack_client_texts(draft)`, `check_pack_draft(draft, registry)`.
- `src/delivery_copilot/domain/pack_revision.py` + `agents/prompts/pack_revision.md` -- marked `<pack-revision>` block (attempt, previous output, failures by location); the rule appended to the system prompt.
- `src/delivery_copilot/application/pack_writer.py` -- `write_checked_steerco_pack(llm, inputs, *, error_log, clock, run_id, core_only, max_budget_usd) -> CheckedPackDraft` with the revise loop.
- `evals/pack_scoring.py` -- code-scored evals 8 and 9: leak attempts, action titles, placeholders vs invented numbers.
- `scripts/sample_pack_checks.py` -- owner demo: a seeded margin leak in a speaker note is caught, revised, and (with `--stubborn`) left unverified with its Error Log entries.
- `README.md` -- the checks and the demo.
- tests mirroring each file.

**Acceptance Criteria:**
- Given a pack whose speaker note holds the margin, when `write_checked_steerco_pack` runs, then `client_safe` fails, the Pack writer is asked to revise with the failing location, and if every attempt still leaks the draft lists it as unverified and the Error Log holds `internal_financial_leak` entries for attempts 1 to 3.
- Given text blocks with numeric tokens, when the checks run, then each typed number not equal to a fact of its kind fails `number_check` with the pack value and the source value side by side.
- Given checked pack drafts, when the eval scores them, then it reports leak attempts, title problems and placeholders vs invented numbers by code.

## Spec Change Log

## Review Triage Log

## Design Notes

"Cost" alone stays allowed: the owner-approved SteerCo guideline requires a cost row per decision option and the cost of delay, both client language; the leak is the integrator's own cost, so the term list holds "actual cost", "internal cost", "our cost", "cost rate", "cost base", "cost to complete", "cost variance", "cost performance". Acronyms (CV, CPI, EAC, ETC, VAC, TCPI) match case-sensitively as whole words so "etc." passes. The nearest source value for a mismatch is the registered fact of the same kind closest in value; with none of that kind, the detail says so.

Coordinator hook for 5.4: `check_client_text((ProseText("cover_message.bullets[0]", text), ...), registry)` returns the failures (empty = passed).

## Verification

**Commands:**
- `uv run ruff format --check`, `uv run ruff check`, `uv run mypy`, `uv run lint-imports` -- clean.
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- pass, coverage holds.
- `git grep /Users/hanna HEAD` -- empty.
