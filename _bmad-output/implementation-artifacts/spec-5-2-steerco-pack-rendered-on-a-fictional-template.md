---
title: 'Story 5.2: SteerCo Pack rendered on a fictional template'
type: 'feature'
created: '2026-12-02'
status: 'done'
baseline_revision: '8286c0ed47152702898fdd8f43b3bdd624fe3be5'
review_loop_iteration: 0
followup_review_recommended: true
context:
  - '{project-root}/docs/steerco-visual-standard.md'
  - '{project-root}/docs/engineering-guidelines.md'
warnings: [oversized]
deferred:
  - summary: >-
      Long content can overflow the slide: tables with many or wrapped rows run over the footer, and long titles or decision questions overlap the block below.
    evidence: |-
      draw_table uses a fixed 0.4 in row height and never compares the table height with the body zone; pack rows and text have no caps. Needs layout rules (row caps per slide, continuation slides or a fit check), likely with Story 5.3 writing rules and Story 5.7 style checks.
    location: >-
      src/delivery_copilot/adapters/steerco_pptx_blocks.py (draw_table), src/delivery_copilot/adapters/steerco_pptx.py
    severity: medium
---

<intent-contract>

## Intent

**Problem:** The DM has no SteerCo Pack yet: nothing turns a structured pack (which the Pack writer, Story 5.3, will fill) into a .pptx on a template, in the FR-18 order, with FR-19 footers and FR-20 Citations, showing only values from the fact resolver and effective state.

