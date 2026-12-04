"""Pack versions and the edit log: what a version holds, the counts it gives (FR-26, SM-7)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from pydantic import ValidationError
from sample_pack_draft import sample_cover_message_output, sample_draft
from sample_steerco_pack import sample_registry, sample_state

from delivery_copilot.domain.pack_draft import SlideKey
from delivery_copilot.domain.pack_versions import (
    FIRST_DRAFT_SUMMARY,
    EditWarningKind,
    PackEditEntry,
    PackEditLog,
    PackVersion,
    first_version_entry,
    intermediate_pack_versions,
)

AT = datetime(2026, 12, 3, 9, tzinfo=UTC)
RUN = "05-20261201T090508Z"


def _entry(version: int, *, warnings: tuple[EditWarningKind, ...] = ()) -> PackEditEntry:
    return PackEditEntry(
        program_id="PRG-ERP",
        run_id=RUN,
        version=version,
        summary="edited notes.risks[0]",
        locations=("notes.risks[0]",),
        warnings=warnings,
        recorded_at=AT,
    )


def test_a_version_keeps_the_drafts_pack_notes_and_cut_slides() -> None:
    draft = sample_draft(core_only=True)
    version = PackVersion.from_draft(draft, 1)
    assert version.version == 1
    assert version.pack == draft.pack
    assert version.slide_notes == draft.notes
    assert (
        version.cut_slides
        == draft.cut_slides
        == (
            SlideKey.BUDGET,
            SlideKey.ACTIONS,
            SlideKey.APPENDIX,
        )
    )


def test_a_version_round_trips_through_json() -> None:
    version = PackVersion.from_draft(sample_draft(), 1)
    assert PackVersion.model_validate_json(version.model_dump_json()) == version


def test_a_version_gives_back_the_draft_with_open_items_and_fact_check() -> None:
    draft = sample_draft()
    again = PackVersion.from_draft(draft, 1).to_draft(sample_registry(), sample_state())
    assert again == draft


def test_the_next_version_has_the_next_number_and_the_new_text() -> None:
    first = PackVersion.from_draft(sample_draft(), 1)
    pack = first.pack.model_copy(update={"decisions_title": "One decision is needed"})
    second = first.next_version(pack, first.slide_notes)
    assert (second.version, second.pack.decisions_title) == (2, "One decision is needed")
    assert second.cut_slides == first.cut_slides


def test_a_version_keeps_its_cover_message_until_it_is_changed() -> None:
    bullets = sample_cover_message_output()
    first = PackVersion.from_draft(sample_draft(), 1, bullets)
    second = first.next_version(first.pack, first.slide_notes)
    assert second.cover_message == bullets
    changed = bullets.model_copy(update={"approvals": "Nothing to approve"})
    assert second.next_version(first.pack, (), changed).cover_message == changed


def test_a_version_number_starts_at_one() -> None:
    with pytest.raises(ValidationError):
        PackVersion.from_draft(sample_draft(), 0)


def test_the_first_entry_is_the_first_draft_with_no_locations() -> None:
    entry = first_version_entry(program_id="PRG-ERP", run_id=RUN, recorded_at=AT)
    assert (entry.version, entry.summary, entry.locations, entry.warnings) == (
        1,
        FIRST_DRAFT_SUMMARY,
        (),
        (),
    )
    assert FIRST_DRAFT_SUMMARY == "first draft"


def test_the_log_gives_the_version_count_and_the_edits_per_pack() -> None:
    log = PackEditLog((first_version_entry("PRG-ERP", RUN, AT), _entry(2), _entry(3)))
    assert (log.version_count, log.edit_count, log.latest_version) == (3, 2, 3)
    assert log.edits == log.entries[1:]
    assert intermediate_pack_versions(log) == (1, 2)


def test_an_empty_log_has_no_version() -> None:
    log = PackEditLog(())
    assert (log.version_count, log.edit_count, log.latest_version) == (0, 0, None)
    assert intermediate_pack_versions(log) == ()


def test_a_log_whose_versions_are_not_numbered_in_order_is_refused() -> None:
    with pytest.raises(ValueError, match="numbered 1, 2, 3"):
        PackEditLog((first_version_entry("PRG-ERP", RUN, AT), _entry(3)))


def test_warning_kinds_are_named_for_the_dm() -> None:
    assert [kind.value for kind in EditWarningKind] == [
        "internal_financials",
        "number_not_from_source",
        "uncited_claim",
        "placeholder",
        "text_check",
    ]
    assert _entry(2, warnings=(EditWarningKind.PLACEHOLDER,)).warnings == (
        EditWarningKind.PLACEHOLDER,
    )
