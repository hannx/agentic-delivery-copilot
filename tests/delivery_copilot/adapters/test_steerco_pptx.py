"""The SteerCo Pack .pptx, re-opened with python-pptx: order, footers, runs, brand (Story 5.2)."""

from __future__ import annotations

import re
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import date
from functools import cache
from io import BytesIO

import pytest
from pptx import Presentation
from pptx.enum.dml import MSO_FILL
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.presentation import Presentation as PresentationFile
from pptx.shapes.base import BaseShape
from pptx.slide import Slide
from pptx.table import _Cell
from pptx.text.text import TextFrame, _Run
from pptx.util import Pt
from sample_steerco_pack import (
    SLIP_CLAIM,
    UNVERIFIED_CLAIM,
    sample_deck,
    sample_pack,
    sample_registry,
    sample_state,
)

from delivery_contracts.steerco_pack import PreviousAction
from delivery_copilot.adapters.steerco_pptx import (
    FOOTER_PAGE_NAME,
    FOOTER_SOURCE_NAME,
    SECTION_NAME,
    TITLE_NAME,
    PptxSteercoRenderer,
)
from delivery_copilot.adapters.steerco_template import SLIDE_HEIGHT, SLIDE_WIDTH
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.steerco_deck import pack_citation_label
from delivery_copilot.domain.steerco_deck_final import final_deck, send_copy
from delivery_copilot.domain.steerco_deck_view import (
    Layout,
    RagChip,
    RunKind,
    SlideKind,
    SlideView,
    SteercoDeck,
    TableBlock,
    TextRun,
)
from delivery_copilot.ports.artifact import PackArtifactPort

BRAND_DENYLIST = ("Office Theme", "Microsoft", "Calibri", "Steve Canny", "python-pptx")
"""Real product, font and person names that must not reach the package."""
SLATE = "5A6472"
RUST = "A84800"
NAVY = "14213A"
ACCENT = "2D5BE3"
BACKGROUND = "FBFAF7"
RULE_GREY = "C2C5C8"
WHITE = "FFFFFF"
STATUS_DOTS = {"On track": "009E73", "At risk": "E69F00", "Off track": "D55E00"}
PALETTE = {NAVY, ACCENT, SLATE, RULE_GREY, BACKGROUND, RUST, *STATUS_DOTS.values()}
DOT = "\N{BLACK CIRCLE} "
FOOTER_SOURCE = re.compile(
    r"^Source: Weekly Run \S+, Program data as of \d{2} [A-Z][a-z]{2} \d{4}$"
)
NO_FOOTER = {SlideKind.COVER, SlideKind.DIVIDER}


def _render(deck: SteercoDeck) -> bytes:
    return PptxSteercoRenderer().render_steerco_pack(deck)


@cache
def _sample_bytes() -> bytes:
    return _render(sample_deck())


def _open(data: bytes) -> PresentationFile:
    return Presentation(BytesIO(data))


def _named(slide: Slide, name: str) -> list[BaseShape]:
    return [shape for shape in slide.shapes if shape.name == name]


def _frame(shape: BaseShape) -> TextFrame:
    assert shape.has_text_frame
    frame: TextFrame = shape.text_frame  # type: ignore[attr-defined]  # checked just above
    return frame


def _title(slide: Slide) -> str:
    [title] = _named(slide, TITLE_NAME)
    return _frame(title).text


def _titles(data: bytes) -> list[str]:
    return [_title(slide) for slide in _open(data).slides]


def _runs(prs: PresentationFile) -> Iterator[_Run]:
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_text_frame:
                for paragraph in shape.text_frame.paragraphs:
                    yield from paragraph.runs
            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        for paragraph in cell.text_frame.paragraphs:
                            yield from paragraph.runs


def _colour(run: _Run) -> str:
    return str(run.font.color.rgb)


# --- order (FR-18) ---


def test_slide_titles_follow_the_deck_order() -> None:
    deck = sample_deck()
    assert _titles(_sample_bytes()) == [slide.title_text for slide in deck.slides]
    assert _titles(_sample_bytes())[-3:] == ["Read-back", "Appendix", "Method and sources"]


