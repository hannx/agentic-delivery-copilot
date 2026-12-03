---
title: 'Story 5.6: Conversational edits with versions and an edit log'
type: 'feature'
created: '2026-12-03'
status: 'done'
baseline_revision: '2b717fd03dc22d249001d9f8f7e2da7d5282d623'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
warnings: [oversized]
deferred:
  - summary: >-
      The editor cannot resolve slide numbers ("slide 4"): it sees block locations, not slide order.
    evidence: |-
      Slide order depends on drop/move rules and the meeting date (DeckContext), which a version does not store. Send the slide order with the blocks once the Pack writer is wired into a run.
    location: >-
      src/delivery_copilot/application/pack_edits.py
    severity: medium
  - summary: >-
      The CLI writes versions as JSON only; no .pptx is rendered per version.
    evidence: |-
      Building the deck needs the week snapshot (Claims, effective state, DeckContext). The renderer parameter exists and is tested; wire it with the step that drafts the pack into a run.
    location: >-
      src/delivery_copilot/bootstrap/pack_edit.py
    severity: medium
  - summary: >-
      Open items (placeholders, unverified items) are not recomputed and shown after an edit.
    evidence: |-
      PackVersion.to_draft can recompute them but needs effective state; 5.5's unverified items come from check failures. Story 5.7's readiness checks re-check the latest version as a whole.
    location: >-
      src/delivery_copilot/application/pack_edits.py
    severity: medium
  - summary: >-
      The cover message is not re-checked against an edited pack.
    evidence: |-
      No run stores a cover message yet; 5.7 finalises pack and cover message together and should re-run the cover check on the latest version.
    location: >-
      src/delivery_copilot/domain/cover_message.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** The DM can get a checked SteerCo Pack draft (5.3, 5.5) but cannot change it in plain language, earlier drafts are not kept, and nothing records how much the DM edited a pack (FR-23, FR-26, SM-7). Story 5.7 (finalise) needs the versions and the edit log.

**Approach:** `copilot edit --run <run_id> "<request>"` makes one conversational-editor call (role `conversational_editor`, Opus 5.5 by config) through LLMPort that returns a structured change (`PackEditOutput`: a short summary and text replacements by client-text location). Code applies it to the run's latest pack version, runs 5.5's `check_client_text` on the result, derives warnings for the changed blocks, writes the next numbered version into `review/pack/`, and appends one edit-log entry to the state database.

## Boundaries & Constraints

**Always:** A version is the pack model as JSON (`review/pack/steerco-pack-v<n>.json`: pack, notes, cut slides) — the source of truth; a `.pptx` beside it only when a renderer is passed (the CLI has none: building the deck needs the week snapshot). Version files are created exclusively, never overwritten. The edit log lives in the state database (AD-4: edit-log entries are state, append-only, migration `0006_pack_edit_log.sql`): one row per version (v1 "first draft", then one per edit) with program, run, version, a code-sanitised summary (no client text), the changed locations, the warning kinds and the time; it gives the version count and edits per pack (SM-7). An edit may only replace the text of existing client-text blocks (`pack_client_texts` locations: slide text, table cells, Claims, notes); an unknown location or no actual change refuses the edit and writes nothing. Warnings, each shown by the CLI and the version still written (never revised or dropped): internal financials (`client_safe` fails on a changed block), number not from source (`number_check` or `fact_ids_known` fails on a changed block), uncited Claim (a changed Claim without Citations or with a fact token it does not cite), placeholder (a changed block gains a bracketed placeholder). Each failed client-text check of a changed block writes one Error Log entry. The edit is refused for an unknown or final run and when the run has no first version. The editor sees client-safe facts only, the pack text marked as untrusted data, and the DM's request in DM-request markers. Tests use FakeLLM only.

