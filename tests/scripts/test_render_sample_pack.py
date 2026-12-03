"""Tests for the owner's sample SteerCo Pack script (Story 5.2)."""

from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from render_sample_pack import main


def test_writes_review_and_final_decks(tmp_path: Path) -> None:
    out = tmp_path / "sample-pack.pptx"
    assert main(["--out", str(out)]) == 0
    final = tmp_path / "sample-pack-final.pptx"
    assert len(Presentation(str(out)).slides) == 14
    assert len(Presentation(str(final)).slides) == 14


def test_writes_only_the_final_deck_when_asked(tmp_path: Path) -> None:
    out = tmp_path / "deck.pptx"
    assert main(["--out", str(out), "--variant", "final"]) == 0
    assert out.exists()
    assert not (tmp_path / "deck-final.pptx").exists()