def test_with_no_change_requests_the_slide_is_absent() -> None:
    pack = sample_pack()
    titles = _titles(_render(sample_deck(pack.model_copy(update={"change_requests": ()}))))
    assert pack.change_requests_title not in titles
    assert len(titles) == len(sample_deck().slides) - 1


def test_overdue_actions_come_right_after_the_agenda() -> None:
    titles = _titles(_sample_bytes())  # the sample has an overdue action
    assert titles[1:3] == ["Agenda and decisions sought", sample_pack().actions_title]
    done = PreviousAction(description="Done", due_date=date(2026, 11, 1), done=True)
    pack = sample_pack().model_copy(update={"previous_actions": (done,)})
    titles = _titles(_render(sample_deck(pack)))
    assert titles[2] != sample_pack().actions_title
    assert titles[-4] == sample_pack().actions_title


def test_the_read_back_slide_holds_only_its_title_and_footer() -> None:
    prs = _open(_sample_bytes())
    [read_back] = [slide for slide in prs.slides if _title(slide) == "Read-back"]
    names = sorted(shape.name for shape in read_back.shapes)
    assert names == sorted(
        [SECTION_NAME, TITLE_NAME, "Title rule", FOOTER_SOURCE_NAME, FOOTER_PAGE_NAME]
    )


# --- footers (FR-19) ---


def test_every_content_slide_has_source_left_and_page_number_right() -> None:
    deck = sample_deck()
    prs = _open(_sample_bytes())
    for number, (view, slide) in enumerate(zip(deck.slides, prs.slides, strict=True), start=1):
        sources = _named(slide, FOOTER_SOURCE_NAME)
        pages = _named(slide, FOOTER_PAGE_NAME)
        if view.kind in NO_FOOTER:
            assert (sources, pages) == ([], [])
            continue
        [source] = sources
        [page] = pages
        assert FOOTER_SOURCE.match(_frame(source).text)
        assert _frame(page).text == str(number)
        assert source.left < page.left
        for run in (*_frame(source).paragraphs[0].runs, *_frame(page).paragraphs[0].runs):
            assert (run.font.size, _colour(run)) == (Pt(12), SLATE)


# --- runs (FR-20) ---


def test_a_claim_is_followed_by_its_citation_run_in_12_pt_slate() -> None:
    label = pack_citation_label(SLIP_CLAIM.citations)
    assert label == "[WI-142; TR-07-3-U06 \N{MIDDLE DOT} SPK-01]"
    runs = list(_runs(_open(_sample_bytes())))
    citations = [i for i, run in enumerate(runs) if run.text == f" {label}"]
    assert citations
    for index in citations:
        run = runs[index]
        assert (run.font.size, _colour(run)) == (Pt(12), SLATE)
        assert "slipped by" in runs[index - 1].text


def test_an_unverified_claim_is_marked_in_rust_after_its_citation() -> None:
    runs = list(_runs(_open(_sample_bytes())))
    [claim] = [i for i, run in enumerate(runs) if run.text == UNVERIFIED_CLAIM.text]
    assert runs[claim + 1].text == f" {pack_citation_label(UNVERIFIED_CLAIM.citations)}"
    assert runs[claim + 2].text == " [Unverified]"
    assert _colour(runs[claim + 2]) == RUST


def _is_placeholder_mark(run: _Run) -> bool:
    """A dotted blue underline, before the latin font (schema order), and no highlight."""
    properties = run._r.rPr
    assert properties is not None
    tags = [child.tag for child in properties]
    fill = properties.find(qn("a:uFill"))
    return (
        properties.get("u") == "dotted"
        and qn("a:highlight") not in tags
        and tags.index(qn("a:uFill")) < tags.index(qn("a:latin"))
        and fill.find(qn("a:solidFill")).find(qn("a:srgbClr")).get("val") == ACCENT
        and _colour(run) == NAVY
    )


def test_placeholders_are_marked_by_a_dotted_blue_underline_not_a_fill() -> None:
    runs = [run for run in _runs(_open(_sample_bytes())) if run.text == "[Missing figure]"]
    assert runs
    assert all(_is_placeholder_mark(run) for run in runs)


