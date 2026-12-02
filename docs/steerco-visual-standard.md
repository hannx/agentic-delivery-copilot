# SteerCo Pack: visual standard

Status: **DRAFT, awaiting owner approval.** Story 5.2 does not start until the owner ticks the decision list at the end (or lists changes there).

This is the short visual standard that Story 5.2 needs before Claude Code builds the fictional .pptx template (PRD FR-18, Open Question 10). It sets colours, fonts and layout only. What the slides say is set by the SteerCo guideline Skill and the Pack writer (Story 5.3); the readiness checks are Story 5.7. The template sits behind ArtifactPort's pptx adapter (python-pptx 1.0.x), which renders a structured pack model and computes nothing.

## 1. Fictional brand

- **Name:** *Quillmere Partners*, a made-up delivery consultancy. It appears as a plain-text wordmark `QUILLMERE` on the cover only. No logo image, no real company's name, colours or fonts.
- **Client and Program names** come from the synthetic Program config, never typed into the template.

## 2. Colour palette

| Role | Name | Hex | Used for |
|---|---|---|---|
| Text, titles | Ink | `#1B1F24` | Action titles, body text, RAG labels |
| Brand accent | Plum | `#5B3F8C` | Cover bar, table header fill, chart "actual" series |
| Accent tint | Lilac | `#EFE8F7` | Placeholder highlight, alternate table rows |
| Muted text | Slate | `#5A6472` | Footer, Citations, captions, chart "baseline" series |
| Rules, borders | Mist | `#D1D5DB` | Table lines, divider under the title |
| Background | White | `#FFFFFF` | All slides |
| RAG Red | Vermillion | `#E06A1A` | Red status chip |
| Warning text | Rust | `#A84800` | `[Unverified]` marker (text on white) |
| RAG Amber | Orange | `#E69F00` | Amber status chip |
| RAG Green | Bluish green | `#009E73` | Green status chip |

**RAG is never colour alone.** The three RAG colours come from the Okabe–Ito palette, chosen to stay distinguishable for the common types of colour blindness (Red is lightened slightly from `#D55E00` so the label stays readable). Every status chip also carries its word in capitals, `RED`, `AMBER` or `GREEN`, in bold Ink (`#1B1F24`), which reads at 4.9:1 or better on all three fills (WCAG AA is 4.5:1). Slate, Plum and Rust text on white are all above 5.8:1. A printed black-and-white copy still shows the status. The brand accent is purple so it is never confused with a RAG colour.

## 3. Fonts

- **Arial** for everything. It ships with Windows, Office and macOS, so the pack looks the same in PowerPoint and Keynote without installing or embedding a font (python-pptx cannot embed fonts), and it is free to use.
- **Fallback:** Helvetica (macOS), then Liberation Sans or Arimo (Linux, LibreOffice; free and metric-compatible with Arial, so line breaks do not move).

| Text | Size | Weight |
|---|---|---|
| Cover title | 36 pt | Bold |
| Action title | 24 pt (never below 20 pt) | Bold |
| Body text | 14 pt (never below 12 pt) | Regular |
| Table text | 12 pt (never below 10 pt) | Regular; header row bold, white on Plum |
| RAG chip label | 10 pt | Bold |
| Footer, Citations | 9 pt | Regular, Slate |

## 4. Slide size, margins and grid

- **16:9, 13.333 × 7.5 in** (PowerPoint's default widescreen).
- **Margins:** 0.5 in left and right, 0.4 in top, 0.2 in bottom.
- **Grid:** 12 columns with 0.2 in gutters across the 12.333 in content width. Text blocks and tables snap to whole columns (common splits: 12, 8 + 4, 6 + 6).
- **Zones, top to bottom:** title zone 0.4–1.3 in (up to two lines), a 1 pt Mist rule at 1.35 in, body zone 1.5–6.8 in, footer zone 6.95–7.3 in. Nothing but the footer goes in the footer zone.

## 5. Layouts

**Title slide (Cover).** White background with a 0.25 in Plum bar down the left edge. `QUILLMERE` wordmark top left (14 pt, bold, Plum, letter-spaced). Cover title on the left third of the height, e.g. "Steering Committee: [Program name]", then a 16 pt line with the meeting date and reporting week. In the review version a Lilac tag reads `DRAFT FOR REVIEW`. No footer and no page number on the cover.

**Content slide.** Action title in the title zone, body in the body zone, footer at the bottom. The body uses the grid: a table or chart on 8 columns with a 4-column "so what" box is the default for Milestones, Budget and Risks; a full-width table for the Decisions summary; 6 + 6 for option comparisons on decision detail slides. Status chips sit in their own narrow table column, never floating.

The template also has a **section divider** (used before the Appendix: Plum background, white 28 pt title, no footer) and a blank **Read-back** layout with only the title "Read-back" and the footer.

## 6. Action-title style (FR-19)

- One full sentence that states the conclusion, sentence case, no full stop at the end.
- At most 15 words; at most two lines at 24 pt.
- A number where one exists, filled from a fact (never typed by the model).
- Read in order, the titles tell the week's story.
- Example (synthetic): *Integration testing is 9 days behind baseline but the go-live date still holds*. Not acceptable: *Testing update*.

## 7. Footer (FR-19)

On every content slide, in the footer zone, 9 pt Slate:

- **Left:** source and as-of date, e.g. `Source: Weekly Run [run ID], Program data as of 27 Nov 2026`. Dates are written `DD Mon YYYY` so they cannot be misread across countries.
- **Right:** the page number, e.g. `7`.
- Nothing in the centre.

## 8. Citations in the review version (FR-20)

- Each Claim is followed directly by its Citation in square brackets, 9 pt Slate, in the same text box: `Data migration rehearsal 2 slipped one week [WI-142]`.
- Several Citations share one bracket, separated by semicolons; a Transcript Citation shows the utterance and the Speaker ID: `[WI-142; TR-07-3-U06 · SPK-01]`. This is the same label as in the Run Report.
- In tables the Citation follows the cell text in the same cell; on charts it goes in a caption under the chart.
- Each Citation is a separate text run, so finalisation (Story 5.7) can move it to the speaker notes cleanly. The final version and the send copy show no Citation on any slide.
- Related review-only marks use the same idea: a placeholder such as `[Owner]` is highlighted in Lilac so the DM can find it; an unverified Claim is followed by `[Unverified]` in Rust text.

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

## Owner decision

Tick to approve, or write the change next to the item.

- [ ] Fictional brand name *Quillmere Partners*, wordmark only, no logo (or changes listed here)
- [ ] Colour palette and roles, including Okabe–Ito RAG colours with the words RED / AMBER / GREEN on every chip (or changes listed here)
- [ ] Arial with Helvetica / Liberation Sans fallback, and the type sizes (or changes listed here)
- [ ] 16:9 at 13.333 × 7.5 in, margins and 12-column grid (or changes listed here)
- [ ] Cover and content-slide layouts, section divider and Read-back layout (or changes listed here)
- [ ] Action-title style: one sentence, ≤ 15 words, no full stop, number from a fact (or changes listed here)
- [ ] Footer: source and as-of date left, page number right, `DD Mon YYYY` dates (or changes listed here)
- [ ] Citations in the review version: bracket after the Claim, 9 pt grey; Lilac placeholders; `[Unverified]` marker (or changes listed here)
- [ ] Slide order as in FR-18 (or changes listed here)
