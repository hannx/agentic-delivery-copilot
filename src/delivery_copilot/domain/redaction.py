"""Redaction of personal data and secrets from text before it leaves the process (FR-43, NFR-6).

A :class:`Redactor` replaces, in this order: literal secret values, credential-shaped
strings, email addresses, phone numbers, company names and person names. Names come from
the committed fictional name pools and match case-insensitively on word boundaries, so a
pooled word is redacted even where it is not a name: over-redaction is acceptable, a leak
is not. Dates, IDs, SHA-256 keys and UUIDs are left alone.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal
from typing import Final

from delivery_contracts.name_pools import COMPANY_NAMES, FIRST_NAMES, LAST_NAMES

PERSON: Final = "[PERSON]"
COMPANY: Final = "[COMPANY]"
EMAIL: Final = "[EMAIL]"
PHONE: Final = "[PHONE]"
SECRET: Final = "[SECRET]"  # noqa: S105  # the placeholder, not a secret

MIN_SECRET_LENGTH: Final = 8
"""Literal secret values shorter than this are ignored, so a stray short value cannot
blank out ordinary text."""

MIN_PHONE_DIGITS: Final = 9
MAX_PHONE_DIGITS: Final = 15
"""A phone number has 9 to 15 digits (E.164 allows at most 15); a date has 8."""

type JsonLike = (
    str
    | int
    | float
    | Decimal
    | bool
    | Mapping[str, JsonLike]
    | list[JsonLike]
    | tuple[JsonLike, ...]
    | None
)
"""A JSON-shaped value: strings, numbers, booleans, None and nested containers of them."""

_CREDENTIAL_PATTERNS: Final = (
    re.compile(r"\b(?:sk|pk)-(?:ant|lf)-[A-Za-z0-9_\-]+"),
    re.compile(r"\bxox[abposr]-[A-Za-z0-9\-]+"),
    re.compile(r"\bxapp-[A-Za-z0-9\-]+"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9_]+"),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+"),
)
"""Anthropic, Langfuse, Slack, GitHub and AWS key shapes, and JSON Web Tokens."""

_SENSITIVE_NAMES: Final = (
    r"api[_-]?key|access[_-]?key|client[_-]?secret|secret[_-]?key|private[_-]?key"
    r"|authorization|secret|token|password|passwd|pwd"
)
"""Names whose value is a credential, in assignments and as mapping keys."""

_SENSITIVE_KEY: Final = re.compile(rf"(?i)(?:{_SENSITIVE_NAMES})")
_BEARER: Final = re.compile(r"(?i)\b((?:bearer|basic)\s+)[A-Za-z0-9._~+/\-]+=*")
_ASSIGNMENT: Final = re.compile(
    rf"(?i)(?<![A-Za-z])((?:{_SENSITIVE_NAMES})[\"']?\s*[=:]\s*)"
    r"(?!(?:bearer|basic)\s)"
    r"(?:([\"'])(?:(?!\2).)*\2|[^\s\"'&,;}]+)"
)
"""``api_key=<v>``, ``"password": "<v>"`` and similar; the value is replaced, a quoted
value up to its closing quote. ``Authorization: Bearer|Basic`` is left to the scheme rule."""

_EMAIL: Final = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
_PHONE_CANDIDATE: Final = re.compile(
    r"(?<![\w\-+])(?<!\d\.)"
    r"(?:"
    r"(?:\+|0)\d{8,14}"
    r"|(?:\+\d{1,3}[\s.\-]?)?(?:\(\d{2,4}\)|\d{2,4})(?:[\s.\-]\d{2,8}){1,3}"
    r")"
    r"(?![\w\-]|\.\d)"
)
"""Grouped numbers, or an unbroken run starting with ``+`` or ``0``; the digit count
check in :func:`_phone` keeps dates and short numbers out."""


def _phone(match: re.Match[str]) -> str:
    """Replace a phone-shaped match only if it has a phone number's count of digits."""
    digits = sum(char.isdigit() for char in match.group())
    return PHONE if MIN_PHONE_DIGITS <= digits <= MAX_PHONE_DIGITS else match.group()


def _assignment(match: re.Match[str]) -> str:
    """Replace an assignment's value, keeping its quotes."""
    quote = match.group(2) or ""
    return f"{match.group(1)}{quote}{SECRET}{quote}"


