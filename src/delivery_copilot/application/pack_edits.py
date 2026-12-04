"""Conversational edits of the SteerCo Pack, with numbered versions and an edit log (FR-23, FR-26).

:func:`save_first_pack_version` writes the Pack writer's draft as version 1 of the run's pack
and logs it as the first draft. :func:`handle_pack_edit` takes the DM's typed
:class:`PackEditCommand`: it refuses an unknown or final run and a run whose pack has no
version yet, then makes one ``conversational_editor`` call through LLMPort (the client-safe
facts, the Signals' Citations, the latest version's text marked as untrusted data, the DM's
request in its markers). Code applies the returned replacements, checks the changed blocks,
writes the next version into ``review/pack/`` (created exclusively, never overwritten) and only
then appends its edit-log entry. If the entry cannot be written, the files just written are
removed again; only an actual crash in between can leave an orphan file, which the next edit
then fails on rather than overwrites. Each failed text check of a changed block writes one
Error Log entry. A refused edit or a failed call writes nothing.

With a review loader (:mod:`~delivery_copilot.application.pack_review`) each block also carries
its slide number, the changed blocks get every text check, and the version its .pptx and cover
message text.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from decimal import Decimal
from pathlib import Path
from typing import Final

from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.facts import FactAudience, FactRegistry
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_editor import PackEditOutput
from delivery_contracts.signals import Citation, FactCitation, Signal
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import with_untrusted_data_rule
from delivery_copilot.application.pack_review import ReviewLoader
from delivery_copilot.domain.checks import error_log_entry
from delivery_copilot.domain.dm_request import mark_dm_request
from delivery_copilot.domain.errors import (
    NoPackDraftError,
    PackEditCallError,
    PackEditRejectedError,
    RunAlreadyFinalError,
    StateError,
    UnknownRunError,
)
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.followup import followup_registry
from delivery_copilot.domain.history import StoredRun
from delivery_copilot.domain.pack_checks import TextFailure, pack_claims
from delivery_copilot.domain.pack_draft import PackDraft
from delivery_copilot.domain.pack_edit_warnings import EditWarning, edit_warnings
from delivery_copilot.domain.pack_edits import (
    ChangedText,
    PackEditCommand,
    apply_pack_edit,
    edit_log_summary,
    editable_blocks,
)
from delivery_copilot.domain.pack_slides import PackSlides
from delivery_copilot.domain.pack_text_checks import UnknownId
from delivery_copilot.domain.pack_versions import (
    FIRST_VERSION,
    PackEditEntry,
    PackEditLog,
    PackVersion,
    RenderedPack,
    first_version_entry,
)
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.domain.untrusted_text import mark_untrusted
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.llm import LLMError, LLMPort, LLMRequest
from delivery_copilot.ports.run_store import PackVersionStorePort
from delivery_copilot.ports.state import ErrorLogPort, PackEditLogPort, PackEditStatePort

PACK_EDITOR_PROMPT: Final = "pack_editor"
ERROR_DETAIL: Final = "Pack edit to version {version}: {detail}"

PackRenderer = Callable[[PackVersion], RenderedPack]
"""Renders a version's .pptx and cover message text."""
EditorFactory = Callable[[RunRecord], LLMPort]
"""Builds the run's guarded LLMPort once the run is known to be editable."""

logger = logging.getLogger(__name__)


def _client_safe(citations: Iterable[Citation], registry: FactRegistry) -> list[dict[str, str]]:
    """The Citations a client pack may carry, as the editor reads them."""
    return [
        citation.model_dump(mode="json")
        for citation in citations
        if not isinstance(citation, FactCitation)
        or (
            citation.fact_id in registry
            and registry.get(citation.fact_id).audience is FactAudience.CLIENT_SAFE
        )
    ]


def _blocks(
    version: PackVersion, slides: PackSlides | None, unknown: tuple[UnknownId, ...]
) -> list[dict[str, object]]:
    """Every editable block: its location, slide and marked text; a Claim's Citations too.

    An ID that names nothing of the run carries the valid IDs it may be changed to.
    """
    claims = dict(pack_claims(version.pack))
    valid = {entry.location: list(entry.valid) for entry in unknown}
    blocks: list[dict[str, object]] = []
    for block in editable_blocks(version, unknown):
        document: dict[str, object] = {
            "location": block.location,
            "slide": None if slides is None else slides.number(block.location),
            "text": mark_untrusted(block.text),
        }
        if block.location in claims:
            cited = claims[block.location].citations
            document["citations"] = [citation.model_dump(mode="json") for citation in cited]
        if block.location in valid:
            document["valid_ids"] = valid[block.location]
        blocks.append(document)
    return blocks


