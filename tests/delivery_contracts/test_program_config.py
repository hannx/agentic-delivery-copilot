"""One Program config schema: Workstreams, source, thresholds, risk bands, EV rule, model roles."""

from __future__ import annotations

import copy
import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from delivery_contracts.answer_key import RiskLevel
from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES, AgentRole
from delivery_contracts.program_config import (
    ACHIEVABLE_RISK_SCORES,
    DEFAULT_MAX_ANALYST_UTTERANCES,
    DEFAULT_MAX_ANALYST_WORK_ITEMS,
    AnalystInputLimits,
    CreditingRule,
    ImpactAnchors,
    ProgramConfig,
    RiskMatrix,
    RunBudget,
    Thresholds,
)
from delivery_contracts.source import SourceOperation
from delivery_copilot.agents.runtime_dir import AGENT_RUNTIME_DIR

BANDS: list[dict[str, object]] = [
    {"level": "Low", "min_score": 1, "max_score": 3},
    {"level": "Medium", "min_score": 4, "max_score": 9},
    {"level": "Elevated", "min_score": 10, "max_score": 12},
    {"level": "High", "min_score": 15, "max_score": 16},
    {"level": "Critical", "min_score": 20, "max_score": 25},
]


# Any: the raw config is parsed TOML, an untyped nested mapping.
def _raw() -> dict[str, Any]:
    return {
        "program_id": "PRG-ERP",
        "workstreams": [
            {"workstream_id": "WS-FIN", "name": "Finance"},
            {"workstream_id": "WS-INT", "name": "Integrations"},
        ],
        "sources": [{"kind": "mcp_stdio", "module": "mcp_delivery_data.server"}],
        "thresholds": {"workstream_overspend": 0.15, "alert_burn_ratio": 1.5},
        "risk_matrix": {"bands": copy.deepcopy(BANDS), "any_five_minimum_level": "High"},
        "earned_value": {"crediting_rule": "0/100"},
        "model_roles": DEFAULT_MODEL_ROLES.model_dump(mode="json"),
    }


def _error_paths(raw: dict[str, Any]) -> set[str]:
    with pytest.raises(ValidationError) as caught:
        ProgramConfig.model_validate(raw)
    return {".".join(str(part) for part in error["loc"]) for error in caught.value.errors()}


def test_valid_config_parses_with_prd_defaults() -> None:
    config = ProgramConfig.model_validate(_raw())
    assert config.program_id == "PRG-ERP"
    assert config.thresholds.workstream_overspend == Decimal("0.15")
    assert config.thresholds.alert_burn_ratio == Decimal("1.5")
    assert config.source.module == "mcp_delivery_data.server"
    assert config.source.args == ()
    assert config.earned_value.crediting_rule == "0/100"
    assert config.model_roles == DEFAULT_MODEL_ROLES
    assert [band.level for band in config.risk_matrix.bands] == [
        "Low",
        "Medium",
        "Elevated",
        "High",
        "Critical",
    ]


def test_thresholds_default_to_the_prd_values() -> None:
    thresholds = Thresholds()
    assert thresholds.workstream_overspend == Decimal("0.15")
    assert thresholds.alert_burn_ratio == Decimal("1.5")
    assert thresholds.schedule_slip_weeks == Decimal(1)


@pytest.mark.parametrize("value", [True, -1, 0, "nan", "abc"])
def test_schedule_slip_weeks_is_a_positive_number(value: object) -> None:
    raw = _raw()
    raw["thresholds"]["schedule_slip_weeks"] = value
    assert "thresholds.schedule_slip_weeks" in _error_paths(raw)


def test_schedule_slip_weeks_accepts_a_fraction_of_a_week() -> None:
    assert Thresholds.model_validate({"schedule_slip_weeks": "0.5"}).schedule_slip_weeks == (
        Decimal("0.5")
    )


@pytest.mark.parametrize("value", [0.15, "0.15", Decimal("0.15")])
def test_threshold_accepts_float_string_and_decimal_exactly(value: object) -> None:
    thresholds = Thresholds.model_validate({"workstream_overspend": value})
    assert thresholds.workstream_overspend == Decimal("0.15")
    assert str(thresholds.workstream_overspend) == "0.15"


