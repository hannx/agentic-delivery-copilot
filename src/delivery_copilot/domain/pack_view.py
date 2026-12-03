"""The SteerCo Pack as the renderer draws it: every value resolved, nothing left to decide.

:func:`build_pack_view` is the only place the pack's text meets the Fact Registry and
effective state (G-8, AD-16): fact tokens become :func:`resolve_fact` values, RAG subjects
become effective RAG Statuses, long tables and lists continue on "(cont.)" slides, text that
cannot continue is checked to fit its box, and each slide gets its page number and footer.
The pptx adapter only draws the view (ArtifactPort computes nothing).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final

from delivery_contracts.facts import FactRegistry
from delivery_copilot.domain.errors import (
    InvalidPackRagError,
    UnknownPackFactError,
    UnknownPackSubjectError,
)
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.followup import citation_label
from delivery_copilot.domain.number_checks import FactRef, split_fact_tokens
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import EffectiveState
from delivery_copilot.domain.pack import (
    PackText,
    PackVariant,
    SlideKind,
    SlideRef,
    SteerCoPack,
    pack_slide_order,
)
from delivery_copilot.domain.pack_chunks import (
    ROWS_PER_TABLE_SLIDE,
    Table,
    continued_title,
    split_lists,
    split_table,
)
from delivery_copilot.domain.pack_fit import (
    ASK_LINES,
    BODY_UNITS,
    CARD_REASON_LINES,
    CARD_TOP_UNITS,
    HEADING_UNITS,
    LIST_LINE_UNITS,
    OPTION_UNITS,
    QUESTION_LINES,
    SMALL_LIST_LINE_UNITS,
    TITLE_LINES,
    Area,
    TextSize,
    lines,
    refuse,
    require_fit,
)
from delivery_copilot.domain.pack_layouts import (
    CellView,
    CoverLayout,
    EmptyLayout,
    Layout,
    ListColumn,
    OptionsLayout,
    OptionView,
    PackView,
    RagMark,
    SlideView,
    StatusCardView,
    StatusLayout,
    TextView,
    date_text,
)

__all__ = ["ROWS_PER_TABLE_SLIDE", "build_pack_view"]

READ_BACK_TITLE: Final = "Read-back: decisions and actions agreed today"
PROPOSED: Final = "Proposed"
"""How the final deck names a CR Candidate, whose ID is an internal Signal ID."""
FOOTER_AREA: Final = Area(TextSize.SMALL, (9, 10))
_SIGNAL_ID: Final = re.compile(r"^SIG-\d{3}-\d{3}$")
_FACT_TOKEN_START: Final = "[[fact:"  # noqa: S105 - a token marker, not a secret
SECTION: Final = {
    SlideKind.COVER: "",
    SlideKind.AGENDA: "Agenda",
    SlideKind.EXECUTIVE_SUMMARY: "Executive summary",
    SlideKind.DECISIONS: "Decisions required",
    SlideKind.DECISION_DETAIL: "Decision",
    SlideKind.MILESTONES: "Milestones vs baseline",
    SlideKind.BUDGET: "Budget and forecast",
    SlideKind.RISKS: "Top risks and issues",
    SlideKind.CHANGE_REQUESTS: "Change requests",
    SlideKind.BENEFITS: "Benefits and KPIs",
    SlideKind.ACTIONS: "Previous actions and next period",
    SlideKind.READ_BACK: "Read-back",
    SlideKind.APPENDIX: "Appendix",
}
"""The small section label above each slide's action title."""


