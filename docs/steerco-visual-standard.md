# SteerCo Pack: visual standard

Status: **APPROVED by the owner on 2 Dec 2026, as drafted.** Story 5.2 builds the fictional template to this standard. **Amended on 3 Dec 2026 by the owner:** the default look is classic consulting (navy, Georgia titles, Arial body, see sections 2 and 3); the plum look below is kept as the style file `config/steerco-styles/quillmere-plum.toml`; brand, fonts and colours can be replaced per client with a style file (section 10); every shape is flat, with no shadow or gradient.

This is the short visual standard that Story 5.2 needs before Claude Code builds the fictional .pptx template (PRD FR-18, Open Question 10). It sets colours, fonts and layout only. What the slides say is set by the SteerCo guideline Skill and the Pack writer (Story 5.3); the readiness checks are Story 5.7. The template sits behind ArtifactPort's pptx adapter (python-pptx 1.0.x), which renders a structured pack model and computes nothing.

## 1. Fictional brand

- **Name:** *Quillmere Partners*, a made-up delivery consultancy. It appears as a plain-text wordmark `QUILLMERE` on the cover only. No logo image, no real company's name, colours or fonts.
- **Client and Program names** come from the synthetic Program config, never typed into the template.

## 2. Colour palette

**Default since 3 Dec 2026 (classic consulting):** titles and primary Navy `#0B2545` (titles, cover bar, wordmark, table header fill, divider background), tint `#EEF2F8` (alternate rows, placeholder highlight, review tag); every other colour as below, titles in Navy instead of Ink. The table below is the plum look of 2 Dec, now `quillmere-plum.toml`.

**Colour names in this document are style roles.** Wherever a section says Ink, Plum, Lilac, Slate, Mist, White or Rust, read the style role it stands for: Ink = `text` (titles: `title`), Plum = `primary`, Lilac = `tint`, White = `background` (on Plum: `on_primary`), Slate = `muted`, Mist = `rule`, Rust = `warning`, and the RAG colours = `[rag]`. The hex values in the table are the plum style's; the default and client styles change the values, not where each role is used. The notes below on chip contrast and on purple never being confused with a RAG colour hold for the plum style; for other styles the contrast check in section 10 applies.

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

**Default since 3 Dec 2026:** slide titles and the cover title in **Georgia**, everything else in **Arial**; both ship with Windows and macOS. The plum look keeps Arial for everything.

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

## 10. Client style files

Brand, fonts and colours are a style (`src/delivery_contracts/steerco_style.py`); sizes, zones and layouts stay as above. `config/steerco-styles/default.toml` is a copy of the built-in default to start from: editing it does not change the default. Copy it to `config/steerco-styles/<client>.toml` and enter what the client's style guide says:

- `brand`: your firm's name, written as the deck file's author and theme name (a neutral name when `""`). It does not appear on the slides.
- `wordmark`: the name on the cover, top left, upper-cased; `""` for none. Default `QUILLMERE`.
- `[fonts]`: `title` and `body`.
- `[colours]`: `title`, `primary`, `on_primary`, `text`, `tint`, `muted`, `rule`, `background`, `warning`, as six hex digits (`#` optional). The default file names where each one is used.
- `[rag]`: chip fills `red`, `amber`, `green`.

Anything left out keeps its default. Client files are ignored by git, because this repository is public: only `default.toml`, `quillmere-plum.toml` and the fictional `example-client.toml` are committed. Then:

```bash
uv run python scripts/sample_steerco_pack.py --style config/steerco-styles/example-client.toml
```

The file is checked before any slide is drawn. An unknown key, a malformed hex code, a file not saved as UTF-8, or a text colour too low in contrast to read stops the run with a message naming every failing pair. Every text colour needs WCAG AA 4.5:1 on what it sits on, because each is used for small text somewhere (footer and Citations at 9 pt, chip labels at 10 pt bold); that includes the text colour on each RAG chip fill. On a chip, the review note (the copilot's original status) is drawn small in the text colour rather than the muted colour, so it stays readable on the fill. A placeholder in a title must also be readable on its highlight (title colour on the tint). Example:

```text
Pack style config/steerco-styles/acme.toml is invalid:
  - colours: Value error, colours.text #EEEEEE on background #FFFFFF has contrast 1.16:1, below 4.5:1: pick a darker or lighter colour
```

Fonts must be installed where the deck is opened, or PowerPoint substitutes them. The layout was checked with Georgia titles and Arial body text. As the body font, Arial and fonts metric-compatible with it or narrower (Helvetica, Liberation Sans, Arimo, Calibri, Carlito) pass silently; as the title font, those and Georgia, Cambria, Times New Roman and Liberation Serif. Any other font, or a serif font used for body text, prints a warning to look through the deck for text running out of its boxes. The rule colour and the RAG fills are not contrast-checked: lines are decoration, and the RAG word is always written on the chip.

## Owner decision

Approved as drafted on 2 Dec 2026 (owner: "Approve as drafted").

- [x] Fictional brand name *Quillmere Partners*, wordmark only, no logo (or changes listed here)
- [x] Colour palette and roles, including Okabe–Ito RAG colours with the words RED / AMBER / GREEN on every chip (or changes listed here)
- [x] Arial with Helvetica / Liberation Sans fallback, and the type sizes (or changes listed here)
- [x] 16:9 at 13.333 × 7.5 in, margins and 12-column grid (or changes listed here)
- [x] Cover and content-slide layouts, section divider and Read-back layout (or changes listed here)
- [x] Action-title style: one sentence, ≤ 15 words, no full stop, number from a fact (or changes listed here)
- [x] Footer: source and as-of date left, page number right, `DD Mon YYYY` dates (or changes listed here)
- [x] Citations in the review version: bracket after the Claim, 9 pt grey; Lilac placeholders; `[Unverified]` marker (or changes listed here)
- [x] Slide order as in FR-18 (or changes listed here)
