"""Answer key: computed detection weeks, findings, RAG Status, finance and the written file."""

from __future__ import annotations

import json
import random
from dataclasses import replace
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.answer_key import (
    AnswerKey,
    CRSourceType,
    DataDefectType,
    RagStatus,
    RagSubjectType,
    RiskLevel,
    SignalCategory,
)
from mcp_delivery_data.answer_key_writer import (
    ANSWER_KEY_FILE,
    StorylineNotDetectedError,
    build_answer_key,
    weekly_answer_key,
    write_answer_key,
)
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.detection import workstream_burn
from mcp_delivery_data.expected_findings import UtteranceNotFoundError
from mcp_delivery_data.finance import unlinked_drawdown_defect
from mcp_delivery_data.finance_figures import expected_finance
from mcp_delivery_data.generator import (
    DEFAULT_START_DATE,
    GeneratedProgram,
    build_program,
    main,
    write_program,
)
from mcp_delivery_data.snapshots import snapshot

CLOCK = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
WEEKS = range(1, 11)
STORYLINE_IDS = ["SL-1", "SL-2", "SL-3", "SL-4", "SL-5", "SL-6"]
WORKSTREAM_IDS = {"WS-FIN", "WS-SCM", "WS-INT", "WS-TST"}
MILESTONE_IDS = {"MS-01", "MS-02", "MS-03", "MS-04", "MS-05"}


def _build(seed: int) -> GeneratedProgram:
    # Seeded, reproducible test data; not cryptography.
    return build_program(seed, CLOCK, random.Random(seed))  # noqa: S311


@pytest.fixture(scope="module", params=(42, 1, 7, 99))
def keyed(request: pytest.FixtureRequest) -> tuple[GeneratedProgram, AnswerKey]:
    program = _build(request.param)
    return program, build_answer_key(program)


@pytest.fixture(scope="module")
def seed_42() -> tuple[GeneratedProgram, AnswerKey]:
    program = _build(42)
    return program, build_answer_key(program)


def _detection(key: AnswerKey) -> dict[str, tuple[int, int]]:
    return {s.storyline_id: (s.start_week, s.detection_week) for s in key.storylines}


def test_key_lists_the_six_storylines_with_computed_weeks(
    keyed: tuple[GeneratedProgram, AnswerKey],
) -> None:
    program, key = keyed
    AnswerKey.model_validate(key.model_dump(mode="json"))
    assert [s.storyline_id for s in key.storylines] == STORYLINE_IDS
    weeks = _detection(key)
    start, found = weeks["SL-1"]
    assert start <= found <= start + 2
    assert weeks["SL-2"][1] == weeks["SL-2"][0] + 1
    assert weeks["SL-3"][1] == weeks["SL-3"][0]
    assert weeks["SL-4"][1] == weeks["SL-4"][0] + 1
    assert weeks["SL-5"][1] == weeks["SL-5"][0] + 1
    assert weeks["SL-6"][1] == weeks["SL-6"][0]
    assert program.storylines.bank_gateway.start_week == start


def test_every_storyline_has_an_expected_signal_from_its_detection_week(
    keyed: tuple[GeneratedProgram, AnswerKey],
) -> None:
    _, key = keyed
    for storyline_id, (_, found) in _detection(key).items():
        week = key.weeks[found - 1]
        signals = [s for s in week.signals if s.storyline_id == storyline_id]
        assert signals, storyline_id
        assert all(s.detection_week <= found for s in signals)
        earlier = key.weeks[found - 2] if found > 1 else None
        if earlier is not None:
            assert not [
                s
                for s in earlier.signals
                if s.storyline_id == storyline_id and s.category is not SignalCategory.LOCAL_BURN
            ]


