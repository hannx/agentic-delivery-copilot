---
title: 'Story 5.2: SteerCo Pack rendered on a fictional template'
type: 'feature'
created: '2026-12-02'
status: 'ready-for-dev'
review_loop_iteration: 0
followup_review_recommended: false
context:
  - '{project-root}/docs/steerco-visual-standard.md'
  - '{project-root}/docs/engineering-guidelines.md'
warnings: [oversized]
deferred: []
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

## Review Triage Log

## Design Notes

The deck view is a domain object so order, drop, move, page numbers and every value are decided (and unit-tested) without python-pptx; the adapter only places and styles runs. Layouts by slide kind: full-width table (Decisions summary), 8 + 4 table and "so what" box (Milestones, Budget, Risks), 6 + 6 (decision detail: options table and recommendation box). Overdue = not done, due date before `DeckContext.meeting_date` (code, not the model). Change requests stay when any row exists (an approved CR or a CR Candidate). Run kinds map to style in the adapter: Citation and review note 9 pt Slate; placeholder Lilac highlight (`a:highlight` inserted before `a:latin` to keep schema order); unverified Rust.

## Verification

**Commands:**
- `uv run ruff format --check` / `uv run ruff check` / `uv run mypy` / `uv run lint-imports` -- clean.
- `uv run pytest`, `GITHUB_ACTIONS=true uv run pytest`, `uv run pytest -m slow --no-cov` -- pass, coverage thresholds hold.
- `uv run python scripts/sample_steerco_pack.py` -- writes `out/steerco-sample.pptx`.

**Manual checks (if no CLI):**
- Owner opens `out/steerco-sample.pptx` in PowerPoint and Keynote: no repair prompt.
