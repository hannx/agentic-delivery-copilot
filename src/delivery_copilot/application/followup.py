"""Ask a Follow-up question on a recorded week, without re-running the Weekly Run (Story 6.2).

The Follow-up Run (FR-10, FR-71, AD-1) is the one free-running agent of the product. One
handler, :func:`ask_followup`, takes the DM's typed question and:

1. refuses a blank question (:class:`InvalidRequestError`) and a run that is not recorded
   (:class:`UnknownRunError`), before anything is read or written;
2. reads the week again through SourcePort with the run's effective source config and
   refuses it if its dataset counts or data gaps differ from the run's record
   (:class:`SourceChangedError`);
3. rebuilds the Fact Registry from the run's stored facts and the facts earlier Follow-ups of
   the run added, gives the Follow-up its ID ``fu-<UTC timestamp>`` and its own tracer;
4. runs one agent step, the orchestrator (``followup_orchestrator``), through the agent step
   runner: the run's spend cap is checked before the call, the step's query tools register
   new facts in the registry, its read tools read the week bound for the call, and a stop
   or failure becomes a status with an Error Log entry;
5. sends the answer through the Story 3.9 verification gate unchanged: failing Claims are
   revised at most twice, the cap checked before each round, and those still failing kept as
   unverified with their reason;
6. renders the Follow-up Run Report, writes it and ``followup.json`` into the run's
   ``followups/<id>/`` folder (never into ``review/`` or ``final/``), and records the
   Follow-up and its new facts in state, append-only.

It never computes the week, calls the analysts or creates a run record. Error Log entries and
the trace use the Follow-up ID as their run ID, so its page lists its own entries.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from delivery_contracts.followup import FollowupAnswer
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig, SourceConfig
from delivery_copilot.agents.followup import build_followup_request
from delivery_copilot.agents.read_tools import bind_week_reader
from delivery_copilot.application.agent_steps import (
    AgentInputs,
    AgentRunContext,
    AgentStep,
    LLMFactory,
    run_agent_steps,
)
from delivery_copilot.application.support_verifier import SupportVerifier
from delivery_copilot.application.verification_gate import run_verification_gate
from delivery_copilot.application.weekly_run import TracerFactory
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.errors import (
    InvalidRequestError,
    RunFolderExistsError,
    UnknownRunError,
)
from delivery_copilot.domain.followup import (
    FOLLOWUP_PART,
    FollowupRecord,
    UnverifiedFollowupClaim,
    answer_text,
    check_source_unchanged,
    followup_folder_name,
    followup_registry,
    make_followup_id,
    new_facts,
    render_followup_inputs,
)
from delivery_copilot.domain.followup_report import build_followup_report
from delivery_copilot.domain.history import StoredRun
from delivery_copilot.domain.runs import AgentBudgetRecord
from delivery_copilot.domain.week_reads import WeekReader
from delivery_copilot.ports.artifact import FollowupArtifactPort
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.llm import LLMRequest
from delivery_copilot.ports.run_store import FollowupRunStorePort
from delivery_copilot.ports.source import SourcePort
from delivery_copilot.ports.state import FollowupStatePort

logger = logging.getLogger(__name__)

SourceFactory = Callable[[SourceConfig], SourcePort]
"""Builds the SourcePort from the run's effective source config."""


@dataclass(frozen=True)
class FollowupQuestion:
    """The DM's typed command: her question on one recorded run of a Program."""

    program_id: str
    run_id: str
    question: str


@dataclass(frozen=True)
class AnsweredFollowup:
    """A finished Follow-up: its record, its page and its answer as plain text."""

    followup: FollowupRecord
    report_path: Path
    answer_text: str
    """The answer with every value filled in by code, for the CLI."""

    @property
    def answered(self) -> bool:
        """Whether the orchestrator gave an answer (verified or not)."""
        return self.followup.answered


def followup_step(question: str, run_id: str) -> AgentStep:
    """Return the Follow-up's one agent step: the orchestrator answering ``question``.

    Its request is rebuilt from the inputs for each revision, so the facts a query tool
    registered during the first call are in the inputs of the revisions.
    """

    def build(inputs: AgentInputs) -> LLMRequest[FollowupAnswer]:
        task = render_followup_inputs(
            question,
            inputs.snapshot,
            inputs.computed.registry,
            inputs.computed.signals,
            run_id,
        )
        return build_followup_request(task)

    return AgentStep(part=FOLLOWUP_PART, role=AgentRole.FOLLOWUP_ORCHESTRATOR, build=build)


def _stored_run(state: FollowupStatePort, question: FollowupQuestion) -> StoredRun:
    if not question.question.strip():
        msg = "the question must not be blank"
        raise InvalidRequestError(msg)
    stored = state.stored_run(question.program_id, question.run_id)
    if stored is None:
        msg = f"run {question.run_id} is not recorded for Program {question.program_id}"
        raise UnknownRunError(msg)
    return stored


