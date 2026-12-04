---
title: 'Story 5.7: Readiness checks, speaker notes and the send copy'
type: 'feature'
created: '2026-12-04'
status: 'done'
baseline_revision: '55e818bb9cdfa9b0fc081c1b8dd7ea289661d4f9'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/docs/run-report-sections.md'
warnings: [oversized, multiple-goals]
deferred:
  - summary: >-
      No dated new action ever reaches the next week's "Previous actions" slide, and an action cannot be marked done.
    evidence: |-
      The pack model gives next-period items no owner or due date, so finalisation records only open previous actions and invents none. The done flag is not editable, and a week finalised without a pack ends the list. Needs actions with owner and date in the pack model, or a command that records them after the meeting.
    location: >-
      src/delivery_copilot/application/final_pack.py
    severity: medium
  - summary: >-
      A state failure after final/ is written leaves a run that cannot be finalised again.
    evidence: |-
      Known since Story 2.9. Recording the pack's open actions is one more write in that gap. Needs a resumable finalisation.
    location: >-
      src/delivery_copilot/application/finalise.py
    severity: medium
  - summary: >-
      check_source_unchanged compares dataset counts and gaps only, so changed records with equal counts pass.
    evidence: |-
      Also deferred by Story 5.8. Edits and finalisation now rely on it too. Needs a week fingerprint on the run record.
    location: >-
      src/delivery_copilot/domain/followup.py
    severity: medium
  - summary: >-
      An Override does not re-render the .pptx and cover text of the latest pack version in review.
    evidence: |-
      The next copilot edit writes them with the Override, and the final pack uses it, but the file open in review shows the old status until then.
    location: >-
      src/delivery_copilot/application/overrides.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** No command saves a drafted SteerCo Pack into a run, so `copilot edit` refuses on every real run and `copilot finalise` has no pack to check. The DM needs finalisation refused until the pack is ready, then a final pack and a send copy with nothing internal inside (FR-20, FR-27).

**Approach:** Part 1: the Weekly Run drafts the pack and cover message after its analysts and saves version 1 in `review/pack/`. Part 2: `copilot finalise` runs every readiness check on the latest version, refuses with a full list of failures, and otherwise writes the final pack, send copy, cover message and edit log into `final/`. A number that differs from its source can be justified by the DM, logged like an Override.

## Boundaries & Constraints

**Always:**
- Pack drafting is a step of the Weekly Run (AD-1 names it there; one spend cap, one Run Report, and the 7.1 replay needs no extra command). It runs only when the run makes agent calls. The eval turns it off; eval runs and code-only runs have no pack and finalise exactly as today, reading no source.
- A failed, stopped or crashed pack call never fails the run: it gives a notice on the Run Report and an Error Log entry with the real run ID. At the spend cap no pack call is made.
- Finalisation makes no model call, is deterministic (same version, state and clock give the same bytes) and sends nothing.
- Every readiness failure is listed at once, each with its location, its slide and how to fix it, and every kind of failure has a way to be fixed.
- `review/` is deleted only after `final/` is completely written.
- A client-safe leak can never be justified, only fixed.
- Numbers, checks and statuses come from code. Append-only state, numbered SQL migrations. Only a fake `LLMPort` in tests and scripts. Test first. Use "the DM" and they/them in new text.

**Never:** No real model or network call, no API key. No re-reading of manual .pptx edits (FR-24). No layout-fit rules (5.2 deferral). No Citation support verifier (3.10). No edit to `sprint-status.yaml` or `wave-plan.md`. Never bypass commit hooks, never push.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Draft in a run | analysts and Pack writer answer | `steerco-pack-v1.json`, `.pptx` and cover text in `review/pack/`; edit log v1; open items on the Run Report | none |
| Core call fails | `LLMError` or crash on the first pack call | run completes, no pack, notice on the page and in the CLI | `agent_call_failed` entry, real run ID |
| Rest call fails | rest call `LLMCallError` | core kept, placeholders, v1 saved | `agent_call_failed` entry |
| Cover call fails | cover call fails | v1 saved with placeholder bullets | `agent_call_failed` entry |
| Cap reached | analysts spent the cap, or a call reported no cost | no pack call, notice | `budget_exhausted` entry |
| No pack | code-only or eval run | finalises as today, source not read | none |
| Not ready | any readiness check fails | refused, exit 1, every failure listed, nothing written or deleted | `PackNotReadyError` |
| Justified number | DM justifies a listed mismatch | recorded with source value, pack value, justification, role, time; on the Run Report; no longer blocks | none |
| Justify nothing | value is not a current mismatch, or it leaks an internal figure | refused, nothing recorded | typed `CopilotError` |
| Number edited later | justified value replaced by another | the new mismatch blocks again | `PackNotReadyError` |
| Ready | all checks pass | `final/` holds both .pptx, cover message, edit log, manifest hashes; `review/` gone | none |
| Source changed | reloaded week differs from the run's record | refused, nothing written | `SourceChangedError` |

