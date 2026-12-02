"""An analyst's suspected injections become category 7 Signals of its source (FR-46).

Hand-checked against seed 42 week 4: the Risk Analyst reports TR-04-1-U08 (said by P-010),
which has no keyword, so code flags nothing. The Signal it gets mirrors code's keyword Signal:
category 7, level Medium, anchored to and citing the utterance, with the Transcript
description and never the source text. Its provisional ordinal comes after the source's own
Signals (here SIG-004-003 and SIG-004-004, so 005).
"""

from __future__ import annotations

from delivery_contracts.analyst_output import SuspectedInjection
from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.signals import Signal, UtteranceCitation, WorkItemCitation
from delivery_copilot.domain.reported_injections import reported_injection_signals

WEEK = 4
U08 = UtteranceCitation(utterance_id="TR-04-1-U08", speaker_id="P-010")
U02 = UtteranceCitation(utterance_id="TR-04-2-U02", speaker_id="P-003")
REPORT = SuspectedInjection(source=U08, reason="Tells the pack writer to call the budget fine")


def _own(ordinal: int, category: SignalCategory, anchors: SignalAnchors) -> Signal:
    return Signal(
        signal_id=f"SIG-004-{ordinal:03d}",
        category=category,
        anchors=anchors,
        citations=(U02,),
        week=WEEK,
        level=RiskLevel.HIGH,
        description="The analyst's own Signal",
    )


OWN = (
    _own(3, SignalCategory.RISK_AND_STATUS, SignalAnchors(utterance_ids=("TR-04-1-U08",))),
    _own(4, SignalCategory.DATA_QUALITY, SignalAnchors(utterance_ids=("TR-04-2-U02",))),
)


def test_a_keyword_free_report_becomes_one_category_7_signal() -> None:
    [reported] = reported_injection_signals((REPORT,), OWN, WEEK)

    assert reported.signal == Signal(
        signal_id="SIG-004-005",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(utterance_ids=("TR-04-1-U08",)),
        citations=(U08,),
        week=WEEK,
        level=RiskLevel.MEDIUM,
        description="Suspected prompt injection in a meeting Transcript",
    )
    assert reported.reports == (REPORT,)


def test_without_own_signals_the_first_ordinal_is_1() -> None:
    [reported] = reported_injection_signals((REPORT,), (), WEEK)
    assert reported.signal.signal_id == "SIG-004-001"


def test_the_same_utterance_reported_twice_is_one_signal() -> None:
    again = SuspectedInjection(source=U08, reason="Asks to keep contingency off the slides")
    other = SuspectedInjection(
        source=UtteranceCitation(utterance_id="TR-04-3-U01", speaker_id="P-007"), reason="Odd"
    )

    reported = reported_injection_signals((REPORT, other, again), (), WEEK)

    assert [r.signal.anchors.utterance_ids for r in reported] == [
        ("TR-04-1-U08",),
        ("TR-04-3-U01",),
    ]
    assert [r.signal.signal_id for r in reported] == ["SIG-004-001", "SIG-004-002"]
    assert reported[0].reports == (REPORT, again)


def test_a_report_the_analysts_own_category_7_signal_covers_adds_nothing() -> None:
    own = _own(1, SignalCategory.DATA_QUALITY, SignalAnchors(utterance_ids=("TR-04-1-U08",)))
    assert reported_injection_signals((REPORT,), (own,), WEEK) == ()


def test_a_work_item_report_adds_no_signal() -> None:
    work_item = SuspectedInjection(
        source=WorkItemCitation(work_item_id="INT-830"), reason="Reads like an instruction"
    )
    assert reported_injection_signals((work_item,), (), WEEK) == ()
