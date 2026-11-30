"""The Run Report renders offline with Jinja2 autoescape; run data is never a template (AD-5)."""

from __future__ import annotations

import re
import tomllib
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from jinja2 import StrictUndefined

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.boundary import validate_records
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.program import Program, Workstream
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import FactCitation, Signal
from delivery_contracts.source import SourceOperation
from delivery_copilot.adapters.run_report_html import TEMPLATES_DIR, HtmlRunReportRenderer
from delivery_copilot.application.run_report import discover_sections
from delivery_copilot.domain.compute import ComputeFailure, ComputeResult
from delivery_copilot.domain.errors import RunReportTemplateError
from delivery_copilot.domain.report_section_evm import READING_GUIDE
from delivery_copilot.domain.run_report import (
    ReportInputs,
    ReportSection,
    RunReport,
    SectionData,
    SectionSpec,
    build_run_report,
)
from delivery_copilot.domain.runs import GapReason, RunRecord, SourceGap, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage
from delivery_copilot.ports.artifact import ArtifactPort

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
RUN_ID = "03-20261127T090507Z"
HOSTILE = "<script>x</script>{{ 7*7 }}{% raw %}"
WORKSTREAM = {"workstream_id": "WS-FIN", "program_id": "PRG-ERP", "name": "Finance"}
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
EXTERNAL = re.compile(r"https?:|//|@import", re.IGNORECASE)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _report(
    config: ProgramConfig,
    *,
    gaps: tuple[SourceGap, ...] = (),
    request: str | None = "Weekly cut",
    sections: tuple[SectionSpec, ...] | None = None,
    quarantine: bool = False,
) -> RunReport:
    rows: list[object] = [WORKSTREAM, {"name": 3}] if quarantine else [WORKSTREAM]
    snapshot = WeekSnapshot(
        program_id="PRG-ERP",
        week=3,
        datasets={"workstreams": validate_records(Workstream, rows, source="workstreams")},
        gaps=gaps,
    )
    record = RunRecord.from_snapshot(
        run_id=RUN_ID, snapshot=snapshot, request=request, created_at=NOW, config=config
    )
    inputs = ReportInputs(record=record, snapshot=snapshot, config=config, run_cost=NO_COST)
    return build_run_report(inputs, discover_sections() if sections is None else sections)


def _rows(inputs: ReportInputs) -> SectionData:
    return {"rows": ()}


def _render(report: RunReport, renderer: ArtifactPort | None = None) -> str:
    return (renderer or HtmlRunReportRenderer()).render_run_report(report)


def test_environment_autoescapes_and_fails_on_undefined_values() -> None:
    environment = HtmlRunReportRenderer().environment
    assert environment.autoescape is True
    assert environment.undefined is StrictUndefined


def test_templates_ship_inside_the_package_without_being_a_package() -> None:
    assert (TEMPLATES_DIR / "page.html.j2").is_file()
    assert TEMPLATES_DIR.is_relative_to(Path(__file__).parents[3] / "src" / "delivery_copilot")
    assert not list(TEMPLATES_DIR.parent.rglob("__init__.py"))


def test_page_shows_header_labels_and_the_dm_only_audience(config: ProgramConfig) -> None:
    html = _render(_report(config))
    assert html.startswith("<!DOCTYPE html>")
    for text in (
        "PRG-ERP",
        "Week 3",
        RUN_ID,
        "2026-11-27 09:05:07 UTC",
        "Weekly cut",
        "Synthetic data, fictional company",
        "For the DM only",
        "No agent calls (code-only run): USD 0.0000",
    ):
        assert text in html


def test_page_has_the_phase_2_sections_and_loaded_data(config: ProgramConfig) -> None:
    html = _render(_report(config))
    assert "Unowned problems" in html
    assert "Client-caused delays" in html
    assert html.count("Phase 2: not collected yet") == 2
    assert "Loaded data" in html
    assert "workstreams" in html
    assert html.index("Unowned problems") < html.index("Loaded data")


