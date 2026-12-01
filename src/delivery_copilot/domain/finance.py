"""Finance formulas: cost, Planned and Earned Value, EAC, margins, Milestone exposure, burn.

Pure functions on contract records, unrounded: rounding happens once, when a fact is shown
(``domain.facts.resolve_fact``). The formulas follow the answer key generator, which is
the independent check (G-8):

- Actual Cost (AC) = logged hours x the hourly cost rate of the Work Item's ``owner_role``
  effective on the Monday of the logged week.
- Planned Value (PV) to date = the scope's Planned Value for weeks 1..N.
- Earned Value (EV), by the Program's crediting rule: 0/100 = the full Planned Value of every
  Work Item that is Done; 50/50 = half its Planned Value once it has left To Do, the full
  Planned Value when Done.
- EAC = budget x AC / EV (budget over CPI); undefined without EV or AC.
- Income = contract value + approved Change Requests.
- Planned margin = income - budgets - contingency reserve.
- Forecast margin = income - EAC - contingency remaining; Margin vs Plan = forecast - planned.
- Burn vs plan = AC / PV to date; overspent when more than 1 + threshold.
- Local burn: a Work Item's hours logged in weeks 1..N are at least ratio x its Estimate
  (FR-29); undefined without a positive Estimate.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Final

from delivery_contracts.context import Milestone
from delivery_contracts.finance import (
    ApprovedChangeRequest,
    ContingencyDrawdown,
    PlannedValueEntry,
    RateCardEntry,
)
from delivery_contracts.program_config import CreditingRule
from delivery_contracts.work_items import WorkItem, WorkItemStatus
from delivery_copilot.domain.errors import FactComputationError

ZERO: Final = Decimal(0)
ONE: Final = Decimal(1)
HALF: Final = Decimal("0.5")


@dataclass(frozen=True)
class ScopeTotals:
    """Cumulative figures of one scope (the Program or a Workstream) at the end of a week."""

    planned_value: Decimal
    """Planned Value for weeks 1..N."""
    earned_value: Decimal
    actual_cost: Decimal
    budget: Decimal
    """Budget at completion: the Workstream budget, or the sum of budgets for the Program."""


@dataclass(frozen=True)
class MilestoneExposure:
    """Penalty exposure and bonus at risk of one Milestone; None where it has no such term."""

    penalty: Decimal | None
    bonus: Decimal | None


def week_monday(start: date, week: int) -> date:
    """Return the Monday of Program ``week``, counting the start date as week 1's Monday."""
    return start + timedelta(weeks=week - 1)


def cost_rate(rate_card: Iterable[RateCardEntry], role: str, on: date) -> Decimal:
    """Return the hourly cost rate of ``role`` from its latest entry effective by ``on``.

    Raises:
        FactComputationError: If the rate card has no entry for ``role`` effective by ``on``.
    """
    entries = [entry for entry in rate_card if entry.role == role and entry.effective_from <= on]
    if not entries:
        msg = f"the rate card has no cost rate for role {role!r} on {on.isoformat()}"
        raise FactComputationError(msg)
    return max(entries, key=lambda entry: entry.effective_from).hourly_cost_rate


def actual_cost(
    items: Iterable[WorkItem], rate_card: Collection[RateCardEntry], start: date, week: int
) -> Decimal:
    """Return the Actual Cost of ``items`` for weeks 1..``week``.

    Raises:
        FactComputationError: If a Work Item's role has no cost rate for a logged week.
    """
    return sum(
        (
            logged.hours * cost_rate(rate_card, item.owner_role, week_monday(start, logged.week))
            for item in items
            for logged in item.logged_hours
            if logged.week <= week
        ),
        ZERO,
    )


def planned_value_to_date(
    plan: Iterable[PlannedValueEntry], work_item_ids: Collection[str], week: int
) -> Decimal:
    """Return the Planned Value of the given Work Items for weeks 1..``week``."""
    return sum(
        (
            entry.planned_value
            for entry in plan
            if entry.work_item_id in work_item_ids and entry.week <= week
        ),
        ZERO,
    )


def is_done(item: WorkItem) -> bool:
    """Whether the Work Item's latest status is Done."""
    return item.status_history[-1].status is WorkItemStatus.DONE


def has_started(item: WorkItem) -> bool:
    """Whether the Work Item has left To Do: its latest status is anything else."""
    return item.status_history[-1].status is not WorkItemStatus.TO_DO


def credited_share(item: WorkItem, rule: CreditingRule) -> Decimal:
    """Return the share of the Work Item's Planned Value it has earned under ``rule``."""
    if is_done(item):
        return ONE
    if rule == "50/50" and has_started(item):
        return HALF
    return ZERO