@dataclass
class _Resolver:
    """Resolves the pack's text and RAG subjects for one slide at a time."""

    registry: FactRegistry
    effective: EffectiveState
    variant: PackVariant
    slide: str = ""
    rags: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.rags = {
            entry.item.target_id: entry.value
            for entry in self.effective.items
            if entry.item.kind is OverrideKind.RAG_STATUS
        }

    def _no_token(self, text: str) -> str:
        if _FACT_TOKEN_START in text or ("fact:" in text and "]]" in text):
            msg = f"malformed or misplaced fact token on the {self.slide} slide: {text!r}"
            raise UnknownPackFactError(msg)
        return text

    def text(self, pack_text: PackText) -> TextView:
        shown: list[str] = []
        for part in split_fact_tokens(pack_text.text):
            if not isinstance(part, FactRef):
                shown.append(self._no_token(part))
            elif part.fact_id in self.registry:
                shown.append(resolve_fact(self.registry, part.fact_id).text)
            else:
                msg = f"fact {part.fact_id!r} on the {self.slide} slide is not in the Fact Registry"
                raise UnknownPackFactError(msg)
        cited = self.variant is PackVariant.REVIEW and pack_text.citations
        labels = "; ".join(citation_label(c) for c in pack_text.citations) if cited else ""
        return TextView(text="".join(shown), citations=labels)

    def plain(self, text: str) -> TextView:
        """Text from a field that may not hold fact tokens (names, owners, IDs)."""
        return TextView(text=self._no_token(text))

    def rag(self, subject_id: str) -> RagMark:
        if subject_id not in self.rags:
            msg = f"RAG subject {subject_id!r} on the {self.slide} slide is not a Review Item"
            raise UnknownPackSubjectError(msg)
        value = self.rags[subject_id]
        marks = {mark.value: mark for mark in RagMark}
        if value not in marks:
            msg = f"effective RAG value {value!r} of {subject_id!r} is not a RAG Status"
            raise InvalidPackRagError(msg)
        return marks[value]

    def rag_cell(self, subject_id: str) -> CellView:
        mark = self.rag(subject_id)
        return CellView(TextView(mark.value), rag=mark)


@dataclass(frozen=True)
class _Draft:
    """A slide before numbering."""

    kind: SlideKind
    title: TextView
    layout: Layout


def build_pack_view(
    pack: SteerCoPack,
    registry: FactRegistry,
    effective: EffectiveState,
    variant: PackVariant,
) -> PackView:
    """Return the pack ready to draw, in FR-18 order, numbered, with footers.

    Raises:
        UnknownPackFactError: If a text names a fact not in ``registry``, or a field that
            takes no fact token holds one.
        UnknownPackSubjectError: If a slide names a RAG subject that is not a Review Item.
        InvalidPackRagError: If an effective RAG value is not a RAG Status.
        PackTextTooLongError: If a text that cannot continue on another slide does not fit.
    """
    resolver = _Resolver(registry, effective, variant)
    drafts = [draft for ref in pack_slide_order(pack) for draft in _drafts(pack, ref, resolver)]
    footer = f"Source: {resolver.plain(pack.source).text} | As of {date_text(pack.as_of)}"
    require_fit(TextView(footer), FOOTER_AREA, 1, what="footer", slide="every")
    for draft in drafts:
        area = Area(TextSize.TITLE)
        require_fit(draft.title, area, TITLE_LINES, what="title", slide=draft.kind.value)
    return PackView(
        slides=tuple(
            SlideView(
                kind=draft.kind,
                section=SECTION[draft.kind],
                title=draft.title,
                layout=draft.layout,
                page=page,
                footer=None if draft.kind is SlideKind.COVER else footer,
            )
            for page, draft in enumerate(drafts, start=1)
        )
    )


def _drafts(pack: SteerCoPack, ref: SlideRef, r: _Resolver) -> list[_Draft]:
    r.slide = ref.kind.value
    if ref.kind is SlideKind.COVER:
        name = r.plain(pack.program_name).text
        cover = CoverLayout(name, r.plain(pack.meeting).text, date_text(pack.meeting_date))
        return [_Draft(ref.kind, TextView(name), cover)]
    if ref.kind is SlideKind.READ_BACK:
        return [_Draft(ref.kind, TextView(READ_BACK_TITLE), EmptyLayout())]
    if ref.kind is SlideKind.DECISION_DETAIL and ref.decision is not None:
        return [_decision_detail(pack, ref.decision, r)]
    return _BUILDERS[ref.kind](pack, r)


def _split_table(kind: SlideKind, title: TextView, table: Table) -> list[_Draft]:
    return [
        _Draft(kind, continued_title(title) if part.continued else title, part.layout)
        for part in split_table(table, kind.value)
    ]


def _split_lists(kind: SlideKind, title: TextView, columns: tuple[ListColumn, ...]) -> list[_Draft]:
    return [
        _Draft(kind, continued_title(title) if number else title, layout)
        for number, layout in enumerate(split_lists(columns, kind.value))
    ]