</intent-contract>

## Code Map

- `src/delivery_copilot/application/weekly_run.py:325` -- `start_weekly_run`. Insert drafting between `run_review` and `build_run_report`; save v1 after `record_review_items`. Already 376 lines: new logic goes in new modules.
- `src/delivery_copilot/application/agent_steps.py` -- `Recorder`, `call_step` (how stops and failures become statuses); `domain/guards.py:217` `check_spend`.
- `src/delivery_copilot/application/pack_writer.py` -- `write_checked_steerco_pack`, `CHECKED_CALLS`, `previous_pack_actions`. `application/cover_message_writer.py` -- `write_cover_message`.
- `src/delivery_copilot/application/pack_edits.py` -- `save_first_pack_version`, `PackRenderer`, `handle_pack_edit`, `build_pack_edit_request`. `domain/pack_edits.py` -- `apply_pack_edit`.
- `src/delivery_copilot/domain/pack_versions.py` -- `PackVersion`, `PackEditLog`, `intermediate_pack_versions`.
- `src/delivery_copilot/domain/pack_checks.py` -- `check_client_text`, `pack_text_blocks`, `TextFailure`, `text_part`. `domain/pack_numbers.py` -- `number_mismatches` (source value next to pack value). `domain/pack_draft.py` -- `pack_open_items`, `LONG_TITLE`, `_id_items`.
- `src/delivery_copilot/domain/claim_checks.py` -- `ClaimRecords.from_snapshot`, `citations_exist`, `speaker_ids_match`, `quotes_match`. `domain/people_checks.py`. `domain/claims.py` -- `Claim`, `ClaimIndex`.
- `src/delivery_copilot/domain/cover_message.py` -- `assemble_cover_message`, `check_cover_message_matches_summary`.
- `src/delivery_copilot/domain/steerco_deck.py`, `steerco_deck_view.py`, `steerco_deck_values.py`; `adapters/steerco_pptx.py`, `steerco_template.py` (`branded_theme`, fixed times, byte determinism).
- `src/delivery_copilot/application/overrides.py`, `domain/report_section_overrides.py` -- the marked region spliced into the review page. `run_review` builds `RunReview`.
- `src/delivery_copilot/application/report_miss.py` -- the pattern for reloading a run's week (`check_source_unchanged`).
- `src/delivery_copilot/application/finalise.py`, `adapters/run_store_files.py:663`, `bootstrap/weekly_run.py:finalise_weekly`, `bootstrap/eval_run.py` (`EvalWeekRunner`).
- `src/delivery_copilot/domain/runs.py` (`RunRecord`), `delivery_contracts/program_config.py`, `domain/finance.py:68` (week start).
- `scripts/demo_fake_run.py` (real pipeline, fake analysts), `scripts/sample_pack_edits.py` (demo style), `tests/scripts/`.

## Tasks & Acceptance

**Execution (part 1, its own commits, before part 2):**
- `delivery_contracts/program_config.py`, `config/programs/PRG-ERP.toml` -- `[steerco] meeting_days_after_week_end` (default 3) -- no source holds the SteerCo date and it must not be invented.
- `domain/runs.py` -- optional `pack_context` on `RunRecord` (Program name, as-of date = last day of the reporting week, meeting date) -- so the deck can be rebuilt from state alone.
- `domain/pack_versions.py` -- `PackVersion.cover_message: CoverMessageOutput | None = None` -- pack and cover are edited, checked and finalised together.
- `domain/pack_checks.py` (or a sibling) -- one function running, per text location: the 5.5 client-text checks; Citation existence, Speaker ID and quote checks of each Claim; the people checks (owner fields may name a person); no Work Item, Speaker, utterance or Signal ID and no Transcript quote in visible text or notes; every ID is a Review Item. The Pack writer's revise loop uses it when given `ClaimRecords` (G-5: checks run before the DM sees the draft). Extend `pack_writer.md` and `pack_revision.md` for the new checks.
- `application/pack_writer.py` -- Error Log entry for a failed rest or revision call (5.3 deferral).
- `application/run_pack.py` -- draft pack and cover under what is left of the run's cap, render the review .pptx with `[Unverified]` on failing Claims, return an outcome that never raises for a model failure.
- `application/weekly_run.py`, `bootstrap/weekly_run.py`, `bootstrap/eval_run.py`, `cli/main.py` -- one optional collaborator for drafting; on by default for `copilot run`, off for the eval; CLI prints the pack or the notice. The run's agent budget counts the pack calls.
- `domain/report_section_steerco_pack.py` and its partial -- status or notice, open items. Page notice like a missing analysis.
- `application/pack_edits.py`, `domain/pack_edits.py`, `delivery_contracts/pack_editor.py`, `pack_editor.md`, `bootstrap/pack_edit.py` -- edits reach what readiness can refuse: cover message bullets, an empty owner (shown as `[Owner]`), and a Claim's Citations (optional new Citations on a change). Each block carries its slide number. Each new version gets its .pptx and cover text (5.6 deferrals).
- Tests mirroring each file; existing fake runs keep working.

