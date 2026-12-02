"""ArtifactPort: turns run views into the DM's artifacts (Run Report, Follow-up, SteerCo Pack)."""

from __future__ import annotations

from typing import Protocol

from delivery_copilot.domain.followup_report import FollowupReport
from delivery_copilot.domain.run_report import RunReport
from delivery_copilot.domain.steerco_deck_view import SteercoDeck


class ArtifactPort(Protocol):
    """Renders artifacts from views built by code; it never computes a value."""

    def render_run_report(self, report: RunReport) -> str:
        """Return the self-contained HTML page of ``report``.

        Raises:
            RunReportTemplateError: If a section's partial is missing or fails to render.
        """
        ...


class FollowupArtifactPort(Protocol):
    """Renders the Follow-up Run Report page from its view (Story 6.2); computes nothing."""

    def render_followup_report(self, report: FollowupReport) -> str:
        """Return the self-contained HTML page of ``report``.

        Raises:
            RunReportTemplateError: If the page template is missing or fails to render.
        """
        ...


class PackArtifactPort(Protocol):
    """Renders the SteerCo Pack from its deck view (Story 5.2); it computes nothing."""

    def render_steerco_pack(self, deck: SteercoDeck) -> bytes:
        """Return the .pptx file of ``deck``, byte for byte the same for the same deck."""
        ...