def _decision_detail(pack: SteerCoPack, index: int, r: _Resolver) -> _Draft:
    decision = pack.decisions.decisions[index]
    options = tuple(
        OptionView(
            name=r.plain(option.name).text,
            cost=r.text(option.cost),
            timeline=r.text(option.timeline),
            risk=r.text(option.risk),
            recommended=option.recommended,
        )
        for option in decision.options
    )
    layout = OptionsLayout(
        question=r.text(decision.question),
        options=options,
        deadline=f"Decision needed by {date_text(decision.deadline)}",
        cost_of_delay=r.text(decision.cost_of_delay),
        approval=r.text(decision.approval),
    )
    _check_options(layout, r.slide)
    return _Draft(SlideKind.DECISION_DETAIL, r.text(decision.detail_title), layout)


def _check_options(layout: OptionsLayout, slide: str) -> None:
    """Refuse a decision whose question, options or ask do not fit their boxes."""
    area = Area(TextSize.BODY)
    require_fit(layout.question, area, QUESTION_LINES, what="question", slide=slide)
    count = len(layout.options)
    for option in layout.options:
        name_lines = lines(TextView(option.name), Area(TextSize.BODY, (1, count)))
        fields = (option.cost, option.timeline, option.risk)
        field_lines = sum(lines(text, Area(TextSize.TABLE, (1, count))) for text in fields)
        units = name_lines * LIST_LINE_UNITS + field_lines * SMALL_LIST_LINE_UNITS
        if HEADING_UNITS + units > OPTION_UNITS:
            refuse(f"option {option.name!r}", slide)
    deadline = TextView(f"{layout.deadline}. {layout.cost_of_delay.text}")
    cost = TextView(deadline.text, layout.cost_of_delay.citations)
    if lines(cost, Area(TextSize.TABLE)) + lines(layout.approval, area) > ASK_LINES:
        refuse("ask", slide)


def _agenda(pack: SteerCoPack, r: _Resolver) -> list[_Draft]:
    slide = pack.agenda
    columns = [ListColumn("Agenda", tuple(r.text(item) for item in slide.items))]
    sought = tuple(r.text(decision.question) for decision in pack.decisions.decisions)
    if sought:
        columns.append(ListColumn("Decisions sought", sought))
    return _split_lists(SlideKind.AGENDA, r.text(slide.title), tuple(columns))


def _executive_summary(pack: SteerCoPack, r: _Resolver) -> list[_Draft]:
    slide = pack.executive_summary
    area = Area(TextSize.TABLE, (1, max(len(slide.cards), 1)))
    cards = []
    for card in slide.cards:
        reason = r.text(card.reason)
        require_fit(reason, area, CARD_REASON_LINES, what="card reason", slide=r.slide)
        cards.append(StatusCardView(r.plain(card.label).text, r.rag(card.subject_id), reason))
    messages = tuple(r.text(message) for message in slide.messages)
    used = sum(lines(message, Area(TextSize.BODY)) * LIST_LINE_UNITS for message in messages)
    if used > BODY_UNITS - CARD_TOP_UNITS:
        refuse("key messages", r.slide)
    layout = StatusLayout(tuple(cards), messages)
    return [_Draft(SlideKind.EXECUTIVE_SUMMARY, r.text(slide.title), layout)]


def _decisions(pack: SteerCoPack, r: _Resolver) -> list[_Draft]:
    slide = pack.decisions
    rows = []
    for decision in slide.decisions:
        recommended = next(option.name for option in decision.options if option.recommended)
        rows.append(
            (
                CellView(r.text(decision.question)),
                CellView(r.plain(date_text(decision.deadline))),
                CellView(r.plain(recommended)),
            )
        )
    table = Table(("Decision", "Needed by", "Draft recommendation"), (6, 2, 4), rows)
    return _split_table(SlideKind.DECISIONS, r.text(slide.title), table)


def _milestones(pack: SteerCoPack, r: _Resolver) -> list[_Draft]:
    slide = pack.milestones
    rows = [
        (
            CellView(r.plain(row.name)),
            CellView(r.plain(date_text(row.baseline))),
            CellView(r.text(row.forecast)),
            r.rag_cell(row.subject_id),
            CellView(r.text(row.comment)),
        )
        for row in slide.rows
    ]
    headers = ("Milestone", "Baseline", "Forecast", "Status", "Comment")
    table = Table(headers, (4, 2, 2, 2, 4), rows)
    return _split_table(SlideKind.MILESTONES, r.text(slide.title), table)


