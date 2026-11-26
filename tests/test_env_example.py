"""Secrets are listed by name only, and the real .env never reaches git (NFR-6, AD-11)."""

from __future__ import annotations

import subprocess
from pathlib import Path

EXPECTED_SECRETS = {
    "ANTHROPIC_API_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "LANGFUSE_HOST",
    "MISTRAL_API_KEY",
    "SLACK_BOT_TOKEN",
    "SLACK_APP_TOKEN",
}


def _entries(path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for line in path.read_text().splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        name, _, value = stripped.partition("=")
        entries[name.strip()] = value.strip()
    return entries


def test_env_example_lists_every_secret_without_values(repo_root: Path) -> None:
    entries = _entries(repo_root / ".env.example")
    assert set(entries) == EXPECTED_SECRETS
    assert {name: value for name, value in entries.items() if value} == {}


def _is_ignored(repo_root: Path, name: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "--quiet", "--no-index", name],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    # 0 = ignored, 1 = not ignored; anything else is a git error, not an answer.
    assert result.returncode in {0, 1}, result.stderr
    return result.returncode == 0


def test_env_is_git_ignored(repo_root: Path) -> None:
    assert _is_ignored(repo_root, ".env")


def test_env_example_is_not_git_ignored(repo_root: Path) -> None:
    assert not _is_ignored(repo_root, ".env.example")


def test_other_env_file_names_are_git_ignored(repo_root: Path) -> None:
    assert _is_ignored(repo_root, ".envrc")
    assert _is_ignored(repo_root, "prod.env")
