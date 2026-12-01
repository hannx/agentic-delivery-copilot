"""The Fact contract and the per-run Fact Registry (AD-5, G-7, G-8)."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from delivery_contracts.facts import (
    FACT_NAMESPACES,
    Fact,
    FactAudience,
    FactRegistry,
    FactRegistryError,
    FactUnit,
    SourceReference,
    audience_for,
    fact_id,
)

BUDGET_SOURCE = SourceReference(dataset="workstream_budgets", record_ids=("WS-INT",))


def _money(identifier: str, value: str = "10.005", **extra: object) -> Fact:
    fields: dict[str, object] = {
        "fact_id": identifier,
        "value": Decimal(value),
        "unit": FactUnit.MONEY,
        "currency": "EUR",
        "sources": (BUDGET_SOURCE,),
    }
    fields.update(extra)
    return Fact.model_validate(fields)


# --- fact IDs ---


def test_fact_id_slugs_each_scope_part() -> None:
    assert fact_id("margin_vs_plan", "program") == "margin_vs_plan.program"
    assert fact_id("burn_vs_plan", "workstream", "WS-INT") == "burn_vs_plan.workstream.ws_int"
    assert fact_id("penalty_exposure", "milestone", "MS-05") == "penalty_exposure.milestone.ms_05"


def test_fact_id_prefixes_a_slug_that_starts_with_a_digit() -> None:
    assert fact_id("budget", "workstream", "7-UP") == "budget.workstream.id_7_up"


@pytest.mark.parametrize(("namespace", "scope"), [("Budget", ("program",)), ("budget", ())])
def test_fact_id_refuses_a_bad_namespace_or_no_scope(namespace: str, scope: tuple[str]) -> None:
    with pytest.raises(ValueError, match="fact ID"):
        fact_id(namespace, *scope)


def test_fact_id_refuses_an_empty_scope_part() -> None:
    with pytest.raises(ValueError, match="scope"):
        fact_id("budget", "")


# --- audience rule (G-7) ---


@pytest.mark.parametrize(
    "namespace",
    [
        "margin_vs_plan",
        "planned_margin",
        "forecast_margin",
        "actual_cost",
        "planned_value",
        "earned_value",
        "budget",
        "eac",
        "burn_vs_plan",
        "contingency_reserve",
        "contingency_used",
        "contingency_remaining",
        "cost_variance",
        "cpi",
        "etc",
    ],
)
def test_internal_financials_are_internal(namespace: str) -> None:
    assert FACT_NAMESPACES[namespace] is FactAudience.INTERNAL


@pytest.mark.parametrize(
    "namespace",
    [
        "contract_value",
        "approved_change_requests",
        "penalty_exposure",
        "bonus_at_risk",
        "spi",
        "spi_time",
    ],
)
def test_contract_level_figures_are_client_safe(namespace: str) -> None:
    assert FACT_NAMESPACES[namespace] is FactAudience.CLIENT_SAFE


def test_audience_comes_from_the_namespace() -> None:
    assert audience_for("margin_vs_plan.program") is FactAudience.INTERNAL
    assert audience_for("penalty_exposure.milestone.ms_05") is FactAudience.CLIENT_SAFE


def test_an_unknown_namespace_has_no_audience() -> None:
    with pytest.raises(ValueError, match="unknown fact namespace 'velocity'"):
        audience_for("velocity.program")


# --- Fact ---


def test_a_fact_takes_its_audience_from_the_rule() -> None:
    fact = _money("budget.workstream.ws_int")
    assert fact.audience is FactAudience.INTERNAL
    assert fact.value == Decimal("10.005")  # stored unrounded


def test_a_fact_with_the_wrong_audience_is_refused() -> None:
    with pytest.raises(ValidationError, match="audience"):
        _money("budget.workstream.ws_int", audience=FactAudience.CLIENT_SAFE)


def test_a_fact_with_the_rule_audience_given_explicitly_is_kept() -> None:
    fact = _money("budget.program", audience=FactAudience.INTERNAL)
    assert fact.audience is FactAudience.INTERNAL


def test_a_fact_in_an_unknown_namespace_is_refused() -> None:
    with pytest.raises(ValidationError, match="unknown fact namespace"):
        _money("velocity.program")


@pytest.mark.parametrize("bad_id", ["Budget.program", "budget", "budget.Program", "budget..x"])
def test_a_fact_id_must_be_dotted_lowercase(bad_id: str) -> None:
    with pytest.raises(ValidationError):
        _money(bad_id)


def test_a_fact_needs_a_source_or_a_derived_from_fact() -> None:
    with pytest.raises(ValidationError, match="source reference or derived-from"):
        _money("budget.program", sources=())


def test_a_derived_fact_needs_no_source() -> None:
    fact = _money("eac.program", sources=(), derived_from=("budget.program",))
    assert fact.derived_from == ("budget.program",)


def test_money_needs_a_currency_and_other_units_refuse_one() -> None:
    with pytest.raises(ValidationError, match="currency"):
        _money("budget.program", currency=None)
    with pytest.raises(ValidationError, match="currency"):
        _money("burn_vs_plan.workstream.ws_int", unit=FactUnit.RATIO)


def test_a_ratio_fact_has_no_currency() -> None:
    fact = _money("burn_vs_plan.workstream.ws_int", unit=FactUnit.RATIO, currency=None)
    assert fact.currency is None


def test_a_fact_value_refuses_floats() -> None:
    with pytest.raises(ValidationError):
        Fact.model_validate(
            {
                "fact_id": "budget.program",
                "value": 1.5,
                "unit": FactUnit.MONEY,
                "currency": "EUR",
                "sources": (BUDGET_SOURCE,),
            }
        )


def test_a_source_reference_names_a_known_dataset() -> None:
    with pytest.raises(ValidationError, match="unknown dataset"):
        SourceReference(dataset="ledger")


def test_a_source_reference_lists_each_record_once() -> None:
    with pytest.raises(ValidationError):
        SourceReference(dataset="work_items", record_ids=("A-1", "A-1"))


# --- FactRegistry ---


def test_the_registry_keeps_facts_in_registration_order_and_gets_by_id() -> None:
    registry = FactRegistry()
    first = _money("budget.program")
    second = _money("eac.program", sources=(), derived_from=("budget.program",))
    registry.add(first)
    registry.add(second)
    assert registry.get("eac.program") is second
    assert list(registry) == [first, second]
    assert len(registry) == 2
    assert "budget.program" in registry
    assert "cpi.program" not in registry
    assert registry.currency == "EUR"


def test_an_empty_registry_has_no_currency() -> None:
    assert FactRegistry().currency is None


def test_the_registry_refuses_a_duplicate_id() -> None:
    registry = FactRegistry()
    registry.add(_money("budget.program"))
    with pytest.raises(FactRegistryError, match=r"budget\.program"):
        registry.add(_money("budget.program"))


def test_the_registry_refuses_a_derived_from_fact_it_does_not_hold() -> None:
    registry = FactRegistry()
    with pytest.raises(FactRegistryError, match=r"budget\.program"):
        registry.add(_money("eac.program", sources=(), derived_from=("budget.program",)))


def test_the_registry_refuses_a_second_currency() -> None:
    registry = FactRegistry()
    registry.add(_money("budget.program"))
    with pytest.raises(FactRegistryError, match="USD"):
        registry.add(_money("budget.workstream.ws_int", currency="USD"))


def test_getting_an_unknown_fact_fails_with_its_id() -> None:
    with pytest.raises(FactRegistryError, match=r"cpi\.program"):
        FactRegistry().get("cpi.program")


def test_registry_error_is_a_value_error() -> None:
    assert issubclass(FactRegistryError, ValueError)


# --- Story 6.1: Follow-up query namespaces and the count unit ---


@pytest.mark.parametrize(
    ("namespace", "audience"),
    [
        ("uat_blocked_scenarios", FactAudience.CLIENT_SAFE),
        ("sku_count", FactAudience.CLIENT_SAFE),
        ("sku_blocked_scenarios", FactAudience.CLIENT_SAFE),
        ("sku_cumulative_share", FactAudience.CLIENT_SAFE),
        ("pareto_sku_count", FactAudience.CLIENT_SAFE),
        ("pareto_sku_share", FactAudience.CLIENT_SAFE),
        ("pareto_scenario_share", FactAudience.CLIENT_SAFE),
        ("dependency_work_items", FactAudience.CLIENT_SAFE),
        ("dependency_critical_work_items", FactAudience.CLIENT_SAFE),
        ("work_item_logged_hours", FactAudience.INTERNAL),
        ("work_item_estimate_hours", FactAudience.INTERNAL),
        ("workstream_logged_hours", FactAudience.INTERNAL),
    ],
)
def test_follow_up_query_namespaces_have_their_audience(
    namespace: str, audience: FactAudience
) -> None:
    assert FACT_NAMESPACES[namespace] is audience


def test_a_count_fact_takes_no_currency() -> None:
    fact = Fact.model_validate(
        {
            "fact_id": "sku_count.program",
            "value": Decimal(40),
            "unit": FactUnit.COUNT,
            "sources": (SourceReference(dataset="skus"),),
        }
    )
    assert fact.unit is FactUnit.COUNT
    assert fact.currency is None