**Execution (part 2):**
- `domain/pack_readiness.py` -- the pure readiness checks (Design Notes) returning failures with check, location, slide, detail and fix.
- `domain/number_justifications.py`, migration `0007`, `ports/state.py`, `adapters/`, `application/`, `bootstrap/`, `cli/` -- `copilot justify-number --run <id> --location <loc> --value "<pack value>" --reason "<why>"`: typed command, one handler, append-only, refused without a reason, shown in the Overrides section of the Run Report (and kept there when a later Override regenerates it).
- `domain/steerco_deck_final.py`, `steerco_deck_view.py`, `adapters/steerco_pptx.py` -- speaker notes on slides; final deck and send copy built from the review deck view.
- `application/finalise.py` plus a new module, `ports/run_store.py`, `adapters/run_store_files.py`, `bootstrap/weekly_run.py`, `cli/main.py` -- readiness, then files. Record the pack's open previous actions with `record_pack_actions`.
- `scripts/sample_pack_finalise.py` + test -- real pipeline with a fake model under `out/pack-finalise/`: a refused finalisation with its failures, the edits and justification that fix them, a successful one.
- `README.md` -- brief update where the SteerCo Pack is described, including statements that are no longer true.

**Acceptance Criteria:**
- Given a Weekly Run with a fake model, when it ends, then `copilot edit` works on it with no other step.
- Given a pack with one failure of every kind in the story, when `copilot finalise` runs, then it exits 1, lists every one with where to fix it, and `review/` is unchanged.
- Given that list, when the DM uses only `copilot edit`, `copilot justify-number` and `copilot override`, then finalisation succeeds.
- Given a finalised pack, when every part of both .pptx packages is read (slides, notes, masters, properties, comments), then no Work Item ID, Speaker ID, utterance ID or quote is on any final slide or anywhere in the send copy; every Citation removed from a slide is in that slide's final notes; every slide but Read-back and the divider has 1-3 presenting sentences.

## Spec Change Log

## Review Triage Log