def test_threshold_accepts_an_int() -> None:
    assert Thresholds.model_validate({"alert_burn_ratio": 2}).alert_burn_ratio == Decimal(2)


@pytest.mark.parametrize("value", [True, -1, 0, "nan", "inf", "abc"])
def test_threshold_rejects_bools_non_positive_and_non_finite(value: object) -> None:
    raw = _raw()
    raw["thresholds"]["workstream_overspend"] = value
    assert "thresholds.workstream_overspend" in _error_paths(raw)


def test_unknown_keys_are_rejected_at_every_level() -> None:
    raw = _raw()
    raw["colour"] = "blue"
    raw["thresholds"]["typo_threshold"] = 1
    paths = _error_paths(raw)
    assert "colour" in paths
    assert "thresholds.typo_threshold" in paths


def test_earned_value_rule_is_zero_hundred_by_default_or_fifty_fifty() -> None:
    raw = _raw()
    del raw["earned_value"]
    assert ProgramConfig.model_validate(raw).earned_value.crediting_rule == "0/100"
    raw["earned_value"] = {"crediting_rule": "50/50"}
    assert ProgramConfig.model_validate(raw).earned_value.crediting_rule == "50/50"
    raw["earned_value"] = {"crediting_rule": "20/80"}
    assert "earned_value.crediting_rule" in _error_paths(raw)


def test_crediting_rule_alias_names_both_rules() -> None:
    assert get_args(CreditingRule) == ("0/100", "50/50")


def test_model_roles_must_name_every_role() -> None:
    raw = _raw()
    del raw["model_roles"]["roles"]["pack_writer"]
    assert "model_roles" in _error_paths(raw)


@pytest.mark.parametrize("program_id", ["../x", "PRG ERP", "", "a/b", ".hidden"])
def test_program_id_must_be_a_simple_name(program_id: str) -> None:
    raw = _raw()
    raw["program_id"] = program_id
    assert "program_id" in _error_paths(raw)


def test_workstream_ids_must_be_unique_and_present() -> None:
    raw = _raw()
    raw["workstreams"].append({"workstream_id": "WS-FIN", "name": "Finance again"})
    assert "workstreams" in _error_paths(raw)
    raw["workstreams"] = []
    assert "workstreams" in _error_paths(raw)


def test_phase_one_has_exactly_one_source() -> None:
    raw = _raw()
    raw["sources"].append({"kind": "mcp_stdio", "module": "other.server"})
    assert "sources" in _error_paths(raw)
    raw["sources"] = []
    assert "sources" in _error_paths(raw)


@pytest.mark.parametrize("module", ["mcp_delivery_data.server; rm", "-m", "../x", ""])
def test_source_module_must_be_a_dotted_module_name(module: str) -> None:
    raw = _raw()
    raw["sources"][0]["module"] = module
    assert "sources.0.module" in _error_paths(raw)


@pytest.mark.parametrize("value", [0, True, False])
def test_source_timeout_must_be_a_positive_number_not_a_bool(value: object) -> None:
    raw = _raw()
    raw["sources"][0]["timeout_seconds"] = value
    assert "sources.0.timeout_seconds" in _error_paths(raw)


@pytest.mark.parametrize("value", [15, "1.01"])
def test_workstream_overspend_is_a_share_of_at_most_one(value: object) -> None:
    raw = _raw()
    raw["thresholds"]["workstream_overspend"] = value
    assert "thresholds.workstream_overspend" in _error_paths(raw)


def test_workstream_overspend_of_exactly_one_is_allowed() -> None:
    assert Thresholds.model_validate({"workstream_overspend": 1}).workstream_overspend == 1


@pytest.mark.parametrize("value", [0.5, "0.99"])
def test_alert_burn_ratio_is_at_least_one(value: object) -> None:
    raw = _raw()
    raw["thresholds"]["alert_burn_ratio"] = value
    assert "thresholds.alert_burn_ratio" in _error_paths(raw)


def test_alert_burn_ratio_of_exactly_one_is_allowed() -> None:
    assert Thresholds.model_validate({"alert_burn_ratio": 1}).alert_burn_ratio == 1


