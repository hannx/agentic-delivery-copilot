# SteerCo Pack visual standard

Approved by the owner on 2026-12-03 for Story 5.2 (classic consulting style). This is the **default style**. Brand, fonts and colours can be replaced per client with a style file (see *Client style files* below); sizes and positions are fixed in `src/delivery_copilot/adapters/pptx_theme.py`, because the slide builder's text-fit checks depend on them.

## Brand

- Fictional firm **Northwind Advisory**, named on the cover only. No logo, no real client, person or figure.

## Format and fonts

- 16:9 (13.33 x 7.5 in).
- Titles: **Georgia**. Body, tables, footer: **Arial**. Both are installed on every Windows and Mac machine, so the deck looks the same in PowerPoint and Keynote.

## Colours

| Use | Colour |
|---|---|
| Cover background, titles | Navy `#0B2545` |
| Section labels, key-message numbers, recommended option, ask bar | Accent blue `#1F5AA6` |
| Cover subtitle and brand | Light blue `#8DA9C4` |
| Body text | `#262626` |
| Labels, footer, Citations | Grey `#6D6D6D` (darkened from `#7F7F7F` on 2026-12-03 to meet WCAG AA at 9 pt) |
| Rules between items | `#D9D9D9` |
| Table header fill | `#F2F2F2` |
| RAG | Green `#2E7D4F`, Amber `#E0A100`, Red `#C0392B`, Cannot assess `#A6A6A6`; always a dot plus the word, never colour alone |

## Every content slide

1. Small uppercase section label in accent blue (e.g. TOP RISKS AND ISSUES).
2. Action title: one sentence, Georgia 24 pt, navy (the Pack writer keeps it to about 15 words, FR-19).
3. Thin navy rule under the title.
4. Body: tables with a grey uppercase header row and plain rows; lists with accent bullets; option columns with the Draft recommendation marked by a thicker accent rule and its label.
5. Footer: "Source: ... | As of ..." bottom left, page number bottom right, both grey 9 pt.

The cover is navy with the brand, Program name, meeting and date. Status cards on the Executive summary (at most five) all carry the same thin grey top rule; the recommended option of a decision carries a thicker accent rule and the label "Draft recommendation". RAG is always a coloured dot plus its word. Every shape is flat: no shadow, gradient or theme effect.

## Client style files

The built-in default is the style above; `config/pack-styles/default.toml` is a copy of it to start from, and editing it does not change the default. Before generating a deck, copy it to `config/pack-styles/<client>.toml` and enter what the client's style guide says: `brand` (cover name, empty for none), `[fonts]` title and body, `[colours]` primary, accent, accent_light, text, muted, rule, table_header, background, cover_text, and `[rag]` green, amber, red, cannot_assess, as hex codes. Anything left out keeps its default. Client files are ignored by git, because this repository is public; only `default.toml` and the fictional `example-client.toml` are committed. Then pass it with `--style`:

```bash
uv run python scripts/render_sample_pack.py --style config/pack-styles/example-client.toml
```

The file is checked before any slide is drawn. An unknown key, a malformed hex code, a file not saved as UTF-8, or a text colour too low in contrast to read stops the run with a message naming every failing field. Every text colour pair needs WCAG AA 4.5:1, because each colour is used for small text somewhere (footer and Citations at 9 pt, labels at 11 pt). Example:

```text
Pack style config/pack-styles/acme.toml is invalid:
  - colours: Value error, colours.text #EEEEEE on background #FFFFFF has contrast 1.16:1, below 4.5:1: pick a darker or lighter colour
```

RAG dot colours are not contrast-checked: the RAG word is always shown next to the dot. Fonts must be installed on the machine that opens the deck; otherwise PowerPoint substitutes them. The text-fit checks were set for Georgia and Arial; fonts known to be no wider (Arial, Helvetica, Liberation Sans, Calibri, Georgia, Cambria, Times New Roman, Liberation Serif) pass silently, and any other font prints a warning to check the deck by eye for text running out of its boxes.

## Fitting text

Nothing overflows silently. One layout budget (`src/delivery_copilot/domain/pack_fit.py`, in units of 1/20 inch) is used by both the slide builder and the renderer:

- Tables continue on a slide whose title ends "(cont.)" after seven rows or when their estimated height (rows grow with wrapping text) would pass the footer. An empty table shows "None this period".
- Lists (Agenda, Appendix, Next period) continue the same way. The Next period list sits under the actions table when it fits there, otherwise on its own continuation slide.
- Text that cannot continue on another slide is refused with an error naming it and its slide, so the Pack writer or the DM shortens it: titles (two lines), the footer (one line), status card reasons (three lines), key messages, a decision's question (two lines), each option and the ask.

In the review deck each Claim's Citations follow it in grey 9 pt; the final deck has none on slides, and a CR Candidate (whose ID is an internal Signal ID) is shown as "Proposed".
