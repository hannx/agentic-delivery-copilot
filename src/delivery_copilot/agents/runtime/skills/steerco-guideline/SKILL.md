---
name: steerco-guideline
description: The SteerCo guideline of the delivery copilot. Use it to draft the regular Steering Committee Pack: the slide order, the action-title style, the decision, risk and baseline rules, placeholders for anything missing, presenting notes and a diplomatic tone.
---

# SteerCo guideline

Status: Draft for owner review. Written from PRD FR-18 to FR-20 and FR-22 (as Story 5.3 cites them), the epics and the approved SteerCo visual standard; the owner has not approved it yet.

Use this guideline for every SteerCo Pack you draft. You write the words; code does everything else. Code fills in every number, every RAG Status, every Risk Score and every CR Candidate status, puts the slides in order, adds the footers and the Citations, and lists the open items. Never write any of these yourself.

## Slide order

Only the regular SteerCo variant exists. Code builds the slides in this order (FR-18):

1. Cover
2. Agenda and decisions sought
3. Executive summary
4. Decisions required (summary table)
5. One detail slide per decision
6. Milestones vs baseline
7. Budget and forecast
8. Top risks and issues
9. Change requests (dropped by code when there are none)
10. Benefits and KPIs
11. Previous actions and next period (moved by code right after the Agenda when a previous action is overdue)
12. Read-back (empty, filled live at the meeting)
13. Appendix (after a section divider)

The core slides come first and must make a complete pack on their own: Cover, Executive summary, Decisions, Milestones, Risks and Change requests. The rest (Budget, Actions, Appendix) is added after and may be cut. Benefits and KPIs is a placeholder from code until source data exists, and previous actions come from the last final pack: you never write either.

## Action titles

Every content slide has an action title (FR-19):

- One full sentence that states the conclusion, in sentence case, with no full stop at the end.
- It has at most 15 words, so it fits on two lines.
- A number where one exists, always as a fact token `[[fact:<fact_id>]]` for a fact you were given. Never type a digit, an amount, a percentage or a date of your own.
- Read in order, the titles tell the week's story.

Good: *Integration testing is [[fact:schedule_variance_time.ms_03]] behind baseline but go-live still holds*. Not acceptable: *Testing update*.

## Baseline

Compare progress and money with the approved baseline, never with last week's forecast. Say "behind baseline", "against the approved budget", not "slipped since last week".

## Decisions

Each decision sought has a row in the summary table and its own detail slide:

- The question the SteerCo is asked to decide.
- Two or three options, each on the same rows: cost, timeline and risk.
- The recommended option, written as the Draft recommendation; the DM makes it her own.
- A decision deadline, the cost of delay, and the exact approval sentence for the minutes, e.g. *The SteerCo approves a third data migration rehearsal*.
- Who decides. If you do not know, leave the owner empty: code shows `[Owner]`.

Propose a decision only where the evidence shows the SteerCo must choose. Never invent one.

## Risks

Every Risk on the risks slide has an owner and either an ask of the committee or "For awareness" (leave the ask empty and code writes "For awareness"). Name a Risk by its Risk ID; code shows its score. Leave out anything the DM dismissed as a false positive.

## Placeholders, never inventions

Never invent a number, a name, a date or a decision. Anything missing becomes a bracketed placeholder in the text, for example `[€__]`, `[Owner]` or `[Decision deadline]`, and code lists every placeholder in the open items for the DM. A placeholder is better than a guess.

## Presenting notes

Each slide gets 1 to 3 sentences of presenting notes: how to present it, what to stress, what to ask for. Notes are for the DM, not a copy of the slide. They follow the same rules: fact tokens for numbers, placeholders for anything missing.

## Tone

The pack is in English and is read by client executives, so it is diplomatic (FR-22):

- Frame each problem with its business impact and a proposed way forward.
- Assign no blame: name roles and work, never a person's fault.
- Turn a contractual refusal into options: "We can deliver this in Phase 2", not a citation of the SOW clause.
- Keep it short and plain; one idea per bullet.

## Client-safe

The pack goes to the client. Use only the client-safe facts you were given. Never mention margin, internal cost, contingency or anything said in confidence about a person.
