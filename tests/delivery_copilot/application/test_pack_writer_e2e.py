"""End to end: a fake Pack writer's draft through build_deck and the pptx renderer (5.3)."""

from __future__ import annotations

from io import BytesIO

import anyio
import pytest
from pptx import Presentation
from pptx.slide import Slide
from sample_pack_draft import sample_core_output, sample_inputs, sample_rest_output
from sample_steerco_pack import CONTEXT, sample_claims, sample_registry, sample_state

from delivery_contracts.model_roles import AgentRole
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.steerco_pptx import TITLE_NAME, PptxSteercoRenderer
from delivery_copilot.application.pack_writer import write_steerco_pack
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.pack_draft import (
    ACTIONS_TITLE_PLACEHOLDER,
    APPENDIX_TITLE_PLACEHOLDER,
    BENEFITS_TITLE_PLACEHOLDER,
    BUDGET_TITLE_PLACEHOLDER,
    PackDraft,
)
from delivery_copilot.domain.steerco_deck import build_deck


def _draft(*, core_only: bool) -> PackDraft:
    outputs = [sample_core_output(), sample_rest_output()]
    llm = FakeLLM({AgentRole.PACK_WRITER: outputs})

    async def write() -> PackDraft:
        return await write_steerco_pack(llm, sample_inputs(), core_only=core_only)

    return anyio.run(write)


def _slides(draft: PackDraft) -> list[Slide]:
    deck = build_deck(draft.pack, sample_registry(), sample_state(), sample_claims(), CONTEXT)
    data = PptxSteercoRenderer().render_steerco_pack(deck)
    return list(Presentation(BytesIO(data)).slides)


def _title(slide: Slide) -> str:
    [shape] = [shape for shape in slide.shapes if shape.name == TITLE_NAME]
    return str(shape.text_frame.text)  # type: ignore[attr-defined]  # a title has a frame


def _text(slide: Slide) -> str:
    parts: list[str] = []
    for shape in slide.shapes:
        if shape.has_text_frame:
            parts.append(shape.text_frame.text)  # type: ignore[attr-defined]  # checked above
        if shape.has_table:
            table = shape.table  # type: ignore[attr-defined]  # checked above
            parts.extend(cell.text for row in table.rows for cell in row.cells)
    return "\n".join(parts)


def _value(fact_id: str) -> str:
    return resolve_fact(sample_registry(), fact_id).text


def test_the_drafted_pack_reopens_with_fr18_titles_in_order_and_values_resolved() -> None:
    core, rest = sample_core_output(), sample_rest_output()
    slip = _value("schedule_variance_time.ms_03")
    contract = _value("contract_value.total")
    titles = [_title(slide) for slide in _slides(_draft(core_only=False))]
    assert titles == [
        "Steering Committee: Synthetic ERP Programme",
        "Agenda and decisions sought",
        rest.actions_title,  # an overdue previous action moves the slide up
        f"Migration is {slip} behind but go-live holds",
        core.decisions_title,
        core.decisions[0].title,
        core.decisions[1].title,
        core.milestones.title,
        f"Contract value is {contract} with approved CRs added",
        core.risks.title,
        core.change_requests_title,
        BENEFITS_TITLE_PLACEHOLDER,
        "Read-back",
        "Appendix",
        rest.appendix.title,
    ]


def test_the_drafted_pack_shows_fact_values_placeholders_and_previous_actions() -> None:
    slides = {_title(slide): _text(slide) for slide in _slides(_draft(core_only=False))}
    text = "\n".join(slides.values())
    assert "[[fact:" not in text
    assert _value("approved_change_requests.total") in text
    assert "[€__]" in text
    assert "[Owner]" in text
    actions = slides[sample_rest_output().actions_title]
    assert "Sign off the data cleansing rules" in actions
    assert "Overdue" in actions


@pytest.mark.parametrize(
    "placeholder",
    [BUDGET_TITLE_PLACEHOLDER, ACTIONS_TITLE_PLACEHOLDER, APPENDIX_TITLE_PLACEHOLDER],
)
def test_a_core_only_draft_still_renders_with_the_cut_slides_as_placeholders(
    placeholder: str,
) -> None:
    titles = [_title(slide) for slide in _slides(_draft(core_only=True))]
    assert placeholder in titles
    assert sample_core_output().risks.title in titles
