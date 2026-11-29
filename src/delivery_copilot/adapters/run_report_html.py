"""ArtifactPort over Jinja2: the Run Report as one self-contained, offline HTML page.

The environment autoescapes every value and fails on any undefined name. Run data is only
ever passed as values: no template is built from it, so source text is escaped and never
evaluated (AD-5). Each section's partial is ``sections/<key>.html.j2``; the key is a code
name, checked against the section key pattern before it names a file. Styles are inline and
the page loads nothing from anywhere, so it opens with no network (FR-17).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from jinja2 import (
    BaseLoader,
    ChoiceLoader,
    Environment,
    FileSystemLoader,
    StrictUndefined,
    TemplateError,
    TemplateNotFound,
)
from markupsafe import Markup

from delivery_copilot.domain.errors import RunReportTemplateError
from delivery_copilot.domain.run_report import SECTION_KEY_PATTERN, ReportSection, RunReport

TEMPLATES_DIR: Final = Path(__file__).parent / "templates" / "run_report"
"""The page and its section partials, shipped inside the package."""
PAGE_TEMPLATE: Final = "page.html.j2"
_SECTION_KEY: Final = re.compile(SECTION_KEY_PATTERN)


def _partial_name(key: str) -> str:
    if not _SECTION_KEY.fullmatch(key):
        msg = f"section key {key!r} cannot name a template partial"
        raise RunReportTemplateError(msg)
    return f"sections/{key}.html.j2"


class HtmlRunReportRenderer:
    """Renders the Run Report page with Jinja2."""

    def __init__(self, extra_template_dirs: Sequence[Path] = ()) -> None:
        """Load templates from ``extra_template_dirs`` first, then from the package.

        Args:
            extra_template_dirs: Further folders holding ``sections/<key>.html.j2``.
        """
        loaders: list[BaseLoader] = [FileSystemLoader(folder) for folder in extra_template_dirs]
        loaders.append(FileSystemLoader(TEMPLATES_DIR))
        self.environment = Environment(
            loader=ChoiceLoader(loaders),
            autoescape=True,
            undefined=StrictUndefined,
            keep_trailing_newline=True,
        )

    def _render_section(self, report: RunReport, section: ReportSection) -> Markup:
        name = _partial_name(section.key)
        try:
            template = self.environment.get_template(name)
            return Markup(template.render(report=report, section=section))  # noqa: S704  # autoescaped output of our own template
        except TemplateNotFound as error:
            msg = f"section {section.key} has no template partial {name}"
            raise RunReportTemplateError(msg) from error
        except TemplateError as error:
            msg = f"section {section.key} failed to render ({type(error).__name__})"
            raise RunReportTemplateError(msg) from error

    def render_run_report(self, report: RunReport) -> str:
        """Return the page of ``report``.

        Raises:
            RunReportTemplateError: If a section's partial is missing, its key cannot name a
                partial, or it fails to render.
        """
        sections = [(section, self._render_section(report, section)) for section in report.sections]
        return self.environment.get_template(PAGE_TEMPLATE).render(report=report, sections=sections)
