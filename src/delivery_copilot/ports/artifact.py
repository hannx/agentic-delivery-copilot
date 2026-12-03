"""ArtifactPort: renders run views as the DM's artifacts (Run Report, Follow-up, SteerCo Pack)."""

from __future__ import annotations

from typing import Protocol

from delivery_copilot.domain.followup_report import FollowupReport
from delivery_copilot.domain.pack_layouts import PackView
from delivery_copilot.domain.run_report import RunReport


class ArtifactPort(Protocol):
    """Renders artifacts from views built by code; it never computes a value."""

    def render_run_report(self, report: RunReport) -> str:
        """Return the self-contained HTML page of ``report``.

        Raises:
            RunReportTemplateError: If a section's partial is missing or fails to render.
        """
        ...


class PackArtifactPort(Protocol):
    """Renders the SteerCo Pack from its view (Story 5.2); computes and decides nothing."""

    def render_pack(self, view: PackView) -> bytes:
        """Return the .pptx file of ``view``, one slide per view slide, in order."""
        ...


class FollowupArtifactPort(Protocol):
    """Renders the Follow-up Run Report page from its view (Story 6.2); computes nothing."""

    def render_followup_report(self, report: FollowupReport) -> str:
        """Return the self-contained HTML page of ``report``.

        Raises:
            RunReportTemplateError: If the page template is missing or fails to render.
        """
        ...
