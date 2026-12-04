"""Run Report section "Overrides (DM review)": the DM's value next to the copilot's (FR-25, G-4).

Built only through :func:`effective_state`: each Review Item with an Override in effect
shows the copilot's original, the DM's value, her reason, the direction, when it was
recorded and whether it was carried from a previous final week; then the direction counts
of the run's own Overrides, the Overrides that lapse at this run with why, and the IDs the
DM can override. Other sections keep showing the copilot's proposals.

The SteerCo Pack numbers the DM justified (Story 5.7) are listed too.

The partial wraps its content in two fixed comment markers. When the DM records an
Override, the handler renders this section alone (:func:`overrides_report`) and splices it
into the review page between the markers (:func:`replace_marked_region`), so the rest of
the page, built from inputs that are not stored, stays as it was. Run data is autoescaped,
so it can never forge a marker.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC
from typing import Final

from delivery_copilot.domain.errors import RunReportRegenerationError
from delivery_copilot.domain.number_justifications import NumberJustification
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import (
    EffectiveItem,
    LapsedOverride,
    Override,
    RunReview,
    effective_state,
    review_items,
)
from delivery_copilot.domain.run_report import (
    CREATED_AT_FORMAT,
    ReportInputs,
    ReportSection,
    RunReport,
    SectionData,
    SectionSpec,
)
from delivery_copilot.domain.runs import RunRecord

KEY: Final = "overrides"
TITLE: Final = "Overrides (DM review)"
ORDER: Final = 50
BEGIN_MARKER: Final = "<!-- overrides:begin -->"
END_MARKER: Final = "<!-- overrides:end -->"
NO_OVERRIDE_TEXT: Final = "No Override in effect: every item shows the copilot's proposal."
NO_SOURCE_VALUE: Final = "no source value"
RECORDED_FORMAT: Final = "%Y-%m-%d %H:%M UTC"
KIND_LABELS: Final = {
    OverrideKind.RAG_STATUS: "RAG Status",
    OverrideKind.RISK_SCORE: "Risk Score",
    OverrideKind.SIGNAL: "Signal",
    OverrideKind.CR_CANDIDATE: "CR Candidate",
}
KIND_COMMANDS: Final = {
    OverrideKind.RAG_STATUS: "rag-status",
    OverrideKind.RISK_SCORE: "risk-score",
    OverrideKind.SIGNAL: "false-positive",
    OverrideKind.CR_CANDIDATE: "cr-candidate",
}
"""The ``copilot override`` sub-command of each kind."""


@dataclass(frozen=True)
class OverrideRow:
    """An Override in effect: the copilot's original next to the DM's value."""

    kind: str
    target_id: str
    label: str
    original: str
    value: str
    reason: str
    direction: str
    recorded: str
    role: str
    carried_from: int | None
    """The final week it was recorded in when carried; None for the run's own."""


@dataclass(frozen=True)
class LapsedRow:
    """An Override of an earlier final week that is no longer in effect, and why."""

    kind: str
    target_id: str
    original: str
    value: str
    reason: str
    week: int
    why: str


@dataclass(frozen=True)
class JustificationRow:
    """A pack number the DM justified: the source value next to the pack value."""

    location: str
    source_value: str
    pack_value: str
    reason: str
    recorded: str
    role: str


@dataclass(frozen=True)
class TargetRow:
    """The IDs of one kind the DM can override, and the sub-command that does it."""

    kind: str
    command: str
    ids: str


def _direction(override: Override) -> str:
    return override.direction.value.replace("_", " ")


def _row(entry: EffectiveItem) -> OverrideRow:
    override = entry.override
    if override is None:  # pragma: no cover - only overridden items become rows
        msg = f"{entry.item.target_id} has no Override in effect"
        raise ValueError(msg)
    return OverrideRow(
        kind=KIND_LABELS[override.kind],
        target_id=override.target_id,
        label=entry.item.label,
        original=override.original,
        value=override.value,
        reason=override.reason,
        direction=_direction(override),
        recorded=override.recorded_at.astimezone(UTC).strftime(RECORDED_FORMAT),
        role=override.role,
        carried_from=override.week if entry.carried else None,
    )


