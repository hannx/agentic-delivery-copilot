"""FollowupArtifactPort over Jinja2: the Follow-up Run Report as one offline HTML page.

Like the Run Report renderer, the environment autoescapes every value and fails on any
undefined name; the question, the Claims and every source text are passed as values and never
templated (AD-5). Styles are inline and the page loads nothing, so it opens with no network.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from jinja2 import Environment, FileSystemLoader, StrictUndefined, TemplateError

from delivery_copilot.domain.errors import RunReportTemplateError
from delivery_copilot.domain.followup_report import FollowupReport

TEMPLATES_DIR: Final = Path(__file__).parent / "templates" / "followup_report"
"""The Follow-up page template, shipped inside the package."""
PAGE_TEMPLATE: Final = "page.html.j2"


class HtmlFollowupReportRenderer:
    """Renders the Follow-up Run Report page with Jinja2."""

    def __init__(self, templates_dir: Path = TEMPLATES_DIR) -> None:
        """Load the page template from ``templates_dir``."""
        self.environment = Environment(
            loader=FileSystemLoader(templates_dir),
            autoescape=True,
            undefined=StrictUndefined,
            keep_trailing_newline=True,
        )

    def render_followup_report(self, report: FollowupReport) -> str:
        """Return the page of ``report``.

        Raises:
            RunReportTemplateError: If the template is missing or fails to render.
        """
        try:
            return self.environment.get_template(PAGE_TEMPLATE).render(report=report)
        except TemplateError as error:
            msg = f"the Follow-up page failed to render ({type(error).__name__})"
            raise RunReportTemplateError(msg) from error
