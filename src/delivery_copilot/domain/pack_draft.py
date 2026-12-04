"""The Pack writer's draft: the pack assembled by code, its notes, open items and token check.

:func:`assemble_pack_draft` builds Story 5.2's :class:`SteercoPack` from the two model
outputs and adds what never comes from the model: the previous actions (from the last final
pack in state) and the Benefits and KPIs placeholder (no source data exists). When the rest
is missing (its call failed or was skipped), Budget, Actions and Appendix get placeholder
titles and notes and are named in ``cut_slides``; the core stands alone (stop rule).

Everything the DM must still fill in is found by code (:func:`pack_open_items`, FR-19): every
bracketed placeholder in the pack's text and notes, a missing Risk, decision or previous
action owner, a fact
token that does not resolve, an ID that is not one of the run's Review Items, and an action
title over 15 words. :func:`check_pack_fact_tokens` checks that every fact token names a fact
in the run's Fact Registry (G-8).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from pydantic import BaseModel

from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import FactRegistry
from delivery_contracts.pack_writer import PackCoreOutput, PackRestOutput, RestNotes
from delivery_contracts.steerco_pack import (
    BudgetSection,
    ChangeRequestKind,
    ChangeRequestRow,
    ClaimSlide,
    Decision,
    ExecutiveSummary,
    MilestoneRow,
    PreviousAction,
    RiskRow,
    SteercoPack,
)
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.number_checks import FACT_TOKEN, FactRef, split_fact_tokens
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import EffectiveState
from delivery_copilot.domain.pack_writer_inputs import dismissed_ids
from delivery_copilot.domain.steerco_deck_values import (
    BRACKETED,
    MISSING_FIGURE,
    OWNER_PLACEHOLDER,
)

PACK_FACT_TOKENS: Final = "pack_fact_tokens"
MAX_TITLE_WORDS: Final = 15
"""An action title has at most this many words (FR-19); a fact token counts as one."""
BUDGET_TITLE_PLACEHOLDER: Final = "[Budget and forecast title]"
ACTIONS_TITLE_PLACEHOLDER: Final = "[Previous actions and next period title]"
APPENDIX_TITLE_PLACEHOLDER: Final = "[Appendix title]"
BENEFITS_TITLE_PLACEHOLDER: Final = "[Benefits and KPIs: no source data yet]"
NOTES_PLACEHOLDER: Final = "[Presenting notes]"
BENEFITS_NOTE: Final = "[Say when benefits tracking starts: no source data yet]"
"""A placeholder, so it can never reach the client: notes travel with the send copy."""
LONG_TITLE: Final = f"action title over {MAX_TITLE_WORDS} words"
_FACT_ID: Final = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+")
"""A well-formed fact ID, as the ``FactId`` contract pattern."""


class SlideKey(StrEnum):
    """A slide that has presenting notes: every slide but the Read-back and the divider."""

    COVER = "cover"
    AGENDA = "agenda"
    EXECUTIVE_SUMMARY = "executive_summary"
    DECISIONS = "decisions"
    DECISION_DETAIL = "decision_detail"
    MILESTONES = "milestones"
    BUDGET = "budget"
    RISKS = "risks"
    CHANGE_REQUESTS = "change_requests"
    BENEFITS = "benefits"
    ACTIONS = "actions"
    APPENDIX = "appendix"


CUT_SLIDES: Final = (SlideKey.BUDGET, SlideKey.ACTIONS, SlideKey.APPENDIX)
"""The slides drafted by the second call, placeholders when it fails or is skipped."""


@dataclass(frozen=True)
class SlideNotes:
    """The presenting notes of one slide: 1 to 3 sentences (Story 5.7 renders them).

    Attributes:
        slide: The slide.
        sentences: The notes.
        decision: For a decision detail slide, the decision's index (from 0).
    """

    slide: SlideKey
    sentences: tuple[str, ...]
    decision: int | None = None

    @property
    def location(self) -> str:
        """Where the notes are, e.g. ``notes.budget`` or ``notes.decision_detail[1]``."""
        index = "" if self.decision is None else f"[{self.decision}]"
        return f"notes.{self.slide.value}{index}"


@dataclass(frozen=True)
class OpenItem:
    """Something the DM must still fill in or fix, and where it is in the draft.

    Attributes:
        location: Path in the pack or its notes, e.g. ``risks.rows[0].owner``.
        text: What is open, written by code: the placeholder, or what is wrong.
    """

    location: str
    text: str


@dataclass(frozen=True)
class PackDraft:
    """The Pack writer's draft for the DM's review.

    Attributes:
        pack: The structured pack, ready for the deck builder.
        notes: Presenting notes of every slide but the Read-back, in slide order.
        open_items: What the DM must still fill in, in draft order.
        fact_check: Whether every fact token resolves in the run's Fact Registry.
        cut_slides: Slides left as placeholders because the rest was not drafted.
    """

    pack: SteercoPack
    notes: tuple[SlideNotes, ...]
    open_items: tuple[OpenItem, ...]
    fact_check: CheckResult
    cut_slides: tuple[SlideKey, ...] = ()


def _placeholder_rest() -> PackRestOutput:
    """The rest of the pack as placeholders, for when it is not drafted."""
    note = (NOTES_PLACEHOLDER,)
    return PackRestOutput(
        budget=BudgetSection(title=BUDGET_TITLE_PLACEHOLDER),
        actions_title=ACTIONS_TITLE_PLACEHOLDER,
        appendix=ClaimSlide(title=APPENDIX_TITLE_PLACEHOLDER),
        notes=RestNotes(budget=note, actions=note, appendix=note),
    )


def _notes(core: PackCoreOutput, rest: PackRestOutput) -> tuple[SlideNotes, ...]:
    core_notes, rest_notes = core.notes, rest.notes
    return (
        SlideNotes(SlideKey.COVER, core_notes.cover),
        SlideNotes(SlideKey.AGENDA, core_notes.agenda),
        SlideNotes(SlideKey.EXECUTIVE_SUMMARY, core_notes.executive_summary),
        SlideNotes(SlideKey.DECISIONS, core_notes.decisions),
        *(
            SlideNotes(SlideKey.DECISION_DETAIL, sentences, decision=index)
            for index, sentences in enumerate(core_notes.decision_details)
        ),
        SlideNotes(SlideKey.MILESTONES, core_notes.milestones),
        SlideNotes(SlideKey.BUDGET, rest_notes.budget),
        SlideNotes(SlideKey.RISKS, core_notes.risks),
        SlideNotes(SlideKey.CHANGE_REQUESTS, core_notes.change_requests),
        SlideNotes(SlideKey.BENEFITS, (BENEFITS_NOTE,)),
        SlideNotes(SlideKey.ACTIONS, rest_notes.actions),
        SlideNotes(SlideKey.APPENDIX, rest_notes.appendix),
    )


def assemble_pack_draft(
    core: PackCoreOutput,
    rest: PackRestOutput | None,
    *,
    previous_actions: tuple[PreviousAction, ...],
    registry: FactRegistry,
    state: EffectiveState,
) -> PackDraft:
    """Return the draft: the pack from both outputs and code, its notes and open items.

    Args:
        core: The first call's output.
        rest: The second call's output; None when it failed or was skipped.
        previous_actions: The last final pack's actions, in order; empty in week 1.
        registry: The run's Fact Registry.
        state: The run's effective state.
    """
    drafted = rest or _placeholder_rest()
    pack = SteercoPack(
        executive_summary=core.executive_summary,
        decisions_title=core.decisions_title,
        decisions=core.decisions,
        milestones=core.milestones,
        budget=drafted.budget,
        risks=core.risks,
        change_requests_title=core.change_requests_title,
        change_requests=core.change_requests,
        benefits=ClaimSlide(title=BENEFITS_TITLE_PLACEHOLDER),
        actions_title=drafted.actions_title,
        previous_actions=previous_actions,
        next_period=drafted.next_period,
        appendix=drafted.appendix,
    )
    notes = _notes(core, drafted)
    return PackDraft(
        pack=pack,
        notes=notes,
        open_items=pack_open_items(pack, notes, registry, state),
        fact_check=check_pack_fact_tokens(pack, notes, registry),
        cut_slides=() if rest is not None else CUT_SLIDES,
    )


# --- walking the draft ---


@dataclass(frozen=True)
class _Text:
    location: str
    text: str


def _join(path: str, name: str) -> str:
    return f"{path}.{name}" if path else name


def _is_title(name: str) -> bool:
    return name == "title" or name.endswith("_title")


def _texts(value: object, path: str) -> Iterator[_Text]:
    """Every string of the pack in field order, with its location."""
    if isinstance(value, str):
        yield _Text(path, value)
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            yield from _texts(getattr(value, name), _join(path, name))
    elif isinstance(value, tuple):
        for index, item in enumerate(value):
            yield from _texts(item, f"{path}[{index}]")


def _note_texts(notes: Iterable[SlideNotes]) -> Iterator[_Text]:
    for slide in notes:
        for index, sentence in enumerate(slide.sentences):
            yield _Text(f"{slide.location}[{index}]", sentence)


def _token_items(text: _Text, registry: FactRegistry) -> Iterator[OpenItem]:
    """Each bracketed placeholder and each unresolved fact token of ``text``, in order."""
    for part in split_fact_tokens(text.text):
        if not isinstance(part, FactRef):
            for match in BRACKETED.finditer(part):
                yield OpenItem(text.location, match.group(0))
        elif part.fact_id not in registry:
            what = (
                f"for fact {part.fact_id}"
                if _FACT_ID.fullmatch(part.fact_id)
                else "for a malformed fact token"
            )
            yield OpenItem(text.location, f"{MISSING_FIGURE} {what}")


def _subject_kind(model: BaseModel, name: str) -> OverrideKind | None:
    """The Review Item kind a field names by ID, if it names one."""
    if isinstance(model, ExecutiveSummary) and name == "rag_subject_ids":
        return OverrideKind.RAG_STATUS
    if isinstance(model, MilestoneRow) and name == "milestone_id":
        return OverrideKind.RAG_STATUS
    if isinstance(model, RiskRow) and name == "risk_id":
        return OverrideKind.RISK_SCORE
    candidate = isinstance(model, ChangeRequestRow) and model.kind is ChangeRequestKind.CANDIDATE
    if candidate and name == "change_request_id":
        return OverrideKind.CR_CANDIDATE
    return None


@dataclass(frozen=True)
class _Known:
    registry: FactRegistry
    items: frozenset[tuple[OverrideKind, str]]


def _unknown_ids(
    value: object, path: str, kind: OverrideKind, items: frozenset[tuple[OverrideKind, str]]
) -> Iterator[tuple[str, str]]:
    """Each ID at ``path`` that is no Review Item of this kind, with its location."""
    named: tuple[tuple[str, str], ...] = ((path, value),) if isinstance(value, str) else ()
    if isinstance(value, tuple):
        named = tuple((f"{path}[{index}]", str(item)) for index, item in enumerate(value))
    for location, identifier in named:
        if (kind, identifier) not in items:
            yield location, identifier


def _field_items(model: BaseModel, name: str, path: str, known: _Known) -> Iterator[OpenItem]:
    value = getattr(model, name)
    if name == "owner" and value is None and isinstance(model, Decision | RiskRow | PreviousAction):
        yield OpenItem(path, OWNER_PLACEHOLDER)
    kind = _subject_kind(model, name)
    if kind is not None:
        for location, identifier in _unknown_ids(value, path, kind, known.items):
            yield OpenItem(location, f"{identifier} is not a Review Item")
    yield from _items(value, path, known, is_title=_is_title(name))


def _items(
    value: object, path: str, known: _Known, *, is_title: bool = False
) -> Iterator[OpenItem]:
    """The open items of ``value`` and everything in it, in field order."""
    if isinstance(value, str):
        yield from _token_items(_Text(path, value), known.registry)
        if is_title and len(FACT_TOKEN.sub("fact", value).split()) > MAX_TITLE_WORDS:
            yield OpenItem(path, LONG_TITLE)
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            yield from _field_items(value, name, _join(path, name), known)
    elif isinstance(value, tuple):
        for index, item in enumerate(value):
            yield from _items(item, f"{path}[{index}]", known)


def unknown_subject_ids(
    pack: SteercoPack, state: EffectiveState
) -> tuple[tuple[str, str, OverrideKind], ...]:
    """Return the place, ID and kind of each ID that is no Review Item.

    A Review Item whose Signal the DM dismissed as a false positive still counts as known: no
    slide shows its row.
    """
    return tuple(_subject_ids(pack, "", frozenset(entry.item.key for entry in state.items)))


def _subject_ids(
    value: object, path: str, items: frozenset[tuple[OverrideKind, str]]
) -> Iterator[tuple[str, str, OverrideKind]]:
    if isinstance(value, BaseModel):
        for name in type(value).model_fields:
            kind = _subject_kind(value, name)
            if kind is not None:
                for where, i in _unknown_ids(getattr(value, name), _join(path, name), kind, items):
                    yield where, i, kind
            yield from _subject_ids(getattr(value, name), _join(path, name), items)
    elif isinstance(value, tuple):
        for index, item in enumerate(value):
            yield from _subject_ids(item, f"{path}[{index}]", items)


def pack_open_items(
    pack: SteercoPack,
    notes: Iterable[SlideNotes],
    registry: FactRegistry,
    state: EffectiveState,
) -> tuple[OpenItem, ...]:
    """Return everything the DM must still fill in, in draft order: the pack, then notes.

    Found: each bracketed placeholder in the text and notes; each fact token that does not
    resolve (as ``[Missing figure]``); each Risk, decision or previous action without an owner
    (``[Owner]``); each RAG subject, Milestone, Risk or CR Candidate ID that is not a Review
    Item of the run or whose Signal the DM dismissed as a false positive; each action title
    over 15 words (a fact token counts as one word).
    """
    dismissed = dismissed_ids(state)
    keys = (entry.item.key for entry in state.items if entry.item.target_id not in dismissed)
    known = _Known(registry, frozenset(keys))
    in_notes = (item for text in _note_texts(notes) for item in _token_items(text, registry))
    return (*_items(pack, "", known), *in_notes)


def check_pack_fact_tokens(
    pack: SteercoPack, notes: Iterable[SlideNotes], registry: FactRegistry
) -> CheckResult:
    """Check that every fact token of the pack and its notes names a registered fact.

    Fails with ``number_mismatch``, naming each unknown well-formed fact ID with its
    locations and listing the locations of malformed tokens (whose text is never echoed).
    """
    unknown: dict[str, list[str]] = {}
    malformed: list[str] = []
    for text in (*_texts(pack, ""), *_note_texts(notes)):
        for identifier in FACT_TOKEN.findall(text.text):
            if not _FACT_ID.fullmatch(identifier):
                malformed.append(text.location)
            elif identifier not in registry:
                unknown.setdefault(identifier, []).append(text.location)
    if not unknown and not malformed:
        return CheckResult.ok(PACK_FACT_TOKENS)
    problems: list[str] = []
    if unknown:
        listed = ", ".join(f"{fid} (in {', '.join(where)})" for fid, where in unknown.items())
        problems.append(f"fact tokens not in the run's Fact Registry: {listed}")
    if malformed:
        problems.append(f"malformed fact tokens in: {', '.join(dict.fromkeys(malformed))}")
    return CheckResult.failed(PACK_FACT_TOKENS, ErrorType.NUMBER_MISMATCH, "; ".join(problems))
