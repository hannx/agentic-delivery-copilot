"""``copilot demo``: the fake-model recording replays offline through the CLI (Story 7.1).

No key, no network, no model call: the committed fake-model fixture is replayed through the
in-process source.
"""

from __future__ import annotations

import functools
import re
import shutil
import time
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Final

import pytest
from demo_fake_run import in_process_source
from typer.testing import CliRunner

from delivery_copilot.bootstrap.demo import run_demo
from delivery_copilot.bootstrap.demo_replay import CALLS_FOLDER, MANIFEST_FILE
from delivery_copilot.bootstrap.demo_steps import BANNER_CLASS, INDEX_PAGE, scan_for_leaks
from delivery_copilot.cli.main import create_app
from delivery_copilot.domain.demo import DemoError, DemoManifest, RecordingOrigin

REPO_ROOT: Final = Path(__file__).resolve().parents[3]
FAKE_RECORDING: Final = REPO_ROOT / "tests" / "fixtures" / "demo_fake_recording"
MAX_SECONDS: Final = 180
"""The demo must finish in under 3 minutes (FR-67)."""
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def _plain(text: str) -> str:
    return _ANSI_ESCAPE.sub("", text)


def _ignore_logging(env: Mapping[str, str] | None = None) -> None:
    del env


def _invoke(demo: object, *args: str) -> tuple[int, str, str]:
    app = create_app(
        demo=demo,  # type: ignore[arg-type]  # a spy or a partial of the real root
        env={},
        configure=_ignore_logging,
    )
    result = CliRunner().invoke(app, ["demo", *args])
    # Typer forces coloured output on CI (GITHUB_ACTIONS); compare plain text only.
    return result.exit_code, _plain(result.stdout), _plain(result.stderr)


REAL_ROOT: Final = functools.partial(run_demo, source_factory=in_process_source)
"""The real composition root, reading the synthetic data in this process."""


class _Spy:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> None:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error


def test_every_option_reaches_the_composition_root(tmp_path: Path) -> None:
    spy = _Spy()
    code, _, _ = _invoke(
        spy,
        "--record",
        "--edit",
        "Shorten the title",
        "--edit",
        "Name the owner",
        "--yes",
        "--out",
        str(tmp_path / "out"),
        "--recording",
        str(tmp_path / "rec"),
    )
    assert code == 0
    [call] = spy.calls
    assert call["record"] is True
    assert call["live"] is False
    assert call["edits"] == ("Shorten the title", "Name the owner")
    assert call["assume_yes"] is True
    assert call["out"] == tmp_path / "out"
    assert call["recording"] == tmp_path / "rec"
    assert call["allow_fake_model"] is False
    assert call["week"] is None
    assert call["env"] == {}


def test_live_and_week_reach_the_composition_root() -> None:
    spy = _Spy()
    code, _, _ = _invoke(spy, "--live", "--week", "5")
    assert code == 0
    assert (spy.calls[0]["live"], spy.calls[0]["week"]) == (True, 5)


def test_a_known_failure_is_one_error_line_and_exit_1() -> None:
    code, out, err = _invoke(_Spy(DemoError("give --record or --live, not both")), "--live")
    assert code == 1
    assert out == ""
    assert err == "Error: give --record or --live, not both\n"


# --- end to end, through the real composition root (AC 1, 2) ---


def test_the_fake_recording_replays_offline_labelled_in_under_3_minutes(tmp_path: Path) -> None:
    out = tmp_path / "out"
    started = time.monotonic()
    code, stdout, stderr = _invoke(
        REAL_ROOT,
        "--recording",
        str(FAKE_RECORDING),
        "--allow-fake-model",
        "--out",
        str(out),
    )
    elapsed = time.monotonic() - started
    assert code == 0, stderr
    assert elapsed < MAX_SECONDS
    lines = stdout.splitlines()
    assert lines
    assert all(line.startswith("[FAKE MODEL] ") for line in lines), lines
    manifest = DemoManifest.model_validate_json((FAKE_RECORDING / MANIFEST_FILE).read_text())
    assert f"Replayed {len(manifest.steps)} steps" in lines[-1]
    assert BANNER_CLASS in (out / INDEX_PAGE).read_text()


def test_a_drifted_recording_stops_with_exit_1_naming_step_role_and_key(
    tmp_path: Path,
) -> None:
    drifted = tmp_path / "drifted"
    shutil.copytree(FAKE_RECORDING, drifted)
    removed = sorted((drifted / CALLS_FOLDER / "followup_orchestrator").glob("*.json"))[0]
    removed.unlink()
    code, _, stderr = _invoke(
        REAL_ROOT,
        "--recording",
        str(drifted),
        "--allow-fake-model",
        "--out",
        str(tmp_path / "out"),
    )
    assert code == 1
    assert "step 5 (Follow-up on run 05-" in stderr
    assert "followup_orchestrator" in stderr
    assert removed.stem in stderr
    assert "uv run copilot demo --record" in stderr


def test_nothing_recorded_yet_exits_1_with_how_to_record(tmp_path: Path) -> None:
    code, _, stderr = _invoke(
        REAL_ROOT, "--recording", str(tmp_path / "none"), "--out", str(tmp_path / "out")
    )
    assert code == 1
    assert "nothing recorded yet" in stderr
    assert "docs/demo.md" in stderr
    assert not (tmp_path / "out").exists()


def test_the_fake_recording_is_refused_without_the_flag(tmp_path: Path) -> None:
    code, _, stderr = _invoke(
        REAL_ROOT, "--recording", str(FAKE_RECORDING), "--out", str(tmp_path / "out")
    )
    assert code == 1
    assert "fake-model recording" in stderr
    assert not (tmp_path / "out").exists()


def test_record_without_the_key_exits_1_and_calls_nothing(tmp_path: Path) -> None:
    code, _, stderr = _invoke(REAL_ROOT, "--record", "--recording", str(tmp_path / "rec"))
    assert code == 1
    assert "ANTHROPIC_API_KEY" in stderr
    assert not (tmp_path / "rec").exists()


# --- the committed fixture ---


def test_the_fake_fixture_is_labelled_fake_and_passes_the_leak_scan() -> None:
    manifest = DemoManifest.model_validate_json((FAKE_RECORDING / MANIFEST_FILE).read_text())
    assert manifest.origin is RecordingOrigin.FAKE_MODEL
    assert scan_for_leaks(FAKE_RECORDING, secrets=()) == ()


@pytest.mark.parametrize("path", sorted(p for p in FAKE_RECORDING.rglob("*") if p.is_file()))
def test_no_fixture_file_names_a_local_folder(path: Path) -> None:
    data = path.read_bytes()
    assert str(REPO_ROOT).encode() not in data
    assert str(Path.home()).encode() not in data
