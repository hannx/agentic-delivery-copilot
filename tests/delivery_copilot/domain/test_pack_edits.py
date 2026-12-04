"""Applying a conversational edit: replacements, warnings and the log's summary (FR-23, FR-26)."""

from __future__ import annotations

import pytest
from sample_pack_checks import leak_registry
from sample_pack_draft import sample_draft

from delivery_contracts.error_log import ErrorType
from delivery_contracts.pack_editor import PackEditOutput, TextChange
from delivery_copilot.domain.client_safe import CLIENT_SAFE
from delivery_copilot.domain.errors import InvalidRequestError, PackEditRejectedError
from delivery_copilot.domain.pack_checks import pack_text_blocks
from delivery_copilot.domain.pack_draft import SlideKey
from delivery_copilot.domain.pack_edit_warnings import EditWarning, edit_warnings
from delivery_copilot.domain.pack_edits import (
    ChangedText,
    PackEditCommand,
    apply_pack_edit,
    edit_log_summary,
    parse_pack_edit_command,
)
from delivery_copilot.domain.pack_numbers import NUMBER_CHECK
from delivery_copilot.domain.pack_versions import EditWarningKind, PackVersion

RUN = "05-20261201T090508Z"


def _v1() -> PackVersion:
    return PackVersion.from_draft(sample_draft(), 1)


def _edit(*changes: tuple[str, str], summary: str = "Clearer wording") -> PackEditOutput:
    return PackEditOutput(
        summary=summary,
        changes=tuple(TextChange(location=where, new_text=text) for where, text in changes),
    )


def _texts(version: PackVersion) -> dict[str, str]:
    return {b.location: b.text for b in pack_text_blocks(version.pack, version.slide_notes)}


# --- the command ---


def test_the_command_names_the_run_and_the_request() -> None:
    command = parse_pack_edit_command({"run_id": RUN, "request": "Shorten the first title"})
    assert command == PackEditCommand(run_id=RUN, request="Shorten the first title")


@pytest.mark.parametrize("request_text", ["", "   ", None])
def test_a_blank_request_is_refused(request_text: str | None) -> None:
    with pytest.raises(InvalidRequestError, match="request"):
        parse_pack_edit_command({"run_id": RUN, "request": request_text})


def test_a_run_id_that_is_not_a_simple_name_is_refused() -> None:
    with pytest.raises(InvalidRequestError, match="run_id"):
        parse_pack_edit_command({"run_id": "../x", "request": "r"})


# --- applying ---


def test_a_clean_edit_replaces_the_text_and_makes_the_next_version() -> None:
    v1 = _v1()
    applied = apply_pack_edit(
        v1, _edit(("decisions[0].title", "A third rehearsal protects go-live"))
    )
    assert applied.version.version == 2
    assert applied.version.pack.decisions[0].title == "A third rehearsal protects go-live"
    assert applied.changes == (
        ChangedText(
            "decisions[0].title",
            "Approving a third migration rehearsal protects the go-live date",
            "A third rehearsal protects go-live",
        ),
    )
    before, after = _texts(v1), _texts(applied.version)
    assert {k for k in before if before[k] != after[k]} == {"decisions[0].title"}
    assert v1.pack.decisions[0].title.startswith("Approving")


def test_notes_claims_and_decision_detail_notes_are_replaced() -> None:
    applied = apply_pack_edit(
        _v1(),
        _edit(
            ("notes.risks[0]", "Ask the sponsor to call the vendor lead."),
            ("notes.decision_detail[1][0]", "Ask for a priced CR first."),
            ("executive_summary.claims[1].text", "The vendor plans to recover the slip"),
        ),
    )
    after = _texts(applied.version)
    assert after["notes.risks[0]"] == "Ask the sponsor to call the vendor lead."
    assert after["notes.decision_detail[1][0]"] == "Ask for a priced CR first."
    assert after["executive_summary.claims[1].text"] == "The vendor plans to recover the slip"
    claim = applied.version.pack.executive_summary.claims[1]
    assert claim.citations == _v1().pack.executive_summary.claims[1].citations
    assert [c.location for c in applied.changes] == [
        "notes.risks[0]",
        "notes.decision_detail[1][0]",
        "executive_summary.claims[1].text",
    ]
    notes = {n.slide: n for n in applied.version.slide_notes if n.decision is None}
    assert notes[SlideKey.RISKS].sentences == ("Ask the sponsor to call the vendor lead.",)