def build_pack_edit_request(  # noqa: PLR0913  # each input of the call
    version: PackVersion,
    request: str,
    registry: FactRegistry,
    *,
    slides: PackSlides | None = None,
    signals: Iterable[Signal] = (),
    unknown: tuple[UnknownId, ...] = (),
    max_budget_usd: Decimal | None = None,
) -> LLMRequest[PackEditOutput]:
    """Return the editor's call: client-safe facts, the marked pack text, the DM's request.

    Args:
        version: The version the edit applies to.
        request: The DM's request, in their words; wrapped in the DM-request markers.
        registry: The run's Fact Registry; only its client-safe facts are sent.
        slides: The version's slides, to number each block's; None when unknown.
        signals: The run's Signals: the evidence a Claim can cite.
        unknown: The version's IDs that name nothing of the run.
        max_budget_usd: The call's spend cap; None for no cap.
    """
    document = {
        "facts": [
            {
                "fact_id": fact.fact_id,
                "value": resolve_fact(registry, fact.fact_id).text,
                "unit": fact.unit.value,
            }
            for fact in registry
            if fact.audience is FactAudience.CLIENT_SAFE
        ],
        "evidence": [
            {
                "description": mark_untrusted(signal.description),
                "citations": _client_safe(signal.citations, registry),
            }
            for signal in signals
        ],
        "blocks": _blocks(version, slides, unknown),
    }
    user_prompt = (
        f"{json.dumps(document, indent=2, ensure_ascii=False)}\n\n{mark_dm_request(request)}"
    )
    return LLMRequest(
        role=AgentRole.CONVERSATIONAL_EDITOR,
        system_prompt=with_untrusted_data_rule(load_prompt(PACK_EDITOR_PROMPT)),
        user_prompt=user_prompt,
        output_schema=PackEditOutput,
        max_budget_usd=max_budget_usd,
    )


def _log_or_remove(
    edit_log: PackEditLogPort,
    store: PackVersionStorePort,
    entry: PackEditEntry,
    saved: tuple[RunRecord, tuple[Path, ...]],
) -> None:
    """Append ``entry``; if it cannot be written, remove the version's files and re-raise.

    Raises:
        StateError: If the entry cannot be written; the files are gone by then.
    """
    try:
        edit_log.record_pack_edit(entry)
    except StateError:
        store.discard_pack_version(*saved)
        raise


@dataclass(frozen=True)
class SavedVersion:
    """A version written and logged: the version, its files and its edit-log entry."""

    version: PackVersion
    paths: tuple[Path, ...]
    entry: PackEditEntry


def save_first_pack_version(  # noqa: PLR0913  # the draft, its run and every port used
    draft: PackDraft,
    *,
    record: RunRecord,
    store: PackVersionStorePort,
    edit_log: PackEditLogPort,
    clock: Clock,
    renderer: PackRenderer | None = None,
    cover_message: CoverMessageOutput | None = None,
) -> SavedVersion:
    """Write ``draft`` and its cover message as version 1 of the pack; log the first draft.

    Raises:
        PackEditRejectedError: If the run's pack already has a version.
        RunNotInReviewError: If the run has no ``review/`` folder.
        RunFolderExistsError: If the version's file already exists.
        StateError: If the entry cannot be written.
    """
    if edit_log.pack_edit_log(record.program_id, record.run_id).version_count:
        msg = f"run {record.run_id} already has a SteerCo Pack draft; edit it instead"
        raise PackEditRejectedError(msg)
    version = PackVersion.from_draft(draft, FIRST_VERSION, cover_message)
    paths = store.write_pack_version(
        record, version, None if renderer is None else renderer(version)
    )
    entry = first_version_entry(record.program_id, record.run_id, clock.now())
    _log_or_remove(edit_log, store, entry, (record, paths))
    return SavedVersion(version, paths, entry)


@dataclass(frozen=True)
class AppliedEdit:
    """An applied edit: what changed, its warnings, the version and its log entry.

    Attributes:
        record: The run.
        version: The version the edit made.
        changes: Each changed block with its old and new text.
        warnings: The warnings of the changed blocks, shown to the DM.
        entry: The edit-log entry of the version.
        log: The run's edit log after the edit (version and edit counts).
        paths: The files written for the version.
        version_paths: The JSON file of every version of the pack, in order.
    """

    record: RunRecord
    version: PackVersion
    changes: tuple[ChangedText, ...]
    warnings: tuple[EditWarning, ...]
    entry: PackEditEntry
    log: PackEditLog
    paths: tuple[Path, ...]
    version_paths: tuple[Path, ...]


def _editable(state: PackEditStatePort, program_id: str, run_id: str) -> StoredRun:
    stored = state.stored_run(program_id, run_id)
    if stored is None:
        msg = f"run {run_id} is not recorded for Program {program_id}; nothing was written"
        raise UnknownRunError(msg)
    if stored.status == "final":
        msg = f"run {run_id} is already final; its SteerCo Pack can no longer be edited"
        raise RunAlreadyFinalError(msg)
    return stored


