"""Generator: build, snapshot, write and CLI."""

from __future__ import annotations

import json
import random
import re
import subprocess
import sys
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import validate_records
from delivery_contracts.context import Milestone
from delivery_contracts.program import Person, Program, StaffingRecord, Workstream
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem, WorkItemStatus
from mcp_delivery_data import snapshots
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.generator import (
    DEFAULT_ANSWER_KEY_OUT,
    DEFAULT_OUT,
    DEFAULT_START_DATE,
    SNAPSHOT_FILES,
    GeneratedProgram,
    build_program,
    main,
    snapshot,
    write_program,
)
from mcp_delivery_data.milestones import forecast
from mcp_delivery_data.name_pools import COMPANY_NAMES, FIRST_NAMES, LAST_NAMES, email_for
from mcp_delivery_data.transcripts import TranscriptPlan
from mcp_delivery_data.work_items import is_known

CLOCK = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
WEEKS = range(1, 11)
LIST_FILES: dict[str, type[ContractModel]] = {
    "workstreams": Workstream,
    "people": Person,
    "work_items": WorkItem,
    "staffing": StaffingRecord,
    "milestones": Milestone,
    "transcripts": Transcript,
}
FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _rng(seed: int) -> random.Random:
    """Return a seeded random source; reproducible test data, not cryptography."""
    return random.Random(seed)  # noqa: S311


def _build(seed: int) -> GeneratedProgram:
    return build_program(seed, CLOCK, _rng(seed))


@pytest.fixture(scope="module")
def generated() -> GeneratedProgram:
    return _build(7)


