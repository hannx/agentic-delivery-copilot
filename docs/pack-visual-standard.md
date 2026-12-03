# SteerCo Pack visual standard

Approved by the owner on 2026-12-03 for Story 5.2 (classic consulting style). The values live in `src/delivery_copilot/adapters/pptx_theme.py`; change them there and nowhere else.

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
| Labels, footer, Citations | Grey `#7F7F7F` |
| Rules between items | `#D9D9D9` |
| Table header fill | `#F2F2F2` |
| RAG | Green `#2E7D4F`, Amber `#E0A100`, Red `#C0392B`, Cannot assess `#A6A6A6`; always a dot plus the word, never colour alone |

## Every content slide

1. Small uppercase section label in accent blue (e.g. TOP RISKS AND ISSUES).
2. Action title: one sentence, Georgia 24 pt, navy (the Pack writer keeps it to about 15 words, FR-19).
3. Thin navy rule under the title.
4. Body: tables with a grey uppercase header row and plain rows; lists with accent bullets; option columns with the Draft recommendation marked by a thicker accent rule and its label.
5. Footer: "Source: ... | As of ..." bottom left, page number bottom right, both grey 9 pt.

The cover is navy with the brand, Program name, meeting and date. Status cards on the Executive summary (at most five) all carry the same thin grey top rule; the recommended option of a decision carries a thicker accent rule and the label "Draft recommendation". RAG is always a coloured dot plus its word.

## Fitting text

Nothing overflows silently. One layout budget (`src/delivery_copilot/domain/pack_fit.py`, in units of 1/20 inch) is used by both the slide builder and the renderer:

- Tables continue on a slide whose title ends "(cont.)" after seven rows or when their estimated height (rows grow with wrapping text) would pass the footer. An empty table shows "None this period".
- Lists (Agenda, Appendix, Next period) continue the same way. The Next period list sits under the actions table when it fits there, otherwise on its own continuation slide.
- Text that cannot continue on another slide is refused with an error naming it and its slide, so the Pack writer or the DM shortens it: titles (two lines), the footer (one line), status card reasons (three lines), key messages, a decision's question (two lines), each option and the ask.

In the review deck each Claim's Citations follow it in grey 9 pt; the final deck has none on slides, and a CR Candidate (whose ID is an internal Signal ID) is shown as "Proposed".
