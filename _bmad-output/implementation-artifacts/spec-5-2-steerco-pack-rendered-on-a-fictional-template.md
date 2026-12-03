---
title: 'Story 5.2: SteerCo Pack rendered on a fictional template'
type: 'feature'
created: '2026-12-03'
status: 'done'
baseline_commit: 'ebe25daaf59548e87ff357fb2f7c49dad779be08'
route: 'dispatch'
review_loop_iteration: 0
context:
  - '{project-root}/docs/engineering-guidelines.md'
---

<frozen-after-approval reason="human-owned intent — do not modify unless human renegotiates">

## Intent

**Problem:** The copilot has no SteerCo Pack: nothing turns a run's facts and effective state into a .pptx deck in the agreed slide order (FR-18, FR-19, FR-20).

**Approach:** A structured pack model (domain) says what each slide holds; prose refers to numbers only as fact tokens and to RAG Statuses only by subject ID. A pure domain function builds the render view: final slide order, resolved fact values (`resolve_fact`), effective RAG values (`effective_state`), footers and, in the review variant, Citations next to Claims. A python-pptx adapter behind a new ArtifactPort method draws the view on a fictional template defined by a theme.

**Owner decision (2026-12-03), visual standard:** classic consulting style. White content slides; navy cover; title text navy `#0B2545`; accent blue `#1F5AA6`; light blue `#8DA9C4`; greys `#262626` body, `#7F7F7F` labels and footer, `#D9D9D9` rules, `#F2F2F2` table header fill. RAG as dot plus word: Green `#2E7D4F`, Amber `#E0A100`, Red `#C0392B`, Cannot assess grey. Fonts Georgia (titles) and Arial (body). 16:9. Each content slide: small uppercase accent section label, one-sentence action title, thin rule under it, footer "Source: … | As of …" left and page number right. Fictional firm "Northwind Advisory", no logos, no real names.

## Boundaries & Constraints

**Always:**
- FR-18 order: Cover; Agenda and decisions sought; Executive summary; Decisions required; one detail slide per decision; Milestones vs baseline; Budget and forecast; Top risks and issues; Change requests; Benefits and KPIs; Previous actions and next period; Read-back; Appendix.
- Change requests dropped when the pack has no CRs and no CR Candidates. Previous actions and next period moves right after the Agenda when any previous action is overdue (due date before the as-of date, not done). Read-back is a slide with its title only.
- Every slide except the Cover has the footer; page numbers count all slides.
- Numbers appear only through fact tokens resolved by `resolve_fact`; a token naming an unknown fact raises a specific error (no silent text). RAG values come only from `effective_state`.
- Text is set as plain text runs (no markup interpretation); a slide's text never overflows silently: long tables continue on a numbered continuation slide (table title gets "(cont.)").
- Review variant shows each Claim's Citations in small grey text after it; final variant puts no Citation on slides (Story 5.7 moves them to notes).
- Theme values live in one adapter module; the visual standard is written down in `docs/pack-visual-standard.md`.

**Never:**
- No model call, no Pack writer, no cover message, no checks (Stories 5.3–5.5); no pipeline wiring or run-folder writes (Story 5.3 adds the pack to the Weekly Run).
- No charts in this story (tables only); no Slack, no send copy.
- No real branding, names or figures in the template, fixtures or sample.

## I/O & Edge-Case Matrix

| Scenario | Input / State | Expected Output / Behavior | Error Handling |
|----------|--------------|---------------------------|----------------|
| Full pack | model with 2 decisions, CRs, no overdue actions | 14 slides in FR-18 order, 2 decision details | none |
| No CRs | no CRs, no CR Candidates | Change requests slide absent, page numbers continuous | none |
| Overdue action | one previous action due before as-of, not done | Actions slide second after Agenda | none |
| Override | WS-FIN proposed Green, DM Override Red | Executive summary shows Red | none |
| Unknown fact | token `[[fact:nope]]` | nothing written | `UnknownPackFactError` names the fact and slide |
| Unknown subject | RAG subject ID not among Review Items | nothing written | `UnknownPackSubjectError` |
| Long risk table | 14 risks, 7 rows per slide | Top risks + 1 continuation slide | none |

</frozen-after-approval>

## Code Map

