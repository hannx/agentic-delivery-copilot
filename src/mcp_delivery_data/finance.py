"""Finance plan: contract, rate card, Planned Value, budgets, contingency and Milestone terms.

All randomness comes from the injected random source, drawn after the Work Item plans, so
adding finance leaves the structure, staffing and Work Items of a seed unchanged. Money is
``Decimal`` and is rounded once, to cents, where a figure is first produced.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal

from pydantic import BaseModel

from delivery_contracts.answer_key import DataDefectType, ExpectedDataDefect
from delivery_contracts.finance import (
    ApprovedChangeRequest,
    ContingencyDrawdown,
    ContingencyReserve,
    Contract,
    MilestonePayment,
    PlannedValueEntry,
    RateCardEntry,
    WorkstreamBudget,
)
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.milestones import MilestonePlan
from mcp_delivery_data.structure import (
    CLIENT_ROLES,
    HOURS_PER_WEEK,
    PROGRAM_WEEKS,
    WORKSTREAMS,
    ProgramStructure,
    capacity_hours,
)
from mcp_delivery_data.work_items import WorkItemPlan, is_known

CENT = Decimal("0.01")
PERCENT = Decimal(100)
THOUSAND = Decimal(1000)
CURRENCY = "EUR"
CONTRACT_ID = "CTR-001"
SIGNED_DAYS_BEFORE_START = 42
"""The contract is signed six weeks before the Program starts."""

ROLE_COST_RATES: dict[str, tuple[int, int]] = {
    "Workstream Lead": (95, 110),
    "Test Lead": (85, 100),
    "Functional Consultant": (80, 95),
    "Business Analyst": (65, 80),
    "ERP Developer": (70, 85),
    "Data Analyst": (60, 75),
    "Integration Architect": (100, 120),
    "Integration Developer": (70, 85),
    "Data Migration Specialist": (75, 90),
    "Platform Engineer": (75, 90),
    "Test Analyst": (55, 70),
    "Test Automation Engineer": (65, 80),
}
"""Range of whole-euro hourly cost rates per partner role; client roles cost nothing."""
BILL_MARKUP = Decimal("1.6")
"""Hourly bill rate = cost rate x this markup (informational on a fixed-price contract)."""

MARGIN_PERCENT_RANGE = (15, 25)
RESERVE_PERCENT_RANGE = (8, 12)
"""Contingency reserve as a percentage of the summed Workstream budgets."""
PAYMENT_PERCENTS = (10, 20, 20, 20)
"""Share of the contract value paid on each Milestone but the last, which takes the rest."""
PENALTY_PERCENTS = (5, 10)
"""Penalty of a Milestone as a percentage of its payment."""
BONUS_PERCENTS = (5, 10)
"""Bonus on the last Milestone as a percentage of its payment."""

CHANGE_REQUEST_COUNT = (1, 2)
CHANGE_REQUEST_THOUSANDS = (8, 24)
CHANGE_REQUEST_TEN_HOURS = (4, 12)
CHANGE_REQUEST_DAYS_AFTER_SIGNING = (7, 35)
CHANGE_REQUEST_TITLES = (
    "Additional intercompany reconciliation report",
    "Extra warehouse label layout",
    "Second bank statement format",
    "Extended supplier onboarding workflow",
)

UNLINKED_DRAWDOWN_WEEKS = (3, 9)
UNLINKED_DRAWDOWN_HUNDREDS = (10, 40)
UNLINKED_DRAWDOWN_REASON = "Additional effort approved by the Program Manager"

FINANCE_FILES = (
    "contract",
    "rate_card",
    "workstream_budgets",
    "planned_value",
    "contingency_reserve",
    "contingency_drawdowns",
    "milestone_payments",
    "change_requests",
)
"""Finance file names (without ``.json``) written into every week folder."""


def cost_rate(rate_card: Iterable[RateCardEntry], role: str, on: date) -> Decimal:
    """Return the hourly cost rate of ``role`` from its latest entry effective on or before ``on``.

    Raises:
        KeyError: If the rate card has no entry for ``role`` effective by ``on``.
    """
    entries = [e for e in rate_card if e.role == role and e.effective_from <= on]
    if not entries:
        msg = f"no rate card entry for role {role!r} effective on {on.isoformat()}"
        raise KeyError(msg)
    return max(entries, key=lambda entry: entry.effective_from).hourly_cost_rate


@dataclass(frozen=True)
class FinanceSnapshot:
    """The finance records as known at the end of one week; field names are the file names."""

    contract: Contract
    rate_card: tuple[RateCardEntry, ...]
    workstream_budgets: tuple[WorkstreamBudget, ...]
    planned_value: tuple[PlannedValueEntry, ...]
    contingency_reserve: ContingencyReserve
    contingency_drawdowns: tuple[ContingencyDrawdown, ...]
    milestone_payments: tuple[MilestonePayment, ...]
    change_requests: tuple[ApprovedChangeRequest, ...]

    def files(self) -> dict[str, BaseModel | tuple[BaseModel, ...]]:
        """Return each finance file's content by file name, in :data:`FINANCE_FILES` order."""
        return {name: getattr(self, name) for name in FINANCE_FILES}


