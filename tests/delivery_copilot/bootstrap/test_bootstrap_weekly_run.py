"""The composition root loads config first, then wires source, run store, clock and tracer."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from delivery_contracts.facts import Fact
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.signals import Signal
from delivery_contracts.source import SourceOperation
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.adapters.log_redaction import RedactingLogFilter
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.adapters.trace_file import read_trace_file
from delivery_copilot.adapters.trace_run import RunTracer
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap import weekly_run as bootstrap_weekly_run
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import (
    DEFAULT_CONFIG_DIR,
    DEFAULT_RUNS_DIR,
    build_source,
    configure_logging,
    finalise_weekly,
    run_weekly,
    trace_export_file,
    with_disabled_operations,
)
from delivery_copilot.domain.errors import (
    ProgramConfigError,
    StateError,
    UnknownProgramError,
    UnknownRunError,
    WeekAlreadyFinalError,
)
from delivery_copilot.domain.runs import config_fingerprint
from delivery_copilot.ports.llm import LLMRequest
from delivery_copilot.ports.source import SourcePort
from mcp_delivery_data.server import create_server

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)


class _FixedClock:
    def now(self) -> datetime:
        return NOW


class _SourceFactorySpy:
    def __init__(self) -> None:
        self.calls: list[SourceConfig] = []

    def __call__(self, config: SourceConfig) -> SourcePort:
        self.calls.append(config)
        server = create_server()
        return McpSource(
            lambda: Client(server),
            timeout_seconds=config.timeout_seconds,
            disabled_operations=config.disabled_operations,
        )


class _TracerSpy:
    def __init__(self) -> None:
        self.run_ids: list[str] = []
        self.tracers: list[RunTracer] = []

    def __call__(self, run_id: str) -> RunTracer:
        self.run_ids.append(run_id)
        tracer = build_tracer(run_id, env={})
        self.tracers.append(tracer)
        return tracer


@pytest.fixture
def config_dir(tmp_path: Path, repo_root: Path) -> Path:
    folder = tmp_path / "programs"
    shutil.copytree(repo_root / "config" / "programs", folder)
    return folder


def test_defaults_point_at_the_repository(repo_root: Path) -> None:
    assert repo_root / "config" / "programs" == DEFAULT_CONFIG_DIR
    assert repo_root / "runs" == DEFAULT_RUNS_DIR


def test_runs_a_week_into_a_new_run_folder(config_dir: Path, tmp_path: Path) -> None:
    spy = _SourceFactorySpy()
    tracers = _TracerSpy()
    started = run_weekly(
        agent_steps=(),  # code-only: no model call
        program_id="PRG-ERP",
        week=3,
        request="Weekly cut",
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=spy,
        clock=_FixedClock(),
        tracer_factory=tracers,
    )
    assert started.run_folder == (tmp_path / "runs" / "PRG-ERP" / "03-20261127T090507Z").resolve()
    assert (started.run_folder / "review").is_dir()
    saved = json.loads((started.run_folder / "run.json").read_text())
    assert saved["request"] == "Weekly cut"
    assert saved["gaps"] == []
    assert all(load["quarantined_count"] == 0 for load in saved["datasets"])
    assert [config.module for config in spy.calls] == ["mcp_delivery_data.server"]
    assert tracers.run_ids == ["03-20261127T090507Z"]
    assert started.report_path == started.run_folder / "review" / "run-report.html"
    page = started.report_path.read_text(encoding="utf-8")
    assert "03-20261127T090507Z" in page
    assert "No data gaps: every source loaded in full." in page
    assert saved["config_sha256"] == config_fingerprint(load_program_config(config_dir, "PRG-ERP"))


def test_disabled_operations_reach_the_source_the_record_and_the_page(
    config_dir: Path, tmp_path: Path
) -> None:
    spy = _SourceFactorySpy()
    started = run_weekly(
        agent_steps=(),  # code-only: no model call
        program_id="PRG-ERP",
        week=3,
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=spy,
        clock=_FixedClock(),
        tracer_factory=_TracerSpy(),
        disabled_operations=(SourceOperation.GET_TRANSCRIPTS,),
    )
    assert spy.calls[0].disabled_operations == (SourceOperation.GET_TRANSCRIPTS,)
    saved = json.loads((started.run_folder / "run.json").read_text())
    assert saved["source"]["disabled_operations"] == ["get_transcripts"]
    effective = with_disabled_operations(
        load_program_config(config_dir, "PRG-ERP"), (SourceOperation.GET_TRANSCRIPTS,)
    )
    assert saved["config_sha256"] == config_fingerprint(effective)
    assert saved["gaps"] == [
        {
            "operation": "get_transcripts",
            "datasets": ["transcripts"],
            "reason": "the source is turned off for this run",
        }
    ]
    page = started.report_path.read_text(encoding="utf-8")
    assert "the source is turned off for this run" in page


def test_disabled_operations_are_added_to_the_configured_ones_once(config_dir: Path) -> None:
    config = load_program_config(config_dir, "PRG-ERP")
    configured = with_disabled_operations(config, (SourceOperation.GET_FINANCE,))
    merged = with_disabled_operations(
        configured, (SourceOperation.GET_TRANSCRIPTS, SourceOperation.GET_FINANCE)
    )
    assert merged.source.disabled_operations == (
        SourceOperation.GET_FINANCE,
        SourceOperation.GET_TRANSCRIPTS,
    )
    assert merged.source.module == config.source.module
    assert merged.workstreams == config.workstreams
    assert with_disabled_operations(config, ()) is config


def test_invalid_config_fails_before_the_source_is_built(config_dir: Path, tmp_path: Path) -> None:
    path = config_dir / "PRG-ERP.toml"
    path.write_text(path.read_text().replace('"0.15"', "-1"))
    spy = _SourceFactorySpy()
    with pytest.raises(ProgramConfigError, match=r"thresholds\.workstream_overspend"):
        run_weekly(
            agent_steps=(),  # code-only: no model call
            program_id="PRG-ERP",
            week=3,
            config_dir=config_dir,
            runs_dir=tmp_path / "runs",
            env={},
            source_factory=spy,
        )
    assert spy.calls == []
    assert not (tmp_path / "runs").exists()


@pytest.mark.parametrize("program_id", ["PRG-NOPE", "../x"])
def test_unknown_program_fails_before_the_source_is_built(
    config_dir: Path, tmp_path: Path, program_id: str
) -> None:
    spy = _SourceFactorySpy()
    with pytest.raises(UnknownProgramError, match="PRG-ERP"):
        run_weekly(
            agent_steps=(),  # code-only: no model call
            program_id=program_id,
            week=3,
            config_dir=config_dir,
            runs_dir=tmp_path / "runs",
            env={},
            source_factory=spy,
        )
    assert spy.calls == []
    assert not (tmp_path / "runs").exists()


def test_build_source_runs_the_configured_module_over_stdio() -> None:
    config = SourceConfig(module="mcp_delivery_data.server", args=("--seed", "42"))
    source = build_source(config)
    assert isinstance(source, McpSource)
    assert source.name == "mcp_delivery_data.server"
    assert source.timeout_seconds == config.timeout_seconds
    assert source.disabled_operations == frozenset()


def test_build_source_turns_off_the_disabled_operations() -> None:
    config = SourceConfig(
        module="mcp_delivery_data.server", disabled_operations=(SourceOperation.GET_FINANCE,)
    )
    source = build_source(config)
    assert isinstance(source, McpSource)
    assert source.disabled_operations == frozenset({SourceOperation.GET_FINANCE})


def test_configure_logging_installs_the_redacting_filter() -> None:
    target = logging.getLogger("test.weekly_run.configure_logging")
    target.handlers.clear()
    try:
        configure_logging(env={}, logger=target)
        assert target.level == logging.INFO
        assert any(
            isinstance(log_filter, RedactingLogFilter)
            for handler in target.handlers
            for log_filter in handler.filters
        )
    finally:
        target.handlers.clear()


def test_week_3_page_shows_finance_figures_linked_to_their_sources(
    config_dir: Path, tmp_path: Path
) -> None:
    started = run_weekly(
        agent_steps=(),  # code-only: no model call
        program_id="PRG-ERP",
        week=3,
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=_SourceFactorySpy(),
        clock=_FixedClock(),
        tracer_factory=_TracerSpy(),
    )
    page = started.report_path.read_text(encoding="utf-8")
    finance = page[page.index('id="section-finance"') :]
    assert '<a href="#fact-margin_vs_plan.program">EUR -182,234.70</a>' in finance
    assert 'id="fact-margin_vs_plan.program"' in finance
    assert 'href="#fact-burn_vs_plan.workstream.ws_int"' in finance
    assert "No such term in the contract" in finance  # Milestones without a bonus
    entry = finance[finance.index('<li id="fact-margin_vs_plan.program"') :]
    entry = entry[: entry.index("</li>")]
    assert 'href="#fact-forecast_margin.program"' in entry
    assert started.computed.failures == ()
    # The only code Signal in week 3 is the week 1 keyword injection (Story 3.4).
    assert [s.anchors.utterance_ids for s in started.computed.signals] == [("TR-01-3-U05",)]


def test_a_finance_gap_skips_the_finance_step_and_the_run_completes(
    config_dir: Path, tmp_path: Path
) -> None:
    started = run_weekly(
        agent_steps=(),  # code-only: no model call
        program_id="PRG-ERP",
        week=4,
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=_SourceFactorySpy(),
        clock=_FixedClock(),
        tracer_factory=_TracerSpy(),
        disabled_operations=(SourceOperation.GET_FINANCE,),
    )
    failure = started.computed.failure_of("finance")
    assert failure is not None
    assert failure.status == "skipped"
    assert "contract" in failure.missing_datasets
    page = started.report_path.read_text(encoding="utf-8")
    finance = page[page.index('id="section-finance"') :]
    finance = finance[: finance.index("</section>")]
    assert "Incomplete: see data-gap notice" in finance
    assert "Not computed: missing datasets:" in finance
    assert "EUR" not in finance


def test_week_4_page_lists_the_overspend_signal_with_its_cited_facts(
    config_dir: Path, tmp_path: Path
) -> None:
    started = run_weekly(
        agent_steps=(),  # code-only: no model call
        program_id="PRG-ERP",
        week=4,
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=_SourceFactorySpy(),
        clock=_FixedClock(),
        tracer_factory=_TracerSpy(),
    )
    page = started.report_path.read_text(encoding="utf-8")
    signals = page[page.index("<h3>Overspend Signals</h3>") :]
    signals = signals[: signals.index("</ul>")]
    assert "<strong>SIG-004-001</strong> (High)" in signals
    assert 'href="#fact-burn_vs_plan.workstream.ws_int"' in signals


def test_week_8_page_shows_cd_018_as_a_data_gap_with_its_signal(
    config_dir: Path, tmp_path: Path
) -> None:
    started = run_weekly(
        agent_steps=(),  # code-only: no model call
        program_id="PRG-ERP",
        week=8,
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=_SourceFactorySpy(),
        clock=_FixedClock(),
        tracer_factory=_TracerSpy(),
    )
    page = started.report_path.read_text(encoding="utf-8")
    section = page[page.index('id="section-contingency"') :]
    section = section[: section.index("</section>")]
    assert "<tr><td>CD-018</td>" in section
    gap = section[section.index('<div class="notice">') :]
    assert "CD-018" in gap[: gap.index("</div>")]
    signals = section[section.index("<h3>Data-quality Signals</h3>") :]
    signals = signals[: signals.index("</ul>")]
    assert "(Medium)" in signals
    assert "CD-018" in signals
    assert 'href="#fact-contingency_drawdown.drawdown.cd_018"' in signals


def test_week_5_page_shows_the_raid_signal_for_dep_01(config_dir: Path, tmp_path: Path) -> None:
    started = run_weekly(
        agent_steps=(),  # code-only: no model call
        program_id="PRG-ERP",
        week=5,
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=_SourceFactorySpy(),
        clock=_FixedClock(),
        tracer_factory=_TracerSpy(),
    )
    page = started.report_path.read_text(encoding="utf-8")
    raid = page[page.index('id="section-raid"') :]
    raid = raid[: raid.index("</section>")]
    for expected in ("DEP-01", "INT-819", "MS-05", "Critical", "Risk Score 20"):
        assert expected in raid


def _section(page: str, key: str) -> str:
    part = page[page.index(f'id="section-{key}"') :]
    return part[: part.index("</section>")]


def test_week_7_page_shows_the_evm_section_for_the_program_and_each_workstream(
    config_dir: Path, tmp_path: Path
) -> None:
    started = run_weekly(
        agent_steps=(),  # code-only: no model call
        program_id="PRG-ERP",
        week=7,
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=_SourceFactorySpy(),
        clock=_FixedClock(),
        tracer_factory=_TracerSpy(),
    )
    assert started.computed.failure_of("evm") is None
    page = started.report_path.read_text(encoding="utf-8")
    ids = re.findall(r'id="([^"]+)"', page)
    assert len(ids) == len(set(ids))  # each page anchor once
    assert set(re.findall(r'href="#([^"]+)"', page)) <= set(ids)  # every link resolves
    evm = _section(page, "evm")
    for label in ("Program PRG-ERP", "WS-FIN Finance", "WS-INT", "WS-SCM", "WS-TST"):
        assert label in evm
    for metric in ("(CV)", "(SV)", "(CPI)", "(SPI)", "(EAC)", "(ETC)", "(SV(t))", "(SPI(t))"):
        assert metric in evm
    assert 'href="#fact-schedule_variance_time.program"' in evm
    assert 'id="fact-schedule_variance_time.program"' in evm
    assert 'href="#fact-planned_value.program"' in evm  # its source list is under Finance
    assert 'id="fact-planned_value.program"' not in evm
    assert "0/100" in evm
    for absent in ("VAC", "TCPI"):
        assert absent not in evm


class _TickingClock:
    """A clock one hour later at each reading, so each run has its own run ID."""

    def __init__(self) -> None:
        self.current = NOW

    def now(self) -> datetime:
        self.current += timedelta(hours=1)
        return self.current


def _run(config_dir: Path, runs: Path, week: int, clock: _TickingClock) -> StartedRun:
    return run_weekly(
        agent_steps=(),  # code-only: no model call
        program_id="PRG-ERP",
        week=week,
        config_dir=config_dir,
        runs_dir=runs,
        env={},
        source_factory=_SourceFactorySpy(),
        clock=clock,
        tracer_factory=_TracerSpy(),
    )


def test_a_run_is_recorded_in_the_program_state(config_dir: Path, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    started = _run(config_dir, runs, 3, _TickingClock())
    stored = SqliteState(runs).stored_run("PRG-ERP", started.record.run_id)
    assert stored is not None
    assert stored.status == "review"
    assert len(stored.figures) == len(started.computed.registry)
    assert (runs / "PRG-ERP" / "state.sqlite3").is_file()


def test_finalising_writes_final_and_the_state_reports_the_run_final(
    config_dir: Path, tmp_path: Path
) -> None:
    runs = tmp_path / "runs"
    clock = _TickingClock()
    started = _run(config_dir, runs, 3, clock)
    finalised = finalise_weekly(run_id=started.record.run_id, runs_dir=runs, clock=clock)
    final = started.run_folder / "final"
    assert finalised.final_folder == final
    assert not (started.run_folder / "review").exists()
    manifest = json.loads((final / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "final"
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((final / name).read_bytes()).hexdigest() == digest
    stored = SqliteState(runs).stored_run("PRG-ERP", started.record.run_id)
    assert stored is not None
    assert stored.status == "final"


# Any: parsed JSON of a final file, checked field by field below.
def _final_json(final: Path, name: str) -> dict[str, Any]:
    payload: dict[str, Any] = json.loads((final / name).read_text(encoding="utf-8"))
    return payload


def test_a_finalised_week_holds_its_signals_with_status_and_its_full_registry(
    config_dir: Path, tmp_path: Path
) -> None:
    runs = tmp_path / "runs"
    clock = _TickingClock()
    week_7 = _run(config_dir, runs, 7, clock)
    finalise_weekly(run_id=week_7.record.run_id, runs_dir=runs, clock=clock)
    week_8 = _run(config_dir, runs, 8, clock)
    final = finalise_weekly(run_id=week_8.record.run_id, runs_dir=runs, clock=clock).final_folder
    signals = _final_json(final, "signals.json")["signals"]
    assert [(entry["signal"]["signal_id"], entry["status"]) for entry in signals] == [
        (tracked.signal.signal_id, tracked.status.value) for tracked in week_8.history.signals
    ]
    assert ("SIG-007-001", "closed") in [
        (entry["signal"]["signal_id"], entry["status"]) for entry in signals
    ]
    assert [Signal.model_validate(entry["signal"]) for entry in signals] == [
        tracked.signal for tracked in week_8.history.signals
    ]
    facts = _final_json(final, "fact-registry.json")["facts"]
    assert [fact["fact_id"] for fact in facts] == [f.fact_id for f in week_8.computed.registry]
    assert [Fact.model_validate(fact) for fact in facts] == list(week_8.computed.registry)


def test_a_week_with_a_final_run_refuses_a_second_one_naming_the_first(
    config_dir: Path, tmp_path: Path
) -> None:
    runs = tmp_path / "runs"
    clock = _TickingClock()
    week_3 = _run(config_dir, runs, 3, clock)
    finalise_weekly(run_id=week_3.record.run_id, runs_dir=runs, clock=clock)
    first = _run(config_dir, runs, 4, clock)
    second = _run(config_dir, runs, 4, clock)
    finalise_weekly(run_id=first.record.run_id, runs_dir=runs, clock=clock)
    stored = SqliteState(runs).stored_run("PRG-ERP", first.record.run_id)
    assert stored is not None
    assert stored.status == "final"
    with pytest.raises(WeekAlreadyFinalError, match=first.record.run_id):
        finalise_weekly(run_id=second.record.run_id, runs_dir=runs, clock=clock)


@pytest.mark.parametrize("program_id", ["../x", "a/b", ""])
def test_finalise_with_an_invalid_program_id_is_an_unknown_program(
    tmp_path: Path, program_id: str
) -> None:
    with pytest.raises(UnknownProgramError, match="not a valid Program ID"):
        finalise_weekly(
            run_id="03-20261127T090507Z", program_id=program_id, runs_dir=tmp_path / "runs"
        )
    assert not (tmp_path / "runs").exists()


def test_week_4_after_final_week_3_labels_signals_and_shows_trends(
    config_dir: Path, tmp_path: Path
) -> None:
    runs = tmp_path / "runs"
    clock = _TickingClock()
    week_3 = _run(config_dir, runs, 3, clock)
    finalise_weekly(run_id=week_3.record.run_id, program_id="PRG-ERP", runs_dir=runs, clock=clock)
    week_4 = _run(config_dir, runs, 4, clock)
    assert week_4.history.previous is not None
    assert week_4.history.previous.run_id == week_3.record.run_id
    page = week_4.report_path.read_text(encoding="utf-8")
    status = _section(page, "signal_status")
    assert f"Compared with final week 3 (run {week_3.record.run_id})." in status
    assert '<td><strong>SIG-004-001</strong></td><td class="status-new">new</td>' in status
    trends = _section(page, "trends")
    assert f"Week 4 against final week 3 (run {week_3.record.run_id})." in trends
    assert '<tr><td>Margin vs Plan</td><td class="num">EUR -182,234.70</td>' in trends
    assert "Burn vs plan, WS-INT Integrations" in trends
    assert re.search(r'<td class="num">EUR [+-][0-9,.]+</td>', trends)


def test_week_8_after_final_week_7_shows_new_ongoing_and_closed_signals(
    config_dir: Path, tmp_path: Path
) -> None:
    runs = tmp_path / "runs"
    clock = _TickingClock()
    week_7 = _run(config_dir, runs, 7, clock)
    finalise_weekly(run_id=week_7.record.run_id, runs_dir=runs, clock=clock)
    week_8 = _run(config_dir, runs, 8, clock)
    statuses = {t.signal.signal_id: t.status.value for t in week_8.history.signals}
    assert statuses == {
        "SIG-007-001": "closed",  # WS-INT overspend no longer raised
        "SIG-007-002": "ongoing",  # DEP-01 / INT-819
        "SIG-007-003": "ongoing",
        "SIG-007-004": "ongoing",
        "SIG-007-005": "ongoing",  # TST-269
        "SIG-007-006": "ongoing",  # injection TR-01-3-U05
        "SIG-008-001": "new",  # CD-018
        "SIG-008-002": "new",  # TST-302
        "SIG-008-003": "new",  # injection TR-08-4-U06
    }
    page = week_8.report_path.read_text(encoding="utf-8")
    contingency = _section(page, "contingency")
    assert "SIG-008-001" in contingency
    raid = _section(page, "raid")
    assert "SIG-007-002" in raid
    ids = re.findall(r'id="([^"]+)"', page)
    assert len(ids) == len(set(ids))


def test_finalise_without_a_program_finds_none_or_several(config_dir: Path, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    with pytest.raises(UnknownRunError, match="09-20261127T090507Z"):
        finalise_weekly(run_id="09-20261127T090507Z", runs_dir=runs)
    started = _run(config_dir, runs, 3, _TickingClock())
    other = started.record.model_copy(update={"program_id": "PRG-TWO"})
    SqliteState(runs).record_run(other, started.history, ())
    with pytest.raises(StateError, match="PRG-ERP, PRG-TWO"):
        finalise_weekly(run_id=started.record.run_id, runs_dir=runs)


# --- guarded LLMPort for agent steps (Story 3.2) ---


def test_the_weekly_run_gets_a_guarded_llm_factory(
    config_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    passed: dict[str, Any] = {}

    async def fake_start(**kwargs: Any) -> StartedRun:
        passed.update(kwargs)
        raise UnknownProgramError("stop here")

    monkeypatch.setattr(bootstrap_weekly_run, "start_weekly_run", fake_start)
    with pytest.raises(UnknownProgramError):
        run_weekly(
            agent_steps=(),  # code-only: no model call
            program_id="PRG-ERP",
            week=3,
            config_dir=config_dir,
            runs_dir=tmp_path / "runs",
            env={},
            source_factory=_SourceFactorySpy(),
            clock=_FixedClock(),
            tracer_factory=_TracerSpy(),
        )
    factory = passed["llm_factory"]
    tracer = build_tracer("03-20261127T090507Z", env={})
    context = AgentRunContext(
        program_id="PRG-ERP",
        run_id="03-20261127T090507Z",
        run_folder=tmp_path / "runs" / "PRG-ERP" / "03-20261127T090507Z",
        tracer=tracer,
    )
    port = factory(context)
    assert isinstance(port, ClaudeSdkLLM)
    assert port.call_timeout_seconds == 900
    request = LLMRequest(
        role=AgentRole.RISK_ANALYST, system_prompt="s", user_prompt="u", output_schema=Fact
    )
    options = port.build_options(request)
    assert options.hooks is not None
    assert options.max_turns == 12


def test_a_trace_export_writes_the_runs_redacted_trace(config_dir: Path, tmp_path: Path) -> None:
    started = run_weekly(
        agent_steps=(),  # code-only: no model call
        program_id="PRG-ERP",
        week=3,
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=_SourceFactorySpy(),
        clock=_FixedClock(),
        trace_export=tmp_path / "traces",
    )

    path = trace_export_file(tmp_path / "traces", started.record.run_id)
    assert path == tmp_path / "traces" / "03-20261127T090507Z.trace.json"
    export = read_trace_file(path)
    assert (export.run_id, export.trace_id) == (started.record.run_id, None)
