"""Code assembles the Pack writer's draft: placeholders, notes, open items, fact tokens (5.3)."""

from __future__ import annotations

from typing import Any

import pytest
from sample_pack_draft import sample_core_output, sample_previous_actions, sample_rest_output
from sample_steerco_pack import sample_registry, sample_state

from delivery_contracts.error_log import ErrorType
from delivery_contracts.pack_writer import PackCoreOutput, PackRestOutput
from delivery_contracts.steerco_pack import (
    BudgetRow,
    ChangeRequestKind,
    ChangeRequestRow,
    MilestoneRow,
    PackClaim,
    RiskRow,
    SteercoPack,
)
from delivery_copilot.domain.pack_draft import (
    ACTIONS_TITLE_PLACEHOLDER,
    APPENDIX_TITLE_PLACEHOLDER,
    BENEFITS_NOTE,
    BENEFITS_TITLE_PLACEHOLDER,
    BUDGET_TITLE_PLACEHOLDER,
    NOTES_PLACEHOLDER,
    PACK_FACT_TOKENS,
    OpenItem,
    PackDraft,
    SlideKey,
    SlideNotes,
    assemble_pack_draft,
    check_pack_fact_tokens,
    pack_open_items,
)


def _draft(
    core: PackCoreOutput | None = None, rest: PackRestOutput | None = None, **changes: Any
) -> PackDraft:
    values: dict[str, Any] = {
        "previous_actions": sample_previous_actions(),
        "registry": sample_registry(),
        "state": sample_state(),
    }
    values.update(changes)
    return assemble_pack_draft(core or sample_core_output(), rest, **values)


def _full() -> PackDraft:
    return _draft(rest=sample_rest_output())


# --- assembly ---


def test_the_pack_has_the_models_slides_and_codes_actions_and_benefits() -> None:
    core, rest = sample_core_output(), sample_rest_output()
    pack = _full().pack
    assert pack.executive_summary == core.executive_summary
    assert pack.decisions == core.decisions
    assert pack.milestones == core.milestones
    assert pack.risks == core.risks
    assert pack.change_requests == core.change_requests
    assert (pack.budget, pack.actions_title, pack.appendix) == (
        rest.budget,
        rest.actions_title,
        rest.appendix,
    )
    assert pack.next_period == rest.next_period
    assert pack.previous_actions == sample_previous_actions()
    assert pack.benefits.title == BENEFITS_TITLE_PLACEHOLDER
    assert pack.benefits.claims == ()


def test_week_one_has_no_previous_actions() -> None:
    assert _draft(rest=sample_rest_output(), previous_actions=()).pack.previous_actions == ()


def test_notes_cover_every_slide_but_read_back_in_slide_order() -> None:
    notes = _full().notes
    assert [(n.slide, n.decision) for n in notes] == [
        (SlideKey.COVER, None),
        (SlideKey.AGENDA, None),
        (SlideKey.EXECUTIVE_SUMMARY, None),
        (SlideKey.DECISIONS, None),
        (SlideKey.DECISION_DETAIL, 0),
        (SlideKey.DECISION_DETAIL, 1),
        (SlideKey.MILESTONES, None),
        (SlideKey.BUDGET, None),
        (SlideKey.RISKS, None),
        (SlideKey.CHANGE_REQUESTS, None),
        (SlideKey.BENEFITS, None),
        (SlideKey.ACTIONS, None),
        (SlideKey.APPENDIX, None),
    ]
    core = sample_core_output()
    assert notes[2] == SlideNotes(SlideKey.EXECUTIVE_SUMMARY, core.notes.executive_summary)
    assert notes[5].sentences == core.notes.decision_details[1]
    assert notes[7].sentences == sample_rest_output().notes.budget
    assert notes[10].sentences == (BENEFITS_NOTE,)
    assert all(1 <= len(n.sentences) <= 3 for n in notes)


def test_a_full_draft_lists_only_the_real_gaps_and_passes_the_token_check() -> None:
    draft = _full()
    assert draft.open_items == (
        OpenItem("decisions[1].options[0].cost.text", "[€__]"),
        OpenItem("decisions[1].owner", "[Owner]"),
        OpenItem("benefits.title", BENEFITS_TITLE_PLACEHOLDER),
        OpenItem("previous_actions[1].owner", "[Owner]"),
        OpenItem("notes.benefits[0]", BENEFITS_NOTE),  # code's own hint never reaches the client
    )
    assert draft.fact_check.passed
    assert draft.fact_check.check == PACK_FACT_TOKENS
    assert draft.cut_slides == ()