def test_achievable_scores_are_the_products_of_two_one_to_five_scales() -> None:
    assert frozenset({1, 2, 3, 4, 5, 6, 8, 9, 10, 12, 15, 16, 20, 25}) == ACHIEVABLE_RISK_SCORES


def _matrix(bands: list[dict[str, object]], any_five: str = "High") -> RiskMatrix:
    return RiskMatrix.model_validate({"bands": bands, "any_five_minimum_level": any_five})


@pytest.mark.parametrize(
    "bands",
    [
        pytest.param(list(reversed(BANDS)), id="unordered"),
        pytest.param(
            [*BANDS[:1], {"level": "Medium", "min_score": 3, "max_score": 9}, *BANDS[2:]],
            id="overlapping",
        ),
        pytest.param([*BANDS[:4]], id="score-25-uncovered"),
        pytest.param(
            [*BANDS[:2], {"level": "Elevated", "min_score": 11, "max_score": 12}, *BANDS[3:]],
            id="score-10-uncovered",
        ),
        pytest.param(
            [*BANDS[:4], {"level": "High", "min_score": 20, "max_score": 25}], id="duplicate-level"
        ),
        pytest.param(
            [*BANDS[:4], {"level": "Critical", "min_score": 25, "max_score": 20}],
            id="min-above-max",
        ),
        pytest.param(
            [*BANDS[:4], {"level": "Critical", "min_score": 20, "max_score": 26}],
            id="beyond-25",
        ),
    ],
)
def test_bad_band_layouts_are_rejected(bands: list[dict[str, object]]) -> None:
    with pytest.raises(ValidationError):
        _matrix(bands)


def test_gaps_between_bands_are_allowed_when_no_score_falls_in_them() -> None:
    assert _matrix(BANDS).bands[2].max_score == 12  # 13 and 14 are not achievable


def test_any_five_level_must_be_a_band_level() -> None:
    with pytest.raises(ValidationError):
        _matrix(BANDS, any_five="Severe")
    two_bands: list[dict[str, object]] = [
        {"level": "Low", "min_score": 1, "max_score": 9},
        {"level": "Critical", "min_score": 10, "max_score": 25},
    ]
    with pytest.raises(ValidationError, match="any_five_minimum_level"):
        _matrix(two_bands, any_five="High")


def test_committed_development_config_is_valid(repo_root: Path) -> None:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        config = ProgramConfig.model_validate(tomllib.load(file))
    assert config.program_id == "PRG-ERP"
    assert {ws.workstream_id for ws in config.workstreams} == {
        "WS-FIN",
        "WS-INT",
        "WS-SCM",
        "WS-TST",
    }
    assert config.thresholds == Thresholds()
    assert config.risk_matrix == _matrix(BANDS)
    assert config.earned_value.crediting_rule == "0/100"
    assert config.model_roles == DEFAULT_MODEL_ROLES
    assert config.source.module == "mcp_delivery_data.server"


def test_no_source_operation_is_disabled_by_default() -> None:
    assert ProgramConfig.model_validate(_raw()).source.disabled_operations == ()


def test_week_operations_can_be_disabled() -> None:
    raw = _raw()
    raw["sources"][0]["disabled_operations"] = ["get_transcripts", "get_finance"]
    config = ProgramConfig.model_validate(raw)
    assert config.source.disabled_operations == (
        SourceOperation.GET_TRANSCRIPTS,
        SourceOperation.GET_FINANCE,
    )


@pytest.mark.parametrize(
    "operations",
    [["list_programs"], ["get_nothing"], ["get_finance", "get_finance"], "get_finance"],
)
def test_disabled_operations_are_unique_week_operations(operations: object) -> None:
    raw = _raw()
    raw["sources"][0]["disabled_operations"] = operations
    assert any(path.startswith("sources.0.disabled_operations") for path in _error_paths(raw))


def test_a_config_without_risk_matrix_gets_the_prd_matrix() -> None:
    raw = _raw()
    del raw["risk_matrix"]
    matrix = ProgramConfig.model_validate(raw).risk_matrix
    assert matrix == _matrix(BANDS)
    assert matrix.any_five_minimum_level is RiskLevel.HIGH
    assert matrix.impact_anchors == ImpactAnchors()


