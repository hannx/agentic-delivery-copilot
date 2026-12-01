"""Run history: Signal continuity across final weeks and trends of key figures (FR-73, AD-6)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.facts import Fact, FactUnit, SourceReference
from delivery_contracts.program_config import WorkstreamConfig
from delivery_contracts.signals import FactCitation, Signal, SignalProposal, WorkItemCitation
from delivery_copilot.domain.facts import format_value
from delivery_copilot.domain.history import (
    KeyFigure,
    PreviousWeek,
    RunHistory,
    SignalStatus,
    TrackedSignal,
    continue_signals,
    detection_week,
    key_figures,
    trend_rows,
)
from delivery_copilot.domain.signals import assign_signal_id

OVERSPEND = SignalCategory.SYSTEMIC_OVERSPEND
DEFECT = SignalCategory.DATA_QUALITY


def _signal(
    week: int,
    ordinal: int,
    *,
    category: SignalCategory = DEFECT,
    work_items: tuple[str, ...] = (),
    workstreams: tuple[str, ...] = (),
    level: RiskLevel = RiskLevel.LOW,
    description: str = "A finding",
) -> Signal:
    citations = tuple(WorkItemCitation(work_item_id=item) for item in work_items) or (
        FactCitation(fact_id="burn_vs_plan.program"),
    )
    proposal = SignalProposal(
        category=category,
        anchors=SignalAnchors(work_item_ids=work_items, workstream_ids=workstreams),
        citations=citations,
        week=week,
        level=level,
        description=description,
    )
    return assign_signal_id(proposal, ordinal=ordinal)


def _previous(*tracked: TrackedSignal, week: int = 3) -> PreviousWeek:
    return PreviousWeek(
        run_id=f"{week:02d}-20261127T090507Z", week=week, signals=tracked, figures=()
    )


def _open(signal: Signal) -> TrackedSignal:
    return TrackedSignal(signal=signal, status=SignalStatus.NEW)


def _statuses(history: RunHistory) -> list[tuple[str, SignalStatus]]:
    return [(tracked.signal.signal_id, tracked.status) for tracked in history.signals]


def test_without_a_previous_final_week_every_signal_is_new_with_todays_id() -> None:
    current = (_signal(4, 1, work_items=("WI-1",)), _signal(4, 2, work_items=("WI-2",)))
    history = continue_signals(current, None)
    assert history.previous is None
    assert _statuses(history) == [
        ("SIG-004-001", SignalStatus.NEW),
        ("SIG-004-002", SignalStatus.NEW),
    ]
    assert history.current_signals == current


def test_a_signal_raised_again_keeps_its_id_and_is_ongoing() -> None:
    old = _signal(3, 1, category=OVERSPEND, workstreams=("WS-INT",), description="Old text")
    now = _signal(4, 1, category=OVERSPEND, workstreams=("WS-INT",), level=RiskLevel.CRITICAL)
    history = continue_signals((now,), _previous(_open(old)))
    assert _statuses(history) == [("SIG-003-001", SignalStatus.ONGOING)]
    [kept] = history.current_signals
    assert kept.week == 4
    assert kept.level is RiskLevel.CRITICAL
    assert kept.description == "A finding"
    assert kept.citations == now.citations


def test_an_open_signal_not_raised_again_is_closed_and_a_new_one_counts_from_one() -> None:
    old = _signal(3, 1, work_items=("WI-1",))
    fresh = _signal(4, 2, work_items=("WI-9",))
    history = continue_signals((fresh,), _previous(_open(old)))
    assert _statuses(history) == [
        ("SIG-004-001", SignalStatus.NEW),
        ("SIG-003-001", SignalStatus.CLOSED),
    ]
    assert history.current_signals == (assign_signal_id(fresh, ordinal=1),)
    closed = history.signals[1].signal
    assert closed == old


def test_new_signals_are_numbered_from_one_counting_only_new_ones() -> None:
    old = _signal(3, 1, work_items=("WI-1",))
    current = (
        _signal(4, 1, work_items=("WI-1",)),
        _signal(4, 2, work_items=("WI-2",)),
        _signal(4, 3, work_items=("WI-3",)),
    )
    history = continue_signals(current, _previous(_open(old)))
    assert [signal.signal_id for signal in history.current_signals] == [
        "SIG-003-001",
        "SIG-004-001",
        "SIG-004-002",
    ]


def test_a_signal_closed_in_the_previous_week_is_not_continued() -> None:
    old = _signal(2, 1, work_items=("WI-1",))
    previous = _previous(TrackedSignal(signal=old, status=SignalStatus.CLOSED))
    history = continue_signals((_signal(4, 1, work_items=("WI-1",)),), previous)
    assert _statuses(history) == [("SIG-004-001", SignalStatus.NEW)]


def test_ongoing_signals_of_the_previous_week_carry_their_first_id_on() -> None:
    first = _signal(2, 4, work_items=("WI-1",))
    previous = _previous(TrackedSignal(signal=first, status=SignalStatus.ONGOING))
    history = continue_signals((_signal(4, 1, work_items=("WI-1",)),), previous)
    assert _statuses(history) == [("SIG-002-004", SignalStatus.ONGOING)]
    assert detection_week(history.signals[0].signal.signal_id) == 2


def test_anchors_of_a_linked_signal_are_the_union_old_first() -> None:
    old = _signal(3, 1, work_items=("WI-1", "WI-2"))
    now = _signal(4, 1, work_items=("WI-3", "WI-1"))
    [kept] = continue_signals((now,), _previous(_open(old))).current_signals
    assert kept.anchors.work_item_ids == ("WI-1", "WI-2", "WI-3")


def test_two_current_signals_linking_one_open_signal_the_best_match_keeps_its_id() -> None:
    old = _signal(3, 1, work_items=("WI-1", "WI-2"))
    partial = _signal(4, 1, work_items=("WI-1", "WI-3"))
    identical = _signal(4, 2, work_items=("WI-1", "WI-2"))
    history = continue_signals((partial, identical), _previous(_open(old)))
    assert _statuses(history) == [
        ("SIG-004-001", SignalStatus.NEW),
        ("SIG-003-001", SignalStatus.ONGOING),
    ]
    ids = [signal.signal_id for signal in history.current_signals]
    assert len(ids) == len(set(ids))


def test_more_shared_specific_anchors_win_over_fewer() -> None:
    old = _signal(3, 1, work_items=("WI-1", "WI-2", "WI-3"))
    one = _signal(4, 1, work_items=("WI-1", "WI-8"))
    two = _signal(4, 2, work_items=("WI-1", "WI-2", "WI-9"))
    history = continue_signals((one, two), _previous(_open(old)))
    assert _statuses(history) == [
        ("SIG-004-001", SignalStatus.NEW),
        ("SIG-003-001", SignalStatus.ONGOING),
    ]


def test_one_current_signal_linking_two_open_ones_takes_the_lowest_id_on_a_tie() -> None:
    low = _signal(3, 1, work_items=("WI-1",))
    high = _signal(3, 2, work_items=("WI-1",))
    now = _signal(4, 1, work_items=("WI-1",))
    history = continue_signals((now,), _previous(_open(high), _open(low)))
    assert _statuses(history) == [
        ("SIG-003-001", SignalStatus.ONGOING),
        ("SIG-003-002", SignalStatus.CLOSED),
    ]


def test_identical_anchors_win_over_a_lower_id() -> None:
    partial = _signal(3, 1, work_items=("WI-1", "WI-5"))
    same = _signal(3, 2, work_items=("WI-1",))
    now = _signal(4, 1, work_items=("WI-1",))
    history = continue_signals((now,), _previous(_open(partial), _open(same)))
    assert history.signals[0].signal.signal_id == "SIG-003-002"


def test_equal_matches_are_claimed_in_the_order_of_the_current_signals() -> None:
    old = _signal(3, 1, work_items=("WI-1",))
    first = _signal(4, 1, work_items=("WI-1",), description="first")
    second = _signal(4, 2, work_items=("WI-1",), description="second")
    history = continue_signals((first, second), _previous(_open(old)))
    assert [(t.signal.signal_id, t.signal.description) for t in history.signals] == [
        ("SIG-003-001", "first"),
        ("SIG-004-001", "second"),
    ]


def test_signals_of_another_category_never_link() -> None:
    old = _signal(3, 1, category=OVERSPEND, workstreams=("WS-INT",))
    now = _signal(4, 1, category=DEFECT, workstreams=("WS-INT",))
    history = continue_signals((now,), _previous(_open(old)))
    assert _statuses(history) == [
        ("SIG-004-001", SignalStatus.NEW),
        ("SIG-003-001", SignalStatus.CLOSED),
    ]


def test_detection_week_is_the_week_part_of_the_signal_id() -> None:
    assert detection_week("SIG-012-003") == 12


def _fact(identifier: str, value: str, unit: FactUnit = FactUnit.MONEY) -> Fact:
    return Fact.model_validate(
        {
            "fact_id": identifier,
            "value": Decimal(value),
            "unit": unit,
            "currency": "EUR" if unit is FactUnit.MONEY else None,
            "sources": (SourceReference(dataset="contract"),),
        }
    )


def test_key_figures_keep_every_fact_exactly() -> None:
    facts = (_fact("budget.program", "10.123456"), _fact("cpi.program", "0.5", FactUnit.RATIO))
    assert key_figures(facts) == (
        KeyFigure("budget.program", Decimal("10.123456"), FactUnit.MONEY, "EUR"),
        KeyFigure("cpi.program", Decimal("0.5"), FactUnit.RATIO, None),
    )


WORKSTREAMS = (
    WorkstreamConfig(workstream_id="WS-A", name="Alpha"),
    WorkstreamConfig(workstream_id="WS-B", name="Beta"),
)


def test_trend_rows_list_program_figures_then_burn_per_workstream() -> None:
    rows = trend_rows((), (), WORKSTREAMS)
    assert [row.fact_id for row in rows] == [
        "margin_vs_plan.program",
        "forecast_margin.program",
        "burn_vs_plan.program",
        "planned_value.program",
        "earned_value.program",
        "actual_cost.program",
        "eac.program",
        "cost_variance.program",
        "schedule_variance.program",
        "cpi.program",
        "spi.program",
        "etc.program",
        "earned_schedule.program",
        "schedule_variance_time.program",
        "spi_time.program",
        "burn_vs_plan.workstream.ws_a",
        "burn_vs_plan.workstream.ws_b",
    ]
    assert rows[0].label == "Margin vs Plan"
    assert rows[-1].label == "Burn vs plan, WS-B Beta"


def test_a_trend_row_holds_previous_current_and_the_unrounded_signed_change() -> None:
    previous = (KeyFigure("margin_vs_plan.program", Decimal("-100.005"), FactUnit.MONEY, "EUR"),)
    current = (KeyFigure("margin_vs_plan.program", Decimal("-250.0049"), FactUnit.MONEY, "EUR"),)
    row = trend_rows(previous, current, ())[0]
    assert (row.previous, row.current) == (Decimal("-100.005"), Decimal("-250.0049"))
    assert row.change == Decimal("-149.9999")
    assert (row.unit, row.currency) == (FactUnit.MONEY, "EUR")


@pytest.mark.parametrize(
    ("previous", "current"),
    [((), ("1",)), (("1",), ()), ((), ())],
)
def test_a_figure_missing_in_either_week_has_no_change(
    previous: tuple[str, ...], current: tuple[str, ...]
) -> None:
    def figures(values: tuple[str, ...]) -> tuple[KeyFigure, ...]:
        return tuple(KeyFigure("cpi.program", Decimal(v), FactUnit.RATIO, None) for v in values)

    row = next(
        r for r in trend_rows(figures(previous), figures(current), ()) if r.fact_id == "cpi.program"
    )
    assert row.change is None
    assert row.unit is (FactUnit.RATIO if previous or current else None)


def test_figures_in_different_units_or_currencies_have_no_change() -> None:
    previous = (KeyFigure("eac.program", Decimal(1), FactUnit.MONEY, "EUR"),)
    current = (KeyFigure("eac.program", Decimal(2), FactUnit.MONEY, "USD"),)
    row = next(r for r in trend_rows(previous, current, ()) if r.fact_id == "eac.program")
    assert row.change is None
    assert (row.previous_unit, row.previous_currency) == (FactUnit.MONEY, "EUR")
    assert (row.unit, row.currency) == (FactUnit.MONEY, "USD")
    assert row.previous is not None
    assert row.previous_unit is not None
    assert format_value(row.previous, row.previous_unit, row.previous_currency).text == "EUR 1.00"