def test_page_without_gaps_says_every_source_loaded(config: ProgramConfig) -> None:
    html = _render(_report(config))
    assert "No data gaps: every source loaded in full." in html
    assert "Incomplete: see data-gap notice" not in html


def test_page_without_request_says_so(config: ProgramConfig) -> None:
    assert "No request" in _render(_report(config, request=None))


def test_page_references_no_external_url_and_runs_no_script(config: ProgramConfig) -> None:
    gap = SourceGap(
        operation=SourceOperation.GET_FINANCE, datasets=("contract",), reason=GapReason.TIMEOUT
    )
    html = _render(_report(config, gaps=(gap,), quarantine=True))
    assert EXTERNAL.search(html) is None
    assert all(match.startswith("url(data:") for match in re.findall(r"url\([^)]*", html))
    assert "<script" not in html.lower()
    assert "<style>" in html


def test_hostile_request_is_escaped_and_never_evaluated(config: ProgramConfig) -> None:
    html = _render(_report(config, request=HOSTILE))
    assert "&lt;script&gt;x&lt;/script&gt;{{ 7*7 }}{% raw %}" in html
    assert "<script" not in html.lower()
    assert "49" not in html


def test_data_gap_notice_names_source_status_reason_datasets_and_sections(
    config: ProgramConfig,
) -> None:
    gap = SourceGap(
        operation=SourceOperation.GET_TRANSCRIPTS,
        datasets=("transcripts",),
        reason=GapReason.DISABLED,
    )
    talk = SectionSpec(
        key="loaded_data", title="Talk", order=1, datasets=("transcripts",), build=_rows
    )
    html = _render(_report(config, gaps=(gap,), quarantine=True, sections=(talk,)))
    notice = html[html.index('id="data-gaps"') : html.index("</section>", html.index("data-gaps"))]
    for text in (
        "Transcripts",
        "get_transcripts",
        "missing",
        "the source is turned off for this run",
        "transcripts",
        "Sections affected: Talk",
        "Program",
        "partial",
        "workstreams",
    ):
        assert text in notice
    assert "1 quarantined record" in notice
    assert "Incomplete: see data-gap notice" in html


def test_notice_without_affected_sections_says_no_section_uses_the_data(
    config: ProgramConfig,
) -> None:
    gap = SourceGap(
        operation=SourceOperation.GET_TRANSCRIPTS,
        datasets=("transcripts",),
        reason=GapReason.DISABLED,
    )
    html = _render(_report(config, gaps=(gap,), sections=()))
    assert "No report section uses this data yet" in html


def _extra_build(inputs: ReportInputs) -> SectionData:
    return {"text": HOSTILE}


EXTRA = SectionSpec(key="extra", title="Extra <b>", order=1, datasets=(), build=_extra_build)


def test_a_new_section_partial_is_rendered_from_an_added_template_folder(
    config: ProgramConfig, tmp_path: Path
) -> None:
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections" / "extra.html.j2").write_text(
        "<p class=extra>{{ section.data.text }}</p>"
    )
    renderer = HtmlRunReportRenderer(extra_template_dirs=(tmp_path,))
    html = _render(_report(config, sections=(*discover_sections(), EXTRA)), renderer)
    assert "<p class=extra>&lt;script&gt;x&lt;/script&gt;{{ 7*7 }}{% raw %}</p>" in html
    assert "Extra &lt;b&gt;" in html
    assert html.index("Extra &lt;b&gt;") < html.index("Unowned problems")


def test_a_section_without_a_partial_raises_naming_its_key(config: ProgramConfig) -> None:
    with pytest.raises(RunReportTemplateError, match="extra"):
        _render(_report(config, sections=(EXTRA,)))


def test_a_section_key_is_checked_before_it_names_a_partial(config: ProgramConfig) -> None:
    report = _report(config, sections=())
    bad = ReportSection(key="../page", title="Bad", order=1, datasets=(), incomplete=False, data={})
    with pytest.raises(RunReportTemplateError, match="page"):
        _render(RunReport(**{**report.__dict__, "sections": (bad,)}))


