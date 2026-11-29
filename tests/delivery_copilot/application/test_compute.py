"""Compute steps are discovered from ``compute_<key>`` domain modules."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from delivery_copilot.application.compute import COMPUTE_MODULE_PREFIX, discover_compute_steps
from delivery_copilot.domain.errors import ComputeStepError

STEP_SOURCE = """
from delivery_copilot.domain.compute import ComputeStep

def _facts(inputs, registry):
    return ()

COMPUTE = ComputeStep(key="{key}", order={order}, datasets=(), facts=_facts)
"""


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A throwaway package on ``sys.path`` that tests fill with compute modules."""
    folder = tmp_path / "extra_compute"
    folder.mkdir()
    (folder / "__init__.py").write_text('"""Test-only compute steps."""\n')
    monkeypatch.syspath_prepend(str(tmp_path))
    yield folder
    for name in [name for name in sys.modules if name.startswith("extra_compute")]:
        del sys.modules[name]


def test_prefix_is_compute() -> None:
    assert COMPUTE_MODULE_PREFIX == "compute_"


def test_discovers_the_finance_step() -> None:
    keys = [step.key for step in discover_compute_steps()]
    assert "finance" in keys


def test_a_new_compute_module_is_discovered_with_no_other_change(package: Path) -> None:
    (package / "compute_evm.py").write_text(STEP_SOURCE.format(key="evm", order=300))
    (package / "compute_finance.py").write_text(STEP_SOURCE.format(key="finance", order=200))
    (package / "helpers.py").write_text("X = 1\n")
    steps = discover_compute_steps("extra_compute")
    assert [step.key for step in steps] == ["finance", "evm"]


def test_a_compute_module_without_compute_is_refused(package: Path) -> None:
    (package / "compute_empty.py").write_text("X = 1\n")
    with pytest.raises(ComputeStepError, match="compute_empty"):
        discover_compute_steps("extra_compute")


def test_a_compute_that_is_not_a_compute_step_is_refused(package: Path) -> None:
    (package / "compute_wrong.py").write_text("COMPUTE = {'key': 'wrong'}\n")
    with pytest.raises(ComputeStepError, match="ComputeStep"):
        discover_compute_steps("extra_compute")


def test_a_compute_key_must_match_its_module_name(package: Path) -> None:
    (package / "compute_finance.py").write_text(STEP_SOURCE.format(key="evm", order=1))
    with pytest.raises(ComputeStepError, match="finance"):
        discover_compute_steps("extra_compute")
