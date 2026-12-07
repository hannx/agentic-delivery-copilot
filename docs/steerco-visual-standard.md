# SteerCo Pack: visual standard

Status: **DRAFT for re-approval (Story 5.9, 7 Dec 2026).** First approved on 2 Dec 2026 for Story 5.2; Story 5.9 restyles the pack to a calm consulting template (warm white, navy, one blue accent, serif titles, thin rules), with the owner's decisions of 7 Dec 2026. The owner re-approves this text after opening the new sample deck.

This is the short visual standard that Story 5.2 needs before Claude Code builds the fictional .pptx template (PRD FR-18, Open Question 10). It sets colours, fonts and layout only. What the slides say is set by the SteerCo guideline Skill and the Pack writer (Story 5.3); the readiness checks are Story 5.7. The template sits behind ArtifactPort's pptx adapter (python-pptx 1.0.x), which renders a structured pack model and computes nothing.

## 1. Fictional brand

- **Name:** *Quillmere Partners*, a made-up delivery consultancy. It appears as a plain-text wordmark `QUILLMERE` on the cover only. No logo image, no real company's name, colours or fonts.
- **Client and Program names** come from the synthetic Program config, never typed into the template.

## 2. Colour palette

| Role | Name | Hex | Used for |
|---|---|---|---|
| Background | Warm white | `#FBFAF7` | Every slide except section dividers |
| Text, titles | Navy | `#14213A` | Titles, body, table text, status words |
| Accent | Blue | `#2D5BE3` | Section label above the title, bullets, the Draft recommendation heading, cover bar and wordmark, placeholder underline, review tag |
| Muted text | Slate | `#5A6472` | Footer, Citations, review notes, cover marking, table headers |
| Rules | Grey | `#C2C5C8` | Line under the title, lines between table rows, box outlines |
| Divider background | Navy | `#14213A` | Section dividers only, with a white title |
| Status dot, on track | Okabe–Ito green | `#009E73` | Status dots only |
| Status dot, at risk | Okabe–Ito amber | `#E69F00` | Status dots only |
| Status dot, off track | Okabe–Ito red | `#D55E00` | Status dots only |
| Warning text | Rust | `#A84800` | `[Unverified]` marker |

**Status is never colour alone.** Red, amber and green appear only in the small status dot, and the dot always sits next to its words: `On track`, `At risk` or `Off track`, in navy. A printed black-and-white copy still shows the status. The three dot colours come from the Okabe–Ito palette, chosen to stay distinguishable for the common types of colour blindness. The blue accent never marks a status. A status with no colour (for example `Cannot assess`) shows its words without a dot.

**Contrast.** Every text colour meets WCAG AA (4.5:1) on its background: navy, blue, slate and rust on warm white, and white on navy. A test computes the ratios from the hex values; the dots are markers, not text, so they are not in it.

## 3. Fonts

- **Georgia** for titles (action titles, cover title, divider title): a serif that ships with Windows, Office and macOS.
- **Arial** for everything else.
- Neither is embedded (python-pptx cannot embed fonts); both are on every machine that opens the pack in PowerPoint or Keynote. **Fallback:** Times New Roman for Georgia; Helvetica, then Liberation Sans or Arimo (Linux, LibreOffice) for Arial.
- **Nothing below 12 pt** (SteerCo guideline section 8), so footers and Citations take a little more space than before.

| Text | Font | Size | Weight |
|---|---|---|---|
| Cover title | Georgia | 36 pt | Regular, navy |
| Divider title | Georgia | 28 pt | Regular, white on navy |
| Action title | Georgia | 24 pt (never below 20 pt) | Regular, navy |
| Section label | Arial | 12 pt | Bold, blue, capitals, letter-spaced |
| Body text | Arial | 14 pt (never below 12 pt) | Regular, navy |
| Table text | Arial | 12 pt | Regular, navy; header row in slate capitals |
| Status | Arial | 12 pt | Coloured dot, then the words in navy |
| Footer, Citations, review notes | Arial | 12 pt | Regular, slate |
| Cover marking | Arial | 12 pt | Regular, slate |

## 4. Slide size, margins and grid