- `src/delivery_copilot/domain/facts.py` -- `resolve_fact(registry, id) -> ResolvedFact` (`.text`); the only formatter.
- `src/delivery_copilot/domain/number_checks.py` -- `split_fact_tokens(text)` -> `str | FactRef`; reuse for token resolution.
- `src/delivery_copilot/domain/followup.py` -- `citation_label(citation)`; reuse for review Citations.
- `src/delivery_copilot/domain/overrides.py` -- `RunReview`, `effective_state(review) -> EffectiveState` (`.items[*].item.kind/.target_id`, `.value`); RAG subjects are `OverrideKind` rag_status items.
- `src/delivery_contracts/signals.py` -- `Citation` union; `src/delivery_contracts/facts.py` -- `FactRegistry`.
- `src/delivery_copilot/ports/artifact.py` -- add `PackArtifactPort.render_pack(view) -> bytes`.
- `src/delivery_copilot/adapters/run_report_html.py` -- adapter style to mirror; `domain/errors.py` -- `CopilotError` hierarchy.
- `pyproject.toml` -- add `python-pptx>=1.0,<1.1`; import-linter keeps domain free of pptx.

## Tasks & Acceptance

**Execution:**
- [x] `pyproject.toml`, `uv.lock` -- add python-pptx 1.0.x (and stubs or a typed shim) -- pinned stack.
- [x] `src/delivery_copilot/domain/pack.py` -- `PackText` (text + Citations), slide content models, `SteerCoPack`, `PackVariant` (review/final), `pack_slide_order(pack, as_of)` -- the model 5.3 fills and the FR-18 rules.
- [x] `src/delivery_copilot/domain/pack_view.py` -- `build_pack_view(pack, registry, effective, variant) -> PackView` (slides with resolved strings, RAG values, footers, page numbers, continuation slides) -- G-8 and AD-16 in one pure function.
- [x] `src/delivery_copilot/domain/errors.py` -- `UnknownPackFactError`, `UnknownPackSubjectError`.
- [x] `src/delivery_copilot/ports/artifact.py` -- `PackArtifactPort`.
- [x] `src/delivery_copilot/adapters/pptx_theme.py`, `adapters/pack_pptx.py` -- theme constants and the renderer (one drawing function per slide layout).
- [x] `scripts/render_sample_pack.py` + `tests/fixtures/pack/sample_pack.py` -- fictional sample (seed-42-shaped facts) written to a .pptx for the owner; tested.
- [x] tests mirroring each module; `docs/pack-visual-standard.md`; README section.

**Acceptance Criteria:**
- Given a rendered pack, when re-opened with python-pptx, then slide count, order, titles, footers and page numbers match the view, and every text box fits its slide.
- Given the review variant, when rendered, then each Claim's Citation labels appear next to it; given the final variant, then no slide text contains a Citation label, Work Item ID or Speaker ID.
- Given any rendered pack, when its XML is validated against python-pptx's package and re-saved, then no error is raised (owner opens the sample once in PowerPoint and Keynote).

## Implementation Notes

- 2026-12-03: The sample pack lives in `scripts/sample_pack.py` (not `tests/fixtures/pack/`), so both the owner script and the tests import it from the scripts path that pytest and mypy already use.
- The view types moved to `domain/pack_layouts.py` and `pack_view.py` keeps the builder, to stay under the ~400-line module guideline.
- python-pptx 1.0.2 ships `py.typed` but leaves some methods unannotated (`RGBColor.from_string`, `TextFrame.add_paragraph`, `FillFormat.solid`); the adapter calls them through typed handles instead of `# type: ignore`.
- Text styles are one frozen `_Style` value per run (PLR0913 keeps helpers to five arguments).
- RAG in table cells is a coloured dot character before the word (python-pptx cannot place shapes inside cells); on the Executive summary it is an oval shape named `RAG <n>`.
- Full suite: 3993 passed, 99.45% coverage. `tests/test_secret_scan.py` (4 errors) and `tests/test_network_guard.py::test_inet_connect_fails_the_test[10]` (1 failure) fail the same way on the baseline commit in this sandbox: no `gitleaks` binary, and the sandbox's network setup. CI runs them.
- Manual: the sample review deck was rendered to PDF with LibreOffice and every slide inspected: order, footer, page numbers, RAG dots and Citations correct; no overflow.

## Spec Change Log

- 2026-12-03, owner request after first look: remove shadows; let a client style guide (brand, fonts, colour scheme) be entered before generating. Added `PackStyle` contract with contrast validation, `load_pack_style` (TOML), `config/pack-styles/default.toml` and `example-client.toml`, `PptxPackRenderer(style)`, `--style` on the sample script. Shapes drop python-pptx's theme style (`p:style`), which LibreOffice and PowerPoint drew as a shadow. `pptx_theme.py` now holds geometry and sizes only. Tests first; 4040 pass, coverage 99.41%. After review: true WCAG AA text contrast (default grey `6D6D6D`), font-fit warning, no table grid, client style files kept out of git; 4054 pass, coverage 99.42%.

