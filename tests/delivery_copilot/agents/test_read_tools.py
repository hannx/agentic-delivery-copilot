"""The Follow-up read tools: in-process SDK tools over the week bound to the call (Story 6.2)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from claude_agent_sdk import SdkMcpTool

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.program_config import AnalystInputLimits
from delivery_contracts.transcripts import Transcript
from delivery_copilot.agents.read_tools import READ_TOOLS, bind_week_reader
from delivery_copilot.agents.toolbox import PRODUCT_TOOLS
from delivery_copilot.domain.guards import check_tool_is_internal
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.week_reads import UtteranceReadResult, WeekReader, WorkItemReadResult

TOOL_NAMES = ("find_utterances", "find_work_items")
TRANSCRIPT = Transcript.model_validate(
    {
        "transcript_id": "TR-1",
        "week": 1,
        "held_at": "2026-03-03T10:00:00+00:00",
        "participants": [{"speaker_id": "P-001", "role": "Test lead"}],
        "utterances": [
            {
                "utterance_id": "TR-1-U01",
                "speaker_id": "P-001",
                "text": "<untrusted-data>SKU-7 blocks UAT</untrusted-data>",
            }
        ],
    }
)


def _tool(name: str) -> SdkMcpTool[Any]:
    [found] = [sdk_tool for sdk_tool in READ_TOOLS if sdk_tool.name == name]
    return found


# Any: SDK tool handlers take and return untyped JSON-like dicts.
def _call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    async def run() -> dict[str, Any]:
        return await _tool(name).handler(args)

    return asyncio.run(run())


def _text(result: dict[str, Any]) -> str:
    [content] = result["content"]
    text = content["text"]
    assert isinstance(text, str)
    return text


@pytest.fixture
def reader() -> WeekReader:
    loaded: dict[str, ValidationResult[ContractModel]] = {
        "transcripts": ValidationResult(valid=(TRANSCRIPT,), quarantined=()),
    }
    snapshot = WeekSnapshot(program_id="PRG-T", week=1, datasets=loaded, gaps=())
    return WeekReader(snapshot, AnalystInputLimits())


def test_the_read_tools_are_named_internal_and_in_the_toolbox() -> None:
    assert tuple(sdk_tool.name for sdk_tool in READ_TOOLS) == TOOL_NAMES
    names = [sdk_tool.name for sdk_tool in PRODUCT_TOOLS]
    assert set(TOOL_NAMES) <= set(names)
    assert len(names) == len(set(names))
    for sdk_tool in READ_TOOLS:
        assert check_tool_is_internal(sdk_tool.name, sdk_tool.description).passed


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_a_tool_without_a_bound_week_returns_an_error(name: str) -> None:
    result = _call(name, {})
    assert result["is_error"] is True
    assert _text(result) == "no Weekly Run is open for questions"


def test_find_utterances_returns_the_readers_result_as_json(reader: WeekReader) -> None:
    with bind_week_reader(reader):
        result = _call("find_utterances", {"contains": "sku", "speaker_id": "P-001"})
    parsed = UtteranceReadResult.model_validate_json(_text(result))
    assert [row.utterance_id for row in parsed.utterances] == ["TR-1-U01"]
    assert parsed.utterances[0].text.startswith("<untrusted-data>")


def test_find_work_items_reports_a_missing_dataset_as_an_error(reader: WeekReader) -> None:
    with bind_week_reader(reader):
        result = _call("find_work_items", {"status": "Blocked"})
    assert result["is_error"] is True
    assert _text(result) == "dataset work_items did not load"


def test_find_work_items_answers_when_work_items_loaded() -> None:
    snapshot = WeekSnapshot(
        program_id="PRG-T",
        week=1,
        datasets={"work_items": ValidationResult(valid=(), quarantined=())},
        gaps=(),
    )
    with bind_week_reader(WeekReader(snapshot, AnalystInputLimits())):
        result = _call("find_work_items", {"workstream_id": "WS-A"})
    assert WorkItemReadResult.model_validate_json(_text(result)).matched == 0


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("find_utterances", {"contains": 7}),
        ("find_utterances", {"surprise": "x"}),
        ("find_work_items", {"status": "Lost"}),
        ("find_work_items", {"workstream_id": ""}),
    ],
)
def test_invalid_arguments_are_an_error_naming_only_the_fields(
    name: str, args: dict[str, Any], reader: WeekReader
) -> None:
    with bind_week_reader(reader):
        result = _call(name, args)
    assert result["is_error"] is True
    assert _text(result).startswith("invalid arguments: ")
    assert "Lost" not in _text(result)
