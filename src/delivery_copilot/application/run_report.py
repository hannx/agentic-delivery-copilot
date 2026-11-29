"""Find the Run Report sections: every ``report_section_<key>`` module of the domain.

Sections are discovered rather than listed, so stories that add a section in parallel never
edit the same line: a new section is one domain module plus one template partial.
"""

from __future__ import annotations

import importlib
import pkgutil
from typing import Final

from delivery_copilot.domain.errors import RunReportSectionError
from delivery_copilot.domain.run_report import SectionSpec

SECTION_MODULE_PREFIX: Final = "report_section_"
SECTIONS_PACKAGE: Final = "delivery_copilot.domain"


def _section_of(module_name: str, key: str) -> SectionSpec:
    module = importlib.import_module(module_name)
    section = getattr(module, "SECTION", None)
    if section is None:
        msg = f"{module_name} defines no SECTION"
        raise RunReportSectionError(msg)
    if not isinstance(section, SectionSpec):
        msg = f"{module_name}.SECTION is not a SectionSpec"
        raise RunReportSectionError(msg)
    if section.key != key:
        msg = f"{module_name}.SECTION has key {section.key!r}; it must be {key!r}"
        raise RunReportSectionError(msg)
    return section


def discover_sections(package: str = SECTIONS_PACKAGE) -> tuple[SectionSpec, ...]:
    """Return the ``SECTION`` of every ``report_section_<key>`` module in ``package``.

    Sections come back in page order (order number, then key).

    Raises:
        RunReportSectionError: If a section module has no ``SECTION``, it is not a
            :class:`SectionSpec`, or its key differs from the module's suffix.
    """
    search_path = importlib.import_module(package).__path__
    sections = [
        _section_of(f"{package}.{info.name}", info.name.removeprefix(SECTION_MODULE_PREFIX))
        for info in pkgutil.iter_modules(search_path)
        if info.name.startswith(SECTION_MODULE_PREFIX) and not info.ispkg
    ]
    return tuple(sorted(sections, key=lambda section: (section.order, section.key)))