**Approach:** A Pydantic pack model in `delivery_contracts` (what 5.3's agent will return: text with `[[fact:<id>]]` tokens, Claims with Citations, IDs of RAG subjects, Risks and CR Candidates). A pure domain builder turns pack + Fact Registry + `EffectiveState` + deck context into an ordered deck view of styled text runs. A python-pptx 1.0.x adapter behind a new ArtifactPort method draws that view on a template generated in code from the approved visual standard (Quillmere Partners).

## Boundaries & Constraints

**Always:** Every number shown comes from `resolve_fact` (a `[[fact:<id>]]` token) or an `EffectiveState` value; RAG Status, Risk Score and CR Candidate status are looked up by stable ID in `EffectiveState`, never written in the pack model. A slide's text is built from runs: text, Citation, placeholder, unverified marker, review note; each Citation is its own run (9 pt Slate, `[WI-142; TR-07-3-U06 · SPK-01]`). RAG chips carry the word in capitals in bold Ink on the Okabe–Ito fill. Arial on every run. 16:9 13.333 × 7.5 in. Footer `Source: Weekly Run <run ID>, Program data as of DD Mon YYYY` left, page number right, on every content slide (Read-back included); none on Cover and section divider. Output is deterministic for the same inputs (fixed core properties, no wall-clock time).

**Never:** No LLM call, no Pack writer (5.3), no checks (5.5), no final/send-copy versions or speaker notes (5.7), no CLI wiring, no real branding (no logo, no real company names; theme and core properties renamed). No number computed in the adapter. No charts in this story.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Full pack | 2 decisions, CRs, no overdue action | Cover, Agenda, Exec summary, Decisions, 2 decision details, Milestones, Budget, Risks, Change requests, Benefits, Actions, Read-back, divider, Appendix | none |
| No CRs | `change_requests` empty | Change requests slide absent; later pages renumber | none |
| Overdue action | an open previous action due before the meeting date | Actions slide right after Agenda | none |
| Unknown fact token | `[[fact:x.y]]` not in registry | placeholder run `[Missing figure]` | none |
| Unknown RAG / Risk / CR ID | ID not a Review Item | placeholder run `[Status]` / `[Score]` | none |
| Overridden item | Override in effect | effective value, plus review note `[Copilot: <original>]` | none |
| Unverified Claim | key in the `ClaimIndex` | Claim, Citation, then `[Unverified]` in Rust | none |
| False-positive Risk | Signal Override `False positive` on the Risk ID | Risk row left out | none |

</intent-contract>

## Code Map

- `src/delivery_contracts/signals.py` -- `Citation` union (WorkItem/Utterance/Fact); `analyst_output.Citations` (unique tuple) for Claims.
- `src/delivery_contracts/base.py` -- `ContractModel`, `Text`, `SourceId`.
- `src/delivery_copilot/domain/facts.py` -- `resolve_fact(registry, id).text` is the only formatter.
- `src/delivery_copilot/domain/number_checks.py:91` -- `split_fact_tokens`, `FactRef` to resolve tokens.
- `src/delivery_copilot/domain/overrides.py:437-497` -- `EffectiveState.items[*]` (`item.kind`, `item.target_id`, `item.original`, `.value`, `.override`); `OverrideKind` (rag_status, risk_score, signal, cr_candidate), `FALSE_POSITIVE_TEXT`.
- `src/delivery_copilot/domain/claims.py` -- `ClaimIndex.reason(text, citations)` for unverified Claims.
- `src/delivery_copilot/ports/artifact.py` -- add `PackArtifactPort.render_steerco_pack(deck) -> bytes`.
- `src/delivery_copilot/adapters/run_report_html.py` -- adapter pattern (class, docstrings, domain errors).
- `docs/steerco-visual-standard.md` -- binding colours, sizes, zones, layouts, Citation style, order.
- `pyproject.toml` / import-linter -- adapters import only ports, domain, contracts.

## Tasks & Acceptance

**Execution:**
- `pyproject.toml`, `uv.lock` -- add `python-pptx>=1.0,<1.1` with uv.
- `src/delivery_contracts/steerco_pack.py` -- `PackClaim`, `DecisionOption`, `Decision`, `MilestoneRow`, `BudgetRow`, `RiskRow`, `ChangeRequestRow`, `PreviousAction` (due date, done), `SteercoPack` -- the structured pack model 5.3 fills.
- `src/delivery_copilot/domain/steerco_deck.py` -- deck view types (`RunKind`, `TextRun`, `Paragraph`, `RagChip`, `TableBlock`, `SlideView`, `SteercoDeck`, `DeckContext`), `pack_citation_label`, `slide_order`, `build_deck(...)` -- order, drop, move, footers, runs, effective-state lookups (split into a second module if > 400 lines).
- `src/delivery_copilot/adapters/steerco_template.py` -- visual-standard constants and `new_presentation()` (16:9, renamed theme, Arial theme fonts, fixed core properties).
- `src/delivery_copilot/adapters/steerco_pptx.py` -- `PptxSteercoRenderer.render_steerco_pack(deck) -> bytes`.
- `scripts/sample_steerco_pack.py` -- hand-built synthetic pack written to gitignored `out/steerco-sample.pptx`; tested.
- `.gitignore` -- add `/out/`.
- tests mirroring each file; README note on the sample deck.

**Acceptance Criteria:**
- Given a rendered pack re-opened with python-pptx, when slide titles are read in order, then they follow FR-18 with the drop/move rules of the matrix and the Read-back slide holds only its title and footer.
- Given each content slide, when its footer shapes are read, then the left one holds source and `DD Mon YYYY` as-of date and the right one holds the slide's page number; the Cover and divider have none.
- Given a Claim with Citations, when its paragraph is read, then a separate run follows it with the bracketed label in 9 pt `#5A6472`.
- Given the package, when every XML part is scanned, then no real-brand term (denylist incl. `Office Theme`, `Microsoft`, `Calibri`) appears and `QUILLMERE` appears on the Cover only.
- Given every displayed number, then it equals the `resolve_fact` text or an `EffectiveState` value.

## Spec Change Log

### 2026-12-02 — Review pass 1
- Trigger: the pack model had no place for the FR-19 decision and risk structures (2–3 options on the same rows cost, timeline, risk; Draft recommendation; deadline; cost of delay; approval sentence; risk owner and ask or "for awareness"), and pack-written bracketed placeholders were not highlighted (visual standard §8).
- Amended (outside the intent contract, applied as patches to the existing code): `DecisionOption` gets `cost`, `timeline`, `risk` Claims; `Decision` gets `deadline`, `cost_of_delay`, `approval`, options 2–3; `RiskRow` gets `owner` (None shows `[Owner]`) and `ask` (None shows "For awareness"); bracketed placeholders in pack text render as placeholder runs; a CR Candidate dismissed as a false positive is left out and the Change requests slide is dropped when no row is left.
- Known-bad state avoided: Story 5.3 filling a model that cannot hold what FR-19 requires.
- KEEP: the domain deck view plus drawing-only adapter, run kinds, footers, determinism, the template, every existing test.

### 2026-12-03 — Owner request: flat shapes and client style files
- Trigger: the owner asked to remove the shadows and to enter a style guide, fonts and colour scheme before generating the deck; she chose the classic consulting look (navy, Georgia titles) as the default and real WCAG AA contrast for text.
- Amended: brand, fonts and colours move from `steerco_template` constants to `SteercoStyle` (`delivery_contracts/steerco_style.py`), loaded by `load_steerco_style` and passed to `PptxSteercoRenderer(style)`; `--style` on `scripts/sample_steerco_pack.py`. Shapes and connectors drop python-pptx's theme style (`p:style`), which drew shadows; tables use the no-style, no-grid table style. The plum look is kept as `config/steerco-styles/quillmere-plum.toml`. Visual standard amended (sections 2, 3, 10).
- KEEP: layouts, zones, sizes, run kinds, determinism, every number from code.
- Scope note: the frozen "Arial on every run", "bold Ink on the Okabe-Ito fill" and AC3 colour values now describe the plum style; the default and client styles keep the same roles with their own values (visual standard section 2).

## Review Triage Log

### 2026-12-02 — Review pass
- verdicts: 40 findings — high 0, medium 10, low 18, false 12, maybe-false 0 (plus 1 orchestrator observation, patched with B15)
- findings:
  - `[false]` `[reject]` (intent) Adapter takes a deck view, not the pack; new PackArtifactPort beside ArtifactPort — the spec's Approach sets a domain builder plus drawing-only adapter (visual standard: the adapter "computes nothing"); a sibling Protocol keeps the HTML port unchanged.
  - `[medium]` `[patch]` (intent) Re-opened file's order compared only with the same view — added a test asserting the literal rendered FR-18 title sequence of the sample deck.
  - `[false]` `[reject]` (intent) Extra divider slide — visual standard §5 and §9 put a section divider before the Appendix.
  - `[false]` `[reject]` (intent) Uncited Claims render bare — readiness (Story 5.7) refuses uncited Claims; 5.2 shows each Citation a Claim has.
  - `[low]` `[reject]` (intent) Citation label differs from the Run Report's long form — the owner-approved standard gives the exact short form `[WI-142; TR-07-3-U06 · SPK-01]`; changing the Run Report is outside this story.
  - `[false]` `[reject]` (intent) Thumbnail and printer-settings parts not scanned — inspected: the thumbnail is a blank white image and the printer settings hold generic US Letter print-ticket keys; no branding.
  - `[false]` `[reject]` (intent) Cover and footer numbers excluded from the G-8 test — they are dates, week and page numbers from code and config (DeckContext), not LLM text.
  - `[low]` `[reject]` (intent) No OOXML schema validation or PowerPoint/Keynote open — the intent assigns the opening check to the owner; schema-order care is in place.
  - `[false]` `[reject]` (intent) Not wired into a Weekly Run — the intent scopes a hand-built pack model.
  - `[medium]` `[patch]` (verification gap) Decision detail slides not checked against their decision — added a domain test per decision, in order.
  - `[medium]` `[patch]` (verification gap) Box shapes and cover line/tag never read back — added adapter tests reading a box and the cover.
  - `[low]` `[patch]` (verification gap) Known RAG subject label never asserted — test now asserts the Review Item labels.
  - `[low]` `[patch]` (verification gap) No PackArtifactPort conformance — typed assignment in a test lets mypy check it.
  - `[low]` `[reject]` (edge) Internal-audience fact printed in the deck — the client-safe check (Story 5.5) must catch a seeded leak; silently masking it in the renderer would hide the leak from that check.
  - `[false]` `[reject]` (edge) Internal fact IDs in Citation brackets — Citations never stay on final slides (5.7 moves them to notes; the send copy strips them).
  - `[medium]` `[patch]` (edge) Dismissed CR Candidate still shown — false-positive CR Candidates left out; tested.
  - `[medium]` `[patch]` (edge) CR slide kept when every row is dismissed — slide dropped when no visible row remains; tested (shares the fix above).
  - `[medium]` `[defer]` (edge) Table runs over the footer with many or wrapped rows — real; the fix (row caps, continuation slides or a fit check) needs layout rules the spec does not give; deferred, see frontmatter; the owner's visual check covers the sample.
  - `[medium]` `[defer]` (edge) Long decision question overlaps the options table — same layout-fit root cause; deferred with it.
  - `[false]` `[reject]` (edge) TableBlock shape mismatch raises — only the builder makes TableBlocks and it always matches; a loud failure on an unreachable input is correct.
  - `[low]` `[patch]` (edge) Cover paragraphs run together — each body paragraph now its own pptx paragraph.
  - `[low]` `[reject]` (edge) Sample script traceback on a bad --out — developer script; a traceback is clear enough.
  - `[false]` `[reject]` (edge) Due dates and raw digits in pack text unchecked — the number check on pack text is Story 5.5; due dates are dates (checked as Citations there).
  - `[false]` `[reject]` (edge) Read-back has a title rule — the rule is part of every content slide's layout (standard §4); the slide has no content.
  - `[low]` `[reject]` (blind) Internal facts reach the client deck — duplicate of the edge finding; same reason.
  - `[false]` `[reject]` (blind) No runtime number check on pack text — Story 5.5 owns the number check.
  - `[low]` `[reject]` (blind) G-8 test regexes loose — test-only; tightening needs input-derived ID lists, more than a direct correction.
  - `[medium]` `[defer]` (blind) Table overflow — same layout-fit root cause; deferred.
  - `[medium]` `[defer]` (blind) No text length limits for titles, cover and boxes — same root cause; title length is a Story 5.5/5.7 style check.
  - `[low]` `[patch]` (blind) Empty Decisions summary is a bare header — now one row "No decisions are sought this period"; other empty boxes rejected (the writer always fills them).
  - `[low]` `[patch]` (blind) Cover body paragraphs run together — same fix as the edge finding.
  - `[low]` `[reject]` (blind) Layout silently ignores unexpected blocks — the builder never makes them; a validator adds code for an unreachable case.
  - `[low]` `[reject]` (blind) File timestamps fixed at 1 Jan 2026 — cosmetic package metadata; keeping it constant is what makes bytes reproducible.
  - `[low]` `[reject]` (blind) False-positive filter only on Risks — CR part patched; decisions and Claims citing a Signal are not Review Items the deck can match.
  - `[low]` `[reject]` (blind) Review markers have no switch — the final version is Story 5.7; review notes have their own run kind.
  - `[low]` `[patch]` (blind) Port has no conformance test — same fix as the verification-gap finding.
  - `[low]` `[reject]` (blind) Determinism tested in one process — python-pptx is pinned in uv.lock; a digest test would be brittle across library bumps.
  - `[low]` `[reject]` (blind) DeckContext not validated — built by code from config and the run record, never from outside input.
  - `[medium]` `[patch]` (blind) Pack model lacks FR-19 structures (milestone dates, budget figure shape) — merged with the orchestrator's observation: decision options now have Cost/Timeline/Risk rows, deadline, cost of delay, approval sentence and a "Draft recommendation" box; Risks have owner and ask or "For awareness"; milestone comparisons stay in the variance Claim (dates are not facts); pack-written placeholders now highlighted.
  - `[false]` `[reject]` (blind) highlight() fails before set_font — every caller sets the font first; a loud failure on an unreachable order is correct.

### 2026-12-03 — Review of the style change (blind, edge case, verification gap, acceptance)
- `[high]` `[patch]` Review notes on RAG chips were 9 pt muted text on the chip fill (default 1.75-2.66:1; already so on main) while the docs promise 4.5:1 -- notes on a chip are drawn in the text colour, which is checked on each fill; tests.
- `[medium]` `[patch]` One font list for both roles: a serif body font passed silently though only Arial-width body text was checked -- separate title and body lists; test.
- `[medium]` `[patch]` Default cover wordmark changed from the approved `QUILLMERE` to `QUILLMERE PARTNERS`, and the brand doubled as file author -- new `wordmark` field (default `QUILLMERE`); `brand` is the file author and theme name only; tests.
- `[low]` `[patch]` Placeholder in a title not contrast-checked on its highlight -- title on tint added; test.
- `[low]` `[patch]` Visual standard sections 1-8 still named plum colours -- role mapping added to section 2; section 10 covers wordmark, chip notes, font roles; sample docstring and test name updated.
- `[low]` `[patch]` Weak tests: default.toml test passed on an empty file; determinism only for the default style; git-ignore test read text; primary, warning-on-tint, red and amber chip pairs and app.xml escaping untested -- key-set test, styled determinism test, `git check-ignore` test, contrast cases, escaping test (two checked against mutated code).
- `[low]` `[patch]` Names with XML-invalid characters (U+FFFE, DEL) passed validation; UTF-8 files with a byte-order mark refused -- both fixed; tests.
- `[defer]` The style is chosen only by `sample_steerco_pack.py --style` (not `sample_pack_draft.py`, not Program config or the CLI) and the font warning is written by the script -- wire with the CLI and composition root (Story 5.7), as a logged warning.
- `[defer]` A placeholder in a tinted table row has the same highlight as the row (pre-existing on main: Lilac on Lilac) -- needs a separate highlight colour; owner decision on the look.
- `[reject]` on_primary on tint unchecked -- divider titles never carry placeholders.
- `[reject]` Rule colour and RAG fills not contrast-checked or required distinct -- lines are decoration; the RAG word is always on the chip (documented).
- `[reject]` Chip-label error prefixed `<file>:`; RAG failures shown only after colour failures are fixed -- the message names the pair; a second run lists the rest.
- `[reject]` Font names with padding spaces -- not shown reachable from a style guide.
- `[reject]` Intent contract and AC3/AC4 not rewritten -- fixing them edits the spec; scope note added to the change log.

## Design Notes

The deck view is a domain object so order, drop, move, page numbers and every value are decided (and unit-tested) without python-pptx; the adapter only places and styles runs. Layouts by slide kind: full-width table (Decisions summary), 8 + 4 table and "so what" box (Milestones, Budget, Risks), 6 + 6 (decision detail: options table and recommendation box). Overdue = not done, due date before `DeckContext.meeting_date` (code, not the model). Change requests stay when any row exists (an approved CR or a CR Candidate). Run kinds map to style in the adapter: Citation and review note 9 pt Slate; placeholder Lilac highlight (`a:highlight` inserted before `a:latin` to keep schema order); unverified Rust.

## Verification

**Commands:**
- `uv run ruff format --check` / `uv run ruff check` / `uv run mypy` / `uv run lint-imports` -- clean.
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- pass, coverage thresholds hold.
- `uv run python scripts/sample_steerco_pack.py` -- writes `out/steerco-sample.pptx`.

**Manual checks (if no CLI):**
- Owner opens `out/steerco-sample.pptx` in PowerPoint and Keynote: no repair prompt.

## Auto Run Result

Status: done

**Summary:** A hand-built (later: Pack writer) structured pack renders to a 16:9 .pptx on a fictional Quillmere Partners template generated in code. A pure domain builder (`build_deck`) decides everything: FR-18 order with a section divider before the Appendix, Change requests dropped when no row is left (approved CRs or CR Candidates not dismissed as false positives), Previous actions moved right after the Agenda when an open action is past due before the meeting date, an empty Read-back slide, FR-19 footers (source and `DD Mon YYYY` as-of date left, page number right) on every content slide. Every number is `resolve_fact` text of a `[[fact:<id>]]` token; RAG Status, Risk Score and CR Candidate status are effective values from `EffectiveState` by stable ID, with the copilot's original as a review note when overridden. Each Claim's Citation is its own 9 pt Slate run (`[WI-142; TR-07-3-U06 · SPK-01]`), then `[Unverified]` in Rust when the Claim is unverified; placeholders (code's and the pack's own bracketed ones) are highlighted in Lilac. Decision slides show 2–3 options on rows Cost / Timeline / Risk and a "Draft recommendation" box with owner, deadline, cost of delay and approval sentence; Risks show owner and ask or "For awareness". The adapter only draws, and the same deck gives identical bytes.

**Files:**
- `pyproject.toml`, `uv.lock` -- python-pptx 1.0.x.
- `src/delivery_contracts/steerco_pack.py` -- the structured pack model.
- `src/delivery_copilot/domain/steerco_deck_view.py` -- deck view types.
- `src/delivery_copilot/domain/steerco_deck_values.py` -- the only value source: facts, effective values, Citation labels, placeholders.
- `src/delivery_copilot/domain/steerco_deck.py` -- order, drop/move, footers, slides.
- `src/delivery_copilot/domain/steerco_deck_decisions.py` -- decision summary and detail slides.
- `src/delivery_copilot/ports/artifact.py` -- `PackArtifactPort`.
- `src/delivery_copilot/adapters/steerco_template.py` -- visual standard constants, renamed Arial theme, fixed properties.
- `src/delivery_copilot/adapters/steerco_pptx.py`, `steerco_pptx_blocks.py` -- the renderer.
- `scripts/sample_steerco_pack.py` -- sample deck to gitignored `out/steerco-sample.pptx`.
- `.gitignore`, `README.md` -- `/out/`, sample-deck section.
- tests for each.

**Review:** 40 findings (high 0, medium 10, low 18, false 12). Patched: medium 5 entries (literal rendered order test, decision detail test, box and cover read-back, false-positive CR Candidates and slide drop, FR-19 decision and risk structures plus pack placeholders), low 4 (label test, port conformance, cover paragraphs, empty Decisions row). Deferred 1 (medium): long content can overflow a slide (no fit rules yet). Rejected 30 with reasons in the triage log (12 false; lows such as internal-fact masking, which would hide leaks from the Story 5.5 check).

**Follow-up review recommended: true.** Five medium entries were patched in one pass, including a pack-model change. Unverified risk: nobody has looked at the slides by eye; text fit in tables and boxes and the absence of a repair prompt in PowerPoint and Keynote rest on the owner's check.

**Verification:** ruff format/check clean; mypy strict clean (456 files); lint-imports 11 kept; pytest 4072 passed, 99.46% coverage; `GITHUB_ACTIONS=true` pytest 4072 passed; slow 2 passed; domain coverage 99.8%; sample written to `out/steerco-sample.pptx`.

**Residual risks:** layout overflow with many or long rows (deferred); adapter tests were written after the adapter code (not seen red first); charts not built in this story; python-pptx internals (`get_or_add_rPr`, `_tc`) used for highlight and cell borders.
