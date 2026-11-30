"""The Contingency section renders each drawdown, its links and the unlinked data gap (FR-15)."""

from __future__ import annotations

import re
import tomllib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.boundary import validate_records
from delivery_contracts.finance import ContingencyDrawdown, Contract
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.application.run_report import discover_sections
from delivery_copilot.domain.compute import ComputeInputs, run_compute
from delivery_copilot.domain.compute_contingency import COMPUTE
from delivery_copilot.domain.run_report import ReportInputs, RunReport, build_run_report
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
RUN_ID = "03-20261127T090507Z"
HOSTILE = "<script>x</script>{{ 7*7 }}"
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
CONTRACT = {
    "contract_id": "CTR-001",
    "program_id": "PRG-ERP",
    "contract_value": "1000.00",
    "currency": "EUR",
    "planned_margin": "100.00",
    "signed_on": "2026-01-19",
}
DRAWDOWNS = [
    {
        "drawdown_id": "CD-001",
        "week": 2,
        "amount": "200.00",
        "reason": "Overrun",
        "work_item_id": "A-1",
    },
    {"drawdown_id": "CD-002", "week": 3, "amount": "150.00", "reason": HOSTILE},
]


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _report(config: ProgramConfig, drawdowns: list[dict[str, str]] | None = None) -> RunReport:
    snapshot = WeekSnapshot(
        program_id="PRG-ERP",
        week=3,
        datasets={
            "contract": validate_records(Contract, [CONTRACT], source="contract"),
            "contingency_drawdowns": validate_records(
                ContingencyDrawdown,
                DRAWDOWNS if drawdowns is None else drawdowns,
                source="contingency_drawdowns",
            ),
        },
        gaps=(),
    )
    computed = run_compute(ComputeInputs(snapshot=snapshot, config=config), (COMPUTE,))
    record = RunRecord.from_snapshot(
        run_id=RUN_ID, snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    inputs = ReportInputs(
        record=record, snapshot=snapshot, config=config, run_cost=NO_COST, computed=computed
    )
    section = next(spec for spec in discover_sections() if spec.key == "contingency")
    return build_run_report(inputs, (section,))


def _section(config: ProgramConfig, drawdowns: list[dict[str, str]] | None = None) -> str:
    html = HtmlRunReportRenderer().render_run_report(_report(config, drawdowns))
    return html[html.index('id="section-contingency"') :]


def test_each_drawdown_links_its_amount_and_shows_its_links(config: ProgramConfig) -> None:
    html = _section(config)
    assert '<a href="#fact-contingency_drawdown.drawdown.cd_001">EUR 200.00</a>' in html
    assert "Work Item A-1" in html
    assert 'id="fact-contingency_unlinked.program"' in html


def test_the_unlinked_drawdown_is_shown_under_a_data_gap_notice(config: ProgramConfig) -> None:
    html = _section(config)
    gap = html[html.index('<div class="notice">') :]
    gap = gap[: gap.index("</div>")]
    assert "Data gap" in gap
    assert "CD-002" in gap
    assert "CD-001" not in gap


def test_source_text_is_escaped(config: ProgramConfig) -> None:
    html = _section(config)
    assert "<script>x</script>" not in html
    assert "&lt;script&gt;x&lt;/script&gt;" in html
    assert "{{ 7*7 }}" in html  # shown as text, never evaluated
    assert not re.search(r"\b49\b", html)


def test_finance_rows_without_finance_facts_say_not_computed(config: ProgramConfig) -> None:
    assert "Not computed for this run" in _section(config)


def test_the_unlinked_drawdown_signal_is_listed_with_its_cited_facts(
    config: ProgramConfig,
) -> None:
    html = _section(config)
    signals = html[html.index("<h3>Data-quality Signals</h3>") :]
    signals = signals[: signals.index("</ul>")]
    assert "<strong>SIG-003-001</strong> (Medium)" in signals
    assert 'href="#fact-contingency_drawdown.drawdown.cd_002"' in signals
    assert 'href="#fact-contingency_unlinked.program"' in signals


def test_no_drawdowns_says_so_and_shows_no_data_gap(config: ProgramConfig) -> None:
    html = _section(config, [])
    assert "No contingency drawdowns" in html
    assert '<div class="notice">' not in html
