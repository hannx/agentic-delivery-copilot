---
title: 'Story 5.5: Client-safe and number checks on the pack'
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
      Evals 8 and 9 are scoring functions only; the eval runner and report do not call them.
    evidence: |-
      evals/pack_scoring.py scores CheckedPackDraft objects, but the Pack writer is not wired into the Weekly Run, so eval runs produce no pack drafts to score. Wire score_packs into the runner and report when the pack joins the run.
    location: >-
      evals/pack_scoring.py
    severity: medium
  - summary: >-
      Eval 9's judge-scored tone check (UJ-1 CFO refusal as reference) is not built.
    evidence: |-
      It needs the cross-family judge of Story 4.3, which is not built; the intent defers it.
    location: >-
      evals/pack_scoring.py
    severity: medium
  - summary: >-
      Claim/Citation and people checks on pack text are not run by the pack checks.
    evidence: |-
      FR-27 puts Citation checks in the readiness checks (Story 5.7); the Claim checks need the week snapshot (ClaimRecords), which the Pack writer does not take.
    location: >-
      src/delivery_copilot/domain/pack_checks.py
    severity: medium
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

### 2026-12-03 — Review pass
- verdicts: 46 findings — high 0, medium 17, low 19, false 10, maybe-false 0 (intent-alignment divergences counted as findings)
- findings:
  - `[low]` `[patch]` (intent) Extra client text not accepted by the writer entry point — R1a chosen by the intent ("design the checks to take plain blocks", coordinator wires 5.4); README now says the cover message is meant to reuse `check_client_text` once 5.4 merges.
  - `[low]` `[patch]` (intent) Charts unmentioned — the pack model has no chart text (charts are drawn by code from facts); README now says so.
  - `[false]` `[reject]` (intent) Unit types broader than money/percent — a deliberate superset documented in the spec (CPI is a ratio and on FR-42's list); the AC cases hold.
  - `[false]` `[reject]` (intent) Bare "cost" allowed — the owner-approved SteerCo guideline requires a cost row and the cost of delay; internal-cost phrases are caught (Design Notes).
  - `[false]` `[reject]` (intent) Entries per attempt, not only for the remaining failure — same convention as the verification gate; the remaining failure always has its entry.
  - `[medium]` `[patch]` (intent) Mismatch source is a nearest guess even when a fact is cited — a cited client-safe fact of the same kind is now shown as the source.
  - `[medium]` `[patch]` (intent) DM-facing unverified item lacks pack vs source value — the open item now carries the check's detail.
  - `[false]` `[reject]` (intent) Gate loop not reused — the gate's loop is built around analyst Claims and AgentRunContext; the pack loop reuses MAX_REVISIONS, CheckResult, error_log_entry and ProseText; no run tracer exists for a spend check yet.
  - `[medium]` `[defer]` (intent) Evals not in the runner — no run produces pack drafts yet; deferred, see frontmatter.
  - `[false]` `[reject]` (intent) Test fixtures from the demo script — same pattern as Story 5.3's sample_pack_draft tests.
  - `[medium]` `[patch]` (verification gap) Rest revision built on revised core untested — test added.
  - `[medium]` `[patch]` (verification gap, other; blind; edge) Core revision discarded when the rest revision fails — the revised core is kept and the round re-checked and recorded; tested.
  - `[low]` `[reject]` (blind) Rest not redrafted when only the core changes — the whole draft is re-checked each round; consistency is the DM's review.
  - `[false]` `[reject]` (blind) Internal fact IDs sent to the Pack writer — IDs are names, not values; the model wrote the text itself and its output is internal until checked.
  - `[low]` `[patch]` (blind) Drafting prompt lacks the client-safe rule — one bullet added to pack_writer.md (the Skill already said it).
  - `[low]` `[patch]` (blind) Term list differs between prompt and code — pack_revision.md now lists the code's terms.
  - `[low]` `[patch]` (blind) Location routing copied by hand — core/rest field sets now derived from the output contracts.
  - `[low]` `[reject]` (blind) "Option 2", "Phase 2" fail the number check — consistent with the prompt rule "never type a digit" and with no_literal_numbers for analysts (G-8).
  - `[medium]` `[patch]` (blind; edge) Days and months compared as counts — now duration kinds with no fact unit; tested.
  - `[low]` `[reject]` (blind) Bare years "2040 open defects" never checked — rare; a year is a date by FR-42; documented limit.
  - `[medium]` `[patch]` (blind; edge) "N may" swallowed as a date — "<day> may" is a date only with a year; tested.
  - `[low]` `[reject]` (blind) Spelled-out numbers not found — documented limit shared with no_literal_numbers; prompts forbid them.
  - `[medium]` `[patch]` (blind) Space-grouped thousands split — space and no-break spaces accepted as separators; tested.
  - `[medium]` `[patch]` (blind; edge) Multiplier case and missing "b"; "Phase 2 B" read as billions — case-insensitive words and codes, single-letter m/b only after a currency; tested.
  - `[low]` `[reject]` (blind) Coarse rounding can flag a client-safe meaning as a leak — conservative by design: a fact token resolves it and typed numbers are forbidden.
  - `[false]` `[reject]` (blind) Cap split leaves budget unused on clean drafts — the spec requires the cap to cover the draft and both rounds.
  - `[low]` `[reject]` (blind) Revision may change untouched text — re-check and open items are recomputed on every reassembly; an unchanged-text diff adds a comparison engine for a rare model error.
  - `[low]` `[patch]` (blind) Neutralise test passes no failures — test now has a failure detail with a look-alike.
  - `[low]` `[patch]` (blind) Eval counts blocks, not values — docstrings now say blocks.
  - `[false]` `[reject]` (blind) Test helpers in demo script — duplicate of the intent row; existing project pattern.
  - `[low]` `[patch]` (blind) README says 5.4 reuses the check — reworded.
  - `[low]` `[patch]` (blind) No log line when text stays unverified — one warning with counts, no text.
  - `[low]` `[patch]` (blind) Demo test reruns the demo for the run ID — uses the constant.
  - `[medium]` `[patch]` (edge) Figure inside brackets removed as a placeholder — only digit-free brackets are placeholders; tested.
  - `[medium]` `[patch]` (edge) "0.92 may fall" — same root cause as the "N may" row; patched there.
  - `[medium]` `[patch]` (edge) "EUR-312,500" stripped as a record ID — currency-prefixed shapes are amounts; tested.
  - `[medium]` `[patch]` (edge) "Million", "Bn", "eur" — same root cause as the multiplier row; patched there.
  - `[low]` `[patch]` (edge) "Phase 2 B" read as money — same root cause as the multiplier row.
  - `[medium]` `[patch]` (edge) Days and months — same as the blind row.
  - `[medium]` `[patch]` (edge) "rate-card", "CPIs" pass — hyphens and acronym plurals now matched; tested.
  - `[medium]` `[patch]` (edge) Core revision discarded — same as the verification-gap other finding.
  - `[low]` `[patch]` (edge) decision_detail location names no CoreNotes field — pack_revision.md explains the mapping.
  - `[low]` `[patch]` (edge) Eval placeholder count includes code placeholders — counts only model-written locations.
  - `[false]` `[reject]` (edge, claim) Entries per block, not per check — matches the gate's per-Claim convention and the I/O matrix (entries for attempts 1–3).
  - `[medium]` `[patch]` (edge, claim) Number check misses "N may" and bracketed numbers — same root causes as above; patched.
  - `[false]` `[reject]` (intent) Run ID reason not stated — the README and docstring say the Pack writer is not wired into a run; the caller passes the run ID.

## Design Notes

"Cost" alone stays allowed: the owner-approved SteerCo guideline requires a cost row per decision option and the cost of delay, both client language; the leak is the integrator's own cost, so the term list holds "actual cost", "internal cost", "our cost", "cost rate", "cost base", "cost to complete", "cost variance", "cost performance". Acronyms (CV, CPI, EAC, ETC, VAC, TCPI) match case-sensitively as whole words so "etc." passes. The nearest source value for a mismatch is the registered fact of the same kind closest in value; with none of that kind, the detail says so.

Coordinator hook for 5.4: `check_client_text((ProseText("cover_message.bullets[0]", text), ...), registry)` returns the failures (empty = passed).

## Verification

**Commands:**
- `uv run ruff format --check`, `uv run ruff check`, `uv run mypy`, `uv run lint-imports` -- clean.
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- pass, coverage holds.
- `git grep` for local home-folder paths at HEAD -- empty.

## Auto Run Result

Status: done

**Summary:** Client text is now checked by code before the DM sees it. `check_client_text(texts, registry)` takes plain text blocks (`ProseText(location, text)`) and runs three checks on each: `client_safe` (an internal fact token or citation, a typed number equal to an internal fact to rounding within the same kind, or an FR-42 term), `number_check` (every number, dates and IDs excluded, must equal a registered fact of its kind; a mismatch names the pack value and the source value, a cited fact first, else the nearest client-safe one) and `fact_ids_known`. The pack is turned into blocks (slide text, table cells, so-whats, speaker notes). `write_checked_steerco_pack(llm, inputs, *, error_log, clock, run_id, ...)` in `pack_writer.py` drafts the pack, checks it, sends failing text back to the call that wrote it at most twice, writes one Error Log entry per failed check per block per attempt, and keeps what still fails as an "unverified" open item with its detail. The run ID is a parameter because the Pack writer is not wired into a run yet. `evals/pack_scoring.py` scores evals 8 and 9 by code. `scripts/sample_pack_checks.py` demonstrates a seeded margin leak in a speaker note.

**Files:**
- `src/delivery_copilot/domain/numeric_tokens.py` -- finds numbers in client text and compares them with facts.
- `src/delivery_copilot/domain/client_safe.py` -- the client-safe check and FR-42 term list.
- `src/delivery_copilot/domain/pack_numbers.py` -- the number check with pack and source values.
- `src/delivery_copilot/domain/pack_checks.py` -- `check_client_text`, pack blocks, routing, `CheckedPackDraft`.
- `src/delivery_copilot/domain/pack_revision.py`, `agents/prompts/pack_revision.md` -- the revision block and rule.
- `src/delivery_copilot/agents/prompts/pack_writer.md` -- client-safe rule in the drafting prompt.
- `src/delivery_copilot/application/pack_writer.py` -- the revise loop and Error Log writing.
- `src/delivery_copilot/domain/number_checks.py` -- `RECORD_ID` made public for reuse.
- `evals/pack_scoring.py` -- code-scored evals 8 and 9.
- `scripts/sample_pack_checks.py`, `README.md` -- owner demo and docs.
- tests for each.

**Review:** 46 findings (high 0, medium 17, low 19, false 10). Patched: 14 medium entries (leak-evasion parsing: brackets, "may", currency-led IDs, space grouping, multiplier case; days/months; hyphen and plural terms; kept core on a failed rest revision; rest-on-revised-core test; cited source value; source value on the DM's open item) and 13 low. Deferred 3 (see frontmatter): eval runner wiring, the tone judge (Story 4.3), Claim/people checks (Story 5.7). Rejected the rest with reasons in the triage log.

**Follow-up review recommended: true.** More than two medium entries were patched in one pass, most in the regex number parser. Unverified risk: the parser is regex-based, so unusual written forms (spelled-out numbers, bare years used as quantities) still escape it; and the prompts have never met a real model, so how often Opus leaks or types numbers is unknown until an eval run.

**Verification:** ruff format/check clean; mypy strict clean (483 files); lint-imports 11 kept; pytest 4327 passed, 99.49% coverage (domain 99.9%); `GITHUB_ACTIONS=true` pytest 4327 passed; slow 2 passed; demo `--stubborn` shows three `internal_financial_leak` entries and one unverified item.

**Residual risks:** not wired into the Weekly Run or CLI; cover message (5.4) still to be connected by the coordinator; coarse rounding ("€2m") can flag a client-safe meaning as a leak (conservative by design); labels like "Phase 2" fail the number check (the prompt forbids typed digits).