**Never:** No real model call, API key or network. No finalise, readiness checks or deletion of versions (5.7; a function names the intermediate versions for it). No re-reading of manual .pptx edits (FR-24). No wiring of the Pack writer into the Weekly Run: no command on main writes a first version, so `copilot edit` refuses clearly, and `save_first_pack_version` (used by the demo and by whoever wires drafting) writes v1. No change to 5.5's checks or the pack contract. No edit to `sprint-status.yaml` or `wave-plan.md`.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Clean edit | v1 exists; change of `decisions[0].title` with client-safe wording | v2 written, log entry v2, CLI shows location old → new, all version paths | none |
| Internal financials | change writes "margin" into `notes.risks[0]` | v2 written; warning internal financials at that location | Error Log `internal_financial_leak` |
| Typed number | change writes "EUR 2.6 million" | v2 written; warning number not from source | Error Log `number_mismatch` |
| Uncited Claim | change of a Claim's text that has no Citations | v2 written; warning uncited Claim | none |
| Placeholder | change adds `[Owner]` | v2 written; warning placeholder | none |
| Unknown location | `risks.rows[0].risk_id` or `nope` | refused, no version, no log entry | `PackEditRejectedError` |
| No change | every replacement equals the current text | refused, nothing written | `PackEditRejectedError` |
| No first version | run recorded, empty edit log | refused: no pack draft in review | `NoPackDraftError` |
| Final run / unknown run | — | refused | `RunAlreadyFinalError` / `UnknownRunError` |
| Editor call fails | LLMError | refused, nothing written | `PackEditCallError` |
| Summary quotes slide text | summary shares 4+ consecutive words with pack text, has a digit or a fact token | log stores a code-written summary naming the locations | none |

</intent-contract>

## Code Map

- `src/delivery_copilot/domain/pack_checks.py` -- `check_client_text`, `pack_client_texts(draft)` (uses only `.pack`/`.notes`), `TextFailure`; reuse, add a `(pack, notes)` variant.
- `src/delivery_copilot/domain/pack_draft.py` -- `PackDraft`, `SlideNotes` (`location`: `notes.<slide>[i]`), `SlideKey`, `check_pack_fact_tokens`; `BRACKETED` from `steerco_deck_values`.
- `src/delivery_copilot/domain/checks.py` -- `error_log_entry`.
- `src/delivery_copilot/domain/followup.py:123` -- `followup_registry(*facts)` builds a registry from stored facts.
- `src/delivery_copilot/domain/dm_request.py`, `domain/untrusted_text.py` -- `mark_dm_request`, `mark_untrusted`.
- `src/delivery_contracts/model_roles.py` -- `AgentRole.CONVERSATIONAL_EDITOR` exists.
- `src/delivery_copilot/application/pack_writer.py` -- request building pattern, `_Recorder` pattern.
- `src/delivery_copilot/ports/state.py`, `adapters/state_sqlite.py` (589 lines: put SQL in a helper module), `adapters/state_migrations/0005_pack_actions.sql` (append-only trigger pattern).
- `src/delivery_copilot/ports/run_store.py`, `adapters/run_store_files.py` -- `REVIEW_FOLDER`, `_folder`.
- `src/delivery_copilot/cli/report_miss.py`, `bootstrap/report_miss.py`, `bootstrap/followup.py` -- CLI and composition-root patterns, `program_for_run`, `build_guarded_llm`.
- `src/delivery_copilot/adapters/llm_fake.py` -- `FakeLLM`.
- `scripts/sample_pack_draft.py`, `scripts/sample_pack_checks.py` -- sample draft, registry, demo style; tests in `tests/scripts/`.

## Tasks & Acceptance

**Execution:**
- `src/delivery_contracts/pack_editor.py` -- `TextChange`, `PackEditOutput` (summary, 1–12 unique changes).
- `src/delivery_copilot/domain/pack_versions.py` -- `PackVersion` model, from/to `PackDraft`, `PackEditEntry`, `PackEditLog` (version count, edits), `intermediate_pack_versions` for 5.7.
- `src/delivery_copilot/domain/pack_edits.py` -- `PackEditCommand` + parser, `apply_pack_edit`, `edit_warnings`, `edit_log_summary`.
- `src/delivery_copilot/domain/errors.py` -- `PackEditRejectedError`, `NoPackDraftError`, `PackEditCallError`.
- `src/delivery_copilot/agents/prompts/pack_editor.md` -- the editor's rules.
- `src/delivery_copilot/application/pack_edits.py` -- `build_pack_edit_request`, `save_first_pack_version`, `handle_pack_edit` → `AppliedEdit`.
- `src/delivery_copilot/ports/state.py`, `ports/run_store.py` -- `PackEditLogPort`, `PackVersionStorePort`.
- `src/delivery_copilot/adapters/state_migrations/0006_pack_edit_log.sql`, `adapters/state_pack_edit_log.py`, `adapters/state_sqlite.py`, `adapters/run_store_files.py` -- storage.
- `src/delivery_copilot/bootstrap/pack_edit.py`, `cli/edit.py`, `cli/main.py` -- `copilot edit`.
- `scripts/sample_pack_edits.py` + test -- demo: v1, a clean edit to v2, a leaking edit to v3 with its warning, the edit log.
- `README.md` -- edits, versions and the edit log.
- tests mirroring each file.

