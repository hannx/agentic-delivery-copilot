"""What became of a Weekly Run's SteerCo Pack draft, as the Run Report and the CLI show it.

A model call that fails never fails the run: it leaves a :class:`PackNotice` saying what is
missing from the pack, or that there is no pack at all, and an Error Log entry.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_copilot.domain.pack_draft import OpenItem
from delivery_copilot.domain.pack_slides import PackSlides
from delivery_copilot.domain.pack_versions import PackVersion

PACK_LABEL: Final = "SteerCo Pack"


@dataclass(frozen=True)
class PackNotice:
    """Something missing because a pack call was not made, stopped or failed.

    Attributes:
        what: What is missing, e.g. ``SteerCo Pack``.
        status: A fixed status text.
        detail: Why the call failed, as the adapter redacted it; None when it gave no reason.
    """

    what: str
    status: str
    detail: str | None = None

    @property
    def text(self) -> str:
        """The notice as one line."""
        reason = "" if self.detail is None else f" ({self.detail})"
        return f"{self.what}: {self.status}{reason}"


@dataclass(frozen=True)
class RunPack:
    """The outcome of drafting a run's SteerCo Pack.

    Attributes:
        version: Version 1 of the pack with its cover message; None when none was drafted.
        open_items: What the DM must still fill in or fix in version 1.
        notices: What is missing because of a pack call.
    slides: The slides of version 1, to place its open items.
    """

    version: PackVersion | None = None
    open_items: tuple[OpenItem, ...] = ()
    notices: tuple[PackNotice, ...] = ()
    slides: PackSlides | None = None
