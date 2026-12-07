"""Checks text for credentials and personal data before it is published (Story 7.5, FR-66).

Each line is run through the run's :class:`Redactor`; a placeholder the redactor adds
(``[SECRET]``, ``[EMAIL]``, ``[PHONE]``, ``[COMPANY]``, ``[PERSON]``) is one finding of that
kind, so text that is already redacted passes. Home folder paths, which name the machine's
user, and private key blocks are found too. A finding names the line, the kind and the line
as redacted, never the value found. Pixels of an image cannot be checked here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from delivery_copilot.domain.redaction import COMPANY, EMAIL, PERSON, PHONE, SECRET, Redactor

MAX_EXCERPT: Final = 120
"""Characters of a redacted line shown with a finding; a longer one is cut."""
HOME: Final = "[HOME]"
"""What the user's folder name in a home path is replaced with."""
PRIVATE_KEY: Final = "[PRIVATE KEY]"
"""What a private key block, from its first marker to the end of the line, is replaced with."""


class FindingKind(StrEnum):
    """What a publish check found."""

    CREDENTIAL = "credential"
    EMAIL = "email address"
    PHONE = "phone number"
    COMPANY = "company name"
    PERSON = "person name"
    HOME_PATH = "home folder path"
    PRIVATE_KEY = "private key block"
    CANNOT_CHECK = "cannot check"


@dataclass(frozen=True)
class PublishFinding:
    """One thing found on one line, shown only as the redacted line."""

    line: int
    kind: FindingKind
    excerpt: str


_PLACEHOLDERS: Final = (
    (SECRET, FindingKind.CREDENTIAL),
    (EMAIL, FindingKind.EMAIL),
    (PHONE, FindingKind.PHONE),
    (COMPANY, FindingKind.COMPANY),
    (PERSON, FindingKind.PERSON),
)
_HOME_PATH: Final = re.compile(
    r"(?<![\w.\-])(/Users/|/home/|[A-Za-z]:\\Users\\)[^/\\\s\"'`<>()\[\]]+"
)
"""A macOS, Linux or Windows home folder and the user name after it."""
_PRIVATE_KEY: Final = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")


def _excerpt(text: str) -> str:
    stripped = text.strip()
    return stripped if len(stripped) <= MAX_EXCERPT else stripped[: MAX_EXCERPT - 1] + "…"


def _line_findings(number: int, line: str, redactor: Redactor) -> list[PublishFinding]:
    redacted = redactor.redact(line)
    kinds = [kind for mark, kind in _PLACEHOLDERS if redacted.count(mark) > line.count(mark)]
    if _HOME_PATH.search(redacted):
        kinds.append(FindingKind.HOME_PATH)
        redacted = _HOME_PATH.sub(lambda match: f"{match.group(1)}{HOME}", redacted)
    if marker := _PRIVATE_KEY.search(redacted):
        kinds.append(FindingKind.PRIVATE_KEY)
        redacted = redacted[: marker.start()] + PRIVATE_KEY  # the key body is never shown
    excerpt = _excerpt(redacted)
    return [PublishFinding(number, kind, excerpt) for kind in kinds]


def scan_text(text: str, redactor: Redactor) -> tuple[PublishFinding, ...]:
    """Return each credential and piece of personal data in ``text``, by line and kind."""
    return tuple(
        finding
        for number, line in enumerate(text.splitlines(), start=1)
        for finding in _line_findings(number, line, redactor)
    )