def test_without_the_rest_the_non_core_slides_are_placeholders_listed_as_open_items() -> None:
    draft = _draft()
    pack = draft.pack
    assert pack.budget.title == BUDGET_TITLE_PLACEHOLDER
    assert (pack.budget.rows, pack.budget.so_what) == ((), ())
    assert pack.actions_title == ACTIONS_TITLE_PLACEHOLDER
    assert pack.next_period == ()
    assert pack.previous_actions == sample_previous_actions()
    assert pack.appendix.title == APPENDIX_TITLE_PLACEHOLDER
    assert pack.appendix.claims == ()
    assert pack.executive_summary == sample_core_output().executive_summary
    assert draft.cut_slides == (SlideKey.BUDGET, SlideKey.ACTIONS, SlideKey.APPENDIX)
    notes = {n.slide: n.sentences for n in draft.notes if n.decision is None}
    for slide in draft.cut_slides:
        assert notes[slide] == (NOTES_PLACEHOLDER,)
    assert draft.open_items == (
        OpenItem("decisions[1].options[0].cost.text", "[€__]"),
        OpenItem("decisions[1].owner", "[Owner]"),
        OpenItem("budget.title", BUDGET_TITLE_PLACEHOLDER),
        OpenItem("benefits.title", BENEFITS_TITLE_PLACEHOLDER),
        OpenItem("actions_title", ACTIONS_TITLE_PLACEHOLDER),
        OpenItem("previous_actions[1].owner", "[Owner]"),
        OpenItem("appendix.title", APPENDIX_TITLE_PLACEHOLDER),
        OpenItem("notes.budget[0]", NOTES_PLACEHOLDER),
        OpenItem("notes.benefits[0]", BENEFITS_NOTE),
        OpenItem("notes.actions[0]", NOTES_PLACEHOLDER),
        OpenItem("notes.appendix[0]", NOTES_PLACEHOLDER),
    )


# --- open items ---


def _pack(**changes: Any) -> SteercoPack:
    pack = _full().pack
    return pack.model_copy(update=changes)


def _items(pack: SteercoPack, notes: tuple[SlideNotes, ...] = ()) -> tuple[OpenItem, ...]:
    base = {
        "benefits.title",
        "decisions[1].owner",
        "decisions[1].options[0].cost.text",
        "previous_actions[1].owner",
    }
    found = pack_open_items(pack, notes, sample_registry(), sample_state())
    return tuple(item for item in found if item.location not in base)


def test_an_unresolved_fact_token_is_an_open_item() -> None:
    budget = _full().pack.budget.model_copy(
        update={"rows": (BudgetRow(line="EAC", figure=PackClaim(text="[[fact:eac.total]]")),)}
    )
    assert _items(_pack(budget=budget)) == (
        OpenItem("budget.rows[0].figure.text", "[Missing figure] for fact eac.total"),
    )


def test_a_malformed_fact_token_is_an_open_item_without_echoing_it() -> None:
    claims = (PackClaim(text="Spend is [[fact:Not A Fact]]"),)
    appendix = _full().pack.appendix.model_copy(update={"claims": claims})
    assert _items(_pack(appendix=appendix)) == (
        OpenItem("appendix.claims[0].text", "[Missing figure] for a malformed fact token"),
    )


def test_a_missing_risk_owner_is_an_open_item() -> None:
    risks = _full().pack.risks
    row = risks.rows[0].model_copy(update={"owner": None})
    assert _items(_pack(risks=risks.model_copy(update={"rows": (row,)}))) == (
        OpenItem("risks.rows[0].owner", "[Owner]"),
    )


def test_a_missing_previous_action_owner_is_an_open_item() -> None:
    found = pack_open_items(_full().pack, (), sample_registry(), sample_state())
    assert OpenItem("previous_actions[1].owner", "[Owner]") in found
    assert not [item for item in found if item.location == "previous_actions[0].owner"]


def test_a_risk_dismissed_as_a_false_positive_is_an_open_item() -> None:
    risks = _full().pack.risks
    row = RiskRow(risk_id="SIG-005-003", description=PackClaim(text="Duplicates"), owner="Lead")
    changed = _pack(risks=risks.model_copy(update={"rows": (row,)}))
    assert _items(changed) == (
        OpenItem("risks.rows[0].risk_id", "SIG-005-003 is not a Review Item"),
    )