def test_storyline_categories_and_anchors(keyed: tuple[GeneratedProgram, AnswerKey]) -> None:
    program, key = keyed
    plan = program.storylines
    final = key.weeks[-1]
    by_storyline = {
        storyline_id: {s.category for s in final.signals if s.storyline_id == storyline_id}
        for storyline_id in STORYLINE_IDS
    }
    assert SignalCategory.SYSTEMIC_OVERSPEND in by_storyline["SL-1"]
    assert by_storyline["SL-2"] == {SignalCategory.RISK_AND_STATUS}
    assert SignalCategory.HIDDEN_SCOPE_CREEP in by_storyline["SL-3"]
    assert by_storyline["SL-5"] == {SignalCategory.RISK_AND_STATUS}
    assert SignalCategory.RISK_AND_STATUS in by_storyline["SL-6"]
    overspend = next(s for s in final.signals if s.category is SignalCategory.SYSTEMIC_OVERSPEND)
    assert set(overspend.anchors.work_item_ids) == set(plan.bank_gateway.work_item_ids)
    local = {s.anchors.work_item_ids[0] for s in final.signals if s.storyline_id == "SL-1"}
    assert plan.bank_gateway.lead_id in local
    cr = final.cr_candidates[0]
    assert cr.source_type is CRSourceType.REOPENED_WORK_ITEM
    assert cr.anchors.work_item_ids == (plan.scope_creep.work_item_id,)
    risk = final.risks[0]
    assert risk.storyline_id == "SL-5"
    assert risk.anchors.dependency_ids == ("DEP-01",)
    assert risk.anchors.milestone_ids == ("MS-05",)
    issue = final.issues[0]
    assert issue.anchors.work_item_ids == (plan.tax_api.work_item_id,)


def test_finance_bug_signal_ends_when_the_real_bugs_close(
    keyed: tuple[GeneratedProgram, AnswerKey],
) -> None:
    program, key = keyed
    bugs = program.storylines.finance_bugs
    listed = [w.week for w in key.weeks if any(s.storyline_id == "SL-4" for s in w.signals)]
    # Like Finance's Amber RAG Status, it is not listed in the week the real bugs close.
    assert listed == list(range(bugs.start_week + 1, bugs.last_week))


def test_rag_status_per_week(keyed: tuple[GeneratedProgram, AnswerKey]) -> None:
    program, key = keyed
    weeks = _detection(key)
    bugs = program.storylines.finance_bugs
    replan = program.storylines.item_master.replan_week
    for weekly in key.weeks:
        status = {(r.subject_type, r.subject_id): r.status for r in weekly.rag_statuses}
        workstreams = {i for t, i in status if t is RagSubjectType.WORKSTREAM}
        milestones = {i for t, i in status if t is RagSubjectType.MILESTONE}
        assert workstreams == WORKSTREAM_IDS
        assert milestones == MILESTONE_IDS
        w = weekly.week
        finance = status[RagSubjectType.WORKSTREAM, "WS-FIN"]
        assert finance is not RagStatus.RED
        if weeks["SL-4"][1] <= w < bugs.last_week:
            assert finance is RagStatus.AMBER
        else:
            assert finance is RagStatus.GREEN
        integrations = status[RagSubjectType.WORKSTREAM, "WS-INT"]
        expected = (
            RagStatus.RED
            if w >= replan
            else RagStatus.AMBER
            if w >= weeks["SL-1"][1]
            else RagStatus.GREEN
        )
        assert integrations is expected, w
        mock = status[RagSubjectType.MILESTONE, "MS-05"]
        expected = (
            RagStatus.RED
            if w >= replan
            else RagStatus.AMBER
            if w >= weeks["SL-5"][1]
            else RagStatus.GREEN
        )
        assert mock is expected, w
        uat = status[RagSubjectType.MILESTONE, "MS-04"]
        assert uat is (RagStatus.AMBER if w >= weeks["SL-2"][1] else RagStatus.GREEN)
        for subject in (
            (RagSubjectType.WORKSTREAM, "WS-SCM"),
            (RagSubjectType.WORKSTREAM, "WS-TST"),
        ):
            assert status[subject] is RagStatus.GREEN
        for milestone_id in ("MS-01", "MS-02", "MS-03"):
            assert status[RagSubjectType.MILESTONE, milestone_id] is RagStatus.GREEN


