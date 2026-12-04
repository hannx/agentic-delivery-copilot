"""Every command in the owner's guide exists and takes the options it is shown with."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

import typer.main
from typer.testing import CliRunner

from delivery_copilot.cli.main import app as copilot
from evals.judge.cli import app as judge
from evals.judge.rubrics import RubricStatus

APPS = {"copilot": copilot, "copilot-judge": judge}
FILE = re.compile(r"\bevals/rubrics/\w+\.md")


def test_the_guides_commands_and_files_exist(repo_root: Path) -> None:
    guide = (repo_root / "docs/judge-calibration-guide.md").read_text(encoding="utf-8")
    commands = re.findall(r"^uv run (copilot\S*) (.+)$", guide, flags=re.MULTILINE)

    assert {f"{name} {shlex.split(rest)[0]}" for name, rest in commands} == {
        "copilot eval",
        "copilot eval-report",
        "copilot-judge collect",
        "copilot-judge label",
        "copilot-judge verifier",
        "copilot-judge calibrate",
        "copilot-judge score",
    }
    for name, rest in commands:
        command, *options = shlex.split(rest)
        result = CliRunner().invoke(APPS[name], [command, *options, "--help"])
        assert result.exit_code == 0, result.output
        known = typer.main.get_command(APPS[name]).commands[command]  # type: ignore[attr-defined]  # a typer group
        flags = {flag for parameter in known.params for flag in parameter.opts}
        assert {option for option in options if option.startswith("--")} <= flags
    files = FILE.findall(guide)
    assert len(files) == 4
    assert all((repo_root / file).exists() for file in files)
    assert all(f"`Status: {status.value}`" in guide for status in RubricStatus)
