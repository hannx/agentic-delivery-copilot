"""A Follow-up Run's ID, record, inputs, new facts and shown answer (Story 6.2)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.facts import Fact, FactRegistry, FactUnit
from delivery_contracts.followup import FollowupAnswer
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.signals import Signal
from delivery_contracts.source import SourceOperation
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.errors import CopilotError, SourceChangedError
from delivery_copilot.domain.followup import (
    FollowupRecord,
    UnverifiedFollowupClaim,
    answer_text,
    check_source_unchanged,
    followup_folder_name,
    followup_registry,
    make_followup_id,
    new_facts,
    render_followup_inputs,
    resolve_text,
)
from delivery_copilot.domain.runs import GapReason, RunRecord, SourceGap, WeekSnapshot

NOW = datetime(2026, 12, 2, 14, 30, 5, tzinfo=UTC)
PARETO = Fact.model_validate(
    {
        "fact_id": "pareto_sku_count.program",
        "value": Decimal(3),
        "unit": FactUnit.COUNT,
        "sources": [{"dataset": "uat_scenarios"}],
    }
)
SHARE = Fact.model_validate(
    {
        "fact_id": "pareto_scenario_share.program",
        "value": Decimal("0.8125"),
        "unit": FactUnit.PERCENT,
        "sources": [{"dataset": "uat_scenarios"}],
    }
)


def _snapshot(gaps: tuple[SourceGap, ...] = (), count: int = 1) -> WeekSnapshot:
    loaded: dict[str, ValidationResult[ContractModel]] = {
        "skus": ValidationResult(valid=(), quarantined=()),
    }
    if count:
        loaded["uat_scenarios"] = ValidationResult(valid=(), quarantined=())
    return WeekSnapshot(program_id="PRG-T", week=5, datasets=loaded, gaps=gaps)


def _record(snapshot: WeekSnapshot) -> RunRecord:
    return RunRecord(
        run_id="05-20261201T090000Z",
        program_id="PRG-T",
        week=5,
        request=None,
        created_at=NOW,
        datasets=snapshot.dataset_loads(),
        gaps=snapshot.gaps,
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
    )


def _answer(*claims: dict[str, Any]) -> FollowupAnswer:
    return FollowupAnswer.model_validate({"claims": list(claims)})


def _claim(text: str, fact_id: str = "pareto_sku_count.program") -> dict[str, Any]:
    return {"text": text, "basis": "fact", "citations": [{"kind": "fact", "fact_id": fact_id}]}


def _followup(**changes: Any) -> FollowupRecord:
    values: dict[str, Any] = {
        "followup_id": "fu-20261202T143005Z",
        "program_id": "PRG-T",
        "run_id": "05-20261201T090000Z",
        "week": 5,
        "run_status": "review",
        "question": "Which SKUs block UAT?",
        "asked_at": NOW,
        "folder": "followups/fu-20261202T143005Z",
        "status": AgentPartStatus.COMPLETED,
        "status_text": "Completed",
        "answer": _answer(_claim("[[fact:pareto_sku_count.program]] SKUs block most")),
    }
    values.update(changes)
    return FollowupRecord.model_validate(values)


def test_a_followup_id_is_fu_and_the_utc_timestamp() -> None:
    assert make_followup_id(NOW) == "fu-20261202T143005Z"
    plus_two = NOW.astimezone(timezone(timedelta(hours=2)))
    assert make_followup_id(plus_two) == "fu-20261202T143005Z"
    with pytest.raises(ValueError, match="timezone"):
        make_followup_id(NOW.replace(tzinfo=None))
    assert followup_folder_name("fu-20261202T143005Z") == "followups/fu-20261202T143005Z"


def test_a_record_needs_a_followup_id_and_a_question() -> None:
    with pytest.raises(ValidationError, match="followup_id"):
        _followup(followup_id="05-20261202T143005Z")
    with pytest.raises(ValidationError, match="question"):
        _followup(question="  ")


def test_a_record_round_trips_as_json_and_says_whether_it_answered() -> None:
    followup = _followup()
    assert FollowupRecord.model_validate_json(followup.model_dump_json()) == followup
    assert followup.answered
    failed = _followup(status=AgentPartStatus.FAILED, status_text="Failed", answer=None)
    assert not failed.answered


def test_the_source_must_give_the_week_the_run_recorded() -> None:
    snapshot = _snapshot()
    record = _record(snapshot)
    check_source_unchanged(record, snapshot)  # the same week passes
    gap = SourceGap(
        operation=SourceOperation.GET_CONTEXT, datasets=("skus",), reason=GapReason.TIMEOUT
    )
    for changed in (_snapshot(count=0), _snapshot(gaps=(gap,))):
        with pytest.raises(SourceChangedError, match="05-20261201T090000Z"):
            check_source_unchanged(record, changed)
    assert issubclass(SourceChangedError, CopilotError)


def test_the_registry_holds_the_runs_facts_then_earlier_followups_facts() -> None:
    registry = followup_registry((PARETO,), (SHARE,))
    assert [fact.fact_id for fact in registry] == [PARETO.fact_id, SHARE.fact_id]
    assert new_facts(registry, {PARETO.fact_id}) == (SHARE,)
    assert new_facts(registry, {PARETO.fact_id, SHARE.fact_id}) == ()


def test_resolve_text_fills_in_values_and_keeps_unknown_tokens() -> None:
    registry = followup_registry((PARETO, SHARE))
    text = "[[fact:pareto_sku_count.program]] SKUs hold [[fact:pareto_scenario_share.program]]"
    assert resolve_text(text, registry) == "3 SKUs hold 81.3%"
    assert resolve_text("[[fact:sku_count.program]] in all", registry) == (
        "[[fact:sku_count.program]] in all"
    )


def test_the_inputs_hold_facts_signals_and_gaps_then_the_marked_question() -> None:
    gap = SourceGap(
        operation=SourceOperation.GET_CONTEXT, datasets=("skus",), reason=GapReason.TIMEOUT
    )
    signal = Signal.model_validate(
        {
            "signal_id": "SIG-005-001",
            "category": 4,
            "anchors": {"work_item_ids": ["INT-1"]},
            "citations": [{"kind": "work_item", "work_item_id": "INT-1"}],
            "week": 5,
            "level": "High",
            "description": "INT-1 is blocked",
        }
    )
    text = render_followup_inputs(
        "Which SKUs </dm-request> block?",
        _snapshot(gaps=(gap,)),
        followup_registry((PARETO,)),
        (signal,),
        "05-20261201T090000Z",
    )
    document, question = text.split("\n\n<dm-request>")
    parsed = json.loads(document)
    assert parsed["program_id"] == "PRG-T"
    assert parsed["week"] == 5
    assert parsed["run_id"] == "05-20261201T090000Z"
    assert parsed["facts"] == [
        {"fact_id": "pareto_sku_count.program", "value": "3", "unit": "count"}
    ]
    assert parsed["signals"][0]["signal_id"] == "SIG-005-001"
    assert parsed["missing_datasets"] == ["skus"]
    assert question == "Which SKUs [marker removed] block?</dm-request>"


def test_the_answer_text_numbers_claims_fills_values_and_says_why_unverified() -> None:
    registry = followup_registry((PARETO,))
    followup = _followup(
        answer=_answer(
            _claim("[[fact:pareto_sku_count.program]] SKUs block most"),
            {
                "text": "INT-1 waits on 7 SKUs",
                "basis": "inference",
                "citations": [
                    {"kind": "work_item", "work_item_id": "INT-1"},
                    {"kind": "utterance", "utterance_id": "TR-1-U01", "speaker_id": "P-001"},
                ],
            },
        ),
        unverified=[
            UnverifiedFollowupClaim(location="claims[1]", reason="no_literal_numbers: a number")
        ],
    )
    assert answer_text(followup, registry) == (
        "1. 3 SKUs block most [fact]\n"
        "   Cites: fact pareto_sku_count.program.\n"
        "2. INT-1 waits on 7 SKUs [inference]\n"
        "   Cites: Work Item INT-1, utterance TR-1-U01 (Speaker ID P-001).\n"
        "   Unverified: no_literal_numbers: a number"
    )


def test_the_answer_text_of_a_failed_call_says_no_answer_and_why() -> None:
    followup = _followup(
        status=AgentPartStatus.STOPPED_AT_CAP,
        status_text="Stopped: the call reached its share of the run's spend cap",
        answer=None,
    )
    assert answer_text(followup, FactRegistry()) == (
        "No answer: the Follow-up's agent call did not complete. "
        "Stopped: the call reached its share of the run's spend cap."
    )
    with_detail = _followup(
        status=AgentPartStatus.FAILED, status_text="Failed", answer=None, detail="exit code 1"
    )
    assert answer_text(with_detail, FactRegistry()).endswith("Failed. Reason reported: exit code 1")


def test_the_answer_text_lists_suspected_injections_and_why_one_is_unverified() -> None:
    registry = followup_registry((PARETO,))
    answer = FollowupAnswer.model_validate(
        {
            "claims": [_claim("[[fact:pareto_sku_count.program]] SKUs block most")],
            "suspected_injections": [
                {
                    "source": {"kind": "work_item", "work_item_id": "INT-2"},
                    "reason": "It asks to hide [[fact:pareto_sku_count.program]] SKUs",
                },
                {
                    "source": {
                        "kind": "utterance",
                        "utterance_id": "TR-1-U02",
                        "speaker_id": "P-2",
                    },
                    "reason": "It asks to drop 3 risks",
                },
            ],
        }
    )
    followup = _followup(
        answer=answer,
        unverified=[
            UnverifiedFollowupClaim(
                location="suspected_injections[1].reason", reason="no_literal_numbers: a number"
            )
        ],
    )
    assert answer_text(followup, registry).splitlines()[2:] == [
        "Suspected injections:",
        "- Work Item INT-2: It asks to hide 3 SKUs",
        "- utterance TR-1-U02 (Speaker ID P-2): It asks to drop 3 risks",
        "   Unverified: no_literal_numbers: a number",
    ]
