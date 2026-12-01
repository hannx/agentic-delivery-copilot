"""The marked block that sends failing Claims back to their analyst (Story 3.9, FR-46).

The block is appended to the analyst's own request as ``<claim-revision>…</claim-revision>``:
one JSON document listing each failing Claim with its location, text, Citations and the
checks it failed (check name and code-written detail). The Claim's text was written by the
model, so a look-alike of this block's markers, of the DM request markers or of the
untrusted-data markers in each text and detail is neutralised first, one string at a time:
the block cannot close itself or pose as source text or as the DM's request. The block
names the attempt the revision makes.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claims import Claim

CLAIM_REVISION_OPEN: Final = "<claim-revision>"
CLAIM_REVISION_CLOSE: Final = "</claim-revision>"
MARKER_REMOVED: Final = "[marker removed]"
"""What a marker look-alike inside the block is replaced with."""

_LOOK_ALIKE: Final = re.compile(
    r"<\s*/?\s*(?:claim[\s_-]*revision|dm[\s_-]*request|untrusted[\s_-]*data)\b(?:[^<>]*>)?",
    re.IGNORECASE,
)
"""An opening or closing marker of the block, the DM request or source text, in any case or
spacing, or with ``_`` instead of ``-``; the closing ``>`` is optional."""


@dataclass(frozen=True)
class FailingClaim:
    """A Claim sent back for revision and the checks it failed."""

    claim: Claim
    failed: tuple[CheckResult, ...]


def _neutral(text: str) -> str:
    return _LOOK_ALIKE.sub(MARKER_REMOVED, text)


def _entry(failing: FailingClaim) -> dict[str, object]:
    claim = failing.claim
    return {
        "location": claim.location,
        "text": _neutral(claim.text),
        "citations": [citation.model_dump(mode="json") for citation in claim.citations],
        "failed_checks": [
            {"check": result.check, "detail": _neutral(result.detail)} for result in failing.failed
        ],
    }


def mark_claim_revision(failing: Iterable[FailingClaim], *, attempt: int) -> str:
    """Return the failing Claims as one JSON document in the claim-revision markers.

    ``attempt`` is the attempt the revision makes (2 for the first revision), so two rounds
    sending the same Claims are two different requests (and two different replay keys).
    """
    document = json.dumps(
        {"attempt": attempt, "claims": [_entry(item) for item in failing]},
        ensure_ascii=False,
        indent=2,
    )
    return f"{CLAIM_REVISION_OPEN}\n{document}\n{CLAIM_REVISION_CLOSE}"
