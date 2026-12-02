"""A miss the DM reports is validated into one typed command and checked against the run."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.error_log import CaughtBy, ErrorType
from delivery_contracts.facts import Fact, FactUnit, SourceReference
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.signals import Signal, WorkItemCitation
from delivery_copilot.domain.errors import (
    InvalidMissReportError,
    MissingNoteError,
    UnknownMissItemError,
)
from delivery_copilot.domain.history import SignalStatus, StoredRun, TrackedSignal
from delivery_copilot.domain.miss_reports import (
    REPORTABLE_ERROR_TYPES,
    ReportMissCommand,
    known_items,
    missed_error_entry,
    parse_report_miss_command,
    require_known_item,
)
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import ReviewItem
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot

RUN = "05-20261201T090508Z"
RECORDED = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)


def _raw(**overrides: object) -> dict[str, object]:
    raw: dict[str, object] = {
        "run_id": RUN,
        "error_type": "wrong_speaker",
        "item_id": "TR-05-2-U02",
        "note": "The vendor said it, not the client",
    }
    raw.update(overrides)
    return raw


def test_the_reportable_types_are_the_ad17_types_and_the_person_checks() -> None:
    assert [error_type.value for error_type in REPORTABLE_ERROR_TYPES] == [
        "wrong_citation",
        "wrong_speaker",
        "unsupported_claim",
        "internal_financial_leak",
        "number_mismatch",
        "injection_suspected",
        "data_defect_missed",
        "person_named",
        "person_evaluated",
    ]


def test_a_report_is_parsed_into_one_typed_command() -> None:
    assert parse_report_miss_command(_raw()) == ReportMissCommand(
        run_id=RUN,
        error_type=ErrorType.WRONG_SPEAKER,
        item_id="TR-05-2-U02",
        note="The vendor said it, not the client",
    )


@pytest.mark.parametrize("note", [None, "", "   ", "\n", 7])
def test_a_missing_or_blank_note_is_refused_first(note: object) -> None:
    raw = _raw(note=note, error_type="typo")
    if note is None:
        del raw["note"]
    with pytest.raises(MissingNoteError, match="needs a note"):
        parse_report_miss_command(raw)


@pytest.mark.parametrize(
    "error_type", ["typo", "budget_exhausted", "tool_not_allowed", "agent_call_failed", None]
)
def test_a_type_a_person_does_not_report_is_refused_listing_the_reportable_ones(
    error_type: object,
) -> None:
    with pytest.raises(InvalidMissReportError) as caught:
        parse_report_miss_command(_raw(error_type=error_type))
    message = str(caught.value)
    assert "wrong_citation" in message
    assert "person_evaluated" in message
    assert "budget_exhausted, " not in message
    assert message.endswith("nothing was recorded")


def test_a_reportable_type_is_still_checked_on_the_command_itself() -> None:
    with pytest.raises(ValueError, match="not one a person reports"):
        ReportMissCommand(
            run_id=RUN, error_type=ErrorType.BUDGET_EXHAUSTED, item_id="X-1", note="n"
        )


@pytest.mark.parametrize(("field", "value"), [("run_id", "../escape"), ("item_id", "two words")])
def test_other_invalid_fields_are_named_without_their_value(field: str, value: str) -> None:
    with pytest.raises(InvalidMissReportError) as caught:
        parse_report_miss_command(_raw(**{field: value}))
    assert field in str(caught.value)
    assert value not in str(caught.value)


class _WorkItem(ContractModel):
    work_item_id: str


def _record() -> RunRecord:
    return RunRecord(
        run_id=RUN,
        program_id="PRG-ERP",
        week=5,
        request=None,
        created_at=RECORDED - timedelta(days=1),
        datasets=(),
        gaps=(),
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
    )


def _stored() -> StoredRun:
    signal = Signal(
        signal_id="SIG-005-001",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(work_item_ids=("FIN-484",)),
        citations=(WorkItemCitation(work_item_id="FIN-484"),),
        week=5,
        level=RiskLevel.LOW,
        description="Duplicate Work Items",
    )
    fact = Fact.model_validate(
        {
            "fact_id": "margin_vs_plan.program",
            "value": Decimal("-1.5"),
            "unit": FactUnit.MONEY,
            "currency": "EUR",
            "sources": (SourceReference(dataset="contract"),),
        }
    )
    return StoredRun(
        record=_record(),
        previous_run_id=None,
        signals=(TrackedSignal(signal, SignalStatus.NEW),),
        figures=(),
        finalised_at=None,
        facts=(fact,),
    )


def _snapshot() -> WeekSnapshot:
    items = ValidationResult[ContractModel](
        valid=(_WorkItem(work_item_id="FIN-484"),), quarantined=()
    )
    return WeekSnapshot(program_id="PRG-ERP", week=5, datasets={"work_items": items}, gaps=())


REVIEW = (
    ReviewItem(
        kind=OverrideKind.RAG_STATUS,
        target_id="WS-FIN",
        label="Workstream WS-FIN",
        original="Green",
        rag_rank=0,
    ),
)


def test_known_items_are_the_weeks_records_signals_review_items_and_facts() -> None:
    known = known_items(_snapshot(), _stored(), REVIEW)
    assert known == {"FIN-484", "SIG-005-001", "WS-FIN", "margin_vs_plan.program"}
    assert "WI-NOPE" not in known


def test_facts_added_by_the_runs_followups_are_known_items() -> None:
    known = known_items(_snapshot(), _stored(), REVIEW, ("pareto_sku_count.program",))
    assert "pareto_sku_count.program" in known
    assert "pareto_sku_count.program" not in known_items(_snapshot(), _stored(), REVIEW)


def test_an_unknown_item_is_refused_naming_the_run() -> None:
    with pytest.raises(UnknownMissItemError) as caught:
        require_known_item("WI-NOPE", RUN, frozenset({"WS-FIN"}))
    assert str(caught.value) == (
        f"WI-NOPE is not a record, Signal, Review Item or fact of run {RUN}; nothing was recorded"
    )
    require_known_item("WS-FIN", RUN, frozenset({"WS-FIN"}))


def test_the_entry_is_caught_by_a_person_found_by_the_dm_role_with_her_note() -> None:
    command = parse_report_miss_command(_raw())
    local = RECORDED.astimezone(timezone(timedelta(hours=2)))
    entry = missed_error_entry(command, "PRG-ERP", local)
    assert entry.program_id == "PRG-ERP"
    assert entry.run_id == RUN
    assert entry.error_type is ErrorType.WRONG_SPEAKER
    assert entry.source_refs == ("TR-05-2-U02",)
    assert entry.found_by == "Delivery Manager"
    assert entry.caught_by is CaughtBy.PERSON
    assert entry.note == "The vendor said it, not the client"
    assert entry.recorded_at == RECORDED
    assert entry.recorded_at.tzinfo is UTC
    assert entry.detail == (
        "The Delivery Manager reported a wrong_speaker on TR-05-2-U02 that the checks missed"
    )
    assert "vendor" not in entry.detail