def test_a_malformed_fact_token_with_spaces_counts_as_one_title_word() -> None:
    title = " ".join(["word"] * 14) + " [[fact:not a real fact]]"
    assert _items(_pack(decisions_title=title)) == (
        OpenItem("decisions_title", "[Missing figure] for a malformed fact token"),
    )


def test_ids_not_among_the_review_items_are_open_items() -> None:
    pack = _full().pack
    summary = pack.executive_summary.model_copy(update={"rag_subject_ids": ("WS-INT", "WS-XX")})
    milestones = pack.milestones.model_copy(
        update={
            "rows": (
                MilestoneRow(milestone_id="MS-99", name="Ghost", variance=PackClaim(text="Late")),
            )
        }
    )
    risk = RiskRow(risk_id="SIG-009-009", description=PackClaim(text="Unknown"), owner="Lead")
    risks = pack.risks.model_copy(update={"rows": (risk,)})
    crs = (
        ChangeRequestRow(
            change_request_id="SIG-009-010",
            kind=ChangeRequestKind.CANDIDATE,
            description=PackClaim(text="Unknown"),
        ),
        ChangeRequestRow(
            change_request_id="CR-007",
            kind=ChangeRequestKind.APPROVED,
            description=PackClaim(text="Approved earlier"),
        ),
    )
    changed = _pack(
        executive_summary=summary, milestones=milestones, risks=risks, change_requests=crs
    )
    assert _items(changed) == (
        OpenItem("executive_summary.rag_subject_ids[1]", "WS-XX is not a Review Item"),
        OpenItem("milestones.rows[0].milestone_id", "MS-99 is not a Review Item"),
        OpenItem("risks.rows[0].risk_id", "SIG-009-009 is not a Review Item"),
        OpenItem("change_requests[0].change_request_id", "SIG-009-010 is not a Review Item"),
    )


@pytest.mark.parametrize(
    ("title", "flagged"),
    [
        (" ".join(["word"] * 15), False),
        (" ".join(["word"] * 16), True),
        (" ".join(["word"] * 14) + " [[fact:spi_time.total]]", False),
    ],
)
def test_an_action_title_over_fifteen_words_is_an_open_item(title: str, flagged: bool) -> None:
    expected = (OpenItem("decisions_title", "action title over 15 words"),) if flagged else ()
    assert _items(_pack(decisions_title=title)) == expected


def test_long_titles_are_found_on_every_slide_title() -> None:
    long = " ".join(["word"] * 16)
    pack = _full().pack
    changed = _pack(
        actions_title=long,
        appendix=pack.appendix.model_copy(update={"title": long}),
        decisions=(pack.decisions[0].model_copy(update={"title": long}), *pack.decisions[1:]),
    )
    assert [item.location for item in _items(changed)] == [
        "decisions[0].title",
        "actions_title",
        "appendix.title",
    ]


def test_placeholders_in_notes_are_open_items() -> None:
    notes = (SlideNotes(SlideKey.DECISION_DETAIL, ("Ask [Owner] to decide.",), decision=1),)
    assert _items(_full().pack, notes) == (OpenItem("notes.decision_detail[1][0]", "[Owner]"),)


# --- fact-token check ---


def test_the_fact_token_check_names_each_unknown_token_and_where() -> None:
    budget = _full().pack.budget.model_copy(
        update={"rows": (BudgetRow(line="EAC", figure=PackClaim(text="[[fact:eac.total]]")),)}
    )
    notes = (SlideNotes(SlideKey.BUDGET, ("Quote [[fact:eac.total]] if asked.",)),)
    result = check_pack_fact_tokens(_pack(budget=budget), notes, sample_registry())
    assert not result.passed
    assert result.check == PACK_FACT_TOKENS
    assert result.error_type is ErrorType.NUMBER_MISMATCH
    assert result.detail == (
        "fact tokens not in the run's Fact Registry: "
        "eac.total (in budget.rows[0].figure.text, notes.budget[0])"
    )


def test_the_fact_token_check_counts_malformed_tokens_by_location() -> None:
    notes = (SlideNotes(SlideKey.COVER, ("Spend is [[fact:Bad Id]].",)),)
    result = check_pack_fact_tokens(_full().pack, notes, sample_registry())
    assert result.detail == "malformed fact tokens in: notes.cover[0]"


def test_the_fact_token_check_passes_when_every_token_resolves() -> None:
    draft = _full()
    assert check_pack_fact_tokens(draft.pack, draft.notes, sample_registry()).passed
