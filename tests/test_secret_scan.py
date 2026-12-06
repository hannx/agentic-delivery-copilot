"""gitleaks blocks secrets locally (pre-commit) and in CI.

The planted secret is built at runtime inside a temporary directory, so no
secret-shaped string ever exists in the repository.
"""

from __future__ import annotations

import os
import random
import shutil
import string
import subprocess
from pathlib import Path
from typing import Any

import pytest
import yaml

TOKEN_SEED = 1101
TOKEN_LENGTH = 36
CI_STEPS = [
    "uv sync --locked",
    "uv run ruff format --check",
    "uv run ruff check",
    "uv run mypy",
    "uv run lint-imports",
    "uv run pytest",
    "scripts/check_domain_coverage.py",
    "sha256sum --check",
    "gitleaks git",
    # The offline demo (Story 7.1): the real recording if committed, else the fake one.
    "timeout 180 uv run copilot demo --out out/demo",
    "timeout 180 uv run copilot demo --recording tests/fixtures/demo_fake_recording"
    " --allow-fake-model",
]
PRE_COMMIT_HOOKS = {"ruff-format", "ruff", "mypy", "lint-imports", "gitleaks"}


def _fake_github_token() -> str:
    """Build a token that matches gitleaks' GitHub rule but grants nothing."""
    rng = random.Random(TOKEN_SEED)  # noqa: S311 - not cryptographic, just a fake token
    alphabet = string.ascii_letters + string.digits
    return "ghp" + "_" + "".join(rng.choice(alphabet) for _ in range(TOKEN_LENGTH))


@pytest.fixture
def gitleaks() -> str:
    """Return the gitleaks executable, failing with a clear prerequisite message if absent."""
    found = shutil.which("gitleaks")
    if found is None:
        pytest.fail("gitleaks is not installed; see README 'Checks' (brew install gitleaks).")
    return found


def _git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def _run_gitleaks_hook(
    tmp_path: Path, repo_root: Path, venv_bin: Path, content: str, file_name: str = "settings.py"
) -> str:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "--quiet")
    shutil.copy(repo_root / ".pre-commit-config.yaml", repo / ".pre-commit-config.yaml")
    planted = repo / file_name
    planted.parent.mkdir(parents=True, exist_ok=True)
    planted.write_text(content)
    _git(repo, "add", ".")
    env = os.environ | {"PRE_COMMIT_HOME": str(tmp_path / "pre-commit-home")}
    result = subprocess.run(
        [str(venv_bin / "pre-commit"), "run", "gitleaks"],
        cwd=repo,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return f"exit={result.returncode}\n{result.stdout}{result.stderr}"


# Any: parsed YAML is an untyped nested mapping.
def _yaml(path: Path) -> dict[Any, Any]:
    loaded = yaml.safe_load(path.read_text())
    assert isinstance(loaded, dict)
    return loaded


# .claude/ is excluded from the other hooks; the secret scan must still cover it.
@pytest.mark.parametrize("file_name", ["settings.py", ".claude/settings.local.json"])
@pytest.mark.usefixtures("gitleaks")
def test_pre_commit_blocks_a_planted_secret(
    file_name: str, tmp_path: Path, repo_root: Path, venv_bin: Path
) -> None:
    content = f'GITHUB_TOKEN = "{_fake_github_token()}"\n'
    output = _run_gitleaks_hook(tmp_path, repo_root, venv_bin, content, file_name)
    assert not output.startswith("exit=0"), output
    assert "leaks found" in output


@pytest.mark.usefixtures("gitleaks")
def test_pre_commit_passes_a_clean_file(tmp_path: Path, repo_root: Path, venv_bin: Path) -> None:
    output = _run_gitleaks_hook(tmp_path, repo_root, venv_bin, 'GREETING = "hello"\n')
    assert output.startswith("exit=0"), output


def test_pre_commit_runs_every_check(repo_root: Path) -> None:
    config = _yaml(repo_root / ".pre-commit-config.yaml")
    hook_ids = {hook["id"] for repo in config["repos"] for hook in repo["hooks"]}
    assert hook_ids >= PRE_COMMIT_HOOKS


@pytest.fixture
def ci_workflow(repo_root: Path) -> dict[Any, Any]:
    """Return the parsed GitHub Actions CI workflow."""
    return _yaml(repo_root / ".github" / "workflows" / "ci.yml")


def test_ci_runs_on_every_push(ci_workflow: dict[Any, Any]) -> None:
    # PyYAML reads the bare key `on` as boolean True (YAML 1.1).
    triggers = ci_workflow.get("on", ci_workflow.get(True))
    assert isinstance(triggers, dict)
    assert "push" in triggers
    assert not triggers["push"], "push must not be narrowed by branch or path filters"


def test_ci_runs_every_deterministic_check(ci_workflow: dict[Any, Any]) -> None:
    commands = "\n".join(
        step.get("run", "") for job in ci_workflow["jobs"].values() for step in job["steps"]
    )
    missing = [step for step in CI_STEPS if step not in commands]
    assert missing == []


def test_ci_checks_cannot_be_skipped(ci_workflow: dict[Any, Any]) -> None:
    steps = [step for job in ci_workflow["jobs"].values() for step in job["steps"]]
    soft = [step.get("name") for step in steps if step.get("continue-on-error") or "if" in step]
    assert soft == []


def test_ci_needs_no_secrets(repo_root: Path) -> None:
    text = (repo_root / ".github" / "workflows" / "ci.yml").read_text()
    assert "secrets." not in text
    assert "API_KEY" not in text


def test_repository_history_scans_clean(repo_root: Path, gitleaks: str) -> None:
    # Same scan as the CI step; known false positives are allowlisted in .gitleaks.toml.
    result = subprocess.run(
        [gitleaks, "git", "--redact", "--no-banner", "."],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
