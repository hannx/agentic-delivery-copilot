"""Regenerate the fake-model demo recording under ``tests/fixtures/demo_fake_recording/``.

Run ``uv run python scripts/record_fake_demo.py``. It runs ``copilot demo --record`` with a
fake model in place of the real one: no API key is read, no model is called, nothing is
spent. The recording is labelled ``fake-model``, so ``copilot demo`` replays it only with
``--allow-fake-model``; tests and CI replay it while no real recording is committed. Every
answer is canned: the demo's analysts (``demo_fake_run.py``), the Pack writer
(``sample_run_pack.py``), a Follow-up orchestrator that calls the real SKU ranking tool
(``demo_fake_followup.py``) and an editor that names a decision owner and the benefits
timing. Each role answers every call it gets, revision calls too, so a recording never
depends on how many calls a step makes.
"""

from __future__ import annotations

import argparse
import sys
import tempfile
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from claude_agent_sdk import SdkMcpTool
from demo_fake_followup import FakeOrchestrator
from demo_fake_run import CALL_COST, CALL_USAGE, FINANCE, VERDICTS, in_process_source, risk_output
from demo_fake_run import scope_output as week_five_scope
from pydantic import BaseModel
from sample_run_pack import run_core_output, run_cover_output, run_rest_output

from delivery_contracts.claim_revision import ClaimRevisionOutput
from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_editor import PackEditOutput, TextChange
from delivery_contracts.pack_writer import PackCoreOutput, PackRestOutput
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_copilot.adapters.llm_fake import FakeLLM, Responder
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.bootstrap.demo_record import SCRIPTED_EDITS, record_demo
from delivery_copilot.bootstrap.weekly_run import DEFAULT_CONFIG_DIR, REPO_ROOT
from delivery_copilot.domain.demo import DemoManifest
from delivery_copilot.ports.llm import LLMError, LLMPort, LLMRequest

FAKE_RECORDING: Final = REPO_ROOT / "tests" / "fixtures" / "demo_fake_recording"
OWNER_EDIT: Final = PackEditOutput(
    summary="Decision owner named",
    changes=(TextChange(location="decisions[0].owner", new_text="Client sponsor"),),
)
BENEFITS_EDIT: Final = PackEditOutput(
    summary="Benefits timing stated",
    changes=(
        TextChange(location="benefits.title", new_text="Benefits tracking starts after go-live"),
        TextChange(
            location="notes.benefits[0]", new_text="Say that tracking starts after go-live."
        ),
    ),
)
EDIT_ANSWERS: Final = dict(zip(SCRIPTED_EDITS, (OWNER_EDIT, BENEFITS_EDIT), strict=True))
"""The fake editor's answer to each scripted edit request."""
DEMO_RISK_ID: Final = "SIG-004-004"
DEMO_CR_ID: Final = "SIG-005-001"
"""The Review Items the demo's week 5 has: a Risk carried from week 4, a new CR Candidate."""


def demo_core_output() -> PackCoreOutput:
    """The sample core slides, naming the Review Items of the demo's own week 5."""
    core = run_core_output()
    risk = core.risks.rows[0].model_copy(update={"risk_id": DEMO_RISK_ID})
    request = core.change_requests[0].model_copy(update={"change_request_id": DEMO_CR_ID})
    return core.model_copy(
        update={
            "risks": core.risks.model_copy(update={"rows": (risk,)}),
            "change_requests": (request,),
        }
    )


PACK_ANSWERS: Final[Mapping[type[BaseModel], BaseModel]] = {
    PackCoreOutput: demo_core_output(),
    PackRestOutput: run_rest_output(),
    CoverMessageOutput: run_cover_output(),
}


class FakeDemoModelError(LLMError):
    """The fake model got a call it has no answer for."""


def _week(context: AgentRunContext) -> int:
    """The week of the run, from its folder ``05-20260406T090000Z``; a Follow-up's too."""
    return int(context.run_folder.name.split("-", 1)[0])