@pytest.mark.parametrize(
    "location", ["risks.rows[0].risk_id", "nope", "decisions[9].title", "notes.risks[5]"]
)
def test_an_unknown_location_refuses_the_whole_edit(location: str) -> None:
    edit = _edit(("decisions[0].title", "New"), (location, "Text"))
    with pytest.raises(PackEditRejectedError, match=rf"{location.replace('[', r'\[')}"):
        apply_pack_edit(_v1(), edit)


def test_an_edit_that_changes_nothing_is_refused() -> None:
    same = _texts(_v1())["notes.risks[0]"]
    with pytest.raises(PackEditRejectedError, match="changes nothing"):
        apply_pack_edit(_v1(), _edit(("notes.risks[0]", same)))


def test_a_replacement_equal_to_the_current_text_is_not_a_change() -> None:
    same = _texts(_v1())["notes.risks[0]"]
    applied = apply_pack_edit(
        _v1(), _edit(("notes.risks[0]", same), ("decisions_title", "Two decisions today"))
    )
    assert [c.location for c in applied.changes] == ["decisions_title"]


# --- warnings ---


def _warned(*changes: tuple[str, str]) -> tuple[tuple[EditWarning, ...], tuple[str, ...]]:
    v1 = _v1()
    applied = apply_pack_edit(v1, _edit(*changes))
    found = edit_warnings(applied, leak_registry())
    return found.warnings, tuple(f.result.check for f in found.failures)


def test_a_clean_change_has_no_warning() -> None:
    warnings, failures = _warned(("decisions[0].title", "A third rehearsal protects go-live"))
    assert (warnings, failures) == ((), ())


def test_internal_financials_warn_and_fail_the_client_safe_check() -> None:
    v1 = _v1()
    applied = apply_pack_edit(v1, _edit(("notes.risks[0]", "Say the margin is at risk.")))
    found = edit_warnings(applied, leak_registry())
    [warning] = found.warnings
    assert (warning.kind, warning.location) == (
        EditWarningKind.INTERNAL_FINANCIALS,
        "notes.risks[0]",
    )
    [failure] = found.failures
    assert (failure.location, failure.result.check) == ("notes.risks[0]", CLIENT_SAFE)
    assert failure.result.error_type is ErrorType.INTERNAL_FINANCIAL_LEAK
    assert found.kinds == (EditWarningKind.INTERNAL_FINANCIALS,)
    assert warning.detail == "internal term 'margin'"


def test_a_typed_number_warns_number_not_from_source() -> None:
    warnings, failures = _warned(("budget.so_what[0].text", "Spend stays at EUR 2.6 million"))
    assert [(w.kind, w.location) for w in warnings] == [
        (EditWarningKind.NUMBER_NOT_FROM_SOURCE, "budget.so_what[0].text"),
        (EditWarningKind.UNCITED_CLAIM, "budget.so_what[0].text"),
    ]
    assert NUMBER_CHECK in failures


def test_an_unknown_fact_token_warns_number_not_from_source_once() -> None:
    warnings, failures = _warned(("notes.budget[0]", "Quote [[fact:nope.total]] here."))
    assert [w.kind for w in warnings] == [EditWarningKind.NUMBER_NOT_FROM_SOURCE]
    assert len(failures) >= 1


