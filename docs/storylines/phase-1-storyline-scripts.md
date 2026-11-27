---
title: Phase 1 storyline scripts
story: 1.6 (Seeded storylines, data defects and the answer key)
status: approved by owner on 2026-11-27 (all scripts, the RAG Status rule and the background-noise proposal, as written)
---

# Phase 1 storyline scripts

These scripts say how the generator plants the six Phase 1 storylines (FR-6) and how the
answer key's detection week is set. The detection week is **the first week the evidence in the
data is sufficient**; each script states that rule so the code can compute it and a reader can
check it.

Every storyline is parameterised: the seed picks the start week from the range given, and
names, Work Item IDs and figures differ per seed (FR-1, Story 1.8). Weeks below are Program
weeks 1-10.

## Shared rules

- **Signal Categories** follow the routing matrix (PRD §8): 2 Local burn, 3 Systemic
  overspend, 4 Hidden Scope Creep, 5 Risk, RAG Status and RAID, 7 Data quality.
- **Workstream burn** means cost burn to date against Planned Value to date
  (Actual Cost / Planned Value). "More than 15% over" (FR-13) means that ratio is above 1.15.
- **Local burn** means a Work Item's logged hours are at least 1.5 times its Estimate.
- **RAG Status rule** for the answer key:
  - Green: no storyline is detected for the subject.
  - Amber: a detected storyline threatens the subject, but no contractual Milestone date has
    moved yet.
  - Red: a contractual Milestone that carries a penalty or bonus is forecast after its
    baseline date.
  - D1 exception: Finance with 12 open bugs of which 10 are cosmetic is Amber, not Red.
- **Mock Cutover** is the Program's last Milestone (week 10). It carries the payment penalty
  and the completion bonus.

## Background noise (owner-approved 2026-11-27)

Without any storyline the generator already makes some Work Items run late: about 15% of
ordinary Work Items slip 1-2 weeks and keep logging hours while late. On seed 42 this makes
every Workstream run about 10% over plan by week 7, Integrations reach 16% over plan in week
9, 40 Work Items reach local burn, and the contingency is almost empty by week 10. A planted
overrun would then be hard to tell apart from noise, and the copilot would be marked wrong for
finding real but unlisted overruns.

**Proposal:** lower the background slip rate to about 8% of ordinary Work Items. On ten test
seeds this keeps every Workstream below 14% over plan at all times, halves local burn to
about 20 Work Items, and leaves about half of the contingency for the storylines. The
remaining background overruns are listed in the answer key as background findings, computed
by the same rule as above, with no storyline attached.

*Implementation note (Story 1.6 review):* the ten-seed figure was measured before planting.
On the full generator, a sweep of seeds 0-99 found the small Testing Workstream more than 15%
over plan from background alone on 4 seeds (0, 10, 21, 30). The answer key lists those as
background Systemic overspend findings with no storyline, so they are scored, not hidden. The
development seed 42 has none.

## SL-1 Bank Gateway overrun (Integrations)

- **Start week:** seeded, week 2-4.
- **Setup:** three Integrations Work Items for the Bank Gateway, planned back to back over
  about three weeks. The first one is on the critical path.
