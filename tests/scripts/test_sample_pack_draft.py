"""The owner's Pack writer demo: a fake model's draft written as a .pptx with its open items."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

import pytest
from pptx import Presentation
from sample_pack_draft import DEFAULT_OUT, main


def test_main_writes_the_deck_and_prints_open_items_and_notes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "nested" / "draft.pptx"
    assert main(["--out", str(out)]) == 0
    assert len(Presentation(BytesIO(out.read_bytes())).slides) == 15
    printed = capsys.readouterr().out
    assert printed.startswith(f"SteerCo Pack draft written to {out}\n")
    assert "- decisions[1].owner: [Owner]\n" in printed
    assert "Fact token check passed" in printed
    assert "- decision 2: Ask for a priced Change Request before any build starts.\n" in printed
    assert "Cut (placeholders)" not in printed
    assert printed.endswith(
        "Cover message:\n"
        "\n"
        "SteerCo Pack for Synthetic ERP Programme: meeting on 02 Dec 2026\n"
        "\n"
        "Executive Summary\n"
        "- Where we are on plan: Integrations: AMBER; Finance: GREEN; Testing: AMBER. "
        "The second data migration rehearsal slipped by 1.5000 weeks, but go-live still holds.\n"
        "- Where we need your help: We ask the sponsor to escalate the late API delivery "
        "with the vendor.\n"
        "- For approval at the meeting: A third data migration rehearsal before cutover, and a "
        "priced Change Request for the extra export format.\n"
        "\n"
        "Cover message check passed\n"
        "Cover message client-safe and number checks passed\n"
    )


def test_core_only_lists_the_cut_slides(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--out", str(tmp_path / "draft.pptx"), "--core-only"]) == 0
    printed = capsys.readouterr().out
    assert "Cut (placeholders): budget, actions, appendix\n" in printed
    assert "- notes.budget[0]: [Presenting notes]\n" in printed
    assert printed.endswith(
        "Cover message check passed\nCover message client-safe and number checks passed\n"
    )


def test_the_default_output_is_in_the_ignored_out_folder() -> None:
    assert Path("out/steerco-draft.pptx") == DEFAULT_OUT
