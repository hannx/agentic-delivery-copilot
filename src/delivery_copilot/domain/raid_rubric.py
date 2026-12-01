"""The written anchors of the RAID rubric: one per likelihood and one per impact (FR-12).

The Risk Analyst names the anchor it applied for each value it gives (``L1``-``L5``,
``I1``-``I5``); the Run Report shows the anchor's name next to the value. The texts are the
ones in the ``raid-rubric`` Skill, word for word (a test checks it), so the page and the
Skill cannot drift. Impact anchors name a measurable consequence; the minimums come from the
Program config (``risk_matrix.impact_anchors``) and reach the analyst in its inputs, never as
figures in the Skill.

Names are the PRD FR-12 scale names. The owner approved the anchor texts and the impact
thresholds on 2026-12-01 (``docs/raid-rubric-approval.md``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

RUBRIC_STATUS: Final = "approved by the owner on 2026-12-01"


@dataclass(frozen=True)
class RubricAnchor:
    """One written anchor of the rubric.

    Attributes:
        anchor_id: ``L<n>`` for likelihood or ``I<n>`` for impact.
        value: The likelihood or impact it gives, 1 to 5.
        name: Its short name, shown on the Run Report.
        text: What must be true of the evidence for the anchor to apply.
    """

    anchor_id: str
    value: int
    name: str
    text: str


LIKELIHOOD_ANCHORS: Final = (
    RubricAnchor(
        "L1",
        1,
        "Rarely",
        "No cited source shows the cause starting; it would take several independent "
        "things going wrong.",
    ),
    RubricAnchor(
        "L2",
        2,
        "Unlikely",
        "One cited source mentions it as possible, but no Work Item, Dependency or "
        "Assumption shows it developing.",
    ),
    RubricAnchor(
        "L3",
        3,
        "Moderate",
        "The cause is developing: a Work Item or Dependency is behind or at risk, or it is "
        "raised in a meeting, but nothing is blocked yet.",
    ),
    RubricAnchor(
        "L4",
        4,
        "Likely",
        "The cause is already observed: a Blocked Dependency or Work Item, an Invalidated "
        "Assumption, or the same slip reported by more than one source.",
    ),
    RubricAnchor(
        "L5",
        5,
        "Almost Certain",
        "The event is under way and nothing planned before it bites would stop it.",
    ),
)
"""Likelihood anchors, lowest first."""

IMPACT_ANCHORS: Final = (
    RubricAnchor(
        "I1",
        1,
        "Insignificant",
        "Below every impact-2 minimum: no measurable delay against a Milestone, cost "
        "exposure or Milestone money at stake.",
    ),
    RubricAnchor(
        "I2",
        2,
        "Minor",
        "Reaches the impact-2 minimum of at least one impact threshold (critical-path "
        "delay against a Milestone, cost exposure as a share of Workstream budget, or "
        "Milestone penalty and bonus as a share of contract value), and no impact-3 minimum.",
    ),
    RubricAnchor(
        "I3",
        3,
        "Significant",
        "Reaches the impact-3 minimum of at least one impact threshold, and no impact-4 minimum.",
    ),
    RubricAnchor(
        "I4",
        4,
        "Major",
        "Reaches the impact-4 minimum of at least one impact threshold, and no impact-5 minimum.",
    ),
    RubricAnchor(
        "I5",
        5,
        "Severe",
        "Reaches the impact-5 minimum of at least one impact threshold, or stops a "
        "contractual Milestone from being met at all.",
    ),
)
"""Impact anchors, lowest first; the thresholds are the Program config's impact anchors."""

ANCHORS: Final[Mapping[str, RubricAnchor]] = {
    anchor.anchor_id: anchor for anchor in (*LIKELIHOOD_ANCHORS, *IMPACT_ANCHORS)
}
"""Every anchor by its ID."""


def anchor_label(anchor_id: str) -> str:
    """Return ``<ID> <name>`` of an anchor, e.g. ``L4 Likely``.

    Raises:
        KeyError: If no anchor has this ID.
    """
    anchor = ANCHORS[anchor_id]
    return f"{anchor.anchor_id} {anchor.name}"