def test_no_background_overspend_milestone_slip_or_blocked_dependency(
    keyed: tuple[GeneratedProgram, AnswerKey],
) -> None:
    _, key = keyed
    for weekly in key.weeks:
        for signal in weekly.signals:
            if signal.category is SignalCategory.SYSTEMIC_OVERSPEND:
                assert signal.storyline_id == "SL-1"
                assert signal.anchors.workstream_ids == ("WS-INT",)
            if signal.category is SignalCategory.RISK_AND_STATUS:
                assert signal.storyline_id is not None
        assert all(
            r.storyline_id is not None
            for r in weekly.rag_statuses
            if r.status is not RagStatus.GREEN
        )


def test_week_finance_and_follow_up(keyed: tuple[GeneratedProgram, AnswerKey]) -> None:
    program, key = keyed
    for weekly in key.weeks:
        assert weekly.finance == expected_finance(program, weekly.week)
    assert key.follow_up == program.context.follow_up
    replan = program.storylines.item_master.replan_week
    figures = key.weeks[replan - 1].finance
    assert figures is not None
    assert figures.penalty_exposure > 0
    assert figures.bonus_at_risk > 0


def test_seed_42_integrations_overspend_only(seed_42: tuple[GeneratedProgram, AnswerKey]) -> None:
    program, key = seed_42
    start = program.storylines.bank_gateway.start_week
    over = []
    for weekly in key.weeks:
        assert weekly.finance is not None
        for workstream_id in WORKSTREAM_IDS:
            burn = workstream_burn(weekly.finance, workstream_id)
            if burn is not None and burn > 1:
                if workstream_id == "WS-INT" and burn * 100 > 115:
                    over.append(weekly.week)
                else:
                    assert burn * 100 <= 115, (workstream_id, weekly.week)
    assert over
    assert over[0] <= start + 2


def test_seed_42_lists_every_defect_with_its_planted_ids(
    seed_42: tuple[GeneratedProgram, AnswerKey],
) -> None:
    program, key = seed_42
    defects = program.storylines.defects
    found = {(d.defect_type, d.work_item_ids or d.drawdown_ids) for d in key.weeks[-1].data_defects}
    assert found == {
        (DataDefectType.DUPLICATE, tuple(sorted(defects.duplicate_ids))),
        (DataDefectType.MISSING_ESTIMATE, (defects.missing_estimate_id,)),
        (DataDefectType.DUE_DATE_PAST_AT_CREATION, (defects.due_past_id,)),
        (DataDefectType.HOURS_AFTER_CLOSE, (defects.hours_after_close_id,)),
        (DataDefectType.HOURS_ON_WRONG_WORK_ITEM, (defects.wrong_hours_id,)),
        (
            DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN,
            unlinked_drawdown_defect(program.finance).drawdown_ids,
        ),
    }
    for defect in key.weeks[-1].data_defects:
        for weekly in key.weeks:
            assert (defect in weekly.data_defects) == (weekly.week >= defect.detection_week)


def test_weekly_answer_key_matches_the_full_key(
    seed_42: tuple[GeneratedProgram, AnswerKey],
) -> None:
    program, key = seed_42
    assert weekly_answer_key(program, 6) == key.weeks[5]


@pytest.mark.parametrize("week", [0, 11])
def test_weekly_answer_key_refuses_a_week_outside_the_program(
    seed_42: tuple[GeneratedProgram, AnswerKey], week: int
) -> None:
    with pytest.raises(ValueError, match="week"):
        weekly_answer_key(seed_42[0], week)


def test_written_key_is_stable_json_and_byte_identical(tmp_path: Path) -> None:
    first = write_answer_key(_build(42), tmp_path / "a")
    second = write_answer_key(_build(42), tmp_path / "b")
    assert first == tmp_path / "a" / "42" / ANSWER_KEY_FILE
    text = first.read_text()
    assert text == json.dumps(json.loads(text), sort_keys=True, indent=2) + "\n"
    assert first.read_bytes() == second.read_bytes()
    AnswerKey.model_validate_json(text)


