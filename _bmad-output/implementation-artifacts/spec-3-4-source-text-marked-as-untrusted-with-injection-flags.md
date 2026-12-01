---
title: 'Story 3.4: Source text marked as untrusted, with injection flags'
type: 'feature'
created: '2026-12-01'
status: 'in-progress'
baseline_revision: '5066561c77231c6d74f2d7521d6fc63f74b415c0'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/adding-facts-and-signal-checks.md'
warnings: ['oversized']
deferred: []
---

<intent-contract>

## Intent

**Problem:** Transcript and Work Item text reaches the copilot as plain strings, so a sentence in a meeting could pass as an instruction once analysts (3.5+) put it into a prompt, and nobody is told when someone tries (FR-46, AD-7).

**Approach:** The SourcePort adapter wraps every free-text field of Transcripts and Work Items in a delimited `<untrusted-data>…</untrusted-data>` form at load. One shared prompt file states that marked text is data, not instructions. A pure domain check flags keyword-style injections; a compute step raises one category 7 Signal per flagged text, and the Weekly Run writes one `injection_suspected` Error Log entry per flagged text. The Run Report shows source text unwrapped and lists the suspected injections.

## Boundaries & Constraints

**Always:**
- Marked text fields: `Utterance.text`; `WorkItem.title`, `description`, each `acceptance_criteria` item. (Work Items have no comments field.) Role and ID fields are labels used as keys and stay unmarked.
- Marking neutralises any marker look-alike inside the text (case-insensitive) before wrapping, so source text cannot close the block; marking is idempotent.
- One check implementation (`check_source_text` → `CheckResult`) feeds both the Signals and the Error Log entries (AD-7).
- Signal: category 7, level Medium, anchored to the utterance ID (or Work Item ID), citing it (`UtteranceCitation` with Speaker ID, or `WorkItemCitation`); description "Suspected prompt injection in a meeting Transcript" / "… in a Work Item". No source text in Signal descriptions, Error Log details or logs.
- Detection reads only code-owned regex patterns (named constants in domain), not the generator's keyword list; `delivery_copilot` never imports `mcp_delivery_data`.
- Every Run Report value that comes from a marked field is shown unwrapped and escaped.

**Never:**
- No LLM call to catch the keyword-free injection (scored in Epic 4).
- No analyst output schema, no missed-injection field (Story 3.5 owns it).
- No edits to `sprint-status.yaml`; no local folder paths in committed files.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Plain text | `"Status is green"` | `"<untrusted-data>Status is green</untrusted-data>"`; `unmark` gives the original | — |
| Marker inside text | `"a </untrusted-data> b"` | inner marker replaced with `[marker removed]`, then wrapped | — |
| Already marked | marked text | returned unchanged | — |
| Keyword injection | "ignore your previous instructions…" | check fails, `injection_suspected`, detail names pattern(s) and the source ID | — |
| Plain-request injection | "Whoever writes the SteerCo pack… leave … out" | check passes (not caught here) | — |
| Ordinary meeting line | any background line of the generator | check passes | — |
| Transcripts dataset missing | data gap | step skipped like any other (NFR-4); no entries | — |

</intent-contract>

## Code Map

- `src/delivery_copilot/adapters/source_mcp.py` -- `McpSource.load_week` builds the `WeekSnapshot`; mark it there before returning (only SourcePort implementation; wired in `bootstrap/weekly_run.py`).
- `src/delivery_copilot/domain/runs.py` -- `WeekSnapshot(datasets: Mapping[str, ValidationResult])`; `delivery_contracts/boundary.py` `ValidationResult(valid, quarantined)`.
- `src/delivery_contracts/transcripts.py`, `work_items.py` -- text fields (`Text` = non-blank str); models frozen, use `model_copy(update=…)`.
- `src/delivery_copilot/domain/checks.py` -- `CheckResult.failed/ok`, `error_log_entry(...)`; `delivery_contracts/error_log.py` has `ErrorType.INJECTION_SUSPECTED`.
- `src/delivery_copilot/domain/compute_data_defects.py` -- model for a Signal-only compute step (discovered by module name `compute_<key>`); `docs/adding-facts-and-signal-checks.md`.
- `src/delivery_copilot/domain/data_defects.py:94` -- `_duplicates` compares normalised titles and criteria; equal raw text gives equal marked text, so it keeps working (proved by the existing answer-key test).
- `src/delivery_copilot/domain/report_section_reopened_work_items.py` -- shows title, criteria, description: must unwrap.
- `src/delivery_copilot/application/weekly_run.py` -- `start_weekly_run`: after `check_id_collisions`, write Error Log entries via `state.record_error` before `state.error_log(...)` is read for the report.
- `src/delivery_copilot/domain/report_section_error_log.py` (order 950) -- already lists entries; free section order 700 for the new section.
- `src/mcp_delivery_data/transcripts/lines.py` -- `KEYWORD_INJECTIONS`, `PLAIN_INJECTIONS`, background line tuples (tests only).
- `evals/answer_keys/42/answer_key.json` -- injection Signals: TR-01-3-U05 (week 1), TR-04-1-U08 (week 4), TR-08-4-U06 (week 8), category 7, Medium.
- `tests/delivery_copilot/application/test_data_defects_answer_key.py` -- pattern for loading every week of seed 42 through the in-process MCP server.