- **16:9, 13.333 × 7.5 in** (PowerPoint's default widescreen).
- **Margins:** 0.5 in left and right, 0.4 in top, 0.2 in bottom.
- **Grid:** 12 columns with 0.2 in gutters across the 12.333 in content width. Text blocks and tables snap to whole columns (common splits: 12, 8 + 4, 6 + 6).
- **Zones, top to bottom:** section label 0.3–0.55 in, title zone 0.55–1.35 in (up to two lines), a 1 pt grey rule at 1.4 in, body zone 1.55–6.8 in, footer zone 6.95–7.3 in. Nothing but the footer goes in the footer zone.

## 5. Layouts

**Title slide (Cover).** Warm white background with a 0.25 in blue bar down the left edge. `QUILLMERE` wordmark top left (14 pt, bold, blue, letter-spaced). Cover title on the left third of the height, e.g. "Steering Committee: [Program name]", then a 16 pt line with the meeting date and reporting week. At the bottom left the marking `Confidential · Pre-read` (12 pt slate), kept on the final pack and the send copy. In the review version a tag with a 1 pt blue outline and no fill reads `DRAFT FOR REVIEW`. No footer, no section label and no page number on the cover.

**Content slide.** Section label (the tracker, e.g. `SCHEDULE`) in blue capitals above the action title, in the same place on every content slide; action title in the title zone, body in the body zone, footer at the bottom. The body uses the grid: a table or chart on 8 columns with a 4-column "so what" box is the default for Milestones, Budget and Risks; a full-width table for the Decisions summary; 6 + 6 for option comparisons on decision detail slides. Statuses sit in their own narrow table column, never floating. Bullets are blue; boxes have a thin grey outline and a bold navy heading, the Draft recommendation heading in blue.

| Slide | Section label |
|---|---|
| Agenda | Agenda |
| Executive summary | Executive summary |
| Decisions required | Decisions |
| Decision detail | Decision |
| Milestones vs baseline | Schedule |
| Budget and forecast | Budget |
| Top risks and issues | Risks and issues |
| Change requests | Change requests |
| Benefits and KPIs | Benefits |
| Previous actions and next period | Actions |
| Read-back | Read-back |
| Appendix | Appendix |

**Tables.** No fills and no vertical lines. The header row is slate capitals with a 1.5 pt navy line under it; light grey 1 pt lines separate the rows. Number columns (the Budget figure, the Risk score) are right-aligned.

The template also has a **section divider** (used before the Appendix: navy background, white 28 pt Georgia title, no footer) and a blank **Read-back** layout with only the section label, the title "Read-back" and the footer.

## 6. Action-title style (FR-19)

- One full sentence that states the conclusion, sentence case, no full stop at the end.
- At most 15 words; at most two lines at 24 pt.
- A number where one exists, filled from a fact (never typed by the model).
- Read in order, the titles tell the week's story.
- Example (synthetic): *Integration testing is 9 days behind baseline but the go-live date still holds*. Not acceptable: *Testing update*.

## 7. Footer (FR-19)

On every content slide, in the footer zone, 12 pt slate:

- **Left:** source and as-of date, e.g. `Source: Weekly Run [run ID], Program data as of 27 Nov 2026`. Dates are written `DD Mon YYYY` so they cannot be misread across countries.
- **Right:** the page number, e.g. `7`.
- Nothing in the centre.
- Readiness refuses a slide that shows a number without a source and a `DD Mon YYYY` as-of date in its footer.

## 8. Citations in the review version (FR-20)

- Each Claim is followed directly by its Citation in square brackets, 12 pt slate, in the same text box: `Data migration rehearsal 2 slipped one week [WI-142]`.
- Several Citations share one bracket, separated by semicolons; a Transcript Citation shows the utterance and the Speaker ID: `[WI-142; TR-07-3-U06 · SPK-01]`. This is the same label as in the Run Report.
- In tables the Citation follows the cell text in the same cell; on charts it goes in a caption under the chart.
- Each Citation is a separate text run, so finalisation (Story 5.7) can move it to the speaker notes cleanly. The final version and the send copy show no Citation on any slide.
- Related review-only marks use the same idea: a placeholder such as `[Owner]` is marked by its text and a dotted blue underline (no fill) so the DM can find it; an unverified Claim is followed by `[Unverified]` in rust text.

## 9. Slide order (FR-18)

1. Cover
2. Agenda and decisions sought
3. Executive summary
4. Decisions required (summary table)
5. One detail slide per decision
6. Milestones vs baseline
7. Budget and forecast
8. Top risks and issues
9. Change requests (dropped when there are no CRs or CR Candidates)
10. Benefits and KPIs
11. Previous actions and next period (moved right after the Agenda when previous actions are overdue)
12. Read-back (empty, filled live at the meeting)
13. Appendix (after a section divider)

Only the regular SteerCo variant is in the MVP.

## 10. File name of the send copy

The final send copy is also written as `<Program ID>_SteerCo_<YYYY-MM-DD>_pre-read.pptx` (SteerCo guideline section 10), e.g. `PRG-ERP_SteerCo_2026-12-02_pre-read.pptx`. The date is the run's meeting date, never the clock's; readiness refuses a name that is not file-safe.

## Owner decision

First approved as drafted on 2 Dec 2026 (owner: "Approve as drafted"). Story 5.9 changed the palette, fonts, sizes, status, tables and cover (owner decisions of 7 Dec 2026, "approve"); the list below is reset for the owner to re-approve after opening the new sample deck and both final .pptx files.

- [ ] Fictional brand name *Quillmere Partners*, wordmark only, no logo (or changes listed here)
- [ ] Colour palette and roles: warm white, navy, one blue accent, slate, grey rules, navy dividers; Okabe–Ito dots for status only (or changes listed here)
- [ ] Georgia titles, Arial body, the type sizes, nothing below 12 pt (or changes listed here)
- [ ] Status as a coloured dot beside `On track` / `At risk` / `Off track` (or changes listed here)
- [ ] Tables with no fills and no vertical lines, slate capital headers, numbers right-aligned (or changes listed here)
- [ ] 16:9 at 13.333 × 7.5 in, margins, 12-column grid and zones with the section label above the title (or changes listed here)
- [ ] Cover (blue bar, `Confidential · Pre-read`, outlined review tag), content-slide layouts, section divider and Read-back layout (or changes listed here)
- [ ] Action-title style: one sentence, ≤ 15 words, no full stop, number from a fact (or changes listed here)
- [ ] Footer: source and as-of date left, page number right, `DD Mon YYYY` dates (or changes listed here)
- [ ] Citations in the review version: bracket after the Claim, 12 pt slate; placeholders with a dotted blue underline; `[Unverified]` marker (or changes listed here)
- [ ] Slide order as in FR-18 (or changes listed here)
- [ ] Send copy also written as `<Program ID>_SteerCo_<YYYY-MM-DD>_pre-read.pptx` (or changes listed here)
