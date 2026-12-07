"""Check files for credentials and personal data before they are published (Story 7.5).

Run ``uv run python scripts/check_publishable.py <file or folder>... [--names <file>]``. Text
files are checked line by line; a PNG is checked for the text in its metadata chunks. Each
finding names the file, the line and the kind, and shows the line as redacted, never the value
found. A file that is neither UTF-8 text nor a PNG (a JPEG, a PDF) cannot be checked and counts
as a finding. ``--names`` adds the names of a local, never committed, one-per-line file (``#``
starts a comment) to the fictional name pools. Literal values of the credential variables set
in the environment are found too. Pixels are never read: look at each image yourself.
In folders, macOS ``.DS_Store`` files are skipped. Exit code 0 with no finding, 1 with any, 2 for
a usage error (also when there is no file to check).
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Final

from delivery_copilot.adapters.publish_files import CheckableFile, read_checkable
from delivery_copilot.bootstrap.tracing import build_redactor
from delivery_copilot.domain.publish_check import FindingKind, scan_text
from delivery_copilot.domain.redaction import Redactor

EXIT_FOUND: Final = 1
EXIT_USAGE: Final = 2
SKIPPED: Final = frozenset({".DS_Store"})
"""Files a folder walk skips: the macOS Finder's own, never published."""
PIXELS_NOTE: Final = "its pixels are not checked: look at it yourself before publishing"


def _files(paths: Sequence[Path]) -> Iterator[Path]:
    for path in paths:
        if path.is_dir():
            yield from sorted(
                item for item in path.rglob("*") if item.is_file() and item.name not in SKIPPED
            )
        else:
            yield path


def _names(path: Path) -> tuple[str, ...]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return tuple(name for line in lines if (name := line.strip()) and not name.startswith("#"))


def _findings(checked: CheckableFile, redactor: Redactor) -> list[str]:
    if checked.text is None:
        return [f"{checked.path}: {FindingKind.CANNOT_CHECK}: {checked.reason}"]
    return [
        f"{checked.path}:{finding.line}: {finding.kind}: {finding.excerpt}"
        for finding in scan_text(checked.text, redactor)
    ]


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """Check the given files and folders; return the exit code.

    ``env`` is where credential values are read (``os.environ`` if None).
    """
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("paths", type=Path, nargs="+", help="Files or folders to check.")
    parser.add_argument("--names", type=Path, help="A local file of extra names, one per line.")
    options = parser.parse_args(argv)
    try:
        extra = () if options.names is None else _names(options.names)
    except (OSError, UnicodeDecodeError) as error:
        sys.stderr.write(f"Error: the names file cannot be read ({type(error).__name__})\n")
        return EXIT_USAGE
    redactor = build_redactor(env, extra_names=extra)
    files = [read_checkable(path) for path in _files(options.paths)]
    if not files:
        sys.stderr.write("Error: no files to check\n")
        return EXIT_USAGE
    findings = [line for checked in files for line in _findings(checked, redactor)]
    images = sum(checked.is_image for checked in files)
    notes = [f"{_count(images, 'image')}: {PIXELS_NOTE}."] if images else []
    where = _count(len(files), "file")
    summary = (
        f"{_count(len(findings), 'finding')} in {where}."
        if findings
        else f"No findings in {where}."
    )
    sys.stdout.write("\n".join((*findings, *notes, summary)) + "\n")
    return EXIT_FOUND if findings else 0


if __name__ == "__main__":
    sys.exit(main())