**Acceptance Criteria:**
- Given a run in review with v1, when `copilot edit --run <id> "<request>"` runs with a fake editor, then exactly one `conversational_editor` call is made, `review/pack/steerco-pack-v2.json` exists, v1 is unchanged and still listed, and the CLI prints each changed location with old and new text.
- Given an edit that adds internal financials, an uncited Claim, a typed number or a placeholder, when applied, then the version is written and the CLI prints one warning per kind and location.
- Given any applied edit, when the edit log is read, then it holds run, version and a short summary, no slide text (tested with a summary that quotes slide text), and gives the version count and edit count.

## Spec Change Log

## Review Triage Log

### 2026-12-03 — Review pass
- verdicts: 32 findings — high 0, medium 12, low 13, false 7, maybe-false 0
- findings:
  - `[false]` `[reject]` (intent) Real runs always refuse `copilot edit` — the brief explicitly allows "make edit refuse clearly when there is none"; the refusal names what is missing.
  - `[medium]` `[defer]` (intent) "Slide 4" cannot be resolved — slide order needs DeckContext, not stored in a version; deferred (frontmatter).
  - `[low]` `[reject]` (intent) Only changed blocks are checked — deliberate: unchanged blocks were checked by 5.5, and re-warning them would blame the edit; 5.7 re-checks the whole pack.
  - `[medium]` `[defer]` (intent) Versions are JSON, no .pptx from the CLI — the deck needs the week snapshot; deferred (frontmatter).
  - `[false]` `[reject]` (blind) A warned version can be finalised — FR-27 readiness (Story 5.7) refuses finalisation on client-safe and number failures; nothing finalises a pack today.
  - `[medium]` `[patch]` (blind) Orphan file when the log write fails blocks later edits — a failed log write now discards the version's files through `PackVersionStorePort.discard_pack_version`; tested.
  - `[medium]` `[patch]` (blind) Failed .pptx leaves half a version — `write_pack_version` removes files it wrote in that call on failure; tested.
  - `[false]` `[reject]` (blind) Append-only triggers of `pack_edit_log` untested — the table is in the append-only table list of `test_state_sqlite.py`.
  - `[medium]` `[defer]` (blind) Open items not recomputed after an edit — deferred to 5.7 readiness (frontmatter).
  - `[medium]` `[defer]` (blind) Cover message not re-checked — no run stores one yet; deferred (frontmatter).
  - `[medium]` `[patch]` (blind) Short blocks quoted in the summary pass — whole 2–3-word blocks in the summary now force the code summary; tested.
  - `[low]` `[reject]` (blind) Each edit capped at the full run budget — one Opus call; a separate per-edit cap needs a new config field for little gain.
  - `[false]` `[reject]` (blind) Real runs always refuse — same as the intent row.
  - `[low]` `[reject]` (blind) RAG/score/people rules not enforced by code — same check set as 5.5; people and Citation checks are 5.7's readiness (5.5 deferral).
  - `[low]` `[reject]` (blind) Request not capped or logged — logging the request would put client wording in the log (FR-26); the CLI request is the DM's own input.
  - `[low]` `[reject]` (blind) Duplicate columns beside `entry_json` — written from the same entry in one insert; `PRAGMA foreign_keys = ON` is set in `_connect`.
  - `[low]` `[reject]` (blind) Demo has its own in-memory state — same pattern as the 5.3/5.5 demos.
  - `[medium]` `[patch]` (verification gap) Follow-up facts untested in an edit — test added (fact in the request, no warning when cited).
  - `[medium]` `[patch]` (verification gap) Spend cap passthrough untested — application and bootstrap tests assert the request's cap.
  - `[medium]` `[patch]` (verification gap) Write-then-log order untested — orphan v2 test: `RunFolderExistsError`, log still v1, no Error Log entry.
  - `[low]` `[patch]` (verification gap) Edit with a renderer untested — test asserts v2.pptx renders the new version.
  - `[medium]` `[patch]` (edge) Orphan after log failure — same as the blind row.
  - `[medium]` `[patch]` (edge) JSON left when .pptx fails — same as the blind row.
  - `[low]` `[patch]` (edge) Corrupt version file gives a stack trace — now `NoPackDraftError` naming run and version, not content; tested.
  - `[low]` `[reject]` (edge) Version field differs from file name — only by hand-editing JSON; the next write fails loudly.
  - `[low]` `[reject]` (edge) `review/pack` is a file — no product path creates it.
  - `[medium]` `[patch]` (edge) Short block quoted in summary — same as the blind row.
  - `[low]` `[reject]` (edge) Run finalised during the editor call — single-user CLI; finalise removes `review/`, so the write fails with `RunNotInReviewError`.
  - `[medium]` `[patch]` (edge) Orphan v1 when the first log write fails — same discard fix covers `save_first_pack_version`; tested.
  - `[low]` `[reject]` (edge) Tracer flush in `finally` can mask errors — same pattern as the other composition roots.
  - `[medium]` `[patch]` (edge, claim) Short client text can reach the log — same as the short-block row.
  - `[medium]` `[patch]` (edge, claim) A failed edit can leave a file — same as the orphan row.

