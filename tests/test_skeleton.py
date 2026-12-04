"""The skeleton holds every architecture package, and tests/ mirrors them."""

from __future__ import annotations

import importlib
from pathlib import Path

import pytest

PACKAGES = [
    "delivery_contracts",
    "delivery_copilot",
    "delivery_copilot.domain",
    "delivery_copilot.ports",
    "delivery_copilot.application",
    "delivery_copilot.agents",
    "delivery_copilot.hooks",
    "delivery_copilot.adapters",
    "delivery_copilot.cli",
    "delivery_copilot.bootstrap",
    "mcp_delivery_data",
    "mcp_delivery_data.storylines",
    "mcp_delivery_data.transcripts",
    "evals",
    "evals.judge",
]


def _found_packages(repo_root: Path) -> dict[str, Path]:
    """Map each dotted package name to its directory, relative to its import root.

    Packages live under ``src/``, except ``evals``, which sits at the repository root.
    """
    inits = [(repo_root / "src", init) for init in (repo_root / "src").glob("**/__init__.py")] + [
        (repo_root, init) for init in (repo_root / "evals").glob("**/__init__.py")
    ]
    found: dict[str, Path] = {}
    for import_root, init in inits:
        relative = init.parent.relative_to(import_root)
        found[".".join(relative.parts)] = relative
    return found


@pytest.mark.parametrize("name", PACKAGES)
def test_package_imports_and_is_documented(name: str) -> None:
    module = importlib.import_module(name)
    assert module.__doc__, f"{name} needs a module docstring"


def test_skeleton_has_exactly_the_architecture_packages(repo_root: Path) -> None:
    assert set(_found_packages(repo_root)) == set(PACKAGES)


def test_tests_mirror_every_package(repo_root: Path) -> None:
    missing = [
        str(relative)
        for relative in _found_packages(repo_root).values()
        if not (repo_root / "tests" / relative).is_dir()
    ]
    assert missing == []
