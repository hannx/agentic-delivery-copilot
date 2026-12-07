"""Owner demo: one Weekly Run with canned (fake) analyst outputs; no API key, no model call.

Run ``uv run python scripts/demo_fake_run.py --week 5``. It runs the real pipeline
(``run_weekly``) on the synthetic seed through the in-process MCP source, with the three
analysts replaced by canned outputs, and prints the run ID, its Run Report page and the
``copilot override`` commands to try on it. Runs go to ``runs/demo`` unless ``--runs-dir``
says otherwise; ``copilot`` takes the same ``--runs-dir``. The fake Scope Analyst cites a real
but irrelevant sentence and does not correct it, so the page's Verification gate section shows
what the support verifier (also a fake) does with it. Finalise week 5 and run week 6
to see an Override carried forward.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Mapping, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from fake_support_verifier import FakeVerdicts
from mcp import Client
from pydantic import BaseModel

from delivery_contracts.claim_revision import ClaimRevisionOutput
from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_contracts.source import SourceOperation
from delivery_contracts.support_verifier import SupportFinding
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.verification_gate import MAX_REVISIONS
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import DEFAULT_CONFIG_DIR, DEFAULT_RUNS_DIR, run_weekly
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.tracing import Usage
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.llm import LLMPort
from delivery_copilot.ports.source import SourcePort
from mcp_delivery_data.server import create_server

PROGRAM_ID: Final = "PRG-ERP"
DEMO_RUNS_DIR: Final = DEFAULT_RUNS_DIR / "demo"
DEP_ITEM: Final = {"kind": "work_item", "work_item_id": "INT-819"}
REGISTER_ITEM: Final = {"kind": "work_item", "work_item_id": "FIN-484"}
SAID: Final = {"kind": "utterance", "utterance_id": "TR-05-1-U08", "speaker_id": "P-009"}
IRRELEVANT: Final = {"kind": "utterance", "utterance_id": "TR-05-2-U02", "speaker_id": "P-007"}
"""A real sentence of the week, about a Work Item that is in progress."""
REHEARSAL: Final = "The legacy extract is Blocked, so the rehearsal load may fail"
REGISTER: Final = "The fixed asset register is in progress past its baseline date"
MILESTONE: Final = "DEP-01 is Blocked"
APPROVAL_STEP: Final = "The client asked for a second approval step"
VERDICTS: Final = FakeVerdicts(
    {
        REHEARSAL: SupportFinding.SUPPORTED,
        "Blocked": SupportFinding.SUPPORTED,
        REGISTER: SupportFinding.SUPPORTED,
        MILESTONE: SupportFinding.SUPPORTED,
        APPROVAL_STEP: SupportFinding.SUPPORTED,
    }
)
"""The fake support verifier: what a reader of the cited text would say of each Claim."""
REJECTING: Final = FakeVerdicts({**VERDICTS.findings, APPROVAL_STEP: SupportFinding.OTHER_SUBJECT})
"""The same for the demo, where that Claim cites the irrelevant sentence."""
MARGIN: Final = "margin_vs_plan.program"
CALL_USAGE: Final = Usage(input_tokens=1000, output_tokens=200)
CALL_COST: Final = Decimal("0.05")
"""What each fake call reports, so the page shows a run cost; nothing is spent."""


def _statement(text: str, *citations: Mapping[str, str]) -> dict[str, Any]:
    return {
        "text": text,
        "basis": "fact" if citations else "inference",
        "citations": list(citations),
    }


def _risk(
    description: dict[str, Any], reason: dict[str, Any], anchors: Mapping[str, list[str]]
) -> dict[str, Any]:
    return {
        "raid_type": "Risk",
        "description": description,
        "anchors": anchors,
        "likelihood": {"low": 4, "anchors": ["L4"], "reason": reason},
        "impact": {"low": 3, "anchors": ["I3"], "reason": _statement("The rehearsal may slip")},
    }


def risk_output(workstream_status: str = "Green") -> RiskAnalystOutput:
    """The Risk Analyst's canned output: two Risks and RAG Statuses for WS-FIN and MS-05."""
    return RiskAnalystOutput.model_validate(
        {
            "raid_entries": [
                _risk(
                    _statement(REHEARSAL, DEP_ITEM),
                    _statement("Blocked", DEP_ITEM),
                    {"dependency_ids": ["DEP-01"], "work_item_ids": ["INT-819"]},
                ),
                _risk(
                    _statement("Finance configuration may slip into testing"),
                    _statement(REGISTER, REGISTER_ITEM),
                    {"work_item_ids": ["FIN-484"]},
                ),
            ],
            "rag_statuses": [
                {
                    "subject_type": "Workstream",
                    "subject_id": "WS-FIN",
                    "status": workstream_status,
                    "reason": _statement("Finance work is on plan"),
                },
                {
                    "subject_type": "Milestone",
                    "subject_id": "MS-05",
                    "status": "Amber",
                    "reason": _statement(MILESTONE, DEP_ITEM),
                },
            ],
        }
    )


FINANCE: Final = FinanceAnalystOutput.model_validate(
    {
        "explanations": [
            {
                "topic": "margin",
                "statement": {
                    "text": f"Margin vs plan is [[fact:{MARGIN}]]",
                    "basis": "fact",
                    "citations": [{"kind": "fact", "fact_id": MARGIN}],
                },
            }
        ]
    }
)


