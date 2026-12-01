"""Code decides whether a proposed RAG Status can be shown, or "Cannot assess" (NFR-4, FR-12).

A Workstream's RAG Status rests on the datasets ``work_items``, ``workstream_budgets``,
``planned_value`` and ``rate_card`` and on the compute steps ``finance`` and ``evm``; a
Milestone's on ``milestones``, ``dependencies`` and ``work_items`` and on the compute step
``raid``. If any of them is missing (a source gap) or was not computed, the status shown is
"Cannot assess" naming the gap, whatever the Risk Analyst proposed: a Green status over
missing data would be false comfort. A configured Workstream or loaded Milestone the analyst
gave no status for is shown as "Cannot assess" too when its data has a gap. Quarantined
records alone do not trigger it. If the
Risk Analyst did not complete, every configured Workstream and loaded Milestone is "Cannot
assess", naming that.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Final

from delivery_contracts.answer_key import RagSubjectType
from delivery_contracts.raid import RagStatusProposal

CANNOT_ASSESS: Final = "Cannot assess"
WORKSTREAM_DATASETS: Final = ("work_items", "workstream_budgets", "planned_value", "rate_card")
WORKSTREAM_STEPS: Final = ("finance", "evm")
MILESTONE_DATASETS: Final = ("milestones", "dependencies", "work_items")
MILESTONE_STEPS: Final = ("raid",)
_DEPENDS_ON: Final = {
    RagSubjectType.WORKSTREAM: (WORKSTREAM_DATASETS, WORKSTREAM_STEPS),
    RagSubjectType.MILESTONE: (MILESTONE_DATASETS, MILESTONE_STEPS),
}


@dataclass(frozen=True)
class GatedRag:
    """A RAG Status as the page shows it.

    Attributes:
        subject_type: Workstream or Milestone.
        subject_id: Its ID.
        status: The proposed status, or "Cannot assess".
        gap: What is missing when it cannot be assessed; None otherwise.
        proposal: The Risk Analyst's proposal, if it made one.
    """

    subject_type: RagSubjectType
    subject_id: str
    status: str
    gap: str | None = None
    proposal: RagStatusProposal | None = None


def _gap(
    subject_type: RagSubjectType, missing_datasets: Collection[str], not_computed: Collection[str]
) -> str | None:
    datasets, steps = _DEPENDS_ON[subject_type]
    parts = []
    missing = [name for name in datasets if name in missing_datasets]
    if missing:
        parts.append(f"data missing: {', '.join(missing)}")
    skipped = [key for key in steps if key in not_computed]
    if skipped:
        parts.append(f"not computed: {', '.join(skipped)}")
    return "; ".join(parts) or None


def _gated(
    proposal: RagStatusProposal, missing_datasets: Collection[str], not_computed: Collection[str]
) -> GatedRag:
    gap = _gap(proposal.subject_type, missing_datasets, not_computed)
    return GatedRag(
        subject_type=proposal.subject_type,
        subject_id=proposal.subject_id,
        status=proposal.status.value if gap is None else CANNOT_ASSESS,
        gap=gap,
        proposal=proposal,
    )


def gate_rag_statuses(  # noqa: PLR0913  # the proposals and everything the gate reads
    proposals: Sequence[RagStatusProposal] | None,
    *,
    missing_datasets: Collection[str],
    not_computed: Collection[str],
    workstream_ids: Sequence[str],
    milestone_ids: Sequence[str],
    analyst_missing: str | None = None,
) -> tuple[GatedRag, ...]:
    """Return the RAG Statuses to show, each proposal gated on its data.

    Args:
        proposals: The Risk Analyst's proposals; None when it did not complete.
        missing_datasets: Datasets with a source gap this week.
        not_computed: Compute steps that were skipped or failed.
        workstream_ids: The configured Workstreams.
        milestone_ids: The loaded Milestones.
        analyst_missing: Why the Risk Analyst's proposals are missing, when ``proposals``
            is None.
    """
    subjects = [
        *((RagSubjectType.WORKSTREAM, subject) for subject in workstream_ids),
        *((RagSubjectType.MILESTONE, subject) for subject in milestone_ids),
    ]
    if proposals is None:
        reason = "" if analyst_missing is None else f" ({analyst_missing})"
        gap = f"the Risk Analyst did not complete{reason}"
        return tuple(GatedRag(kind, subject, CANNOT_ASSESS, gap) for kind, subject in subjects)
    proposed = {(p.subject_type, p.subject_id) for p in proposals}
    unproposed = (
        GatedRag(kind, subject, CANNOT_ASSESS, missing)
        for kind, subject in subjects
        if (kind, subject) not in proposed
        and (missing := _gap(kind, missing_datasets, not_computed)) is not None
    )
    return (*(_gated(p, missing_datasets, not_computed) for p in proposals), *unproposed)