@dataclass(frozen=True)
class FinancePlan:
    """All finance of a Program; :func:`render_finance` cuts it down to one week."""

    contract: Contract
    rate_card: tuple[RateCardEntry, ...]
    workstream_budgets: tuple[WorkstreamBudget, ...]
    planned_value: tuple[PlannedValueEntry, ...]
    contingency_reserve: ContingencyReserve
    contingency_drawdowns: tuple[ContingencyDrawdown, ...]
    milestone_payments: tuple[MilestonePayment, ...]
    change_requests: tuple[ApprovedChangeRequest, ...]
    milestone_plans: tuple[MilestonePlan, ...]
    unlinked_drawdown_id: str


def plan_finance(  # noqa: PLR0913 - the planted overruns and the rate card are optional hooks
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    work_item_plans: Sequence[WorkItemPlan],
    milestone_plans: Sequence[MilestonePlan],
    rng: random.Random,
    *,
    rate_card: tuple[RateCardEntry, ...] | None = None,
    overrun_ids: frozenset[str] = frozenset(),
) -> FinancePlan:
    """Plan the contract, rates, Planned Value, budgets, contingency and Milestone terms.

    Planned margin = contract value + approved Change Requests - budgets - contingency reserve.
    The rate card is the first finance draw; a caller that needs it earlier (to size planted
    overtime) draws it with :func:`draw_rate_card` and passes it in, which gives the same
    result. ``overrun_ids`` are planted overruns: they get linked drawdowns first.
    """
    if rate_card is None:
        rate_card = draw_rate_card(rng, calendar.start)
    planned_value = planned_value_of(structure, calendar, work_item_plans, rate_card)
    budgets = _budgets(work_item_plans, planned_value)
    cost = sum((budget.budget for budget in budgets), Decimal(0))
    signed_on = calendar.start - timedelta(days=SIGNED_DAYS_BEFORE_START)
    change_requests = _change_requests(rng, signed_on)
    crs = sum((cr.value for cr in change_requests), Decimal(0))
    margin = Decimal(rng.randint(*MARGIN_PERCENT_RANGE)) / PERCENT
    reserve = _round_up(cost * rng.randint(*RESERVE_PERCENT_RANGE) / PERCENT, Decimal(100))
    contract_value = _round_up((cost + reserve - crs) / (1 - margin), THOUSAND)
    contract = Contract(
        contract_id=CONTRACT_ID,
        program_id=structure.program.program_id,
        contract_value=contract_value,
        currency=CURRENCY,
        planned_margin=contract_value + crs - cost - reserve,
        signed_on=signed_on,
    )
    payments = _payments(contract_value, milestone_plans)
    terms = _milestone_terms(rng, milestone_plans, payments)
    drawdowns, unlinked_id = _drawdowns(
        rng, calendar, work_item_plans, rate_card, reserve, overrun_ids=overrun_ids
    )
    return FinancePlan(
        contract=contract,
        rate_card=rate_card,
        workstream_budgets=budgets,
        planned_value=planned_value,
        contingency_reserve=ContingencyReserve(
            program_id=structure.program.program_id, amount=reserve
        ),
        contingency_drawdowns=drawdowns,
        milestone_payments=payments,
        change_requests=change_requests,
        milestone_plans=terms,
        unlinked_drawdown_id=unlinked_id,
    )