def _lapsed(entry: LapsedOverride) -> LapsedRow:
    override = entry.override
    return LapsedRow(
        kind=KIND_LABELS[override.kind],
        target_id=override.target_id,
        original=override.original,
        value=override.value,
        reason=override.reason,
        week=override.week,
        why=entry.why,
    )


def _justification(entry: NumberJustification) -> JustificationRow:
    return JustificationRow(
        location=entry.location,
        source_value=entry.source_value or NO_SOURCE_VALUE,
        pack_value=entry.pack_value,
        reason=entry.reason,
        recorded=entry.recorded_at.astimezone(UTC).strftime(RECORDED_FORMAT),
        role=entry.role,
    )


def _targets(entries: Sequence[EffectiveItem]) -> tuple[TargetRow, ...]:
    return tuple(
        TargetRow(kind=KIND_LABELS[kind], command=KIND_COMMANDS[kind], ids=", ".join(ids))
        for kind in OverrideKind
        if (ids := [e.item.target_id for e in entries if e.item.kind is kind])
    )


def section_data(review: RunReview) -> SectionData:
    """The section's data, from the run's effective state."""
    state = effective_state(review)
    counts = state.counts
    return {
        "rows": tuple(_row(entry) for entry in state.overridden),
        "empty_text": NO_OVERRIDE_TEXT,
        "counts_text": (
            f"Direction of this run's Overrides: {counts.softening} softening, "
            f"{counts.hardening} hardening, {counts.unchanged} unchanged, "
            f"{counts.not_comparable} not comparable."
        ),
        "lapsed": tuple(_lapsed(entry) for entry in state.lapsed),
        "targets": _targets(state.items),
        "justifications": tuple(_justification(entry) for entry in review.justifications),
    }


def _build(inputs: ReportInputs) -> SectionData:
    review = inputs.review if inputs.review is not None else RunReview(review_items(inputs))
    return section_data(review)


SECTION: Final = SectionSpec(key=KEY, title=TITLE, order=ORDER, datasets=(), build=_build)
"""The Overrides section, discovered by its module name."""


def overrides_report(record: RunRecord, review: RunReview) -> RunReport:
    """A Run Report holding only the Overrides section of the run, for regenerating it."""
    section = ReportSection(
        key=KEY,
        title=TITLE,
        order=ORDER,
        datasets=(),
        incomplete=False,
        data=section_data(review),
    )
    return RunReport(
        program_id=record.program_id,
        program_name=None,
        week=record.week,
        run_id=record.run_id,
        created_at=record.created_at.astimezone(UTC).strftime(CREATED_AT_FORMAT),
        request=record.request,
        notices=(),
        sections=(section,),
        run_cost="",
    )


def _region(page: str, what: str) -> tuple[int, int]:
    """Where the marked region of ``page`` starts and ends (the markers included)."""
    begin = page.find(BEGIN_MARKER)
    end = page.find(END_MARKER)
    once = page.count(BEGIN_MARKER) == 1 and page.count(END_MARKER) == 1
    if not once or end < begin:
        msg = (
            f"the {what} has no Overrides section to update (it was made before Overrides); "
            "start a new run of the week"
        )
        raise RunReportRegenerationError(msg)
    return begin, end + len(END_MARKER)


def check_marked_region(page: str) -> None:
    """Refuse a review page that has no Overrides section to update.

    Raises:
        RunReportRegenerationError: If ``page`` holds no single, ordered pair of markers.
    """
    _region(page, "Run Report page in review")


def replace_marked_region(page: str, fresh: str) -> str:
    """Return ``page`` with its Overrides section replaced by the one in ``fresh``.

    Raises:
        RunReportRegenerationError: If either holds no single, ordered pair of markers.
    """
    start, stop = _region(page, "Run Report page in review")
    fresh_start, fresh_stop = _region(fresh, "regenerated page")
    return page[:start] + fresh[fresh_start:fresh_stop] + page[stop:]