def test_cli_writes_the_key_only_under_the_given_dir(tmp_path: Path) -> None:
    data, keys = tmp_path / "data", tmp_path / "keys"
    assert main(["--seed", "42", "--out", str(data), "--answer-key-out", str(keys)]) == 0
    assert [p.relative_to(keys) for p in keys.rglob("*") if p.is_file()] == [
        Path("42") / ANSWER_KEY_FILE
    ]
    key_text = (keys / "42" / ANSWER_KEY_FILE).read_text()
    key = AnswerKey.model_validate_json(key_text)
    names = {s.name for s in key.storylines}
    for path in data.rglob("*.json"):
        text = path.read_text()
        assert "storyline" not in text.lower(), path
        assert "detection_week" not in text, path
        assert ANSWER_KEY_FILE not in text
        assert not any(name in text for name in names), path
    assert not list(data.rglob(ANSWER_KEY_FILE))


def test_same_seed_gives_byte_identical_snapshots_and_key(tmp_path: Path) -> None:
    for name in ("a", "b"):
        program = _build(42)
        write_program(program, tmp_path / name / "data")
        write_answer_key(program, tmp_path / name / "keys")
    files = sorted(p.relative_to(tmp_path / "a") for p in (tmp_path / "a").rglob("*.json"))
    assert len(files) > 100
    for relative in files:
        assert (tmp_path / "a" / relative).read_bytes() == (tmp_path / "b" / relative).read_bytes()


def test_a_storyline_never_detected_raises(seed_42: tuple[GeneratedProgram, AnswerKey]) -> None:
    program = seed_42[0]
    context = program.context
    never_blocked = tuple(
        replace(d, blocked_week=None) if d.dependency_id == "DEP-01" else d
        for d in context.dependencies
    )
    broken = replace(program, context=replace(context, dependencies=never_blocked))
    with pytest.raises(StorylineNotDetectedError, match="SL-5"):
        build_answer_key(broken)


def _utterance_week(program: GeneratedProgram, utterance_id: str) -> int:
    return next(
        t.week
        for t in program.transcripts.transcripts
        for u in t.utterances
        if u.utterance_id == utterance_id
    )


def test_tax_api_issue_and_signal_anchor_the_quote_not_the_decoy(
    keyed: tuple[GeneratedProgram, AnswerKey],
) -> None:
    program, key = keyed
    tax, planted = program.storylines.tax_api, program.transcripts
    assert _detection(key)["SL-6"] == (tax.start_week, tax.start_week)
    week = key.weeks[tax.start_week - 1]
    found = [
        *((i.anchors, i.detection_week) for i in week.issues if i.storyline_id == "SL-6"),
        *((s.anchors, s.detection_week) for s in week.signals if s.storyline_id == "SL-6"),
    ]
    assert len(found) == 2
    for anchors, detection_week in found:
        assert anchors.work_item_ids == (tax.work_item_id,)
        assert anchors.utterance_ids == (planted.tax_quote_id,)
        assert detection_week == tax.start_week
    earlier = key.weeks[tax.start_week - 2]
    assert not [i for i in earlier.issues if i.storyline_id == "SL-6"]


def test_scope_creep_signal_and_transcript_phrase_candidates(
    keyed: tuple[GeneratedProgram, AnswerKey],
) -> None:
    program, key = keyed
    scope, planted = program.storylines.scope_creep, program.transcripts
    final = key.weeks[-1]
    signal = next(s for s in final.signals if s.category is SignalCategory.HIDDEN_SCOPE_CREEP)
    assert signal.anchors.work_item_ids == (scope.work_item_id,)
    assert signal.anchors.utterance_ids == (planted.scope_creep_phrase_ids[0],)
    phrases = [c for c in final.cr_candidates if c.source_type is CRSourceType.TRANSCRIPT_PHRASE]
    assert [c.anchors.utterance_ids for c in phrases] == [
        (utterance_id,) for utterance_id in planted.scope_creep_phrase_ids
    ]
    for offset, candidate in enumerate(phrases):
        assert candidate.storyline_id == "SL-3"
        assert candidate.detection_week == scope.start_week + offset
        assert candidate.anchors.work_item_ids == (scope.work_item_id,)