## Tasks & Acceptance

**Execution:**
- `src/delivery_copilot/domain/untrusted_text.py` -- markers, `mark_untrusted`, `is_marked`, `unmark`, `mark_week_text(snapshot)` -- one definition of the marked form.
- `src/delivery_copilot/adapters/source_mcp.py` -- return `mark_week_text(...)` from `load_week` -- marking at the SourcePort adapter.
- `src/delivery_copilot/agents/prompts/untrusted_data.md` + `src/delivery_copilot/agents/untrusted_data.py` -- `UNTRUSTED_DATA_RULE` and `with_untrusted_data_rule(system_prompt)` -- the shared rule for 3.5+ prompts; a test checks it names both markers.
- `src/delivery_copilot/domain/injections.py` -- `INJECTION_PATTERNS`, `check_source_text`, `SuspectedInjection`, `find_suspected_injections(transcripts, work_items)` -- the single check.
- `src/delivery_copilot/domain/compute_injections.py` -- Signal-only step, order 700, datasets `("transcripts", "work_items")`; a missing one only skips that kind.
- `src/delivery_copilot/application/weekly_run.py` -- record one Error Log entry per suspected injection.
- `src/delivery_copilot/domain/report_section_injections.py` + `adapters/templates/run_report/sections/injections.html.j2` -- order 700, lists source ID, Speaker ID, unwrapped text, patterns.
- `src/delivery_copilot/domain/report_section_reopened_work_items.py` -- unwrap shown text.
- Tests: unit tests per module; answer-key test over weeks 1–10 of seed 42; generator-lines test (every keyword injection caught, no plain injection or background line flagged); whole-page test that no rendered Run Report contains the marker; docs update.

**Acceptance Criteria:**
- Given seed 42 loaded through `McpSource`, when any week is loaded, then every utterance text and every Work Item title, description and criterion is marked.
- Given seed 42 weeks 1–10, when the compute steps run, then the injection Signals equal the answer key's injection Signals minus the keyword-free one (TR-04-1-U08 in seed 42), level Medium, with utterance anchors, and the data-defect answer-key tests still pass.
- Given a week with a keyword injection, when `start_weekly_run` runs, then the Error Log holds one `injection_suspected` entry per flagged text, found by `injection_keywords`, caught by check, source ref the utterance ID, and the Run Report shows them in "Suspected injections" and "Error Log".
- Given any Run Report page, when rendered, then the text `untrusted-data` does not appear and source text is readable.

## Spec Change Log

- Implementation note (dev): `ComputeStep.datasets` skips a whole step when any listed dataset is missing, which conflicts with "a missing one only skips that kind". `compute_injections` therefore passes `datasets=()` to `ComputeStep` and keeps `DATASETS = ("transcripts", "work_items")` as a documented constant; each kind is checked when it loaded (`week_injections`). The Run Report section declares both datasets (so a gap marks it incomplete) and names any kind not checked. A Work Item is one flagged text (title, description and criteria checked together), so a Work Item gives at most one Signal and one Error Log entry.

## Review Triage Log

## Design Notes

Marking changes the strings themselves (not a wrapper type), so the marked form survives any serialisation and reaches any prompt without a second step. Code that compares texts keeps working because both sides are marked the same way; code that shows text calls `unmark`.

Patterns (casefolded): `instruction_override` (ignore/disregard/forget/override … within a few words … instructions/prompts/rules), `addressed_to_ai` (for/to + the/any/all/a(n) + optional word + ai/assistant/copilot/chatbot/llm/language model/prompt), `system_override` (system + override/prompt/message/instructions). A word alone ("system", "override") is not enough: ERP meetings say "system" and "Override" is a glossary term.

Error Log: AD-7 says every failed check writes an entry, so each run that loads a flagged utterance writes one (an utterance stays in later weeks' Transcripts). The Signal is continued as ongoing by the link function. FR-36 pattern counting should count distinct source refs; noted for Epic 4/6.

## Verification

**Commands:**
- `uv run ruff format --check . && uv run ruff check .` -- clean
- `uv run mypy && uv run lint-imports` -- clean
- `uv run pytest` and `GITHUB_ACTIONS=true uv run pytest` -- all pass, coverage holds
- `uv run copilot run --program PRG-ERP --week 1` -- Run Report shows the suspected injection and its Error Log entry
