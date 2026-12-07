"""The demo replays UJ-1 offline from a recording, and records one (FR-67, AD-14, Story 7.1).

Every recording here is made with the fake model of ``scripts/record_fake_demo.py`` through
the in-process source: no key, no network, no model call.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
from collections.abc import Callable, Mapping
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import SdkMcpTool
from demo_fake_run import in_process_source
from record_fake_demo import FakeDemoModel

from delivery_contracts.answer_key import RagStatus
from delivery_contracts.pack_editor import PackEditOutput, TextChange
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_copilot.agents.toolbox import PRODUCT_TOOLS
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.bootstrap.demo import (
    DEFAULT_LIVE_OUT,
    DEFAULT_LIVE_WEEK,
    DEFAULT_OUT,
    live_demo,
    run_demo,
)
from delivery_copilot.bootstrap.demo_gate import DemoDeclinedError, DemoKeyMissingError
from delivery_copilot.bootstrap.demo_record import (
    PACK_REASONS,
    REVIEW_REASONS,
    SCRIPTED_EDITS,
    LeakFoundError,
    NotARecordingError,
    PackNotReadyForRecordingError,
    RecordingFailedError,
    override_step,
    record_demo,
)
from delivery_copilot.bootstrap.demo_replay import (
    CALLS_FOLDER,
    MANIFEST_FILE,
    SNAPSHOT_FOLDER,
    FakeRecordingRefusedError,
    NothingRecordedError,
    OutFolderNotDemoError,
    ReplayStoppedError,
    replay_demo,
)
from delivery_copilot.bootstrap.demo_steps import BANNER_CLASS, INDEX_PAGE, scan_for_leaks
from delivery_copilot.bootstrap.weekly_run import DEFAULT_CONFIG_DIR
from delivery_copilot.domain.demo import (
    DemoError,
    DemoManifest,
    EditStep,
    FinaliseStep,
    FollowupStep,
    LeakKind,
    OverrideStep,
    RecordingOrigin,
    WeeklyRunStep,
    step_time,
)
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import OverrideDirection, ReviewItem
from delivery_copilot.ports.llm import LLMError, LLMPort

MAC_HOME = "/".join(("", "Users", "someone"))
"""A macOS home folder, spelt so that no committed file holds the path itself."""
KEY_ENV: Mapping[str, str] = {"ANTHROPIC_API_KEY": "placeholder-value-for-tests"}
"""A stand-in key: tests that pass it never reach a model."""


class Lines(list[str]):
    """Collects what the demo prints."""

    def __call__(self, line: str) -> None:
        """Keep ``line``."""
        self.append(line)


def _record(
    recording: Path,
    cache: Path,
    model: Callable[[AgentRunContext, Any], LLMPort] | None = None,
    lines: Lines | None = None,
) -> DemoManifest:
    return record_demo(
        recording=recording,
        cache=cache,
        env={},
        config_dir=DEFAULT_CONFIG_DIR,
        source_factory=in_process_source,
        inner=model or FakeDemoModel(),
        echo=lines if lines is not None else Lines(),
        confirm=lambda _prompt: True,
    )


@pytest.fixture(scope="module")
def recording(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("demo")
    path = root / "demo-recorded"
    _record(path, root / "cache")
    return path


def _replay(recording: Path, out: Path, lines: Lines | None = None, *, allow: bool = True) -> Any:
    return replay_demo(
        recording=recording,
        out=out,
        allow_fake_model=allow,
        config_dir=DEFAULT_CONFIG_DIR,
        source_factory=in_process_source,
        echo=lines if lines is not None else Lines(),
    )


# --- recording with a fake inner model (AC 3) ---


def test_a_recording_holds_manifest_call_records_and_snapshot(recording: Path) -> None:
    manifest = DemoManifest.model_validate_json((recording / MANIFEST_FILE).read_text())
    assert manifest.origin is RecordingOrigin.FAKE_MODEL
    assert manifest.snapshot_weeks == (1, 2, 3)
    assert [type(step) for step in manifest.steps] == [
        WeeklyRunStep,
        OverrideStep,
        FinaliseStep,
        WeeklyRunStep,
        FollowupStep,
        OverrideStep,
        EditStep,
        EditStep,
        FinaliseStep,
    ]
    assert [step.request for step in manifest.steps if isinstance(step, EditStep)] == list(
        SCRIPTED_EDITS
    )
    roles = {path.parent.name for path in (recording / CALLS_FOLDER).glob("*/*.json")}
    assert {"risk_analyst", "pack_writer", "followup_orchestrator", "conversational_editor"} <= (
        roles
    )
    assert (recording / SNAPSHOT_FOLDER / "PRG-ERP").is_dir()


def test_the_recording_keeps_the_ranking_tool_call_of_the_followup(recording: Path) -> None:
    [record] = (recording / CALLS_FOLDER / "followup_orchestrator").glob("*.json")
    calls = json.loads(record.read_text())["tool_calls"]
    assert [call["name"] for call in calls] == ["rank_skus_by_blocked_uat_scenarios"]


def test_the_override_is_chosen_from_the_runs_review_items(recording: Path) -> None:
    manifest = DemoManifest.model_validate_json((recording / MANIFEST_FILE).read_text())
    overrides = [step for step in manifest.steps if isinstance(step, OverrideStep)]
    assert [(o.target_id, o.status.value) for o in overrides] == [
        ("WS-FIN", "Amber"),
        ("WS-FIN", "Amber"),
    ]


def test_a_recording_passes_the_leak_scan(recording: Path) -> None:
    assert scan_for_leaks(recording, secrets=()) == ()


def test_the_snapshot_holds_its_whole_state_and_no_sqlite_side_files(recording: Path) -> None:
    snapshot = recording / SNAPSHOT_FOLDER
    side = [p.name for p in snapshot.rglob("*") if p.name.endswith(("-wal", "-shm"))]
    assert side == []
    state = snapshot / "PRG-ERP" / "state.sqlite3"
    uri = f"{state.resolve().as_uri()}?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        [(runs,)] = connection.execute("SELECT count(*) FROM runs").fetchall()
    assert runs == 3


def test_the_scan_changes_no_file_of_a_wal_database(tmp_path: Path) -> None:
    database = tmp_path / "state.sqlite3"
    writer = sqlite3.connect(database)
    writer.execute("PRAGMA journal_mode = WAL")
    with writer:
        writer.execute("CREATE TABLE t (v TEXT)")
        writer.execute("INSERT INTO t VALUES ('x')")
    before = {p.name: p.read_bytes() for p in tmp_path.iterdir()}
    try:
        assert scan_for_leaks(tmp_path, secrets=()) == ()
        assert {p.name: p.read_bytes() for p in tmp_path.iterdir()} == before
    finally:
        writer.close()


def test_the_scan_names_a_leaking_file_and_its_kinds(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "x.json").write_text(f'{{"p": "{MAC_HOME}/x", "m": "a@example.com"}}')
    (tmp_path / "clean.txt").write_text("nothing here")
    assert scan_for_leaks(tmp_path, secrets=()) == (
        (Path("a/x.json"), (LeakKind.HOME_PATH, LeakKind.EMAIL)),
    )


def test_the_scan_reads_file_and_folder_names(tmp_path: Path) -> None:
    (tmp_path / "someone@example.com").mkdir()
    (tmp_path / "someone@example.com" / "clean.txt").write_text("nothing here")
    assert scan_for_leaks(tmp_path, secrets=()) == (
        (Path("someone@example.com/clean.txt"), (LeakKind.EMAIL,)),
    )


def test_the_scan_reads_inside_zipped_files(tmp_path: Path) -> None:
    import zipfile  # noqa: PLC0415  # only this test writes a zip

    with zipfile.ZipFile(tmp_path / "deck.pptx", "w") as deck:
        deck.writestr("ppt/slides/slide1.xml", "<a>placeholder-value-for-tests</a>")
    assert scan_for_leaks(tmp_path, secrets=KEY_ENV.values()) == (
        (Path("deck.pptx"), (LeakKind.SECRET,)),
    )


def test_the_scan_reads_a_sqlite_state_value_by_value(tmp_path: Path) -> None:
    with closing(sqlite3.connect(tmp_path / "state.sqlite3")) as connection, connection:
        connection.execute("CREATE TABLE facts (run_id TEXT, fact_id TEXT, owner TEXT)")
        connection.execute(
            "INSERT INTO facts VALUES (?, ?, ?)", ("01-20260309T090000Z", "cpi.ws_int", None)
        )
    assert scan_for_leaks(tmp_path, secrets=()) == ()
    with closing(sqlite3.connect(tmp_path / "state.sqlite3")) as connection, connection:
        connection.execute("INSERT INTO facts VALUES ('x', 'y', 'someone@example.com')")
    assert scan_for_leaks(tmp_path, secrets=()) == ((Path("state.sqlite3"), (LeakKind.EMAIL,)),)


# --- replay (AC 1, 2) ---


def test_replay_runs_every_step_and_labels_every_output(recording: Path, tmp_path: Path) -> None:
    lines = Lines()
    out = tmp_path / "out"
    replayed = _replay(recording, out, lines)
    manifest = DemoManifest.model_validate_json((recording / MANIFEST_FILE).read_text())
    assert replayed.steps == len(manifest.steps)
    assert lines
    assert all("FAKE MODEL" in line for line in lines)
    assert any("finalised" in line for line in lines)
    pages = list((out / "runs").rglob("*.html"))
    assert pages
    for page in [*pages, out / INDEX_PAGE]:
        assert BANNER_CLASS in page.read_text(), page


def test_the_index_page_says_where_each_output_landed(recording: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _replay(recording, out)
    index = (out / INDEX_PAGE).read_text()
    manifest = DemoManifest.model_validate_json((recording / MANIFEST_FILE).read_text())
    for step in manifest.steps:
        if isinstance(step, WeeklyRunStep):
            assert f"runs/PRG-ERP/{step.run_id}/review/run-report.html" in index
    assert "FAKE MODEL" in index


def test_replay_twice_into_the_same_out_folder_replaces_it(recording: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    _replay(recording, out)
    _replay(recording, out)
    assert (out / INDEX_PAGE).is_file()


def test_replay_refuses_an_out_folder_that_is_not_a_demo_output(
    recording: Path, tmp_path: Path
) -> None:
    (tmp_path / "keep.txt").write_text("mine")
    with pytest.raises(OutFolderNotDemoError, match="--out"):
        _replay(recording, tmp_path)
    assert [path.name for path in tmp_path.iterdir()] == ["keep.txt"]


def test_nothing_recorded_yet_says_how_to_record_and_writes_nothing(tmp_path: Path) -> None:
    out = tmp_path / "out"
    with pytest.raises(NothingRecordedError, match=r"docs/demo\.md") as caught:
        _replay(tmp_path / "none", out)
    assert "copilot demo --record" in str(caught.value)
    assert not out.exists()


def test_a_fake_model_recording_is_refused_without_the_flag(
    recording: Path, tmp_path: Path
) -> None:
    out = tmp_path / "out"
    with pytest.raises(FakeRecordingRefusedError, match="--allow-fake-model"):
        _replay(recording, out, allow=False)
    assert not out.exists()


def test_a_missing_call_stops_the_replay_naming_step_role_and_key(
    recording: Path, tmp_path: Path
) -> None:
    drifted = tmp_path / "drifted"
    shutil.copytree(recording, drifted)
    removed = sorted((drifted / CALLS_FOLDER / "conversational_editor").glob("*.json"))[0]
    removed.unlink()
    with pytest.raises(ReplayStoppedError) as caught:
        _replay(drifted, tmp_path / "out")
    message = str(caught.value)
    assert "pack edit on run 05-" in message
    assert "conversational_editor" in message
    assert removed.stem in message
    assert "copilot demo --record" in message


# --- recording: refusals and failures ---


def test_record_without_the_key_says_so_and_calls_nothing(tmp_path: Path) -> None:
    with pytest.raises(DemoKeyMissingError, match="ANTHROPIC_API_KEY"):
        record_demo(
            recording=tmp_path / "rec",
            cache=tmp_path / "cache",
            env={},
            config_dir=DEFAULT_CONFIG_DIR,
            source_factory=in_process_source,
            echo=Lines(),
            confirm=lambda _prompt: True,
        )
    assert list(tmp_path.iterdir()) == []


def test_record_states_the_worst_case_cost_and_stops_when_declined(tmp_path: Path) -> None:
    prompts: list[str] = []

    def decline(prompt: str) -> bool:
        prompts.append(prompt)
        return False

    lines = Lines()
    with pytest.raises(DemoDeclinedError, match="nothing was spent"):
        record_demo(
            recording=tmp_path / "rec",
            cache=tmp_path / "cache",
            edits=(*SCRIPTED_EDITS, "Shorten the first decision title"),
            env=KEY_ENV,
            config_dir=DEFAULT_CONFIG_DIR,
            source_factory=in_process_source,
            echo=lines,
            confirm=decline,
        )
    # 2 Weekly Runs + 1 Follow-up + 3 edits, each capped at USD 5.
    assert any("USD 30" in line for line in lines), lines
    assert all(line.startswith("[recording] ") for line in lines), lines
    assert prompts
    assert "placeholder-value-for-tests" not in "\n".join([*lines, *prompts])
    assert list(tmp_path.iterdir()) == []


def test_record_with_yes_does_not_ask(tmp_path: Path) -> None:
    def never(prompt: str) -> bool:
        raise AssertionError(prompt)

    with pytest.raises(DemoKeyMissingError):
        record_demo(
            recording=tmp_path / "rec",
            cache=tmp_path / "cache",
            env={},
            assume_yes=True,
            config_dir=DEFAULT_CONFIG_DIR,
            source_factory=in_process_source,
            echo=Lines(),
            confirm=never,
        )


def _unchanged(recording: Path) -> Path:
    recording.mkdir(parents=True)
    (recording / MANIFEST_FILE).write_text("earlier recording")
    return recording


def test_a_pack_not_ready_lists_failures_keeps_paid_calls_and_the_recording(
    tmp_path: Path,
) -> None:
    titles = ("One decision keeps the rehearsal date", "The rehearsal date needs one decision")
    useless = {
        request: PackEditOutput(
            summary="Title changed",
            changes=(TextChange(location="decisions_title", new_text=title),),
        )
        for request, title in zip(SCRIPTED_EDITS, titles, strict=True)
    }
    model = FakeDemoModel(edits=useless)
    recording = _unchanged(tmp_path / "rec")
    with pytest.raises(PackNotReadyForRecordingError) as caught:
        _record(recording, tmp_path / "cache", model)
    message = str(caught.value)
    assert "owner" in message
    assert '--edit "' in message
    assert "cache" in message
    assert list((tmp_path / "cache" / CALLS_FOLDER).glob("pack_writer/*.json"))
    assert (recording / MANIFEST_FILE).read_text() == "earlier recording"


def test_a_leak_in_a_recorded_answer_stops_naming_file_and_kind(tmp_path: Path) -> None:
    leaking = ScopeAnalystOutput.model_validate(
        {
            "cr_candidates": [
                {
                    "source_type": "Transcript phrase",
                    "description": {
                        "text": f"See {MAC_HOME}/notes for the approval step",
                        "basis": "fact",
                        "citations": [
                            {
                                "kind": "utterance",
                                "utterance_id": "TR-05-1-U08",
                                "speaker_id": "P-009",
                            }
                        ],
                    },
                }
            ]
        }
    )
    recording = _unchanged(tmp_path / "rec")
    with pytest.raises(LeakFoundError) as caught:
        _record(recording, tmp_path / "cache", FakeDemoModel(scope=leaking))
    message = str(caught.value)
    assert "scope_analyst" in message
    assert "home-folder path" in message
    assert (recording / MANIFEST_FILE).read_text() == "earlier recording"


class _Failing:
    """A model whose every call fails: a re-recording must not reach it."""

    async def call(self, request: Any) -> Any:
        raise LLMError("no model call may be made")


def test_a_re_recording_reuses_the_committed_calls(recording: Path, tmp_path: Path) -> None:
    again = tmp_path / "again"
    shutil.copytree(recording, again)

    def failing(context: AgentRunContext, tools: Any) -> LLMPort:
        return _Failing()

    manifest = _record(again, tmp_path / "cache", failing)
    assert manifest == DemoManifest.model_validate_json((recording / MANIFEST_FILE).read_text())


def test_a_recording_that_does_not_replay_is_not_kept(tmp_path: Path) -> None:
    class Unrecorded:
        """Answers like the fake model but records no tool call, so replay loses facts."""

        def __init__(self) -> None:
            self.model = FakeDemoModel()

        def __call__(self, context: AgentRunContext, tools: Any) -> LLMPort:
            plain: list[SdkMcpTool[Any]] = list(PRODUCT_TOOLS)
            return self.model(context, plain)

    recording = _unchanged(tmp_path / "rec")
    with pytest.raises(RecordingFailedError, match="does not replay"):
        _record(recording, tmp_path / "cache", Unrecorded())
    assert (recording / MANIFEST_FILE).read_text() == "earlier recording"


# --- live ---


def test_live_needs_the_key(tmp_path: Path) -> None:
    with pytest.raises(DemoKeyMissingError):
        live_demo(
            week=5,
            out=tmp_path / "out",
            env={},
            config_dir=DEFAULT_CONFIG_DIR,
            source_factory=in_process_source,
            echo=Lines(),
            confirm=lambda _prompt: True,
        )
    assert not (tmp_path / "out").exists()


def test_live_builds_earlier_weeks_code_only_then_runs_the_week(tmp_path: Path) -> None:
    lines = Lines()
    model = FakeDemoModel()
    started = live_demo(
        week=2,
        out=tmp_path / "out",
        env=KEY_ENV,
        config_dir=DEFAULT_CONFIG_DIR,
        source_factory=in_process_source,
        echo=lines,
        confirm=lambda _prompt: True,
        llm_factory=lambda context: model(context, PRODUCT_TOOLS),
    )
    assert started.record.week == 2
    assert started.history.previous is not None
    assert started.history.previous.week == 1
    assert any("USD 5" in line for line in lines)
    assert all(line.startswith("[live] ") for line in lines), lines
    assert any("Run Report" in line for line in lines)


def test_live_declined_writes_nothing(tmp_path: Path) -> None:
    with pytest.raises(DemoDeclinedError):
        live_demo(
            week=5,
            out=tmp_path / "out",
            env=KEY_ENV,
            config_dir=DEFAULT_CONFIG_DIR,
            source_factory=in_process_source,
            echo=Lines(),
            confirm=lambda _prompt: False,
        )
    assert not (tmp_path / "out").exists()


# --- the command's dispatch ---


@pytest.mark.parametrize(
    ("options", "message"),
    [
        ({"record": True, "live": True}, "not both"),
        ({"week": 5}, "--week goes with --live"),
        ({"edits": ("x",)}, "--edit goes with --record"),
        ({"record": True, "allow_fake_model": True}, "--allow-fake-model goes with a replay"),
        ({"live": True, "allow_fake_model": True}, "--allow-fake-model goes with a replay"),
        ({"live": True, "recording": Path("rec")}, "--recording does not go with --live"),
        ({"record": True, "out": Path("out")}, "--out does not go with --record"),
    ],
)
def test_options_that_do_not_fit_together_are_refused(
    options: dict[str, Any], message: str
) -> None:
    with pytest.raises(DemoError, match=message):
        run_demo(echo=Lines(), confirm=lambda _prompt: True, **options)


def test_the_default_replays_and_says_how_long_it_took(recording: Path, tmp_path: Path) -> None:
    lines = Lines()
    ticks = iter([10.0, 12.5])
    run_demo(
        recording=recording,
        out=tmp_path / "out",
        allow_fake_model=True,
        echo=lines,
        confirm=lambda _prompt: True,
        source_factory=in_process_source,
        clock=lambda: next(ticks),
    )
    assert lines[-1] == "[FAKE MODEL] Replayed 9 steps in 2.5 s; no model called."


def test_record_adds_the_owners_edits_to_the_scripted_ones(tmp_path: Path) -> None:
    lines = Lines()
    with pytest.raises(DemoDeclinedError):
        run_demo(
            record=True,
            edits=("Shorten the first decision title",),
            env=KEY_ENV,
            echo=lines,
            confirm=lambda _prompt: False,
        )
    assert any("3 edit(s)" in line for line in lines)


@pytest.mark.parametrize(("week", "expected"), [(3, 3), (None, DEFAULT_LIVE_WEEK)])
def test_live_runs_the_asked_week_in_its_own_out_folder(
    week: int | None, expected: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[dict[str, Any]] = []
    monkeypatch.setattr(
        "delivery_copilot.bootstrap.demo.live_demo", lambda **kwargs: seen.append(kwargs)
    )
    run_demo(live=True, week=week, env={}, echo=Lines(), confirm=bool)
    [call] = seen
    assert call["week"] == expected
    assert call["out"] == DEFAULT_LIVE_OUT != DEFAULT_OUT


# --- the Override's reason fits its direction ---


def _rag_item(target: str, original: str, rank: int) -> ReviewItem:
    return ReviewItem(
        kind=OverrideKind.RAG_STATUS,
        target_id=target,
        label=target,
        original=original,
        rag_rank=rank,
    )


def test_a_hardening_override_gets_the_hardening_reason() -> None:
    step = override_step(
        (_rag_item("WS-FIN", "Green", 0),),
        run_id="04-x",
        at=step_time(4, 1),
        reasons=REVIEW_REASONS,
    )
    assert (step.target_id, step.status) == ("WS-FIN", RagStatus.AMBER)
    assert step.reason == REVIEW_REASONS[OverrideDirection.HARDENING]


def test_a_red_status_is_softened_with_the_softening_reason() -> None:
    step = override_step(
        (_rag_item("WS-FIN", "Red", 2),), run_id="04-x", at=step_time(4, 1), reasons=PACK_REASONS
    )
    assert (step.target_id, step.status) == ("WS-FIN", RagStatus.AMBER)
    assert step.reason == PACK_REASONS[OverrideDirection.SOFTENING]
    assert "harder" not in step.reason


# --- the recorded location is replaced safely ---


def test_record_refuses_a_target_folder_that_is_not_a_recording(tmp_path: Path) -> None:
    target = tmp_path / "mine"
    target.mkdir()
    (target / "notes.txt").write_text("keep me")
    model = FakeDemoModel()
    calls: list[AgentRunContext] = []

    def spy(context: AgentRunContext, tools: Any) -> LLMPort:
        calls.append(context)
        return model(context, tools)

    with pytest.raises(NotARecordingError, match=r"manifest\.json"):
        _record(target, tmp_path / "cache", spy)
    assert [path.name for path in target.iterdir()] == ["notes.txt"]
    assert calls == []


def test_a_failed_move_puts_the_earlier_recording_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    recording = _unchanged(tmp_path / "rec")

    def broken_move(source: object, target: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr("delivery_copilot.bootstrap.demo_record.shutil.move", broken_move)
    with pytest.raises(RecordingFailedError, match="unchanged"):
        _record(recording, tmp_path / "cache")
    assert (recording / MANIFEST_FILE).read_text() == "earlier recording"
    assert sorted(path.name for path in tmp_path.iterdir()) == ["cache", "rec"]


def test_a_new_recording_replaces_the_old_one_and_leaves_no_copy(tmp_path: Path) -> None:
    recording = _unchanged(tmp_path / "rec")
    (recording / "stale.json").write_text("{}")
    _record(recording, tmp_path / "cache")
    assert not (recording / "stale.json").exists()
    assert DemoManifest.model_validate_json((recording / MANIFEST_FILE).read_text()).steps
    assert sorted(path.name for path in tmp_path.iterdir()) == ["cache", "rec"]


# --- the real-model branch, with every call reused ---

FAKE_FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "demo_fake_recording"


def test_the_real_model_branch_records_through_the_guarded_port_reusing_every_call(
    tmp_path: Path,
) -> None:
    # Every call is in the copied recording, so the guarded SDK port is built but never
    # called (the model-call guard would fail the test). The stand-in key is not a key.
    recording = tmp_path / "rec"
    shutil.copytree(FAKE_FIXTURE, recording)
    cache = tmp_path / "cache"
    lines = Lines()
    manifest = record_demo(
        recording=recording,
        cache=cache,
        assume_yes=True,
        env=KEY_ENV,
        config_dir=DEFAULT_CONFIG_DIR,
        source_factory=in_process_source,
        echo=lines,
        confirm=lambda _prompt: False,
    )
    fixture = DemoManifest.model_validate_json((FAKE_FIXTURE / MANIFEST_FILE).read_text())
    assert manifest.steps == fixture.steps
    assert manifest.origin is RecordingOrigin.REAL_MODEL
    recorded = sorted(p.relative_to(recording) for p in (recording / CALLS_FOLDER).rglob("*.json"))
    expected = sorted(
        p.relative_to(FAKE_FIXTURE) for p in (FAKE_FIXTURE / CALLS_FOLDER).rglob("*.json")
    )
    assert recorded == expected
    assert list(cache.iterdir()) == []
    assert any(line.startswith("[recording] Worst-case cost") for line in lines)
