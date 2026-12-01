"""Data-defect Signals and reopened Work Items match the answer key for every week of seed 42.

Each week is loaded through the real MCP source (in process) and run through the
discovered compute steps; the answer key (``evals/answer_keys/42/answer_key.json``, written
by the generator's own rules) is read as JSON. The copilot's rules are written
independently; here they must find exactly the answer key's defects of the four types.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client

from delivery_contracts.answer_key import DataDefectType, RiskLevel, SignalCategory
from delivery_contracts.program import Program
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import Signal
from delivery_contracts.work_items import WorkItem
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.application.compute import discover_compute_steps
from delivery_copilot.domain.compute import ComputeInputs, ComputeResult, run_compute
from delivery_copilot.domain.data_defects import ReopenedWorkItem, reopened_work_items
from delivery_copilot.domain.id_collisions import check_id_collisions
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.untrusted_text import unmark
from mcp_delivery_data.server import create_server

WEEKS = range(1, 11)
CODE_DEFECT_TYPES = frozenset(
    {
        DataDefectType.DUPLICATE,
        DataDefectType.MISSING_ESTIMATE,
        DataDefectType.DUE_DATE_PAST_AT_CREATION,
        DataDefectType.HOURS_AFTER_CLOSE,
    }
)
REOPENED_FROM_WEEK = 6


@pytest.fixture(scope="module")
def answer_key() -> dict[int, dict[str, Any]]:
    path = Path(__file__).resolve().parents[3] / "evals" / "answer_keys" / "42" / "answer_key.json"
    data = json.loads(path.read_text())
    return {week["week"]: week for week in data["weeks"]}


@pytest.fixture(scope="module")
def weeks() -> dict[int, tuple[WeekSnapshot, ComputeResult]]:
    root = Path(__file__).resolve().parents[3]
    with (root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        config = ProgramConfig.model_validate(tomllib.load(file))
    server = create_server()
    source = McpSource(lambda: Client(server), timeout_seconds=30)
    steps = discover_compute_steps()

    async def load(week: int) -> tuple[WeekSnapshot, ComputeResult]:
        snapshot = await source.load_week("PRG-ERP", week)
        assert snapshot.gaps == ()
        check_id_collisions(snapshot)  # seed data holds no ID collision: no false positive
        return snapshot, run_compute(ComputeInputs(snapshot=snapshot, config=config), steps)

    return {week: anyio.run(load, week) for week in WEEKS}


def _description_type(description: str) -> DataDefectType:
    return DataDefectType(description.partition(":")[0])


def _defect_signals(result: ComputeResult) -> list[Signal]:
    """Category 7 Signals from the data-defect checks.

    Story 2.6 raises unlinked drawdowns and Story 3.4 suspected injections in category 7 too.
    """
    return [
        s
        for s in result.signals
        if s.category is SignalCategory.DATA_QUALITY
        and not s.anchors.drawdown_ids
        and not s.description.startswith("Suspected prompt injection")
    ]


@pytest.mark.parametrize("week", WEEKS)
def test_defect_signals_equal_the_answer_key_defects(
    week: int,
    weeks: dict[int, tuple[WeekSnapshot, ComputeResult]],
    answer_key: dict[int, dict[str, Any]],
) -> None:
    _, result = weeks[week]
    expected = {
        (DataDefectType(defect["defect_type"]), tuple(sorted(defect["work_item_ids"])))
        for defect in answer_key[week]["data_defects"]
        if DataDefectType(defect["defect_type"]) in CODE_DEFECT_TYPES
    }
    signals = _defect_signals(result)
    found = [(_description_type(s.description), s.anchors.work_item_ids) for s in signals]
    assert len(found) == len(set(found))  # no defect raised twice
    assert set(found) == expected
    assert all(s.level is RiskLevel.LOW and s.week == week for s in signals)
    assert result.failure_of("data_defects") is None


def test_week_8_raises_the_four_defect_types(
    weeks: dict[int, tuple[WeekSnapshot, ComputeResult]],
) -> None:
    _, result = weeks[8]
    descriptions = [s.description for s in _defect_signals(result)]
    assert descriptions == [
        "Duplicate: Work Items SCM-585, SCM-590",
        "Missing Estimate: Work Item SCM-594",
        "Due date past at creation: Work Item TST-302",
        "Hours after close: Work Item TST-269",
    ]


def _reopened(snapshot: WeekSnapshot) -> tuple[ReopenedWorkItem, ...]:
    [program] = snapshot.datasets["program"].valid
    assert isinstance(program, Program)
    items = tuple(i for i in snapshot.datasets["work_items"].valid if isinstance(i, WorkItem))
    return reopened_work_items(items, program.start_date)


@pytest.mark.parametrize("week", WEEKS)
def test_the_reopened_list_is_fin_481_from_week_6(
    week: int, weeks: dict[int, tuple[WeekSnapshot, ComputeResult]]
) -> None:
    snapshot, _ = weeks[week]
    listed = _reopened(snapshot)
    expected = ("FIN-481",) if week >= REOPENED_FROM_WEEK else ()
    assert tuple(item.work_item_id for item in listed) == expected


def test_fin_481_in_week_8_was_delivered_in_week_5_and_reopened_in_week_6(
    weeks: dict[int, tuple[WeekSnapshot, ComputeResult]],
) -> None:
    [item] = _reopened(weeks[8][0])
    assert (item.workstream_id, item.delivered_week, item.reopen_weeks) == ("WS-FIN", 5, (6,))
    assert item.current_status.value == "Done"
    assert str(item.hours_since_reopen) == "19.2"
    assert item.description is not None
    assert unmark(item.description).startswith("Reopened by the client")
