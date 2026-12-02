"""The owner's sample SteerCo Pack: a hand-built synthetic pack written as a .pptx."""

from __future__ import annotations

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