def _record_failures(
    error_log: ErrorLogPort,
    failures: tuple[TextFailure, ...],
    *,
    entry: PackEditEntry,
) -> None:
    """Write one Error Log entry per failed check; a write failure is logged, never raised."""
    for failure in failures:
        detail = ERROR_DETAIL.format(version=entry.version, detail=failure.result.detail)
        logged = error_log_entry(
            replace(failure.result, detail=detail),
            program_id=entry.program_id,
            run_id=entry.run_id,
            recorded_at=entry.recorded_at,
        )
        try:
            error_log.record_error(logged)
        except StateError as error:
            # Error type only: the message could hold a local path.
            logger.error("could not write the Error Log: %s", type(error).__name__)


async def _call_editor(llm: LLMPort, request: LLMRequest[PackEditOutput]) -> PackEditOutput:
    try:
        return await llm.call(request)
    except LLMError as error:
        msg = (
            f"the conversational editor's call failed ({type(error).__name__}); nothing was written"
        )
        raise PackEditCallError(msg) from error


async def handle_pack_edit(  # noqa: PLR0913  # the command and every port used
    command: PackEditCommand,
    *,
    program_id: str,
    state: PackEditStatePort,
    store: PackVersionStorePort,
    llm_factory: EditorFactory,
    clock: Clock,
    review_loader: ReviewLoader | None = None,
    max_budget_usd: Decimal | None = None,
) -> AppliedEdit:
    """Apply the DM's edit request to the latest version of the run's pack.

    Args:
        command: The run and the DM's request.
        program_id: The run's Program.
        state: Gives the recorded run and its facts; holds the edit log and the Error Log.
        store: Reads the latest version and writes the next one.
        llm_factory: Builds the run's model port; called once the run is editable.
        clock: Gives the version's time.
        review_loader: Loads what the pack is checked and rendered with; None, or a run
            without a pack context, writes the JSON version only.
        max_budget_usd: The editor call's spend cap; None for no cap.

    Raises:
        UnknownRunError: If the run is not recorded for the Program.
        RunAlreadyFinalError: If the run is final.
        NoPackDraftError: If the run's pack has no version yet.
        SourceUnavailableError: If the run's source cannot be reached.
        SourceChangedError: If the reloaded week differs from the run's record.
        PackEditCallError: If the editor's call fails.
        PackEditRejectedError: If the edit names an unknown location or changes nothing.
        RunFolderExistsError: If the next version's file already exists.
        StateError: If the state cannot be read or the entry cannot be written.
    """
    stored = _editable(state, program_id, command.run_id)
    record = stored.record
    log = state.pack_edit_log(program_id, command.run_id)
    if log.latest_version is None:
        msg = (
            f"run {command.run_id} has no SteerCo Pack draft in review: "
            "the Pack writer's first version must be saved before it can be edited"
        )
        raise NoPackDraftError(msg)
    current = store.read_pack_version(record, log.latest_version)
    registry = followup_registry(stored.facts, state.followup_facts(program_id, command.run_id))
    review = None if review_loader is None else await review_loader(stored)
    unknown = () if review is None else review.inputs.unknown_ids(current)
    request = build_pack_edit_request(
        current,
        command.request,
        registry,
        slides=None if review is None else review.inputs.slides(current),
        signals=(tracked.signal for tracked in stored.signals),
        unknown=unknown,
        max_budget_usd=max_budget_usd,
    )
    output = await _call_editor(llm_factory(record), request)
    applied = apply_pack_edit(current, output, unknown)
    check = edit_warnings(applied, registry, None if review is None else review.inputs)
    entry = PackEditEntry(
        program_id=program_id,
        run_id=command.run_id,
        version=applied.version.version,
        summary=edit_log_summary(output.summary, current, applied),
        locations=applied.locations,
        warnings=check.kinds,
        recorded_at=clock.now(),
    )
    rendered = None if review is None else review.render(applied.version)
    paths = store.write_pack_version(record, applied.version, rendered)
    _log_or_remove(state, store, entry, (record, paths))
    _record_failures(state, check.failures, entry=entry)
    logger.info(  # locations and kinds only: never the pack's text or the DM's request
        "SteerCo Pack version %d of run %s written with %d warnings",
        entry.version,
        entry.run_id,
        len(check.warnings),
        extra={"run_id": entry.run_id, "version": entry.version},
    )
    after = PackEditLog((*log.entries, entry))
    return AppliedEdit(
        record=record,
        version=applied.version,
        changes=applied.changes,
        warnings=check.warnings,
        entry=entry,
        log=after,
        paths=paths,
        version_paths=tuple(store.pack_version_path(record, e.version) for e in after.entries),
    )