## Design Notes

Why the state database for the log: the architecture (AD-4) names edit-log entries as append-only state, run folders are outputs never read back as history, and 5.7 deletes `review/` at finalisation while the log must survive. The version number comes from the log; the file is written first (exclusive create), then the row: a crash in between leaves an orphan file and the next edit fails on it rather than overwriting.

Summary sanitising: the editor's summary is collapsed to at most 12 words; if it holds a digit, a fact token, a quote mark, or any 4 consecutive words of the pack's text before or after the edit, the log stores `edited <locations>` instead.

## Verification

**Commands:**
- `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run lint-imports` -- clean.
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- pass, coverage holds.
- `uv run python scripts/sample_pack_edits.py` -- prints v1, v2, a warning on v3 and the edit log.
- `git grep` for local home-folder paths at HEAD -- empty.

## Auto Run Result

Status: done

**Summary:** `copilot edit --run <run_id> "<request>"` makes one `conversational_editor` call through LLMPort that returns `PackEditOutput` (a short summary and text replacements by client-text location). Code applies it to the latest version, checks the changed blocks with 5.5's `check_client_text` plus uncited-Claim and placeholder checks, writes the next version to `review/pack/steerco-pack-v<n>.json` (never overwritten), appends an edit-log row to the state database (migration 0006) and writes an Error Log entry per failed check. Warned edits are written, never revised or dropped; the CLI prints each change (old → new), each warning, every version's file and the version/edit counts. No command on main drafts a pack into a run, so `copilot edit` refuses clearly on a real run; `save_first_pack_version` writes v1 and is used by the demo. `intermediate_pack_versions` names the versions 5.7 deletes.

**Files:**
- `src/delivery_contracts/pack_editor.py` -- the editor's structured change.
- `src/delivery_copilot/domain/pack_versions.py`, `domain/pack_edits.py` -- versions, edit log, applying, warnings, log summary.
- `src/delivery_copilot/application/pack_edits.py`, `agents/prompts/pack_editor.md` -- request, first version, edit handler.
- `src/delivery_copilot/ports/state.py`, `ports/run_store.py`, `adapters/state_sqlite.py`, `adapters/state_pack_edit_log.py`, `adapters/state_migrations/0006_pack_edit_log.sql`, `adapters/run_store_files.py` -- storage.
- `src/delivery_copilot/bootstrap/pack_edit.py`, `cli/edit.py`, `cli/main.py` -- `copilot edit`.
- `scripts/sample_pack_edits.py`, `README.md` -- demo (writes `out/pack-edits/`) and docs.
- tests for each.

**Review:** 32 findings (high 0, medium 12, low 13, false 7). Patched 5 medium entries (orphan files on a failed log write, half-written version, short-block quotes in the log summary, Follow-up facts and spend-cap tests) and 2 low (corrupt version file, renderer test). Deferred 4 (frontmatter): slide numbers, per-version .pptx, open items after an edit, cover message re-check. Rejected the rest with reasons above.

**Follow-up review recommended: true.** Five medium entries were patched. Unverified risk: the edit-log summary sanitiser is a heuristic (digits, quotes, fact tokens, 4-word and whole 2–3-word overlaps); a paraphrase of client text could still pass, and the editor prompt has never met a real model.

**Verification:** ruff format/check clean; mypy strict clean (506 files); lint-imports 11 kept; pytest 4487 passed, 99.50% coverage; `GITHUB_ACTIONS=true` pytest 4487 passed; slow 2 passed; demo prints v1, a clean v2, a warned v3 and the edit log.

**Residual risks:** not reachable on a real run until the Pack writer is wired into a run; per-edit spend cap is the run cap.
