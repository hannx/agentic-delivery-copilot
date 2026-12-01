# RAID rubric: owner approval

Status: **approved by the owner on 2026-12-01.** The owner chose "Approve all (Recommended)" for the anchor texts, the impact thresholds and the likelihood of an analyst's Signal below; the texts are unchanged.

The Risk Analyst rates each Risk's likelihood and impact from 1 to 5 (anchor names are the PRD FR-12 scale names) and names the written anchor it applied for each value. Code computes everything else (Risk Score, level, any-5 rule, evidence strength, Escalation). The texts live in `src/delivery_copilot/domain/raid_rubric.py`; the Skill `src/delivery_copilot/agents/runtime/skills/raid-rubric/SKILL.md` holds them word for word (a test checks it). To change a text, change both; the test fails until they match.

## Likelihood anchors

| ID | Name | Applies when |
|---|---|---|
| L1 | Rarely | No cited source shows the cause starting; it would take several independent things going wrong. |
| L2 | Unlikely | One cited source mentions it as possible, but no Work Item, Dependency or Assumption shows it developing. |
| L3 | Moderate | The cause is developing: a Work Item or Dependency is behind or at risk, or it is raised in a meeting, but nothing is blocked yet. |
| L4 | Likely | The cause is already observed: a Blocked Dependency or Work Item, an Invalidated Assumption, or the same slip reported by more than one source. |
| L5 | Almost Certain | The event is under way and nothing planned before it bites would stop it. |

## Impact anchors

| ID | Name | Applies when |
|---|---|---|
| I1 | Insignificant | Below every impact-2 minimum: no measurable delay against a Milestone, cost exposure or Milestone money at stake. |
| I2 | Minor | Reaches the impact-2 minimum of at least one impact threshold (critical-path delay against a Milestone, cost exposure as a share of Workstream budget, or Milestone penalty and bonus as a share of contract value), and no impact-3 minimum. |
| I3 | Significant | Reaches the impact-3 minimum of at least one impact threshold, and no impact-4 minimum. |
| I4 | Major | Reaches the impact-4 minimum of at least one impact threshold, and no impact-5 minimum. |
| I5 | Severe | Reaches the impact-5 minimum of at least one impact threshold, or stops a contractual Milestone from being met at all. |

## Impact thresholds

From `[risk_matrix.impact_anchors]` in `config/programs/PRG-ERP.toml` (PRD defaults). Each column is the minimum for that impact; below the impact-2 minimum is impact 1. The highest impact reached wins.

| Consequence | Impact 2 | Impact 3 | Impact 4 | Impact 5 |
|---|---|---|---|---|
| Critical-path delay against a Milestone (calendar days) | 1 | 5 | 10 | 20 |
| Cost exposure / Workstream budget | 1% | 3% | 5% | 10% |
| Milestone penalty + bonus / contract value | 0.25% | 0.5% | 1% | 2.5% |

Where a Risk is anchored to a Milestone (directly or through a Dependency), code computes the impact from these thresholds; the analyst's impact is used only where it is higher, and then both values and the analyst's reason are shown.

## Likelihood of an analyst's Signal

Code, not the analyst, sets the level of a Signal the Risk Analyst raises (for example a contradicted Assumption): the band of `contradicted_assumption_likelihood` (default 4: already observed) times the impact from the data for its Milestones (directly or through an anchored Dependency), or `unquantified_impact` (default 3) when none is quantifiable. Both are in `[risk_matrix]` of the Program config.

## Decision

- [x] Likelihood anchor texts approved (or changes listed here)
- [x] Impact anchor texts approved (or changes listed here)
- [x] Impact thresholds approved (or changes listed here)
- [x] `contradicted_assumption_likelihood` = 4 approved (or changes listed here)
