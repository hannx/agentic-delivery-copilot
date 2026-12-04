"""Start a Weekly Run: check the Program and week, load the week, create the run (FR-9).

The AD-1 pipeline, in a fixed order: the loaded week is validated (quarantine counted, failed
or turned-off operations recorded as data gaps) and its source text marked; the compute step
fills the run's Fact Registry and raises the code Signals (a step without its data is
skipped, never fatal), whose IDs are continued from the previous final week so the analysts
see them; the agent steps (the Risk, Finance and Scope Analysts) then run as parallel,
independent calls under the run's spend cap, each seeing only the code Signals and facts
computed before it and the DM's request (FR-44, FR-45). Once every call has ended, code
merges and links the analysts' Signals with code's and continues them all from the previous
final week, assigning every ``signal_id`` once (``build_run_signals``, AD-6). The run's end
time is recorded, a run folder in review is created with its run record, the Run Report
page is built, rendered and written into ``review/`` (FR-17, NFR-4), and the run and its
merged Signals are recorded in the Program's state (FR-73). Each suspected prompt injection
in the week's source text writes one ``injection_suspected`` Error Log entry, from the same
check that raises its Signal (FR-46, AD-7). After the merge, the verification gate checks
every analyst Claim, sends failing ones back to their analyst and keeps those still failing
as unverified (Story 3.9); if it revised a Claim or left one unverified, the Signals are
merged and linked again from the gated outputs. The run record's agent budget is taken after
the gate, so it counts the revision calls. The run's Review Items (what the DM can
override) are built from the same inputs, the Overrides carried from the previous final
week are shown on the page, and the items are recorded with the run (FR-25, Story 5.1). A
run with agent calls then drafts the SteerCo Pack (:mod:`~delivery_copilot.application.run_pack`,
Story 5.7) when given a drafter; its first version is saved once the run is recorded.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC
from pathlib import Path

from delivery_contracts.error_log import ErrorLogEntry
from delivery_contracts.program import Program
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import Signal
from delivery_copilot.application.agent_steps import (
    AgentInputs,
    AgentRunContext,
    AgentStep,
    LLMFactory,
    run_agent_steps,
)
from delivery_copilot.application.compute import discover_compute_steps
from delivery_copilot.application.overrides import run_review
from delivery_copilot.application.run_pack import PackDrafter
from delivery_copilot.application.run_report import discover_sections
from delivery_copilot.application.support_verifier import SupportVerifier
from delivery_copilot.application.verification_gate import run_verification_gate
from delivery_copilot.domain.agent_run import AgentRunSummary
from delivery_copilot.domain.checks import error_log_entry
from delivery_copilot.domain.compute import ComputeInputs, ComputeResult, ComputeStep, run_compute
from delivery_copilot.domain.errors import (
    InvalidRequestError,
    UnknownProgramError,
    WeekOutOfRangeError,
)
from delivery_copilot.domain.history import PreviousWeek, RunHistory, continue_signals
from delivery_copilot.domain.id_collisions import check_id_collisions
from delivery_copilot.domain.injections import week_injections
from delivery_copilot.domain.overrides import ReviewItem, RunReview, review_items
from delivery_copilot.domain.run_pack import RunPack
from delivery_copilot.domain.run_report import ReportInputs, SectionSpec, build_run_report
from delivery_copilot.domain.run_signals import RunSignals, build_run_signals
from delivery_copilot.domain.runs import AgentBudgetRecord, RunRecord, WeekSnapshot, make_run_id
from delivery_copilot.ports.artifact import ArtifactPort
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.llm import LLMPort
from delivery_copilot.ports.run_store import RunStorePort
from delivery_copilot.ports.source import SourcePort
from delivery_copilot.ports.state import ErrorLogPort, StatePort
from delivery_copilot.ports.trace import TracePort

logger = logging.getLogger(__name__)

FIRST_WEEK = 1

TracerFactory = Callable[[str], TracePort]
"""Builds the run's tracer from its run ID."""


