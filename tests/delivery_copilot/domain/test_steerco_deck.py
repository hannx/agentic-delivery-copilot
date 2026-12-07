"""The SteerCo deck view: FR-18 order, drop and move rules, footers, runs and values (Story 5.2)."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from delivery_contracts.answer_key import RagStatus
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.signals import FactCitation, UtteranceCitation, WorkItemCitation
from delivery_contracts.steerco_pack import (
    BudgetRow,
    BudgetSection,
    ChangeRequestKind,
    ChangeRequestRow,
    ClaimSlide,
    Decision,
    DecisionOption,
    ExecutiveSummary,
    MilestoneRow,
    MilestoneSection,
    PackClaim,
    PreviousAction,
    RiskRow,
    RiskSection,
    SteercoPack,
)
from delivery_copilot.domain.claims import ClaimIndex
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.override_commands import (
    CRCandidateOverride,
    CRDecision,
    FalsePositiveOverride,
    OverrideCommand,
    OverrideKind,
    RagStatusOverride,
    RiskScoreOverride,
)
from delivery_copilot.domain.overrides import (
    EffectiveState,
    ReviewItem,
    RunReview,
    effective_state,
    make_override,
)
from delivery_copilot.domain.steerco_deck import (
    MISSING_FIGURE,
    DeckContext,
    build_deck,
    deck_date,
    is_overdue,
    pack_citation_label,
    slide_order,
)
from delivery_copilot.domain.steerco_deck_view import (
    SECTION_LABELS,
    Cell,
    Paragraph,
    RagChip,
    RunKind,
    SlideKind,
    SlideView,
    SteercoDeck,
    TextRun,
)

K = SlideKind
CONTEXT = DeckContext(
    program_id="PRG-ORC",
    program_name="Orchard Retail Replatform",
    run_id="5-20261127T090000Z",
    as_of=date(2026, 11, 27),
    meeting_date=date(2026, 12, 2),
    reporting_week=5,
)
WI = WorkItemCitation(work_item_id="WI-142")
UTT = UtteranceCitation(utterance_id="TR-07-3-U06", speaker_id="SPK-01")
SLIP = PackClaim(
    text="The second rehearsal slipped by [[fact:schedule_variance_time.ms_03]]", citations=(WI,)
)
RECORDED = datetime(2026, 11, 28, 9, tzinfo=UTC)


def _registry() -> FactRegistry:
    registry = FactRegistry()
    source = (SourceReference(dataset="milestones"),)
    for fields in (
        {
            "fact_id": "schedule_variance_time.ms_03",
            "value": Decimal("1.25"),
            "unit": FactUnit.WEEKS,
        },
        {
            "fact_id": "contract_value.total",
            "value": Decimal("1250000.004"),
            "unit": FactUnit.MONEY,
            "currency": "EUR",
        },
        {"fact_id": "spi.total", "value": Decimal("0.91234"), "unit": FactUnit.RATIO},
    ):
        registry.add(Fact.model_validate({**fields, "sources": source}))
    return registry


def _items() -> tuple[ReviewItem, ...]:
    return (
        ReviewItem(
            kind=OverrideKind.RAG_STATUS,
            target_id="WS-INT",
            label="Workstream WS-INT",
            original="Green",
            rag_rank=0,
        ),
        ReviewItem(
            kind=OverrideKind.RAG_STATUS,
            target_id="MS-03",
            label="Milestone MS-03",
            original="Amber",
            rag_rank=1,
        ),
        ReviewItem(
            kind=OverrideKind.RAG_STATUS,
            target_id="WS-FIN",
            label="Workstream WS-FIN",
            original="Cannot assess",
        ),
        ReviewItem(
            kind=OverrideKind.RISK_SCORE,
            target_id="SIG-004-001",
            label="Vendor API late",
            original="12\N{EN DASH}16",
            score_min=12,
            score_max=16,
        ),
        ReviewItem(
            kind=OverrideKind.SIGNAL,
            target_id="SIG-004-001",
            label="Vendor API late",
            original="Raised (High)",
        ),
        ReviewItem(
            kind=OverrideKind.RISK_SCORE,
            target_id="SIG-005-003",
            label="Data loss",
            original="6",
            score_min=6,
            score_max=6,
        ),
        ReviewItem(
            kind=OverrideKind.SIGNAL,
            target_id="SIG-005-003",
            label="Data loss",
            original="Raised (Moderate)",
        ),
        ReviewItem(
            kind=OverrideKind.CR_CANDIDATE,
            target_id="SIG-005-002",
            label="New export format",
            original="Proposed",
        ),
        ReviewItem(
            kind=OverrideKind.SIGNAL,
            target_id="SIG-005-002",
            label="New export format",
            original="Raised (Moderate)",
        ),
    )


def _state(*commands: OverrideCommand) -> EffectiveState:
    items = _items()
    by_key = {item.key: item for item in items}
    overrides = tuple(
        make_override(
            command,
            by_key[(command.override_kind, command.target_id)],
            program_id="PRG-T",
            week=5,
            recorded_at=RECORDED,
        )
        for command in commands
    )
    return effective_state(RunReview(items=items, overrides=overrides))


def _option(name: str) -> DecisionOption:
    return DecisionOption(
        name=name,
        cost=PackClaim(text=f"{name} cost"),
        timeline=PackClaim(text=f"{name} timeline", citations=(WI,)),
        risk=PackClaim(text=f"{name} risk"),
    )


def _decision(name: str) -> Decision:
    return Decision(
        title=f"Approve {name}",
        question=PackClaim(text=f"Approve {name}?", citations=(WI,)),
        options=(_option("Approve"), _option("Defer")),
        recommendation=PackClaim(text="Approve, the cycle protects go-live"),
        deadline="09 Dec 2026",
        cost_of_delay=PackClaim(text=f"Delaying {name} costs the window"),
        approval=f"The SteerCo approves {name}",
        owner="Sponsor",
    )


def _pack(**changes: Any) -> SteercoPack:
    pack = SteercoPack(
        executive_summary=ExecutiveSummary(
            title="Integration testing is [[fact:schedule_variance_time.ms_03]] behind",
            claims=(SLIP,),
            rag_subject_ids=("WS-INT", "WS-FIN"),
        ),
        decisions_title="Two decisions are sought today",
        decisions=(_decision("the extra cycle"), _decision("the vendor change")),
        milestones=MilestoneSection(
            title="One Milestone slipped",
            rows=(MilestoneRow(milestone_id="MS-03", name="Second rehearsal", variance=SLIP),),
            so_what=(PackClaim(text="Go-live still holds"),),
        ),
        budget=BudgetSection(
            title="Contract value is unchanged",
            rows=(
                BudgetRow(
                    line="Contract value", figure=PackClaim(text="[[fact:contract_value.total]]")
                ),
                BudgetRow(line="SPI", figure=PackClaim(text="[[fact:spi.total]]")),
            ),
            so_what=(PackClaim(text="No change requested"),),
        ),
        risks=RiskSection(
            title="The vendor API is the top Risk",
            rows=(
                RiskRow(
                    risk_id="SIG-004-001",
                    description=PackClaim(text="Vendor API late", citations=(UTT,)),
                    mitigation=PackClaim(text="Weekly vendor check-in"),
                ),
                RiskRow(risk_id="SIG-005-003", description=PackClaim(text="Data loss")),
            ),
        ),
        change_requests_title="One CR Candidate and one approved CR",
        change_requests=(
            ChangeRequestRow(
                change_request_id="SIG-005-002",
                kind=ChangeRequestKind.CANDIDATE,
                description=PackClaim(text="New export format"),
            ),
            ChangeRequestRow(
                change_request_id="CR-07",
                kind=ChangeRequestKind.APPROVED,
                description=PackClaim(text="Extra store region"),
            ),
        ),
        benefits=ClaimSlide(
            title="Benefits are on track", claims=(PackClaim(text="Checkout time falls"),)
        ),
        actions_title="All previous actions are closed",
        previous_actions=(
            PreviousAction(
                description="Confirm the cutover window",
                owner="DM",
                due_date=date(2026, 11, 20),
                done=True,
            ),
        ),
        next_period=(PackClaim(text="Run the third rehearsal"),),
        appendix=ClaimSlide(title="Supporting detail", claims=(PackClaim(text="Method notes"),)),
    )
    return pack.model_copy(update=changes)


def _deck(
    pack: SteercoPack | None = None,
    state: EffectiveState | None = None,
    claims: ClaimIndex | None = None,
) -> SteercoDeck:
    return build_deck(
        pack or _pack(),
        _registry(),
        state or _state(),
        claims or ClaimIndex(),
        CONTEXT,
    )


def _slide(deck: SteercoDeck, kind: SlideKind) -> SlideView:
    [slide] = [s for s in deck.slides if s.kind is kind]
    return slide


def _runs(paragraph: Paragraph) -> list[tuple[RunKind, str]]:
    return [(run.kind, run.text) for run in paragraph.runs]


FULL_ORDER = [
    K.COVER,
    K.AGENDA,
    K.EXECUTIVE_SUMMARY,
    K.DECISIONS,
    K.DECISION_DETAIL,
    K.DECISION_DETAIL,
    K.MILESTONES,
    K.BUDGET,
    K.RISKS,
    K.CHANGE_REQUESTS,
    K.BENEFITS,
    K.ACTIONS,
    K.READ_BACK,
    K.DIVIDER,
    K.APPENDIX,
]


# --- labels and dates ---


def test_a_citation_label_matches_the_run_report_style() -> None:
    fact = FactCitation(fact_id="spi.total")
    assert pack_citation_label((WI,)) == "[WI-142]"
    assert pack_citation_label((WI, UTT)) == "[WI-142; TR-07-3-U06 \N{MIDDLE DOT} SPK-01]"
    assert pack_citation_label((fact,)) == "[spi.total]"


@pytest.mark.parametrize(
    ("day", "text"),
    [(date(2026, 11, 27), "27 Nov 2026"), (date(2026, 3, 5), "05 Mar 2026")],
)
def test_dates_are_written_dd_mon_yyyy(day: date, text: str) -> None:
    assert deck_date(day) == text


# --- order, drop and move (FR-18) ---


def test_a_full_pack_follows_the_fr18_order() -> None:
    assert list(slide_order(_pack(), CONTEXT)) == FULL_ORDER
    assert [s.kind for s in _deck().slides] == FULL_ORDER


def test_with_no_change_requests_the_slide_is_dropped_and_pages_renumber() -> None:
    deck = _deck(_pack(change_requests=()))
    kinds = [s.kind for s in deck.slides]
    assert K.CHANGE_REQUESTS not in kinds
    benefits = _slide(deck, K.BENEFITS)
    assert benefits.footer is not None
    assert benefits.footer.page == str(kinds.index(K.BENEFITS) + 1) == "10"


def test_an_overdue_previous_action_moves_actions_right_after_the_agenda() -> None:
    late = PreviousAction(description="Sign the SOW", due_date=date(2026, 12, 1))
    order = list(slide_order(_pack(previous_actions=(late,)), CONTEXT))
    assert order[:4] == [K.COVER, K.AGENDA, K.ACTIONS, K.EXECUTIVE_SUMMARY]
    assert order.count(K.ACTIONS) == 1


@pytest.mark.parametrize(
    ("due", "done", "overdue"),
    [
        (date(2026, 12, 1), False, True),
        (date(2026, 12, 2), False, False),  # due on the meeting date is not yet overdue
        (date(2026, 11, 1), True, False),
    ],
)
def test_overdue_means_open_and_due_before_the_meeting(
    due: date, done: bool, overdue: bool
) -> None:
    action = PreviousAction(description="Sign the SOW", due_date=due, done=done)
    assert is_overdue(action, CONTEXT.meeting_date) is overdue


def test_the_agenda_lists_the_sections_in_deck_order_and_the_decisions_sought() -> None:
    late = PreviousAction(description="Sign the SOW", due_date=date(2026, 12, 1))
    agenda = _slide(_deck(_pack(previous_actions=(late,), change_requests=())), K.AGENDA)
    items = [p.text for p in agenda.body]
    assert items[0] == "Previous actions and next period"
    assert "Change requests" not in items
    assert items[-1] == "Appendix"
    assert agenda.box is not None
    assert [p.text for p in agenda.box.paragraphs] == [
        "Approve the extra cycle? [WI-142]",
        "Approve the vendor change? [WI-142]",
    ]


# --- footers ---


def test_every_content_slide_has_its_footer_and_page_number() -> None:
    deck = _deck()
    for number, slide in enumerate(deck.slides, start=1):
        if slide.kind in {K.COVER, K.DIVIDER}:
            assert slide.footer is None
            continue
        assert slide.footer is not None
        assert slide.footer.source == (
            "Source: Weekly Run 5-20261127T090000Z, Program data as of 27 Nov 2026"
        )
        assert slide.footer.page == str(number)


def test_the_read_back_slide_holds_only_its_title_and_footer() -> None:
    read_back = _slide(_deck(), K.READ_BACK)
    assert read_back.title_text == "Read-back"
    assert (read_back.body, read_back.table, read_back.box) == ((), None, None)
    assert read_back.footer is not None


def test_the_cover_names_the_program_meeting_and_week_and_is_tagged_for_review() -> None:
    cover = _slide(_deck(), K.COVER)
    assert cover.title_text == "Steering Committee: Orchard Retail Replatform"
    assert [p.text for p in cover.body] == ["02 Dec 2026 \N{MIDDLE DOT} Reporting week 5"]
    assert cover.tag == "DRAFT FOR REVIEW"
    assert cover.marking == "Confidential \N{MIDDLE DOT} Pre-read"


def test_every_content_slide_has_its_section_label_and_the_cover_and_divider_none() -> None:
    deck = _deck()
    for slide in deck.slides:
        if slide.kind in {K.COVER, K.DIVIDER}:
            assert slide.section is None
        else:
            assert slide.section == SECTION_LABELS[slide.kind]
    assert _slide(deck, K.MILESTONES).section == "Schedule"


def test_number_columns_are_flagged_for_right_alignment() -> None:
    deck = _deck()
    budget, risks = _slide(deck, K.BUDGET).table, _slide(deck, K.RISKS).table
    assert budget is not None
    assert risks is not None
    assert budget.header[1] == "Figure"
    assert budget.numeric_columns == (1,)
    assert risks.header[2] == "Score"
    assert risks.numeric_columns == (2,)
    milestones = _slide(deck, K.MILESTONES).table
    assert milestones is not None
    assert milestones.numeric_columns == ()


def test_the_divider_precedes_the_appendix() -> None:
    deck = _deck()
    divider = _slide(deck, K.DIVIDER)
    assert divider.title_text == "Appendix"
    assert _slide(deck, K.APPENDIX).title_text == "Supporting detail"


# --- runs: facts, Citations, placeholders, unverified ---


def test_a_fact_token_shows_the_resolve_fact_text() -> None:
    summary = _slide(_deck(), K.EXECUTIVE_SUMMARY)
    shown = resolve_fact(_registry(), "schedule_variance_time.ms_03").text
    assert summary.title == (TextRun(RunKind.TEXT, f"Integration testing is {shown} behind"),)


def test_an_unknown_fact_token_shows_the_missing_figure_placeholder() -> None:
    pack = _pack(benefits=ClaimSlide(title="Benefits", claims=(PackClaim(text="Up [[fact:x.y]]"),)))
    [claim] = _slide(_deck(pack), K.BENEFITS).body
    assert _runs(claim) == [(RunKind.TEXT, "Up "), (RunKind.PLACEHOLDER, MISSING_FIGURE)]
    assert MISSING_FIGURE == "[Missing figure]"


def test_a_claim_is_followed_by_its_citation_as_a_separate_run() -> None:
    [claim] = _slide(_deck(), K.EXECUTIVE_SUMMARY).body
    assert claim.bullet
    assert claim.runs[-1] == TextRun(RunKind.CITATION, " [WI-142]")
    assert [run.kind for run in claim.runs] == [RunKind.TEXT, RunKind.CITATION]


def test_an_unverified_claim_is_followed_by_its_citation_then_the_marker() -> None:
    index = ClaimIndex({(SLIP.text, SLIP.citations): "support: not found"})
    [claim] = _slide(_deck(claims=index), K.EXECUTIVE_SUMMARY).body
    assert [run.kind for run in claim.runs] == [
        RunKind.TEXT,
        RunKind.CITATION,
        RunKind.UNVERIFIED,
    ]
    assert claim.runs[-1].text == " [Unverified]"


def test_a_decision_without_owner_shows_the_owner_placeholder() -> None:
    decision = _decision("the extra cycle").model_copy(update={"owner": None})
    table = _slide(_deck(_pack(decisions=(decision,))), K.DECISIONS).table
    assert table is not None
    owner = table.rows[0][3]
    assert isinstance(owner, Paragraph)
    assert _runs(owner) == [(RunKind.PLACEHOLDER, "[Owner]")]


# --- effective state lookups ---


def _chips(slide: SlideView) -> list[RagChip]:
    assert slide.table is not None
    return [cell for row in slide.table.rows for cell in row if isinstance(cell, RagChip)]


def test_rag_chips_carry_the_effective_status_as_words() -> None:
    chips = _chips(_slide(_deck(), K.EXECUTIVE_SUMMARY))
    assert [(c.label, c.status, c.notes) for c in chips] == [
        ("On track", RagStatus.GREEN, ()),
        ("Cannot assess", None, ()),
    ]


def test_an_overridden_rag_status_shows_the_dm_value_and_the_copilot_original() -> None:
    command = RagStatusOverride(
        kind="rag_status",
        run_id="r",
        target_id="MS-03",
        reason="Vendor slipped",
        status=RagStatus.RED,
    )
    [chip] = _chips(_slide(_deck(state=_state(command)), K.MILESTONES))
    assert (chip.label, chip.status) == ("Off track", RagStatus.RED)
    assert chip.notes == (TextRun(RunKind.REVIEW_NOTE, " [Copilot: At risk]"),)


def test_an_unknown_rag_subject_shows_the_status_placeholder() -> None:
    summary = ExecutiveSummary(title="Summary", rag_subject_ids=("WS-NONE",))
    slide = _slide(_deck(_pack(executive_summary=summary)), K.EXECUTIVE_SUMMARY)
    assert slide.table is not None
    [(label, status)] = slide.table.rows
    assert isinstance(label, Paragraph)
    assert isinstance(status, Paragraph)
    assert (label.text, _runs(status)) == ("WS-NONE", [(RunKind.PLACEHOLDER, "[Status]")])


def _risk_rows(deck: SteercoDeck) -> list[list[str]]:
    table = _slide(deck, K.RISKS).table
    assert table is not None
    return [[cell.text for cell in row if isinstance(cell, Paragraph)] for row in table.rows]


def test_risk_scores_come_from_effective_state_and_unknown_ids_show_a_placeholder() -> None:
    pack = _pack()
    unknown = RiskRow(risk_id="SIG-009-009", description=PackClaim(text="Unknown"))
    risks = pack.risks.model_copy(update={"rows": (*pack.risks.rows, unknown)})
    rows = _risk_rows(_deck(_pack(risks=risks)))
    assert [row[2] for row in rows] == ["12\N{EN DASH}16", "6", "[Score]"]


def test_an_overridden_risk_score_shows_the_dm_score_and_the_original() -> None:
    command = RiskScoreOverride(
        kind="risk_score", run_id="r", target_id="SIG-005-003", reason="r", likelihood=4, impact=4
    )
    rows = _risk_rows(_deck(state=_state(command)))
    assert rows[1][2] == ("16 (likelihood 4 \N{MULTIPLICATION SIGN} impact 4) [Copilot: 6]")


def test_a_false_positive_risk_is_left_out() -> None:
    command = FalsePositiveOverride(kind="signal", run_id="r", target_id="SIG-004-001", reason="r")
    rows = _risk_rows(_deck(state=_state(command)))
    assert [row[0] for row in rows] == ["SIG-005-003"]


def test_cr_statuses_come_from_effective_state_or_are_approved() -> None:
    command = CRCandidateOverride(
        kind="cr_candidate",
        run_id="r",
        target_id="SIG-005-002",
        reason="r",
        decision=CRDecision.ACCEPTED,
    )
    unknown = ChangeRequestRow(
        change_request_id="SIG-009-001",
        kind=ChangeRequestKind.CANDIDATE,
        description=PackClaim(text="Unknown"),
    )
    pack = _pack(change_requests=(*_pack().change_requests, unknown))
    table = _slide(_deck(pack, _state(command)), K.CHANGE_REQUESTS).table
    assert table is not None
    statuses = [row[-1] for row in table.rows]
    assert all(isinstance(cell, Paragraph) for cell in statuses)
    assert [cell.text for cell in statuses if isinstance(cell, Paragraph)] == [
        "Accepted [Copilot: Proposed]",
        "Approved",
        "[Status]",
    ]


def test_previous_actions_show_due_date_and_status_computed_by_code() -> None:
    late = PreviousAction(description="Sign the SOW", due_date=date(2026, 12, 1))
    open_ = PreviousAction(description="Book the room", owner="PMO", due_date=date(2026, 12, 9))
    pack = _pack(previous_actions=(*_pack().previous_actions, late, open_))
    table = _slide(_deck(pack), K.ACTIONS).table
    assert table is not None
    texts = [[c.text for c in row if isinstance(c, Paragraph)] for row in table.rows]
    assert texts == [
        ["Confirm the cutover window", "DM", "20 Nov 2026", "Done"],
        ["Sign the SOW", "[Owner]", "01 Dec 2026", "Overdue"],
        ["Book the room", "PMO", "09 Dec 2026", "Open"],
    ]


# --- every number comes from a fact or the effective state (G-8) ---

_RECORD_ID = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b")
_DATE = re.compile(r"\b\d{2} [A-Z][a-z]{2} \d{4}\b")


def _slide_texts(slide: SlideView) -> list[str]:
    texts = [slide.title_text, *(p.text for p in slide.body)]
    if slide.box is not None:
        texts.extend(p.text for p in slide.box.paragraphs)
    if slide.table is not None:
        for row in slide.table.rows:
            for cell in row:
                texts.append(cell.text if isinstance(cell, Paragraph) else cell.label)
                if isinstance(cell, RagChip):
                    texts.extend(note.text for note in cell.notes)
    return texts


def test_every_displayed_number_is_a_fact_or_an_effective_value() -> None:
    state = _state(
        RiskScoreOverride(
            kind="risk_score",
            run_id="r",
            target_id="SIG-005-003",
            reason="r",
            likelihood=2,
            impact=3,
        )
    )
    deck = _deck(state=state)
    allowed = sorted(
        {resolve_fact(_registry(), fact.fact_id).text for fact in _registry()}
        | {entry.value for entry in state.items}
        | {entry.item.original for entry in state.items},
        key=len,
        reverse=True,
    )
    for slide in deck.slides:
        if slide.kind is K.COVER:
            continue
        for text in _slide_texts(slide):
            rest = _RECORD_ID.sub(" ", _DATE.sub(" ", text))
            for value in allowed:
                rest = rest.replace(value, " ")
            assert not re.search(r"\d", rest), (slide.kind, text)


def test_the_deck_is_the_same_for_the_same_inputs() -> None:
    assert _deck() == _deck()
    assert replace(_deck(), title="x") != _deck()


# --- review fixes: decisions, placeholders, CR false positives, labels, risk owner and ask ---


def _texts(paragraphs: tuple[Paragraph, ...]) -> list[str]:
    return [p.text for p in paragraphs]


def _cells(row: tuple[Cell, ...]) -> list[str]:
    return [cell.text if isinstance(cell, Paragraph) else cell.label for cell in row]


def test_each_decision_detail_slide_shows_its_decision_in_pack_order() -> None:
    pack = _pack()
    details = [s for s in _deck(pack).slides if s.kind is K.DECISION_DETAIL]
    assert len(details) == len(pack.decisions) == 2
    for slide, decision in zip(details, pack.decisions, strict=True):
        assert slide.title_text == decision.title
        assert _texts(slide.body) == [f"{decision.question.text} [WI-142]"]
        assert slide.table is not None
        assert slide.table.header == ("", "Approve", "Defer")
        assert [_cells(row) for row in slide.table.rows] == [
            ["Cost", "Approve cost", "Defer cost"],
            ["Timeline", "Approve timeline [WI-142]", "Defer timeline [WI-142]"],
            ["Risk", "Approve risk", "Defer risk"],
        ]
        assert slide.box is not None
        assert slide.box.heading == "Draft recommendation"
        assert _texts(slide.box.paragraphs) == [
            "Approve, the cycle protects go-live",
            "Owner: Sponsor",
            "Decide by 09 Dec 2026",
            f"Cost of delay: {decision.cost_of_delay.text}",
            decision.approval,
        ]


def test_a_decision_detail_without_owner_shows_the_owner_placeholder_in_its_box() -> None:
    decision = _decision("the extra cycle").model_copy(update={"owner": None})
    slide = _slide(_deck(_pack(decisions=(decision,))), K.DECISION_DETAIL)
    assert slide.box is not None
    assert _runs(slide.box.paragraphs[1]) == [
        (RunKind.TEXT, "Owner: "),
        (RunKind.PLACEHOLDER, "[Owner]"),
    ]


def test_the_decisions_summary_has_a_deadline_column() -> None:
    table = _slide(_deck(), K.DECISIONS).table
    assert table is not None
    assert table.header == ("Decision sought", "Options", "Recommendation", "Owner", "Deadline")
    assert _cells(table.rows[0]) == [
        "Approve the extra cycle? [WI-142]",
        "Approve, Defer",
        "Approve, the cycle protects go-live",
        "Sponsor",
        "09 Dec 2026",
    ]


def test_with_no_decisions_the_summary_says_none_are_sought() -> None:
    deck = _deck(_pack(decisions=()))
    table = _slide(deck, K.DECISIONS).table
    assert table is not None
    assert [_cells(row) for row in table.rows] == [
        ["No decisions are sought this period", "", "", "", ""]
    ]
    assert K.DECISION_DETAIL not in [s.kind for s in deck.slides]


def test_bracketed_spans_in_pack_text_are_placeholder_runs() -> None:
    claim = PackClaim(text="Owner [Owner] to price at [\N{EURO SIGN}__] by [[fact:spi.total]]")
    pack = _pack(benefits=ClaimSlide(title="Benefits", claims=(claim,)))
    [paragraph] = _slide(_deck(pack), K.BENEFITS).body
    shown = resolve_fact(_registry(), "spi.total").text
    assert _runs(paragraph) == [
        (RunKind.TEXT, "Owner "),
        (RunKind.PLACEHOLDER, "[Owner]"),
        (RunKind.TEXT, " to price at "),
        (RunKind.PLACEHOLDER, "[\N{EURO SIGN}__]"),
        (RunKind.TEXT, f" by {shown}"),
    ]


def test_a_cr_candidate_dismissed_as_false_positive_is_left_out() -> None:
    command = FalsePositiveOverride(kind="signal", run_id="r", target_id="SIG-005-002", reason="r")
    table = _slide(_deck(state=_state(command)), K.CHANGE_REQUESTS).table
    assert table is not None
    assert [_cells(row)[0] for row in table.rows] == ["CR-07"]


def test_with_every_cr_row_dismissed_the_slide_is_dropped() -> None:
    command = FalsePositiveOverride(kind="signal", run_id="r", target_id="SIG-005-002", reason="r")
    pack = _pack(change_requests=_pack().change_requests[:1])
    deck = _deck(pack, _state(command))
    assert K.CHANGE_REQUESTS not in [s.kind for s in deck.slides]
    agenda = _slide(deck, K.AGENDA)
    assert "Change requests" not in _texts(agenda.body)


def test_the_executive_summary_subjects_show_their_review_item_labels() -> None:
    table = _slide(_deck(), K.EXECUTIVE_SUMMARY).table
    assert table is not None
    assert [_cells(row)[0] for row in table.rows] == ["Workstream WS-INT", "Workstream WS-FIN"]


def test_risk_rows_show_owner_and_ask_or_their_defaults() -> None:
    pack = _pack()
    first = pack.risks.rows[0].model_copy(
        update={"owner": "Vendor lead", "ask": PackClaim(text="Escalate", citations=(WI,))}
    )
    risks = pack.risks.model_copy(update={"rows": (first, pack.risks.rows[1])})
    table = _slide(_deck(_pack(risks=risks)), K.RISKS).table
    assert table is not None
    assert table.header == ("Risk ID", "Risk", "Score", "Mitigation", "Owner", "Ask")
    assert [_cells(row)[4:] for row in table.rows] == [
        ["Vendor lead", "Escalate [WI-142]"],
        ["[Owner]", "For awareness"],
    ]
