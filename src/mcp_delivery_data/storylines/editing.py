"""Editing helpers shared by the storylines: a working set of Work Item plans.

A :class:`PlanBook` holds the Work Item plans while storylines change them. Hours given to a
planted Work Item are taken from the same person's other Work Items in the same week, so each
person's weekly hours still equal their staffed capacity; only planted overtime is added on
top. New Work Items get temporary IDs; :meth:`PlanBook.finish` renumbers every Workstream in
creation order, so IDs stay three digits and follow creation order.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import replace
from decimal import ROUND_CEILING, ROUND_DOWN, Decimal

from delivery_contracts.work_items import WeeklyHours, WorkItemType
from mcp_delivery_data.structure import WORKSTREAMS
from mcp_delivery_data.work_items import ID_LAST_NUMBER, TENTH, WorkItemPlan

NEW_PREFIX = "NEW-"
"""Prefix of the temporary ID of a planted Work Item, replaced when the book is finished."""


class StorylinePlantingError(ValueError):
    """A storyline or defect cannot be planted: no candidate, or no hours to move."""


def choose[T](rng: random.Random, candidates: Sequence[T], what: str) -> T:
    """Draw one candidate, or raise naming what was being planted.

    Raises:
        StorylinePlantingError: If there is no candidate.
    """
    if not candidates:
        msg = f"cannot plant {what}: no candidate"
        raise StorylinePlantingError(msg)
    return rng.choice(candidates)


def estimate_from(moved: Decimal, what: str) -> Decimal:
    """Return the Estimate of a planted Work Item from the hours moved onto it.

    Raises:
        StorylinePlantingError: If no hours were moved.
    """
    if moved <= 0:
        msg = f"cannot plant {what}: no hours could be moved onto it"
        raise StorylinePlantingError(msg)
    return whole_hours_up(moved)


def tenths(hours: Decimal) -> Decimal:
    """Round hours down to tenths of an hour, the unit hours are logged in."""
    return hours.quantize(TENTH, rounding=ROUND_DOWN)


def whole_hours_up(hours: Decimal) -> Decimal:
    """Round hours up to whole hours, as an Estimate."""
    return hours.quantize(Decimal(1), rounding=ROUND_CEILING)


def logged_total(plan: WorkItemPlan) -> Decimal:
    """Return all hours logged on the Work Item."""
    return sum((entry.hours for entry in plan.logged_hours), Decimal(0))


def normalised_title(title: str) -> str:
    """Fold case and whitespace, so near-identical titles compare equal."""
    return " ".join(title.casefold().split())


class PlanBook:
    """A mutable working set of Work Item plans, keyed by ID, in their original order."""

    def __init__(self, plans: Iterable[WorkItemPlan]) -> None:
        """Start from the plans as planned by :func:`plan_work_items`."""
        self._plans: dict[str, WorkItemPlan] = {plan.work_item_id: plan for plan in plans}
        self._base_ids = frozenset(self._plans)
        self._touched: set[str] = set()
        self._new_count = 0

    def __getitem__(self, work_item_id: str) -> WorkItemPlan:
        """Return the plan with this ID."""
        return self._plans[work_item_id]

    def __iter__(self) -> Iterator[WorkItemPlan]:
        """Iterate over the plans in their original order."""
        return iter(tuple(self._plans.values()))

    @property
    def touched_ids(self) -> frozenset[str]:
        """Original IDs of the planned Work Items a storyline changed or removed."""
        return frozenset(self._touched)

    def put(self, plan: WorkItemPlan) -> None:
        """Replace a plan (same ID), recording that it was changed."""
        if plan.work_item_id not in self._plans:
            msg = f"unknown Work Item {plan.work_item_id}"
            raise KeyError(msg)
        self._plans[plan.work_item_id] = plan
        if plan.work_item_id in self._base_ids:
            self._touched.add(plan.work_item_id)

    def add(self, plan: WorkItemPlan) -> str:
        """Add a planted Work Item under a temporary ID and return that ID."""
        self._new_count += 1
        work_item_id = f"{NEW_PREFIX}{self._new_count:03d}"
        self._plans[work_item_id] = replace(plan, work_item_id=work_item_id)
        return work_item_id

    def remove(self, work_item_id: str) -> None:
        """Remove a Work Item (merged into another one)."""
        del self._plans[work_item_id]
        self._touched.add(work_item_id)

    def titles(self, workstream_id: str) -> set[str]:
        """Return the normalised titles used in a Workstream."""
        return {normalised_title(p.title) for p in self if p.workstream_id == workstream_id}

    def unique_title(self, workstream_id: str, title: str) -> str:
        """Return ``title``, or it with `` (part N)`` added, so it is unique in the Workstream."""
        used = self.titles(workstream_id)
        candidate, part = title, 1
        while normalised_title(candidate) in used:
            part += 1
            candidate = f"{title} (part {part})"
        return candidate

    def active(self, week: int, *, owner_id: str | None = None) -> list[WorkItemPlan]:
        """Return the Work Items in progress in ``week``, optionally of one owner."""
        return [
            p
            for p in self
            if p.start_week <= week <= p.actual_end_week
            and (owner_id is None or p.owner_id == owner_id)
        ]

    def hours_of(self, person_id: str, week: int) -> Decimal:
        """Return the hours a person logged in a week, on any Work Item."""
        return sum(
            (
                entry.hours
                for plan in self
                for entry in plan.logged_hours
                if entry.person_id == person_id and entry.week == week
            ),
            Decimal(0),
        )

    def give(self, work_item_id: str, person_id: str, week: int, hours: Decimal) -> None:
        """Add hours to a Work Item, merged into the person's entry for that week."""
        if hours <= 0:
            return
        plan = self._plans[work_item_id]
        entries = list(plan.logged_hours)
        for index, entry in enumerate(entries):
            if entry.week == week and entry.person_id == person_id:
                entries[index] = entry.model_copy(update={"hours": entry.hours + hours})
                break
        else:
            entries.append(WeeklyHours(week=week, person_id=person_id, hours=hours))
        entries.sort(key=lambda entry: (entry.week, entry.person_id))
        self.put(replace(plan, logged_hours=tuple(entries)))

    def movable(self, person_id: str, week: int, *, keep: Iterable[str] = ()) -> Decimal:
        """Return the hours of a person's week that :meth:`take` could move."""
        kept = set(keep)
        return sum(
            (
                entry.hours
                for plan in self
                if plan.work_item_id not in kept
                for entry in plan.logged_hours
                if entry.person_id == person_id and entry.week == week
            ),
            Decimal(0),
        )

    def take(
        self, person_id: str, week: int, hours: Decimal, *, keep: Iterable[str] = ()
    ) -> Decimal:
        """Take up to ``hours`` of a person's week from their Work Items, largest entry first.

        Work Items in ``keep`` are left alone. Emptied entries are removed. Returns the hours
        actually taken (in tenths).
        """
        wanted = tenths(hours)
        kept = set(keep)
        sources = sorted(
            (
                (entry.hours, plan.work_item_id)
                for plan in self
                if plan.work_item_id not in kept
                for entry in plan.logged_hours
                if entry.person_id == person_id and entry.week == week
            ),
            key=lambda pair: (-pair[0], pair[1]),
        )
        taken = Decimal(0)
        for available, work_item_id in sources:
            if taken >= wanted:
                break
            amount = min(available, wanted - taken)
            self._reduce(work_item_id, person_id, week, amount)
            taken += amount
        return taken

    def move(
        self,
        person_id: str,
        week: int,
        hours: Decimal,
        to_id: str,
        *,
        keep: Iterable[str] = (),
    ) -> Decimal:
        """Move up to ``hours`` of a person's week onto ``to_id``; return the hours moved."""
        moved = self.take(person_id, week, hours, keep=(*keep, to_id))
        self.give(to_id, person_id, week, moved)
        return moved

    def _reduce(self, work_item_id: str, person_id: str, week: int, hours: Decimal) -> None:
        plan = self._plans[work_item_id]
        entries: list[WeeklyHours] = []
        for entry in plan.logged_hours:
            if entry.week == week and entry.person_id == person_id:
                left = entry.hours - hours
                if left > 0:
                    entries.append(entry.model_copy(update={"hours": left}))
            else:
                entries.append(entry)
        self.put(replace(plan, logged_hours=tuple(entries)))

    def finish(self) -> tuple[tuple[WorkItemPlan, ...], dict[str, str]]:
        """Renumber every Workstream in creation order; return the plans and the ID map.

        Each Workstream keeps its lowest original number as the first ID (moved down if the
        added Work Items would pass 999). Original Work Items keep their relative order; a
        planted Work Item comes after original ones created at the same moment.

        Raises:
            StorylinePlantingError: If a Workstream has only planted Work Items.
        """
        id_map: dict[str, str] = {}
        numbered: list[WorkItemPlan] = []
        for spec in WORKSTREAMS:
            items = [p for p in self if p.workstream_id == spec.workstream_id]
            if not items:
                continue
            base_numbers = [_number_of(p.work_item_id) for p in items if _is_base(p)]
            if not base_numbers:
                msg = f"cannot renumber {spec.workstream_id}: it has no planned Work Items"
                raise StorylinePlantingError(msg)
            offset = min(*base_numbers, ID_LAST_NUMBER - len(items) + 1)
            ordered = sorted(items, key=_creation_key)
            for n, plan in enumerate(ordered):
                new_id = f"{spec.prefix}-{offset + n}"
                id_map[plan.work_item_id] = new_id
                numbered.append(replace(plan, work_item_id=new_id))
        return tuple(numbered), id_map


def _is_base(plan: WorkItemPlan) -> bool:
    return not plan.work_item_id.startswith(NEW_PREFIX)


def _number_of(work_item_id: str) -> int:
    return int(work_item_id.rsplit("-", 1)[1])


def _creation_key(plan: WorkItemPlan) -> tuple[object, ...]:
    return (plan.created_at, not _is_base(plan), _number_of(plan.work_item_id))


def is_bug(plan: WorkItemPlan) -> bool:
    """Say whether the Work Item is a Bug."""
    return plan.type is WorkItemType.BUG
