"""Run Report sections are discovered from ``report_section_<key>`` domain modules."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from delivery_copilot.application.run_report import SECTION_MODULE_PREFIX, discover_sections
from delivery_copilot.domain.errors import RunReportSectionError

SECTION_SOURCE = """
from delivery_copilot.domain.run_report import SectionSpec

def _build(inputs):
    return {{"text": "extra"}}

SECTION = SectionSpec(key="{key}", title="Extra", order={order}, datasets=(), build=_build)
"""


@pytest.fixture
def package(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A throwaway package on ``sys.path`` that tests fill with section modules."""
    folder = tmp_path / "extra_sections"
    folder.mkdir()
    (folder / "__init__.py").write_text('"""Test-only Run Report sections."""\n')
    monkeypatch.syspath_prepend(str(tmp_path))
    yield folder
    for name in [name for name in sys.modules if name.startswith("extra_sections")]:
        del sys.modules[name]


def test_prefix_is_report_section() -> None:
    assert SECTION_MODULE_PREFIX == "report_section_"


STORY_2_2_KEYS = ("unowned_problems", "client_caused_delays", "loaded_data")


def test_discovers_the_domain_sections_in_page_order() -> None:
    keys = [section.key for section in discover_sections()]
    assert [key for key in keys if key in STORY_2_2_KEYS] == list(STORY_2_2_KEYS)
    assert "raid" in keys
    orders = [section.order for section in discover_sections()]
    assert orders == sorted(orders)


def test_a_new_section_module_is_discovered_with_no_other_change(package: Path) -> None:
    (package / "report_section_extra.py").write_text(SECTION_SOURCE.format(key="extra", order=1))
    (package / "helpers.py").write_text("X = 1\n")
    [section] = discover_sections("extra_sections")
    assert section.key == "extra"
    assert section.build.__module__ == "extra_sections.report_section_extra"


def test_a_section_module_without_section_is_refused(package: Path) -> None:
    (package / "report_section_empty.py").write_text("X = 1\n")
    with pytest.raises(RunReportSectionError, match="report_section_empty"):
        discover_sections("extra_sections")


def test_a_section_that_is_not_a_section_spec_is_refused(package: Path) -> None:
    (package / "report_section_wrong.py").write_text("SECTION = {'key': 'wrong'}\n")
    with pytest.raises(RunReportSectionError, match="SectionSpec"):
        discover_sections("extra_sections")


def test_a_section_key_must_match_its_module_name(package: Path) -> None:
    (package / "report_section_finance.py").write_text(SECTION_SOURCE.format(key="evm", order=1))
    with pytest.raises(RunReportSectionError, match="finance"):
        discover_sections("extra_sections")