def _by_schema(answers: Mapping[type[BaseModel], BaseModel]) -> Responder:
    """Answer each call with the answer for its schema; a revision call changes nothing."""

    def respond(request: LLMRequest[Any]) -> BaseModel:
        if request.output_schema is ClaimRevisionOutput:
            return ClaimRevisionOutput()
        answer = answers.get(request.output_schema)
        if answer is None:
            msg = f"the fake model has no {request.output_schema.__name__} answer"
            raise FakeDemoModelError(msg)
        return answer

    return respond


def _editor(extra: Mapping[str, PackEditOutput]) -> Responder:
    """Answer an edit request with the answer written down for its text."""
    answers = {**EDIT_ANSWERS, **extra}

    def respond(request: LLMRequest[Any]) -> BaseModel:
        for text, answer in answers.items():
            if text in request.user_prompt:
                return answer
        msg = "the fake editor has no answer for this request"
        raise FakeDemoModelError(msg)

    return respond


class FakeDemoModel:
    """The fake model of the demo's recording: one answer per role and schema, every call.

    Args:
        edits: More edit requests and the fake editor's answer to each.
        scope: The Scope Analyst's answer in week 5 (``demo_fake_run``'s by default).
    """

    def __init__(
        self,
        edits: Mapping[str, PackEditOutput] | None = None,
        scope: ScopeAnalystOutput | None = None,
    ) -> None:
        """Write down the answers."""
        self.edits = dict(edits or {})
        self.scope = scope or week_five_scope()

    def answers(self, context: AgentRunContext) -> dict[AgentRole, Responder]:
        """Each role's answers in the run of ``context``."""
        week_five = _week(context) == 5  # noqa: PLR2004  # the week whose data the canned Claims cite
        scope = self.scope if week_five else ScopeAnalystOutput()
        return {
            AgentRole.RISK_ANALYST: _by_schema({type(risk_output()): risk_output()}),
            AgentRole.FINANCE_ANALYST: _by_schema({type(FINANCE): FINANCE}),
            AgentRole.SCOPE_ANALYST: _by_schema({ScopeAnalystOutput: scope}),
            AgentRole.SUPPORT_VERIFIER: VERDICTS,
            AgentRole.PACK_WRITER: _by_schema(PACK_ANSWERS),
            AgentRole.CONVERSATIONAL_EDITOR: _editor(self.edits),
        }

    def __call__(self, context: AgentRunContext, tools: Sequence[SdkMcpTool[Any]]) -> LLMPort:
        """Return the fake model of one run; the orchestrator calls tools from ``tools``."""
        fake = FakeLLM(
            self.answers(context), tracer=context.tracer, usage=CALL_USAGE, cost_usd=CALL_COST
        )
        return _Routed(fake, FakeOrchestrator(context.tracer, tools=tools))


class _Routed:
    """Sends the Follow-up orchestrator's calls to its fake, every other call to the rest."""

    def __init__(self, rest: LLMPort, orchestrator: LLMPort) -> None:
        self._rest = rest
        self._orchestrator = orchestrator

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Answer ``request`` from the fake of its role."""
        if request.role is AgentRole.FOLLOWUP_ORCHESTRATOR:
            return await self._orchestrator.call(request)
        return await self._rest.call(request)


def record_fake(
    recording: Path,
    model: Callable[..., LLMPort] | None = None,
    echo: Callable[[str], None] = print,
) -> DemoManifest:
    """Record the demo with the fake model into ``recording``; return its manifest.

    Every call is answered again: an earlier recording's answer is never reused.
    """
    with tempfile.TemporaryDirectory() as cache:
        return record_demo(
            recording=recording,
            cache=Path(cache),
            env={},
            config_dir=DEFAULT_CONFIG_DIR,
            source_factory=in_process_source,
            inner=model or FakeDemoModel(),
            reuse=False,  # a canned answer may change while its prompt does not
            echo=echo,
            confirm=lambda _prompt: True,
        )


def _print(line: str) -> None:
    sys.stdout.write(f"{line}\n")


def main(argv: Sequence[str] | None = None) -> int:
    """Regenerate the fake-model recording; return the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--recording", type=Path, default=FAKE_RECORDING, help="where to write")
    options = parser.parse_args(argv)
    manifest = record_fake(options.recording, echo=_print)
    sys.stdout.write(f"Recorded {len(manifest.steps)} steps (fake model).\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
