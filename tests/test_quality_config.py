"""Quality tools are configured as the engineering guidelines require, and pass."""

from __future__ import annotations

import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest

RULE_SETS = {"E", "F", "W", "I", "N", "UP", "B", "SIM", "RUF", "D", "S", "PL"}
LINE_LENGTH = 100
OVERALL_COVERAGE = 85


# Any: parsed TOML is an untyped nested mapping.
def _pyproject(repo_root: Path) -> dict[str, Any]:
    with (repo_root / "pyproject.toml").open("rb") as file:
        return tomllib.load(file)


def test_python_312_is_required(repo_root: Path) -> None:
    assert _pyproject(repo_root)["project"]["requires-python"] == ">=3.12"
    assert (repo_root / ".python-version").read_text().strip() == "3.12"


def test_ruff_uses_guideline_rules(repo_root: Path) -> None:
    ruff = _pyproject(repo_root)["tool"]["ruff"]
    assert ruff["line-length"] == LINE_LENGTH
    assert set(ruff["lint"]["select"]) == RULE_SETS
    assert ruff["lint"]["pydocstyle"]["convention"] == "google"


def test_mypy_is_strict_with_pydantic_plugin(repo_root: Path) -> None:
    mypy = _pyproject(repo_root)["tool"]["mypy"]
    assert mypy["strict"] is True
    assert "pydantic.mypy" in mypy["plugins"]


def test_overall_coverage_threshold(repo_root: Path) -> None:
    coverage = _pyproject(repo_root)["tool"]["coverage"]
    assert coverage["report"]["fail_under"] == OVERALL_COVERAGE


def test_lockfile_is_present(repo_root: Path) -> None:
    assert (repo_root / "uv.lock").is_file()


@pytest.mark.parametrize(
    "command",
    [["ruff", "format", "--check"], ["ruff", "check"], ["mypy"]],
    ids=["ruff-format", "ruff-check", "mypy"],
)
def test_check_passes_on_repository(command: list[str], repo_root: Path, venv_bin: Path) -> None:
    result = subprocess.run(
        [str(venv_bin / command[0]), *command[1:]],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
