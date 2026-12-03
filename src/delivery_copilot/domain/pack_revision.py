"""The marked block that sends failing pack text back to the Pack writer (Story 5.5, FR-46).

The block is appended to the Pack writer's own request for the part (core or rest) as
``<pack-revision>…</pack-revision>``: one JSON document with the attempt the revision makes,
the part's previous output and, by location, the checks each block failed with code's
detail. Every string of it was written by the model or holds text it wrote, so a look-alike
of this block's markers, of the claim-revision and DM request markers or of the
untrusted-data markers is neutralised first, one string at a time: the block cannot close
itself or pose as source text.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Final

from pydantic import BaseModel

from delivery_copilot.domain.claim_revision import MARKER_REMOVED
from delivery_copilot.domain.pack_checks import TextFailure

__all__ = ["MARKER_REMOVED", "PACK_REVISION_CLOSE", "PACK_REVISION_OPEN", "mark_pack_revision"]

PACK_REVISION_OPEN: Final = "<pack-revision>"
PACK_REVISION_CLOSE: Final = "</pack-revision>"
_LOOK_ALIKE: Final = re.compile(
    r"<\s*/?\s*(?:pack[\s_-]*revision|claim[\s_-]*revision|dm[\s_-]*request"
    r"|untrusted[\s_-]*data)\b(?:[^<>]*>)?",
    re.IGNORECASE,
)
"""An opening or closing marker of this block, a claim revision, the DM request or source
text, in any case or spacing, or with ``_`` instead of ``-``; the closing ``>`` is optional."""


def _neutral(value: object) -> object:
    if isinstance(value, str):
        return _LOOK_ALIKE.sub(MARKER_REMOVED, value)
    if isinstance(value, dict):
        return {key: _neutral(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_neutral(item) for item in value]
    return value


def _by_location(failures: Iterable[TextFailure]) -> list[dict[str, object]]:
    grouped: dict[str, list[dict[str, str]]] = {}
    for failure in failures:
        check = {"check": failure.result.check, "detail": failure.result.detail}
        grouped.setdefault(failure.location, []).append(check)
    return [{"location": loc, "failed_checks": checks} for loc, checks in grouped.items()]


def mark_pack_revision(
    previous: BaseModel, failures: Iterable[TextFailure], *, attempt: int
) -> str:
    """Return the previous output and its failures as one JSON document in the markers.

    Args:
        previous: The part's previous output (core or rest).
        failures: The failures of that part, in draft order.
        attempt: The attempt the revision makes (2 for the first revision), so two rounds
            are two different requests (and two different replay keys).
    """
    document = {
        "attempt": attempt,
        "previous_output": previous.model_dump(mode="json"),
        "failures": _by_location(failures),
    }
    text = json.dumps(_neutral(document), ensure_ascii=False, indent=2)
    return f"{PACK_REVISION_OPEN}\n{text}\n{PACK_REVISION_CLOSE}"
