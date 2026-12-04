"""Showing untrusted text safely: no control characters reach the terminal (FR-46)."""

from __future__ import annotations

import unicodedata
from typing import Final

CONTROL_CATEGORIES: Final = frozenset({"Cc", "Cf", "Cs", "Co", "Cn"})
"""Control, invisible formatting (text direction included), surrogate and unassigned."""


def printable(text: str) -> str:
    """Return ``text`` without control characters; line breaks stay, tabs become spaces."""
    lines = text.expandtabs(1).splitlines()
    return "\n".join(
        "".join(char for char in line if unicodedata.category(char) not in CONTROL_CATEGORIES)
        for line in lines
    )


def one_line(text: str) -> str:
    """Return ``text`` without control characters, on one line."""
    return " ".join(printable(text).split())