@pytest.fixture(scope="module")
def written(generated: GeneratedProgram, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_program(generated, tmp_path_factory.mktemp("out"))


def _load(folder: Path, name: str) -> Any:
    return json.loads((folder / f"{name}.json").read_text())


def _week(root: Path, week: int) -> Path:
    return root / f"week-{week:02d}"


def test_writes_ten_snapshot_folders_with_every_file(written: Path) -> None:
    assert written.name == "7"
    assert sorted(path.name for path in written.iterdir()) == [f"week-{w:02d}" for w in WEEKS]
    for week in WEEKS:
        names = sorted(path.name for path in _week(written, week).iterdir())
        assert names == sorted(f"{name}.json" for name in SNAPSHOT_FILES)


def test_week_ten_content(written: Path) -> None:
    folder = _week(written, 10)
    program = Program.model_validate(_load(folder, "program"))
    assert program.weeks == 10
    assert len(_load(folder, "workstreams")) == 4
    assert len(_load(folder, "people")) == 30
    items = [WorkItem.model_validate(raw) for raw in _load(folder, "work_items")]
    assert 350 <= len(items) <= 450
    critical = {item.workstream_id for item in items if item.on_critical_path}
    assert len(critical) == 4
    milestones = [Milestone.model_validate(raw) for raw in _load(folder, "milestones")]
    assert len(milestones) == 5
    staffing = _load(folder, "staffing")
    assert len(staffing) == 30 * 10


@pytest.mark.parametrize("week", WEEKS)
def test_every_file_validates_with_nothing_quarantined(written: Path, week: int) -> None:
    folder = _week(written, week)
    Program.model_validate(_load(folder, "program"))
    for name, model in LIST_FILES.items():
        result = validate_records(model, _load(folder, name), source=name)
        assert result.quarantined_count == 0


def test_files_are_stable_json(written: Path) -> None:
    for path in written.rglob("*.json"):
        text = path.read_text()
        assert text.endswith("}\n") or text.endswith("]\n")
        assert text == json.dumps(json.loads(text), sort_keys=True, indent=2) + "\n"


def test_json_value_shapes(written: Path) -> None:
    folder = _week(written, 10)
    item = _load(folder, "work_items")[0]
    assert isinstance(item["logged_hours"][0]["week"], int)
    assert isinstance(item["logged_hours"][0]["hours"], str)
    assert isinstance(item["estimate_hours"], str)
    assert item["created_at"].endswith("Z")
    record = _load(folder, "staffing")[0]
    assert isinstance(record["allocation"], str)
    assert isinstance(record["week"], int)


def test_records_are_sorted_by_id(written: Path) -> None:
    folder = _week(written, 10)
    for name, key in (
        ("workstreams", "workstream_id"),
        ("people", "person_id"),
        ("work_items", "work_item_id"),
        ("milestones", "milestone_id"),
    ):
        ids = [record[key] for record in _load(folder, name)]
        assert ids == sorted(ids), name
    staffing = [(r["week"], r["workstream_id"], r["person_id"]) for r in _load(folder, "staffing")]
    assert staffing == sorted(staffing)


@pytest.mark.parametrize("week", WEEKS)
def test_snapshot_holds_only_what_was_known(
    generated: GeneratedProgram, written: Path, week: int
) -> None:
    week_end = generated.calendar.week_end(week)
    folder = _week(written, week)
    for item in _load(folder, "work_items"):
        assert datetime.fromisoformat(item["created_at"]) < week_end
        for change in item["status_history"]:
            assert datetime.fromisoformat(change["changed_at"]) < week_end
        assert all(entry["week"] <= week for entry in item["logged_hours"])
    assert all(record["week"] <= week for record in _load(folder, "staffing"))
    assert {record["week"] for record in _load(folder, "staffing")} == set(range(1, week + 1))


@pytest.mark.parametrize("week", WEEKS)
def test_week_transcripts_hold_every_meeting_of_weeks_one_to_n(written: Path, week: int) -> None:
    transcripts = [
        Transcript.model_validate(raw) for raw in _load(_week(written, week), "transcripts")
    ]
    assert len(transcripts) == 4 * week
    assert sorted(t.week for t in transcripts) == sorted(
        w for w in range(1, week + 1) for _ in "abcd"
    )
    people = {raw["person_id"] for raw in _load(_week(written, week), "people")}
    for transcript in transcripts:
        assert {u.speaker_id for u in transcript.utterances} <= people
    utterance_ids = [u.utterance_id for t in transcripts for u in t.utterances]
    assert len(utterance_ids) == len(set(utterance_ids))


def test_seed_42_transcripts_equal_the_committed_fixture(tmp_path: Path) -> None:
    folder = write_program(_build(42), tmp_path) / "week-10"
    fixture = FIXTURES / "transcripts_seed_42.json"
    assert (folder / "transcripts.json").read_bytes() == fixture.read_bytes()


def _anchored_utterances(node: object) -> list[str]:
    """Every ID under an ``utterance_ids`` key anywhere in a written answer key."""
    if isinstance(node, dict):
        found = list(node.get("utterance_ids", []))
        return found + [i for value in node.values() for i in _anchored_utterances(value)]
    if isinstance(node, list):
        return [i for value in node for i in _anchored_utterances(value)]
    return []


def test_written_answer_key_cites_utterances_in_the_written_transcripts(tmp_path: Path) -> None:
    """The published files agree: every cited utterance exists; SL-6 cites the architect."""
    assert main(["--seed", "42", "--out", str(tmp_path / "data"), "--answer-key-out",
                 str(tmp_path / "keys")]) == 0  # fmt: skip
    key = json.loads((tmp_path / "keys" / "42" / "answer_key.json").read_text())
    written = json.loads((tmp_path / "data" / "42" / "week-10" / "transcripts.json").read_text())
    utterances = {u["utterance_id"]: u for t in written for u in t["utterances"]}
    roles = {p["speaker_id"]: p["role"] for t in written for p in t["participants"]}
    cited = _anchored_utterances(key)
    assert cited
    assert set(cited) <= set(utterances)
    sl6 = {
        u
        for week in key["weeks"]
        for issue in week["issues"]
        if issue["storyline_id"] == "SL-6"
        for u in issue["anchors"]["utterance_ids"]
    }
    assert len(sl6) == 1
    quote = utterances[sl6.pop()]
    assert quote["text"] == "If the Tax API gateway isn't up by Wednesday, we're stuck."
    assert roles[quote["speaker_id"]] == "Integration Architect"


def test_transcripts_are_drawn_last(monkeypatch: pytest.MonkeyPatch) -> None:
    real = _build(42)

    def no_draws(*_: object) -> TranscriptPlan:
        return real.transcripts

    monkeypatch.setattr(snapshots, "plan_transcripts", no_draws)
    without = _build(42)
    assert without == real


RECORD_KEYS: dict[str, tuple[str, ...]] = {
    "workstreams": ("workstream_id",),
    "people": ("person_id",),
    "work_items": ("work_item_id",),
    "staffing": ("week", "workstream_id", "person_id"),
    "milestones": ("milestone_id",),
}


def _keys(folder: Path, name: str) -> set[tuple[object, ...]]:
    return {tuple(record[field] for field in RECORD_KEYS[name]) for record in _load(folder, name)}


def test_later_snapshots_never_lose_records(written: Path) -> None:
    for week in range(1, 10):
        for name in RECORD_KEYS:
            earlier = _keys(_week(written, week), name)
            later = _keys(_week(written, week + 1), name)
            assert earlier <= later, (name, week)
            if name == "staffing":
                assert len(later) > len(earlier)


def test_burn_per_workstream_and_week_equals_staffed_capacity(
    generated: GeneratedProgram, written: Path
) -> None:
    """Burn equals staffed capacity, plus the planted exceptions, stated explicitly.

    SL-1: Integration Developers book overtime on top of capacity. FR-2: in one week one
    person's capacity is booked on a Work Item of another Workstream.
    """
    folder = _week(written, 10)
    burn: dict[tuple[str, int], Decimal] = defaultdict(Decimal)
    for item in _load(folder, "work_items"):
        for entry in item["logged_hours"]:
            burn[item["workstream_id"], entry["week"]] += Decimal(entry["hours"])
    capacity: dict[tuple[str, int], Decimal] = defaultdict(Decimal)
    person_capacity: dict[tuple[str, int], Decimal] = {}
    for raw in _load(folder, "staffing"):
        record = StaffingRecord.model_validate(raw)
        # Expected capacity computed here, independently of the production formula.
        hours = Decimal(40) * record.allocation * (5 - record.absence_days) / 5
        capacity[record.workstream_id, record.week] += hours
        person_capacity[record.person_id, record.week] = hours
    booked: dict[tuple[str, int], Decimal] = defaultdict(Decimal)
    for item in _load(folder, "work_items"):
        for entry in item["logged_hours"]:
            booked[entry["person_id"], entry["week"]] += Decimal(entry["hours"])
    developers = {
        p.person_id for p in generated.structure.people if p.role == "Integration Developer"
    }
    for (person_id, week), hours in person_capacity.items():
        if person_id in developers:
            capacity["WS-INT", week] += booked[person_id, week] - hours
    defects = generated.storylines.defects
    person_id = defects.wrong_hours_person_id
    wrong = next(
        i for i in _load(folder, "work_items") if i["work_item_id"] == defects.wrong_hours_id
    )
    for entry in wrong["logged_hours"]:
        if entry["person_id"] == person_id:
            moved = Decimal(entry["hours"])
            capacity[generated.structure.workstream_of[person_id], entry["week"]] -= moved
            capacity[wrong["workstream_id"], entry["week"]] += moved
    assert burn == capacity


@pytest.mark.parametrize("week", WEEKS)
def test_milestone_forecasts_per_week(
    generated: GeneratedProgram, written: Path, week: int
) -> None:
    written_forecasts = {
        raw["milestone_id"]: date.fromisoformat(raw["forecast_date"])
        for raw in _load(_week(written, week), "milestones")
    }
    expected = {
        plan.milestone_id: forecast(plan, generated.work_item_plans, week).forecast_date
        for plan in generated.milestone_plans
    }
    assert written_forecasts == expected


@pytest.mark.parametrize("week", WEEKS)
def test_rendered_status_history_is_complete(
    generated: GeneratedProgram, written: Path, week: int
) -> None:
    week_end = generated.calendar.week_end(week)
    plans = {plan.work_item_id: plan for plan in generated.work_item_plans}
    items = {raw["work_item_id"]: raw for raw in _load(_week(written, week), "work_items")}
    assert set(items) == {i for i, plan in plans.items() if is_known(plan, week)}
    for work_item_id, raw in items.items():
        item = WorkItem.model_validate(raw)
        known = tuple(c for c in plans[work_item_id].status_history if c.changed_at < week_end)
        assert item.status_history == known
        if week == 10 and plans[work_item_id].actual_end_week <= 10:
            assert item.status_history[-1].status is WorkItemStatus.DONE


def test_names_companies_and_emails_are_fictional(
    written: Path, find_denylisted: Callable[[str], list[str]]
) -> None:
    folder = _week(written, 10)
    for person in _load(folder, "people"):
        first, last = person["display_name"].split(" ")
        assert first in FIRST_NAMES
        assert last in LAST_NAMES
        assert person["company"] in COMPANY_NAMES
        assert person["email"] == email_for(first, last)
    program_name = _load(folder, "program")["name"]
    assert any(company in program_name for company in COMPANY_NAMES)
    for path in written.rglob("*.json"):
        assert find_denylisted(path.read_text()) == [], path


def test_same_seed_twice_is_byte_identical(tmp_path: Path, written: Path) -> None:
    again = write_program(_build(7), tmp_path)
    for path in written.rglob("*.json"):
        assert (again / path.relative_to(written)).read_bytes() == path.read_bytes()


def test_different_seed_gives_a_different_valid_program(tmp_path: Path, written: Path) -> None:
    other = write_program(_build(8), tmp_path)
    first_people = _load(_week(written, 10), "people")
    other_people = _load(_week(other, 10), "people")
    assert [p["display_name"] for p in first_people] != [p["display_name"] for p in other_people]
    first_ids = [i["work_item_id"] for i in _load(_week(written, 10), "work_items")]
    other_ids = [i["work_item_id"] for i in _load(_week(other, 10), "work_items")]
    assert first_ids != other_ids
    week_ten = _week(other, 10)
    assert len(_load(week_ten, "workstreams")) == 4
    assert len(_load(week_ten, "people")) == 30
    assert 350 <= len(_load(week_ten, "work_items")) <= 450
    for week in WEEKS:
        Program.model_validate(_load(_week(other, week), "program"))
        for name, model in LIST_FILES.items():
            result = validate_records(model, _load(_week(other, week), name), source=name)
            assert result.quarantined_count == 0


def test_snapshot_week_must_be_in_the_program() -> None:
    program = _build(7)
    with pytest.raises(ValueError, match="week"):
        snapshot(program, 0)
    with pytest.raises(ValueError, match="week"):
        snapshot(program, 11)


def test_program_starts_on_the_next_monday_for_a_wednesday_clock() -> None:
    clock = FixedClock(datetime(2026, 3, 4, 9, 0, tzinfo=UTC))
    program = build_program(7, clock, _rng(7))
    assert program.calendar.start == date(2026, 3, 9)
    assert snapshot(program, 1).program.start_date == date(2026, 3, 9)


def _key_out(tmp_path: Path) -> list[str]:
    """CLI tests write the answer key to a temporary folder, never to evals/answer_keys."""
    return ["--answer-key-out", str(tmp_path / "keys")]


def test_cli_writes_the_snapshots(tmp_path: Path) -> None:
    argv = ["--seed", "7", "--out", str(tmp_path), "--start-date", "2026-03-04"]
    assert main([*argv, *_key_out(tmp_path)]) == 0
    assert (tmp_path / "keys" / "7" / "answer_key.json").is_file()
    program = _load(tmp_path / "7" / "week-01", "program")
    assert program["start_date"] == "2026-03-09"


def test_default_answer_key_dir_is_under_evals() -> None:
    assert DEFAULT_ANSWER_KEY_OUT.parts[-2:] == ("evals", "answer_keys")
    assert DEFAULT_ANSWER_KEY_OUT.parent.parent == DEFAULT_OUT.parents[2]
    assert "data" not in DEFAULT_ANSWER_KEY_OUT.parts


def test_cli_default_start_date_is_a_constant(tmp_path: Path) -> None:
    assert isinstance(DEFAULT_START_DATE, date)
    assert main(["--seed", "3", "--out", str(tmp_path), *_key_out(tmp_path)]) == 0
    start = date.fromisoformat(_load(tmp_path / "3" / "week-01", "program")["start_date"])
    assert start == DEFAULT_START_DATE


def test_module_command_matches_in_process_output(tmp_path: Path) -> None:
    command_out = tmp_path / "command"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "mcp_delivery_data.generator",
            "--seed",
            "3",
            "--out",
            command_out,
            *_key_out(tmp_path),
        ],
        check=True,
        capture_output=True,
    )
    in_process = write_program(_build(3), tmp_path / "in_process")
    assert (tmp_path / "keys" / "3" / "answer_key.json").is_file()
    command_files = sorted(p.relative_to(command_out / "3") for p in command_out.rglob("*.json"))
    assert command_files == sorted(p.relative_to(in_process) for p in in_process.rglob("*.json"))
    assert len(command_files) == 10 * len(SNAPSHOT_FILES)
    for relative in command_files:
        assert (command_out / "3" / relative).read_bytes() == (in_process / relative).read_bytes()


@pytest.mark.parametrize(
    "argv",
    [["--seed", "abc"], ["--seed", "-7"], ["--seed", "7", "--start-date", "2026-13-40"], []],
)
def test_cli_rejects_bad_input_and_writes_nothing(
    tmp_path: Path, argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exit_info:
        main([*argv, "--out", str(tmp_path), *_key_out(tmp_path)])
    assert exit_info.value.code == 2
    assert list(tmp_path.iterdir()) == []
    assert re.search(r"error", capsys.readouterr().err)
