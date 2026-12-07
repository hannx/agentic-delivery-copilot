"""Reading a file for the publish check: UTF-8 text, PNG text chunks, else cannot check."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest

from delivery_contracts.name_pools import email_for
from delivery_copilot.adapters.publish_files import PNG_SIGNATURE, CheckableFile, read_checkable

PLANTED = "sk-" + "lf-" + "planted0000value"


def _chunk(kind: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(kind + data)
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)


def _png(*chunks: bytes) -> bytes:
    header = _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 0, 0, 0, 0))
    pixels = _chunk(b"IDAT", zlib.compress(b"\x00\x00"))
    return PNG_SIGNATURE + header + b"".join(chunks) + pixels + _chunk(b"IEND", b"")


def test_utf8_text_is_read_as_it_is(tmp_path: Path) -> None:
    path = tmp_path / "notes.md"
    path.write_text("line one\nline two ✓\n", encoding="utf-8")

    assert read_checkable(path) == CheckableFile(path, "line one\nline two ✓\n", None, False)


def test_a_png_without_text_chunks_has_no_text_and_is_an_image(tmp_path: Path) -> None:
    path = tmp_path / "shot.png"
    path.write_bytes(_png())

    assert read_checkable(path) == CheckableFile(path, "", None, True)


def test_every_png_text_chunk_kind_is_read(tmp_path: Path) -> None:
    path = tmp_path / "shot.png"
    itxt_plain = b"Title\x00\x00\x00en\x00Titel\x00" + "Trace ✓".encode()
    itxt_packed = b"Comment\x00\x01\x00\x00\x00" + zlib.compress(PLANTED.encode())
    path.write_bytes(
        _png(
            _chunk(b"tEXt", b"Software\x00Screenshot tool"),
            _chunk(b"zTXt", b"Author\x00\x00" + zlib.compress(b"Ada Larkspur")),
            _chunk(b"iTXt", itxt_plain),
            _chunk(b"iTXt", itxt_packed),
        )
    )

    checked = read_checkable(path)

    assert checked.text == (
        f"Software: Screenshot tool\nAuthor: Ada Larkspur\nTitle (en, Titel): Trace ✓\n"
        f"Comment: {PLANTED}"
    )
    assert checked.is_image


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        (b"\xff\xd8\xff\xe0JFIF\x00", "not UTF-8 text or a PNG"),
        (b"text\x00with a NUL", "not UTF-8 text or a PNG"),
        (PNG_SIGNATURE + b"\x00\x00\x00\x10IHDR", "a damaged PNG"),
        (_png(_chunk(b"zTXt", b"Author\x00\x00not zlib")), "a damaged PNG"),
        (_png(_chunk(b"tEXt", b"no separator")), "a damaged PNG"),
    ],
)
def test_what_cannot_be_read_says_why(tmp_path: Path, content: bytes, reason: str) -> None:
    path = tmp_path / "file.bin"
    path.write_bytes(content)

    checked = read_checkable(path)

    assert (checked.text, checked.reason) == (None, reason)


def test_a_missing_file_cannot_be_checked(tmp_path: Path) -> None:
    checked = read_checkable(tmp_path / "gone.png")

    assert (checked.text, checked.reason) == (None, "cannot be read (FileNotFoundError)")


def test_an_itxt_translated_keyword_and_language_are_read(tmp_path: Path) -> None:
    path = tmp_path / "shot.png"
    email = email_for("Ada", "Larkspur")
    path.write_bytes(
        _png(_chunk(b"iTXt", b"Author\x00\x00\x00x-mine\x00" + email.encode() + b"\x00ok"))
    )

    assert read_checkable(path).text == f"Author (x-mine, {email}): ok"


def test_printable_runs_of_an_exif_chunk_are_read_one_per_line(tmp_path: Path) -> None:
    path = tmp_path / "shot.png"
    email = email_for("Ada", "Larkspur")
    exif = b"MM\x00*\x00\x00\x00\x08ab\x01" + email.encode() + b"\x00\x02Camera app\x00"
    path.write_bytes(_png(_chunk(b"eXIf", exif)))

    assert read_checkable(path).text == f"eXIf: {email}\neXIf: Camera app"
