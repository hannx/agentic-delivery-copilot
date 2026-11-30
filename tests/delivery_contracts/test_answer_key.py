"""Answer-key schema: weekly expectations, storylines and the Follow-up answer (FR-7, FR-72)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.answer_key import (
    AnswerKey,
    DataDefectType,
    ExpectedCRCandidate,
    ExpectedDataDefect,
    ExpectedEvmFigures,
    ExpectedFinanceFigures,
    ExpectedIssue,
    ExpectedRagStatus,
    ExpectedRisk,
    ExpectedSignal,
    RagStatus,
    RagSubjectType,
    RiskLevel,
    SignalAnchors,
    SignalCategory,
    WeeklyAnswerKey,
)


def _signal(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "storyline_id": "ST-SCOPE",
        "category": 4,
        "anchors": {"utterance_ids": ["TR-W03-STATUS-U002"], "work_item_ids": []},
        "level": "Elevated",
        "detection_week": 3,
        "description": "Unpriced expectation voiced in the weekly status meeting",
    }
    return record | overrides


def _week(week: int = 3) -> dict[str, Any]:
    return {
        "week": week,
        "signals": [_signal()],
        "risks": [
            {
                "storyline_id": "ST-CUTOVER",
                "description": "Mock Cutover forecast slips past baseline",
                "level": "Critical",
                "anchors": {"work_item_ids": ["MIG-210"]},
                "detection_week": 3,
            }
        ],
        "issues": [
            {
                "description": "Legacy CRM export is blocked",
                "anchors": {"work_item_ids": ["INT-402"]},
                "detection_week": 3,
            }
        ],
        "cr_candidates": [
            {
                "storyline_id": "ST-SCOPE",
                "description": "Quick fix outside acceptance criteria",
                "source_type": "Transcript phrase",
                "anchors": {"utterance_ids": ["TR-W03-STATUS-U002"]},
                "detection_week": 3,
            }
        ],
        "data_defects": [
            {"defect_type": "Missing Estimate", "work_item_ids": ["INT-412"], "detection_week": 3},
            {
                "defect_type": "Unlinked contingency drawdown",
                "drawdown_ids": ["CD-02"],
                "detection_week": 2,
            },
        ],
        "rag_statuses": [
            {"subject_type": "Workstream", "subject_id": "WS-INT", "status": "Amber"},
            {
                "subject_type": "Milestone",
                "subject_id": "MS-CUTOVER",
                "status": "Red",
                "storyline_id": "ST-CUTOVER",
            },
        ],
    }


def _answer_key(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "program_id": "PRG-01",
        "storylines": [
            {
                "storyline_id": "ST-SCOPE",
                "name": "Scope Creep",
                "start_week": 2,
                "detection_week": 3,
            },
            {
                "storyline_id": "ST-CUTOVER",
                "name": "Cutover Slip",
                "start_week": 1,
                "detection_week": 3,
            },
        ],
        "weeks": [_week()],
        "follow_up": {
            "question": "Which 20% of SKUs block 80% of UAT scenarios?",
            "pareto_sku_ids": ["SKU-1002", "SKU-1005"],
        },
    }
    return record | overrides


def test_one_week_answer_key_validates() -> None:
    key = AnswerKey.model_validate(_answer_key())

    (week,) = key.weeks
    assert week.signals[0].category is SignalCategory.HIDDEN_SCOPE_CREEP
    assert week.signals[0].level is RiskLevel.ELEVATED
    assert week.risks[0].level is RiskLevel.CRITICAL
    assert week.issues[0].anchors.work_item_ids == ("INT-402",)
    assert week.cr_candidates[0].anchors.utterance_ids == ("TR-W03-STATUS-U002",)
    assert week.data_defects[0].defect_type is DataDefectType.MISSING_ESTIMATE
    assert week.data_defects[1].drawdown_ids == ("CD-02",)
    assert week.rag_statuses[0].status is RagStatus.AMBER
    assert week.rag_statuses[1].subject_type is RagSubjectType.MILESTONE
    assert key.follow_up.pareto_sku_ids == ("SKU-1002", "SKU-1005")


def test_signal_categories_are_one_to_seven() -> None:
    assert [category.value for category in SignalCategory] == [1, 2, 3, 4, 5, 6, 7]


@pytest.mark.parametrize("category", [0, 8])
def test_category_outside_one_to_seven_fails(category: int) -> None:
    with pytest.raises(ValidationError):
        ExpectedSignal.model_validate(_signal(category=category))


def test_expected_signal_without_anchor_fails() -> None:
    with pytest.raises(ValidationError, match="anchor"):
        ExpectedSignal.model_validate(_signal(anchors={"utterance_ids": [], "work_item_ids": []}))


def test_anchors_default_to_empty_but_need_one() -> None:
    assert SignalAnchors(work_item_ids=("INT-402",)).utterance_ids == ()
    with pytest.raises(ValidationError):
        SignalAnchors()


def test_duplicate_weeks_fail() -> None:
    with pytest.raises(ValidationError, match="unique"):
        AnswerKey.model_validate(_answer_key(weeks=[_week(3), _week(3)]))


def test_detection_week_before_start_week_fails() -> None:
    storyline = {"storyline_id": "ST-X", "name": "Late", "start_week": 5, "detection_week": 4}
    with pytest.raises(ValidationError, match="start week"):
        AnswerKey.model_validate(_answer_key(storylines=[storyline]))


def test_follow_up_needs_unique_skus() -> None:
    follow_up = {"question": "Which SKUs?", "pareto_sku_ids": ["SKU-1", "SKU-1"]}
    with pytest.raises(ValidationError, match="unique"):
        AnswerKey.model_validate(_answer_key(follow_up=follow_up))


def test_follow_up_needs_at_least_one_sku() -> None:
    with pytest.raises(ValidationError):
        AnswerKey.model_validate(
            _answer_key(follow_up={"question": "Which SKUs?", "pareto_sku_ids": []})
        )


def test_duplicate_storyline_ids_fail() -> None:
    storyline = {"storyline_id": "ST-X", "name": "Twice", "start_week": 1, "detection_week": 2}
    with pytest.raises(ValidationError, match="storyline IDs must be unique"):
        AnswerKey.model_validate(_answer_key(storylines=[storyline, storyline]))


ANCHOR_FIELDS = [
    "work_item_ids",
    "workstream_ids",
    "milestone_ids",
    "assumption_ids",
    "dependency_ids",
    "utterance_ids",
    "drawdown_ids",
]


@pytest.mark.parametrize("field", ANCHOR_FIELDS)
def test_any_single_anchor_type_is_enough(field: str) -> None:
    anchors = SignalAnchors.model_validate({field: ["X-1"]})
    assert getattr(anchors, field) == ("X-1",)


def test_signal_anchors_cover_all_ad6_anchor_types() -> None:
    assert set(SignalAnchors.model_fields) == set(ANCHOR_FIELDS)


@pytest.mark.parametrize("field", ANCHOR_FIELDS)
def test_anchor_ids_must_be_unique(field: str) -> None:
    with pytest.raises(ValidationError, match="unique"):
        SignalAnchors.model_validate({field: ["X-1", "X-1"]})


def _item_records() -> list[tuple[type[Any], dict[str, Any]]]:
    week = _week()
    return [
        (ExpectedSignal, week["signals"][0]),
        (ExpectedRisk, week["risks"][0]),
        (ExpectedIssue, week["issues"][0]),
        (ExpectedCRCandidate, week["cr_candidates"][0]),
    ]


@pytest.mark.parametrize(
    ("model", "record"), _item_records(), ids=lambda v: getattr(v, "__name__", "")
)
def test_expected_items_need_an_anchor(model: type[Any], record: dict[str, Any]) -> None:
    model.model_validate(record)
    with pytest.raises(ValidationError, match="anchor"):
        model.model_validate(record | {"anchors": {}})


@pytest.mark.parametrize(
    ("model", "record"),
    [
        (ExpectedSignal, _signal(level="Severe")),
        (ExpectedRisk, _item_records()[1][1] | {"level": "Severe"}),
        (ExpectedCRCandidate, _item_records()[3][1] | {"source_type": "Gossip"}),
        (
            ExpectedDataDefect,
            {"defect_type": "Typo", "work_item_ids": ["INT-1"], "detection_week": 1},
        ),
        (ExpectedRagStatus, {"subject_type": "Workstream", "subject_id": "WS-1", "status": "Blue"}),
        (ExpectedRagStatus, {"subject_type": "Team", "subject_id": "WS-1", "status": "Red"}),
    ],
)
def test_unknown_enum_values_fail(model: type[Any], record: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        model.model_validate(record)


def test_data_defect_types_include_unlinked_drawdown() -> None:
    assert [d.value for d in DataDefectType] == [
        "Duplicate",
        "Missing Estimate",
        "Due date past at creation",
        "Hours after close",
        "Hours on wrong Work Item",
        "Unlinked contingency drawdown",
    ]


@pytest.mark.parametrize(
    "ids",
    [{}, {"work_item_ids": [], "drawdown_ids": []}],
    ids=["absent", "empty"],
)
def test_data_defect_needs_a_work_item_or_drawdown(ids: dict[str, Any]) -> None:
    with pytest.raises(ValidationError, match="Work Item ID"):
        ExpectedDataDefect.model_validate(
            {"defect_type": "Missing Estimate", "detection_week": 1} | ids
        )


def test_data_defect_ids_must_be_unique() -> None:
    with pytest.raises(ValidationError, match="unique"):
        ExpectedDataDefect.model_validate(
            {"defect_type": "Duplicate", "work_item_ids": ["A-1", "A-1"], "detection_week": 1}
        )


def test_rag_status_storyline_is_optional() -> None:
    rag = ExpectedRagStatus.model_validate(
        {"subject_type": "Workstream", "subject_id": "WS-INT", "status": "Green"}
    )
    assert rag.storyline_id is None


@pytest.mark.parametrize(
    "item_list", ["signals", "risks", "issues", "cr_candidates", "data_defects"]
)
def test_item_detected_after_its_week_fails(item_list: str) -> None:
    week = _week(3)
    assert WeeklyAnswerKey.model_validate(week).week == 3
    week[item_list][0] = week[item_list][0] | {"detection_week": 4}
    with pytest.raises(ValidationError, match=rf"{item_list}\[0\].*detection week"):
        WeeklyAnswerKey.model_validate(week)


def test_item_detected_before_its_week_is_valid() -> None:
    assert WeeklyAnswerKey.model_validate(_week(5)).week == 5


def test_one_rag_status_per_subject_per_week() -> None:
    week = _week()
    rag = {"subject_type": "Workstream", "subject_id": "WS-INT", "status": "Green"}
    with pytest.raises(ValidationError, match="one RAG Status"):
        WeeklyAnswerKey.model_validate(week | {"rag_statuses": [*week["rag_statuses"], rag]})


def test_same_subject_id_under_two_subject_types_is_valid() -> None:
    week = _week()
    rag = {"subject_type": "Milestone", "subject_id": "WS-INT", "status": "Green"}
    parsed = WeeklyAnswerKey.model_validate(week | {"rag_statuses": [*week["rag_statuses"], rag]})
    assert len(parsed.rag_statuses) == 3


def test_answer_key_needs_at_least_one_week() -> None:
    with pytest.raises(ValidationError):
        AnswerKey.model_validate(_answer_key(weeks=[]))


@pytest.mark.parametrize(
    "item_list", ["signals", "risks", "issues", "cr_candidates", "rag_statuses"]
)
def test_unknown_storyline_id_fails(item_list: str) -> None:
    week = _week()
    week[item_list][-1] = week[item_list][-1] | {"storyline_id": "ST-NOWHERE"}
    position = rf"weeks\[0\]\.{item_list}\[{len(week[item_list]) - 1}\]"
    with pytest.raises(ValidationError, match=rf"{position}.*listed storyline"):
        AnswerKey.model_validate(_answer_key(weeks=[week]))


def test_item_detected_before_storyline_start_fails() -> None:
    week = _week()
    week["signals"][0] = _signal(detection_week=1)
    with pytest.raises(ValidationError, match=r"weeks\[0\]\.signals\[0\].*before its storyline"):
        AnswerKey.model_validate(_answer_key(weeks=[week]))


def test_rag_status_in_week_before_storyline_start_fails() -> None:
    storylines = [
        {"storyline_id": "ST-SCOPE", "name": "Scope", "start_week": 2, "detection_week": 3},
        {"storyline_id": "ST-CUTOVER", "name": "Cutover", "start_week": 4, "detection_week": 4},
    ]
    week = _week(3)
    week["risks"] = []
    with pytest.raises(
        ValidationError, match=r"weeks\[0\]\.rag_statuses\[1\].*before its storyline"
    ):
        AnswerKey.model_validate(_answer_key(storylines=storylines, weeks=[week]))


WORK_ITEM_DEFECTS = [
    d for d in DataDefectType if d is not DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN
]


def _defect(defect_type: DataDefectType, **ids: list[str]) -> dict[str, Any]:
    return {"defect_type": defect_type.value, "detection_week": 1} | ids


@pytest.mark.parametrize("defect_type", WORK_ITEM_DEFECTS)
def test_work_item_defects_need_work_items_and_no_drawdowns(defect_type: DataDefectType) -> None:
    ExpectedDataDefect.model_validate(_defect(defect_type, work_item_ids=["A-1", "A-2"]))
    with pytest.raises(ValidationError, match="Work Item ID"):
        ExpectedDataDefect.model_validate(_defect(defect_type, drawdown_ids=["CD-1"]))
    with pytest.raises(ValidationError, match="no drawdown IDs"):
        ExpectedDataDefect.model_validate(
            _defect(defect_type, work_item_ids=["A-1", "A-2"], drawdown_ids=["CD-1"])
        )


def test_unlinked_drawdown_defect_needs_drawdowns_and_no_work_items() -> None:
    unlinked = DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN
    ExpectedDataDefect.model_validate(_defect(unlinked, drawdown_ids=["CD-1"]))
    with pytest.raises(ValidationError, match="drawdown ID"):
        ExpectedDataDefect.model_validate(_defect(unlinked, work_item_ids=["A-1"]))
    with pytest.raises(ValidationError, match="no Work Item IDs"):
        ExpectedDataDefect.model_validate(
            _defect(unlinked, work_item_ids=["A-1"], drawdown_ids=["CD-1"])
        )


def test_duplicate_defect_needs_two_work_items() -> None:
    with pytest.raises(ValidationError, match="at least two Work Item IDs"):
        ExpectedDataDefect.model_validate(_defect(DataDefectType.DUPLICATE, work_item_ids=["A-1"]))


def _cr(source_type: str, **anchors: list[str]) -> dict[str, Any]:
    return {
        "description": "Fictional CR Candidate",
        "source_type": source_type,
        "anchors": anchors,
        "detection_week": 1,
    }


@pytest.mark.parametrize(
    ("source_type", "good", "bad"),
    [
        ("Transcript phrase", {"utterance_ids": ["U-1"]}, {"work_item_ids": ["A-1"]}),
        ("Reopened Work Item", {"work_item_ids": ["A-1"]}, {"utterance_ids": ["U-1"]}),
        (
            "Contradiction",
            {"work_item_ids": ["A-1"], "utterance_ids": ["U-1"]},
            {"work_item_ids": ["A-1"]},
        ),
        (
            "Contradiction",
            {"work_item_ids": ["A-1"], "utterance_ids": ["U-1"]},
            {"utterance_ids": ["U-1"]},
        ),
    ],
)
def test_cr_candidate_anchors_match_its_source_type(
    source_type: str, good: dict[str, list[str]], bad: dict[str, list[str]]
) -> None:
    ExpectedCRCandidate.model_validate(_cr(source_type, **good))
    with pytest.raises(ValidationError, match=source_type):
        ExpectedCRCandidate.model_validate(_cr(source_type, **bad))


def _evm(scope_id: str = "PRG-ERP", **overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "scope_id": scope_id,
        "planned_value": "6800.00",
        "earned_value": "2000.00",
        "actual_cost": "6760.00",
        "budget_at_completion": "9200.00",
        "burn_hours": "80",
        "cost_variance": "-4760.00",
        "schedule_variance": "-4800.00",
        "cpi": "0.2959",
        "spi": "0.2941",
        "eac": "31096.00",
        "etc": "24336.00",
        "vac": "-21896.00",
        "tcpi": "2.9508",
        "earned_schedule": "1.4545",
        "schedule_variance_time": "-1.5455",
        "spi_time": "0.4848",
    }
    return record | overrides


def _finance(week: int = 3, **overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "week": week,
        "planned_margin": "2500.00",
        "forecast_margin": "-19046.00",
        "margin_vs_plan": "-21546.00",
        "contingency_used": "350.00",
        "contingency_remaining": "450.00",
        "penalty_exposure": "1000.00",
        "bonus_at_risk": "300.00",
        "evm": [_evm(), _evm("WS-A")],
    }
    return record | overrides


def test_finance_figures_validate_and_dump_money_as_strings() -> None:
    figures = ExpectedFinanceFigures.model_validate(_finance())
    assert figures.evm[0].eac == Decimal("31096.00")
    dumped = figures.model_dump(mode="json")
    assert dumped["planned_margin"] == "2500.00"
    assert dumped["evm"][0]["cpi"] == "0.2959"


def test_figures_undefined_without_earned_value_may_be_none() -> None:
    evm = _evm(cpi=None, eac=None, etc=None, vac=None, tcpi=None)
    figures = ExpectedFinanceFigures.model_validate(
        _finance(forecast_margin=None, margin_vs_plan=None, evm=[evm])
    )
    assert figures.forecast_margin is None
    assert figures.evm[0].cpi is None


def test_evm_figures_reject_float_money() -> None:
    with pytest.raises(ValidationError):
        ExpectedEvmFigures.model_validate(_evm(planned_value=6800.0))


def test_finance_figures_need_unique_scopes() -> None:
    with pytest.raises(ValidationError, match="scope"):
        ExpectedFinanceFigures.model_validate(_finance(evm=[_evm(), _evm()]))


def test_finance_figures_need_at_least_one_scope() -> None:
    with pytest.raises(ValidationError):
        ExpectedFinanceFigures.model_validate(_finance(evm=[]))


def test_weekly_answer_key_finance_is_optional() -> None:
    assert WeeklyAnswerKey.model_validate(_week()).finance is None


def test_weekly_answer_key_carries_finance_of_its_week() -> None:
    parsed = WeeklyAnswerKey.model_validate(_week(3) | {"finance": _finance(3)})
    assert parsed.finance is not None
    assert parsed.finance.week == 3


def test_weekly_answer_key_finance_of_another_week_fails() -> None:
    with pytest.raises(ValidationError, match="finance"):
        WeeklyAnswerKey.model_validate(_week(3) | {"finance": _finance(4)})