def test_a_changed_claim_without_citations_warns_uncited() -> None:
    warnings, failures = _warned(("risks.so_what[0].text", "Escalate if the next drop slips"))
    assert [(w.kind, w.location) for w in warnings] == [
        (EditWarningKind.UNCITED_CLAIM, "risks.so_what[0].text")
    ]
    assert failures == ()


def test_a_claim_with_a_fact_token_it_does_not_cite_warns_uncited() -> None:
    warnings, _ = _warned(
        ("budget.rows[1].figure.text", "[[fact:approved_change_requests.total]] approved")
    )
    assert warnings == ()
    warnings, _ = _warned(
        (
            "budget.rows[1].figure.text",
            "[[fact:approved_change_requests.total]] and [[fact:penalty_exposure.total]]",
        )
    )
    assert [w.kind for w in warnings] == [EditWarningKind.UNCITED_CLAIM]
    assert "penalty_exposure.total" in warnings[0].detail


def test_a_gained_placeholder_warns() -> None:
    warnings, failures = _warned(("decisions[0].approval", "[Owner] approves the rehearsal"))
    assert [(w.kind, w.location, w.detail) for w in warnings] == [
        (EditWarningKind.PLACEHOLDER, "decisions[0].approval", "gains placeholder [Owner]")
    ]
    assert failures == ()


def test_a_placeholder_already_there_does_not_warn() -> None:
    warnings, _ = _warned(("decisions[1].options[0].cost.text", "Priced later as a CR: [€__]"))
    assert EditWarningKind.PLACEHOLDER not in [w.kind for w in warnings]


def test_unchanged_blocks_are_not_checked() -> None:
    warnings, failures = _warned(("decisions_title", "Two decisions today"))
    assert (warnings, failures) == ((), ())


# --- the log's summary ---


def _summary(summary: str, *changes: tuple[str, str]) -> str:
    v1 = _v1()
    applied = apply_pack_edit(v1, _edit(*changes, summary=summary))
    return edit_log_summary(summary, v1, applied)


def test_a_clean_summary_is_kept_collapsed() -> None:
    assert _summary("Shorter  decision\ntitle", ("decisions[0].title", "New title")) == (
        "Shorter decision title"
    )


def test_a_long_summary_is_cut_to_twelve_words() -> None:
    long = " ".join(f"w{chr(97 + i % 26)}" for i in range(20))
    assert len(_summary(long, ("decisions[0].title", "New title")).split()) == 12


@pytest.mark.parametrize(
    "summary",
    [
        "Changed to: protects the go-live date",  # 4 words of the old text
        "Now says A third rehearsal protects",  # 4 words of the new text
        "Ask the sponsor to escalate",  # 4 words of another block
        "Set the slip to 3 weeks",  # a digit
        "Uses [[fact:spi_time.total]] now",  # a fact token
        'Title now "shorter"',  # a quote mark
    ],
)
def test_a_summary_that_could_quote_the_pack_is_replaced_by_code(summary: str) -> None:
    assert _summary(summary, ("decisions[0].title", "A third rehearsal protects go-live")) == (
        "edited decisions[0].title"
    )


def test_the_code_summary_names_every_changed_location() -> None:
    assert _summary(
        "Ask the sponsor to escalate", ("decisions_title", "Two"), ("notes.risks[0]", "Ask.")
    ) == ("edited decisions_title, notes.risks[0]")


@pytest.mark.parametrize(
    "summary",
    ["Now the Programme sponsor approves", "Cutover risk falls was reworded"],
)
def test_a_summary_repeating_a_short_block_is_replaced_by_code(summary: str) -> None:
    # "Programme sponsor" (decisions[0].owner) and "Cutover risk falls" are whole blocks.
    assert _summary(summary, ("decisions_title", "Two decisions today")) == (
        "edited decisions_title"
    )


def test_a_summary_sharing_only_some_words_of_a_short_block_is_kept() -> None:
    assert _summary("Sponsor wording made shorter", ("decisions_title", "Two decisions today")) == (
        "Sponsor wording made shorter"
    )
