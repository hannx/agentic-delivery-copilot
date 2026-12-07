"""Finalising a Weekly Run's SteerCo Pack from the CLI, on the real pipeline with a fake model."""

from __future__ import annotations

import hashlib
import json
import re
import zipfile
from functools import partial
from pathlib import Path

import anyio
import pytest
from demo_fake_run import in_process_source, run_demo_week
from pptx import Presentation
from pptx.slide import Slide
from sample_pack_finalise import (
    SUPPORT_LOCATION,
    FinaliseDemo,
    fixing_edits,
    start_demo,
)
from typer.testing import CliRunner

from delivery_contracts.facts import FactRegistry
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.source import SourceOperation
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.bootstrap.justify_number import justify_number_weekly
from delivery_copilot.bootstrap.weekly_run import finalise_weekly
from delivery_copilot.cli.main import create_app
from delivery_copilot.domain.claim_checks import ClaimRecords, claim_words
from delivery_copilot.domain.errors import NoPackDraftError, SourceChangedError
from delivery_copilot.domain.number_justifications import JustifyNumberCommand
from delivery_copilot.ports.source import SourcePort

INTERNAL = re.compile(r"\b(?:(?:FIN|INT|SCM|TST)-\d{3}|P-\d{3}|TR-\d\d|SIG-\d{3})")
"""A Work Item, Speaker, utterance or Signal ID of the synthetic Program."""
QUOTE_WORDS = 4


def _quotes() -> tuple[str, ...]:
    """Every four consecutive words of the utterance the pack cites."""
    source = in_process_source(SourceConfig(module="mcp_delivery_data.server"))
    snapshot = anyio.run(source.load_week, "PRG-ERP", 5)
    said = ClaimRecords.from_snapshot(snapshot, (), FactRegistry()).utterances["TR-05-2-U02"].words
    return tuple(" ".join(said[i : i + QUOTE_WORDS]) for i in range(len(said) - QUOTE_WORDS + 1))


def _plain(xml: str) -> str:
    return " ".join(claim_words(re.sub(r"<[^>]+>", " ", xml)))


def _cli(demo: FinaliseDemo, *args: str) -> tuple[int, str]:
    finaliser = partial(finalise_weekly, source_factory=in_process_source, clock=demo.clock)
    app = create_app(finaliser=finaliser, env={}, configure=lambda _env: None)
    command, *rest = args
    result = CliRunner().invoke(
        app, [command, "--run", demo.run_id, "--runs-dir", str(demo.runs_dir), *rest]
    )
    return result.exit_code, result.stdout + result.stderr


def _files(folder: Path) -> dict[str, str]:
    return {
        str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in folder.rglob("*")
        if path.is_file()
    }


def _fixed(out: Path) -> FinaliseDemo:
    demo = start_demo(out)
    for request, output in fixing_edits():
        demo.edit(request, output)
    demo.justify()
    demo.dismiss()
    return demo


def _xml(pptx: Path) -> dict[str, str]:
    with zipfile.ZipFile(pptx) as package:
        return {name: package.read(name).decode(errors="replace") for name in package.namelist()}


def _notes(slide: Slide) -> str:
    frame = slide.notes_slide.notes_text_frame if slide.has_notes_slide else None
    return "" if frame is None else frame.text


# --- not ready ---


def test_finalise_lists_every_failure_with_its_fix_and_changes_nothing(tmp_path: Path) -> None:
    demo = start_demo(tmp_path)
    folder = demo.started.run_folder
    before = _files(folder)
    code, output = _cli(demo, "finalise")
    assert code == 1
    assert "11 readiness checks failed; nothing was written or deleted" in output
    for found in (
        "decisions[0].owner: placeholder",
        "benefits.title: placeholder",
        "citations_exist",
        "speaker_ids_match",
        "client_safe",
        "unverified Claim",
        "style: action title over 15 words",
        "number differs from its source: pack value EUR 40,000",
        "cover_message: cover message",
    ):
        assert found in output
    assert output.count("Fix: copilot ") == 11
    assert _files(folder) == before


def test_a_changed_source_refuses_and_writes_nothing(tmp_path: Path) -> None:
    demo = _fixed(tmp_path)
    before = _files(demo.started.run_folder)

    def without_transcripts(config: SourceConfig) -> SourcePort:
        off = (SourceOperation.GET_TRANSCRIPTS,)
        return in_process_source(config.model_copy(update={"disabled_operations": off}))

    with pytest.raises(SourceChangedError):
        finalise_weekly(
            run_id=demo.run_id, runs_dir=demo.runs_dir, source_factory=without_transcripts
        )
    assert _files(demo.started.run_folder) == before


def test_a_run_without_a_pack_is_finalised_without_reading_its_source(tmp_path: Path) -> None:
    started = run_demo_week(week=5, runs_dir=tmp_path)

    def no_source(config: SourceConfig) -> SourcePort:
        raise AssertionError  # pragma: no cover

    final = finalise_weekly(
        run_id=started.record.run_id, runs_dir=tmp_path, source_factory=no_source
    )
    assert final.pack_files == ()