def render_finance(
    plan: FinancePlan, week: int, work_item_plans: Iterable[WorkItemPlan]
) -> FinanceSnapshot:
    """Return the finance as known at the end of ``week``.

    Contract, rates, budgets, reserve, payments and Change Requests are static; Planned Value
    is given only for Work Items known in ``week``, and drawdowns only up to ``week``.
    """
    known = {p.work_item_id for p in work_item_plans if is_known(p, week)}
    return FinanceSnapshot(
        contract=plan.contract,
        rate_card=plan.rate_card,
        workstream_budgets=plan.workstream_budgets,
        planned_value=tuple(e for e in plan.planned_value if e.work_item_id in known),
        contingency_reserve=plan.contingency_reserve,
        contingency_drawdowns=tuple(d for d in plan.contingency_drawdowns if d.week <= week),
        milestone_payments=plan.milestone_payments,
        change_requests=plan.change_requests,
    )


def unlinked_drawdown_defect(plan: FinancePlan) -> ExpectedDataDefect:
    """Return the seeded unlinked drawdown as the data defect the code checks should flag."""
    drawdown = next(
        d for d in plan.contingency_drawdowns if d.drawdown_id == plan.unlinked_drawdown_id
    )
    return ExpectedDataDefect(
        defect_type=DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN,
        drawdown_ids=(drawdown.drawdown_id,),
        detection_week=drawdown.week,
    )


def planned_value_entries(
    plan: WorkItemPlan, rate: Decimal, planned_capacity: Callable[[int], Decimal]
) -> tuple[PlannedValueEntry, ...]:
    """Spread Estimate x rate over the baseline weeks in proportion to planned capacity.

    The cumulative amount to each week is rounded to cents and each week gets the
    difference, so no week is negative; the last week takes the rounding rest. With no
    planned capacity at all, the whole amount goes to the last week. A Work Item without an
    Estimate has no Planned Value.
    """
    if plan.estimate_hours is None:
        return ()
    total = (plan.estimate_hours * rate).quantize(CENT, rounding=ROUND_HALF_UP)
    weeks = range(plan.start_week, plan.baseline_end_week + 1)
    weights = [planned_capacity(week) for week in weeks]
    weight_sum = sum(weights, Decimal(0))
    amounts: list[Decimal] = []
    cumulative_weight = Decimal(0)
    planned_so_far = Decimal(0)
    for weight in weights[:-1]:
        cumulative_weight += weight
        cumulative = total * cumulative_weight / weight_sum if weight_sum else Decimal(0)
        cumulative = cumulative.quantize(CENT, rounding=ROUND_HALF_UP)
        amounts.append(cumulative - planned_so_far)
        planned_so_far = cumulative
    amounts.append(total - planned_so_far)
    return tuple(
        PlannedValueEntry(work_item_id=plan.work_item_id, week=week, planned_value=amount)
        for week, amount in zip(weeks, amounts, strict=True)
    )


def _round_up(amount: Decimal, step: Decimal) -> Decimal:
    """Round ``amount`` up to a whole multiple of ``step``, as money."""
    return ((amount / step).quantize(Decimal(1), rounding=ROUND_CEILING) * step).quantize(CENT)


