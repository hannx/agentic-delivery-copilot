"""The Pack writer: drafts the SteerCo Pack's slides by the SteerCo guideline (FR-19, FR-22).

The Pack writer role (Opus, with the ``steerco-guideline`` Skill from the Program config)
is called through LLMPort twice, each with the ``pack_writer`` prompt file ending with the
untrusted-data rule, and each with half the spend cap. The core call runs first and alone
makes a complete draft (stop rule, PRD §6.0); the rest call receives the core so the story
stays consistent. If the rest call fails, or ``core_only`` skips it, the non-core slides
become placeholders listed as open items and the pack still renders. Code assembles the
pack, adds the previous actions from state and the Benefits placeholder, and computes the
open items and the fact-token check.

:func:`write_checked_steerco_pack` adds the client-safe and number checks (FR-42, G-7, G-8):
every client-text block of the assembled draft is checked (:func:`check_pack_draft`), and the
failing blocks go back to the call that wrote them, with the ``pack_revision`` rule and the
marked block of failures, for at most :data:`MAX_REVISIONS` rounds; each round re-checks the
whole draft. Each failed check of each attempt writes one Error Log entry. Text written by
code is never sent to the model. What still fails stays in the draft as an ``unverified``
open item. Given the run's :class:`ClaimRecords`, each block gets every text check
(:func:`check_pack_text`: Citations, people, internal IDs, quotes too). A rest or revision
call that fails writes one Error Log entry.
"""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from decimal import Decimal
from typing import Final

from pydantic import BaseModel

from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_writer import PackCoreOutput, PackRestOutput
from delivery_contracts.steerco_pack import PreviousAction
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import with_untrusted_data_rule
from delivery_copilot.application.agent_steps import AGENT_CALL_CHECK
from delivery_copilot.application.verification_gate import MAX_REVISIONS
from delivery_copilot.domain.checks import CheckResult, error_log_entry
from delivery_copilot.domain.claim_checks import ClaimRecords
from delivery_copilot.domain.errors import StateError
from delivery_copilot.domain.pack_checks import (
    CheckedPackDraft,
    TextFailure,
    check_pack_draft,
    text_part,
    unverified_item,
)
from delivery_copilot.domain.pack_draft import PackDraft, assemble_pack_draft
from delivery_copilot.domain.pack_revision import mark_pack_revision
from delivery_copilot.domain.pack_text_checks import check_pack_text
from delivery_copilot.domain.pack_writer_inputs import (
    PackPart,
    PackWriterInputs,
    render_pack_writer_inputs,
)
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.llm import LLMCallError, LLMError, LLMPort, LLMRequest
from delivery_copilot.ports.state import ErrorLogPort, PackActionsStatePort

PACK_WRITER_PROMPT: Final = "pack_writer"
PACK_REVISION_PROMPT: Final = "pack_revision"
CALLS: Final = 2
"""The Pack writer's two calls share the spend cap equally."""
CHECKED_CALLS: Final = CALLS * (1 + MAX_REVISIONS)
"""The most calls of a checked draft: both parts drafted, then revised twice; equal shares."""
CODE_NOTE: Final = "written by code, not sent to the Pack writer"
CALL_NOTE: Final = "not revised further: the revision call failed ({error})"

logger = logging.getLogger(__name__)


def _system_prompt() -> str:
    return with_untrusted_data_rule(load_prompt(PACK_WRITER_PROMPT))


def build_pack_core_request(
    inputs: PackWriterInputs, *, max_budget_usd: Decimal | None = None
) -> LLMRequest[PackCoreOutput]:
    """Return the first call's request: the core slides and their notes."""
    return LLMRequest(
        role=AgentRole.PACK_WRITER,
        system_prompt=_system_prompt(),
        user_prompt=render_pack_writer_inputs(inputs, PackPart.CORE),
        output_schema=PackCoreOutput,
        max_budget_usd=max_budget_usd,
    )


def build_pack_rest_request(
    inputs: PackWriterInputs, core: PackCoreOutput, *, max_budget_usd: Decimal | None = None
) -> LLMRequest[PackRestOutput]:
    """Return the second call's request: Budget, Actions and Appendix, given the core."""
    return LLMRequest(
        role=AgentRole.PACK_WRITER,
        system_prompt=_system_prompt(),
        user_prompt=render_pack_writer_inputs(inputs, PackPart.REST, core),
        output_schema=PackRestOutput,
        max_budget_usd=max_budget_usd,
    )


async def write_steerco_pack(
    llm: LLMPort,
    inputs: PackWriterInputs,
    *,
    core_only: bool = False,
    max_budget_usd: Decimal | None = None,
) -> PackDraft:
    """Draft the SteerCo Pack: the core first, then the rest unless skipped.

    Args:
        llm: The model port.
        inputs: What the pack is drafted from.
        core_only: Skip the rest call; its slides become placeholders.
        max_budget_usd: The spend cap left for the whole draft; each of the two calls gets
            exactly half of it, so together they never exceed it. None for no cap.

    Raises:
        LLMError: If the core call fails, or the rest call fails with anything but an
            ``LLMCallError`` (e.g. a configuration error or a replay miss); a rest call
            that fails with ``LLMCallError`` is logged and its slides become placeholders.
    """
    cap = None if max_budget_usd is None else max_budget_usd / CALLS
    return _assemble(inputs, await _draft_parts(llm, inputs, core_only=core_only, cap=cap))