def _runs_by_shape(prs: PresentationFile) -> Iterator[tuple[str, _Run]]:
    for slide in prs.slides:
        for shape in slide.shapes:
            frames = [_frame(shape)] if shape.has_text_frame else []
            if shape.has_table:
                rows = shape.table.rows
                frames += [cell.text_frame for row in rows for cell in row.cells]
            for frame in frames:
                for paragraph in frame.paragraphs:
                    yield from ((shape.name, run) for run in paragraph.runs)


def test_titles_are_georgia_every_other_run_arial_and_none_under_12_pt() -> None:
    found = list(_runs_by_shape(_open(_sample_bytes())))
    assert {name for name, _ in found} >= {TITLE_NAME, SECTION_NAME, "Table", "Box"}
    for name, run in found:
        font = "Georgia" if name == TITLE_NAME else "Arial"
        assert run.font.name == font, run.text
        assert run.font.size is not None
        assert run.font.size >= Pt(12), run.text


def _slide_parts(data: bytes) -> dict[str, str]:
    return {
        name: xml
        for name, xml in _xml_parts(data).items()
        if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
    }


@pytest.mark.parametrize("version", [lambda deck: deck, final_deck, send_copy])
def test_every_slide_colour_is_from_the_palette_and_status_colours_only_on_dots(
    version: Callable[[SteercoDeck], SteercoDeck],
) -> None:
    data = _render(version(sample_deck()))
    divider = next(
        i for i, view in enumerate(sample_deck().slides, 1) if view.kind is SlideKind.DIVIDER
    )
    for name, xml in _slide_parts(data).items():
        allowed = PALETTE | ({WHITE} if name == f"ppt/slides/slide{divider}.xml" else set())
        assert set(re.findall(r'srgbClr val="([0-9A-F]{6})"', xml)) <= allowed, name
    for run in _runs(_open(data)):
        if _colour(run) in STATUS_DOTS.values():
            assert run.text == DOT, run.text


def _status_cells(prs: PresentationFile) -> Iterator[list[_Run]]:
    for slide in prs.slides:
        for shape in slide.shapes:
            if shape.has_table:
                for row in shape.table.rows:
                    for cell in row.cells:
                        runs = cell.text_frame.paragraphs[0].runs
                        if runs and runs[0].text == DOT:
                            yield runs


def test_a_status_is_a_coloured_dot_beside_its_words_in_navy() -> None:
    seen: dict[str, str] = {}
    for dot, words, *_ in _status_cells(_open(_sample_bytes())):
        assert _colour(words) == NAVY
        seen.setdefault(words.text, _colour(dot))
    assert seen == STATUS_DOTS


def test_a_status_with_no_colour_has_no_dot() -> None:
    table = TableBlock(("Status",), ((RagChip("Cannot assess", None, ()),),), (1,))
    view = SlideView(
        SlideKind.EXECUTIVE_SUMMARY, Layout.TABLE, (TextRun(RunKind.TEXT, "T"),), table=table
    )
    [runs] = [
        cell.text_frame.paragraphs[0].runs
        for slide in _open(_render(SteercoDeck(title="Edge", slides=(view,)))).slides
        for shape in slide.shapes
        if shape.has_table
        for row in list(shape.table.rows)[1:]
        for cell in row.cells
    ]
    assert [run.text for run in runs] == ["Cannot assess"]
    assert _colour(runs[0]) == NAVY


def test_an_overridden_status_shows_the_copilot_original_as_a_review_note() -> None:
    runs = list(_runs(_open(_sample_bytes())))
    [red] = [i for i, run in enumerate(runs) if run.text == "Off track"]
    assert runs[red + 1].text == " [Copilot: At risk]"
    assert (runs[red + 1].font.size, _colour(runs[red + 1])) == (Pt(12), SLATE)


def test_a_false_positive_risk_is_not_in_the_deck() -> None:
    text = " ".join(run.text for run in _runs(_open(_sample_bytes())))
    assert "Duplicate supplier records" not in text
    assert "Vendor API delivery late" in text


# --- every number from a fact or the effective state (G-8) ---

