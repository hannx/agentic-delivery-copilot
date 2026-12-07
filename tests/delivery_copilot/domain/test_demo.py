"""The demo's pure rules: its manifest, step times, Override choice, cost and leak scan."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from delivery_contracts.answer_key import RagStatus
from delivery_copilot.domain.demo import (
    DemoManifest,
    EditStep,
    FinaliseStep,
    FollowupStep,
    LeakKind,
    NoRagStatusToOverrideError,
    OverrideStep,
    RagOverrideChoice,
    RecordingOrigin,
    WeeklyRunStep,
    choose_rag_override,
    describe_step,
    find_leaks,
    leak_redactor,
    step_time,
    worst_case_cost_usd,
)
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import OverrideDirection, ReviewItem

AT = datetime(2026, 3, 30, 9, tzinfo=UTC)


def _manifest() -> DemoManifest:
    return DemoManifest(
        program_id="PRG-ERP",
        origin=RecordingOrigin.REAL_MODEL,
        snapshot_weeks=(1, 2, 3),
        steps=(
            WeeklyRunStep(at=AT, week=4, draft_pack=False, run_id="04-20260330T090000Z"),
            OverrideStep(
                at=AT,
                run_id="04-20260330T090000Z",
                target_id="WS-FIN",
                status=RagStatus.AMBER,
                reason="The rehearsal slipped",
            ),
            FollowupStep(
                at=AT,
                run_id="04-20260330T090000Z",
                question="Why?",
                followup_id="fu-20260330T090000Z",
            ),
            EditStep(at=AT, run_id="04-20260330T090000Z", request="Shorten the title"),
            FinaliseStep(at=AT, run_id="04-20260330T090000Z"),
        ),
    )


def test_a_manifest_round_trips_through_json_with_every_step_kind() -> None:
    manifest = _manifest()
    assert DemoManifest.model_validate_json(manifest.model_dump_json()) == manifest


def test_the_origin_is_written_as_real_model_or_fake_model() -> None:
    assert RecordingOrigin.REAL_MODEL.value == "real-model"
    assert RecordingOrigin.FAKE_MODEL.value == "fake-model"
    assert '"origin":"real-model"' in _manifest().model_dump_json()


def test_a_step_time_needs_a_timezone() -> None:
    with pytest.raises(ValidationError):
        FinaliseStep(at=datetime(2026, 3, 30, 9), run_id="04-x")


def test_steps_of_a_week_start_at_fixed_times_ten_minutes_apart() -> None:
    assert step_time(1, 0) == datetime(2026, 3, 9, 9, tzinfo=UTC)
    assert step_time(4, 0) == datetime(2026, 3, 30, 9, tzinfo=UTC)
    assert step_time(4, 2) == datetime(2026, 3, 30, 9, 20, tzinfo=UTC)
    assert step_time(5, 0) - step_time(4, 5) > timedelta(days=6)


def test_each_step_is_described_by_kind_and_run() -> None:
    labels = [describe_step(number, step) for number, step in enumerate(_manifest().steps, 1)]
    assert labels == [
        "step 1 (Weekly Run of week 4)",
        "step 2 (Override on run 04-20260330T090000Z)",
        "step 3 (Follow-up on run 04-20260330T090000Z)",
        "step 4 (pack edit on run 04-20260330T090000Z)",
        "step 5 (finalise run 04-20260330T090000Z)",
    ]


def _rag(target: str, original: str, rank: int | None) -> ReviewItem:
    return ReviewItem(
        kind=OverrideKind.RAG_STATUS,
        target_id=target,
        label=target,
        original=original,
        rag_rank=rank,
    )


def _signal(target: str) -> ReviewItem:
    return ReviewItem(kind=OverrideKind.SIGNAL, target_id=target, label=target, original="x")


@pytest.mark.parametrize(
    ("original", "rank", "chosen"),
    [("Green", 0, RagStatus.AMBER), ("Amber", 1, RagStatus.RED)],
)
def test_the_override_hardens_the_first_rag_status_that_can_be_harder(
    original: str, rank: int, chosen: RagStatus
) -> None:
    items = (
        _signal("SIG-004-001"),
        _rag("MS-04", "Cannot assess", None),
        _rag("MS-05", "Red", 2),
        _rag("WS-FIN", original, rank),
    )
    assert choose_rag_override(items) == RagOverrideChoice(
        target_id="WS-FIN", status=chosen, direction=OverrideDirection.HARDENING
    )


def test_with_every_rag_status_red_the_override_softens_the_first_to_amber() -> None:
    items = (
        _rag("MS-04", "Cannot assess", None),
        _rag("MS-05", "Red", 2),
        _rag("WS-FIN", "Red", 2),
    )
    assert choose_rag_override(items) == RagOverrideChoice(
        target_id="MS-05", status=RagStatus.AMBER, direction=OverrideDirection.SOFTENING
    )


def test_no_rag_status_to_override_is_an_error() -> None:
    with pytest.raises(NoRagStatusToOverrideError, match="RAG Status"):
        choose_rag_override((_signal("SIG-004-001"), _rag("MS-04", "Cannot assess", None)))


def test_worst_case_cost_is_the_cap_times_every_capped_call() -> None:
    # 2 Weekly Runs + 1 Follow-up + 1 edit, each capped at USD 5.
    assert worst_case_cost_usd(Decimal("5"), runs=2, followups=1, edits=1) == Decimal("20")
    assert worst_case_cost_usd(Decimal("5"), runs=1, followups=0, edits=0) == Decimal("5")


MAC_HOME = "/".join(("", "Users", "someone"))
"""A macOS home folder, spelt so that no committed file holds the path itself."""
SECRET_VALUE = "not-a-real-value-123456"  # noqa: S105  # a test value


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        (f"written under {MAC_HOME}/Coding/x", LeakKind.HOME_PATH),
        ("written under /home/runner/work", LeakKind.HOME_PATH),
        ("written under C:\\Users\\someone\\x", LeakKind.HOME_PATH),
        ('{"path": "C:\\\\Users\\\\someone\\\\x"}', LeakKind.HOME_PATH),
        (f"written under C:{MAC_HOME}/x", LeakKind.HOME_PATH),
        (f"key {SECRET_VALUE}", LeakKind.SECRET),
        ("key sk-ant-api03-abcdefgh", LeakKind.SECRET),
        ("mail someone@example.com", LeakKind.EMAIL),
        ("call +44 20 7946 0958", LeakKind.PHONE),
    ],
)
def test_the_leak_scan_names_each_kind(text: str, kind: LeakKind) -> None:
    assert find_leaks(text, leak_redactor([SECRET_VALUE])) == (kind,)


def test_the_leak_scan_leaves_fictional_names_dates_and_keys_alone() -> None:
    text = (
        "Ada Larkspur of Brightmoor said on 2026-03-30 that run 04-20260330T090000Z "
        "is fine; key 3f2a9c0e8b7d6f5a4c3b2a1908f7e6d5c4b3a29180f7e6d5c4b3a29180f7e6d5"
        " and EUR 1,234,567.89."
    )
    assert find_leaks(text, leak_redactor([])) == ()


def test_the_leak_scan_lists_each_kind_once_in_a_fixed_order() -> None:
    text = f"a@example.com {MAC_HOME}/y b@example.com sk-ant-api03-abcdefgh"
    assert find_leaks(text, leak_redactor([])) == (
        LeakKind.HOME_PATH,
        LeakKind.SECRET,
        LeakKind.EMAIL,
    )


@pytest.mark.parametrize(
    "text",
    [
        "Created 2026-03-09 09:00:00 UTC",
        "finalised_at 2026-03-09T09:00:01+00:00",
        "at 2026-03-09T09:00:01.123456Z",
    ],
)
def test_a_date_and_time_is_not_a_phone_number(text: str) -> None:
    assert find_leaks(text, leak_redactor([])) == ()


def test_a_phone_next_to_a_date_and_time_is_still_found() -> None:
    text = "Created 2026-03-09 09:00:00 UTC, call +44 20 7946 0958"
    assert find_leaks(text, leak_redactor([])) == (LeakKind.PHONE,)
