"""Edits reach everything readiness can refuse: owners, the cover message, Citations (5.7)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from sample_pack_checks import leak_registry
from sample_pack_draft import sample_cover_message_output, sample_draft
from sample_steerco_pack import CONTEXT, sample_records, sample_state

from delivery_contracts.pack_editor import PackEditOutput, TextChange
from delivery_contracts.signals import Citation, WorkItemCitation
from delivery_copilot.domain.cover_message import PLACEHOLDER_BULLETS
from delivery_copilot.domain.errors import PackEditRejectedError
from delivery_copilot.domain.pack_edit_warnings import edit_warnings
from delivery_copilot.domain.pack_edits import (
    apply_pack_edit,
    editable_blocks,
)
from delivery_copilot.domain.pack_review import PackReviewInputs
from delivery_copilot.domain.pack_versions import EditWarningKind, PackVersion

V1 = PackVersion.from_draft(sample_draft(), 1, sample_cover_message_output())
REVIEW = PackReviewInputs(
    sample_state(), replace(sample_records(), registry=leak_registry()), CONTEXT
)
WI = WorkItemCitation(work_item_id="WI-142")


def _edit(
    location: str, text: str, citations: tuple[Citation, ...] | None = None
) -> PackEditOutput:
    change = TextChange(location=location, new_text=text, citations=citations)
    return PackEditOutput(summary="Clearer", changes=(change,))


def test_an_empty_owner_is_a_block_the_dm_can_fill_in() -> None:
    blocks = {block.location: block.text for block in editable_blocks(V1)}
    assert blocks["decisions[1].owner"] == "[Owner]"
    assert blocks["previous_actions[1].owner"] == "[Owner]"
    assert blocks["decisions[0].owner"] == "Programme sponsor"
    applied = apply_pack_edit(V1, _edit("decisions[1].owner", "Finance lead"))
    assert applied.version.pack.decisions[1].owner == "Finance lead"
    assert applied.changes[0].old == "[Owner]"


def test_the_cover_message_is_edited_with_the_pack_even_when_it_was_never_drafted() -> None:
    applied = apply_pack_edit(V1, _edit("cover_message.approvals", "Nothing to approve"))
    cover = applied.version.cover_message
    assert cover == sample_cover_message_output().model_copy(
        update={"approvals": "Nothing to approve"}
    )
    without = PackVersion.from_draft(sample_draft(), 1)
    cover = apply_pack_edit(
        without, _edit("cover_message.on_plan", "On plan")
    ).version.cover_message
    assert cover == PLACEHOLDER_BULLETS.model_copy(update={"on_plan": "On plan"})


def test_a_claim_gets_new_citations_with_its_text_kept() -> None:
    location = "risks.so_what[0].text"
    text = V1.pack.risks.so_what[0].text
    applied = apply_pack_edit(V1, _edit(location, text, (WI,)))
    assert applied.version.pack.risks.so_what[0].citations == (WI,)
    assert applied.changes[0].citations == ("no Citation", "[WI-142]")
    kept = apply_pack_edit(applied.version, _edit(location, "Escalate"))
    assert kept.version.pack.risks.so_what[0].citations == (WI,)
    with pytest.raises(PackEditRejectedError, match="changes nothing"):
        apply_pack_edit(applied.version, _edit(location, text, (WI,)))


def test_citations_on_anything_but_a_claim_refuse_the_edit() -> None:
    with pytest.raises(PackEditRejectedError, match="only a Claim has Citations"):
        apply_pack_edit(V1, _edit("risks.title", "A new title", (WI,)))


def test_with_the_runs_records_a_changed_block_is_warned_of_every_failed_text_check() -> None:
    unknown = WorkItemCitation(work_item_id="WI-999")
    applied = apply_pack_edit(V1, _edit("risks.so_what[0].text", "Rosalind escalates", (unknown,)))
    check = edit_warnings(applied, REVIEW.registry, REVIEW)
    assert [warning.kind for warning in check.warnings] == [EditWarningKind.TEXT_CHECK] * 2
    assert [failure.result.check for failure in check.failures] == [
        "citations_exist",
        "no_person_named",
    ]
