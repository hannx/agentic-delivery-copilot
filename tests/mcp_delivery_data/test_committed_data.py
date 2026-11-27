"""Committed development data: seed 42 equals a fresh generator run; other seeds are ignored."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from mcp_delivery_data.generator import DEFAULT_ANSWER_KEY_OUT, DEFAULT_OUT, main
from mcp_delivery_data.server import DEVELOPMENT_SEED


def _files(root: Path) -> dict[str, bytes]:
    return {
        str(path.relative_to(root)): path.read_bytes()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def test_committed_seed_equals_a_fresh_generator_run(tmp_path: Path) -> None:
    out, key_out = tmp_path / "data", tmp_path / "keys"
    seed = str(DEVELOPMENT_SEED)
    assert main(["--seed", seed, "--out", str(out), "--answer-key-out", str(key_out)]) == 0
    assert _files(DEFAULT_OUT / seed) == _files(out / seed)
    assert _files(DEFAULT_ANSWER_KEY_OUT / seed) == _files(key_out / seed)


def _ignored(repo_root: Path, relative: str) -> bool:
    git = shutil.which("git")
    assert git is not None
    result = subprocess.run(
        [git, "check-ignore", "--no-index", "--quiet", relative],
        cwd=repo_root,
        check=False,
    )
    return result.returncode == 0


@pytest.mark.parametrize(
    ("relative", "ignored"),
    [
        ("src/mcp_delivery_data/data/42/week-01/program.json", False),
        ("evals/answer_keys/42/answer_key.json", False),
        ("src/mcp_delivery_data/data/7/week-01/program.json", True),
        ("src/mcp_delivery_data/data/1234/week-10/transcripts.json", True),
        ("evals/answer_keys/7/answer_key.json", True),
        ("evals/answer_keys/420/answer_key.json", True),
    ],
)
def test_only_the_development_seed_is_committed(
    repo_root: Path, relative: str, ignored: bool
) -> None:
    assert _ignored(repo_root, relative) is ignored


def test_no_other_seed_is_in_the_repository(repo_root: Path) -> None:
    git = shutil.which("git")
    assert git is not None
    listed = subprocess.run(
        [git, "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=repo_root,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.splitlines()
    seeds = {
        Path(path).parts[index]
        for path in listed
        for prefix, index in (("src/mcp_delivery_data/data/", 3), ("evals/answer_keys/", 2))
        if path.startswith(prefix)
    }
    assert seeds == {str(DEVELOPMENT_SEED)}
