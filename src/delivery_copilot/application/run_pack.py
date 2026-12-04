"""Draft the SteerCo Pack inside a Weekly Run (AD-1, FR-18 to FR-21, G-5, Story 5.7).

After the run's Review Items are known, :meth:`PackDrafter.draft` drafts the pack and its
cover message under what is left of the run's spend cap, with every text check of the run's
records, and renders the review deck. A failed, stopped or crashed call never fails the run:
it leaves a notice for the Run Report and an Error Log entry. At the cap, or with an unknown
spend, no pack call is made. Once the run is recorded, :meth:`PackDrafter.save` writes version
1 into ``review/pack/`` and starts its edit log, so ``copilot edit`` works on it.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from datetime import UTC
from decimal import Decimal
from pathlib import Path
from typing import Final, Protocol

from delivery_contracts.error_log import ErrorType
from delivery_contracts.program import Program
from delivery_copilot.application.agent_steps import (
    AGENT_CALL_CHECK,
    AgentRunContext,
    Recorder,
)
from delivery_copilot.application.cover_message_writer import write_cover_message
from delivery_copilot.application.pack_edits import save_first_pack_version
from delivery_copilot.application.pack_writer import (
    CHECKED_CALLS,
    previous_pack_actions,
    write_checked_steerco_pack,
)
from delivery_copilot.domain.agent_run import STATUS_TEXTS, AgentPartStatus
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claim_checks import ClaimRecords
from delivery_copilot.domain.cover_message import (
    CLIENT_CHECK_REASON,
    LOCATION,
    PLACEHOLDER_BULLETS,
    CoverMessage,
    assemble_cover_message,
)
from delivery_copilot.domain.guards import check_spend
from delivery_copilot.domain.overrides import effective_state
from delivery_copilot.domain.pack_checks import unverified_item
from delivery_copilot.domain.pack_draft import OpenItem, PackDraft
from delivery_copilot.domain.pack_review import (
    PackReviewInputs,
    cover_text,
    deck_context,
    review_deck,
)
from delivery_copilot.domain.pack_versions import FIRST_VERSION, PackVersion, RenderedPack
from delivery_copilot.domain.pack_writer_inputs import PackWriterInputs
from delivery_copilot.domain.run_pack import PACK_LABEL, PackNotice, RunPack
from delivery_copilot.domain.run_report import ReportInputs
from delivery_copilot.domain.runs import AgentBudgetRecord, PackContext, RunRecord
from delivery_copilot.ports.artifact import PackArtifactPort
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.llm import (
    LLMBudgetExceededError,
    LLMError,
    LLMPort,
    LLMTimeoutError,
    LLMTurnLimitError,
)
from delivery_copilot.ports.run_store import PackVersionStorePort
from delivery_copilot.ports.state import ErrorLogPort, PackActionsStatePort, PackEditLogPort

ALL_CALLS: Final = CHECKED_CALLS + 1
"""The most pack calls of a run: the checked draft's and the cover message's; equal shares."""
COVER_LABEL: Final = "Cover message"
REST_LABEL: Final = "Budget, Actions and Appendix slides"
REST_STATUS: Final = "Placeholders: their call did not complete"
REVISION_LABEL: Final = "SteerCo Pack revision"

logger = logging.getLogger(__name__)


class PackDraftStatePort(ErrorLogPort, PackActionsStatePort, PackEditLogPort, Protocol):
    """Reads the previous actions; writes the Error Log and the pack's edit log."""


@dataclass(frozen=True)
class DraftedPack:
    """What drafting left: the outcome for the page and, if drafted, what version 1 is saved from.

    Attributes:
        outcome: Version 1, its open items and the notices.
        draft: The Pack writer's draft; None when there is no pack.
        rendered: Its review deck and cover message text.
        context: The pack's context for the run record.
    """

    outcome: RunPack
    draft: PackDraft | None = None
    rendered: RenderedPack | None = None
    context: PackContext | None = None


