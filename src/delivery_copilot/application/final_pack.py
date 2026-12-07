"""Build the final SteerCo Pack of a run, or refuse with every reason it is not ready (FR-27).

:func:`build_final_pack` takes the latest version of the run's pack, reloads the run's week and
runs every readiness check. Ready, it returns the files of the run's ``final/`` folder: the
final pack, the send copy (also as ``<Program ID>_SteerCo_<meeting date>_pre-read.pptx``, dated
from the run, not the clock), the cover message and the edit log, and the previous actions
still open, for the next week's pack. It makes no model call, writes nothing and sends nothing: the
DM sends the send copy. The same version, state and source give the same bytes.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final, Protocol

from delivery_contracts.steerco_pack import PreviousAction
from delivery_copilot.application.pack_review import ReviewLoader
from delivery_copilot.domain.errors import NoPackDraftError, PackNotReadyError
from delivery_copilot.domain.history import StoredRun
from delivery_copilot.domain.number_justifications import NumberJustification
from delivery_copilot.domain.pack_readiness import check_readiness, readiness_message
from delivery_copilot.domain.pack_review import cover_text, review_deck
from delivery_copilot.domain.pack_versions import PackEditLog
from delivery_copilot.domain.steerco_deck_final import final_deck, pre_read_file_name, send_copy
from delivery_copilot.ports.run_store import PackVersionStorePort
from delivery_copilot.ports.state import PackEditLogPort

FINAL_PACK_FILE: Final = "steerco-pack.pptx"
SEND_COPY_FILE: Final = "steerco-pack-send-copy.pptx"
COVER_MESSAGE_FILE: Final = "cover-message.txt"
EDIT_LOG_FILE: Final = "edit-log.json"


class FinalPackStatePort(PackEditLogPort, Protocol):
    """Reads the pack's edit log and the numbers the DM justified."""

    def number_justifications(
        self, program_id: str, run_id: str
    ) -> tuple[NumberJustification, ...]:
        """Return the justified pack numbers of run ``run_id`` in the order recorded."""
        ...


@dataclass(frozen=True)
class FinalPack:
    """A ready pack: its final files by name, and its previous actions still open."""

    files: Mapping[str, bytes]
    open_actions: tuple[PreviousAction, ...]


def _edit_log(log: PackEditLog) -> bytes:
    document = {
        "versions": log.version_count,
        "edits": log.edit_count,
        "entries": [entry.model_dump(mode="json") for entry in log.entries],
    }
    return (json.dumps(document, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


async def build_final_pack(
    stored: StoredRun,
    *,
    state: FinalPackStatePort,
    store: PackVersionStorePort,
    review_loader: ReviewLoader,
) -> FinalPack | None:
    """Return the final pack of ``stored``; None, reading no source, when it has no pack.

    Raises:
        PackNotReadyError: If any readiness check fails; the message lists every failure.
        NoPackDraftError: If a drafted pack was never saved, or cannot be read or rebuilt.
        SourceUnavailableError: If the run's source cannot be reached.
        SourceChangedError: If the reloaded week differs from the run's record.
        StateError: If the state cannot be read.
    """
    record = stored.record
    log = state.pack_edit_log(record.program_id, record.run_id)
    if log.latest_version is None:
        if record.pack_context is None:
            return None
        msg = (
            f"run {record.run_id} drafted a SteerCo Pack but its first version was never saved: "
            f"start a new run of week {record.week}"
        )
        raise NoPackDraftError(msg)
    version = store.read_pack_version(record, log.latest_version)
    review = await review_loader(stored)
    if review is None:
        msg = (
            f"run {record.run_id} recorded no meeting date for its SteerCo Pack, so the pack "
            f"cannot be checked: start a new run of week {record.week}"
        )
        raise NoPackDraftError(msg)
    inputs = review.inputs
    justified = state.number_justifications(record.program_id, record.run_id)
    failures = check_readiness(version, inputs, justified)
    if failures:
        raise PackNotReadyError(readiness_message(record.run_id, failures))
    deck = review_deck(version, inputs)
    render = review.artifact.render_steerco_pack
    send = render(send_copy(deck))
    pre_read = pre_read_file_name(inputs.context.program_id, inputs.context.meeting_date)
    return FinalPack(
        files={
            FINAL_PACK_FILE: render(final_deck(deck)),
            SEND_COPY_FILE: send,
            pre_read: send,
            COVER_MESSAGE_FILE: cover_text(version, inputs).encode("utf-8"),
            EDIT_LOG_FILE: _edit_log(log),
        },
        open_actions=tuple(a for a in version.pack.previous_actions if not a.done),
    )