def test_risk_matrix_defaults_are_the_prd_values() -> None:
    matrix = RiskMatrix()
    assert [(band.level, band.min_score, band.max_score) for band in matrix.bands] == [
        (RiskLevel.LOW, 1, 3),
        (RiskLevel.MEDIUM, 4, 9),
        (RiskLevel.ELEVATED, 10, 12),
        (RiskLevel.HIGH, 15, 16),
        (RiskLevel.CRITICAL, 20, 25),
    ]
    assert matrix.any_five_minimum_level is RiskLevel.HIGH
    assert matrix.blocked_dependency_likelihood == 4
    assert matrix.unquantified_impact == 3
    assert matrix.contradicted_assumption_likelihood == 4


def test_impact_anchor_thresholds_default_to_the_prd_values() -> None:
    anchors = ImpactAnchors()
    assert anchors.schedule_delay_days == (Decimal(1), Decimal(5), Decimal(10), Decimal(20))
    assert anchors.cost_exposure_share == (
        Decimal("0.01"),
        Decimal("0.03"),
        Decimal("0.05"),
        Decimal("0.10"),
    )
    assert anchors.milestone_money_share == (
        Decimal("0.0025"),
        Decimal("0.005"),
        Decimal("0.01"),
        Decimal("0.025"),
    )


def test_impact_thresholds_accept_toml_ints_floats_and_strings() -> None:
    anchors = ImpactAnchors.model_validate({"cost_exposure_share": [0.01, "0.03", 0.05, "0.1"]})
    assert anchors.cost_exposure_share == (
        Decimal("0.01"),
        Decimal("0.03"),
        Decimal("0.05"),
        Decimal("0.1"),
    )


@pytest.mark.parametrize(
    "thresholds",
    [
        pytest.param([1, 5, 10], id="three-values"),
        pytest.param([1, 5, 10, 20, 30], id="five-values"),
        pytest.param([1, 10, 5, 20], id="not-ascending"),
        pytest.param([1, 5, 5, 20], id="repeated"),
        pytest.param([0, 5, 10, 20], id="zero"),
        pytest.param([-1, 5, 10, 20], id="negative"),
        pytest.param([True, 5, 10, 20], id="bool"),
    ],
)
def test_impact_thresholds_are_four_ascending_positive_values(thresholds: list[object]) -> None:
    raw = _raw()
    raw["risk_matrix"]["impact_anchors"] = {"schedule_delay_days": thresholds}
    assert any(
        path.startswith("risk_matrix.impact_anchors.schedule_delay_days")
        for path in _error_paths(raw)
    )


def test_band_levels_must_be_risk_levels() -> None:
    bands = [*BANDS[:4], {"level": "Severe", "min_score": 20, "max_score": 25}]
    with pytest.raises(ValidationError):
        _matrix(bands)


@pytest.mark.parametrize(
    "field",
    ["blocked_dependency_likelihood", "unquantified_impact", "contradicted_assumption_likelihood"],
)
@pytest.mark.parametrize("value", [0, 6, True, "4"])
def test_likelihood_and_impact_settings_are_one_to_five(field: str, value: object) -> None:
    raw = _raw()
    raw["risk_matrix"][field] = value
    assert f"risk_matrix.{field}" in _error_paths(raw)


@pytest.mark.parametrize(
    "levels",
    [
        pytest.param(["Critical", "Medium", "Elevated", "High", "Low"], id="swapped-ends"),
        pytest.param(["Low", "Elevated", "Medium", "High", "Critical"], id="swapped-middle"),
    ],
)
def test_band_levels_must_ascend_in_level_order(levels: list[str]) -> None:
    bands = [band | {"level": level} for band, level in zip(BANDS, levels, strict=True)]
    with pytest.raises(ValidationError, match="level order"):
        _matrix(bands)


def test_bands_may_skip_levels_in_order() -> None:
    bands: list[dict[str, object]] = [
        {"level": "Low", "min_score": 1, "max_score": 9},
        {"level": "High", "min_score": 10, "max_score": 25},
    ]
    assert [band.level for band in _matrix(bands).bands] == [RiskLevel.LOW, RiskLevel.HIGH]