## Review Triage Log

### 2026-12-03 — Review pass (blind, edge case, verification gap)
- `[medium]` `[patch]` Text outside tables could overflow (lists, cards, options, question, ask, wrapped table rows, list under the actions table) and the fit test checked only shape outlines -- new `domain/pack_fit.py` budget shared with the theme; tables split by estimated row height, lists continue on "(cont.)" slides, the Next period list moves to its own slide when it does not fit, text that cannot continue raises `PackTextTooLongError`; renderer sizes rows from `row_lines`; tests for each.
- `[medium]` `[patch]` Fact tokens in plain fields (owners, names, IDs, source) printed literally; malformed tokens passed through -- `_Resolver.plain` and the prose parts refuse any token marker with `UnknownPackFactError`; tests.
- `[medium]` `[patch]` Final deck showed a CR Candidate's Signal ID (SIG-010-004) -- final variant shows "Proposed" for a Signal-ID-shaped CR ID; test.
- `[medium]` `[patch]` Actions slide statuses (Overdue/Open) and Next period list untested -- view test with done, overdue and open actions and the list.
- `[medium]` `[patch]` RAG "dot plus word" in table cells and cards untested -- adapter test reads Milestones status cells and card status boxes with dot colours.
- `[medium]` `[patch]` Import-linter did not stop domain importing pptx -- `include_external_packages = true` and `pptx` forbidden in the domain contract; shown failing with a planted import, passing without.
- `[low]` `[patch]` Unknown effective RAG value silently became "Cannot assess" -- raises `InvalidPackRagError`; test.
- `[low]` `[patch]` Decisions sought typed twice on the Agenda -- field removed; listed from the decisions; test.
- `[low]` `[patch]` Empty tables showed a bare header -- "None this period" row; test.
- `[low]` `[patch]` Renderer emphasised the first status card on its own; hard-coded rule sizes, dot ratio, cover offset; recommended option rule not thicker as documented -- all cards equal, constants moved to `pptx_theme.py`, recommended rule thicker; test.
- `[low]` `[patch]` Status cards unbounded -- at most five (model validation); test.
- `[low]` `[patch]` uv.lock header changed from revision 5 to 3 (older local uv) -- regenerated with uv 0.13.12: header unchanged, only the three new packages added.
- `[low]` `[patch]` Tests found slides by index; continuation slides never rendered; title test would fail once titles carry Citations -- helpers find slides by kind; rendered continuation test; title compared with startswith.
- `[low]` `[patch]` No view-level test of continuous page numbers without Change requests -- added.
- `[low]` `[reject]` RAG subjects keyed by ID only, not type -- Workstream and Milestone IDs never share an ID in the contracts' ID shapes; a type key adds a lookup dimension for a case not shown reachable.
- `[low]` `[reject]` Control characters in text -- Text fields come from validated models and the Pack writer's structured output; not shown reachable.
- `[low]` `[reject]` `--out .` gives a traceback in the owner script -- developer-only misuse of a demo script.
- `[low]` `[reject]` No CR Candidate type in the model -- status text is enough for this story's drop rule (rows present or not); Story 5.3 fills rows from CR Candidates by ID.
- `[false]` `[reject]` Decision detail ref without index raises KeyError -- only `pack_slide_order` creates refs and always sets the index for detail slides.
- `[false]` `[reject]` Milestone forecast and option texts let the model write dates -- by the epic's design dates and IDs are checked as Citations, not as numbers (Story 5.5); numbers are fact tokens.
- `[false]` `[reject]` Spec status in-review vs sprint-status in-progress -- the workflow sets them at different steps; both move to done at completion.
- `[reject]` (out of scope by intent) Final deck can show internal facts -- the client-safe check is Story 5.5 ("Never: no checks").
- `[reject]` (out of scope by intent) Work Item or Speaker IDs written into prose reach the final deck -- the final-deck ID check is Story 5.7 (FR-20 readiness); this story keeps Citations off final slides.
- `[reject]` (out of scope by intent) Action-title word limit and style -- FR-19 style rules are Story 5.7 readiness checks; this story refuses only titles that cannot fit two lines.
- `[reject]` Spec names `pack_slide_order(pack, as_of)` but code reads `pack.as_of` -- fixing it edits this build's spec.

