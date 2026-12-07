"""The README's Traces section, its owner slot and the traces guide stay publishable (Story 7.5).

The publish checker runs on the guide and on every file in ``docs/media/traces/``, so nothing
published there can hold a credential, an email, a pooled name or a home path.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from check_publishable import main as check_publishable

REPO_ROOT = Path(__file__).parents[1]
README = REPO_ROOT / "README.md"
TRACES_DOC = REPO_ROOT / "docs" / "traces.md"
TRACES_MEDIA = REPO_ROOT / "docs" / "media" / "traces"
COMMAND_GUIDE = REPO_ROOT / "docs" / "command-guide.md"
SLOT = "<!-- owner slot: traces"
SCRIPTS = (
    "scripts/gate_revision_trace.py",
    "scripts/find_gate_revision.py",
    "scripts/check_publishable.py",
)


def _section(text: str, heading: str) -> str:
    return text.split(f"\n{heading}\n", 1)[1].split("\n## ", 1)[0]


def test_the_readme_has_a_traces_section_before_the_demo() -> None:
    headings = re.findall(r"^## (.+)$", README.read_text(encoding="utf-8"), flags=re.MULTILINE)
    assert "Traces" in headings
    assert headings.index("Traces") == len(headings) - 2, headings  # Demo stays last


def test_the_traces_section_links_the_guide_and_holds_the_owner_slot() -> None:
    section = _section(README.read_text(encoding="utf-8"), "## Traces")
    assert "(docs/traces.md)" in section
    assert "--trace-export" in section
    for script in SCRIPTS:
        assert script in section, script
    slot = section.split(SLOT, 1)[1]
    assert "docs/media/traces/" in slot.split("-->", 1)[0]
    assert slot.split("-->", 1)[1].strip(), "the slot holds a line the owner replaces"


def test_the_readme_points_at_the_traces_elsewhere() -> None:
    readme = README.read_text(encoding="utf-8")
    assert "readable traces (Story 7.5)" not in _section(readme, "## Where it stands")
    assert "(#traces)" in _section(readme, "## Where it stands")
    assert "(docs/traces.md)" in _section(readme, "## Read more")


def test_the_command_guide_names_the_export_and_links_the_guide() -> None:
    run_a_week = _section(COMMAND_GUIDE.read_text(encoding="utf-8"), "## Run a week")
    assert "--trace-export" in run_a_week
    assert "(traces.md)" in run_a_week


def test_the_guide_names_every_step_of_the_owner_procedure() -> None:
    guide = TRACES_DOC.read_text(encoding="utf-8")
    for expected in (
        *SCRIPTS,
        "--trace-export",
        "claim_revision",
        "claim_recheck",
        "--names",
        "docs/media/traces/",
        "pixels",
    ):
        assert expected in guide, expected


def test_the_guide_checks_the_export_and_the_readme_before_anything_is_public() -> None:
    guide = TRACES_DOC.read_text(encoding="utf-8")
    assert (
        "check_publishable.py out/traces/<run_id>.trace.json docs/media/traces docs/traces.md"
        " README.md"
    ) in guide
    assert "every span of the run" in guide
    assert "attempt 1 is the analyst's first answer" in guide
    assert "does not exist, so it has no real source" in guide
    assert "numbers depend on the run" in guide


def test_the_media_slot_exists() -> None:
    assert TRACES_MEDIA.is_dir()


def test_the_guide_the_readme_and_every_published_trace_file_pass_the_checker(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = check_publishable([str(TRACES_DOC), str(TRACES_MEDIA), str(README)], env={})
    assert code == 0, capsys.readouterr().out
