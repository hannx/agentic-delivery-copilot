"""Tests for the SteerCo Pack pptx adapter: the deck re-opens and matches its view (FR-18-20)."""

from __future__ import annotations

import io
import zipfile
from xml.dom import minidom

import pytest
from pptx import Presentation
from pptx.presentation import Presentation as PresentationType
from pptx.shapes.autoshape import Shape
from pptx.shapes.base import BaseShape
from pptx.shapes.graphfrm import GraphicFrame
from pptx.slide import Slide
from pptx.util import Emu
from sample_pack import sample_pack, sample_registry, sample_review

from delivery_contracts.pack_style import PackStyle
from delivery_copilot.adapters import pptx_theme as theme
from delivery_copilot.adapters.pack_pptx import PptxPackRenderer
from delivery_copilot.domain.overrides import effective_state
from delivery_copilot.domain.pack import PackText, PackVariant, RiskRow, SlideKind
from delivery_copilot.domain.pack_layouts import PackView, TableLayout
from delivery_copilot.domain.pack_view import build_pack_view
from delivery_copilot.ports.artifact import PackArtifactPort

DEFAULT = PackStyle()


def _view(variant: PackVariant = PackVariant.REVIEW) -> PackView:
    return build_pack_view(
        sample_pack(), sample_registry(), effective_state(sample_review()), variant
    )


def _deck(variant: PackVariant = PackVariant.REVIEW) -> PresentationType:
    return Presentation(io.BytesIO(PptxPackRenderer().render_pack(_view(variant))))


def _texts(slide: Slide) -> list[str]:
    texts = [str(shape.text_frame.text) for shape in slide.shapes if isinstance(shape, Shape)]
    for shape in slide.shapes:
        if isinstance(shape, GraphicFrame) and shape.has_table:
            texts += [cell.text for row in shape.table.rows for cell in row.cells]
    return texts


def _named(slide: Slide, name: str) -> BaseShape:
    return next(shape for shape in slide.shapes if shape.name == name)


def _frame_text(slide: Slide, name: str) -> str:
    shape = _named(slide, name)
    assert isinstance(shape, Shape)
    return str(shape.text_frame.text)


def test_renderer_satisfies_the_port() -> None:
    renderer: PackArtifactPort = PptxPackRenderer()
    assert renderer.render_pack(_view())


def test_deck_is_16_by_9_with_one_slide_per_view_slide() -> None:
    deck = _deck()
    assert (deck.slide_width, deck.slide_height) == (theme.SLIDE_WIDTH, theme.SLIDE_HEIGHT)
    assert len(deck.slides) == len(_view().slides) == 14


def _slide_of(
    deck: PresentationType, kind: SlideKind, variant: PackVariant = PackVariant.REVIEW
) -> Slide:
    index = next(i for i, s in enumerate(_view(variant).slides) if s.kind is kind)
    slide: Slide = deck.slides[index]
    return slide


def test_titles_follow_the_view_in_order() -> None:
    deck, view = _deck(), _view()
    titles = [_frame_text(slide, "Title") for slide in deck.slides]
    assert all(
        shown.startswith(slide.title.text) for shown, slide in zip(titles, view.slides, strict=True)
    )


def test_every_slide_but_the_cover_has_footer_and_page_number() -> None:
    slides = list(_deck().slides)
    assert "Footer" not in [shape.name for shape in slides[0].shapes]
    for number, slide in enumerate(slides[1:], start=2):
        assert _frame_text(slide, "Footer").startswith("Source: Weekly Run, week 10")
        assert _frame_text(slide, "Page number") == str(number)


def test_every_shape_lies_inside_the_slide() -> None:
    deck = _deck()
    assert deck.slide_width is not None
    assert deck.slide_height is not None
    for slide in deck.slides:
        for shape in slide.shapes:
            assert shape.left >= 0
            assert shape.top >= 0
            assert Emu(shape.left + shape.width) <= deck.slide_width, shape.name
            assert Emu(shape.top + shape.height) <= deck.slide_height, shape.name


def test_review_deck_shows_citations_and_final_deck_shows_none() -> None:
    review = [text for slide in _deck().slides for text in _texts(slide)]
    final = [text for slide in _deck(PackVariant.FINAL).slides for text in _texts(slide)]
    assert any("Work Item WI-0412" in text for text in review)
    assert not any("WI-0412" in text or "fact uat" in text for text in final)


def test_rag_dots_use_the_status_colours() -> None:
    deck = _deck()
    summary = _slide_of(deck, SlideKind.EXECUTIVE_SUMMARY)
    dots = [shape for shape in summary.shapes if shape.name.startswith("RAG ")]
    colours = [str(dot.fill.fore_color.rgb) for dot in dots if isinstance(dot, Shape)]
    assert colours == [DEFAULT.rag.green, DEFAULT.rag.amber, DEFAULT.rag.red]


