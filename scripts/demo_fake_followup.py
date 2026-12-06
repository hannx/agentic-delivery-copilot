"""Owner demo: one Follow-up question on a demo run with a fake orchestrator; no model call.

Run ``uv run python scripts/demo_fake_run.py --week 5`` first, then
``uv run python scripts/demo_fake_followup.py --run <run_id> "Which SKUs block most UAT
scenarios?"``. It runs the real Follow-up (``ask_weekly``) on the stored week through the
in-process MCP source, with the orchestrator replaced by a fake that calls the real SKU
ranking tool (so every number is computed and registered by code) and answers with Claims
citing its facts. It prints the answer, values filled in by code, and the Follow-up Run
Report page. Runs are read from ``runs/demo`` unless ``--runs-dir`` says otherwise.
"""

from __future__ import annotations

import argparse
import sys
from collections import deque
from collections.abc import Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

from claude_agent_sdk import SdkMcpTool
from demo_fake_run import DEMO_RUNS_DIR, in_process_source
from pydantic import BaseModel

from delivery_contracts.claim_revision import ClaimRevisionOutput
from delivery_contracts.followup import FollowupAnswer
from delivery_copilot.agents.query_tools import RANK_SKUS, rank_skus_tool
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.followup import AnsweredFollowup
from delivery_copilot.bootstrap.followup import ask_weekly
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import DEFAULT_CONFIG_DIR
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.query_session import SkuRankingResult
from delivery_copilot.domain.tracing import TraceEvent, TraceKind, Usage
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.llm import LLMError, LLMPort, LLMRequest
from delivery_copilot.ports.trace import TracePort

CALL_USAGE: Final = Usage(input_tokens=2000, output_tokens=300)
CALL_COST: Final = Decimal("0.08")
"""What each fake call reports, so the page shows a cost; nothing is spent."""
LITERAL_CLAIM: Final = "The top SKU alone blocks 12 scenarios"
"""A Claim with a number the fake wrote itself: the verification gate must catch it."""


class FakeOrchestratorError(LLMError):
    """The fake orchestrator got a request it cannot answer."""


def _fact(fact_id: str) -> dict[str, str]:
    return {"kind": "fact", "fact_id": fact_id}


def _claims(ranking: SkuRankingResult) -> list[dict[str, Any]]:
    """The Claims of an answer from the ranking tool's result: fact tokens only."""
    blocked = ranking.blocked_scenarios.fact_id
    if ranking.pareto_scenario_share is None:
        return [
            {
                "text": f"No UAT scenario of the week is blocked: [[fact:{blocked}]].",
                "basis": "fact",
                "citations": [_fact(blocked)],
            }
        ]
    share = ranking.pareto_scenario_share.fact_id
    count = ranking.pareto_sku_count.fact_id
    total = ranking.sku_count.fact_id
    skus = ", ".join(ranking.pareto_sku_ids)
    return [
        {
            "text": f"[[fact:{count}]] of [[fact:{total}]] SKUs ({skus}) are the primary "
            f"blockers of [[fact:{share}]] of the [[fact:{blocked}]] blocked UAT scenarios.",
            "basis": "fact",
            "citations": [_fact(count), _fact(share), _fact(blocked)],
            "answers_request": True,
        },
        {
            "text": "Cleansing these SKUs first would unblock most of UAT.",
            "basis": "inference",
            "citations": [_fact(share)],
            "answers_request": True,
        },
    ]


