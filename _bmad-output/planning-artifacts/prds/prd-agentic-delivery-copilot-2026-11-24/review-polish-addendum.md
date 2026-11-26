# Polish review: addendum.md

Date: 2026-11-25. Review: bmad-review, lenses structure then prose (Microsoft Writing Style Guide, human readers). Backup of the pre-polish file: `/private/tmp/claude-501/-Users-hanna-Coding/3ccebab1-0936-42f4-9e94-6c4ec968c4e8/scratchpad/addendum.before-polish.md`.

Purpose read: the addendum gives bmad-architecture and F8 implementers the depth the PRD leaves out (real-tool readiness, eval catalogue, Agent SDK mechanisms). Structure model: Strategic/Context (Pyramid). The structure is sound: three sections, each labelled with its downstream consumer. No cuts, merges or moves. Word count: 1,068 before, roughly the same after.

Checks after editing: the set of FR, G, UJ and F references is identical before and after; both tables still have 6 and 12 rows; no costs, thresholds or decisions changed.

## Edits applied (22)

| # | Pass | Location | Change |
|---|---|---|---|
| 1 | prose | Intro line | "Depth that belongs downstream … or earned a place but doesn't fit the PRD" → "Material that belongs downstream …, or that earned a place but does not fit in the PRD" (grammar: missing subject in second clause). |
| 2 | glossary | Architecture, bullet 1 | "transcript sources" → "Transcript sources". |
| 3 | structure | Architecture, bullets 3–6 | Made every bullet "Label: statement" like the others (config file, boundary validation, secrets). Wording unchanged in substance. |
| 4 | glossary | Architecture, data-gap bullet | "the Reporter renders a data-gap notice" → "the Run Report shows a data-gap notice" ("Reporter" is not a PRD term; the glossary puts data gaps in the Run Report). |
| 5 | prose | Architecture, messaging bullet | Split the long parenthetical into a sentence: "The interface covers notifications, button actions, threads and confirmations from the DM; DM review itself runs in the CLI." |
| 6 | prose | Eval principle | Joined the cost sentences with a colon so the reason follows the claim; "the judge is used only for" → "the judge scores only"; "If budget is tight" → "If the budget is tight". |
| 7 | structure | Free table header | "What is checked" → "Check". |
| 8 | format | Free table, FR ranges | "FR-13 – FR-15", "FR-38 – FR-48" → "FR-13–FR-15", "FR-38–FR-48" (unspaced en dash, as in the PRD). |
| 9 | prose | Free table, Alert routing | "3+ Alerts" → "3 or more Alerts" (PRD wording, FR-29). |
| 10 | glossary | Free table, readiness row | "Pack readiness checks" → "SteerCo Pack readiness checks". |
| 11 | prose | Eval 1 | "dev and held-out seeds" → "the development and held-out seeds" (PRD wording, FR-49). |
| 12 | prose | Eval 2 | "and therefore recipient" → "and therefore correct recipient". |
| 13 | glossary | Eval 3 name | "Risk scoring and RAG" → "Risk Scores and RAG Statuses". |
| 14 | prose | Eval 5 "Scored by" | "existence, quotes, numbers" → "existence, quotes and numbers". |
| 15 | prose | Eval 6 | "hours after close and on the wrong open Work Item, due dates in the past" → "hours booked after close or on the wrong open Work Item, due dates already in the past" (matches FR-2; removes the reading that one entry has both defects). |
| 16 | glossary | Eval 8 | "into the pack" → "into the SteerCo Pack". |
| 17 | prose | Eval 9 | Removed "(judge)" from "What it checks"; "Scored by" already says "judge for tone". |
| 18 | consistency | Eval 10 | "Critic" → "Critic (Phase 2)", matching eval 12's label and the PRD (§6.0 defers FR-41 to Phase 2; the SDK section already says "(Phase 2) the Critic"). |
| 19 | prose | Judge calibration line | Added "takes": "costs no API money … but takes 2–3 hours". |
| 20 | prose / consistency | Smoke eval | Fragment made a full sentence; "the seeded injection" → "a seeded injection" (FR-53 wording; FR-3 seeds at least three). |
| 21 | prose | Cost levers 2 and 4 | ": about half the cost" → ", for about half the cost"; "prove a mechanism works" → "prove that a mechanism works". |
| 22 | consistency | SDK section | Heading "(input to architecture; FR-71)" → "(input to bmad-architecture; FR-71)", matching the first section; Skills bullet fragment "Versioned as files." → "Both are versioned as files."; Hooks parenthetical turned into a colon list with "the" before "allow-list"; MCP bullet comma → semicolon; comma before "exposed to agents as tools". |

## Left for the author's decision

1. **Eval 7 and injection count.** The row says "The seeded injection is ignored and reported", singular, but FR-3 seeds at least three injections and FR-49 includes every injection variant. Should eval 7 read "Every seeded injection …"? Not changed, because it would change the eval's scope.
2. **Smoke eval covers eval 4.** The smoke snapshot is chosen to contain "a storyline", but it covers eval 4 (Scope Creep and CR Candidates) only if that storyline is the Scope Creep one. Consider naming the storyline, or dropping 4 from "covers evals 1, 4, 5 and 7".
3. **"Leaks in real Drafts" (eval 8).** "Real" means agent-produced Drafts, as opposed to the seeded leak the free check uses, but a reader might take it as real client data. Consider "Leaks in agent-produced Drafts"?
4. **Smoke eval timing.** The heading says "in CI", which matches FR-53; PRD §6.0 runs the smoke eval by hand in Phase 1 and moves it to CI in Phase 2. Add "(Phase 2)" if you want the addendum to show this.
5. **Data-gap notice wording.** Edit 4 assumes "Reporter" meant the Run Report. If it named a planned Reporter component, revert that edit.
