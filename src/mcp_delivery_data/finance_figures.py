"""Expected finance figures of one week, computed from a snapshot alone, for the answer key.

These are the generator's own formulas, kept apart from ``delivery_copilot.domain`` so the
eval checks the copilot against an independent calculation. All quotients are exact
``Decimal`` divisions rounded once: money to 0.01, ratios and weeks to 0.0001 (half up).

Per scope (the Program, then each Workstream), at the end of week N:

- PV = Planned Value of the scope's Work Items for weeks 1..N.
- EV = full Planned Value of every Work Item whose latest status is Done (0/100 rule).
- AC = logged hours x the hourly cost rate of the Work Item's ``owner_role`` (rate effective
  on that week's Monday); burn hours = the logged hours.
- BAC = the Workstream budget (the Program: the sum of budgets).
- CV = EV - AC; SV = EV - PV; CPI = EV / AC; SPI = EV / PV.
- EAC = BAC x AC / EV, unrounded; ETC = EAC - AC; VAC = BAC - EAC; TCPI = (BAC - EV) / (BAC - AC).
- Earned Schedule (Lipke): C = last week whose cumulative PV <= EV;
  ES = C + (EV - PV_C) / (PV_{C+1} - PV_C), or the last PV week when EV reaches total PV;
  SV(t) = ES - N; SPI(t) = ES / N.

CPI, EAC, ETC and VAC are undefined (``None``) without Earned Value or Actual Cost; SPI
without Planned Value; TCPI once AC >= BAC.

Program level: planned margin = contract value + approved Change Requests - budgets -
reserve; contingency used = the drawdowns so far, remaining = reserve - used; forecast
margin = contract value + approved Change Requests - EAC - contingency remaining; Margin vs
Plan = forecast margin - planned margin. Penalty exposure and bonus at risk sum the penalty
and bonus of every Milestone forecast after its baseline date.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from delivery_contracts.answer_key import ExpectedEvmFigures, ExpectedFinanceFigures
from delivery_contracts.work_items import WorkItem, WorkItemStatus
from mcp_delivery_data.finance import cost_rate
from mcp_delivery_data.snapshots import GeneratedProgram, Snapshot, snapshot

__all__ = [
    "ScopeTotals",
    "cost_rate",
    "earned_schedule",
    "evm_figures",
    "expected_finance",
    "finance_figures",
]

CENT = Decimal("0.01")
RATIO = Decimal("0.0001")
ZERO = Decimal(0)


@dataclass(frozen=True)
class ScopeTotals:
    """Cumulative totals of one scope at the end of a week, before any ratio is taken.

    ``planned_value_by_week`` holds each week's (not cumulative) Planned Value of the scope.
    """

    scope_id: str
    planned_value: Decimal
    earned_value: Decimal
    actual_cost: Decimal
    budget_at_completion: Decimal
    burn_hours: Decimal
    planned_value_by_week: Mapping[int, Decimal]


def _money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def _ratio(value: Decimal) -> Decimal:
    return value.quantize(RATIO, rounding=ROUND_HALF_UP)


def earned_schedule(planned_value_by_week: Mapping[int, Decimal], earned_value: Decimal) -> Decimal:
    """Return the Earned Schedule in weeks, unrounded (Lipke); 0 without Planned Value."""
    last_week = max(planned_value_by_week, default=0)
    cumulative = [ZERO]
    for week in range(1, last_week + 1):
        cumulative.append(cumulative[-1] + planned_value_by_week.get(week, ZERO))
    covered = max(week for week, total in enumerate(cumulative) if total <= earned_value)
    if covered == last_week:
        return Decimal(last_week)
    step = cumulative[covered + 1] - cumulative[covered]
    return covered + (earned_value - cumulative[covered]) / step


def _eac(totals: ScopeTotals) -> Decimal | None:
    """Return the unrounded EAC = BAC x AC / EV; ``None`` without Earned Value or Actual Cost."""
    ev, ac = totals.earned_value, totals.actual_cost
    return totals.budget_at_completion * ac / ev if ev and ac else None


def evm_figures(totals: ScopeTotals, week: int) -> ExpectedEvmFigures:
    """Return the EVM and Earned Schedule figures of one scope at the end of ``week``."""
    pv, ev, ac = totals.planned_value, totals.earned_value, totals.actual_cost
    bac = totals.budget_at_completion
    eac = _eac(totals)
    es = earned_schedule(totals.planned_value_by_week, ev)
    return ExpectedEvmFigures(
        scope_id=totals.scope_id,
        planned_value=_money(pv),
        earned_value=_money(ev),
        actual_cost=_money(ac),
        budget_at_completion=_money(bac),
        burn_hours=totals.burn_hours,
        cost_variance=_money(ev - ac),
        schedule_variance=_money(ev - pv),
        cpi=_ratio(ev / ac) if ev and ac else None,
        spi=_ratio(ev / pv) if pv else None,
        eac=None if eac is None else _money(eac),
        etc=None if eac is None else _money(eac - ac),
        vac=None if eac is None else _money(bac - eac),
        tcpi=_ratio((bac - ev) / (bac - ac)) if ac < bac else None,
        earned_schedule=_ratio(es),
        schedule_variance_time=_ratio(es - week),
        spi_time=_ratio(es / week),
    )


def _is_done(item: WorkItem) -> bool:
    return item.status_history[-1].status is WorkItemStatus.DONE


def _scope_totals(view: Snapshot, scope_id: str, items: Iterable[WorkItem]) -> ScopeTotals:
    """Add up PV, EV, AC and hours of the given Work Items at the end of the snapshot week."""
    items = tuple(items)
    ids = {item.work_item_id for item in items}
    done = {item.work_item_id for item in items if _is_done(item)}
    by_week: dict[int, Decimal] = defaultdict(Decimal)
    earned = ZERO
    for entry in view.finance.planned_value:
        if entry.work_item_id in ids:
            by_week[entry.week] += entry.planned_value
            if entry.work_item_id in done:
                earned += entry.planned_value
    start = view.program.start_date
    cost = hours = ZERO
    for item in items:
        for logged in item.logged_hours:
            monday: date = start + timedelta(weeks=logged.week - 1)
            cost += logged.hours * cost_rate(view.finance.rate_card, item.owner_role, monday)
            hours += logged.hours
    budgets = {b.workstream_id: b.budget for b in view.finance.workstream_budgets}
    bac = sum(budgets.values(), ZERO) if scope_id == view.program.program_id else budgets[scope_id]
    return ScopeTotals(
        scope_id=scope_id,
        planned_value=sum((pv for week, pv in by_week.items() if week <= view.week), ZERO),
        earned_value=earned,
        actual_cost=cost,
        budget_at_completion=bac,
        burn_hours=hours,
        planned_value_by_week=dict(by_week),
    )


def finance_figures(view: Snapshot) -> ExpectedFinanceFigures:
    """Return the expected finance figures of the snapshot's week, from the snapshot alone."""
    finance = view.finance
    scopes = [_scope_totals(view, view.program.program_id, view.work_items)]
    scopes += [
        _scope_totals(
            view,
            ws.workstream_id,
            (item for item in view.work_items if item.workstream_id == ws.workstream_id),
        )
        for ws in view.workstreams
    ]
    evm = tuple(evm_figures(totals, view.week) for totals in scopes)
    income = finance.contract.contract_value + sum(
        (cr.value for cr in finance.change_requests), ZERO
    )
    reserve = finance.contingency_reserve.amount
    used = sum((d.amount for d in finance.contingency_drawdowns), ZERO)
    planned = income - scopes[0].budget_at_completion - reserve
    eac = _eac(scopes[0])
    forecast = None if eac is None else _money(income - eac - (reserve - used))
    late = [m for m in view.milestones if m.forecast_date > m.baseline_date]
    return ExpectedFinanceFigures(
        week=view.week,
        planned_margin=_money(planned),
        forecast_margin=forecast,
        margin_vs_plan=None if forecast is None else _money(forecast - planned),
        contingency_used=_money(used),
        contingency_remaining=_money(reserve - used),
        penalty_exposure=_money(sum((m.penalty or ZERO for m in late), ZERO)),
        bonus_at_risk=_money(sum((m.bonus or ZERO for m in late), ZERO)),
        evm=evm,
    )


def expected_finance(program: GeneratedProgram, week: int) -> ExpectedFinanceFigures:
    """Return the expected finance figures of a generated Program at the end of ``week``."""
    return finance_figures(snapshot(program, week))
