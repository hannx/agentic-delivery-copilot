"""The Fact contract and the per-run Fact Registry (AD-5, G-7, G-8).

A fact is a number computed by code: an ID in the fact namespace, an unrounded ``Decimal``
value, a unit, an audience and where it came from. Renderers show facts; agents cite them.
The audience is never chosen by the code that computes a fact: it comes from one rule keyed
by the fact's namespace (the ID's first segment), so the client-safe check (G-7) is a lookup.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Annotated, Final, Self

from pydantic import AfterValidator, model_validator

from delivery_contracts.base import ContractModel, ExactDecimal, SourceId, UniqueIds
from delivery_contracts.finance import CurrencyCode
from delivery_contracts.signals import FactId
from delivery_contracts.source import DATASET_MODELS


class FactRegistryError(ValueError):
    """A fact cannot join the registry, or a fact ID is not in it: a programming error."""


class FactAudience(StrEnum):
    """Who may see a fact: ``internal`` figures never reach the SteerCo Pack (G-7)."""

    INTERNAL = "internal"
    CLIENT_SAFE = "client_safe"


class FactUnit(StrEnum):
    """What a fact's value measures; it decides how the value is rounded and shown."""

    MONEY = "money"
    RATIO = "ratio"
    PERCENT = "percent"
    HOURS = "hours"
    WEEKS = "weeks"
    COUNT = "count"


_INTERNAL = FactAudience.INTERNAL
_CLIENT_SAFE = FactAudience.CLIENT_SAFE

FACT_NAMESPACES: Final[Mapping[str, FactAudience]] = MappingProxyType(
    {
        # Story 2.4: finance, margin, burn and Milestone terms.
        "contract_value": _CLIENT_SAFE,
        "approved_change_requests": _CLIENT_SAFE,
        "budget": _INTERNAL,
        "planned_value": _INTERNAL,
        "earned_value": _INTERNAL,
        "actual_cost": _INTERNAL,
        "burn_vs_plan": _INTERNAL,
        "eac": _INTERNAL,
        "planned_margin": _INTERNAL,
        "forecast_margin": _INTERNAL,
        "margin_vs_plan": _INTERNAL,
        "contingency_reserve": _INTERNAL,
        "contingency_used": _INTERNAL,
        "contingency_remaining": _INTERNAL,
        "penalty_exposure": _CLIENT_SAFE,
        "bonus_at_risk": _CLIENT_SAFE,
        # Story 2.5: the other EVM and Earned Schedule figures.
        "cost_variance": _INTERNAL,
        "schedule_variance": _INTERNAL,
        "cpi": _INTERNAL,
        "spi": _CLIENT_SAFE,
        "etc": _INTERNAL,
        "earned_schedule": _CLIENT_SAFE,
        "schedule_variance_time": _CLIENT_SAFE,
        "spi_time": _CLIENT_SAFE,
        # Story 2.6: contingency drawdown breakdown.
        "contingency_drawdown": _INTERNAL,
        "contingency_linked": _INTERNAL,
        "contingency_unlinked": _INTERNAL,
        # Story 6.1: Follow-up query tools.
        "uat_blocked_scenarios": _CLIENT_SAFE,
        "sku_count": _CLIENT_SAFE,
        "sku_blocked_scenarios": _CLIENT_SAFE,
        "sku_cumulative_share": _CLIENT_SAFE,
        "pareto_sku_count": _CLIENT_SAFE,
        "pareto_sku_share": _CLIENT_SAFE,
        "pareto_scenario_share": _CLIENT_SAFE,
        "dependency_work_items": _CLIENT_SAFE,
        "dependency_critical_work_items": _CLIENT_SAFE,
        "work_item_logged_hours": _INTERNAL,
        "work_item_estimate_hours": _INTERNAL,
        "workstream_logged_hours": _INTERNAL,
    }
)
"""The audience rule: each fact namespace and its audience (G-7, FR-42).

Money EVM figures, budget, cost, margin and contingency are internal; contract value, approved
Change Requests, penalty, bonus and schedule ratios are client-safe. A story that adds facts
adds its namespace here, one line each; this table also records which namespaces exist.
"""

_FACT_ID: Final = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+$")
_NON_ALNUM: Final = re.compile(r"[^a-z0-9]+")
DIGIT_PREFIX: Final = "id_"
"""Put before a slug that would start with a digit, since every ID segment starts a-z."""


def _slug(part: str) -> str:
    slug = _NON_ALNUM.sub("_", part.lower())
    if not slug.strip("_"):
        msg = f"scope part {part!r} has no letters or digits"
        raise ValueError(msg)
    return f"{DIGIT_PREFIX}{slug}" if not slug[0].isalpha() else slug