# --- run budget (Story 3.2) ---


def test_run_budget_defaults_to_five_dollars_and_fifteen_minutes() -> None:
    budget = ProgramConfig.model_validate(_raw()).run_budget
    assert budget == RunBudget()
    assert budget.max_budget_usd == Decimal(5)
    assert budget.call_timeout_seconds == 900


def test_run_budget_reads_toml_numbers_exactly() -> None:
    raw = _raw()
    raw["run_budget"] = {"max_budget_usd": 1.1, "call_timeout_seconds": 60}
    budget = ProgramConfig.model_validate(raw).run_budget
    assert budget.max_budget_usd == Decimal("1.1")
    assert budget.call_timeout_seconds == 60


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_budget_usd", 0),
        ("max_budget_usd", -1),
        ("max_budget_usd", True),
        ("call_timeout_seconds", 0.5),
        ("call_timeout_seconds", 3601),
        ("call_timeout_seconds", True),
        ("surprise", 1),
    ],
)
def test_run_budget_refuses_bad_values(field: str, value: object) -> None:
    raw = _raw()
    raw["run_budget"] = {field: value}
    assert f"run_budget.{field}" in _error_paths(raw)


def test_the_committed_program_config_sets_the_budget_and_turn_limits(repo_root: Path) -> None:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        config = ProgramConfig.model_validate(tomllib.load(file))
    assert config.run_budget.max_budget_usd == Decimal(5)
    assert config.run_budget.call_timeout_seconds == 900
    turns = {role: settings.max_turns for role, settings in config.model_roles.roles.items()}
    assert turns.pop(AgentRole.FOLLOWUP_ORCHESTRATOR) == 20
    assert set(turns.values()) == {12}
    readers = config.model_roles.settings(AgentRole.FOLLOWUP_ORCHESTRATOR).subagents
    assert {name: reader.max_turns for name, reader in readers.items()} == {
        "transcript-reader": 12,
        "work-item-reader": 12,
    }


# --- analyst inputs (Story 3.5) ---


def test_analyst_input_limits_have_defaults() -> None:
    limits = ProgramConfig.model_validate(_raw()).analyst_inputs
    assert limits == AnalystInputLimits()
    assert limits.max_work_items == DEFAULT_MAX_ANALYST_WORK_ITEMS
    assert limits.max_utterances == DEFAULT_MAX_ANALYST_UTTERANCES


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_work_items", 0),
        ("max_work_items", True),
        ("max_work_items", 1.5),
        ("max_utterances", -1),
        ("max_utterances", "10"),
        ("surprise", 1),
    ],
)
def test_analyst_input_limits_refuse_bad_values(field: str, value: object) -> None:
    raw = _raw()
    raw["analyst_inputs"] = {field: value}
    assert f"analyst_inputs.{field}" in _error_paths(raw)


def test_the_committed_program_config_sets_the_risk_analyst_inputs_and_skill(
    repo_root: Path,
) -> None:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        config = ProgramConfig.model_validate(tomllib.load(file))
    assert config.analyst_inputs == AnalystInputLimits(max_work_items=40, max_utterances=60)
    assert config.model_roles.settings(AgentRole.RISK_ANALYST).skills == ("raid-rubric",)


def test_the_committed_program_config_gives_the_pack_writer_its_skill(repo_root: Path) -> None:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        config = ProgramConfig.model_validate(tomllib.load(file))
    assert config.model_roles.settings(AgentRole.PACK_WRITER).skills == ("steerco-guideline",)
    assert (AGENT_RUNTIME_DIR / "skills" / "steerco-guideline" / "SKILL.md").is_file()


def test_the_steerco_meets_three_days_after_the_week_unless_the_config_says_so() -> None:
    raw = _raw()
    raw.pop("steerco", None)
    assert ProgramConfig.model_validate(raw).steerco.meeting_days_after_week_end == 3
    raw["steerco"] = {"meeting_days_after_week_end": -1}
    assert "steerco.meeting_days_after_week_end" in _error_paths(raw)
