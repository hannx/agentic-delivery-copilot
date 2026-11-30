"""The one link function (owner decision D2) and code-assigned Signal IDs (FR-11, AD-6)."""

from __future__ import annotations

from typing import Any

import pytest

from delivery_contracts.answer_key import ExpectedSignal, RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.signals import Signal, SignalProposal, WorkItemCitation
from delivery_copilot.domain.signals import (
    SPECIFIC_ANCHOR_FIELDS,
    assign_signal_id,
    signals_link,
)


def _proposal(category: int, week: int = 3, **anchors: list[str]) -> SignalProposal:
    return _proposal_with(category, anchors, week=week)


def _proposal_with(
    category: int, anchors: dict[str, list[str]], *, week: int = 3
) -> SignalProposal:
    return SignalProposal(
        category=SignalCategory(category),
        anchors=SignalAnchors.model_validate(anchors),
        citations=(WorkItemCitation(work_item_id="INT-402"),),
        week=week,
        level=RiskLevel.HIGH,
        description="Interface build slips past its due date",
    )


def _expected(category: int, **anchors: list[str]) -> ExpectedSignal:
    return ExpectedSignal(
        category=SignalCategory(category),
        anchors=SignalAnchors.model_validate(anchors),
        level=RiskLevel.HIGH,
        detection_week=3,
        description="Interface build slips past its due date",
    )


LINK_CASES: list[Any] = [
    pytest.param(
        _proposal(5, work_item_ids=["INT-402"]),
        _proposal(5, work_item_ids=["INT-402"]),
        True,
        id="shared_specific_anchor",
    ),
    pytest.param(
        _proposal(5, work_item_ids=["INT-402"]),
        _proposal(5, work_item_ids=["INT-403"]),
        False,
        id="same_category_nothing_shared",
    ),
    pytest.param(
        _proposal(2, work_item_ids=["INT-402"]),
        _proposal(5, work_item_ids=["INT-402"]),
        False,
        id="different_category_shared_anchor",
    ),
    pytest.param(
        _proposal(5, workstream_ids=["WS-INT"], work_item_ids=["INT-402"]),
        _proposal(5, workstream_ids=["WS-INT"], milestone_ids=["MS-CUT"]),
        False,
        id="two_risks_in_one_workstream",
    ),
    pytest.param(
        _proposal(3, workstream_ids=["WS-INT"]),
        _proposal(3, workstream_ids=["WS-INT"]),
        True,
        id="workstream_only_pair",
    ),
    pytest.param(
        _proposal(3, workstream_ids=["WS-INT"]),
        _proposal(3, workstream_ids=["WS-INT"], work_item_ids=["INT-402"]),
        False,
        id="workstream_only_vs_specific",
    ),
    pytest.param(
        _proposal(6, utterance_ids=["U-0101"]),
        _proposal(6, utterance_ids=["U-0207"]),
        False,
        id="transcript_only_different_utterances",
    ),
]


@pytest.mark.parametrize(("first", "second", "expected"), LINK_CASES)
def test_link_cases(first: SignalProposal, second: SignalProposal, expected: bool) -> None:
    assert signals_link(first, second) is expected


@pytest.mark.parametrize(("first", "second", "expected"), LINK_CASES)
def test_link_is_symmetric(first: SignalProposal, second: SignalProposal, expected: bool) -> None:
    assert signals_link(second, first) is expected


@pytest.mark.parametrize(
    "field",
    [
        "work_item_ids",
        "milestone_ids",
        "assumption_ids",
        "dependency_ids",
        "utterance_ids",
        "drawdown_ids",
    ],
)
def test_each_specific_anchor_type_links(field: str) -> None:
    first = _proposal_with(5, {field: ["X-1", "X-2"]})
    second = _proposal_with(5, {"workstream_ids": ["WS-OTHER"], field: ["X-2"]})

    assert signals_link(first, second) is True


def test_specific_anchor_fields_are_every_anchor_type_but_workstream() -> None:
    assert set(SPECIFIC_ANCHOR_FIELDS) == set(SignalAnchors.model_fields) - {"workstream_ids"}


def test_same_id_under_different_anchor_types_does_not_link() -> None:
    first = _proposal(5, work_item_ids=["X-1"])
    second = _proposal(5, milestone_ids=["X-1"])

    assert signals_link(first, second) is False


def test_workstream_only_pair_in_different_workstreams_does_not_link() -> None:
    assert (
        signals_link(
            _proposal(3, workstream_ids=["WS-INT"]), _proposal(3, workstream_ids=["WS-MIG"])
        )
        is False
    )


def test_link_accepts_signal_proposal_and_expected_signal() -> None:
    signal = assign_signal_id(_proposal(5, work_item_ids=["INT-402"]), ordinal=1)
    expected = _expected(5, work_item_ids=["INT-402"])

    assert signals_link(signal, expected) is True
    assert signals_link(expected, signal) is True
    assert signals_link(_proposal(5, work_item_ids=["INT-402"]), expected) is True
    assert signals_link(signal, _expected(5, work_item_ids=["INT-403"])) is False


@pytest.mark.parametrize(
    ("week", "ordinal", "signal_id"),
    [
        (3, 1, "SIG-003-001"),
        (12, 45, "SIG-012-045"),
        (1, 999, "SIG-001-999"),
        (999, 7, "SIG-999-007"),
    ],
)
def test_assign_signal_id_format(week: int, ordinal: int, signal_id: str) -> None:
    signal = assign_signal_id(_proposal(5, week=week, work_item_ids=["INT-402"]), ordinal=ordinal)

    assert signal.signal_id == signal_id


def test_assign_signal_id_copies_every_proposal_field() -> None:
    proposal = _proposal(5, work_item_ids=["INT-402"], workstream_ids=["WS-INT"])

    signal = assign_signal_id(proposal, ordinal=2)

    assert isinstance(signal, Signal)
    assert signal.model_dump(exclude={"signal_id"}) == proposal.model_dump()


@pytest.mark.parametrize("ordinal", [0, -1, 1000])
def test_assign_signal_id_rejects_ordinal_out_of_range(ordinal: int) -> None:
    with pytest.raises(ValueError, match="ordinal"):
        assign_signal_id(_proposal(5, work_item_ids=["INT-402"]), ordinal=ordinal)


def test_assign_signal_id_rejects_week_above_999() -> None:
    with pytest.raises(ValueError, match="week"):
        assign_signal_id(_proposal(5, week=1000, work_item_ids=["INT-402"]), ordinal=1)


def test_numbering_an_existing_signal_gives_a_signal_with_the_new_id() -> None:
    signal = assign_signal_id(_proposal(5, work_item_ids=["INT-402"]), ordinal=1)

    renumbered = assign_signal_id(signal, ordinal=2)

    assert renumbered.signal_id == "SIG-003-002"
    assert renumbered.model_dump(exclude={"signal_id"}) == signal.model_dump(exclude={"signal_id"})
