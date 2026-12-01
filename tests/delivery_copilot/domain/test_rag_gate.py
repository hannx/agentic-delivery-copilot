"""Code shows "Cannot assess" for a RAG Status whose data is missing (NFR-4, FR-12)."""

from __future__ import annotations

from typing import Any

from delivery_contracts.answer_key import RagSubjectType
from delivery_contracts.raid import RagStatusProposal
from delivery_copilot.domain.rag_gate import (
    CANNOT_ASSESS,
    MILESTONE_DATASETS,
    MILESTONE_STEPS,
    WORKSTREAM_DATASETS,
    WORKSTREAM_STEPS,
    gate_rag_statuses,
)


def _proposal(subject_type: str, subject_id: str, status: str) -> RagStatusProposal:
    raw: dict[str, Any] = {
        "subject_type": subject_type,
        "subject_id": subject_id,
        "status": status,
        "reason": {"text": "Because", "basis": "inference"},
    }
    return RagStatusProposal.model_validate(raw)


PROPOSALS = (_proposal("Workstream", "WS-A", "Green"), _proposal("Milestone", "MS-05", "Amber"))


def test_each_status_depends_on_its_datasets_and_compute_steps() -> None:
    assert WORKSTREAM_DATASETS == ("work_items", "workstream_budgets", "planned_value", "rate_card")
    assert WORKSTREAM_STEPS == ("finance", "evm")
    assert MILESTONE_DATASETS == ("milestones", "dependencies", "work_items")
    assert MILESTONE_STEPS == ("raid",)


def test_with_all_data_every_proposal_is_shown_as_proposed() -> None:
    rows = gate_rag_statuses(
        PROPOSALS,
        missing_datasets=frozenset(),
        not_computed=frozenset(),
        workstream_ids=("WS-A",),
        milestone_ids=("MS-05",),
    )
    assert [(r.subject_id, r.status, r.gap) for r in rows] == [
        ("WS-A", "Green", None),
        ("MS-05", "Amber", None),
    ]
    assert rows[0].proposal == PROPOSALS[0]


def test_a_finance_gap_makes_the_workstream_cannot_assess_naming_it() -> None:
    rows = gate_rag_statuses(
        PROPOSALS,
        missing_datasets=frozenset({"workstream_budgets", "planned_value", "rate_card"}),
        not_computed=frozenset({"finance", "evm"}),
        workstream_ids=("WS-A",),
        milestone_ids=("MS-05",),
    )
    workstream, milestone = rows
    assert workstream.status == CANNOT_ASSESS == "Cannot assess"
    assert workstream.gap == (
        "data missing: workstream_budgets, planned_value, rate_card; not computed: finance, evm"
    )
    assert workstream.proposal == PROPOSALS[0]
    assert (milestone.status, milestone.gap) == ("Amber", None)


def test_a_step_not_computed_alone_is_enough() -> None:
    [row] = gate_rag_statuses(
        PROPOSALS[1:],
        missing_datasets=frozenset(),
        not_computed=frozenset({"raid"}),
        workstream_ids=(),
        milestone_ids=("MS-05",),
    )
    assert (row.status, row.gap) == (CANNOT_ASSESS, "not computed: raid")


def test_without_the_risk_analyst_every_workstream_and_milestone_cannot_be_assessed() -> None:
    rows = gate_rag_statuses(
        None,
        missing_datasets=frozenset(),
        not_computed=frozenset(),
        workstream_ids=("WS-A", "WS-B"),
        milestone_ids=("MS-01",),
        analyst_missing="Failed: the agent call did not complete",
    )
    assert [(r.subject_type, r.subject_id, r.status) for r in rows] == [
        (RagSubjectType.WORKSTREAM, "WS-A", CANNOT_ASSESS),
        (RagSubjectType.WORKSTREAM, "WS-B", CANNOT_ASSESS),
        (RagSubjectType.MILESTONE, "MS-01", CANNOT_ASSESS),
    ]
    assert rows[0].gap == (
        "the Risk Analyst did not complete (Failed: the agent call did not complete)"
    )
    assert rows[0].proposal is None


def test_a_subject_without_a_proposal_but_with_a_gap_cannot_be_assessed() -> None:
    rows = gate_rag_statuses(
        PROPOSALS[1:],
        missing_datasets=frozenset({"rate_card"}),
        not_computed=frozenset({"finance"}),
        workstream_ids=("WS-A", "WS-B"),
        milestone_ids=("MS-05", "MS-06"),
    )
    assert [(r.subject_id, r.status, r.gap) for r in rows] == [
        ("MS-05", "Amber", None),
        ("WS-A", CANNOT_ASSESS, "data missing: rate_card; not computed: finance"),
        ("WS-B", CANNOT_ASSESS, "data missing: rate_card; not computed: finance"),
    ]


def test_without_a_reason_the_missing_analyst_gap_has_no_parenthesis() -> None:
    [row] = gate_rag_statuses(
        None,
        missing_datasets=frozenset(),
        not_computed=frozenset(),
        workstream_ids=("WS-A",),
        milestone_ids=(),
    )
    assert row.gap == "the Risk Analyst did not complete"
