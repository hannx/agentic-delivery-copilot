"""The AD-2 dependency direction is enforced by import-linter.

Each contract is proven live: a temporary copy of the skeleton gets one planted
forbidden import, and lint-imports must report that contract as broken.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

# (contract name, module file to plant relative to its import root, forbidden import)
VIOLATIONS = [
    (
        "Contracts import nothing from the project",
        "src/delivery_contracts/leak.py",
        "import delivery_copilot",
    ),
    (
        "Domain imports only delivery_contracts",
        "src/delivery_copilot/domain/leak.py",
        "from delivery_copilot import adapters",
    ),
    (
        "Ports depend only on domain",
        "src/delivery_copilot/ports/leak.py",
        "from delivery_copilot import application",
    ),
    (
        "Application reaches the outside only through ports",
        "src/delivery_copilot/application/leak.py",
        "from delivery_copilot import adapters",
    ),
    (
        "Agents reach the outside only through ports",
        "src/delivery_copilot/agents/leak.py",
        "from delivery_copilot import hooks",
    ),
    (
        "Hooks reach the outside only through ports",
        "src/delivery_copilot/hooks/leak.py",
        "from delivery_copilot import agents",
    ),
    (
        "Adapters depend only on ports and domain",
        "src/delivery_copilot/adapters/leak.py",
        "from delivery_copilot import application",
    ),
    (
        "Only bootstrap constructs adapters",
        "src/delivery_copilot/cli/leak.py",
        "from delivery_copilot import adapters",
    ),
    (
        "Copilot never imports evals or the source server",
        "src/delivery_copilot/bootstrap/leak.py",
        "import evals",
    ),
    (
        "Source server depends only on delivery_contracts",
        "src/mcp_delivery_data/leak.py",
        "import evals",
    ),
    (
        "Evals use application, domain and contracts only",
        "evals/leak.py",
        "import mcp_delivery_data",
    ),
    (
        "Product code never reaches the eval judge",
        "src/delivery_copilot/application/leak.py",
        "import evals.judge.mistral",
    ),
]


def _lint_imports(venv_bin: Path, cwd: Path, env: dict[str, str] | None = None) -> str:
    result = subprocess.run(
        [str(venv_bin / "lint-imports"), "--no-cache"],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    return f"exit={result.returncode}\n{result.stdout}{result.stderr}"


def test_contracts_pass_on_real_skeleton(repo_root: Path, venv_bin: Path) -> None:
    output = _lint_imports(venv_bin, repo_root)
    assert output.startswith("exit=0"), output
    assert f"{len(VIOLATIONS)} kept, 0 broken" in output


@pytest.mark.parametrize(
    ("contract", "planted_file", "forbidden_import"),
    VIOLATIONS,
    ids=[violation[1] for violation in VIOLATIONS],
)
def test_planted_violation_breaks_its_contract(
    contract: str,
    planted_file: str,
    forbidden_import: str,
    tmp_path: Path,
    repo_root: Path,
    venv_bin: Path,
) -> None:
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(repo_root / "src", tmp_path / "src", ignore=ignore)
    shutil.copytree(repo_root / "evals", tmp_path / "evals", ignore=ignore)
    shutil.copy(repo_root / "pyproject.toml", tmp_path / "pyproject.toml")
    (tmp_path / planted_file).write_text(f'"""Deliberate violation."""\n\n{forbidden_import}\n')
    env = os.environ | {"PYTHONPATH": f"{tmp_path / 'src'}{os.pathsep}{tmp_path}"}

    output = _lint_imports(venv_bin, tmp_path, env)

    module = ".".join(Path(planted_file).with_suffix("").parts).removeprefix("src.")
    assert not output.startswith("exit=0"), output
    assert f"{contract} BROKEN" in output
    assert module in output


@pytest.mark.parametrize(
    ("planted_file", "forbidden_import"),
    [
        ("src/delivery_copilot/cli/leak.py", "import evals.command"),
        ("src/delivery_copilot/cli/leak.py", "from evals import runner"),
    ],
)
def test_only_the_cli_main_to_eval_command_edge_is_allowed(
    planted_file: str, forbidden_import: str, tmp_path: Path, repo_root: Path, venv_bin: Path
) -> None:
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(repo_root / "src", tmp_path / "src", ignore=ignore)
    shutil.copytree(repo_root / "evals", tmp_path / "evals", ignore=ignore)
    shutil.copy(repo_root / "pyproject.toml", tmp_path / "pyproject.toml")
    (tmp_path / planted_file).write_text(f'"""Deliberate violation."""\n\n{forbidden_import}\n')
    env = os.environ | {"PYTHONPATH": f"{tmp_path / 'src'}{os.pathsep}{tmp_path}"}

    output = _lint_imports(venv_bin, tmp_path, env)

    assert "Copilot never imports evals or the source server BROKEN" in output
    assert "delivery_copilot.cli.leak" in output


def test_the_eval_command_cannot_reach_the_judge_through_another_module(
    tmp_path: Path, repo_root: Path, venv_bin: Path
) -> None:
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copytree(repo_root / "src", tmp_path / "src", ignore=ignore)
    shutil.copytree(repo_root / "evals", tmp_path / "evals", ignore=ignore)
    shutil.copy(repo_root / "pyproject.toml", tmp_path / "pyproject.toml")
    plan = tmp_path / "evals" / "plan.py"
    plan.write_text(plan.read_text() + "\nimport evals.judge.mistral\n")
    env = os.environ | {"PYTHONPATH": f"{tmp_path / 'src'}{os.pathsep}{tmp_path}"}

    output = _lint_imports(venv_bin, tmp_path, env)

    assert "Product code never reaches the eval judge BROKEN" in output
    assert "evals.command -> evals.plan" in output
