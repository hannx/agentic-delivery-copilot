"""The offline demo's rules: its manifest, step times, Override choice, cost and leak scan.

The demo (FR-67, AD-14) replays UJ-1: weeks 1-3 code-only and final as the starting state,
then week 4's Weekly Run with an Override and finalisation, then week 5's with its SteerCo
Pack, a Follow-up question, an Override, pack edits and finalisation. A recording keeps a
**manifest** of every step as it was done (run IDs, the Override's target and status, the
edit requests) and where its answers came from: a real model or a fake one. Replay follows
the manifest and never chooses again.

Each step starts at a fixed simulated time, so a step reads the same clock times, and gets
the same run IDs, when it is recorded and when it is replayed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Final, Literal

from pydantic import AwareDatetime, Field

from delivery_contracts.answer_key import RagStatus
from delivery_contracts.base import ContractModel, SourceId, Text, Week
from delivery_contracts.program_config import SimpleName
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.followup import FOLLOWUP_ID_PATTERN
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import RAG_RANK, OverrideDirection, ReviewItem
from delivery_copilot.domain.redaction import EMAIL, PHONE, SECRET, Redactor

FIRST_RUN_AT: Final = datetime(2026, 3, 9, 9, tzinfo=UTC)
"""When the demo's week 1 is run: the Monday after the Program's first week."""
WEEK: Final = timedelta(days=7)
STEP_GAP: Final = timedelta(minutes=10)
"""Between two steps of one week; far more than the clock readings of one step."""


class RecordingOrigin(StrEnum):
    """Where a recording's answers came from."""

    REAL_MODEL = "real-model"
    FAKE_MODEL = "fake-model"


class _Step(ContractModel):
    """What every step has: the simulated time it starts at."""

    at: AwareDatetime


class WeeklyRunStep(_Step):
    """A Weekly Run of ``week``, with its analysts, and its SteerCo Pack if ``draft_pack``."""

    kind: Literal["weekly_run"] = "weekly_run"
    week: Week
    draft_pack: bool
    run_id: SimpleName


class OverrideStep(_Step):
    """The DM's RAG Status Override on a run in review."""

    kind: Literal["override"] = "override"
    run_id: SimpleName
    target_id: SourceId
    status: RagStatus
    reason: Text


class FollowupStep(_Step):
    """A Follow-up question on a run."""

    kind: Literal["followup"] = "followup"
    run_id: SimpleName
    question: Text
    followup_id: Annotated[str, Field(pattern=FOLLOWUP_ID_PATTERN)]


class EditStep(_Step):
    """A plain-language edit of a run's SteerCo Pack."""

    kind: Literal["edit"] = "edit"
    run_id: SimpleName
    request: Text


class FinaliseStep(_Step):
    """Finalising a run."""

    kind: Literal["finalise"] = "finalise"
    run_id: SimpleName


DemoStep = Annotated[
    WeeklyRunStep | OverrideStep | FollowupStep | EditStep | FinaliseStep,
    Field(discriminator="kind"),
]


class DemoManifest(ContractModel):
    """A recording's manifest: its origin, its starting state and every step as done.

    Attributes:
        program_id: The Program the demo runs.
        origin: Whether the answers came from a real or a fake model.
        snapshot_weeks: The weeks run code-only and finalised in the starting state.
        steps: Every step, in order, as it was done.
    """

    program_id: SimpleName
    origin: RecordingOrigin
    snapshot_weeks: tuple[Week, ...]
    steps: tuple[DemoStep, ...]


class DemoError(CopilotError):
    """The demo cannot go on; the message says why and what to do."""


class NoRagStatusToOverrideError(DemoError):
    """A run proposed no RAG Status the demo can override."""


def step_time(week: int, index: int) -> datetime:
    """Return when step ``index`` (from 0) of the demo's ``week`` starts."""
    return FIRST_RUN_AT + (week - 1) * WEEK + index * STEP_GAP


_LABELS: Final = {
    "weekly_run": "Weekly Run of week {week}",
    "override": "Override on run {run_id}",
    "followup": "Follow-up on run {run_id}",
    "edit": "pack edit on run {run_id}",
    "finalise": "finalise run {run_id}",
}


def describe_step(number: int, step: DemoStep) -> str:
    """Return how messages name step ``number`` (from 1)."""
    fields = step.model_dump()
    return f"step {number} ({_LABELS[step.kind].format(**fields)})"


@dataclass(frozen=True)
class RagOverrideChoice:
    """The demo's Override: its target, the DM's status and whether it hardens or softens."""

    target_id: str
    status: RagStatus
    direction: OverrideDirection


def choose_rag_override(items: Sequence[ReviewItem]) -> RagOverrideChoice:
    """Return the demo's Override among a run's Review Items.

    The first RAG Status that can be made harder moves one step harder (Green to Amber,
    Amber to Red). With none, the first Red one is softened to Amber.

    Raises:
        NoRagStatusToOverrideError: The run proposed no comparable RAG Status.
    """
    comparable = [
        (item.target_id, item.rag_rank)
        for item in items
        if item.kind is OverrideKind.RAG_STATUS and item.rag_rank is not None
    ]
    for target_id, current in comparable:
        harder = [status for status, rank in RAG_RANK.items() if rank == current + 1]
        if harder:
            return RagOverrideChoice(target_id, harder[0], OverrideDirection.HARDENING)
    if comparable:
        return RagOverrideChoice(comparable[0][0], RagStatus.AMBER, OverrideDirection.SOFTENING)
    msg = "the run proposed no RAG Status that can be overridden"
    raise NoRagStatusToOverrideError(msg)


def worst_case_cost_usd(cap_usd: Decimal, *, runs: int, followups: int, edits: int) -> Decimal:
    """Return the most the model calls can cost: each run, Follow-up and edit at its cap."""
    return cap_usd * (runs + followups + edits)


class LeakKind(StrEnum):
    """What a recorded file must not hold."""

    HOME_PATH = "home-folder path"
    SECRET = "secret or credential"  # noqa: S105  # a kind's label, not a secret
    EMAIL = "email address"
    PHONE = "phone number"


_HOME_PATH: Final = re.compile(
    r"(?:/(?:Users|home)/|[A-Za-z]:(?:\\+|/)Users(?:\\+|/))[^/\\\s\"'<>]+"
)
"""A home folder: a name under ``Users`` or ``home``, after forward slashes or backslashes
(doubled too, as JSON writes them), with or without a drive letter."""
_DATE_TIME: Final = re.compile(
    r"\b\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})?"
)
"""A date and time, as pages and records write them; its digits are not a phone number."""
_PLACEHOLDERS: Final = ((LeakKind.SECRET, SECRET), (LeakKind.EMAIL, EMAIL), (LeakKind.PHONE, PHONE))


def leak_redactor(secrets: Iterable[str]) -> Redactor:
    """Return the redactor of the leak scan: secret values and shapes, emails, phones.

    It has no name pools: the names in the data are the fictional pools themselves.
    """
    return Redactor(names=(), companies=(), secrets=secrets)


def find_leaks(text: str, redactor: Redactor) -> tuple[LeakKind, ...]:
    """Return each kind of leak in ``text``, once, in :class:`LeakKind` order.

    Dates with a time are set aside first: their digits look like a phone number.
    """
    found = {LeakKind.HOME_PATH} if _HOME_PATH.search(text) else set()
    text = _DATE_TIME.sub("<date-time>", text)
    redacted = redactor.redact(text)
    for kind, placeholder in _PLACEHOLDERS:
        if redacted.count(placeholder) > text.count(placeholder):
            found.add(kind)
    return tuple(kind for kind in LeakKind if kind in found)