### 2026-12-04 — Review pass
- verdicts: 50 findings — high 5, medium 29, low 14, false 2, maybe-false 0
- findings:
  - `[false]` `[reject]` (intent) The gate's "Unverified" analyst results are not an input to readiness — every pack Claim is re-checked with the same Citation, Speaker ID, quote and people checks, so a copied bad Claim fails again.
  - `[low]` `[reject]` (intent) Saving version 1 is outside the model-failure protection — a disk or state failure fails loudly, like recording the run; the silent skip it allowed is patched (blind row 1).
  - `[low]` `[reject]` (intent) Override reason, slide order and footer failures are tested at domain level only — earlier code makes them impossible to produce from the CLI.
  - `[low]` `[reject]` (intent) Finalising always needs one edit (Benefits placeholder) — no Benefits data exists and nothing may be invented; 7.1 replays a recorded edit.
  - `[false]` `[reject]` (intent) The justified "source value" is the nearest client-safe figure — that is the source value Story 5.5's number check defines and shows.
  - `[medium]` `[patch]` (intent) No quote scan on the final pack's slides — added to the end-to-end test.
  - `[medium]` `[patch]` (intent) No test of `run_weekly`'s default drafting — test added.
  - `[high]` `[patch]` (blind) Finalisation skips every pack check when version 1 was not saved — a run with `pack_context` and an empty edit log is now refused.
  - `[medium]` `[defer]` (blind) A state failure after `final/` is written cannot be retried — known since Story 2.9; one more write now sits in that gap.
  - `[low]` `[reject]` (blind) The final version's JSON is not kept — the intent lists the files `final/` holds.
  - `[medium]` `[defer]` (blind) `check_source_unchanged` compares counts only — pre-existing, deferred by Story 5.8.
  - `[low]` `[reject]` (blind) A source gap that later closes blocks edit and finalise — the pack was drafted on missing data; the refusal says to start a new run.
  - `[medium]` `[patch]` (blind) Quoted words a Work Item also says are refused — exempted.
  - `[medium]` `[patch]` (blind) The sentence check miscounts — abbreviations and more sentence starts handled.
  - `[low]` `[reject]` (blind) The slide-order check compares code with code — it catches a deck drawn out of order, and `slide_order` has literal-order tests of its own.
  - `[low]` `[reject]` (blind) A justification survives a rewording around the number — the DM makes both changes; a new value blocks again.
  - `[low]` `[reject]` (blind) Repeated or outdated justifications stay on the Run Report — an append-only log, as Overrides are.
  - `[medium]` `[patch]` (blind) The final Run Report describes version 1 as in review — reworded as the state when the run was drafted.
  - `[medium]` `[defer]` (blind) An Override does not re-render the latest version's .pptx — the next edit does, and the final pack uses the Override.
  - `[medium]` `[patch]` (blind) The send copy's footer shows the run ID — removed there.
  - `[low]` `[reject]` (blind) A rendering bug after paid calls discards the draft — no input that triggers one was shown; the run survives with a notice.
  - `[low]` `[reject]` (blind) `copilot edit` warns on uncited proposals that readiness accepts — a warning only, and Story 5.6's acceptance criterion.
  - `[high]` `[patch]` (blind) An unknown ID needs a new run, losing every edit — such IDs are now editable.
  - `[high]` `[patch]` (edge) A fact token in an option name, owner, Milestone name or budget line reaches the client unresolved — resolved like other text.
  - `[low]` `[reject]` (edge) A pack with undrafted Budget and Appendix can be final once the DM retitles them — the DM's explicit choice; the core stands alone (stop rule).
  - `[low]` `[reject]` (edge) Run command fails if saving fails — see intent row 2.
  - `[high]` `[patch]` (edge) Finalise skips checks with an empty edit log — same as blind row 1.
  - `[low]` `[reject]` (edge) An edit during finalisation is lost — one DM, one command at a time.
  - `[medium]` `[defer]` (edge) A week without a pack drops the open actions — grouped with the next row: nothing creates actions yet.
  - `[medium]` `[defer]` (edge) No production path creates a dated action — the pack has no owner or due date for next-period items.
  - `[medium]` `[defer]` (edge) An action's done flag cannot be set — same group.
  - `[medium]` `[patch]` (edge) Abbreviation in a title refused — same as the sentence-check row.
  - `[medium]` `[patch]` (edge) Curly quote or digit after a full stop missed — same as the sentence-check row.
  - `[low]` `[reject]` (edge) `justify-number` with 28 decimals raises — nobody types such a value.
  - `[high]` `[patch]` (edge, claim) An invented ID cannot be finalised with the three commands — same as the unknown-ID row.
  - `[medium]` `[patch]` (verification gap) Open actions not asserted end to end — tests added.
  - `[medium]` `[patch]` (verification gap) Default drafting unverified — test added.
  - `[medium]` `[patch]` (verification gap) Carried Overrides in the final pack unverified — test added.
  - `[medium]` `[patch]` (verification gap) Cover message text checks at readiness unverified — test added.
  - `[medium]` `[patch]` (verification gap) Placeholder cover message at readiness unverified — test added.
  - `[medium]` `[patch]` (verification gap) Fact tokens in speaker notes unverified — test added.
  - `[medium]` `[patch]` (verification gap) Draft's Citation checks in a run unverified — test added.
  - `[medium]` `[patch]` (verification gap) Approved Change Request IDs from the source unverified — test added.
  - `[medium]` `[patch]` (verification gap) Hidden rows' text unverified — tests added.
  - `[medium]` `[patch]` (verification gap) The new checks on an edit unverified — test added.
  - `[medium]` `[patch]` (verification gap) Cover message failures in a run unverified — test added.
  - `[medium]` `[patch]` (verification gap) Pack notices and Error Log on the page unverified — assertions added.
  - `[medium]` `[patch]` (verification gap) Follow-up facts in the pack unverified — tests added.
  - `[medium]` `[patch]` (verification gap) Configured meeting date unverified — tested with another value.
  - `[medium]` `[patch]` (verification gap) Printed Citation change unverified — assertion added.

