"""The owner's sample SteerCo Pack: a hand-built synthetic pack written as a .pptx."""

from __future__ import annotations

import shutil
import subprocess
from io import BytesIO
from pathlib import Path

import pytest
from pptx import Presentation
from sample_steerco_pack import DEFAULT_OUT, main, sample_deck

from delivery_copilot.domain.steerco_deck_view import RagChip, RunKind, SlideKind


def test_main_writes_the_deck_and_says_where(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "nested" / "steerco.pptx"
    assert main(["--out", str(out)]) == 0
    prs = Presentation(BytesIO(out.read_bytes()))
    assert len(prs.slides) == len(sample_deck().slides)
    assert capsys.readouterr().out == f"SteerCo Pack written to {out}\n"


def test_the_default_output_is_in_the_ignored_out_folder() -> None:
    assert Path("out/steerco-sample.pptx") == DEFAULT_OUT
    ignored = (Path(__file__).parents[2] / ".gitignore").read_text().splitlines()
    assert "/out/" in ignored


def test_the_sample_shows_every_review_mark() -> None:
    deck = sample_deck()
    kinds = {slide.kind for slide in deck.slides}
    assert kinds == set(SlideKind)
    runs = [
        run
        for slide in deck.slides
        for block in (slide.body, slide.box.paragraphs if slide.box else ())
        for paragraph in block
        for run in paragraph.runs
    ]
    run_kinds = {run.kind for run in runs}
    assert {RunKind.CITATION, RunKind.UNVERIFIED, RunKind.PLACEHOLDER} <= run_kinds
    chips = [
        cell
        for slide in deck.slides
        if slide.table is not None
        for row in slide.table.rows
        for cell in row
        if isinstance(cell, RagChip)
    ]
    assert any(chip.notes for chip in chips)


STYLES = Path(__file__).resolve().parents[2] / "config" / "steerco-styles"


def test_a_style_file_sets_the_look_of_the_deck(tmp_path: Path) -> None:
    out = tmp_path / "client.pptx"
    assert main(["--out", str(out), "--style", str(STYLES / "example-client.toml")]) == 0
    cover = Presentation(BytesIO(out.read_bytes())).slides[0]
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


def test_a_font_the_layout_was_not_checked_with_gives_a_warning(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    style = tmp_path / "wide.toml"
    style.write_text('[fonts]\nbody = "Verdana"\n', encoding="utf-8")
    out = tmp_path / "deck.pptx"
    assert main(["--out", str(out), "--style", str(style)]) == 0
    assert "Verdana" in capsys.readouterr().err
    assert out.exists()


def _ignored(path: str) -> bool:
    root = Path(__file__).parents[2]
    git = shutil.which("git")
    assert git is not None
    result = subprocess.run([git, "check-ignore", "--no-index", "-q", path], cwd=root, check=False)
    return result.returncode == 0


def test_the_style_files_of_real_clients_are_ignored_by_git() -> None:
    assert _ignored("config/steerco-styles/acme.toml")
    for kept in ("default.toml", "quillmere-plum.toml", "example-client.toml"):
        assert not _ignored(f"config/steerco-styles/{kept}"), kept
