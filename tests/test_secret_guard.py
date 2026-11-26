"""During pytest no test can read a real secret, and no subprocess inherits one (AD-11)."""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

KEY_NAME = "ANTHROPIC_API_KEY"


def _secret_names(repo_root: Path) -> set[str]:
    names = set()
    for line in (repo_root / ".env.example").read_text().splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            names.add(stripped.partition("=")[0].strip())
    return names


def test_subscript_read_fails() -> None:
    with pytest.raises(pytest.fail.Exception, match=KEY_NAME):
        os.environ[KEY_NAME]  # the read itself is under test


def test_get_read_fails() -> None:
    with pytest.raises(pytest.fail.Exception, match=KEY_NAME):
        os.environ.get(KEY_NAME)


def test_getenv_read_fails() -> None:
    with pytest.raises(pytest.fail.Exception, match=KEY_NAME):
        os.getenv(KEY_NAME)


def test_every_env_example_name_is_guarded(repo_root: Path) -> None:
    for name in _secret_names(repo_root):
        with pytest.raises(pytest.fail.Exception, match=name):
            os.environ.get(name)


def test_other_variables_still_work(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DELIVERY_COPILOT_TEST_VAR", "1")
    assert os.environ["DELIVERY_COPILOT_TEST_VAR"] == "1"
    assert os.getenv("DELIVERY_COPILOT_TEST_VAR") == "1"
    assert "PATH" in os.environ


def test_secrets_are_not_in_the_environment(repo_root: Path) -> None:
    names = _secret_names(repo_root)
    assert names.isdisjoint(os.environ)
    assert names.isdisjoint(dict(os.environ))


def test_subprocess_inherits_no_secret(repo_root: Path) -> None:
    names = sorted(_secret_names(repo_root))
    script = "import os, sys; print(sorted(n for n in sys.argv[1:] if n in os.environ))"
    result = subprocess.run(
        [sys.executable, "-c", script, *names], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == "[]"


def test_guard_strips_a_secret_set_before_pytest_starts(repo_root: Path) -> None:
    env = dict(os.environ)
    env[KEY_NAME] = "dummy-value-not-a-real-key"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-o",
            "addopts=--import-mode=importlib",
            "-p",
            "no:cacheprovider",
            "-q",
            f"{Path(__file__)}::test_secrets_are_not_in_the_environment",
            f"{Path(__file__)}::test_subprocess_inherits_no_secret",
        ],
        cwd=repo_root,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "2 passed" in result.stdout