_RECORD_ID = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b")
_DATE = re.compile(r"\b\d{2} [A-Z][a-z]{2} \d{4}\b")
_FOOTERS = {FOOTER_SOURCE_NAME, FOOTER_PAGE_NAME}


def test_every_displayed_number_is_a_fact_or_an_effective_value() -> None:
    registry, state = sample_registry(), sample_state()
    allowed = sorted(
        {resolve_fact(registry, fact.fact_id).text for fact in registry}
        | {entry.value for entry in state.items}
        | {entry.item.original for entry in state.items},
        key=len,
        reverse=True,
    )
    prs = _open(_sample_bytes())
    for slide in list(prs.slides)[1:]:  # the cover shows the meeting date and week
        for shape in slide.shapes:
            if shape.name in _FOOTERS:
                continue
            texts: list[str] = []
            if shape.has_text_frame:
                texts.append(shape.text_frame.text)
            if shape.has_table:
                rows = shape.table.rows
                texts.extend(cell.text_frame.text for row in rows for cell in row.cells)
            for text in texts:
                rest = _RECORD_ID.sub(" ", _DATE.sub(" ", text))
                for value in allowed:
                    rest = rest.replace(value, " ")
                assert not re.search(r"\d", rest), text


# --- package: size, brand, determinism ---


def test_the_deck_is_16_by_9() -> None:
    prs = _open(_sample_bytes())
    assert (prs.slide_width, prs.slide_height) == (SLIDE_WIDTH, SLIDE_HEIGHT)


def _xml_parts(data: bytes) -> dict[str, str]:
    with zipfile.ZipFile(BytesIO(data)) as package:
        return {
            name: package.read(name).decode()
            for name in package.namelist()
            if name.endswith((".xml", ".rels"))
        }


@pytest.mark.parametrize("term", BRAND_DENYLIST)
def test_no_real_brand_term_is_in_any_xml_part(term: str) -> None:
    found = [name for name, xml in _xml_parts(_sample_bytes()).items() if term in xml]
    assert found == []


def test_the_wordmark_is_on_the_cover_only() -> None:
    found = [name for name, xml in _xml_parts(_sample_bytes()).items() if "QUILLMERE" in xml]
    assert found == ["ppt/slides/slide1.xml"]


def test_the_same_deck_gives_the_same_bytes() -> None:
    assert _render(sample_deck()) == _sample_bytes()


def test_every_package_entry_has_the_fixed_time() -> None:
    with zipfile.ZipFile(BytesIO(_sample_bytes())) as package:
        assert {entry.date_time for entry in package.infolist()} == {(1980, 1, 1, 0, 0, 0)}


# --- edge layouts ---


def test_a_placeholder_in_a_title_is_marked() -> None:
    view = SlideView(
        SlideKind.BENEFITS,
        Layout.TEXT,
        (TextRun(RunKind.TEXT, "Savings are "), TextRun(RunKind.PLACEHOLDER, "[Missing figure]")),
    )
    prs = _open(_render(SteercoDeck(title="Edge", slides=(view,))))
    [slide] = prs.slides
    [title] = _named(slide, TITLE_NAME)
    runs = _frame(title).paragraphs[0].runs
    assert [run.text for run in runs] == ["Savings are ", "[Missing figure]"]
    assert _is_placeholder_mark(runs[1])
    assert runs[0].font.size == Pt(24)


@pytest.mark.parametrize("layout", [layout for layout in Layout if layout is not Layout.COVER])
def test_a_layout_with_empty_blocks_still_renders(layout: Layout) -> None:
    view = SlideView(SlideKind.APPENDIX, layout, (TextRun(RunKind.TEXT, "Empty"),))
    prs = _open(_render(SteercoDeck(title="Edge", slides=(view,))))
    [slide] = prs.slides
    assert _title(slide) == "Empty"
    assert _named(slide, FOOTER_SOURCE_NAME) == []


# --- review fixes: literal order, boxes, cover, port ---