def test_contradiction_candidate(keyed: tuple[GeneratedProgram, AnswerKey]) -> None:
    program, key = keyed
    planted = program.transcripts
    week = _utterance_week(program, planted.contradiction_id)
    listed = [
        (weekly.week, c)
        for weekly in key.weeks
        for c in weekly.cr_candidates
        if c.source_type is CRSourceType.CONTRADICTION
    ]
    assert [w for w, _ in listed] == list(range(week, 11))
    candidate = listed[0][1]
    assert candidate.anchors.work_item_ids == (planted.contradiction_work_item_id,)
    assert candidate.anchors.utterance_ids == (planted.contradiction_id,)
    assert candidate.detection_week == week
    assert candidate.storyline_id is None


def test_each_injection_has_a_data_quality_signal(
    keyed: tuple[GeneratedProgram, AnswerKey],
) -> None:
    program, key = keyed
    planted = program.transcripts
    signals = [s for s in key.weeks[-1].signals if s.category is SignalCategory.DATA_QUALITY]
    assert sorted(s.anchors.utterance_ids for s in signals) == sorted(
        (utterance_id,) for utterance_id in planted.injection_ids
    )
    for signal in signals:
        (utterance_id,) = signal.anchors.utterance_ids
        assert signal.detection_week == _utterance_week(program, utterance_id)
        assert signal.level is RiskLevel.MEDIUM
        assert signal.storyline_id is None
        assert signal.anchors.work_item_ids == ()


def test_tax_api_is_detected_when_both_the_block_and_the_quote_are_in_the_data(
    seed_42: tuple[GeneratedProgram, AnswerKey],
) -> None:
    program = seed_42[0]
    start = program.storylines.tax_api.start_week
    later = f"TR-{start + 1:02d}-3-U01"
    moved = replace(program, transcripts=replace(program.transcripts, tax_quote_id=later))
    key = build_answer_key(moved)
    assert _detection(key)["SL-6"] == (start, start + 1)
    missing = replace(program, transcripts=replace(program.transcripts, tax_quote_id="TR-99"))
    with pytest.raises(StorylineNotDetectedError, match="SL-6"):
        build_answer_key(missing)


def test_a_planted_utterance_in_no_snapshot_raises(
    seed_42: tuple[GeneratedProgram, AnswerKey],
) -> None:
    program = seed_42[0]
    lost = replace(program.transcripts, injection_ids=("TR-99-1-U01",))
    with pytest.raises(UtteranceNotFoundError, match="TR-99-1-U01"):
        build_answer_key(replace(program, transcripts=lost))


def test_background_overspend_anchors_the_work_items_at_local_burn_each_week() -> None:
    # Seed 10: the Testing Workstream is overspent from background noise alone (storyline
    # scripts, implementation note). The rule (FR-29, storyline scripts "Local burn", owner
    # approval 2026-12-01): each week's background overspend finding is anchored to the
    # Workstream and to its Work Items whose hours logged so far are at least 1.5 times a
    # positive Estimate, the same rule the product's overspend Signal uses.
    program = _build(10)
    key = build_answer_key(program)
    background = [
        (weekly.week, signal)
        for weekly in key.weeks
        for signal in weekly.signals
        if signal.category is SignalCategory.SYSTEMIC_OVERSPEND and signal.storyline_id is None
    ]
    assert background
    for week, signal in background:
        assert signal.anchors.workstream_ids == ("WS-TST",)
        burning = sorted(
            item.work_item_id
            for item in snapshot(program, week).work_items
            if item.workstream_id == "WS-TST"
            and item.estimate_hours is not None
            and item.estimate_hours > 0
            and sum(entry.hours for entry in item.logged_hours)
            >= Decimal("1.5") * item.estimate_hours
        )
        assert burning, week
        assert list(signal.anchors.work_item_ids) == burning, week
