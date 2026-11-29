"""ArtifactPort: turns run views into the DM's artifacts (Run Report page; SteerCo Pack later)."""

from __future__ import annotations

from typing import Protocol

from delivery_copilot.domain.run_report import RunReport


class ArtifactPort(Protocol):
    """Renders artifacts from views built by code; it never computes a value."""

    def render_run_report(self, report: RunReport) -> str:
        """Return the self-contained HTML page of ``report``.

        Raises:
            RunReportTemplateError: If a section's partial is missing or fails to render.
        """
        ...
