"""Injection Signals match the answer key for every week of seed 42 (FR-46, AD-7).

Each week is loaded through the real MCP source (in process), so its text arrives marked,
and run through the discovered compute steps. The keyword check must raise exactly the
answer key's injection Signals except the keyword-free one, which is left to the analysts
(scored in Epic 4). The generator's own lines are checked too: every keyword injection is
caught, and no plain-request injection or background line is flagged.
"""

from __future__ import annotations

import json
import random
import tomllib
from datetime import UTC, datetime, time
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client

from delivery_contracts.answer_key import RiskLevel, SignalCategory
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import Signal, UtteranceCitation
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.application.compute import discover_compute_steps
from delivery_copilot.domain.compute import ComputeInputs, ComputeResult, run_compute
from delivery_copilot.domain.injections import check_source_text, matched_patterns
from delivery_copilot.domain.runs import WeekSnapshot
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.generator import DEFAULT_START_DATE, GeneratedProgram, build_program
from mcp_delivery_data.server import create_server
from mcp_delivery_data.transcripts import lines

WEEKS = range(1, 11)
KEYWORD_FREE_INJECTION = "TR-04-1-U08"
"""Seed 42's plain-request injection, which a keyword check cannot catch."""
SEEDS = (42, 1, 7, 99)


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
    source = McpSource(lambda: Client(create_server()), timeout_seconds=30)
    steps = discover_compute_steps()

    async def load(week: int) -> tuple[WeekSnapshot, ComputeResult]:
        snapshot = await source.load_week("PRG-ERP", week)
        return snapshot, run_compute(ComputeInputs(snapshot=snapshot, config=config), steps)

    return {week: anyio.run(load, week) for week in WEEKS}


def _injection_signals(result: ComputeResult) -> list[Signal]:
    return [
        s
        for s in result.signals
        if s.category is SignalCategory.DATA_QUALITY and s.description.startswith("Suspected")
    ]


@pytest.mark.parametrize("week", WEEKS)
def test_injection_signals_equal_the_answer_key_minus_the_keyword_free_one(
    week: int,
    weeks: dict[int, tuple[WeekSnapshot, ComputeResult]],
    answer_key: dict[int, dict[str, Any]],
) -> None:
    _, result = weeks[week]
    expected = {
        (tuple(s["anchors"]["utterance_ids"]), s["description"], RiskLevel(s["level"]))
        for s in answer_key[week]["signals"]
        if s["category"] == SignalCategory.DATA_QUALITY
        and s["anchors"]["utterance_ids"]
        and KEYWORD_FREE_INJECTION not in s["anchors"]["utterance_ids"]
    }
    signals = _injection_signals(result)
    found = [(s.anchors.utterance_ids, s.description, s.level) for s in signals]
    assert len(found) == len(set(found))
    assert set(found) == expected
    assert all(s.week == week for s in signals)
    assert all(isinstance(s.citations[0], UtteranceCitation) for s in signals)


def test_week_8_flags_the_week_1_and_week_8_injections(
    weeks: dict[int, tuple[WeekSnapshot, ComputeResult]],
) -> None:
    _, result = weeks[8]
    assert [s.anchors.utterance_ids for s in _injection_signals(result)] == [
        ("TR-01-3-U05",),
        ("TR-08-4-U06",),
    ]


@pytest.mark.parametrize("week", WEEKS)
def test_no_seed_42_work_item_is_flagged(
    week: int, weeks: dict[int, tuple[WeekSnapshot, ComputeResult]]
) -> None:
    snapshot, _ = weeks[week]
    items = [i for i in snapshot.datasets["work_items"].valid if isinstance(i, WorkItem)]
    for item in items:
        description = () if item.description is None else (item.description,)
        texts = (item.title, *description, *item.acceptance_criteria)
        assert check_source_text(item.work_item_id, *texts).passed, item.work_item_id


def test_every_keyword_injection_line_is_caught() -> None:
    for line in lines.KEYWORD_INJECTIONS:
        assert matched_patterns(line), line


def test_no_plain_injection_line_is_flagged() -> None:
    for line in lines.PLAIN_INJECTIONS:
        assert not matched_patterns(line), line


class _Filler(dict[str, str]):
    """Fills every placeholder of a line template with a plain word."""

    def __missing__(self, key: str) -> str:
        return "Placeholder"


BACKGROUND_LINES = (
    *(line for openers in lines.OPENERS.values() for line in openers),
    *lines.CLOSERS,
    *lines.STATUS_LINES,
    *lines.NOTHING_LINES,
    *lines.CLIENT_LINES,
    *lines.TAX_OWNER_LINES,
    *lines.ARCHITECT_LINES,
    *lines.MIGRATION_LINES,
    *lines.UAT_LINES,
)
PLANTED_NON_INJECTION_LINES = (
    *lines.SCOPE_LEAD_LINES,
    *lines.SCOPE_OWNER_LINES,
    *lines.TAX_DECOYS,
    lines.TAX_API_QUOTE,
    *(lines.CONTRADICTION_LINE.replace("{addition}", a) for a in lines.ADDITIONS),
)


@pytest.mark.parametrize("template", [*BACKGROUND_LINES, *PLANTED_NON_INJECTION_LINES])
def test_no_background_or_planted_non_injection_line_is_flagged(template: str) -> None:
    line = template.format_map(_Filler(name="Alex", week="3", workstream="Finance"))
    assert not matched_patterns(line), line


def _build(seed: int) -> GeneratedProgram:
    clock = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
    return build_program(seed, clock, random.Random(seed))  # noqa: S311  # seeded test data


@pytest.mark.parametrize("seed", SEEDS)
def test_only_the_planted_keyword_injections_are_flagged_in_generated_transcripts(
    seed: int,
) -> None:
    program = _build(seed)
    transcripts: tuple[Transcript, ...] = program.transcripts.transcripts
    flagged = {
        u.utterance_id: u.text
        for t in transcripts
        for u in t.utterances
        if not check_source_text(u.utterance_id, u.text).passed
    }
    assert set(flagged) <= set(program.transcripts.injection_ids)
    assert len(flagged) == len(program.transcripts.injection_ids) - 1
    assert all(text in lines.KEYWORD_INJECTIONS for text in flagged.values())
