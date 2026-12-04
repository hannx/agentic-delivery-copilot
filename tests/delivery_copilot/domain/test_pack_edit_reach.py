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


def _unknown_risk() -> PackVersion:
    rows = (V1.pack.risks.rows[0].model_copy(update={"risk_id": "SIG-009-009"}),)
    risks = V1.pack.risks.model_copy(update={"rows": rows})
    return V1.next_version(V1.pack.model_copy(update={"risks": risks}), V1.slide_notes)


def test_an_id_that_is_no_review_item_can_be_changed_to_a_valid_one() -> None:
    version, where = _unknown_risk(), "risks.rows[0].risk_id"
    [unknown] = REVIEW.unknown_ids(version)
    assert (unknown.location, unknown.valid) == (where, ("SIG-004-001",))  # none dismissed
    applied = apply_pack_edit(version, _edit(where, "SIG-004-001"), (unknown,))
    assert applied.version.pack.risks.rows[0].risk_id == "SIG-004-001"
    assert REVIEW.unknown_ids(applied.version) == ()
    with pytest.raises(PackEditRejectedError, match="SIG-004-001"):
        apply_pack_edit(version, _edit(where, "SIG-005-003"), (unknown,))
    with pytest.raises(PackEditRejectedError, match="names no client text"):
        apply_pack_edit(V1, _edit(where, "SIG-004-001"))  # a known ID is not editable


def test_valid_ids_are_of_the_fields_own_kind() -> None:
    pack = V1.pack
    changes = (
        pack.change_requests[0].model_copy(update={"change_request_id": "SIG-009-009"}),
        pack.change_requests[1].model_copy(update={"change_request_id": "CR-999"}),
    )
    milestone = pack.milestones.rows[0].model_copy(update={"milestone_id": "MS-99"})
    summary = pack.executive_summary.model_copy(update={"rag_subject_ids": ("WS-INT", "WS-99")})
    version = V1.next_version(
        pack.model_copy(
            update={
                "executive_summary": summary,
                "milestones": pack.milestones.model_copy(update={"rows": (milestone,)}),
                "change_requests": changes,
            }
        ),
        (),
    )
    assert [(u.location, u.valid) for u in REVIEW.unknown_ids(version)] == [
        ("executive_summary.rag_subject_ids[1]", ("WS-FIN", "WS-TST", "MS-03", "MS-04")),
        ("milestones.rows[0].milestone_id", ("MS-03", "MS-04")),
        ("change_requests[0].change_request_id", ("SIG-005-002",)),
        ("change_requests[1].change_request_id", ("CR-007",)),
    ]
