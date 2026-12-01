"""Run Report section "Overrides (DM review)": built only through effective state (FR-25, G-4)."""

from __future__ import annotations

import tomllib
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.answer_key import RagStatus, RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import Signal, WorkItemCitation
from delivery_copilot.adapters.run_report_html import TEMPLATES_DIR, HtmlRunReportRenderer
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.errors import RunReportRegenerationError
from delivery_copilot.domain.override_commands import (
    FalsePositiveOverride,
    OverrideKind,
    RagStatusOverride,
)
from delivery_copilot.domain.overrides import (
    LapsedOverride,
    ReviewItem,
    RunReview,
    make_override,
)
from delivery_copilot.domain.rag_gate import CANNOT_ASSESS
from delivery_copilot.domain.report_section_overrides import (
    BEGIN_MARKER,
    END_MARKER,
    NO_OVERRIDE_TEXT,
    SECTION,
    LapsedRow,
    OverrideRow,
    TargetRow,
    overrides_report,
    replace_marked_region,
    section_data,
)
from delivery_copilot.domain.run_report import ReportInputs, build_run_report
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)
RECORDED = datetime(2026, 12, 1, 10, 30, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
RUN = "05-20261201T090507Z"
WS_FIN = ReviewItem(
    kind=OverrideKind.RAG_STATUS,
    target_id="WS-FIN",
    label="Workstream WS-FIN",
    original="Green",
    rag_rank=0,
)
MS_05 = ReviewItem(
    kind=OverrideKind.RAG_STATUS, target_id="MS-05", label="Milestone MS-05", original=CANNOT_ASSESS
)
SIGNAL = ReviewItem(
    kind=OverrideKind.SIGNAL,
    target_id="SIG-005-001",
    label="Dependency DEP-01 is <Blocked>",
    original="Raised (High)",
    anchors=SignalAnchors(dependency_ids=("DEP-01",)),
)


def _red(reason: str = "Cutover slipped <b>twice</b>") -> RagStatusOverride:
    return RagStatusOverride(
        kind="rag_status", run_id=RUN, target_id="WS-FIN", status=RagStatus.RED, reason=reason
    )


RED = make_override(_red(), WS_FIN, program_id="PRG-ERP", week=5, recorded_at=RECORDED)
AMBER = make_override(
    RagStatusOverride(
        kind="rag_status", run_id=RUN, target_id="MS-05", status=RagStatus.AMBER, reason="Known"
    ),
    MS_05,
    program_id="PRG-ERP",
    week=5,
    recorded_at=RECORDED + timedelta(minutes=1),
)
CARRIED_FP = make_override(
    FalsePositiveOverride(
        kind="signal", run_id="04-20261124T090507Z", target_id="SIG-005-001", reason="Duplicate"
    ),
    SIGNAL,
    program_id="PRG-ERP",
    week=4,
    recorded_at=RECORDED - timedelta(days=7),
)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _record(config: ProgramConfig) -> RunRecord:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=5, datasets={}, gaps=())
    return RunRecord.from_snapshot(
        run_id=RUN, snapshot=snapshot, request=None, created_at=NOW, config=config
    )


def _inputs(config: ProgramConfig, review: RunReview | None) -> ReportInputs:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=5, datasets={}, gaps=())
    return ReportInputs(
        record=_record(config),
        snapshot=snapshot,
        config=config,
        run_cost=NO_COST,
        review=review,
    )


def test_the_section_is_overrides_at_order_50_and_reads_no_dataset() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order, SECTION.datasets) == (
        "overrides",
        "Overrides (DM review)",
        50,
        (),
    )


def test_each_override_in_effect_shows_original_value_reason_and_direction() -> None:
    review = RunReview(items=(WS_FIN, MS_05, SIGNAL), overrides=(AMBER, RED), carried=(CARRIED_FP,))
    data = section_data(review)
    assert data["rows"] == (
        OverrideRow(
            kind="RAG Status",
            target_id="WS-FIN",
            label="Workstream WS-FIN",
            original="Green",
            value="Red",
            reason="Cutover slipped <b>twice</b>",
            direction="hardening",
            recorded="2026-12-01 10:30 UTC",
            role="Delivery Manager",
            carried_from=None,
        ),
        OverrideRow(
            kind="RAG Status",
            target_id="MS-05",
            label="Milestone MS-05",
            original=CANNOT_ASSESS,
            value="Amber",
            reason="Known",
            direction="not comparable",
            recorded="2026-12-01 10:31 UTC",
            role="Delivery Manager",
            carried_from=None,
        ),
        OverrideRow(
            kind="Signal",
            target_id="SIG-005-001",
            label="Dependency DEP-01 is <Blocked>",
            original="Raised (High)",
            value="False positive",
            reason="Duplicate",
            direction="softening",
            recorded="2026-11-24 10:30 UTC",
            role="Delivery Manager",
            carried_from=4,
        ),
    )
    assert data["counts_text"] == (
        "Direction of this run's Overrides: 0 softening, 1 hardening, 0 unchanged, "
        "1 not comparable."
    )