def _followup_record(  # noqa: PLR0913  # every part of the record is a keyword
    *,
    stored: StoredRun,
    question: str,
    followup_id: str,
    asked_at: datetime,
    part: AgentPartResult,
    budget: AgentBudgetRecord,
    new_fact_ids: tuple[str, ...],
) -> FollowupRecord:
    completed = part.status is AgentPartStatus.COMPLETED
    answer = part.output if completed and isinstance(part.output, FollowupAnswer) else None
    status = AgentPartStatus.FAILED if completed and answer is None else part.status
    record = stored.record
    return FollowupRecord.model_validate(
        {
            "followup_id": followup_id,
            "program_id": record.program_id,
            "run_id": record.run_id,
            "week": record.week,
            "run_status": stored.status,
            "question": question,
            "asked_at": asked_at,
            "folder": followup_folder_name(followup_id),
            "status": status,
            "status_text": AgentPartResult(part.part, part.role, status).status_text,
            "detail": part.detail,
            "answer": answer,
            "unverified": tuple(
                UnverifiedFollowupClaim(location=u.claim.location, reason=u.reason)
                for u in part.unverified_claims
            ),
            "revisions": part.revisions,
            "new_fact_ids": new_fact_ids,
            "agent_budget": budget,
        }
    )


async def ask_followup(  # noqa: PLR0913  # the question and one keyword per port it uses
    question: FollowupQuestion,
    *,
    config: ProgramConfig,
    source_factory: SourceFactory,
    state: FollowupStatePort,
    run_store: FollowupRunStorePort,
    clock: Clock,
    tracer_factory: TracerFactory,
    renderer: FollowupArtifactPort,
    llm_factory: LLMFactory,
    support_verifier: SupportVerifier | None = None,
) -> AnsweredFollowup:
    """Answer ``question`` on its recorded run and return the finished Follow-up.

    Args:
        question: The DM's question and the run it is about.
        config: The Program config; its sources are replaced by the run's effective source.
        source_factory: Builds the SourcePort from the run's effective source config.
        state: Gives the recorded run and its Follow-up facts; records the Follow-up.
        run_store: Names the run folder and writes the Follow-up's folder.
        clock: Gives the time the question was asked, which makes the Follow-up ID.
        tracer_factory: Builds the Follow-up's tracer from its Follow-up ID.
        renderer: Renders the Follow-up Run Report page.
        llm_factory: Builds the Follow-up's guarded LLMPort once its context exists.
        support_verifier: Judges Citation support in the verification gate; None checks the
            Claims with code only.

    Raises:
        InvalidRequestError: If the question is blank.
        UnknownRunError: If the run is not recorded for the Program, or has no folder.
        SourceUnavailableError: If the source cannot be reached.
        SourceChangedError: If the reloaded week differs from the run's record.
        RunFolderExistsError: If the Follow-up's folder already exists.
        RunReportTemplateError: If the page cannot be rendered.
        StateError: If the state cannot be read or the Follow-up cannot be recorded.
    """
    stored = _stored_run(state, question)
    record = stored.record
    effective = config.model_copy(update={"sources": (record.source,)})
    snapshot = await source_factory(record.source).load_week(record.program_id, record.week)
    check_source_unchanged(record, snapshot)
    registry = followup_registry(
        stored.facts, state.followup_facts(record.program_id, record.run_id)
    )
    known = {fact.fact_id for fact in registry}
    asked_at = clock.now().astimezone(UTC)
    followup_id = make_followup_id(asked_at)
    folder = run_store.followup_folder(record, followup_id)
    if folder.exists():  # before any model call: a clash found later would waste the spend
        msg = f"Follow-up folder {folder} already exists; ask again in a moment"
        raise RunFolderExistsError(msg)
    tracer = tracer_factory(followup_id)
    try:
        context = AgentRunContext(
            program_id=record.program_id,
            run_id=followup_id,
            run_folder=run_store.run_folder(record),
            tracer=tracer,
        )
        inputs = AgentInputs(
            record=record.model_copy(update={"request": None}),  # the question is in the task
            snapshot=snapshot,
            config=effective,
            computed=ComputeResult(
                registry=registry, signals=tuple(tracked.signal for tracked in stored.signals)
            ),
        )
        steps = (followup_step(question.question, record.run_id),)
        llm = llm_factory(context)
        with bind_week_reader(WeekReader(snapshot, effective.analyst_inputs)):
            agents = await run_agent_steps(
                steps,
                inputs,
                context=context,
                llm_factory=lambda _context: llm,
                error_log=state,
                clock=clock,
            )
            agents = await run_verification_gate(
                agents,
                steps,
                inputs,
                context=context,
                llm=llm,
                error_log=state,
                clock=clock,
                support_verifier=support_verifier,
            )
        added = new_facts(registry, known)
        followup = _followup_record(
            stored=stored,
            question=question.question,
            followup_id=followup_id,
            asked_at=asked_at,
            part=agents.parts[0],
            budget=AgentBudgetRecord.from_summary(agents),
            new_fact_ids=tuple(fact.fact_id for fact in added),
        )
        report = build_followup_report(
            followup, record, registry, state.error_log(record.program_id, followup_id)
        )
        html = renderer.render_followup_report(report)  # before the folder: a failure leaves none
        page = run_store.write_followup(record, followup, html=html, facts=added)
        state.record_followup(followup, added)
    finally:
        tracer.flush()
    logger.info(
        "Follow-up %s of run %s: %s, %d Claims, %d unverified, %d new facts",
        followup_id,
        record.run_id,
        followup.status.value,
        0 if followup.answer is None else len(followup.answer.claims),
        len(followup.unverified),
        len(added),
        extra={"followup_id": followup_id, "run_id": record.run_id},
    )
    return AnsweredFollowup(
        followup=followup, report_path=page, answer_text=answer_text(followup, registry)
    )