# --- justified numbers ---


def test_only_a_current_mismatch_is_justified_and_it_stays_on_the_run_report(
    tmp_path: Path,
) -> None:
    demo = start_demo(tmp_path)
    where = ("--location", SUPPORT_LOCATION)
    page = demo.started.report_path

    code, output = _cli(demo, "justify-number", *where, "--value", "EUR 1", "--reason", "x")
    assert (code, "EUR 40,000 at" in output) == (1, True)
    code, output = _cli(demo, "justify-number", *where, "--value", "EUR 40,000")
    assert (code, "reason" in output) == (1, True)
    state = SqliteState(demo.runs_dir)
    assert state.number_justifications("PRG-ERP", demo.run_id) == ()

    code, output = _cli(
        demo, "justify-number", *where, "--value", "EUR 40,000", "--reason", "Supplier quote"
    )
    assert code == 0
    assert "source value EUR 30,000.00" in output
    assert "Supplier quote" in page.read_text(encoding="utf-8")
    demo.dismiss()  # an Override regenerates the section
    assert "Supplier quote" in page.read_text(encoding="utf-8")
    assert "number differs from its source" not in _cli(demo, "finalise")[1]


# --- ready ---


def test_a_fixed_pack_is_final_with_its_files_and_review_is_gone(tmp_path: Path) -> None:
    demo = _fixed(tmp_path)
    code, output = _cli(demo, "finalise")
    assert code == 0
    folder = demo.started.run_folder
    final = folder / "final"
    assert str(final / "steerco-pack-send-copy.pptx") in output
    assert not (folder / "review").exists()
    manifest = json.loads((final / "manifest.json").read_text(encoding="utf-8"))["files"]
    assert manifest == {k: v for k, v in _files(final).items() if k != "manifest.json"}
    assert {
        "steerco-pack.pptx",
        "steerco-pack-send-copy.pptx",
        "cover-message.txt",
        "edit-log.json",
        "PRG-ERP_SteerCo_2026-04-08_pre-read.pptx",
    } <= set(manifest)
    pre_read = (final / "PRG-ERP_SteerCo_2026-04-08_pre-read.pptx").read_bytes()
    assert pre_read == (final / "steerco-pack-send-copy.pptx").read_bytes()
    assert "Quoted by the client" in (final / "run-report.html").read_text(encoding="utf-8")


def test_nothing_internal_is_on_a_final_slide_or_anywhere_in_the_send_copy(tmp_path: Path) -> None:
    demo = _fixed(tmp_path)
    final = demo.finalise().final_folder
    quotes = _quotes()
    assert quotes
    for name, xml in _xml(final / "steerco-pack-send-copy.pptx").items():
        assert not INTERNAL.search(xml), name
        assert not [quote for quote in quotes if quote in _plain(xml)], name
    for name, xml in _xml(final / "steerco-pack.pptx").items():
        if "notesSlides" not in name:
            assert not INTERNAL.search(xml), name
        assert not [quote for quote in quotes if quote in _plain(xml)], name
        assert "comment" not in name.lower()
    assert not INTERNAL.search((final / "cover-message.txt").read_text(encoding="utf-8"))


def test_every_removed_citation_is_in_its_slides_notes_after_the_presenting_sentences(
    tmp_path: Path,
) -> None:
    demo = _fixed(tmp_path)
    latest = demo.started.run_folder / "review" / "pack" / "steerco-pack-v3.pptx"
    cited = [
        set(re.findall(r"\[[^\[\]]*(?:INT-|TR-)[^\[\]]*\]", xml))
        for name, xml in sorted(_xml(latest).items(), key=lambda part: (len(part[0]), part[0]))
        if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
    ]
    final = demo.finalise().final_folder
    slides = list(Presentation(str(final / "steerco-pack.pptx")).slides)
    copies = list(Presentation(str(final / "steerco-pack-send-copy.pptx")).slides)
    assert sum(map(bool, cited)) >= 5
    for slide, copy, labels in zip(slides, copies, cited, strict=True):
        assert all(label in _notes(slide) for label in labels)
        title = slide.shapes.title
        assert title is not None
        sentences = _notes(copy).splitlines()
        silent = title.text_frame.text in {"Read-back", "Appendix"}
        assert len(sentences) in (range(1) if silent else range(1, 4))
        assert _notes(slide).startswith(_notes(copy))


def test_finalising_is_deterministic(tmp_path: Path) -> None:
    first, second = (_fixed(tmp_path / name).finalise() for name in ("one", "two"))
    assert _files(first.final_folder) == _files(second.final_folder)


def test_a_run_without_a_pack_has_no_number_to_justify(tmp_path: Path) -> None:
    started = run_demo_week(week=5, runs_dir=tmp_path)
    command = JustifyNumberCommand(
        run_id=started.record.run_id, location=SUPPORT_LOCATION, value="EUR 1", reason="x"
    )
    with pytest.raises(NoPackDraftError, match="nothing was recorded"):
        justify_number_weekly(command=command, program_id="PRG-ERP", runs_dir=tmp_path)
