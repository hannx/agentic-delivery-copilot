"""Integration: the dev seed's ten weeks, run and finalised in a fresh scope, then scored.

The source is the real synthetic MCP server, in process; there are no agent steps, so no
model is called. The expected storyline outcomes are worked out by hand from the answer key
(``evals/answer_keys/42/answer_key.json``) and the code checks that exist today:

- The only code check that raises a storyline's Signal is the RAID check: a category 5 Signal
  anchored to each Blocked critical-path Dependency. SL-5 (Item Master risk to Mock Cutover)
  expects exactly that, a category 5 Signal on DEP-01, from its detection week 5. So SL-5 is
  raised in week 5: on time, 0 weeks early.
- SL-1 expects category 2 and 3 Signals on Work Items (INT-830, ...); the finance check raises
  its category 3 overspend on the Workstream alone, which shares no specific anchor, so it
  does not link (owner decision D2). SL-2 expects a category 5 Signal on an Assumption, SL-3
  category 2 and 4 Signals, SL-4 and SL-6 category 5 Signals on bug Work Items and an
  utterance: no code check raises those. All five are missed.

So 1 of 6 storylines is on time.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from mcp import Client

from delivery_contracts.program_config import SourceConfig
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.bootstrap.eval_run import EvalWeekRunner, weekly_agent_parts
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import DEFAULT_RUNS_DIR
from delivery_copilot.ports.source import SourcePort
from delivery_copilot.ports.trace import TracePort
from evals.command import EvalCollaborators, EvalRequest, run_eval_command
from mcp_delivery_data.server import create_server

START = datetime(2026, 12, 1, 9, 0, 0, tzinfo=UTC)
EVAL_ID = "eval-20261201T090000Z"


class _TickingClock:
    def __init__(self) -> None:
        self.current = START

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


def _in_process_source(config: SourceConfig) -> SourcePort:
    server = create_server()
    return McpSource(lambda: Client(server), timeout_seconds=config.timeout_seconds)


def _tracer(run_id: str) -> TracePort:
    return build_tracer(run_id, env={})


def _tree(folder: Path) -> list[tuple[str, int]]:
    if not folder.exists():
        return []
    return sorted(
        (str(path.relative_to(folder)), path.stat().st_mtime_ns) for path in folder.rglob("*")
    )


@pytest.fixture
def config_dir(tmp_path: Path, repo_root: Path) -> Path:
    folder = tmp_path / "programs"
    shutil.copytree(repo_root / "config" / "programs", folder)
    return folder


def test_dev_seed_weeks_1_to_10(config_dir: Path, tmp_path: Path) -> None:
    program_runs_before = _tree(DEFAULT_RUNS_DIR)
    lines: list[str] = []
    collaborators = EvalCollaborators(
        week_runner=EvalWeekRunner(
            config_dir=config_dir,
            env={},
            source_factory=_in_process_source,
            clock=_TickingClock(),
            tracer_factory=_tracer,
        ),
        agent_parts=lambda program_id: weekly_agent_parts(program_id, config_dir),
        head_is_tagged=lambda: False,
        now=lambda: START,
        eval_root=tmp_path / "eval_runs",
        echo=lines.append,
        confirm=lambda prompt: False,
    )

    code = run_eval_command(EvalRequest(seed="dev", weeks="1-10"), collaborators)

    text = "\n".join(lines)
    assert code == 0, text
    scope = tmp_path / "eval_runs" / EVAL_ID / "dev-r1"
    assert (scope / "PRG-ERP" / "state.sqlite3").is_file()
    finals = sorted(path.parent.name[:2] for path in (scope / "PRG-ERP").glob("*/final"))
    assert finals == [f"{week:02d}" for week in range(1, 11)]
    assert _tree(DEFAULT_RUNS_DIR) == program_runs_before
    assert "This eval makes no model calls and costs nothing" in text
    assert "1 of 6 on time (target ≥ 5, provisional)" in text
    assert "SL-5 Item Master risk to Mock Cutover: detection week 5, first raised week 5: " in text
    assert "Precision: " in text
    assert "Recall: " in text
    assert "False positives for manual review: " in text
    assert "Spend: $0.00 of the $20.00 full-eval cap." in text

    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    card = result["scorecards"][0]["scorecard"]
    statuses = {item["storyline_id"]: item["status"] for item in card["storylines"]}
    assert statuses == {
        "SL-1": "missed",
        "SL-2": "missed",
        "SL-3": "missed",
        "SL-4": "missed",
        "SL-5": "on time",
        "SL-6": "missed",
    }
    assert [run["week"] for run in result["execution"]["runs"]] == list(range(1, 11))
    assert result["agent_parts"] == []