def _status(error: Exception) -> AgentPartStatus:
    if isinstance(error, LLMBudgetExceededError):
        return AgentPartStatus.STOPPED_AT_CAP
    if isinstance(error, LLMTurnLimitError):
        return AgentPartStatus.TURN_LIMIT
    if isinstance(error, LLMTimeoutError):
        return AgentPartStatus.TIMED_OUT
    return AgentPartStatus.FAILED


def _failed(what: str, error: Exception, recorder: Recorder) -> PackNotice:
    """Log the failed call of ``what`` and return its notice; a crash's message is not shown."""
    detail = error.detail if isinstance(error, LLMError) else None
    logger.warning("%s not drafted: %s", what, type(error).__name__)
    recorder.record(
        CheckResult.failed(
            AGENT_CALL_CHECK,
            ErrorType.AGENT_CALL_FAILED,
            f"{what} call failed: {detail or type(error).__name__}",
        )
    )
    return PackNotice(what, STATUS_TEXTS[_status(error)], detail)


@dataclass(frozen=True)
class _Run:
    """One run's drafting: its inputs, model, recorder and spend cap."""

    inputs: ReportInputs
    program: Program
    llm: LLMPort
    context: AgentRunContext
    recorder: Recorder

    def left(self, what: str) -> Decimal | None:
        """What is left of the run's cap; None, and an entry, when nothing more may be spent."""
        cap = self.inputs.config.run_budget.max_budget_usd
        cost = self.context.tracer.cost_summary()
        spend = check_spend(cost.cost_usd, cap, cost.calls_without_cost)
        if spend.passed:
            return cap - cost.cost_usd
        self.recorder.record(replace(spend, detail=f"{what} not drafted: {spend.detail}"))
        return None

    async def cover_message(
        self, inputs: PackWriterInputs, draft: PackDraft
    ) -> tuple[CoverMessage, tuple[PackNotice, ...]]:
        """The cover message, or placeholder bullets with the notice of why."""
        placeholder = assemble_cover_message(
            PLACEHOLDER_BULLETS, inputs, draft.pack.executive_summary
        )
        left = self.left(COVER_LABEL)
        if left is None:
            status = STATUS_TEXTS[AgentPartStatus.NOT_RUN]
            return placeholder, (PackNotice(COVER_LABEL, status),)
        try:
            return await write_cover_message(self.llm, inputs, draft, max_budget_usd=left), ()
        except Exception as error:  # a missing cover message must not lose the pack (NFR-4)
            return placeholder, (_failed(COVER_LABEL, error, self.recorder),)


def _cover_items(
    cover: CoverMessage, version: PackVersion, review: PackReviewInputs, recorder: Recorder
) -> tuple[OpenItem, ...]:
    """The cover message's placeholders and failed checks; each failure is logged."""
    found = [f for f in review.text_failures(version) if f.location.startswith(LOCATION)]
    for result in (*(f.result for f in found), cover.check):
        if not result.passed:
            recorder.record(replace(result, detail=f"Cover message: {result.detail}"))
    match = () if cover.check.passed else (OpenItem(LOCATION, cover.check.detail),)
    placeholders = cover.open_items[: len(cover.open_items) - len(cover.client_checks)]
    return (*placeholders, *(unverified_item(f, CLIENT_CHECK_REASON) for f in found), *match)