## Design Notes

**Readiness checks**, on the latest version, its notes and cover message, skipping text no slide shows (a Risk or CR Candidate dismissed as a false positive, a dropped slide):
1. No `[...]` placeholder, missing owner or unresolved fact.
2. The part 1 text checks, with the week reloaded from the run's recorded source (`check_source_unchanged`).
3. Unverified Claim: also a Claim stating evidence (executive summary, Milestone variance, budget figure, Risk and change request descriptions, appendix) with neither a Citation nor a fact token. Proposals (options, recommendation, mitigation, ask, so-what, next period) may be uncited: they are the DM's judgment.
4. No Override in effect without a reason.
5. Style: FR-18 slide order, one-sentence action title of at most 15 words on every content slide, footer with source, as-of date and page number.
6. Each number mismatch, unless justified for the same location, pack value and source value.
7. The cover message uses the Executive summary's figures and effective statuses; its text is rebuilt from the bullets.

**Fix text** names the command to use. An ID that is not a Review Item can be edited to a valid one; only when the run has none of that kind left is the fix a new run.

**Final deck:** drop Citation, unverified and review-note runs and the review tag. Notes are the presenting sentences, then a Sources list with each removed Citation beside its text. Signal IDs shown as Risk or CR Candidate IDs become `R1`, `C1`, with the real ID in the final notes. The send copy keeps the presenting sentences only. The run's `final/` names: `steerco-pack.pptx`, `steerco-pack-send-copy.pptx`, `cover-message.txt`, `edit-log.json`.

**Previous actions:** the pack has no dated new actions (next-period items have no owner or due date), so only open previous actions are recorded; none is invented.

**Commits:** small Conventional Commits with hooks on; all of part 1 before part 2. Each message ends with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Work only in this worktree.

## Verification

**Commands** (uv is in `~/.local/bin`):
- `uv run ruff format --check .`, `uv run ruff check .`, `uv run mypy`, `uv run lint-imports` -- clean.
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- pass, coverage holds.
- `uv run python scripts/sample_pack_finalise.py` -- a refusal with its list, fixes, then a final folder.
- `git grep` for local home-folder paths at HEAD -- empty.

## Auto Run Result

Status: done

**Summary:** The Weekly Run now drafts the SteerCo Pack and cover message after its analysts and saves version 1 (JSON, .pptx, cover text) in `review/pack/`, so `copilot edit` works on a real run. `copilot finalise` refuses until every readiness check passes, listing each failure with its slide, place and fix, then writes the final pack, send copy, cover message and edit log into `final/`. `copilot justify-number` records a number that differs from its source, like an Override.

**Files:** drafting in `application/run_pack.py`; checks in `domain/pack_text_checks.py` and `domain/pack_readiness.py`; final files in `application/final_pack.py` and `domain/steerco_deck_final.py`; justifications in `domain/number_justifications.py` and migration 0007; demo in `scripts/sample_pack_finalise.py`; tests for each; README, `docs/run-report-sections.md` and `docs/operating-model.md`.

**Review:** 50 findings (high 5, medium 29, low 14, false 2). Patched 3 high problems (raw fact tokens reaching the client, checks skipped when version 1 was not saved, unknown IDs that could not be edited), 4 medium ones and the missing tests. Deferred 4 entries (frontmatter). Rejected the rest with reasons in the triage log.

**Follow-up review recommended: true.** High findings were patched. Unverified risk: the new editable-ID path and the prompts have never met a real model.

**Verification:** ruff, mypy strict (536 files) and lint-imports (11 kept) clean; pytest 4617 passed, 99.47% coverage; the same with `GITHUB_ACTIONS=true`; slow 2 passed; the demo refuses with 11 failures, then finalises; no home-folder path at HEAD.

**Residual risks:**
- Each pack call gets about a seventh of what the analysts leave of the run's USD 5 cap; a real run may stop the Pack writer at its share.
- Six consecutive words from a meeting count as a quote, so some false alarms are likely; rewording clears them.
- The .pptx files were read by code, not opened in PowerPoint or Keynote.
- Some pieces (week reload, `justify-number` handler, final-pack builder) got their tests alongside or after the code, not before. Commit dc7b0ad has two failing test cases, corrected in bbaeab9.