class FakeOrchestrator:
    """Answers the Follow-up orchestrator's calls by calling the real SKU ranking tool.

    Args:
        tracer: Where each call is traced as an ``agent_call`` with a fixed cost.
        literal_claim: Add a Claim holding a literal number, for the gate to catch.
        revisions: What each revision call returns, in order; then no change.
        error: Raised by the first call instead of answering (a model failure or a stop).
        tools: The toolbox whose ranking tool it calls, as the SDK would; the product's
            ranking tool if it has none.
    """

    def __init__(
        self,
        tracer: TracePort | None = None,
        *,
        literal_claim: bool = False,
        revisions: Sequence[ClaimRevisionOutput] = (),
        error: BaseException | None = None,
        tools: Sequence[SdkMcpTool[Any]] = (),
    ) -> None:
        """Script the fake's answers."""
        self.tracer = tracer
        self.literal_claim = literal_claim
        self.revisions = deque(revisions)
        self.error = error
        self.ranking_tool = next((t for t in tools if t.name == RANK_SKUS), rank_skus_tool)
        # Any: requests ask for different output schemas.
        self.requests: list[LLMRequest[Any]] = []

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Return the scripted answer to ``request``.

        Raises:
            FakeOrchestratorError: If the request asks for an output the fake cannot give.
        """
        self.requests.append(request)
        self._trace(request)
        if self.error is not None:
            raise self.error
        if request.output_schema is FollowupAnswer:
            output: BaseModel = await self._answer()
        elif request.output_schema is ClaimRevisionOutput:
            output = self.revisions.popleft() if self.revisions else ClaimRevisionOutput()
        else:
            msg = f"the fake orchestrator cannot answer {request.output_schema.__name__}"
            raise FakeOrchestratorError(msg)
        if not isinstance(output, request.output_schema):  # pragma: no cover - by construction
            msg = f"the fake orchestrator built a {type(output).__name__}"
            raise FakeOrchestratorError(msg)
        return output

    async def _answer(self) -> FollowupAnswer:
        result = await self.ranking_tool.handler({})
        [content] = result["content"]
        if result.get("is_error"):
            msg = f"the ranking tool gave no answer: {content['text']}"
            raise FakeOrchestratorError(msg)
        ranking = SkuRankingResult.model_validate_json(content["text"])
        claims = _claims(ranking)
        if self.literal_claim:
            citation = _fact(ranking.sku_count.fact_id)
            claims.append({"text": LITERAL_CLAIM, "basis": "fact", "citations": [citation]})
        return FollowupAnswer.model_validate({"claims": claims})

    def _trace(self, request: LLMRequest[Any]) -> None:
        if self.tracer is None:
            return
        self.tracer.record(
            TraceEvent(
                kind=TraceKind.AGENT_CALL,
                name=request.role.value,
                role=request.role.value,
                usage=CALL_USAGE,
                cost_usd=CALL_COST,
            )
        )


def fake_orchestrator(context: AgentRunContext) -> LLMPort:
    """Return the fake orchestrator of one Follow-up, traced like a real call."""
    return FakeOrchestrator(context.tracer)


def ask_demo(  # noqa: PLR0913  # each option of a demo Follow-up, as a keyword
    *,
    run_id: str,
    question: str,
    runs_dir: Path = DEMO_RUNS_DIR,
    config_dir: Path = DEFAULT_CONFIG_DIR,
    clock: Clock | None = None,
    orchestrator: FakeOrchestrator | None = None,
) -> AnsweredFollowup:
    """Ask ``question`` on demo run ``run_id`` with the fake orchestrator."""

    def llm_factory(context: AgentRunContext) -> LLMPort:
        if orchestrator is None:
            return fake_orchestrator(context)
        orchestrator.tracer = context.tracer
        return orchestrator

    return ask_weekly(
        run_id=run_id,
        question=question,
        config_dir=config_dir,
        runs_dir=runs_dir,
        env={},
        source_factory=in_process_source,
        clock=clock,
        tracer_factory=lambda followup_id: build_tracer(followup_id, env={}),
        llm_factory=llm_factory,
    )


def summary(answered: AnsweredFollowup) -> str:
    """What the demo prints: the Follow-up, its answer and its page."""
    followup = answered.followup
    return "\n".join(
        (
            f"Follow-up {followup.followup_id} on run {followup.run_id} "
            f"(fake orchestrator, no model call).",
            f"Question: {followup.question}",
            answered.answer_text,
            f"Follow-up Run Report: {answered.report_path}",
        )
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Ask one demo Follow-up and print its answer and page; return the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--run", required=True, help="Run ID of a demo run.")
    parser.add_argument("--runs-dir", type=Path, default=DEMO_RUNS_DIR, help="Root of the runs.")
    parser.add_argument("question", help="The DM's question, in quotes.")
    options = parser.parse_args(argv)
    try:
        answered = ask_demo(
            run_id=options.run, question=options.question, runs_dir=options.runs_dir
        )
    except CopilotError as error:
        sys.stderr.write(f"Error: {error}\n")
        return 1
    sys.stdout.write(summary(answered) + "\n")
    return 0 if answered.answered else 1


if __name__ == "__main__":
    sys.exit(main())
