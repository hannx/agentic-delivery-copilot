"""Recording an Override: refusals, the append-only record and the regenerated section (FR-25)."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from delivery_contracts.answer_key import RagStatus, SignalAnchors
from delivery_contracts.error_log import ErrorLogEntry
from delivery_contracts.facts import Fact
from delivery_contracts.program_config import SourceConfig
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.application.overrides import handle_override, run_review
from delivery_copilot.domain.errors import (
    RunAlreadyFinalError,
    RunNotInReviewError,
    RunReportRegenerationError,
    UnknownOverrideTargetError,
    UnknownRunError,
)
from delivery_copilot.domain.history import PreviousWeek, RunHistory, StoredRun, TrackedSignal
from delivery_copilot.domain.number_justifications import NumberJustification
from delivery_copilot.domain.override_commands import (
    FalsePositiveOverride,
    OverrideCommand,
    OverrideKind,
    RagStatusOverride,
)
from delivery_copilot.domain.overrides import (
    LapsedOverride,
    Override,
    OverrideDirection,
    ReviewItem,
    RunReview,
    make_override,
)
from delivery_copilot.domain.report_section_overrides import (
    BEGIN_MARKER,
    END_MARKER,
    overrides_report,
)
from delivery_copilot.domain.runs import RunRecord

CREATED = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
NOW = datetime(2026, 12, 1, 11, 0, tzinfo=UTC)
WS_FIN = ReviewItem(
    kind=OverrideKind.RAG_STATUS,
    target_id="WS-FIN",
    label="Workstream WS-FIN",
    original="Green",
    rag_rank=0,
)
MS_05 = ReviewItem(
    kind=OverrideKind.RAG_STATUS, target_id="MS-05", label="Milestone MS-05", original="Amber",
    rag_rank=1,
)  # fmt: skip
SIGNAL = ReviewItem(
    kind=OverrideKind.SIGNAL,
    target_id="SIG-005-001",
    label="Dependency DEP-01 is Blocked",
    original="Raised (High)",
    anchors=SignalAnchors(dependency_ids=("DEP-01",)),
)
ITEMS = (WS_FIN, MS_05, SIGNAL)


def _record(week: int) -> RunRecord:
    return RunRecord(
        run_id=f"{week:02d}-20261201T090000Z",
        program_id="PRG-ERP",
        week=week,
        request=None,
        created_at=CREATED,
        datasets=(),
        gaps=(),
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
    )


@dataclass
class _MemoryState:
    """Runs with their Review Items and Overrides, kept in memory."""

    runs: dict[str, StoredRun] = field(default_factory=dict)
    items: dict[str, tuple[ReviewItem, ...]] = field(default_factory=dict)
    recorded: list[Override] = field(default_factory=list)

    def add(
        self,
        week: int,
        items: tuple[ReviewItem, ...] = ITEMS,
        *,
        previous: str | None = None,
        final: bool = False,
    ) -> RunRecord:
        record = _record(week)
        self.runs[record.run_id] = StoredRun(
            record=record,
            previous_run_id=previous,
            signals=(),
            figures=(),
            finalised_at=CREATED if final else None,
        )
        self.items[record.run_id] = items
        return record

    def stored_run(self, program_id: str, run_id: str) -> StoredRun | None:
        return self.runs.get(run_id)

    def review_items(self, program_id: str, run_id: str) -> tuple[ReviewItem, ...]:
        return self.items.get(run_id, ())

    def record_review_items(self, record: RunRecord, items: Sequence[ReviewItem]) -> None:
        raise NotImplementedError  # pragma: no cover  # an Override never records items

    def record_override(self, override: Override) -> None:
        self.recorded.append(override)

    def overrides(self, program_id: str, run_id: str) -> tuple[Override, ...]:
        return tuple(o for o in self.recorded if o.run_id == run_id)

    def record_number_justification(self, justification: NumberJustification) -> None:
        raise NotImplementedError  # pragma: no cover

    def number_justifications(
        self, program_id: str, run_id: str
    ) -> tuple[NumberJustification, ...]:
        return ()

    def previous_final(self, program_id: str, week: int) -> PreviousWeek | None:
        raise NotImplementedError  # pragma: no cover

    def record_run(self, record: RunRecord, history: RunHistory, facts: Iterable[Fact]) -> None:
        raise NotImplementedError  # pragma: no cover

    def final_run_of_week(self, program_id: str, week: int) -> str | None:
        raise NotImplementedError  # pragma: no cover

    def latest_final_before(self, program_id: str, week: int) -> str | None:
        raise NotImplementedError  # pragma: no cover

    def record_finalisation(self, record: RunRecord, finalised_at: datetime) -> None:
        raise NotImplementedError  # pragma: no cover

    def record_error(self, entry: ErrorLogEntry) -> None:
        raise NotImplementedError  # pragma: no cover

    def error_log(self, program_id: str, run_id: str) -> tuple[ErrorLogEntry, ...]:
        raise NotImplementedError  # pragma: no cover


@dataclass
class _MemoryRunStore:
    pages: dict[str, str] = field(default_factory=dict)

    def run_folder(self, record: RunRecord) -> Path:
        return Path("runs") / record.program_id / record.run_id

    def create_run(self, record: RunRecord) -> Path:
        raise NotImplementedError  # pragma: no cover

    def write_run_report(self, record: RunRecord, html: str) -> Path:
        self.pages[record.run_id] = html
        return self.run_folder(record) / "review" / "run-report.html"

    def read_run_report(self, record: RunRecord) -> str:
        if record.run_id not in self.pages:
            msg = f"run {record.run_id} has no Run Report page in review"
            raise RunNotInReviewError(msg)
        return self.pages[record.run_id]

    def finalise_run(
        self,
        record: RunRecord,
        *,
        signals: Sequence[TrackedSignal],
        facts: Sequence[Fact],
        finalised_at: datetime,
        pack_files: Mapping[str, bytes],
    ) -> Path:
        raise NotImplementedError  # pragma: no cover


class _Clock:
    def __init__(self) -> None:
        self.readings = 0

    def now(self) -> datetime:
        self.readings += 1
        return NOW + timedelta(minutes=self.readings)


def _page(record: RunRecord, review: RunReview) -> str:
    section = HtmlRunReportRenderer().render_run_report(overrides_report(record, review))
    return f"<header>week {record.week}</header>\n{section}\n<footer>kept</footer>"


@dataclass
class _Harness:
    state: _MemoryState = field(default_factory=_MemoryState)
    store: _MemoryRunStore = field(default_factory=_MemoryRunStore)
    clock: _Clock = field(default_factory=_Clock)

    def in_review(self, week: int = 5, **options: object) -> RunRecord:
        record = self.state.add(week, **options)  # type: ignore[arg-type]  # add's keywords
        self.store.pages[record.run_id] = _page(record, RunReview(items=ITEMS))
        return record

    def override(self, command: OverrideCommand) -> Override:
        recorded = handle_override(
            command,
            program_id="PRG-ERP",
            state=self.state,
            run_store=self.store,
            renderer=HtmlRunReportRenderer(),
            clock=self.clock,
        )
        assert recorded.report_path.name == "run-report.html"
        return recorded.override


def _red(run_id: str, target: str = "WS-FIN") -> RagStatusOverride:
    return RagStatusOverride(
        kind="rag_status",
        run_id=run_id,
        target_id=target,
        status=RagStatus.RED,
        reason="The cutover rehearsal slipped",
    )


def test_an_override_is_recorded_and_the_section_regenerated_in_the_review_page() -> None:
    harness = _Harness()
    record = harness.in_review()
    override = harness.override(_red(record.run_id))

    assert harness.state.recorded == [override]
    assert (override.original, override.value) == ("Green", "Red")
    assert override.direction is OverrideDirection.HARDENING
    assert override.recorded_at == NOW + timedelta(minutes=1)
    assert (override.program_id, override.week) == ("PRG-ERP", 5)
    page = harness.store.pages[record.run_id]
    assert page.startswith("<header>week 5</header>\n")
    assert page.endswith("\n<footer>kept</footer>")
    region = page[page.index(BEGIN_MARKER) : page.index(END_MARKER)]
    assert "Green \N{RIGHTWARDS ARROW} Red" in region
    assert "The cutover rehearsal slipped" in region


def test_a_second_override_keeps_the_first_on_the_page() -> None:
    harness = _Harness()
    record = harness.in_review()
    harness.override(_red(record.run_id))
    harness.override(
        FalsePositiveOverride(
            kind="signal", run_id=record.run_id, target_id="SIG-005-001", reason="Duplicate"
        )
    )
    page = harness.store.pages[record.run_id]
    assert "Green \N{RIGHTWARDS ARROW} Red" in page
    assert "Raised (High) \N{RIGHTWARDS ARROW} False positive" in page
    assert "1 softening, 1 hardening" in page


def test_an_unknown_target_names_the_valid_ids_of_its_kind_and_records_nothing() -> None:
    harness = _Harness()
    record = harness.in_review()
    with pytest.raises(UnknownOverrideTargetError, match=r"valid: WS-FIN, MS-05$"):
        harness.override(_red(record.run_id, target="WS-XYZ"))
    with pytest.raises(UnknownOverrideTargetError, match=r"valid: SIG-005-001$"):
        harness.override(
            FalsePositiveOverride(
                kind="signal", run_id=record.run_id, target_id="WS-FIN", reason="Not a Signal"
            )
        )
    assert harness.state.recorded == []


def test_a_run_without_items_of_a_kind_says_so() -> None:
    harness = _Harness()
    record = harness.in_review(items=(SIGNAL,))
    with pytest.raises(UnknownOverrideTargetError, match="valid: none"):
        harness.override(_red(record.run_id))


def test_an_unknown_run_is_refused() -> None:
    with pytest.raises(UnknownRunError, match="not recorded"):
        _Harness().override(_red("05-20261201T090000Z"))


def test_a_final_run_is_refused_and_nothing_recorded() -> None:
    harness = _Harness()
    record = harness.in_review(final=True)
    with pytest.raises(RunAlreadyFinalError):
        harness.override(_red(record.run_id))
    assert harness.state.recorded == []


def test_a_run_without_its_review_page_is_refused() -> None:
    harness = _Harness()
    record = harness.state.add(5)
    with pytest.raises(RunNotInReviewError):
        harness.override(_red(record.run_id))
    assert harness.state.recorded == []


def test_a_page_made_before_overrides_is_refused_and_nothing_recorded() -> None:
    harness = _Harness()
    record = harness.state.add(5)
    harness.store.pages[record.run_id] = "<html>an old page</html>"
    with pytest.raises(RunReportRegenerationError):
        harness.override(_red(record.run_id))
    assert harness.state.recorded == []
    assert harness.store.pages[record.run_id] == "<html>an old page</html>"


def test_run_review_walks_the_chain_of_final_weeks_and_carries_overrides() -> None:
    harness = _Harness()
    week_4 = harness.state.add(4, final=True)
    red_4 = make_override(
        _red(week_4.run_id),
        WS_FIN,
        program_id="PRG-ERP",
        week=4,
        recorded_at=CREATED,
    )
    harness.state.recorded.append(red_4)
    week_5 = harness.state.add(5, final=True, previous=week_4.run_id)
    fp_5 = make_override(
        FalsePositiveOverride(
            kind="signal", run_id=week_5.run_id, target_id="SIG-005-001", reason="Duplicate"
        ),
        SIGNAL,
        program_id="PRG-ERP",
        week=5,
        recorded_at=CREATED,
    )
    harness.state.recorded.append(fp_5)
    week_6_items = (WS_FIN.model_copy(update={"original": "Amber", "rag_rank": 1}), SIGNAL)
    week_6 = harness.state.add(6, items=week_6_items, previous=week_5.run_id)

    review = run_review(
        harness.state,
        program_id="PRG-ERP",
        run_id=week_6.run_id,
        previous_run_id=week_5.run_id,
        items=week_6_items,
    )
    assert review.items == week_6_items
    assert review.overrides == ()
    assert review.carried == (fp_5,)
    assert review.lapsed == (
        LapsedOverride(override=red_4, why="the copilot's proposal changed from Green to Amber"),
    )


def test_run_review_without_a_previous_final_week_carries_nothing() -> None:
    harness = _Harness()
    record = harness.in_review()
    harness.override(_red(record.run_id))
    review = run_review(
        harness.state,
        program_id="PRG-ERP",
        run_id=record.run_id,
        previous_run_id=None,
        items=ITEMS,
    )
    assert [override.target_id for override in review.overrides] == ["WS-FIN"]
    assert (review.carried, review.lapsed) == ((), ())


def test_a_chain_naming_an_unknown_run_stops_there() -> None:
    harness = _Harness()
    review = run_review(
        harness.state,
        program_id="PRG-ERP",
        run_id="06-20261201T090000Z",
        previous_run_id="05-20261201T090000Z",
        items=ITEMS,
    )
    assert (review.carried, review.lapsed) == ((), ())


def test_a_run_made_before_overrides_is_refused_as_such_not_as_an_unknown_target() -> None:
    harness = _Harness()
    record = harness.state.add(5, items=())
    harness.store.pages[record.run_id] = "<html>an old page</html>"
    with pytest.raises(RunReportRegenerationError, match="made before Overrides"):
        harness.override(_red(record.run_id))
    assert harness.state.recorded == []
    assert harness.store.pages[record.run_id] == "<html>an old page</html>"


def test_a_chain_naming_an_unknown_run_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.WARNING, logger="delivery_copilot.application.overrides"):
        run_review(
            _Harness().state,
            program_id="PRG-ERP",
            run_id="06-20261201T090000Z",
            previous_run_id="05-20261201T090000Z",
            items=ITEMS,
        )
    [warning] = caplog.records
    assert warning.levelno == logging.WARNING
    assert "05-20261201T090000Z is not recorded" in warning.getMessage()


def test_a_chain_that_cycles_is_cut_and_logged(caplog: pytest.LogCaptureFixture) -> None:
    harness = _Harness()
    week_4 = _record(4)
    week_5 = harness.state.add(5, final=True, previous=week_4.run_id)
    harness.state.add(4, final=True, previous=week_5.run_id)
    with caplog.at_level(logging.WARNING, logger="delivery_copilot.application.overrides"):
        review = run_review(
            harness.state,
            program_id="PRG-ERP",
            run_id="06-20261201T090000Z",
            previous_run_id=week_5.run_id,
            items=ITEMS,
        )
    assert (review.carried, review.lapsed) == ((), ())
    [warning] = caplog.records
    assert f"returns to run {week_5.run_id}" in warning.getMessage()
