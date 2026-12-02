"""Integration: the dev seed's Follow-up case (UJ-1) on week 10, with a fake orchestrator.

The source is the real synthetic MCP server, in process. The Weekly Run runs without its
analysts (no model); the eval itself is not code-only, so it asks the answer key's Follow-up
question once on repeat 1's week 10 run through the product's ``ask_weekly``. The
orchestrator is the demo's fake (``scripts/demo_fake_followup.py``): it calls the real SKU
ranking tool, so the SKU set comes from code, and answers in two Claims citing its facts.
By hand from ``evals/answer_keys/42/answer_key.json``: the key's Pareto set is 8 SKUs, the
ranking tool returns the same 8, so the case passes with 2 of 2 Claims cited. The tracer is
in memory, so there is no trace link.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from demo_fake_followup import FakeOrchestrator
from mcp import Client

from delivery_contracts.program_config import SourceConfig
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.bootstrap.eval_run import EvalFollowupAsker, EvalWeekRunner
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.ports.llm import LLMPort
from delivery_copilot.ports.source import SourcePort
from delivery_copilot.ports.trace import TracePort
from evals.command import EvalCollaborators, EvalRequest, run_eval_command
from mcp_delivery_data.server import create_server

START = datetime(2026, 12, 1, 9, 0, 0, tzinfo=UTC)
EVAL_ID = "eval-20261201T090000Z"
KEY_SKUS = [
    "SKU-11526",
    "SKU-29484",
    "SKU-95848",
    "SKU-24802",
    "SKU-30568",
    "SKU-39358",
    "SKU-91033",
    "SKU-63907",
]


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


def _fake_orchestrator(context: AgentRunContext) -> LLMPort:
    return FakeOrchestrator(context.tracer)


@pytest.fixture
def config_dir(tmp_path: Path, repo_root: Path) -> Path:
    folder = tmp_path / "programs"
    shutil.copytree(repo_root / "config" / "programs", folder)
    return folder


def test_dev_seed_followup_case_passes_on_week_10(config_dir: Path, tmp_path: Path) -> None:
    clock = _TickingClock()
    lines: list[str] = []
    collaborators = EvalCollaborators(
        week_runner=EvalWeekRunner(
            config_dir=config_dir,
            env={},
            source_factory=_in_process_source,
            clock=clock,
            tracer_factory=_tracer,
            agent_steps=(),
        ),
        agent_parts=lambda program_id: (),
        head_is_tagged=lambda: False,
        now=lambda: START,
        eval_root=tmp_path / "eval_runs",
        echo=lines.append,
        confirm=lambda prompt: False,
        followup_asker=EvalFollowupAsker(
            config_dir=config_dir,
            env={},
            source_factory=_in_process_source,
            clock=clock,
            llm_factory=_fake_orchestrator,
        ),
    )

    code = run_eval_command(EvalRequest(seed="dev", weeks="10-10", assume_yes=True), collaborators)

    text = "\n".join(lines)
    assert code == 0, text
    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    [run] = result["execution"]["runs"]
    assert (
        "Follow-up case (UJ-1): pass\n"
        "  Question: Which 20% of SKUs block 80% of UAT scenarios?\n"
        f"  Run {run['run_id']}; SKUs 8 of 8 match the answer key; "
        "every Claim cited: yes (2 of 2)\n"
    ) in text
    # The fake reports $0.08 a call; one answer call, no revision.
    assert "  Cost $0.08; trace: no trace" in text
    case = result["followup"]
    assert case["outcome"] == "pass"
    assert case["run_id"] == run["run_id"]
    assert sorted(case["found_sku_ids"]) == sorted(KEY_SKUS)
    assert (case["claims"], case["cited_claims"], case["every_claim_cited"]) == (2, 2, True)
    assert case["trace_link"] is None