@dataclass(frozen=True)
class PackDrafter:
    """Drafts a Weekly Run's SteerCo Pack and saves its first version.

    Attributes:
        state: The Program's state.
        store: Writes the version into the run's review folder.
        artifact: Renders the review deck.
        clock: Gives the version's time.
    """

    state: PackDraftStatePort
    store: PackVersionStorePort
    artifact: PackArtifactPort
    clock: Clock

    async def draft(
        self, inputs: ReportInputs, program: Program, *, llm: LLMPort, context: AgentRunContext
    ) -> DraftedPack:
        """Draft the pack and its cover message; a model failure is an outcome, never raised.

        Args:
            inputs: The run so far, its Review Items included.
            program: The Program, for its name and dates.
            llm: The run's model port.
            context: The run the calls belong to; its tracer knows what was spent.
        """
        run = _Run(inputs, program, llm, context, Recorder(context, self.state, self.clock))
        left = run.left(PACK_LABEL)
        if left is None:
            notice = PackNotice(PACK_LABEL, STATUS_TEXTS[AgentPartStatus.NOT_RUN])
            return DraftedPack(RunPack(notices=(notice,)))
        try:
            return await self._draft(run, left)
        except Exception as error:  # a missing pack must not lose the run (NFR-4)
            notice = _failed(PACK_LABEL, error, run.recorder)
            return DraftedPack(RunPack(notices=(notice,)))

    async def _draft(self, run: _Run, left: Decimal) -> DraftedPack:
        inputs, record = run.inputs, run.inputs.record
        if inputs.review is None or inputs.run_signals is None:  # pragma: no cover
            msg = "a pack is drafted once the run's Review Items and Signals are known"
            raise ValueError(msg)
        signals = inputs.run_signals.signals
        pack_context = PackContext.of_week(run.program, record.week, inputs.config)
        review = PackReviewInputs(
            state=effective_state(inputs.review),
            records=ClaimRecords.from_snapshot(inputs.snapshot, signals, inputs.computed.registry),
            context=deck_context(record, pack_context),
        )
        writer_inputs = PackWriterInputs(
            program_id=record.program_id,
            program_name=pack_context.program_name,
            week=record.week,
            as_of=pack_context.as_of,
            meeting_date=pack_context.meeting_date,
            registry=review.registry,
            state=review.state,
            signals=signals,
            previous_actions=previous_pack_actions(self.state, record.program_id, record.week),
        )
        checked = await write_checked_steerco_pack(
            run.llm,
            writer_inputs,
            error_log=self.state,
            clock=self.clock,
            run_id=record.run_id,
            max_budget_usd=left * CHECKED_CALLS / ALL_CALLS,
            records=review.records,
        )
        cover, cover_notices = await run.cover_message(writer_inputs, checked.draft)
        version = PackVersion.from_draft(checked.draft, FIRST_VERSION, cover.bullets)
        notices = (
            *((PackNotice(REST_LABEL, REST_STATUS),) if checked.draft.cut_slides else ()),
            *((PackNotice(REVISION_LABEL, checked.note),) if checked.note else ()),
            *cover_notices,
        )
        items = (
            *checked.draft.open_items,
            *_cover_items(cover, version, review, run.recorder),
        )
        rendered = RenderedPack(
            self.artifact.render_steerco_pack(review_deck(version, review)),
            cover_text(version, review),
        )
        outcome = RunPack(version, items, notices, review.slides(version))
        return DraftedPack(outcome, checked.draft, rendered, pack_context)

    def with_pack(
        self, inputs: ReportInputs, drafted: DraftedPack, context: AgentRunContext
    ) -> ReportInputs:
        """Return the run's inputs with its pack: calls and entries counted, the end time later."""
        record = inputs.record
        cost = context.tracer.cost_summary()
        agents = None if inputs.agents is None else replace(inputs.agents, cost=cost)
        record = record.model_copy(
            update={
                "agent_budget": None if agents is None else AgentBudgetRecord.from_summary(agents),
                "finished_at": self.clock.now().astimezone(UTC),
                "pack_context": drafted.context,
            }
        )
        return replace(
            inputs,
            record=record,
            agents=agents,
            run_cost=cost,
            error_log=self.state.error_log(record.program_id, record.run_id),
            pack=drafted.outcome,
        )

    def save(self, record: RunRecord, drafted: DraftedPack) -> tuple[Path, ...]:
        """Write version 1 of the recorded run's pack and log it; none without a pack.

        Raises:
            RunFolderExistsError: If the version's file already exists.
            StateError: If its edit-log entry cannot be written; its files are gone by then.
        """
        version, rendered = drafted.outcome.version, drafted.rendered
        if version is None or drafted.draft is None or rendered is None:
            return ()
        saved = save_first_pack_version(
            drafted.draft,
            record=record,
            store=self.store,
            edit_log=self.state,
            clock=self.clock,
            renderer=lambda _version: rendered,
            cover_message=version.cover_message,
        )
        return saved.paths