def test_lapsed_overrides_are_listed_with_why_and_targets_are_named() -> None:
    lapsed = LapsedOverride(override=CARRIED_FP, why="its Signal gained an anchor: Milestone MS-05")
    data = section_data(RunReview(items=(WS_FIN, MS_05, SIGNAL), lapsed=(lapsed,)))
    assert data["rows"] == ()
    assert data["empty_text"] == NO_OVERRIDE_TEXT
    assert data["lapsed"] == (
        LapsedRow(
            kind="Signal",
            target_id="SIG-005-001",
            original="Raised (High)",
            value="False positive",
            reason="Duplicate",
            week=4,
            why="its Signal gained an anchor: Milestone MS-05",
        ),
    )
    assert data["targets"] == (
        TargetRow(kind="RAG Status", command="rag-status", ids="WS-FIN, MS-05"),
        TargetRow(kind="Signal", command="false-positive", ids="SIG-005-001"),
    )


def test_without_a_stored_review_the_section_shows_the_runs_own_items(
    config: ProgramConfig,
) -> None:
    signal = Signal(
        signal_id="SIG-005-001",
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(dependency_ids=("DEP-01",)),
        citations=(WorkItemCitation(work_item_id="INT-819"),),
        week=5,
        level=RiskLevel.HIGH,
        description="Dependency DEP-01 is Blocked",
    )
    inputs = replace(_inputs(config, None), computed=ComputeResult(signals=(signal,)))
    data = SECTION.build(inputs)
    assert data["rows"] == ()
    assert data["targets"] == (
        TargetRow(kind="Signal", command="false-positive", ids="SIG-005-001"),
    )


def _page(config: ProgramConfig, review: RunReview) -> str:
    report = build_run_report(_inputs(config, review), (SECTION,))
    return HtmlRunReportRenderer().render_run_report(report)


def test_the_page_escapes_run_data_and_wraps_the_section_in_its_markers(
    config: ProgramConfig,
) -> None:
    page = _page(config, RunReview(items=(WS_FIN, SIGNAL), overrides=(RED,)))
    section = page[page.index('id="section-overrides"') :]
    assert page.count(BEGIN_MARKER) == 1
    assert page.count(END_MARKER) == 1
    assert section.index(BEGIN_MARKER) < section.index("Green \N{RIGHTWARDS ARROW} Red")
    assert "Cutover slipped &lt;b&gt;twice&lt;/b&gt;" in section
    assert "Dependency DEP-01 is &lt;Blocked&gt;" not in section  # only overridden items shown
    assert "copilot override rag-status" in section


def test_the_partial_holds_the_markers() -> None:
    partial = (TEMPLATES_DIR / "sections" / "overrides.html.j2").read_text(encoding="utf-8")
    assert partial.startswith(BEGIN_MARKER)
    assert partial.rstrip().endswith(END_MARKER)


def test_a_one_section_report_renders_only_the_overrides(config: ProgramConfig) -> None:
    report = overrides_report(_record(config), RunReview(items=(WS_FIN,), overrides=(RED,)))
    assert [section.key for section in report.sections] == ["overrides"]
    assert (report.run_id, report.week, report.program_id) == (RUN, 5, "PRG-ERP")
    html = HtmlRunReportRenderer().render_run_report(report)
    assert "Green \N{RIGHTWARDS ARROW} Red" in html


def test_replace_marked_region_splices_the_fresh_section_into_the_page(
    config: ProgramConfig,
) -> None:
    old_page = _page(config, RunReview(items=(WS_FIN,)))
    fresh = HtmlRunReportRenderer().render_run_report(
        overrides_report(_record(config), RunReview(items=(WS_FIN,), overrides=(RED,)))
    )
    new_page = replace_marked_region(old_page, fresh)
    assert "Green \N{RIGHTWARDS ARROW} Red" in new_page
    assert NO_OVERRIDE_TEXT not in new_page
    before, after = old_page.split(BEGIN_MARKER)[0], old_page.split(END_MARKER)[1]
    assert new_page.startswith(before)
    assert new_page.endswith(after)


@pytest.mark.parametrize(
    "page",
    [
        "<html>no section</html>",
        f"<html>{BEGIN_MARKER} only the start</html>",
        f"<html>{END_MARKER} {BEGIN_MARKER}</html>",
        f"<html>{BEGIN_MARKER}{END_MARKER}{BEGIN_MARKER}{END_MARKER}</html>",
    ],
)
def test_a_page_without_one_marked_region_cannot_be_regenerated(page: str) -> None:
    fresh = f"{BEGIN_MARKER}new{END_MARKER}"
    with pytest.raises(RunReportRegenerationError, match="Overrides section"):
        replace_marked_region(page, fresh)
    with pytest.raises(RunReportRegenerationError):
        replace_marked_region(fresh, page)