### 2026-12-03 — Review of the style change (blind, edge case, verification gap, acceptance)
- `[medium]` `[decision→patch]` Contrast check claimed WCAG AA but holds small grey text (9 pt footer, Citations, table headers, 12 pt card reasons) and the 11 pt bold brand to the 3:1 large-text minimum; WCAG needs 4.5:1. The approved grey `7F7F7F` is 4.0:1 on white and 3.6:1 on the header fill, so a true check rejects the default. Owner chose real WCAG: every text pair needs 4.5:1; default grey darkened to `6D6D6D` (5.17:1 on white, 4.62:1 on the header fill); tests.
- `[medium]` `[decision→patch]` A client font wider than Georgia/Arial can overflow boxes that passed the fit checks (fit budget is characters per line measured for those two fonts). Owner chose a warning: fonts outside a list of fonts no wider than Georgia/Arial print a warning to check the deck; `PackStyle.untested_fonts()`; tests.
- `[medium]` `[patch]` A style file that is not UTF-8 crashes with a traceback (`UnicodeDecodeError` not caught) instead of exit 2 with a reason [adapters/config_toml.py:88]. Fixed: refused as "not UTF-8 text"; test.
- `[medium]` `[patch]` Table cell borders come from python-pptx's built-in table style (white theme grid), not the style; visible on a non-white background [adapters/pack_pptx.py `_table`]. Fixed: tables use Office's "No Style, No Grid" style; test; checked on a cream background.
- `[medium]` `[patch]` Rendered colours of accent, accent_light, cover_text, muted, rule, table_header and table body fill never asserted with a non-default style; the default-renderer test compares byte lengths only; empty brand untested [tests/delivery_copilot/adapters/test_pack_pptx.py]. Fixed: one test with every colour changed reads a shape per colour; default-renderer test compares slide XML; empty-brand test.
- `[medium]` `[patch]` A real client's style file could be committed to this public repo: docs say to create `config/pack-styles/<client>.toml` in the repo, nothing ignores it [.gitignore, docs]. Fixed: `.gitignore` keeps all but `default.toml` and `example-client.toml` local; docs say so.
- `[low]` `[patch]` Editing `default.toml` changes nothing (built-in `PackStyle()` is used without `--style`); file and docs must say it is a template mirroring the built-in default [config/pack-styles/default.toml, docs]. Fixed: file header and docs.
- `[low]` `[patch]` Documented error text does not match the real message (`.1f` rounding gives "1.2:1"; a 4.46 ratio prints "4.5:1, below 4.5:1"; suffix omitted) [delivery_contracts/pack_style.py:112, docs]. Fixed: ratio rounded down to two decimals; docs show the real message; test.
- `[low]` `[patch]` Only the first failing contrast pair is reported although the loader promises every failing field [delivery_contracts/pack_style.py `_check_contrast`]. Fixed: all failing pairs in one message; test.
- `[low]` `[patch]` Brand accepts newlines/control characters and whitespace-only values; `##1F5AA6` accepted by `lstrip` [delivery_contracts/pack_style.py]. Fixed: one-line brand, blank means none, single `#` only; tests.
- `[defer]` The style is chosen only by the sample script's `--style`; no Program config names a style yet -- no production composition root exists; Story 5.3 (Pack writer) wires the renderer and should take the style from Program config (NFR-3).
- `[low]` `[reject]` RAG colours not contrast-checked or required distinct -- RAG is always dot plus word (spec); the approved amber and grey are below 3:1 by design.
- `[low]` `[reject]` `rule` equal to `background` hides separators -- unlikely in a client guide; cosmetic.
- `[low]` `[reject]` Font names with padding spaces -- unlikely; Office trims in practice; adds a validator for no shown case.
- `[low]` `[reject]` `_flat` also drops the theme `fontRef` -- bars and dots carry no text.
- `[reject]` Frozen constraint "theme values live in one adapter module" and new behaviour not added as ACs -- fixing it edits the spec; the owner's request on 2026-12-03 is recorded in the Spec Change Log.

## Design Notes

Why a view: the renderer must not decide anything (ArtifactPort computes nothing). The view is plain strings and enums per slide, so tests check order, values and footers without opening a .pptx, and the adapter only draws. Rows per table slide are a named constant in the view builder, so continuation is decided in the domain.

## Verification

**Commands:**
- `uv run ruff format --check .` / `uv run ruff check .` / `uv run mypy` / `uv run lint-imports` -- clean.
- `uv run pytest` -- all pass, coverage thresholds hold.
- `uv run python scripts/render_sample_pack.py --out /tmp/sample-pack.pptx` -- writes a 14-slide deck.

**Manual checks:**
- Render the sample to PNG via LibreOffice and look at every slide: nothing overflows, colours and fonts match the standard.