def test_an_undefined_value_in_a_partial_is_an_error(config: ProgramConfig, tmp_path: Path) -> None:
    (tmp_path / "sections").mkdir()
    (tmp_path / "sections" / "extra.html.j2").write_text("{{ section.data.missing }}")
    renderer = HtmlRunReportRenderer(extra_template_dirs=(tmp_path,))
    with pytest.raises(RunReportTemplateError, match="extra"):
        _render(_report(config, sections=(EXTRA,)), renderer)


def _cells(html: str, dataset: str) -> list[str]:
    row = html[html.index(f"<tr><td>{dataset}</td>") :]
    row = row[: row.index("</tr>")]
    return re.findall(r"<td[^>]*>([^<]*)</td>", row)


def test_page_shows_program_name_and_the_loaded_data_table(config: ProgramConfig) -> None:
    program = {
        "program_id": "PRG-ERP",
        "name": "Test Program",
        "start_date": date(2026, 3, 2),
        "weeks": 10,
    }
    gap = SourceGap(
        operation=SourceOperation.GET_PROGRAM, datasets=("people",), reason=GapReason.TIMEOUT
    )
    snapshot = WeekSnapshot(
        program_id="PRG-ERP",
        week=3,
        datasets={
            "program": validate_records(Program, [program], source="program"),
            "workstreams": validate_records(
                Workstream, [WORKSTREAM, {"name": 3}], source="workstreams"
            ),
        },
        gaps=(gap,),
    )
    record = RunRecord.from_snapshot(
        run_id=RUN_ID, snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    inputs = ReportInputs(record=record, snapshot=snapshot, config=config, run_cost=NO_COST)
    html = _render(build_run_report(inputs, discover_sections()))
    assert re.search(r"<h1>Run Report: PRG-ERP \(Test Program\), Week 3</h1>", html)
    assert _cells(html, "program") == ["program", "Program", "1", "0", "Loaded"]
    assert _cells(html, "workstreams") == ["workstreams", "Program", "1", "1", "Partial"]
    assert _cells(html, "people") == ["people", "Program", "-", "-", "Missing"]


def test_page_forbids_loading_anything_through_its_csp(config: ProgramConfig) -> None:
    html = _render(_report(config))
    assert re.search(
        r'<meta http-equiv="Content-Security-Policy" content="default-src \'none\';', html
    )


def _finance_report(config: ProgramConfig, registry: FactRegistry) -> RunReport:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=3, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id=RUN_ID, snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    inputs = ReportInputs(
        record=record,
        snapshot=snapshot,
        config=config,
        run_cost=NO_COST,
        computed=ComputeResult(registry=registry),
    )
    finance = next(section for section in discover_sections() if section.key == "finance")
    return build_run_report(inputs, (finance,))


def _money_fact(identifier: str, value: str, source: SourceReference) -> Fact:
    return Fact.model_validate(
        {
            "fact_id": identifier,
            "value": Decimal(value),
            "unit": FactUnit.MONEY,
            "currency": "EUR",
            "sources": (source,),
        }
    )


def test_finance_figures_link_to_their_source_list(config: ProgramConfig) -> None:
    registry = FactRegistry()
    budgets = SourceReference(dataset="workstream_budgets", record_ids=("WS-FIN", "WS-INT"))
    registry.add(_money_fact("budget.program", "725611", budgets))
    contract = SourceReference(dataset="contract", record_ids=("CTR-001",))
    registry.add(_money_fact("margin_vs_plan.program", "-182234.695", contract))
    html = _render(_finance_report(config, registry))
    assert '<a href="#fact-margin_vs_plan.program">EUR -182,234.70</a>' in html
    sources = html[html.index('id="fact-margin_vs_plan.program"') :]
    sources = sources[: sources.index("</li>")]
    assert "contract" in sources
    assert "CTR-001" in sources
    assert 'id="fact-budget.program"' in html
    assert "WS-FIN, WS-INT" in html
    assert "Not defined yet" in html  # e.g. the forecast margin, never registered here


def test_finance_section_without_figures_shows_its_message(config: ProgramConfig) -> None:
    html = _render(_finance_report(config, FactRegistry()))
    assert "Not computed for this run" in html
    assert "<table" not in html[html.index('id="section-finance"') :]


def _evm_report(
    config: ProgramConfig, registry: FactRegistry, computed: ComputeResult | None = None
) -> RunReport:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=3, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id=RUN_ID, snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    inputs = ReportInputs(
        record=record,
        snapshot=snapshot,
        config=config,
        run_cost=NO_COST,
        computed=ComputeResult(registry=registry) if computed is None else computed,
    )
    evm = next(section for section in discover_sections() if section.key == "evm")
    return build_run_report(inputs, (evm,))


def test_evm_figures_link_to_their_source_list(config: ProgramConfig) -> None:
    registry = FactRegistry()
    work = SourceReference(dataset="work_items")
    registry.add(_money_fact("earned_value.program", "2000", work))
    registry.add(_money_fact("actual_cost.program", "6760", work))
    registry.add(
        Fact.model_validate(
            {
                "fact_id": "cost_variance.program",
                "value": Decimal(-4760),
                "unit": FactUnit.MONEY,
                "currency": "EUR",
                "derived_from": ("earned_value.program", "actual_cost.program"),
            }
        )
    )
    html = _render(_evm_report(config, registry))
    section = html[html.index('id="section-evm"') :]
    assert '<a href="#fact-cost_variance.program">EUR -4,760.00</a>' in section
    entry = section[section.index('<li id="fact-cost_variance.program"') :]
    entry = entry[: entry.index("</li>")]
    assert 'href="#fact-earned_value.program"' in entry
    assert 'id="fact-earned_value.program"' not in section  # listed by the Finance section
    assert "Not defined yet" in section
    assert "0/100" in section
    assert "Phase 2" in section


def test_evm_section_without_figures_shows_its_message(config: ProgramConfig) -> None:
    html = _render(_evm_report(config, FactRegistry()))
    section = html[html.index('id="section-evm"') :]
    assert "Not computed for this run" in section
    assert "<table" not in section


def test_evm_section_lists_schedule_signals_and_a_failed_check_note(
    config: ProgramConfig,
) -> None:
    registry = FactRegistry()
    work = SourceReference(dataset="work_items")
    registry.add(_money_fact("cost_variance.program", "-4760", work))
    registry.add(
        Fact.model_validate(
            {
                "fact_id": "schedule_variance_time.workstream.ws_a",
                "value": Decimal("-1.5"),
                "unit": FactUnit.WEEKS,
                "sources": (SourceReference(dataset="planned_value"),),
            }
        )
    )
    signal = Signal(
        signal_id="SIG-003-001",
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(workstream_ids=("WS-A",)),
        citations=(FactCitation(fact_id="schedule_variance_time.workstream.ws_a"),),
        week=3,
        level=RiskLevel.HIGH,
        description="Workstream WS-A is at least 1 week behind schedule by Earned Schedule",
    )
    failure = ComputeFailure(key="evm", status="signals_failed", reason="threshold unusable")
    computed = ComputeResult(registry=registry, signals=(signal,), failures=(failure,))
    html = _render(_evm_report(config, registry, computed))
    section = html[html.index('id="section-evm"') :]
    section = section[: section.index("</section>")]
    assert "Signal check not run: threshold unusable" in section
    assert READING_GUIDE in section
    signals = section[section.index("<h3>Schedule Signals</h3>") :]
    item = signals[signals.index("<li>") : signals.index("</li>")]
    assert "<strong>SIG-003-001</strong> (High)" in item
    assert 'href="#fact-schedule_variance_time.workstream.ws_a"' in item
