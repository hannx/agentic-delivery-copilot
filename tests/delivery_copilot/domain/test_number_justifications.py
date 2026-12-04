"""Justifying a number of the pack that differs from its source (FR-27)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from sample_pack_checks import leak_registry
from sample_pack_draft import sample_draft
from sample_steerco_pack import CONTEXT, sample_state

from delivery_copilot.domain.errors import (
    InvalidJustificationError,
    MissingReasonError,
    UnjustifiableNumberError,
)
from delivery_copilot.domain.number_justifications import (
    JustifyNumberCommand,
    find_mismatch,
    make_justification,
    parse_justify_number_command,
    unjustified,
    version_mismatches,
)
from delivery_copilot.domain.pack_slides import PackSlides
from delivery_copilot.domain.pack_versions import PackVersion

RUN = "05-20261201T090508Z"
AT = datetime(2026, 12, 3, 9, tzinfo=UTC)
WHERE = "risks.so_what[0].text"


def _version(text: str) -> PackVersion:
    pack = sample_draft().pack
    so_what = (pack.risks.so_what[0].model_copy(update={"text": text}),)
    risks = pack.risks.model_copy(update={"so_what": so_what})
    draft = PackVersion.from_draft(sample_draft(), 1)
    return draft.next_version(pack.model_copy(update={"risks": risks}), draft.slide_notes)


def _command(value: str, location: str = WHERE) -> JustifyNumberCommand:
    return JustifyNumberCommand(run_id=RUN, location=location, value=value, reason="Agreed price")


@pytest.mark.parametrize("reason", [None, " "])
def test_a_justification_needs_a_reason(reason: str | None) -> None:
    raw = {"run_id": RUN, "location": WHERE, "value": "EUR 1", "reason": reason}
    with pytest.raises(MissingReasonError):
        parse_justify_number_command(raw)


def test_a_malformed_command_names_the_field_only() -> None:
    with pytest.raises(InvalidJustificationError, match="location") as caught:
        parse_justify_number_command(
            {"run_id": RUN, "location": "Not A Location", "value": "EUR 1", "reason": "r"}
        )
    assert "Not A" not in str(caught.value)


def test_a_justified_mismatch_holds_both_values_and_stops_counting() -> None:
    registry = leak_registry()
    mismatches = version_mismatches(_version("It costs EUR 77,777 and EUR 77,777"), registry)
    [mismatch] = mismatches
    assert find_mismatch(_command(" EUR  77,777 "), mismatches, registry) == mismatch
    recorded = make_justification(_command("EUR 77,777"), mismatch, "PRG-ERP", AT)
    assert recorded.pack_value == "EUR 77,777"
    assert recorded.source_value == "EUR 85,000.00"
    assert (recorded.role, recorded.recorded_at) == ("Delivery Manager", AT)
    assert unjustified(mismatches, (recorded,)) == ()
    later = version_mismatches(_version("It costs EUR 88,888"), registry)
    assert unjustified(later, (recorded,)) == later  # the number was edited after


@pytest.mark.parametrize(
    ("value", "reason"),
    [
        ("EUR 85,000", "is not a number that differs from its source"),  # equals its source
        ("EUR 1", "is not a number that differs from its source"),  # not in the pack
        ("EUR 312,500", "can only be removed"),  # the internal margin
        ("312,500", "can only be removed"),  # the same without its currency
        ("USD 312,500", "can only be removed"),
    ],
)
def test_nothing_else_can_be_justified(value: str, reason: str) -> None:
    registry = leak_registry()
    text = "312,500 or USD 312,500, EUR 312,500, EUR 85,000 and EUR 77,777"
    mismatches = version_mismatches(_version(text), registry)
    with pytest.raises(UnjustifiableNumberError, match=reason):
        find_mismatch(_command(value), mismatches, registry)


def test_only_shown_text_counts_and_the_cover_message_has_its_own_check() -> None:
    version = _version("Fine")
    rows = version.pack.risks.rows[0].model_copy(update={"owner": "Team of 9,999"})
    hidden = rows.model_copy(update={"risk_id": "SIG-005-003"})  # a false positive
    pack = version.pack.model_copy(
        update={"risks": version.pack.risks.model_copy(update={"rows": (rows, hidden)})}
    )
    version = version.next_version(pack, version.slide_notes)
    slides = PackSlides.of(pack, sample_state(), CONTEXT)
    found = version_mismatches(version, leak_registry(), slides)
    assert [m.location for m in found] == ["risks.rows[0].owner"]