@dataclass(frozen=True)
class _Parts:
    """The two model outputs a draft is assembled from; ``rest`` None when not drafted."""

    core: PackCoreOutput
    rest: PackRestOutput | None


async def _draft_parts(
    llm: LLMPort,
    inputs: PackWriterInputs,
    *,
    core_only: bool,
    cap: Decimal | None,
    recorder: _Recorder | None = None,
) -> _Parts:
    core = await llm.call(build_pack_core_request(inputs, max_budget_usd=cap))
    rest: PackRestOutput | None = None
    if not core_only:
        try:
            rest = await llm.call(build_pack_rest_request(inputs, core, max_budget_usd=cap))
        except LLMCallError as error:
            if recorder is not None:
                recorder.call_failed("rest", error)
            logger.warning(
                "Pack writer rest call failed (%s); Budget, Actions and Appendix are placeholders",
                type(error).__name__,
                extra={"program_id": inputs.program_id, "error": type(error).__name__},
            )
    return _Parts(core, rest)


def _assemble(inputs: PackWriterInputs, parts: _Parts) -> PackDraft:
    return assemble_pack_draft(
        parts.core,
        parts.rest,
        previous_actions=inputs.previous_actions,
        registry=inputs.registry,
        state=inputs.state,
    )


def build_pack_revision_request[T: BaseModel](
    request: LLMRequest[T], previous: T, failures: Iterable[TextFailure], *, attempt: int
) -> LLMRequest[T]:
    """Return the revision call of a part: its own request, the rule and the failures.

    Args:
        request: The part's request, built as for its first call (same cap share).
        previous: The part's previous output.
        failures: The part's failing blocks and checks.
        attempt: The attempt the revision makes (2 for the first revision).
    """
    block = mark_pack_revision(previous, failures, attempt=attempt)
    return LLMRequest(
        role=request.role,
        system_prompt=f"{request.system_prompt.rstrip()}\n\n{load_prompt(PACK_REVISION_PROMPT)}",
        user_prompt=f"{request.user_prompt.rstrip()}\n\n{block}",
        output_schema=request.output_schema,
        max_budget_usd=request.max_budget_usd,
    )


@dataclass(frozen=True)
class _Recorder:
    """Writes each failed check of each attempt to the run's Error Log."""

    error_log: ErrorLogPort
    clock: Clock
    program_id: str
    run_id: str

    def record(self, failures: Iterable[TextFailure], attempt: int) -> None:
        """Write one entry per failure; a write failure is logged, never raised."""
        for failure in failures:
            result = failure.result
            detail = f"Pack writer attempt {attempt}: {result.detail}"
            self._write(replace(result, detail=detail))

    def call_failed(self, call: str, error: LLMError) -> None:
        """Write one entry for a failed ``call`` (rest or revision), with its redacted reason."""
        detail = f"Pack writer {call} call failed: {error.detail or type(error).__name__}"
        self._write(CheckResult.failed(AGENT_CALL_CHECK, ErrorType.AGENT_CALL_FAILED, detail))

    def _write(self, result: CheckResult) -> None:
        entry = error_log_entry(
            result,
            program_id=self.program_id,
            run_id=self.run_id,
            recorded_at=self.clock.now(),
        )
        try:
            self.error_log.record_error(entry)
        except StateError as error:
            # Error type only: the message could hold a local path.
            logger.error("could not write the Error Log: %s", type(error).__name__)


def _model_part(location: str, parts: _Parts) -> PackPart | None:
    """The call that wrote ``location`` and can revise it; None for code or placeholders."""
    part = text_part(location)
    return None if part is PackPart.REST and parts.rest is None else part


def _by_part(
    failures: Iterable[TextFailure], parts: _Parts
) -> dict[PackPart, tuple[TextFailure, ...]]:
    grouped: dict[PackPart, list[TextFailure]] = {}
    for failure in failures:
        part = _model_part(failure.location, parts)
        if part is not None:
            grouped.setdefault(part, []).append(failure)
    return {part: tuple(found) for part, found in grouped.items()}


def _check(
    draft: PackDraft, inputs: PackWriterInputs, records: ClaimRecords | None
) -> tuple[TextFailure, ...]:
    """Every text check with the run's records, else the client-text checks alone."""
    if records is None:
        return check_pack_draft(draft, inputs.registry)
    return check_pack_text(draft.pack, draft.notes, None, inputs.state, records)