def draw_rate_card(rng: random.Random, effective_from: date) -> tuple[RateCardEntry, ...]:
    """Draw one cost rate per role; client roles are client-provided and cost nothing."""
    roles = sorted({role for spec in WORKSTREAMS for role in spec.roles})
    entries: list[RateCardEntry] = []
    for role in roles:
        cost = Decimal(0) if role in CLIENT_ROLES else Decimal(rng.randint(*ROLE_COST_RATES[role]))
        entries.append(
            RateCardEntry(
                role=role,
                hourly_bill_rate=(cost * BILL_MARKUP).quantize(CENT),
                hourly_cost_rate=cost.quantize(CENT),
                effective_from=effective_from,
            )
        )
    return tuple(entries)


def planned_value_of(
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    plans: Iterable[WorkItemPlan],
    rate_card: tuple[RateCardEntry, ...],
) -> tuple[PlannedValueEntry, ...]:
    """Planned Value of every Work Item and baseline week, sorted by Work Item and week."""
    staffing = {(r.week, r.person_id): r for r in structure.staffing}

    def capacity_of(person_id: str) -> Callable[[int], Decimal]:
        def planned(week: int) -> Decimal:
            if week <= PROGRAM_WEEKS:
                return capacity_hours(staffing[week, person_id])
            return HOURS_PER_WEEK * staffing[PROGRAM_WEEKS, person_id].allocation

        return planned

    entries = [
        entry
        for plan in plans
        for entry in planned_value_entries(
            plan,
            cost_rate(rate_card, plan.owner_role, calendar.week_start(plan.start_week)),
            capacity_of(plan.owner_id),
        )
    ]
    return tuple(sorted(entries, key=lambda entry: (entry.work_item_id, entry.week)))


def _budgets(
    plans: Iterable[WorkItemPlan], planned_value: Iterable[PlannedValueEntry]
) -> tuple[WorkstreamBudget, ...]:
    """Budget of each Workstream: the sum of its Work Items' Planned Value and Estimates."""
    plans = tuple(plans)
    workstream_of = {plan.work_item_id: plan.workstream_id for plan in plans}
    money = dict.fromkeys(workstream_of.values(), Decimal(0))
    hours = dict.fromkeys(workstream_of.values(), Decimal(0))
    for entry in planned_value:
        money[workstream_of[entry.work_item_id]] += entry.planned_value
    for plan in plans:
        hours[plan.workstream_id] += plan.estimate_hours or Decimal(0)
    return tuple(
        WorkstreamBudget(workstream_id=ws, budget=money[ws], budget_hours=hours[ws])
        for ws in sorted(money)
    )


def _change_requests(rng: random.Random, signed_on: date) -> tuple[ApprovedChangeRequest, ...]:
    """Draw the Change Requests approved after signing and before the Program starts."""
    count = rng.randint(*CHANGE_REQUEST_COUNT)
    titles = rng.sample(CHANGE_REQUEST_TITLES, count)
    days = sorted(rng.randint(*CHANGE_REQUEST_DAYS_AFTER_SIGNING) for _ in range(count))
    return tuple(
        ApprovedChangeRequest(
            change_request_id=f"CR-{number:03d}",
            title=title,
            approved_on=signed_on + timedelta(days=day),
            value=Decimal(rng.randint(*CHANGE_REQUEST_THOUSANDS) * 1000).quantize(CENT),
            added_hours=Decimal(rng.randint(*CHANGE_REQUEST_TEN_HOURS) * 10),
        )
        for number, (title, day) in enumerate(zip(titles, days, strict=True), start=1)
    )


def _payments(
    contract_value: Decimal, milestones: Sequence[MilestonePlan]
) -> tuple[MilestonePayment, ...]:
    """Split the contract value over the Milestones; the last payment takes the rest."""
    amounts = [(contract_value * p / PERCENT).quantize(CENT) for p in PAYMENT_PERCENTS]
    amounts.append(contract_value - sum(amounts, Decimal(0)))
    return tuple(
        MilestonePayment(milestone_id=m.milestone_id, amount=amount, due_date=m.baseline_date)
        for m, amount in zip(milestones, amounts, strict=True)
    )