def scope_output(citation: Mapping[str, str] = SAID) -> ScopeAnalystOutput:
    """The Scope Analyst's canned output: one CR Candidate citing ``citation``."""
    return ScopeAnalystOutput.model_validate(
        {
            "cr_candidates": [
                {
                    "source_type": "Transcript phrase",
                    "description": _statement(APPROVAL_STEP, citation),
                }
            ]
        }
    )


def in_process_source(config: SourceConfig) -> SourcePort:
    """The synthetic MCP source, served in this process (no subprocess, no network)."""
    server = create_server()
    return McpSource(
        lambda: Client(server),
        timeout_seconds=config.timeout_seconds,
        disabled_operations=config.disabled_operations,
    )


class FakeAnalysts:
    """Builds a run's model port: the fake LLM with one canned output per analyst."""

    def __init__(self, risk: RiskAnalystOutput | None = None) -> None:
        """Answer the Risk Analyst with ``risk`` (default :func:`risk_output`)."""
        self.outputs: dict[AgentRole, BaseModel] = {
            AgentRole.RISK_ANALYST: risk or risk_output(),
            AgentRole.FINANCE_ANALYST: FINANCE,
            AgentRole.SCOPE_ANALYST: scope_output(),
        }

    def canned(self) -> dict[AgentRole, Sequence[BaseModel] | FakeVerdicts]:
        """What each role of a run answers; the Claims are judged by :data:`VERDICTS`."""
        answers: dict[AgentRole, Sequence[BaseModel] | FakeVerdicts] = {
            role: [output] for role, output in self.outputs.items()
        }
        answers[AgentRole.SUPPORT_VERIFIER] = VERDICTS
        return answers

    def __call__(self, context: AgentRunContext) -> LLMPort:
        """Return the fake model of one run, traced like a real one."""
        return FakeLLM(
            self.canned(),
            tracer=context.tracer,
            usage=CALL_USAGE,
            cost_usd=CALL_COST,
        )


class CarelessAnalysts(FakeAnalysts):
    """The fake analysts, with a Claim that cites an irrelevant sentence and is not corrected."""

    def canned(self) -> dict[AgentRole, Sequence[BaseModel] | FakeVerdicts]:
        """As the others, with the irrelevant Citation and the verdict on it."""
        answers = super().canned()
        unchanged = [ClaimRevisionOutput()] * MAX_REVISIONS
        answers[AgentRole.SCOPE_ANALYST] = [scope_output(IRRELEVANT), *unchanged]
        answers[AgentRole.SUPPORT_VERIFIER] = REJECTING
        return answers


def run_demo_week(  # noqa: PLR0913  # each option of a demo week, as a keyword
    *,
    week: int,
    runs_dir: Path = DEMO_RUNS_DIR,
    config_dir: Path = DEFAULT_CONFIG_DIR,
    clock: Clock | None = None,
    analysts: FakeAnalysts | None = None,
    disabled_operations: Sequence[SourceOperation] = (),
    draft_pack: bool = False,
    trace_export: Path | None = None,
) -> StartedRun:
    """Run ``week`` of the demo Program with the fake analysts and return the run.

    The fake analysts draft no SteerCo Pack; ``draft_pack`` needs ``analysts`` that also
    answer the Pack writer's calls (``sample_pack_finalise.py``). With ``trace_export`` the
    run's redacted trace is written to ``<trace_export>/<run_id>.trace.json``.
    """
    return run_weekly(
        program_id=PROGRAM_ID,
        week=week,
        config_dir=config_dir,
        runs_dir=runs_dir,
        env={},
        source_factory=in_process_source,
        clock=clock,
        tracer_factory=lambda run_id: build_tracer(run_id, env={}, export_dir=trace_export),
        llm_factory=analysts or FakeAnalysts(),
        disabled_operations=disabled_operations,
        draft_pack=draft_pack,
    )


def _next_steps(started: StartedRun, runs_dir: Path) -> str:
    run_id = started.record.run_id
    where = f"--run {run_id} --runs-dir {runs_dir}"
    return "\n".join(
        (
            f"Run {run_id} created (fake analysts, no model call).",
            f"Run Report: {started.report_path}",
            "Its Verification gate section shows a Claim whose Citation does not support it.",
            "Try an Override (each asks for a reason when --reason is not given):",
            f"  uv run copilot override rag-status {where} --target WS-FIN --status Red "
            '--reason "Cutover rehearsal slipped"',
            f"  uv run copilot override false-positive {where} --target <Signal ID>",
            "Then finalise it and run the next week to see the Override carried forward:",
            f"  uv run copilot finalise {where}",
            f"  uv run python scripts/demo_fake_run.py --week {started.record.week + 1} "
            f"--runs-dir {runs_dir}",
        )
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run one demo week and print where to look and what to try; return the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--week", type=int, default=5, help="Program week to run (default 5).")
    parser.add_argument("--runs-dir", type=Path, default=DEMO_RUNS_DIR, help="Root of the runs.")
    options = parser.parse_args(argv)
    try:
        started = run_demo_week(
            week=options.week, runs_dir=options.runs_dir, analysts=CarelessAnalysts()
        )
    except CopilotError as error:
        sys.stderr.write(f"Error: {error}\n")
        return 1
    sys.stdout.write(_next_steps(started, options.runs_dir) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