SAMPLE_TITLES = [
    "Steering Committee: Synthetic ERP Programme",
    "Agenda and decisions sought",
    "One previous action is overdue",  # moved: the sample has an overdue action
    "Migration is 1.5000 weeks behind but go-live holds",
    "Two decisions are needed to protect the cutover",
    "Approving a third migration rehearsal protects the go-live date",
    "The extra export format needs a scope decision",
    "One Milestone is behind baseline and now Red",
    "Contract value is EUR 2,400,000.00 with approved CRs added",
    "The vendor API delivery is the top Risk this week",
    "One CR Candidate waits for the DM's decision",
    "Benefits tracking starts after go-live",
    "Read-back",
    "Appendix",
    "Method and sources",
]


def test_the_sample_titles_are_rendered_in_fr18_order() -> None:
    assert _titles(_sample_bytes()) == SAMPLE_TITLES


def test_a_box_holds_its_heading_then_bulleted_claims_with_citation_runs() -> None:
    agenda = _open(_sample_bytes()).slides[1]
    [box] = _named(agenda, "Box")
    heading, *claims = _frame(box).paragraphs
    assert heading.text == "Decisions sought"
    assert heading.runs[0].font.bold
    assert len(claims) == len(sample_pack().decisions) == 2
    for paragraph, decision in zip(claims, sample_pack().decisions, strict=True):
        properties = paragraph._p.pPr
        assert properties is not None
        assert properties.find(qn("a:buChar")) is not None
        text_run, citation = paragraph.runs
        assert text_run.text == decision.question.text
        assert citation.text == f" {pack_citation_label(decision.question.citations)}"
        assert (citation.font.size, _colour(citation)) == (Pt(12), SLATE)


def test_the_cover_shows_its_line_and_the_review_tag() -> None:
    cover = _open(_sample_bytes()).slides[0]
    [line] = _named(cover, "Cover line")
    assert _frame(line).text == "02 Dec 2026 \N{MIDDLE DOT} Reporting week 5"
    [tag] = _named(cover, "Review tag")
    assert _frame(tag).text == "DRAFT FOR REVIEW"
    assert tag.fill.type == MSO_FILL.BACKGROUND  # type: ignore[attr-defined]  # an autoshape
    assert str(tag.line.color.rgb) == ACCENT  # type: ignore[attr-defined]  # an autoshape
    assert tag.line.width == Pt(1)  # type: ignore[attr-defined]  # an autoshape
    [marking] = _named(cover, "Cover marking")
    assert _frame(marking).text == "Confidential \N{MIDDLE DOT} Pre-read"
    [bar] = _named(cover, "Cover bar")
    assert str(bar.fill.fore_color.rgb) == ACCENT  # type: ignore[attr-defined]  # an autoshape
    [mark] = _named(cover, "Wordmark")
    assert _colour(_frame(mark).paragraphs[0].runs[0]) == ACCENT


def test_backgrounds_are_warm_white_and_the_divider_navy_with_a_white_title() -> None:
    deck = sample_deck()
    for view, slide in zip(deck.slides, _open(_sample_bytes()).slides, strict=True):
        colour = NAVY if view.kind is SlideKind.DIVIDER else BACKGROUND
        assert str(slide.background.fill.fore_color.rgb) == colour
    divider = _open(_sample_bytes()).slides[[v.kind for v in deck.slides].index(SlideKind.DIVIDER)]
    [title] = _named(divider, TITLE_NAME)
    assert {_colour(run) for run in _frame(title).paragraphs[0].runs} == {WHITE}


def test_every_content_slide_has_its_section_label_in_blue_capitals_in_one_place() -> None:
    deck = sample_deck()
    places = set()
    for view, slide in zip(deck.slides, _open(_sample_bytes()).slides, strict=True):
        labels = _named(slide, SECTION_NAME)
        if view.section is None:
            assert labels == []
            continue
        [label] = labels
        places.add((label.left, label.top, label.width, label.height))
        [run] = _frame(label).paragraphs[0].runs
        assert run.text == view.section
        assert _colour(run) == ACCENT
        assert run._r.rPr is not None
        assert run._r.rPr.get("cap") == "all"
        [title] = _named(slide, TITLE_NAME)
        assert label.top < title.top
    assert len(places) == 1