def _budget(pack: SteerCoPack, r: _Resolver) -> list[_Draft]:
    slide = pack.budget
    rows = [
        (
            CellView(r.plain(row.line)),
            CellView(r.text(row.approved)),
            CellView(r.text(row.forecast)),
            CellView(r.text(row.comment)),
        )
        for row in slide.rows
    ]
    table = Table(("Line", "Approved", "Forecast", "Comment"), (4, 3, 3, 4), rows)
    return _split_table(SlideKind.BUDGET, r.text(slide.title), table)


def _risks(pack: SteerCoPack, r: _Resolver) -> list[_Draft]:
    slide = pack.risks
    rows = [
        (
            CellView(r.text(row.risk)),
            CellView(r.plain(row.rating)),
            CellView(r.plain(row.owner)),
            CellView(r.text(row.ask)),
        )
        for row in slide.rows
    ]
    table = Table(("Risk or issue", "Rating", "Owner", "Ask"), (6, 2, 3, 4), rows)
    return _split_table(SlideKind.RISKS, r.text(slide.title), table)


def _change_request_id(cr_id: str, r: _Resolver) -> TextView:
    """A CR Candidate's ID is its internal Signal ID: the final deck calls it Proposed."""
    if r.variant is PackVariant.FINAL and _SIGNAL_ID.fullmatch(cr_id):
        return TextView(PROPOSED)
    return r.plain(cr_id)


def _change_requests(pack: SteerCoPack, r: _Resolver) -> list[_Draft]:
    slide = pack.change_requests
    rows = [
        (
            CellView(_change_request_id(row.cr_id, r)),
            CellView(r.text(row.description)),
            CellView(r.text(row.impact)),
            CellView(r.plain(row.status)),
        )
        for row in slide.rows
    ]
    table = Table(("ID", "Description", "Impact", "Status"), (2, 6, 4, 2), rows)
    return _split_table(SlideKind.CHANGE_REQUESTS, r.text(slide.title), table)


def _benefits(pack: SteerCoPack, r: _Resolver) -> list[_Draft]:
    slide = pack.benefits
    rows = [
        (
            CellView(r.plain(row.kpi)),
            CellView(r.text(row.target)),
            CellView(r.text(row.current)),
            CellView(r.text(row.comment)),
        )
        for row in slide.rows
    ]
    table = Table(("Benefit or KPI", "Target", "Current", "Comment"), (4, 3, 3, 4), rows)
    return _split_table(SlideKind.BENEFITS, r.text(slide.title), table)


def _action_status(done: bool, overdue: bool) -> str:
    return "Done" if done else "Overdue" if overdue else "Open"


def _actions(pack: SteerCoPack, r: _Resolver) -> list[_Draft]:
    slide = pack.actions
    rows = [
        (
            CellView(r.plain(row.action)),
            CellView(r.plain(row.owner)),
            CellView(r.plain(date_text(row.due))),
            CellView(r.plain(_action_status(row.done, row.overdue(pack.as_of)))),
        )
        for row in slide.previous
    ]
    items = tuple(r.text(item) for item in slide.next_period)
    headers = ("Previous action", "Owner", "Due", "Status")
    table = Table(headers, (6, 3, 2, 2), rows, "Next period", items)
    return _split_table(SlideKind.ACTIONS, r.text(slide.title), table)


def _appendix(pack: SteerCoPack, r: _Resolver) -> list[_Draft]:
    slide = pack.appendix
    columns = (ListColumn("", tuple(r.text(item) for item in slide.items)),)
    return _split_lists(SlideKind.APPENDIX, r.text(slide.title), columns)


_BUILDERS: Final[dict[SlideKind, Callable[[SteerCoPack, _Resolver], list[_Draft]]]] = {
    SlideKind.AGENDA: _agenda,
    SlideKind.EXECUTIVE_SUMMARY: _executive_summary,
    SlideKind.DECISIONS: _decisions,
    SlideKind.MILESTONES: _milestones,
    SlideKind.BUDGET: _budget,
    SlideKind.RISKS: _risks,
    SlideKind.CHANGE_REQUESTS: _change_requests,
    SlideKind.BENEFITS: _benefits,
    SlideKind.ACTIONS: _actions,
    SlideKind.APPENDIX: _appendix,
}