def _words_pattern(words: Iterable[str], *, repeat: bool = False) -> re.Pattern[str] | None:
    """Return a case-insensitive whole-word pattern for ``words``, longest first."""
    unique = sorted({word.strip() for word in words if word.strip()}, key=len, reverse=True)
    if not unique:
        return None
    alternatives = "|".join(re.escape(word).replace(r"\ ", r"\s+") for word in unique)
    body = rf"(?:{alternatives})"
    if repeat:
        body = rf"{body}(?:\s+{body})*"
    # Letter-only boundaries: ``ada_larkspur`` and ``larkspur2`` are names too.
    return re.compile(rf"(?i)(?<![A-Za-z]){body}(?![A-Za-z])")


_TOKEN_CHARS: Final = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")
_HEX_ID: Final = re.compile(r"[0-9A-Fa-f-]{16,}")
"""A run of hex digits and hyphens this long is an ID (UUID, SHA-256 key), not a name."""


def _replacer(placeholder: str) -> Callable[[re.Match[str]], str]:
    """Return a substitution that keeps matches lying inside a hex ID such as a UUID."""

    def replace(match: re.Match[str]) -> str:
        text = match.string
        start, end = match.start(), match.end()
        while start > 0 and text[start - 1] in _TOKEN_CHARS:
            start -= 1
        while end < len(text) and text[end] in _TOKEN_CHARS:
            end += 1
        return match.group() if _HEX_ID.fullmatch(text, start, end) else placeholder

    return replace


class Redactor:
    """Replaces personal data and secrets in text and in JSON-shaped values."""

    def __init__(
        self, names: Iterable[str], companies: Iterable[str], secrets: Iterable[str]
    ) -> None:
        """Build the patterns.

        Args:
            names: Person names (single words); consecutive names become one ``[PERSON]``.
            companies: Company names, matched as whole phrases.
            secrets: Literal secret values; values shorter than :data:`MIN_SECRET_LENGTH`
                are ignored.
        """
        stripped = (value.strip() for value in secrets)
        literal = sorted(
            {value for value in stripped if len(value) >= MIN_SECRET_LENGTH},
            key=len,
            reverse=True,
        )
        self._secrets = re.compile("|".join(map(re.escape, literal))) if literal else None
        self._companies = _words_pattern(companies)
        self._names = _words_pattern(names, repeat=True)

    @classmethod
    def from_name_pools(
        cls, secrets: Iterable[str] = (), extra_names: Iterable[str] = ()
    ) -> Redactor:
        """Return a redactor for the committed name pools and the given secret values.

        Besides each full company name, its first word (e.g. ``Brightmoor``) is redacted,
        since people shorten company names. ``extra_names`` are redacted as people too, e.g.
        names from a local list that is never committed (Story 7.5).
        """
        companies = (*COMPANY_NAMES, *(name.split()[0] for name in COMPANY_NAMES))
        names = (*FIRST_NAMES, *LAST_NAMES, *extra_names)
        return cls(names=names, companies=companies, secrets=secrets)

    def redact(self, text: str) -> str:
        """Return ``text`` with every secret, email, phone, company and name replaced."""
        if self._secrets is not None:
            text = self._secrets.sub(SECRET, text)
        for pattern in _CREDENTIAL_PATTERNS:
            text = pattern.sub(SECRET, text)
        text = _BEARER.sub(rf"\g<1>{SECRET}", text)
        text = _ASSIGNMENT.sub(_assignment, text)
        text = _EMAIL.sub(EMAIL, text)
        text = _PHONE_CANDIDATE.sub(_phone, text)
        if self._companies is not None:
            text = self._companies.sub(_replacer(COMPANY), text)
        if self._names is not None:
            text = self._names.sub(_replacer(PERSON), text)
        return text

    def redact_value(self, value: JsonLike) -> JsonLike:
        """Return ``value`` with every string redacted, keeping its shape.

        Mappings, lists and tuples keep their type and structure (keys are redacted too, and
        a string under a credential-named key such as ``password`` becomes ``[SECRET]``);
        numbers, booleans and None are kept. Any other object is replaced by its redacted
        text, so nothing unredacted can hide inside it.
        """
        if isinstance(value, str):
            return self.redact(value)
        if value is None or isinstance(value, int | float | Decimal):
            return value
        if isinstance(value, Mapping):
            return {
                self.redact(str(key)): (
                    SECRET
                    if isinstance(item, str) and _SENSITIVE_KEY.fullmatch(str(key).strip())
                    else self.redact_value(item)
                )
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [self.redact_value(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self.redact_value(item) for item in value)
        return self.redact(str(value))