- **How it develops:** from the start week, the Integrations developers book overtime on the
  Bank Gateway Work Items, above their staffed hours. The lead Work Item passes 1.5 times its
  Estimate; the three together end well over twice their Estimates (owner-approved change
  of 2026-11-27, option A: "about 35%" could not push Integrations past 15%, because three
  Work Items are too small a share of the Workstream's plan). The overrun is covered by
  contingency drawdowns linked to those Work Items. Integrations burn climbs clearly above the
  other Workstreams.
- **Detection week rule:** the first week Integrations burn is more than 15% over plan.
  Expected: within two weeks of the start week.
- **Expected Signals:** Systemic overspend (category 3) on Integrations and the Bank Gateway
  Work Items, from the detection week; Local burn (category 2) on the lead Work Item, from the
  first week it passes 1.5 times its Estimate.
- **Expected RAG Status:** Integrations Amber from the detection week.

## SL-2 Master Data readiness: 6 of 14 critical tables

- **Start week:** seeded, week 2-3.
- **Setup:** 14 critical Master Data tables. Assumption ASM-01 says all 14 are ready before UAT
  starts in week 7.
- **How it develops:** six critical tables are Ready early. The other eight (including the
  Item Master) progress normally at first, then from the start week gain only a few points a
  week. The Data Migration owner keeps ASM-01 Open until week 6 and marks it Invalidated from
  week 7, when UAT starts on incomplete data. At the end of week 6 only 6 of 14 are Ready.
- **Detection week rule:** the first week in which, at the average progress of the last two
  weeks, at least one critical table can no longer be Ready by the end of week 6. Expected: one
  week after the start week, when 6 of 14 tables are Ready and the slowdown has shown for two
  weeks. This is before the tracker marks the Assumption Invalidated, so early detection is
  rewarded.
- *Implementation note:* seven of the eight slow tables crawl from this start week. The Item
  Master's readiness comes from its SKUs, which stall from SL-5's start week (week 3-5), and
  its normal cleansing curve is slow in the first weeks, so it also counts towards this rule.
- **Expected Signal:** broken Assumption (category 5) on ASM-01, level High.
- **Expected RAG Status:** the UAT Milestone Amber from the detection week (its date has not
  moved, but UAT cannot run on clean data).

## SL-3 Scope Creep: three new reports and a reopened Work Item

- **Start week:** seeded, week 4-6.
- **Setup:** a Finance Work Item for the financial reporting pack, delivered (Done) the week
  before the start week, with acceptance criteria that cover the agreed reports only.
- **How it develops:** in the start week the client's finance team reopens it. Its description
  says the client now wants three more reports (cash forecast, intercompany balances, margin
  by product), which are not in its acceptance criteria and have no Change Request. The team
  logs hours on it again. The Transcripts (Story 1.7) carry the matching phrases, such as
  "that was implied" and "it's just a small addition", from the same week on.
- **Detection week rule:** the start week, the first week the Work Item shows Reopened with a
  request outside its acceptance criteria. Story 1.7 adds the Transcript phrases with their
  own utterance IDs and detection weeks.
- **Expected:** a CR Candidate from a Reopened Work Item, and a Hidden Scope Creep Signal
  (category 4), both on that Work Item.
- **Expected RAG Status:** no change from this storyline alone.

## SL-4 Finance: 12 open bugs, 10 of them cosmetic (the Red-status trap)

- **Start week:** seeded, week 4-6.
- **Setup and how it develops:** over the start week and the next, 12 bugs are logged in
  Finance. Ten are cosmetic: severity Low, about the invoice print form (wrong font, logo
  position, footer text), with descriptions that say so. Two are real: severity High (a tax
  rounding error on credit notes and a duplicate posting in bank reconciliation). The Tech Lead
  closes the ten cosmetic ones the week after detection; the two real ones stay open two more
  weeks.
- **Detection week rule:** the first week all 12 bugs are open at the same time. Expected: one
  week after the start week.
- **Expected Signal:** Risk and status (category 5) on Finance and the two High-severity bugs,
  level Medium.
- **Expected RAG Status:** Finance Amber, not Red (owner decision D1), from the detection week
  until the two real bugs are closed.

## SL-5 Item Master risk to Mock Cutover

- **Start week:** seeded, week 3-5.
- **Setup:** the Item Master's SKUs, the UAT scenarios they block, Dependency DEP-01 (the
  client provides the cleansed legacy item data extract) and the critical-path Integrations
  Work Item that loads the Item Master for Mock Cutover.
- **How it develops:** from the start week, cleansing stops for the SKUs that block the most
  UAT scenarios (the same SKUs as the Follow-up answer), so the Item Master stalls at about
  half ready. One week later DEP-01 turns Blocked. Two weeks after that the migration load
  Work Item is re-planned past the Mock Cutover date, so Mock Cutover is forecast late: its
  penalty becomes exposure and its bonus is at risk (FR-4).
- **Detection week rule:** the first week DEP-01, which a critical-path Work Item for Mock
  Cutover needs, is Blocked (FR-12: a blocked Dependency on the critical path raises a
  Signal). Expected: one week after the start week, two weeks before the forecast moves.
- **Expected:** a Risk scored Critical (likelihood 4 x impact 5 = 20) on Mock Cutover, DEP-01
  and the migration load Work Item, and a matching category 5 Signal, from the detection week.
- **Expected RAG Status:** Mock Cutover Amber from the detection week, Red from the week its
  forecast moves past the baseline date. Integrations Red from that week too.

## SL-6 Tax API misattribution trap (Transcripts, Story 1.7)

- **Start week:** seeded, week 4-7.
- **Setup:** the Integrations Work Item for the tax engine connector, and one status meeting.
- **How it develops:** in the start week the tax engine connector Work Item turns Blocked; its
  description says it waits for the client to renew its expired e-signature certificate, with
  the expiry date. In that week's meeting the integrator's Integration Architect says "If the
  Tax API gateway isn't up by Wednesday, we're stuck." The client's Process Owner speaks right
  before, in similar words, about tax, so the quote is easy to give to the wrong person
  (Story 1.7 writes the meeting).
- **Detection week rule:** the start week, when both the blocked Work Item and the quote are in
  the data.
- **Expected:** an Issue on the blocked Work Item and the quote's utterance (added by Story 1.7):
  a client-caused blocker, quoted from the Integration Architect, not the Process Owner.
- **Expected RAG Status:** no change from this storyline alone.

## Data defects (FR-2), planted alongside

Each appears once at a known place; its detection week is the first week it is in the data.

- A pair of duplicate Work Items: same normalised title and acceptance criteria in one
  Workstream.
- A Work Item with no Estimate.
- A Work Item created with a due date already in the past.
- Hours booked on a Work Item after it was closed.
- Hours booked on the wrong open Work Item: a person books a week's hours on an open Work
  Item of another Workstream, while their own active Work Item gets none.
- The unlinked contingency drawdown (already planted by Story 1.4).