async def _revise(  # noqa: PLR0913  # the round: model, inputs, parts, failures, attempt, cap
    llm: LLMPort,
    inputs: PackWriterInputs,
    parts: _Parts,
    failing: Mapping[PackPart, tuple[TextFailure, ...]],
    *,
    attempt: int,
    cap: Decimal | None,
    recorder: _Recorder,
) -> _Round:
    """One revision round: the failing core first, then the failing rest given that core.

    A call failing with ``LLMCallError`` ends the round; a part revised before it is kept.
    """
    core, rest, revised = parts.core, parts.rest, False
    try:
        if PackPart.CORE in failing:
            request = build_pack_core_request(inputs, max_budget_usd=cap)
            core = await llm.call(
                build_pack_revision_request(request, core, failing[PackPart.CORE], attempt=attempt)
            )
            revised = True
        if PackPart.REST in failing and rest is not None:
            request_rest = build_pack_rest_request(inputs, core, max_budget_usd=cap)
            rest = await llm.call(
                build_pack_revision_request(
                    request_rest, rest, failing[PackPart.REST], attempt=attempt
                )
            )
            revised = True
    except LLMCallError as error:
        recorder.call_failed("revision", error)
        logger.warning(
            "Pack writer revision call failed (%s); failing text stays unverified",
            type(error).__name__,
            extra={"program_id": inputs.program_id, "error": type(error).__name__},
        )
        return _Round(_Parts(core, rest), revised, CALL_NOTE.format(error=type(error).__name__))
    return _Round(_Parts(core, rest), revised)


@dataclass(frozen=True)
class _Round:
    """What a revision round left: the parts, whether any was revised, why it stopped."""

    parts: _Parts
    revised: bool
    note: str | None = None


def _checked(
    draft: PackDraft,
    parts: _Parts,
    attempts: tuple[tuple[TextFailure, ...], ...],
    revisions: int,
    note: str | None,
) -> CheckedPackDraft:
    rounds = "revision" if revisions == 1 else "revisions"
    still = note or f"still failing after {revisions} {rounds}"
    items = tuple(
        unverified_item(
            failure, CODE_NOTE if _model_part(failure.location, parts) is None else still
        )
        for failure in attempts[-1]
    )
    final = replace(draft, open_items=(*draft.open_items, *items))
    return CheckedPackDraft(draft=final, attempts=attempts, revisions=revisions, note=note)


async def write_checked_steerco_pack(  # noqa: PLR0913  # the inputs and every port used
    llm: LLMPort,
    inputs: PackWriterInputs,
    *,
    error_log: ErrorLogPort,
    clock: Clock,
    run_id: str,
    core_only: bool = False,
    max_budget_usd: Decimal | None = None,
    records: ClaimRecords | None = None,
) -> CheckedPackDraft:
    """Draft the SteerCo Pack, check its client text, revise at most twice (FR-42).

    Args:
        llm: The model port.
        inputs: What the pack is drafted from; its ``program_id`` goes into each entry.
        error_log: Where each failed check of each attempt is written.
        clock: Gives each entry's time.
        run_id: The run the draft belongs to, for the Error Log.
        core_only: Skip the rest call; its slides become placeholders.
        max_budget_usd: The spend cap for the draft and both revision rounds; each call
            gets an equal share (:data:`CHECKED_CALLS`), so together they never exceed it.
        records: The run's records, to check Citations, people, IDs and quotes too.

    Raises:
        LLMError: As :func:`write_steerco_pack`; and a revision call failing with anything
            but an ``LLMCallError``. A revision call failing with ``LLMCallError`` is logged
            and ends the loop: a part revised earlier in that round is kept and checked, and
            what still fails stays unverified.
    """
    cap = None if max_budget_usd is None else max_budget_usd / CHECKED_CALLS
    recorder = _Recorder(error_log, clock, inputs.program_id, run_id)
    parts = await _draft_parts(llm, inputs, core_only=core_only, cap=cap, recorder=recorder)
    draft = _assemble(inputs, parts)
    attempts: tuple[tuple[TextFailure, ...], ...] = (_check(draft, inputs, records),)
    recorder.record(attempts[-1], attempt=1)
    revisions, note = 0, None
    while note is None and revisions < MAX_REVISIONS and (failing := _by_part(attempts[-1], parts)):
        done = await _revise(
            llm, inputs, parts, failing, attempt=revisions + 2, cap=cap, recorder=recorder
        )
        note = done.note
        if done.revised:
            revisions, parts = revisions + 1, done.parts
            draft = _assemble(inputs, parts)
            attempts = (*attempts, _check(draft, inputs, records))
            recorder.record(attempts[-1], attempt=revisions + 1)
    if attempts[-1]:
        logger.warning(
            "Pack writer draft keeps %d unverified text blocks after %d revisions",
            len(attempts[-1]),
            revisions,
            extra={"program_id": inputs.program_id, "unverified": len(attempts[-1])},
        )
    return _checked(draft, parts, attempts, revisions, note)


def previous_pack_actions(
    state: PackActionsStatePort, program_id: str, week: int
) -> tuple[PreviousAction, ...]:
    """Return the action list of the last final pack before ``week``; empty in week 1."""
    return state.last_final_pack_actions(program_id, week)
