"""Find the Run Report sections: every ``report_section_<key>`` module of the domain.

Sections are discovered rather than listed, so stories that add a section in parallel never
edit the same line: a new section is one domain module plus one template partial.
"""

from __future__ import annotations

from typing import Final

from delivery_copilot.application.discovery import discover_modules
from delivery_copilot.domain.errors import RunReportSectionError
from delivery_copilot.domain.run_report import SectionSpec

SECTION_MODULE_PREFIX: Final = "report_section_"
SECTIONS_PACKAGE: Final = "delivery_copilot.domain"


def discover_sections(package: str = SECTIONS_PACKAGE) -> tuple[SectionSpec, ...]:
    """Return the ``SECTION`` of every ``report_section_<key>`` module in ``package``.

    Sections come back in page order (order number, then key).

    Raises:
        RunReportSectionError: If a section module has no ``SECTION``, it is not a
            :class:`SectionSpec`, or its key differs from the module's suffix.
    """
    sections = discover_modules(
        package, SECTION_MODULE_PREFIX, "SECTION", SectionSpec, RunReportSectionError
    )
    return tuple(sorted(sections, key=lambda section: (section.order, section.key)))