def fact_id(namespace: str, *scope: str) -> str:
    """Return the fact ID ``<namespace>.<scope slugs>``, e.g. ``burn_vs_plan.workstream.ws_int``.

    Each scope part is lowercased with every run of other characters replaced by ``_``.

    Raises:
        ValueError: If a scope part is empty or the result is not a valid fact ID.
    """
    identifier = ".".join((namespace, *(_slug(part) for part in scope)))
    if not _FACT_ID.fullmatch(identifier):
        msg = f"{identifier!r} is not a valid fact ID"
        raise ValueError(msg)
    return identifier


def audience_for(identifier: str) -> FactAudience:
    """Return the audience of a fact ID, from its namespace (the first segment).

    Raises:
        ValueError: If the namespace is not in ``FACT_NAMESPACES``.
    """
    namespace = identifier.split(".", 1)[0]
    try:
        return FACT_NAMESPACES[namespace]
    except KeyError:
        msg = f"unknown fact namespace {namespace!r}: add it to FACT_NAMESPACES"
        raise ValueError(msg) from None


def _known_dataset(name: str) -> str:
    if name not in DATASET_MODELS:
        msg = f"unknown dataset {name!r}"
        raise ValueError(msg)
    return name


class SourceReference(ContractModel):
    """Source records a fact was computed from: a dataset and, when they matter, record IDs."""

    dataset: Annotated[str, AfterValidator(_known_dataset)]
    record_ids: UniqueIds = ()
    workstream_id: SourceId | None = None
    """The Workstream the records were narrowed to, if any."""


class Fact(ContractModel):
    """One computed figure: unrounded value, unit, audience (from the rule) and provenance."""

    fact_id: FactId
    value: ExactDecimal
    unit: FactUnit
    audience: FactAudience
    currency: CurrencyCode | None = None
    """The currency of a money fact; other units have none."""
    sources: tuple[SourceReference, ...] = ()
    derived_from: tuple[FactId, ...] = ()
    """Facts this one was computed from."""

    @model_validator(mode="before")
    @classmethod
    def _fill_audience(cls, data: object) -> object:
        """Take the audience from the namespace rule when it is not given."""
        if isinstance(data, Mapping) and "audience" not in data and "fact_id" in data:
            identifier = data["fact_id"]
            if isinstance(identifier, str) and _FACT_ID.fullmatch(identifier):
                return {**data, "audience": audience_for(identifier)}
        return data

    @model_validator(mode="after")
    def _check_rule_provenance_and_currency(self) -> Self:
        """Audience matches the rule; a source or derived-from fact; currency only for money."""
        expected = audience_for(self.fact_id)
        if self.audience is not expected:
            msg = f"audience of {self.fact_id} must be {expected.value} (namespace rule)"
            raise ValueError(msg)
        if not self.sources and not self.derived_from:
            msg = "a fact needs at least one source reference or derived-from fact"
            raise ValueError(msg)
        if (self.unit is FactUnit.MONEY) != (self.currency is not None):
            msg = "a money fact needs a currency and other units take none"
            raise ValueError(msg)
        return self


class FactRegistry:
    """The facts of one run, in registration order; each ID once, in one currency."""

    def __init__(self) -> None:
        """Start an empty registry."""
        self._facts: dict[str, Fact] = {}
        self._currency: str | None = None

    @property
    def currency(self) -> str | None:
        """The currency of the registry's money facts; None while it holds none."""
        return self._currency

    def add(self, fact: Fact) -> None:
        """Register ``fact``.

        Raises:
            FactRegistryError: If its ID is taken, a derived-from fact is not registered,
                or its currency differs from the registry's.
        """
        if fact.fact_id in self._facts:
            msg = f"fact {fact.fact_id} is already registered"
            raise FactRegistryError(msg)
        missing = [name for name in fact.derived_from if name not in self._facts]
        if missing:
            msg = f"fact {fact.fact_id} is derived from unregistered facts: {', '.join(missing)}"
            raise FactRegistryError(msg)
        if fact.currency is not None:
            if self._currency is not None and fact.currency != self._currency:
                msg = f"fact {fact.fact_id} is in {fact.currency}; the run is in {self._currency}"
                raise FactRegistryError(msg)
            self._currency = fact.currency
        self._facts[fact.fact_id] = fact

    def get(self, identifier: str) -> Fact:
        """Return the fact with this ID.

        Raises:
            FactRegistryError: If no such fact is registered.
        """
        try:
            return self._facts[identifier]
        except KeyError:
            msg = f"fact {identifier} is not registered"
            raise FactRegistryError(msg) from None

    def __contains__(self, identifier: object) -> bool:
        """Whether a fact with this ID is registered."""
        return identifier in self._facts

    def __iter__(self) -> Iterator[Fact]:
        """The facts in registration order."""
        return iter(tuple(self._facts.values()))

    def __len__(self) -> int:
        """The number of registered facts."""
        return len(self._facts)