def earned_value(
    plan: Iterable[PlannedValueEntry], items: Iterable[WorkItem], *, rule: CreditingRule
) -> Decimal:
    """Return the Earned Value of ``items``: each item's full PV times its credited share."""
    shares = {item.work_item_id: credited_share(item, rule) for item in items}
    return sum(
        (
            entry.planned_value * shares[entry.work_item_id]
            for entry in plan
            if entry.work_item_id in shares
        ),
        ZERO,
    )


def scope_totals(  # noqa: PLR0913  # each input is a distinct record set of the scope
    items: Collection[WorkItem],
    plan: Collection[PlannedValueEntry],
    rate_card: Collection[RateCardEntry],
    *,
    budget: Decimal,
    start: date,
    week: int,
    rule: CreditingRule,
) -> ScopeTotals:
    """Return PV to date, EV, AC and budget of the scope made of ``items``.

    Raises:
        FactComputationError: If a Work Item's role has no cost rate for a logged week.
    """
    ids = {item.work_item_id for item in items}
    return ScopeTotals(
        planned_value=planned_value_to_date(plan, ids, week),
        earned_value=earned_value(plan, items, rule=rule),
        actual_cost=actual_cost(items, rate_card, start, week),
        budget=budget,
    )


def estimate_at_completion(budget: Decimal, cost: Decimal, earned: Decimal) -> Decimal | None:
    """Return EAC = budget x AC / EV, unrounded; None without Earned Value or Actual Cost."""
    if not earned or not cost:
        return None
    return budget * cost / earned


def income(contract_value: Decimal, change_requests: Iterable[ApprovedChangeRequest]) -> Decimal:
    """Return the contract value plus every approved Change Request."""
    return contract_value + sum((change.value for change in change_requests), ZERO)


def planned_margin(total_income: Decimal, budget: Decimal, reserve: Decimal) -> Decimal:
    """Return the planned margin: income - budgets - contingency reserve."""
    return total_income - budget - reserve


def contingency_used(drawdowns: Iterable[ContingencyDrawdown]) -> Decimal:
    """Return the contingency drawn so far: the sum of the drawdowns."""
    return sum((drawdown.amount for drawdown in drawdowns), ZERO)


def forecast_margin(total_income: Decimal, eac: Decimal, contingency_remaining: Decimal) -> Decimal:
    """Return the forecast margin: income - EAC - contingency remaining."""
    return total_income - eac - contingency_remaining


def margin_vs_plan(forecast: Decimal, planned: Decimal) -> Decimal:
    """Return Margin vs Plan: forecast margin - planned margin."""
    return forecast - planned


def milestone_exposure(milestone: Milestone) -> MilestoneExposure:
    """Return a Milestone's exposure: its penalty and bonus if forecast after baseline, else 0."""
    late = milestone.forecast_date > milestone.baseline_date

    def exposed(term: Decimal | None) -> Decimal | None:
        if term is None:
            return None
        return term if late else ZERO

    return MilestoneExposure(penalty=exposed(milestone.penalty), bonus=exposed(milestone.bonus))


def burn_vs_plan(cost: Decimal, planned: Decimal) -> Decimal | None:
    """Return burn vs plan = AC / PV to date, unrounded; None without Planned Value."""
    if not planned:
        return None
    return cost / planned


def is_overspent(burn: Decimal, threshold: Decimal) -> bool:
    """Whether burn is more than ``threshold`` (e.g. 0.15) over plan: burn > 1 + threshold."""
    return burn > ONE + threshold


def logged_hours_to_date(item: WorkItem, week: int) -> Decimal:
    """Return the hours logged on ``item`` in weeks 1..``week``."""
    return sum((logged.hours for logged in item.logged_hours if logged.week <= week), ZERO)


def is_local_burn(logged: Decimal, estimate: Decimal | None, ratio: Decimal) -> bool:
    """Whether ``logged`` hours are at least ``ratio`` x a positive ``estimate`` (FR-29)."""
    if estimate is None or estimate <= ZERO:
        return False
    return logged >= ratio * estimate


def local_burn_work_item_ids(
    items: Iterable[WorkItem], workstream_id: str, *, week: int, ratio: Decimal
) -> tuple[str, ...]:
    """Return the sorted, unique IDs of the Workstream's Work Items at local burn by ``week``."""
    return tuple(
        sorted(
            {
                item.work_item_id
                for item in items
                if item.workstream_id == workstream_id
                and is_local_burn(logged_hours_to_date(item, week), item.estimate_hours, ratio)
            }
        )
    )
