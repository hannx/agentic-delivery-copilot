---
title: 'Story 5.9: SteerCo Pack restyled to the consulting template'
type: 'feature'
created: '2026-12-07'
status: 'done'
baseline_revision: '9b304c891dc8dbd11b61e8adc59d9e0c2c65f631'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/steerco-visual-standard.md'
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/spec-5-2-steerco-pack-rendered-on-a-fictional-template.md'
  - '{project-root}/_bmad-output/implementation-artifacts/spec-5-7-readiness-checks-speaker-notes-and-the-send-copy.md'
warnings: []
deferred:
  - summary: >-
      Readiness check 1 (overall status no better than the worst of scope, schedule, budget and resourcing) is not built.
    evidence: |-
      The pack has no overall status and no scope/schedule/budget/resourcing areas; the executive summary only lists Workstream/Milestone RAG rows. Adding them changes the pack contract and the Pack writer prompt, which the intent forbids. Question sent to the coordinating session; awaiting the owner's choice (defer, or adapt the check).
    location: >-
      src/delivery_copilot/domain/pack_readiness.py
    severity: medium
  - summary: >-
      No test shows check_readiness itself reporting a source-and-date failure.
    evidence: |-
      Only source_date_failures is tested directly; build_deck always writes a valid footer, so real inputs cannot reach the failure through check_readiness.
    location: >-
      src/delivery_copilot/domain/pack_readiness.py
    severity: low
  - summary: >-
      The cover message still words statuses as RED/AMBER/GREEN while the slides say Off track/At risk/On track.
    evidence: |-
      cover_message.subject_statuses uses entry.value.upper(); the cover message is out of this story's scope and its readiness check compares against it. Owner decision needed.
    location: >-
      src/delivery_copilot/domain/cover_message.py:126
    severity: low
  - summary: >-
      Text fit after the 12 pt minimum and Georgia titles is not checked by any test.
    evidence: |-
      Unverified: the title zone is 0.8 in and table rows grow; settle by opening the decks in PowerPoint (owner approval step).
    location: >-
      src/delivery_copilot/adapters/steerco_template.py
    severity: medium (unverified)
---

<intent-contract>

## Intent

**Problem:** The owner wants the SteerCo Pack to look like a calm consulting deck: warm white page, navy text, one blue accent, serif titles, thin rules. Today it uses a plum and lilac palette with filled table headers. The owner's SteerCo guideline also asks for a few checks the Pack does not run yet.

**Approach:** Replace the palette and title font in the visual standard and in `adapters/steerco_template.py`. Restyle tables, status markers and the cover to match. Add three deterministic readiness checks taken from the guideline. Nothing about content, slide order or the Pack writer's prompt changes.

## Owner decisions (approved by the owner on 2026-12-07: "approve")

- [x] New palette below, replacing plum and lilac.
- [x] Titles in Georgia (serif, ships with macOS, Windows and Office), body stays Arial.
- [x] Status shown as a small dot plus the words `On track` / `At risk` / `Off track` (guideline §5), replacing the filled `RED` / `AMBER` / `GREEN` chips.
- [x] Smallest text raised from 9–10 pt to 12 pt (guideline §8 "nothing below 12 pt"), accepting that footers and Citations take more space.
- [x] The three new readiness checks below.

## Boundaries & Constraints

