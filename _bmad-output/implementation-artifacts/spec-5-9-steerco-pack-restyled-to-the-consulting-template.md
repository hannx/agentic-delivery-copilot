---
title: 'Story 5.9: SteerCo Pack restyled to the consulting template'
type: 'feature'
created: '2026-12-07'
status: 'approved'
context:
  - '{project-root}/docs/steerco-visual-standard.md'
  - '{project-root}/docs/engineering-guidelines.md'
  - '{project-root}/_bmad-output/implementation-artifacts/spec-5-2-steerco-pack-rendered-on-a-fictional-template.md'
  - '{project-root}/_bmad-output/implementation-artifacts/spec-5-7-readiness-checks-speaker-notes-and-the-send-copy.md'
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
