"""Shared fixtures for the repository-level tests."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def repo_root() -> Path:
    """Return the repository root directory."""
    return REPO_ROOT


@pytest.fixture
def venv_bin() -> Path:
    """Return the directory of the active virtual environment's executables.

    Tests run tools from here, so they run exactly what ``uv run`` would run.
    """
    return Path(sys.executable).parent
