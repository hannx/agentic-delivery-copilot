"""The publish checker: exit 0 when clean, 1 with line and kind for each leak (Story 7.5).

Every planted secret is built at run time, so no secret-shaped literal sits in the repository.
"""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import pytest
from check_publishable import main

from delivery_copilot.adapters.publish_files import PNG_SIGNATURE

ANTHROPIC_KEY = "sk-" + "ant-" + "api03-" + "Zq7" * 8
LANGFUSE_KEY = "sk-" + "lf-" + "0a1b2c3d" * 3
HOME = "/" + "Users" + "/someone"


def _png(*text: tuple[bytes, bytes]) -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + crc

    chunks = b"".join(chunk(b"tEXt", key + b"\x00" + value) for key, value in text)
    return PNG_SIGNATURE + chunk(b"IHDR", b"\x00" * 13) + chunks + chunk(b"IEND", b"")


def test_clean_files_pass_with_the_pixel_reminder(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "trace.json").write_text('{"input": "[PERSON] is late"}\n', encoding="utf-8")
    (tmp_path / "shot.png").write_bytes(_png())

    code = main([str(tmp_path)], env={})

    out = capsys.readouterr().out
    assert code == 0
    assert "No findings in 2 files." in out
    assert "1 image: its pixels are not checked" in out


def test_each_leak_is_named_by_file_line_and_kind_without_its_value(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    names = tmp_path / "names.txt"
    names.write_text("# local only\nQuorbel\n\n", encoding="utf-8")
    doc = tmp_path / "doc.md"
    doc.write_text(
        "\n".join(
            (
                "clean line",
                f"key {LANGFUSE_KEY}",
                f"key {ANTHROPIC_KEY}",
                "mail ada.larkspur@example.com",
                f"path {HOME}/repo",
                "Ada Larkspur said",
                "Quorbel said",
            )
        ),
        encoding="utf-8",
    )
    shot = tmp_path / "shot.png"
    shot.write_bytes(_png((b"Comment", f"key {LANGFUSE_KEY}".encode())))

    code = main([str(doc), str(shot), "--names", str(names)], env={})

    out = capsys.readouterr().out
    assert code == 1
    for expected in (
        f"{doc}:2: credential: key [SECRET]",
        f"{doc}:3: credential: key [SECRET]",
        f"{doc}:4: email address: mail [EMAIL]",
        f"{doc}:5: home folder path: path /Users/[HOME]/repo",
        f"{doc}:6: person name: [PERSON] said",
        f"{doc}:7: person name: [PERSON] said",
        f"{shot}:1: credential: Comment: key [SECRET]",
    ):
        assert expected in out, expected
    for value in (LANGFUSE_KEY, ANTHROPIC_KEY, "someone", "Quorbel", "larkspur"):
        assert value not in out
    assert "7 findings in 2 files." in out


def test_a_file_that_cannot_be_checked_is_a_finding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    photo = tmp_path / "photo.jpg"
    photo.write_bytes(b"\xff\xd8\xff\xe0JFIF\x00")

    assert main([str(photo)], env={}) == 1
    assert f"{photo}: cannot check: not UTF-8 text or a PNG" in capsys.readouterr().out


def test_a_missing_names_file_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path), "--names", str(tmp_path / "none.txt")], env={}) == 2
    assert "names file" in capsys.readouterr().err


def test_a_path_that_does_not_exist_is_a_finding(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main([str(tmp_path / "gone.md")], env={}) == 1
    assert "cannot check: cannot be read (FileNotFoundError)" in capsys.readouterr().out


def test_a_finder_file_in_a_folder_is_skipped(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".DS_Store").write_bytes(b"\x00\x00\x00\x01Bud1\x00")
    (tmp_path / "notes.md").write_text("clean\n", encoding="utf-8")

    assert main([str(tmp_path)], env={}) == 0
    assert "No findings in 1 file." in capsys.readouterr().out


def test_no_files_to_check_is_a_usage_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / ".DS_Store").write_bytes(b"\x00")

    assert main([str(tmp_path)], env={}) == 2
    assert "Error: no files to check" in capsys.readouterr().err


def test_the_literal_value_of_a_credential_variable_is_found(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    value = "".join(("opaque", "Value", "4417", "zz"))  # no known key shape
    doc = tmp_path / "doc.md"
    doc.write_text(f"pasted {value} here\n", encoding="utf-8")

    code = main([str(doc)], env={"SLACK_BOT_TOKEN": value})

    out = capsys.readouterr().out
    assert code == 1
    assert f"{doc}:1: credential: pasted [SECRET] here" in out
    assert value not in out
