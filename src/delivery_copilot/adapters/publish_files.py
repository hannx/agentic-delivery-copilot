"""Reads a file for the publish check: its text, or why it cannot be checked (Story 7.5).

A UTF-8 text file is read as it is. A PNG is read for the text it carries in its ``tEXt``,
``zTXt`` and ``iTXt`` chunks (one ``keyword: text`` line each, an ``iTXt`` keyword followed by its
language tag and translated keyword), which screenshot tools fill with software names, authors
and comments, and for each printable run of its ``eXIf`` chunk (one ``eXIf: text`` line
each); its pixels are not read, so a screenshot still needs a human look. Any other file, or a
damaged PNG, cannot be checked, and says why.
"""

from __future__ import annotations

import re
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Final

PNG_SIGNATURE: Final = b"\x89PNG\r\n\x1a\n"
_LENGTH_AND_TYPE: Final = 8
_CRC: Final = 4
_TEXT_CHUNKS: Final = frozenset({b"tEXt", b"zTXt", b"iTXt"})
_PRINTABLE_RUN: Final = re.compile(rb"[\x20-\x7e]{4,}")
"""Four or more printable ASCII characters in a row: text inside binary EXIF data."""
NOT_TEXT: Final = "not UTF-8 text or a PNG"
DAMAGED_PNG: Final = "a damaged PNG"


@dataclass(frozen=True)
class CheckableFile:
    """A file's text to check, or why it cannot be checked.

    Attributes:
        path: The file.
        text: Its text (for a PNG, the text of its text chunks); None if it cannot be checked.
        reason: Why it cannot be checked; None if it can.
        is_image: Whether it is an image, whose pixels still need a human look.
    """

    path: Path
    text: str | None
    reason: str | None
    is_image: bool


class _DamagedPngError(ValueError):
    """A PNG's chunks cannot be read."""


def _text_chunk(kind: bytes, data: bytes) -> str:
    keyword, separator, rest = data.partition(b"\x00")
    if not separator:
        raise _DamagedPngError
    name = keyword.decode("latin-1")
    if kind == b"tEXt":
        return f"{name}: {rest.decode('latin-1')}"
    if kind == b"zTXt":
        return f"{name}: {zlib.decompress(rest[1:]).decode('latin-1')}"
    compressed = rest[:1] == b"\x01"
    language, _, after = rest[2:].partition(b"\x00")
    translated, _, text = after.partition(b"\x00")
    labels = [label for label in (language.decode("latin-1"), translated.decode("utf-8")) if label]
    label = f"{name} ({', '.join(labels)})" if labels else name
    return f"{label}: {(zlib.decompress(text) if compressed else text).decode('utf-8')}"


def _exif_text(data: bytes) -> list[str]:
    """Each run of printable ASCII in an ``eXIf`` chunk, where camera and author text sits."""
    return [f"eXIf: {run.decode('ascii')}" for run in _PRINTABLE_RUN.findall(data)]


def _png_text(data: bytes) -> str:
    lines: list[str] = []
    position = len(PNG_SIGNATURE)
    while position < len(data):
        if position + _LENGTH_AND_TYPE > len(data):
            raise _DamagedPngError
        (length,) = struct.unpack(">I", data[position : position + 4])
        kind = data[position + 4 : position + _LENGTH_AND_TYPE]
        start = position + _LENGTH_AND_TYPE
        end = start + length
        if end + _CRC > len(data):
            raise _DamagedPngError
        if kind in _TEXT_CHUNKS:
            lines.append(_text_chunk(kind, data[start:end]))
        elif kind == b"eXIf":
            lines.extend(_exif_text(data[start:end]))
        position = end + _CRC
    return "\n".join(lines)


def read_checkable(path: Path) -> CheckableFile:
    """Return the text of ``path`` to check, or why it cannot be checked."""
    try:
        data = path.read_bytes()
    except OSError as error:
        return CheckableFile(path, None, f"cannot be read ({type(error).__name__})", False)
    if data.startswith(PNG_SIGNATURE):
        try:
            return CheckableFile(path, _png_text(data), None, True)
        except (_DamagedPngError, zlib.error, UnicodeDecodeError):
            return CheckableFile(path, None, DAMAGED_PNG, True)
    if b"\x00" in data:
        return CheckableFile(path, None, NOT_TEXT, False)
    try:
        return CheckableFile(path, data.decode("utf-8"), None, False)
    except UnicodeDecodeError:
        return CheckableFile(path, None, NOT_TEXT, False)