@dataclass(frozen=True)
class StartedRun:
    """A run created in review: record, folder, loaded week, Run Report page, its Signals."""

    record: RunRecord
    run_folder: Path
    snapshot: WeekSnapshot
    report_path: Path
    computed: ComputeResult = field(default_factory=ComputeResult.empty)
    """The run's Fact Registry, code Signals (with their final IDs) and compute failures."""
    history: RunHistory = field(default_factory=RunHistory)
    """The previous final week it was compared with, if any, and its Signals with status."""
    signals: tuple[Signal, ...] = ()
    """Every Signal of the run (code and analysts, merged) with its final ID."""
    agents: AgentRunSummary | None = None
    """The agent steps after the verification gate; None for a run without agent steps."""
    run_signals: RunSignals | None = None
    """The merged Signals with the analysts' re-IDed work (Risks, CR Candidates, RAG)."""
    error_log: tuple[ErrorLogEntry, ...] = ()
    """The Error Log entries the run wrote (injections, gate findings, failed calls)."""
    pack: RunPack | None = None
    """The outcome of drafting the SteerCo Pack; None when the run was not asked for one."""
    pack_paths: tuple[Path, ...] = ()
    """The files of the pack's first version; none without a pack."""


def _record_injections(
    snapshot: WeekSnapshot, *, error_log: ErrorLogPort, run_id: str, clock: Clock
) -> None:
    """Write one Error Log entry per suspected injection in the loaded week (AD-7)."""
    for found in week_injections(snapshot):
        error_log.record_error(
            error_log_entry(
                found.result,
                program_id=snapshot.program_id,
                run_id=run_id,
                recorded_at=clock.now(),
            )
        )


def _gate_changed(agents: AgentRunSummary) -> bool:
    return any(part.revisions or part.unverified_claims for part in agents.parts)


@dataclass(frozen=True)
class _AgentRun:
    """What the run's agent steps and verification gate share."""

    steps: Sequence[AgentStep]
    inputs: AgentInputs
    context: AgentRunContext
    llm: LLMPort
    error_log: ErrorLogPort
    clock: Clock
    support_verifier: SupportVerifier | None

    async def run(self, previous: PreviousWeek | None, request: str | None) -> _AgentOutcome:
        """Run the steps, merge their Signals, gate their Claims and merge again if needed."""
        agents = await run_agent_steps(
            self.steps,
            self.inputs,
            context=self.context,
            llm_factory=lambda _context: self.llm,
            error_log=self.error_log,
            clock=self.clock,
        )
        run_signals = self.merge(agents, previous, request)
        agents = await run_verification_gate(
            agents,
            self.steps,
            self.inputs,
            context=self.context,
            llm=self.llm,
            error_log=self.error_log,
            clock=self.clock,
            support_verifier=self.support_verifier,
        )
        if _gate_changed(agents):
            run_signals = self.merge(agents, previous, request)
        return _AgentOutcome(agents, run_signals)

    def merge(
        self, agents: AgentRunSummary | None, previous: PreviousWeek | None, request: str | None
    ) -> RunSignals:
        """Merge the run's code and analyst Signals and give each its final ID."""
        return build_run_signals(
            snapshot=self.inputs.snapshot,
            config=self.inputs.config,
            computed=self.inputs.computed,
            agents=agents,
            previous=previous,
            request=request,
        )


@dataclass(frozen=True)
class _AgentOutcome:
    agents: AgentRunSummary
    run_signals: RunSignals


def _check_arguments(
    request: str | None, agent_steps: Sequence[AgentStep], llm_factory: LLMFactory | None
) -> None:
    if request is not None and not request.strip():
        msg = "request must not be blank"
        raise InvalidRequestError(msg)
    if agent_steps and llm_factory is None:
        msg = "agent steps need an llm_factory"
        raise ValueError(msg)


