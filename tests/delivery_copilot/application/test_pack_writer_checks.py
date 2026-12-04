"""The checked Pack writer: client-safe and number checks, revise at most twice (Story 5.5)."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from decimal import Decimal

import anyio
import pytest
from pydantic import BaseModel
from sample_pack_checks import (
    LEAK_NOTE,
    RECORDED_AT,
    RUN_ID,
    FixedClock,
    MemoryErrorLog,
    leak_inputs,
    leaky_core_output,
)
from sample_pack_draft import sample_core_output, sample_rest_output

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_writer import PackCoreOutput, PackRestOutput
from delivery_contracts.steerco_pack import PreviousAction
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.application.pack_writer import (
    CHECKED_CALLS,
    CODE_NOTE,
    PACK_REVISION_PROMPT,
    build_pack_core_request,
    build_pack_revision_request,
    write_checked_steerco_pack,
    write_steerco_pack,
)
from delivery_copilot.domain.claim_checks import ClaimRecords, SpokenText
from delivery_copilot.domain.client_safe import CLIENT_SAFE
from delivery_copilot.domain.errors import StateError
from delivery_copilot.domain.pack_checks import UNVERIFIED, CheckedPackDraft
from delivery_copilot.domain.pack_draft import PackDraft
from delivery_copilot.domain.pack_revision import PACK_REVISION_OPEN
from delivery_copilot.domain.pack_writer_inputs import PackWriterInputs
from delivery_copilot.ports.llm import LLMCallError, ReplayMissError

CAP = Decimal("3.00")
LEAK_LOCATION = "notes.risks[0]"


def _llm(*outputs: BaseModel | BaseException) -> FakeLLM:
    return FakeLLM({AgentRole.PACK_WRITER: list(outputs)})


def _write(
    llm: FakeLLM,
    error_log: MemoryErrorLog | None = None,
    inputs: PackWriterInputs | None = None,
    *,
    core_only: bool = False,
    records: ClaimRecords | None = None,
) -> CheckedPackDraft:
    async def write() -> CheckedPackDraft:
        return await write_checked_steerco_pack(
            llm,
            inputs or leak_inputs(),
            error_log=MemoryErrorLog() if error_log is None else error_log,
            clock=FixedClock(),
            run_id=RUN_ID,
            core_only=core_only,
            max_budget_usd=CAP,
            records=records,
        )

    return anyio.run(write)


def _leaky_rest() -> PackRestOutput:
    rest = sample_rest_output()
    return rest.model_copy(
        update={"notes": rest.notes.model_copy(update={"budget": ("The CPI is fine.",)})}
    )


# --- a clean draft ---


def test_a_clean_pack_passes_with_one_call_per_part_and_no_entries() -> None:
    llm, log = _llm(sample_core_output(), sample_rest_output()), MemoryErrorLog()
    checked = _write(llm, log)
    assert checked.passed
    assert checked.attempts == ((),)
    assert checked.revisions == 0
    assert len(llm.requests) == 2
    assert log.entries == []

    async def unchecked() -> PackDraft:
        return await write_steerco_pack(
            _llm(sample_core_output(), sample_rest_output()), leak_inputs()
        )

    assert checked.draft == anyio.run(unchecked)


def test_the_cap_covers_the_draft_and_both_revision_rounds() -> None:
    assert CHECKED_CALLS == 6
    leaky = leaky_core_output()
    llm = _llm(leaky, sample_rest_output(), leaky, leaky)
    _write(llm)
    assert [request.max_budget_usd for request in llm.requests] == [CAP / 6] * 4


# --- the seeded leak (acceptance criterion 1) ---


def test_a_stubborn_margin_leak_is_revised_twice_then_kept_unverified_with_entries() -> None:
    leaky = leaky_core_output()
    llm, log = _llm(leaky, sample_rest_output(), leaky, leaky), MemoryErrorLog()
    checked = _write(llm, log)

    assert [r.output_schema for r in llm.requests] == [
        PackCoreOutput,
        PackRestOutput,
        PackCoreOutput,
        PackCoreOutput,
    ]
    revision = llm.requests[2]
    assert revision.system_prompt.endswith(load_prompt(PACK_REVISION_PROMPT))
    block = revision.user_prompt.split(PACK_REVISION_OPEN, 1)[1]
    assert '"attempt": 2' in block
    assert f'"location": "{LEAK_LOCATION}"' in block
    assert '"attempt": 3' in llm.requests[3].user_prompt

    assert checked.revisions == 2
    assert not checked.passed
    assert [[(f.location, f.result.check) for f in a] for a in checked.attempts] == [
        [(LEAK_LOCATION, CLIENT_SAFE)]
    ] * 3
    assert any(LEAK_NOTE in notes.sentences for notes in checked.draft.notes)
    item = checked.draft.open_items[-1]
    assert item.location == LEAK_LOCATION
    assert item.text.startswith(
        f"{UNVERIFIED}: failed {CLIENT_SAFE} (still failing after 2 revisions): {LEAK_LOCATION}: "
    )

    assert [entry.error_type for entry in log.entries] == [ErrorType.INTERNAL_FINANCIAL_LEAK] * 3
    assert [entry.detail.split(":", 1)[0] for entry in log.entries] == [
        f"Pack writer attempt {attempt}" for attempt in (1, 2, 3)
    ]
    entry = log.entries[0]
    assert entry == ErrorLogEntry(
        program_id="PRG-ERP",
        run_id=RUN_ID,
        error_type=ErrorType.INTERNAL_FINANCIAL_LEAK,
        found_by=CLIENT_SAFE,
        caught_by=CaughtBy.CHECK,
        detail=entry.detail,
        recorded_at=RECORDED_AT,
    )
    assert "margin_vs_plan.total" in entry.detail
    assert "internal term 'margin'" in entry.detail


def test_a_leak_fixed_on_revision_passes_with_entries_only_for_attempt_one() -> None:
    llm, log = (
        _llm(leaky_core_output(), sample_rest_output(), sample_core_output()),
        MemoryErrorLog(),
    )
    checked = _write(llm, log)
    assert checked.passed
    assert checked.revisions == 1
    assert len(checked.attempts) == 2
    assert len(log.entries) == 1
    assert log.entries[0].detail.startswith("Pack writer attempt 1: ")
    assert not any(item.text.startswith(UNVERIFIED) for item in checked.draft.open_items)
    assert all(LEAK_NOTE not in notes.sentences for notes in checked.draft.notes)


def test_a_rest_failure_goes_back_to_the_rest_call_with_the_core() -> None:
    llm = _llm(sample_core_output(), _leaky_rest(), sample_rest_output())
    checked = _write(llm)
    assert checked.passed
    revision = llm.requests[2]
    assert revision.output_schema is PackRestOutput
    document = json.loads(revision.user_prompt.split(f"\n\n{PACK_REVISION_OPEN}", 1)[0])
    assert document["core"] == sample_core_output().model_dump(mode="json")
    assert '"location": "notes.budget[0]"' in revision.user_prompt


def test_core_only_revises_the_core_alone() -> None:
    llm = _llm(leaky_core_output(), sample_core_output())
    checked = _write(llm, core_only=True)
    assert checked.passed
    assert [r.output_schema for r in llm.requests] == [PackCoreOutput, PackCoreOutput]


# --- what cannot be revised ---


def test_a_failing_revision_call_stops_the_loop_and_keeps_the_text_unverified(
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm, log = (
        _llm(leaky_core_output(), sample_rest_output(), LLMCallError("down")),
        MemoryErrorLog(),
    )
    with caplog.at_level(logging.WARNING):
        checked = _write(llm, log)
    assert checked.revisions == 0
    assert checked.note == "not revised further: the revision call failed (LLMCallError)"
    assert f"({checked.note}): " in checked.draft.open_items[-1].text
    assert [entry.error_type for entry in log.entries] == [
        ErrorType.INTERNAL_FINANCIAL_LEAK,
        ErrorType.AGENT_CALL_FAILED,
    ]
    assert log.entries[-1].detail == "Pack writer revision call failed: LLMCallError"
    assert log.entries[-1].run_id == RUN_ID
    assert any("revision" in record.getMessage() for record in caplog.records)


def test_a_replay_miss_on_a_revision_propagates() -> None:
    llm = _llm(
        leaky_core_output(), sample_rest_output(), ReplayMissError(AgentRole.PACK_WRITER, "k")
    )
    with pytest.raises(ReplayMissError):
        _write(llm)


def test_code_written_text_is_never_sent_to_the_model_but_kept_unverified() -> None:
    action = PreviousAction(
        description="Agree the contingency drawdown", due_date=RECORDED_AT.date()
    )
    inputs = replace(leak_inputs(), previous_actions=(action,))
    llm, log = _llm(sample_core_output(), sample_rest_output()), MemoryErrorLog()
    checked = _write(llm, log, inputs)
    assert len(llm.requests) == 2
    assert checked.revisions == 0
    item = checked.draft.open_items[-1]
    assert item.location == "previous_actions[0].description"
    assert item.text.startswith(f"{UNVERIFIED}: failed {CLIENT_SAFE} ({CODE_NOTE}): ")
    assert "internal term 'contingency'" in item.text
    assert [entry.error_type for entry in log.entries] == [ErrorType.INTERNAL_FINANCIAL_LEAK]


def test_an_error_log_that_cannot_be_written_is_logged_not_raised(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class _Broken(MemoryErrorLog):
        def record_error(self, entry: ErrorLogEntry) -> None:
            raise StateError("disk full at /somewhere")

    llm = _llm(leaky_core_output(), sample_rest_output(), sample_core_output())
    with caplog.at_level(logging.ERROR):
        checked = _write(llm, _Broken())
    assert checked.passed
    assert any("Error Log" in record.getMessage() for record in caplog.records)
    assert not any("/somewhere" in record.getMessage() for record in caplog.records)


def test_a_failing_rest_call_writes_one_entry_with_the_runs_id_and_the_reason() -> None:
    llm, log = _llm(sample_core_output(), LLMCallError("x", detail="exit 1")), MemoryErrorLog()
    checked = _write(llm, log)
    assert checked.draft.cut_slides
    [entry] = log.entries
    assert (entry.error_type, entry.run_id) == (ErrorType.AGENT_CALL_FAILED, RUN_ID)
    assert entry.detail == "Pack writer rest call failed: exit 1"


def test_with_the_runs_records_a_wrong_citation_goes_back_to_the_pack_writer() -> None:
    core = sample_core_output()
    records = ClaimRecords(
        utterances={"TR-07-3-U06": SpokenText("SPK-01", ("hello",))},
        work_items={"WI-142": ()},  # WI-207 is no Work Item of the run
        registry=leak_inputs().registry,
        change_request_ids=frozenset({"CR-007"}),
    )
    llm = _llm(core, sample_rest_output(), core, core)
    checked = _write(llm, records=records)
    assert {f.result.check for f in checked.unverified} == {"citations_exist"}
    assert '"check": "citations_exist"' in llm.requests[2].user_prompt
    assert all(f"{f.location}: cites" in f.result.detail for f in checked.unverified)


# --- the revision request ---


def test_the_revision_request_is_the_parts_request_plus_the_rule_and_the_block() -> None:
    request = build_pack_core_request(leak_inputs(), max_budget_usd=Decimal("0.5"))
    revision = build_pack_revision_request(request, sample_core_output(), (), attempt=2)
    assert revision.role is AgentRole.PACK_WRITER
    assert revision.output_schema is PackCoreOutput
    assert revision.max_budget_usd == Decimal("0.5")
    assert revision.system_prompt.startswith(request.system_prompt.rstrip())
    assert revision.user_prompt.startswith(request.user_prompt.rstrip())
    assert revision.user_prompt.endswith("</pack-revision>")


def test_when_both_parts_fail_the_rest_revision_gets_the_revised_core() -> None:
    llm = _llm(leaky_core_output(), _leaky_rest(), sample_core_output(), sample_rest_output())
    checked = _write(llm)
    assert checked.passed
    assert [r.output_schema for r in llm.requests] == [
        PackCoreOutput,
        PackRestOutput,
        PackCoreOutput,
        PackRestOutput,
    ]
    document = json.loads(llm.requests[3].user_prompt.split(f"\n\n{PACK_REVISION_OPEN}", 1)[0])
    assert document["core"] == sample_core_output().model_dump(mode="json")


def test_a_failing_rest_revision_keeps_the_revised_core_and_checks_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm, log = (
        _llm(leaky_core_output(), _leaky_rest(), sample_core_output(), LLMCallError("down")),
        MemoryErrorLog(),
    )
    with caplog.at_level(logging.WARNING):
        checked = _write(llm, log)
    assert len(llm.requests) == 4
    assert checked.revisions == 1
    assert checked.note == "not revised further: the revision call failed (LLMCallError)"
    assert all(LEAK_NOTE not in notes.sentences for notes in checked.draft.notes)
    assert [f.location for f in checked.unverified] == ["notes.budget[0]"]
    assert [e.detail.split(":", 1)[0] for e in log.entries] == [
        "Pack writer attempt 1",
        "Pack writer attempt 1",
        "Pack writer revision call failed",
        "Pack writer attempt 2",
    ]
    unverified_logs = [r for r in caplog.records if "unverified text blocks" in r.getMessage()]
    assert len(unverified_logs) == 1
    assert unverified_logs[0].program_id == "PRG-ERP"  # type: ignore[attr-defined]  # set by extra
    assert "1 unverified text blocks after 1 revisions" in unverified_logs[0].getMessage()


def test_a_passing_draft_logs_no_unverified_warning(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING):
        _write(_llm(sample_core_output(), sample_rest_output()))
    assert not any("unverified" in record.getMessage() for record in caplog.records)
