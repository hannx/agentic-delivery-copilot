"""The boundary validator splits a raw batch into models and quarantined records (NFR-5, AD-8)."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from typing import Any

import pytest

from delivery_contracts.boundary import QuarantinedRecord, validate_records
from delivery_contracts.context import UatScenario
from delivery_contracts.finance import Contract
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem

SOURCE = "work_items.json"


def _work_item(work_item_id: str = "INT-402", **overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "work_item_id": work_item_id,
        "workstream_id": "WS-INT",
        "title": "Customer master interface",
        "type": "Story",
        "severity": "Medium",
        "owner_role": "Integration Developer",
        "owner_id": "P-007",
        "estimate_hours": "40",
        "logged_hours": [{"week": 1, "person_id": "P-007", "hours": "12.5"}],
        "status_history": [{"status": "To Do", "changed_at": "2026-03-02T09:00:00+01:00"}],
        "created_at": "2026-03-02T09:00:00+01:00",
        "baseline_start": "2026-03-02",
        "baseline_due": "2026-03-20",
        "current_start": "2026-03-02",
        "current_due": "2026-03-20",
        "acceptance_criteria": ["Customer records sync nightly"],
        "requirement_links": ["FR-12"],
        "dependency_ids": [],
        "on_critical_path": False,
    }
    return record | overrides


def _without(record: dict[str, Any], field: str) -> dict[str, Any]:
    return {key: value for key, value in record.items() if key != field}


def test_all_valid_records_become_models() -> None:
    raw = [_work_item("INT-401"), _work_item("INT-402"), _work_item("INT-403")]

    result = validate_records(WorkItem, raw, source=SOURCE)

    assert [item.work_item_id for item in result.valid] == ["INT-401", "INT-402", "INT-403"]
    assert all(isinstance(item, WorkItem) for item in result.valid)
    assert result.quarantined == ()
    assert (result.total_count, result.valid_count, result.quarantined_count) == (3, 3, 0)


def test_missing_required_field_is_quarantined_with_field_and_reason() -> None:
    raw = [_work_item("INT-401"), _without(_work_item("INT-402"), "workstream_id")]

    result = validate_records(WorkItem, raw, source=SOURCE)

    assert result.valid_count == 1
    (record,) = result.quarantined
    assert record == QuarantinedRecord(
        index=1, source=SOURCE, reasons=record.reasons, record=raw[1]
    )
    assert any("workstream_id" in reason and "missing" in reason for reason in record.reasons)


def test_wrong_type_is_quarantined_with_field_path() -> None:
    result = validate_records(WorkItem, [_work_item(logged_hours="lots")], source=SOURCE)

    (record,) = result.quarantined
    assert any(reason.startswith("logged_hours") for reason in record.reasons)


def test_negative_weekly_hours_are_quarantined_naming_the_hours_field() -> None:
    raw = [_work_item(logged_hours=[{"week": 2, "person_id": "P-007", "hours": -4}])]

    result = validate_records(WorkItem, raw, source=SOURCE)

    (record,) = result.quarantined
    assert any(reason.startswith("logged_hours.0.hours") for reason in record.reasons)


@pytest.mark.parametrize("raw_record", ["INT-402", None, 42, ["INT-402"]])
def test_non_mapping_record_is_quarantined_as_not_an_object(raw_record: object) -> None:
    result = validate_records(WorkItem, [raw_record], source=SOURCE)

    (record,) = result.quarantined
    assert record.index == 0
    assert any("not an object" in reason for reason in record.reasons)


def test_naive_status_change_datetime_is_quarantined() -> None:
    history = [{"status": "To Do", "changed_at": "2026-03-02T09:00:00"}]

    result = validate_records(WorkItem, [_work_item(status_history=history)], source=SOURCE)

    (record,) = result.quarantined
    assert any(reason.startswith("status_history.0.changed_at") for reason in record.reasons)


def test_id_with_leading_space_or_empty_is_quarantined_and_valid_id_kept() -> None:
    raw = [_work_item("INT-402"), _work_item(" INT-402"), _work_item("")]

    result = validate_records(WorkItem, raw, source=SOURCE)

    assert [item.work_item_id for item in result.valid] == ["INT-402"]
    assert [record.index for record in result.quarantined] == [1, 2]


def test_counts_always_add_up_to_batch_size() -> None:
    raw: list[object] = [_work_item("INT-401"), None, _work_item(logged_hours="lots"), "x"]

    result = validate_records(WorkItem, raw, source=SOURCE)

    assert result.total_count == 4
    assert result.valid_count + result.quarantined_count == result.total_count
    assert [record.index for record in result.quarantined] == [1, 2, 3]
    assert all(record.source == SOURCE for record in result.quarantined)


def test_empty_batch_gives_zero_counts() -> None:
    result = validate_records(WorkItem, [], source=SOURCE)
    assert (result.total_count, result.valid_count, result.quarantined_count) == (0, 0, 0)


def test_each_quarantined_record_logs_one_warning_without_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    private_title = "Fictional Private Title Text"
    raw = [
        _without(_work_item(title=private_title), "workstream_id"),
        _work_item(owner_id=" leaked-owner", title=private_title),
    ]

    with caplog.at_level(logging.WARNING, logger="delivery_contracts.boundary"):
        result = validate_records(WorkItem, raw, source=SOURCE)

    warnings = [rec for rec in caplog.records if "record_index" in rec.__dict__]
    assert len(warnings) == 2
    assert all(rec.levelno == logging.WARNING for rec in warnings)
    text = " ".join(rec.getMessage() for rec in warnings)
    reasons = " ".join(" ".join(record.reasons) for record in result.quarantined)
    for leaked in (private_title, "leaked-owner"):
        assert leaked not in text
        assert leaked not in reasons
    assert "workstream_id" in text
    assert SOURCE in text


def test_fr2_business_defects_are_valid_records() -> None:
    raw = [
        # Duplicate pair: same content under two IDs.
        _work_item("INT-410"),
        _work_item("INT-411"),
        # Missing Estimate.
        _without(_work_item("INT-412"), "estimate_hours"),
        # Due date already in the past at creation.
        _work_item("INT-413", created_at="2026-04-01T09:00:00+02:00", current_due="2026-03-20"),
        # Hours logged after the Work Item was closed.
        _work_item(
            "INT-414",
            status_history=[
                {"status": "To Do", "changed_at": "2026-03-02T09:00:00+01:00"},
                {"status": "Done", "changed_at": "2026-03-06T17:00:00+01:00"},
            ],
            logged_hours=[
                {"week": 1, "person_id": "P-007", "hours": "8"},
                {"week": 3, "person_id": "P-007", "hours": "6"},
            ],
        ),
        # Hours on the wrong Work Item: a person outside the owner's role books time.
        _work_item("INT-415", logged_hours=[{"week": 2, "person_id": "P-099", "hours": "5"}]),
    ]

    result = validate_records(WorkItem, raw, source=SOURCE)

    assert result.quarantined == ()
    assert result.valid_count == 6
    assert result.valid[2].estimate_hours is None


@pytest.mark.parametrize("bad_source", ["", "   "])
def test_blank_source_is_rejected_before_any_record_is_read(bad_source: str) -> None:
    def records() -> Iterator[object]:
        raise AssertionError("records must not be read")
        yield  # pragma: no cover

    with pytest.raises(ValueError, match="source"):
        validate_records(WorkItem, records(), source=bad_source)


def test_unknown_key_name_is_kept_out_of_reasons_and_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    unknown_key = "fictional_private_key_name"
    nested = [{"week": 1, "person_id": "P-007", "hours": "1", unknown_key: "x"}]
    raw = [_work_item(**{unknown_key: "x"}), _work_item(logged_hours=nested)]

    with caplog.at_level(logging.WARNING, logger="delivery_contracts.boundary"):
        result = validate_records(WorkItem, raw, source=SOURCE)

    reasons = [reason for record in result.quarantined for reason in record.reasons]
    assert reasons[0].startswith("<unknown field>: extra_forbidden")
    assert reasons[1].startswith("logged_hours.0.<unknown field>: extra_forbidden")
    logged = " ".join(rec.getMessage() for rec in caplog.records)
    assert unknown_key not in " ".join(reasons)
    assert unknown_key not in logged


def test_quarantined_record_keeps_raw_record_out_of_repr() -> None:
    raw_record = _without(_work_item(title="Fictional Private Title Text"), "workstream_id")

    (record,) = validate_records(WorkItem, [raw_record], source=SOURCE).quarantined

    assert record.record is raw_record
    assert "Fictional Private Title Text" not in repr(record)


def test_two_records_with_the_same_id_are_both_valid() -> None:
    result = validate_records(
        WorkItem, [_work_item("INT-402"), _work_item("INT-402")], source=SOURCE
    )
    assert result.valid_count == 2
    assert result.quarantined == ()


def test_transcript_model_rule_message_reaches_the_reasons() -> None:
    transcript = {
        "transcript_id": "TR-W01",
        "week": 1,
        "held_at": "2026-03-04T10:00:00+01:00",
        "participants": [{"speaker_id": "SPK-01", "role": "Delivery Manager"}],
        "utterances": [{"utterance_id": "U-1", "speaker_id": "SPK-99", "text": "Fictional words"}],
    }

    result = validate_records(Transcript, [transcript], source="transcripts.json")

    (record,) = result.quarantined
    assert any(
        reason.startswith("<record>") and "participant" in reason for reason in record.reasons
    )
    assert not any("Fictional words" in reason for reason in record.reasons)


def test_uat_scenario_model_rule_message_reaches_the_reasons() -> None:
    scenario = {
        "scenario_id": "UAT-014",
        "title": "Order to cash",
        "blocking_sku_ids": ["SKU-1001"],
        "primary_blocking_sku_id": "SKU-1002",
    }

    result = validate_records(UatScenario, [scenario], source="uat.json")

    (record,) = result.quarantined
    assert any("primary blocking SKU" in reason for reason in record.reasons)


def test_warning_carries_structured_extra_fields(caplog: pytest.LogCaptureFixture) -> None:
    raw = [_work_item("INT-401"), _without(_work_item("INT-402"), "workstream_id")]

    with caplog.at_level(logging.WARNING, logger="delivery_contracts.boundary"):
        result = validate_records(WorkItem, raw, source=SOURCE)

    (log_record,) = [rec for rec in caplog.records if "record_index" in rec.__dict__]
    assert log_record.__dict__["source"] == SOURCE
    assert log_record.__dict__["record_index"] == 1
    assert log_record.__dict__["reasons"] == result.quarantined[0].reasons


def test_quarantined_record_dump_leaves_out_the_raw_record() -> None:
    raw_record = _without(_work_item(title="Fictional Private Title Text"), "workstream_id")

    (record,) = validate_records(WorkItem, [raw_record], source=SOURCE).quarantined

    assert "record" not in record.model_dump()
    assert "Fictional Private Title Text" not in record.model_dump_json()


def test_non_string_key_is_masked_in_reasons_and_logs(caplog: pytest.LogCaptureFixture) -> None:
    raw = [_work_item() | {("fictional", 4021): "x"}]

    with caplog.at_level(logging.WARNING, logger="delivery_contracts.boundary"):
        result = validate_records(WorkItem, raw, source=SOURCE)

    (record,) = result.quarantined
    assert record.reasons == ("<unknown field>: invalid_key - Keys should be strings",)
    logged = " ".join(rec.getMessage() for rec in caplog.records)
    for leaked in ("fictional", "4021"):
        assert leaked not in " ".join(record.reasons)
        assert leaked not in logged


def _summary(caplog: pytest.LogCaptureFixture) -> logging.LogRecord:
    (summary,) = [rec for rec in caplog.records if "total_count" in rec.__dict__]
    return summary


def test_batch_summary_is_logged_at_info_when_nothing_is_quarantined(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="delivery_contracts.boundary"):
        validate_records(WorkItem, [_work_item("INT-401"), _work_item("INT-402")], source=SOURCE)

    summary = _summary(caplog)
    assert summary.levelno == logging.INFO
    assert summary.__dict__["source"] == SOURCE
    assert (
        summary.__dict__["total_count"],
        summary.__dict__["valid_count"],
        summary.__dict__["quarantined_count"],
    ) == (2, 2, 0)


def test_batch_summary_is_logged_at_warning_when_records_are_quarantined(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.INFO, logger="delivery_contracts.boundary"):
        validate_records(WorkItem, [_work_item("INT-401"), None, "x"], source=SOURCE)

    summary = _summary(caplog)
    assert summary.levelno == logging.WARNING
    assert (
        summary.__dict__["total_count"],
        summary.__dict__["valid_count"],
        summary.__dict__["quarantined_count"],
    ) == (3, 1, 2)


def test_contract_with_float_money_is_quarantined() -> None:
    contract = {
        "contract_id": "CTR-01",
        "program_id": "PRG-01",
        "contract_value": 1000.5,
        "currency": "EUR",
        "planned_margin": "100.00",
        "signed_on": "2026-02-15",
    }

    result = validate_records(Contract, [contract], source="contract.json")

    (record,) = result.quarantined
    assert any(reason.startswith("contract_value") for reason in record.reasons)
    assert not any("1000.5" in reason for reason in record.reasons)
