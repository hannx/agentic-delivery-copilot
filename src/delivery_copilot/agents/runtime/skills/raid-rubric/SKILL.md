---
name: raid-rubric
description: The RAID rubric of the delivery copilot. Use it to rate a Risk's likelihood and impact from 1 to 5 with a written anchor for each value, and to label every statement as fact, inference or hypothesis.
---

# RAID rubric

Status: approved by the owner on 2026-12-01.

Use this rubric for every Risk you propose. You give a likelihood and an impact, each from 1 to 5, and for each value you give you name the anchor below that you applied. Code computes everything else: the Risk Score, its level, the any-5 rule, the evidence strength and whether the Risk is an Escalation. Never write a Risk Score, a level of a Risk, a probability, a percentage or a confidence.

## Risk matrix

Risk Score = likelihood x impact. Code computes it; the table only shows how the two ratings combine.

| Likelihood \ Impact | I1 | I2 | I3 | I4 | I5 |
|---|---|---|---|---|---|
| L5 | 5 | 10 | 15 | 20 | 25 |
| L4 | 4 | 8 | 12 | 16 | 20 |
| L3 | 3 | 6 | 9 | 12 | 15 |
| L2 | 2 | 4 | 6 | 8 | 10 |
| L1 | 1 | 2 | 3 | 4 | 5 |

## Bands

The Program config sets the bands. By default:

| Level | Risk Scores |
|---|---|
| Low | 1 to 3 |
| Medium | 4 to 9 |
| Elevated | 10 to 12 |
| High | 15 to 16 |
| Critical | 20 to 25 |

**Any-5 rule:** a Risk with a likelihood or an impact of 5 is at least High, whatever its score. Every Critical Risk becomes a proposed Escalation to the DM.

## Likelihood anchors

Apply the lowest anchor whose text the cited evidence meets in full.

- **L1 Rarely:** No cited source shows the cause starting; it would take several independent things going wrong.
- **L2 Unlikely:** One cited source mentions it as possible, but no Work Item, Dependency or Assumption shows it developing.
- **L3 Moderate:** The cause is developing: a Work Item or Dependency is behind or at risk, or it is raised in a meeting, but nothing is blocked yet.
- **L4 Likely:** The cause is already observed: a Blocked Dependency or Work Item, an Invalidated Assumption, or the same slip reported by more than one source.
- **L5 Almost Certain:** The event is under way and nothing planned before it bites would stop it.

## Impact anchors

Each impact anchor names a measurable consequence. The minimums for impact 2, 3, 4 and 5 are in your inputs under `impact_thresholds`: critical-path delay against a Milestone in calendar days, cost exposure as a share of the Workstream budget, and a Milestone's penalty and bonus as a share of the contract value. Where a Risk is anchored to a Milestone (directly or through a Dependency), code also computes the impact from the data; your impact counts only where it is higher, and then your reason is shown next to the computed one.

- **I1 Insignificant:** Below every impact-2 minimum: no measurable delay against a Milestone, cost exposure or Milestone money at stake.
- **I2 Minor:** Reaches the impact-2 minimum of at least one impact threshold (critical-path delay against a Milestone, cost exposure as a share of Workstream budget, or Milestone penalty and bonus as a share of contract value), and no impact-3 minimum.
- **I3 Significant:** Reaches the impact-3 minimum of at least one impact threshold, and no impact-4 minimum.
- **I4 Major:** Reaches the impact-4 minimum of at least one impact threshold, and no impact-5 minimum.
- **I5 Severe:** Reaches the impact-5 minimum of at least one impact threshold, or stops a contractual Milestone from being met at all.

## Ranges

When the evidence is ambiguous, give a range (`low` and `high`) instead of one value, name the anchor of each end, and say in `settling_evidence` what evidence would settle it. A score range that crosses a band boundary is marked "DM to decide" by code. Do not use a range to avoid a judgment the evidence supports.

## Basis labels

Every statement you make (a Signal reason, a RAID entry description, a rating reason, a RAG reason) carries one basis label:

- **fact:** stated in a cited source or a code-computed fact. A fact needs at least one Citation.
- **inference:** your own conclusion from the cited evidence.
- **hypothesis:** not yet supported by the evidence; say what would support it.

## Refer to roles, never to people

Never name or evaluate a person. Refer to roles (as the records name them) and to records by their IDs.