def test_titles_use_the_title_font_and_body_text_the_body_font() -> None:
    slide = _slide_of(_deck(), SlideKind.EXECUTIVE_SUMMARY)
    title, footer = _named(slide, "Title"), _named(slide, "Footer")
    assert isinstance(title, Shape)
    assert isinstance(footer, Shape)
    title_run = title.text_frame.paragraphs[0].runs[0]
    footer_run = footer.text_frame.paragraphs[0].runs[0]
    assert title_run.font.name == DEFAULT.fonts.title
    assert footer_run.font.name == DEFAULT.fonts.body


def test_recommended_option_is_marked_on_the_decision_detail() -> None:
    view = _view()
    index = next(i for i, s in enumerate(view.slides) if s.kind is SlideKind.DECISION_DETAIL)
    texts = _texts(_deck().slides[index])
    assert "Draft recommendation" in texts


@pytest.mark.parametrize("variant", list(PackVariant))
def test_package_parts_are_well_formed_and_the_deck_saves_again(variant: PackVariant) -> None:
    data = PptxPackRenderer().render_pack(_view(variant))
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        assert package.testzip() is None
        for name in package.namelist():
            if name.endswith((".xml", ".rels")):
                minidom.parseString(package.read(name))  # noqa: S318 - our own output
    again = io.BytesIO()
    Presentation(io.BytesIO(data)).save(again)
    assert len(Presentation(io.BytesIO(again.getvalue())).slides) == 14


def test_rag_is_shown_as_dot_and_word_in_tables_and_cards() -> None:
    deck = _deck()
    summary = _slide_of(deck, SlideKind.EXECUTIVE_SUMMARY)
    assert [_frame_text(summary, f"Card status {n}") for n in range(3)] == ["Green", "Amber", "Red"]
    milestones = _slide_of(deck, SlideKind.MILESTONES)
    table = _named(milestones, "Table")
    assert isinstance(table, GraphicFrame)
    cells = [table.table.cell(row, 3) for row in range(1, 4)]
    assert [cell.text for cell in cells] == [
        "\N{BLACK CIRCLE} Green",
        "\N{BLACK CIRCLE} Amber",
        "\N{BLACK CIRCLE} Cannot assess",
    ]
    dots = [str(cell.text_frame.paragraphs[0].runs[0].font.color.rgb) for cell in cells]
    assert dots == [DEFAULT.rag.green, DEFAULT.rag.amber, DEFAULT.rag.cannot_assess]


def test_continuation_slides_render_with_title_footer_and_page_number() -> None:
    pack = sample_pack()
    rows = tuple(
        RiskRow(
            risk=PackText(text=f"Risk {n}"),
            owner="[Owner]",
            rating="Low",
            ask=PackText(text="For awareness"),
        )
        for n in range(9)
    )
    long_pack = pack.model_copy(update={"risks": pack.risks.model_copy(update={"rows": rows})})
    view = build_pack_view(
        long_pack, sample_registry(), effective_state(sample_review()), PackVariant.REVIEW
    )
    deck = Presentation(io.BytesIO(PptxPackRenderer().render_pack(view)))
    index = [i for i, s in enumerate(view.slides) if s.kind is SlideKind.RISKS][1]
    slide = deck.slides[index]
    assert _frame_text(slide, "Title") == "3 critical dependencies (cont.)"
    assert _frame_text(slide, "Page number") == str(index + 1)
    assert _frame_text(slide, "Footer").startswith("Source:")


def test_table_rows_are_as_tall_as_the_view_budgeted() -> None:
    pack = sample_pack()
    row = RiskRow(
        risk=PackText(text=" ".join(["word"] * 40)),
        owner="[Owner]",
        rating="Low",
        ask=PackText(text="Ask"),
    )
    long_pack = pack.model_copy(update={"risks": pack.risks.model_copy(update={"rows": (row,)})})
    view = build_pack_view(
        long_pack, sample_registry(), effective_state(sample_review()), PackVariant.REVIEW
    )
    index = next(i for i, s in enumerate(view.slides) if s.kind is SlideKind.RISKS)
    layout = view.slides[index].layout
    assert isinstance(layout, TableLayout)
    deck = Presentation(io.BytesIO(PptxPackRenderer().render_pack(view)))
    table = _named(deck.slides[index], "Table")
    assert isinstance(table, GraphicFrame)
    assert table.table.rows[1].height == theme.row_height(layout.row_lines[0])
    assert layout.row_lines[0] > 1


def test_the_recommended_option_has_the_thicker_accent_rule() -> None:
    detail = _slide_of(_deck(), SlideKind.DECISION_DETAIL)
    rules = [_named(detail, f"Option rule {n}") for n in range(3)]
    assert [rule.height for rule in rules] == [theme.RULE_THIN, theme.RULE_THICK, theme.RULE_THIN]


@pytest.mark.parametrize("variant", list(PackVariant))
def test_no_shape_has_a_shadow_or_a_theme_effect(variant: PackVariant) -> None:
    for slide in _deck(variant).slides:
        xml = bytes(slide.part.blob).decode()
        assert "<p:style" not in xml
        assert "effectRef" not in xml
        assert "Shdw" not in xml