def _served_program(programs: tuple[Program, ...], program_id: str) -> Program:
    for program in programs:
        if program.program_id == program_id:
            return program
    served = ", ".join(sorted(program.program_id for program in programs)) or "none"
    msg = f"Program {program_id} is configured but the source does not serve it; served: {served}"
    raise UnknownProgramError(msg)


def _check_week(program: Program, week: int) -> None:
    if not FIRST_WEEK <= week <= program.weeks:
        msg = (
            f"week {week} is outside Program {program.program_id} "
            f"(weeks {FIRST_WEEK}-{program.weeks})"
        )
        raise WeekOutOfRangeError(msg)


def _review(
    state: StatePort,
    record: RunRecord,
    previous: PreviousWeek | None,
    items: tuple[ReviewItem, ...],
) -> RunReview:
    """The run's Review Items with the Overrides carried from the previous final week."""
    return run_review(
        state,
        program_id=record.program_id,
        run_id=record.run_id,
        previous_run_id=None if previous is None else previous.run_id,
        items=items,
    )


async def start_weekly_run(  # noqa: PLR0913  # one keyword per port the use case needs
    *,
    config: ProgramConfig,
    week: int,
    request: str | None,
    source: SourcePort,
    run_store: RunStorePort,
    state: StatePort,
    clock: Clock,
    tracer_factory: TracerFactory,
    renderer: ArtifactPort,
    sections: Sequence[SectionSpec] | None = None,
    compute_steps: Sequence[ComputeStep] | None = None,
    agent_steps: Sequence[AgentStep] = (),
    llm_factory: LLMFactory | None = None,
    support_verifier: SupportVerifier | None = None,
    pack_drafter: PackDrafter | None = None,
) -> StartedRun:
    """Start the Weekly Run of ``week``: load and validate it and create its run folder.

    Args:
        config: The validated Program config.
        week: The Program week to run.
        request: The DM's request, stored verbatim in the run record and not interpreted.
        source: Where the Program week is read.
        run_store: Writes the run folder.
        state: Gives the previous final week and records the completed run.
        clock: Gives the run's start time, which makes its run ID.
        tracer_factory: Builds the run's tracer once the run ID exists.
        renderer: Renders the Run Report page.
        sections: The Run Report sections; discovered from the domain if None.
        compute_steps: The compute steps (facts and Signal checks); discovered if None.
        agent_steps: Agent calls to make after compute, in parallel, under the run's spend
            cap; their Signals are merged with code's once every call has ended, and their
            Claims go through the verification gate.
        llm_factory: Builds the run's guarded LLMPort; needed when there are agent steps.
            It is called once per run: the steps and the gate's revisions share the port.
        support_verifier: Switches on the model check of Citation support in the verification
            gate (Story 3.10); None checks Claims with code only.
        pack_drafter: Drafts the SteerCo Pack after the agent steps and saves its first
            version; None, or a run without agent steps, has no pack.

    Raises:
        ValueError: If there are agent steps but no ``llm_factory``.
        InvalidRequestError: If ``request`` is given but blank.
        UnknownProgramError: If the source does not serve the configured Program.
        WeekOutOfRangeError: If ``week`` is outside the Program's weeks.
        SourceUnavailableError: If the source cannot be reached.
        IdCollisionError: If two records of one entity type in the week share an ID.
        RunFolderExistsError: If the run folder already exists.
        ComputeStepError: If a compute step is malformed.
        FactRegistryError: If a compute step produces a fact the registry refuses.
        RunReportSectionError: If a Run Report section is malformed.
        RunReportTemplateError: If a Run Report section cannot be rendered.
        StateError: If the state cannot be read or the run cannot be recorded.
    """
    _check_arguments(request, agent_steps, llm_factory)
    steps = discover_compute_steps() if compute_steps is None else compute_steps
    program = _served_program(await source.list_programs(), config.program_id)
    _check_week(program, week)
    started_at = clock.now()
    run_id = make_run_id(week, started_at)
    tracer = tracer_factory(run_id)
    try:
        snapshot = await source.load_week(program.program_id, week)
        check_id_collisions(snapshot)  # before any compute or run folder
        record = RunRecord.from_snapshot(
            run_id=run_id,
            snapshot=snapshot,
            request=request,
            created_at=started_at,
            config=config,
        )
        previous = state.previous_final(program.program_id, week)
        computed = run_compute(ComputeInputs(snapshot=snapshot, config=config), steps)
        history = continue_signals(computed.signals, previous)
        computed = replace(computed, signals=history.current_signals)
        agents: AgentRunSummary | None = None
        llm: LLMPort | None = None
        context = AgentRunContext(
            program_id=program.program_id,
            run_id=run_id,
            run_folder=run_store.run_folder(record),
            tracer=tracer,
        )
        if agent_steps and llm_factory is not None:
            llm = llm_factory(context)
            outcome = await _AgentRun(
                steps=agent_steps,
                inputs=AgentInputs(
                    record=record, snapshot=snapshot, config=config, computed=computed
                ),
                context=context,
                llm=llm,
                error_log=state,
                clock=clock,
                support_verifier=support_verifier,
            ).run(previous, request)
            agents, run_signals = outcome.agents, outcome.run_signals
            budget = AgentBudgetRecord.from_summary(agents)
            record = record.model_copy(update={"agent_budget": budget})
        else:
            run_signals = build_run_signals(
                snapshot=snapshot,
                config=config,
                computed=computed,
                agents=None,
                previous=previous,
                request=request,
            )
        history = run_signals.history
        computed = replace(computed, signals=run_signals.code_signals)
        record = record.model_copy(update={"finished_at": clock.now().astimezone(UTC)})
        _record_injections(snapshot, error_log=state, run_id=run_id, clock=clock)
        inputs = ReportInputs(
            record=record,
            snapshot=snapshot,
            config=config,
            run_cost=tracer.cost_summary(),
            computed=computed,
            history=history,
            agents=agents,
            error_log=state.error_log(program.program_id, run_id),
            run_signals=run_signals,
        )
        items = review_items(inputs)
        inputs = replace(inputs, review=_review(state, record, previous, items))
        drafted = None
        if pack_drafter is not None and llm is not None:
            drafted = await pack_drafter.draft(inputs, program, llm=llm, context=context)
            inputs = pack_drafter.with_pack(inputs, drafted, context)
            record = inputs.record
        report = build_run_report(inputs, discover_sections() if sections is None else sections)
        html = renderer.render_run_report(report)  # before the folder: a failure leaves none
        run_folder = run_store.create_run(record)
        report_path = run_store.write_run_report(record, html)
        state.record_run(record, history, computed.registry)
        state.record_review_items(record, items)
        saved = (
            () if drafted is None or pack_drafter is None else pack_drafter.save(record, drafted)
        )
    finally:
        tracer.flush()
    logger.info(
        "Run %s created: %d quarantined records, %d data gaps, %d facts, %d code Signals, "
        "%d Signals after the merge, %d compute steps not run",
        run_id,
        snapshot.quarantined_count,
        len(snapshot.gaps),
        len(computed.registry),
        len(computed.signals),
        len(run_signals.signals),
        len(computed.failures),
        extra={
            "run_id": run_id,
            "quarantined_count": snapshot.quarantined_count,
            "gap_count": len(snapshot.gaps),
            "fact_count": len(computed.registry),
            "signal_count": len(computed.signals),
            "merged_signal_count": len(run_signals.signals),
            "compute_failure_count": len(computed.failures),
        },
    )
    return StartedRun(
        record=record,
        run_folder=run_folder,
        snapshot=snapshot,
        report_path=report_path,
        computed=computed,
        history=history,
        signals=run_signals.signals,
        agents=inputs.agents,
        run_signals=run_signals,
        error_log=tuple(inputs.error_log),
        pack=inputs.pack,
        pack_paths=saved,
    )