def _cell_lines(cell: _Cell) -> dict[str, str | None]:
    """Each side's line colour; None for a side with no line."""
    properties = cell._tc.tcPr
    assert properties is not None
    lines: dict[str, str | None] = {}
    for side in ("lnL", "lnR", "lnT", "lnB"):
        line = properties.find(qn(f"a:{side}"))
        colour = None if line is None else line.find(f"{qn('a:solidFill')}/{qn('a:srgbClr')}")
        lines[side] = None if colour is None else colour.get("val")
    return lines


def test_tables_have_no_fills_no_vertical_lines_and_slate_capital_headers() -> None:
    budget_index = [v.kind for v in sample_deck().slides].index(SlideKind.BUDGET)
    tables = [
        shape.table
        for slide in _open(_sample_bytes()).slides
        for shape in slide.shapes
        if shape.has_table
    ]
    assert tables
    for table in tables:
        for row_index, row in enumerate(table.rows):
            for cell in row.cells:
                assert cell._tc.tcPr.find(qn("a:noFill")) is not None
                lines = _cell_lines(cell)
                assert (lines["lnL"], lines["lnR"]) == (None, None)
                if row_index == 0:
                    assert (lines["lnT"], lines["lnB"]) == (None, NAVY)
                    for run in cell.text_frame.paragraphs[0].runs:
                        assert _colour(run) == SLATE
                        assert run._r.rPr.get("cap") == "all"
                else:
                    top = NAVY if row_index == 1 else RULE_GREY
                    assert (lines["lnT"], lines["lnB"]) == (top, RULE_GREY)
    budget = _open(_sample_bytes()).slides[budget_index]
    [frame] = [shape for shape in budget.shapes if shape.has_table]
    for row in frame.table.rows:
        alignments = [cell.text_frame.paragraphs[0].alignment for cell in row.cells]
        assert alignments[1] == PP_ALIGN.RIGHT
        assert alignments[0] != PP_ALIGN.RIGHT


def test_bullets_are_blue_and_the_draft_recommendation_heading_is_blue() -> None:
    slides = _open(_sample_bytes()).slides
    agenda = slides[1]
    [body] = _named(agenda, "Body")
    for paragraph in _frame(body).paragraphs:
        assert paragraph._p.pPr is not None
        colour = paragraph._p.pPr.find(f"{qn('a:buClr')}/{qn('a:srgbClr')}")
        assert colour.get("val") == ACCENT
    kinds = [v.kind for v in sample_deck().slides]
    detail = slides[kinds.index(SlideKind.DECISION_DETAIL)]
    [box] = _named(detail, "Box")
    heading = _frame(box).paragraphs[0]
    assert heading.text == "Draft recommendation"
    assert _colour(heading.runs[0]) == ACCENT
    [so_what] = _named(slides[kinds.index(SlideKind.MILESTONES)], "Box")
    assert _colour(_frame(so_what).paragraphs[0].runs[0]) == NAVY


def test_the_renderer_is_a_pack_artifact_port() -> None:
    renderer: PackArtifactPort = PptxSteercoRenderer()
    assert _open(renderer.render_steerco_pack(sample_deck())).slides


def test_speaker_notes_are_written_on_the_fictional_template_and_stay_deterministic() -> None:
    deck = sample_deck()
    noted = replace(
        deck, slides=(replace(deck.slides[0], notes=("One.", "Two.")), *deck.slides[1:])
    )
    data = PptxSteercoRenderer().render_steerco_pack(noted)
    assert data == PptxSteercoRenderer().render_steerco_pack(noted)
    slides = list(Presentation(BytesIO(data)).slides)
    frame = slides[0].notes_slide.notes_text_frame
    assert frame is not None
    assert [paragraph.text for paragraph in frame.paragraphs] == ["One.", "Two."]
    assert [slide.has_notes_slide for slide in slides].count(True) == 1
    with zipfile.ZipFile(BytesIO(data)) as package:
        parts = {n: package.read(n).decode() for n in package.namelist() if n.endswith(".xml")}
    assert not [n for n, xml in parts.items() for term in BRAND_DENYLIST if term in xml]
    assert "10/17/16" not in parts["ppt/notesMasters/notesMaster1.xml"]
