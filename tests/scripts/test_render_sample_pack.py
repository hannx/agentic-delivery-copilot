"""Tests for the owner's sample SteerCo Pack script (Story 5.2)."""

from __future__ import annotations

from pathlib import Path

import pytest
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


STYLES = Path(__file__).resolve().parents[2] / "config" / "pack-styles"


def test_a_style_file_sets_the_fonts_of_the_deck(tmp_path: Path) -> None:
    out = tmp_path / "client.pptx"
    style = str(STYLES / "example-client.toml")
    assert main(["--out", str(out), "--variant", "final", "--style", style]) == 0
    cover = Presentation(str(out)).slides[0]
    title = next(shape for shape in cover.shapes if shape.name == "Title")
    assert title.text_frame.paragraphs[0].runs[0].font.name == "Cambria"


def test_an_invalid_style_file_stops_with_its_reason(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    style = tmp_path / "bad.toml"
    style.write_text('[colours]\ntext = "EEEEEE"\n', encoding="utf-8")
    out = tmp_path / "deck.pptx"
    assert main(["--out", str(out), "--style", str(style)]) == 2
    assert "contrast" in capsys.readouterr().err
    assert not out.exists()


def test_a_font_not_checked_for_fit_gives_a_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    style = tmp_path / "wide.toml"
    style.write_text('[fonts]\nbody = "Verdana"\n', encoding="utf-8")
    out = tmp_path / "deck.pptx"
    assert main(["--out", str(out), "--variant", "final", "--style", str(style)]) == 0
    assert "Verdana" in capsys.readouterr().err
    assert out.exists()
