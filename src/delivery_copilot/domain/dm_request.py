"""The one marked form of the DM's request in an analyst prompt (FR-9, FR-46).

The DM's request (``copilot run --request``) reaches every analyst after its records, wrapped
as ``<dm-request>…</dm-request>``, outside any ``<untrusted-data>`` block. A look-alike of
either marker inside the request is neutralised first, so the request cannot close its own
block or pose as source text.
"""

from __future__ import annotations

import re
from typing import Final

DM_REQUEST_OPEN: Final = "<dm-request>"
DM_REQUEST_CLOSE: Final = "</dm-request>"
MARKER_REMOVED: Final = "[marker removed]"
"""What a marker look-alike inside the request is replaced with."""

_LOOK_ALIKE: Final = re.compile(
    r"<\s*/?\s*(?:dm[\s_-]*request|untrusted[\s_-]*data)\b(?:[^<>]*>)?", re.IGNORECASE
)
"""An opening or closing request or source-text marker in any case or spacing, or with
``_`` instead of ``-``; the closing ``>`` is optional, so an unterminated one is caught too."""


def mark_dm_request(request: str) -> str:
    """Return ``request`` neutralised and wrapped in the DM request markers."""
    return f"{DM_REQUEST_OPEN}{_LOOK_ALIKE.sub(MARKER_REMOVED, request)}{DM_REQUEST_CLOSE}"