**Always:**
- Palette (from the owner's template, sampled from its pages):

  | Role | Hex | Used for |
  |---|---|---|
  | Background | `#FBFAF7` warm white | every slide except dividers |
  | Text, titles | `#14213A` navy | titles, body, table text, status words |
  | Accent | `#2D5BE3` blue | section label above the title, list numbers, recommended option, key figure, cover bar |
  | Muted text | `#5A6472` slate | footer, Citations, captions, table headers |
  | Rules | `#C2C5C8` grey | line under the title, table lines |
  | Divider background | `#14213A` navy, white text | section dividers only |
  | Status dots | Okabe–Ito green `#009E73`, amber `#E69F00`, red `#D55E00` | status dots only |
  | Warning text | `#A84800` rust | `[Unverified]` marker |

- Red, amber and green appear only in status dots. The blue accent never marks a status.
- Every text colour on its background meets WCAG AA (4.5:1); a test computes the ratios, not a hand-written list of results.
- A status is never colour alone: the dot always sits next to its words.
- Tables: no vertical lines, no fills. Header row in slate capitals, a navy line under it, light grey lines between rows. Numbers right-aligned.
- Section label (tracker) above each action title, e.g. `SCHEDULE`, in blue small capitals, in the same place on every slide.
- Cover keeps `Confidential` and adds `Pre-read`.
- Placeholders in the review version are marked by text and a blue outline, not a lilac fill.
- `docs/steerco-visual-standard.md` is updated in the same change (palette, fonts, sizes, status, tables) and its Owner decision section is reset for the owner to re-approve.
- The fictional brand stays fictional; no real company's colours or names are cited in code or docs.
- Same deck in, same file out (byte-identical repeat renders), as today.

**New readiness checks** (in `domain/pack_readiness.py`, pure code, G-8):
1. **Overall status:** the overall status on the executive summary may not be better than the worst of scope, schedule, budget and resourcing unless the slide gives a reason. Fails with the slide and the worst area.
2. **Source and date:** every slide that shows a number has a footer with a source and an as-of date in `DD Mon YYYY`.
3. **File name of the send copy:** the final send copy is also written as `<Program>_SteerCo_<YYYY-MM-DD>_pre-read.pptx` (guideline §10), with the date taken from the run, not the clock.

**Never:**
- No new dependency, no embedded fonts, no images or stock graphics.
- No change to the Pack writer's prompt, slide order or which slides exist.
- No LLM involved in any check.

## Acceptance

- Rendering the sample deck uses only the palette colours above (test reads every colour in the .pptx).
- Titles are Georgia, everything else Arial; no text under 12 pt.
- Contrast test passes for every text/background pair.
- Each new readiness check has a failing-then-passing test with a hand-made deck.
- The owner opens the new sample deck and both final .pptx files in PowerPoint and approves the look.
- Full checks pass (ruff, mypy strict, import-linter, pytest incl. slow, gitleaks, no home path).

</intent-contract>

## Code Map

- `src/delivery_copilot/adapters/steerco_template.py` -- palette constants (`INK`, `PLUM`, `LILAC`, `MIST`, `VERMILLION`...), sizes (`SMALL_SIZE` 9 pt, `CHIP_SIZE` 10 pt), title zone (`TITLE_TOP`, `TITLE_HEIGHT`, `RULE_Y`), `branded_theme()` (sets every theme latin font to Arial; major font must become Georgia). Replace the palette with the spec's names, e.g. `BACKGROUND`, `NAVY`, `ACCENT`, `SLATE`, `RULE_GREY`, `STATUS_GREEN/AMBER/RED`, `RUST`, `WHITE` (divider text only).
- `src/delivery_copilot/adapters/steerco_pptx_blocks.py` -- run styling (`set_font`, `highlight` = Lilac fill, `add_run`), bullets (`_bullet`), tables (`draw_table`: Plum header, Lilac banding, Mist borders on all four sides via `_border`/`_fill`), status chips (`_cell` with `CHIP_FILL`), boxes (`draw_box`).
- `src/delivery_copilot/adapters/steerco_pptx.py` -- slide furniture: `_title` (bold Arial; cover/divider sizes), `_rule`, `_footer` (SMALL_SIZE Slate), `_cover` (Plum bar, Plum wordmark, Lilac `Review tag` shape), `_divider` (Plum background), `_content` (White background), `_deterministic` re-zip (keep).
- `src/delivery_copilot/domain/steerco_deck_view.py` -- `RagChip` (label in capitals today), `TableBlock`, `SlideView` (no section label or cover marking field yet).
- `src/delivery_copilot/domain/steerco_deck_values.py:151` `DeckValues.rag()` -- builds `RagChip(entry.value.upper(), ...)`; `deck_date()` gives `DD Mon YYYY`.
- `src/delivery_copilot/domain/steerco_deck.py` -- slide builders (`_cover` with `REVIEW_TAG`, `_executive_summary`, `_milestones`, `_budget`, risks...), `AGENDA_LABELS`, `NO_FOOTER`, footers added near line 393.
- `src/delivery_copilot/domain/steerco_deck_final.py` -- `final_deck()` / `send_copy()` (set `tag=None`); must keep any new cover marking.
- `src/delivery_copilot/domain/pack_readiness.py` -- `ReadinessCheck`, `_Checker`, `deck_style_failures()` (existing footer check), `check_readiness()` order.
- `src/delivery_copilot/application/final_pack.py` -- `FINAL_PACK_FILE`, `SEND_COPY_FILE`, `build_final_pack()` returns `files`; `inputs.context.meeting_date` and `record.program_id` are the run's values.
- `docs/steerco-visual-standard.md` -- sections 2, 3, 5, 8 and Owner decision to rewrite; `docs/command-guide.md:109,136` mention Lilac and the final files.
- Tests: `tests/delivery_copilot/adapters/test_steerco_template.py`, `test_steerco_pptx.py`, `tests/delivery_copilot/domain/test_pack_readiness.py`, `test_steerco_deck.py`, `test_steerco_deck_final.py`, `tests/delivery_copilot/application/test_final_pack.py`, `tests/delivery_copilot/bootstrap/test_bootstrap_finalise_pack.py`, `tests/scripts/test_sample_*`. Sample script: `scripts/sample_steerco_pack.py` (writes `out/steerco-sample.pptx`).
- Read-only: Pack writer prompt and `agents/runtime/skills/steerco-guideline/SKILL.md`, `delivery_contracts/steerco_pack.py` (pack contract), README trace section and all tracing code (another story is editing them).

## Tasks & Acceptance

**Execution (tests first for each):**
- `src/delivery_copilot/adapters/steerco_template.py` -- new palette constants, Georgia `TITLE_FONT`, every text size >= 12 pt, theme major font Georgia / minor Arial, theme colour scheme set to palette colours where it holds RGB values; tracker zone above the title.
- `src/delivery_copilot/domain/steerco_deck_view.py`, `steerco_deck.py`, `steerco_deck_values.py`, `steerco_deck_final.py` -- status words `On track` / `At risk` / `Off track` in `RagChip.label` (other values, e.g. cannot assess, in sentence case, no dot); a `section` label per content slide from one `SECTION_LABELS` map by `SlideKind` (Milestones -> `Schedule`); a cover `marking` (`Confidential · Pre-read`) kept in final and send copy; numeric table columns flagged on `TableBlock` (e.g. `numeric_columns`) so the adapter right-aligns them.
- `src/delivery_copilot/adapters/steerco_pptx_blocks.py`, `steerco_pptx.py` -- warm-white background (cover and content), navy divider with white title, blue cover bar and wordmark, tracker in blue capitals (`cap="all"`) in one fixed place, Georgia titles, tables with no fills and no vertical lines (slate capital headers, navy line under the header, grey lines between rows, numbers right-aligned), status cell = coloured dot run + navy words, placeholders marked without fill, review tag = blue outline no fill, bullets in blue, `Draft recommendation` box heading in blue.
- `src/delivery_copilot/domain/pack_readiness.py` -- checks 1 (see Design Notes), 2 and 3 as new `ReadinessCheck` members with their own failure details and fixes.
- `src/delivery_copilot/application/final_pack.py` -- also write the send copy as `<Program ID>_SteerCo_<meeting date YYYY-MM-DD>_pre-read.pptx` (name built by a pure domain function).
- `docs/steerco-visual-standard.md`, `docs/command-guide.md` -- new palette, fonts, sizes, status, tables, cover; Owner decision section reset to unticked for re-approval; mention the pre-read file.
- Tests asserting plum/lilac or RED/AMBER/GREEN chips -- update to the new standard.

**Acceptance Criteria:**
- Given the sample deck, when it is rendered, then every `srgbClr` in every slide XML part is one of the palette hexes (plus white on the divider), and red/amber/green hexes occur only on status dot runs.
- Given the sample deck, when rendered, then every title run is Georgia, every other run Arial, and no run is under 12 pt.
- Given the palette, when the contrast test computes WCAG ratios for every text colour on its background, then each is >= 4.5:1.
- Given a hand-made deck whose number-bearing slide lacks a footer or whose footer date is not `DD Mon YYYY`, when readiness runs, then a source-and-date failure names that slide; a correct deck passes.
- Given a ready run, when the final pack is built, then its files include `PRG-ERP_SteerCo_<meeting date>_pre-read.pptx`, byte-identical to the send copy, dated from the run, not the clock.
- Given the same deck twice, when rendered, then the bytes are identical.

## Spec Change Log

## Review Triage Log

### 2026-12-07 — Review pass
- verdicts: 30 findings — high 0, medium 4, low 11, false 9, maybe-false 1 (plus 5 intent-audit divergences recorded as rejects below)
- findings:
  - `[low]` `reject` (edge) numeric_columns index beyond the header crashes the render — only code-built tables with constant indexes set it; a guard adds complexity for an unreachable case.
  - `[false]` `reject` (edge) theme slot missing raises AttributeError — python-pptx's fixed blank package has every slot; the test renders it.
  - `[medium]` `patch` (edge) dk1/lt1 kept system colours, so non-palette colours stayed in the theme — both slots now srgbClr NAVY/BACKGROUND; test asserts all 12 slots are palette colours.
  - `[false]` `reject` (edge) status_words lowercases acronyms — RAG Status values reaching it are Red/Amber/Green or "Cannot assess" (rag_gate, overrides); no acronym value exists.
  - `[low]` `reject` (edge) footer date "00 Nov 2026" passes — every footer is built by code from a typed date.
  - `[false]` `reject` (edge) divider title with a digit fails unfixably — the divider title is the fixed text "Appendix".
  - `[false]` `reject` (edge) pre-read name could collide with a fixed final file name — the name always contains "_SteerCo_" and ends "_pre-read.pptx"; no fixed name does.
  - `[medium]` `defer` (edge) readiness check 1 is missing — deliberate: intent gap (no overall status or scope/schedule/budget/resourcing areas in the pack); question sent to the coordinating session; recorded in `deferred`.
  - `[low]` `reject` (edge) only Budget Figure and Risk Score are right-aligned — other columns hold sentences (variance, cost claims), not bare numbers.
  - `[low]` `reject` (blind) code cites owner guideline sections not in the repo's Skill — the spec cites the owner's guideline by section; the writer does not produce status words, footers or file names (code does).
  - `[medium]` `patch` (blind) overridden status note mixed vocabularies (`Off track [Copilot: Amber]`) — note now uses status words (`[Copilot: At risk]`); tests updated.
  - `[false]` `reject` (blind) same as edge status_words finding — see above.
  - `[low]` `patch` (blind) pre-read name used record.program_id, check used context.program_id — final_pack now uses inputs.context.program_id.
  - `[false]` `reject` (blind) unsafe Program ID caught too late — the config loader already restricts Program IDs to letters, digits, - and _.
  - `[low]` `defer` (blind) check_readiness wiring of source-and-date not shown failing — same as verification-gap finding 3, deferred there.
  - `[low]` `reject` (blind) footer source test accepts "Source: x 27 Nov 2026" — footers are code-built; a stricter grammar adds complexity for no reachable case.
  - `[low]` `reject` (blind) more numeric columns — duplicate of the edge finding above.
  - `[maybe-false]` `defer` (blind) text may overflow after 12 pt minimum and Georgia titles — settle by the owner opening the decks in PowerPoint; layout fit was already deferred in Story 5.2.
  - `[low]` `reject` (blind) no Linux metric-compatible Georgia fallback — Linux/LibreOffice is not a target viewer; owner approves in PowerPoint.
  - `[low]` `patch` (blind) template docstring said "approved visual standard" while the standard is a draft for re-approval — "approved" removed.
  - `[low]` `patch` (blind) no-colour status test asserted nothing — replaced by a one-slide render with RagChip("Cannot assess", None).
  - `[low]` `patch` (blind) final folder holds the send copy twice with no guidance — command guide names the pre-read file as the one the DM sends.
  - `[low]` `reject` (blind) APPENDIX label after the Appendix divider; dot glyph read aloud — cosmetic; owner reviews the look.
  - `[false]` `reject` (blind) spec missing from the diff — by design; the spec is the claims file.
  - `[medium]` `patch` (verification-gap) no-colour status path untested — new one-slide render test.
  - `[low]` `patch` (verification-gap) "a source is named" condition untested — added `Source: 27 Nov 2026` bad-footer case.
  - `[low]` `defer` (verification-gap) removing source-and-date from check_readiness fails no test — footers are code-built so real inputs cannot reach it; recorded in `deferred`.
  - `[false]` `defer` (verification-gap other) cover message says `AMBER` while the slide says `At risk` — not a defect of this change: the cover message is out of the intent's scope ("content does not change"); recorded in `deferred` for an owner decision.
  - `[low]` `patch` (intent) palette test read only the review deck — now also final pack and send copy renders.
  - `[false]` `reject` (intent) contrast pairs come from a declared list — the intent asks that ratios be computed, which they are.
  - `[false]` `reject` (intent) section label in full capitals, placeholders underlined, no blue list numbers/key figure, readiness tests use a modified sample deck — recorded design choices in Design Notes (no numbered lists or key-figure element exist in the content); the owner approves the look.

## Design Notes

- **Check 1 has an intent gap**: the pack has no overall status and no scope/schedule/budget/resourcing areas (executive summary rows are Workstreams/Milestones; adding fields would change the pack contract and writer prompt, which Never forbids). A question went to the coordinating session. Until answered, do NOT implement check 1; build everything else. The parent will add it or record it as deferred.
- The status dot is a `\N{BLACK CIRCLE}` run in the status colour before the words; it is a marker, not text, so it is excluded from the contrast test (the words carry the status).
- Section labels and header capitals are styling: store sentence case, render with `cap="all"`, so no text changes in the view.
- Placeholder runs: navy text with a blue dotted underline (`u="dotted"` + `a:uFill`), no highlight; the cover review tag is a rectangle with a 1 pt blue outline and no fill.
- `<Program>` in the pre-read name is the Program ID (file-safe, from config); the date is the run's meeting date.

## Verification

**Commands:**
- `uv run ruff format --check .` -- expected: no changes
- `uv run ruff check .` -- expected: clean
- `uv run mypy` -- expected: no errors
- `uv run lint-imports` -- expected: all contracts kept
- `uv run pytest` -- expected: all pass, coverage thresholds hold
- `uv run python scripts/sample_steerco_pack.py` -- expected: writes `out/steerco-sample.pptx`

## Auto Run Result

Status: done

**Summary:** The SteerCo Pack now uses the consulting palette (warm white, navy, one blue accent), Georgia titles over Arial text with nothing under 12 pt, status dots beside the words On track / At risk / Off track, unfilled tables with slate capital headers and number columns right-aligned, a blue section label above each title, and a cover marked Confidential · Pre-read. Two new readiness checks run (source and DD Mon YYYY date on every slide showing a number; a file-safe pre-read name) and finalise also writes the send copy as `<Program ID>_SteerCo_<meeting date>_pre-read.pptx`. Readiness check 1 is deferred (intent gap: the pack has no overall status or scope/schedule/budget/resourcing areas); no answer came from the coordinating session, so the stated default (defer) applies.

**Files changed:**
- `src/delivery_copilot/adapters/steerco_template.py` -- palette, Georgia/Arial, sizes, tracker zone, theme colours and fonts.
- `src/delivery_copilot/adapters/steerco_pptx_blocks.py` -- runs, placeholders, status dots, unfilled tables, boxes.
- `src/delivery_copilot/adapters/steerco_pptx.py` -- backgrounds, section label, cover, divider, footer.
- `src/delivery_copilot/domain/steerco_deck_view.py` -- section labels, cover marking, numeric columns, box emphasis.
- `src/delivery_copilot/domain/steerco_deck.py`, `steerco_deck_values.py`, `steerco_deck_decisions.py`, `steerco_deck_final.py`, `pack_review.py` -- status words, labels, marking, pre-read name, program ID in the deck context.
- `src/delivery_copilot/domain/pack_readiness.py` -- source-and-date and pre-read-name checks.
- `src/delivery_copilot/application/final_pack.py` -- writes the pre-read file.
- `docs/steerco-visual-standard.md`, `docs/command-guide.md`, `scripts/sample_*.py` -- new standard (reset for owner re-approval), new files and checks.
- Tests under `tests/delivery_copilot/` -- palette, fonts, sizes, contrast, status, tables, readiness, final files.

**Review:** 30 findings + 5 intent-audit divergences. Patched 10 (medium 3: theme system colours, overridden-status note wording, untested no-colour status; low 7). Deferred 4 (check 1; check_readiness wiring test; cover message status words; text fit). Rejected the rest with reasons in the triage log.

**Follow-up review recommended:** true -- three medium findings were patched; the unverified risk is the rendered look and text fit in PowerPoint, which only the owner's review can settle.

**Verification:** `ruff format --check`, `ruff check`, `mypy` (594 files), `lint-imports` (12 kept), `pytest` (5025 passed, 99.36% coverage), `GITHUB_ACTIONS=true pytest` (5025 passed), `pytest -m slow --no-cov` (2 passed). Sample decks rendered; cover checked with a Quick Look thumbnail.

**Residual risks:** text overflow at 12 pt with Georgia titles; status dot is a text glyph read aloud by screen readers; cover message still says RED/AMBER/GREEN.