def _milestone_terms(
    rng: random.Random,
    milestones: Sequence[MilestonePlan],
    payments: Sequence[MilestonePayment],
) -> tuple[MilestonePlan, ...]:
    """Give every Milestone a penalty, and the last one a bonus, as a share of its payment."""
    terms: list[MilestonePlan] = []
    for index, (milestone, payment) in enumerate(zip(milestones, payments, strict=True)):
        penalty = (payment.amount * rng.choice(PENALTY_PERCENTS) / PERCENT).quantize(CENT)
        bonus = None
        if index == len(milestones) - 1:
            bonus = (payment.amount * rng.choice(BONUS_PERCENTS) / PERCENT).quantize(CENT)
        terms.append(replace(milestone, penalty=penalty, bonus=bonus))
    return tuple(terms)


def _drawdowns(  # noqa: PLR0913 - the planted overruns are a separate, keyword-only input
    rng: random.Random,
    calendar: ProgramCalendar,
    plans: Iterable[WorkItemPlan],
    rate_card: tuple[RateCardEntry, ...],
    reserve: Decimal,
    *,
    overrun_ids: frozenset[str],
) -> tuple[tuple[ContingencyDrawdown, ...], str]:
    """Draw contingency for real overruns, plus one seeded unlinked drawdown.

    A linked drawdown covers a Work Item finished in the Program whose hours exceed its
    Estimate, when it slipped or is a planted overrun: extra hours x rate, drawn in its finish
    week. Planted overruns come first, then the others in finish order; each is covered if it
    still fits in the reserve left after the unlinked drawdown. Work Items without an Estimate
    are skipped.
    """
    unlinked_week = rng.randint(*UNLINKED_DRAWDOWN_WEEKS)
    unlinked_amount = Decimal(rng.randint(*UNLINKED_DRAWDOWN_HUNDREDS) * 100).quantize(CENT)
    drafts: list[tuple[int, str, Decimal, str | None]] = [
        (unlinked_week, "", unlinked_amount, None)
    ]
    room = reserve - unlinked_amount
    ordered = sorted(
        plans, key=lambda p: (p.work_item_id not in overrun_ids, p.actual_end_week, p.work_item_id)
    )
    for plan in ordered:
        logged = sum((entry.hours for entry in plan.logged_hours), Decimal(0))
        finished = plan.actual_end_week <= PROGRAM_WEEKS
        late = plan.baseline_end_week < plan.actual_end_week
        if (
            plan.estimate_hours is None
            or not finished
            or not (late or plan.work_item_id in overrun_ids)
            or logged <= plan.estimate_hours
        ):
            continue
        rate = cost_rate(rate_card, plan.owner_role, calendar.week_start(plan.actual_end_week))
        amount = ((logged - plan.estimate_hours) * rate).quantize(CENT)
        if 0 < amount <= room:
            drafts.append((plan.actual_end_week, plan.work_item_id, amount, plan.work_item_id))
            room -= amount
    drawdowns: list[ContingencyDrawdown] = []
    unlinked_id = ""
    for number, (week, _key, amount, work_item_id) in enumerate(sorted(drafts), start=1):
        drawdown_id = f"CD-{number:03d}"
        if work_item_id is None:
            unlinked_id = drawdown_id
        reason = (
            UNLINKED_DRAWDOWN_REASON
            if work_item_id is None
            else f"Overrun on {work_item_id} beyond its Estimate"
        )
        drawdowns.append(
            ContingencyDrawdown(
                drawdown_id=drawdown_id,
                week=week,
                amount=amount,
                reason=reason,
                work_item_id=work_item_id,
            )
        )
    return tuple(drawdowns), unlinked_id