def _styled_deck(style: PackStyle) -> PresentationType:
    return Presentation(io.BytesIO(PptxPackRenderer(style).render_pack(_view())))


def test_a_style_sets_fonts_colours_brand_and_rag_colours() -> None:
    style = PackStyle.model_validate(
        {
            "brand": "Harbor & Finch Consulting",
            "fonts": {"title": "Cambria", "body": "Calibri"},
            "colours": {"primary": "123B3A", "accent": "00777A", "accent_light": "9FD3C7"},
            "rag": {"green": "1B7F3A"},
        }
    )
    deck = _styled_deck(style)
    cover = deck.slides[0]
    background = _named(cover, "Background")
    assert isinstance(background, Shape)
    assert str(background.fill.fore_color.rgb) == "123B3A"
    assert _frame_text(cover, "Brand") == "HARBOR & FINCH CONSULTING"
    summary = _slide_of(deck, SlideKind.EXECUTIVE_SUMMARY)
    title = _named(summary, "Title")
    footer = _named(summary, "Footer")
    assert isinstance(title, Shape)
    assert isinstance(footer, Shape)
    title_run = title.text_frame.paragraphs[0].runs[0]
    assert (title_run.font.name, str(title_run.font.color.rgb)) == ("Cambria", "123B3A")
    assert footer.text_frame.paragraphs[0].runs[0].font.name == "Calibri"
    dot = _named(summary, "RAG 0")
    assert isinstance(dot, Shape)
    assert str(dot.fill.fore_color.rgb) == "1B7F3A"


def test_content_slides_use_the_style_background() -> None:
    style = PackStyle.model_validate({"colours": {"background": "FAF8F2"}})
    slide = _slide_of(_styled_deck(style), SlideKind.AGENDA)
    assert str(slide.background.fill.fore_color.rgb) == "FAF8F2"


ALL_CHANGED = PackStyle.model_validate(
    {
        "brand": "",
        "colours": {
            "primary": "123B3A",
            "accent": "00666A",
            "accent_light": "9FD3C7",
            "text": "1A1A1A",
            "muted": "5E5E5E",
            "rule": "C8C8C8",
            "table_header": "EEF5F4",
            "background": "FCFCFA",
            "cover_text": "F7F7F0",
        },
    }
)


def _run_colour(slide: Slide, name: str, paragraph: int = 0) -> str:
    shape = _named(slide, name)
    assert isinstance(shape, Shape)
    return str(shape.text_frame.paragraphs[paragraph].runs[0].font.color.rgb)


def _fill(slide: Slide, name: str) -> str:
    shape = _named(slide, name)
    assert isinstance(shape, Shape)
    return str(shape.fill.fore_color.rgb)


def _table_fills(slide: Slide) -> tuple[str, str]:
    frame = _named(slide, "Table")
    assert isinstance(frame, GraphicFrame)
    table = frame.table
    return str(table.cell(0, 0).fill.fore_color.rgb), str(table.cell(1, 0).fill.fore_color.rgb)


def test_every_style_colour_reaches_the_shapes_that_use_it() -> None:
    deck = _styled_deck(ALL_CHANGED)
    colours = ALL_CHANGED.colours
    cover = deck.slides[0]
    assert _run_colour(cover, "Title") == colours.cover_text
    assert _run_colour(cover, "Subtitle") == colours.accent_light
    assert _run_colour(cover, "Subtitle", paragraph=1) == colours.cover_text
    summary = _slide_of(deck, SlideKind.EXECUTIVE_SUMMARY)
    assert _run_colour(summary, "Section") == colours.accent
    assert _run_colour(summary, "Footer") == colours.muted
    assert _fill(summary, "Card rule 0") == colours.rule
    assert _fill(summary, "Rule") == colours.primary
    decision = _slide_of(deck, SlideKind.DECISION_DETAIL)
    recommended = next(
        shape.name for shape in decision.shapes if shape.name.startswith("Option tag ")
    ).replace("tag", "rule")
    assert _fill(decision, recommended) == colours.accent
    assert _fill(decision, "Ask rule") == colours.accent
    milestones = _slide_of(deck, SlideKind.MILESTONES)
    assert _table_fills(milestones) == (colours.table_header, colours.background)


def test_an_empty_brand_leaves_the_cover_without_one() -> None:
    cover = _styled_deck(ALL_CHANGED).slides[0]
    assert all(shape.name != "Brand" for shape in cover.shapes)


def test_tables_have_no_built_in_style_grid() -> None:
    no_style_no_grid = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
    milestones = _slide_of(_deck(), SlideKind.MILESTONES)
    xml = bytes(milestones.part.blob).decode()
    assert f"<a:tableStyleId>{no_style_no_grid}</a:tableStyleId>" in xml


def test_the_default_renderer_uses_the_default_style() -> None:
    plain = _deck()
    styled = _styled_deck(PackStyle())
    for left, right in zip(plain.slides, styled.slides, strict=True):
        assert bytes(left.part.blob) == bytes(right.part.blob)
