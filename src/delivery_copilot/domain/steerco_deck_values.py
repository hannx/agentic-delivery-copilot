"""Values of the SteerCo deck: fact text, Claim runs, Citation labels and effective values.

:class:`DeckValues` is the only place the deck builder gets a value from: a fact token shows
:func:`resolve_fact` text (an unknown one the ``[Missing figure]`` placeholder), and a RAG
Status, Risk Score or CR Candidate status is the effective value of the Review Item with
that stable ID (an unknown ID shows a placeholder); an overridden value is followed by a
review note with the copilot's original. A bracketed span the pack writer left in its text,
such as ``[Owner]``, is a placeholder run, so the DM can find it. A Claim's Citations follow
it as their own run, with a leading space so moving the run (Story 5.7) leaves the Claim's
text as it was.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from datetime import date
from typing import Final

from delivery_contracts.answer_key import RagStatus
from delivery_contracts.facts import FactRegistry
from delivery_contracts.signals import Citation, FactCitation, UtteranceCitation
from delivery_contracts.steerco_pack import PackClaim
from delivery_copilot.domain.claims import ClaimIndex
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.number_checks import FactRef, split_fact_tokens
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import FALSE_POSITIVE_TEXT, EffectiveItem, EffectiveState
from delivery_copilot.domain.steerco_deck_view import Cell, Paragraph, RagChip, RunKind, TextRun

MONTHS: Final = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
"""Month abbreviations of ``DD Mon YYYY``, fixed so no locale changes them."""
MISSING_FIGURE: Final = "[Missing figure]"
STATUS_PLACEHOLDER: Final = "[Status]"
SCORE_PLACEHOLDER: Final = "[Score]"
OWNER_PLACEHOLDER: Final = "[Owner]"
UNVERIFIED_MARK: Final = "[Unverified]"
SEPARATOR: Final = " \N{MIDDLE DOT} "
"""Between an utterance and its Speaker ID in a Citation, and on the cover line."""
BRACKETED: Final = re.compile(r"\[[^\[\]]+\]")
"""A placeholder the pack writer left, e.g. ``[Owner]`` or ``[€__]``: a bracketed span with
no brackets inside; fact tokens are split off before it is looked for."""


STATUS_WORDS: Final = {
    RagStatus.GREEN: "On track",
    RagStatus.AMBER: "At risk",
    RagStatus.RED: "Off track",
}
"""How the deck words each RAG Status (SteerCo guideline section 5)."""


def status_words(value: str, status: RagStatus | None) -> str:
    """The words of a status: a RAG Status's words, any other value in sentence case."""
    if status is not None:
        return STATUS_WORDS[status]
    return value[:1].upper() + value[1:].lower()


def deck_date(day: date) -> str:
    """Return ``day`` as ``DD Mon YYYY``, e.g. ``27 Nov 2026``."""
    return f"{day.day:02d} {MONTHS[day.month - 1]} {day.year}"


def _citation_text(citation: Citation) -> str:
    if isinstance(citation, UtteranceCitation):
        return f"{citation.utterance_id}{SEPARATOR}{citation.speaker_id}"
    if isinstance(citation, FactCitation):
        return citation.fact_id
    return citation.work_item_id


def pack_citation_label(citations: Iterable[Citation]) -> str:
    """Return the bracketed Citation label, e.g. ``[WI-142; TR-07-3-U06 · SPK-01]``."""
    return f"[{'; '.join(_citation_text(citation) for citation in citations)}]"


def _merged(runs: Iterable[TextRun]) -> tuple[TextRun, ...]:
    """Adjacent plain-text runs joined into one."""
    merged: list[TextRun] = []
    for run in runs:
        if merged and run.kind is RunKind.TEXT and merged[-1].kind is RunKind.TEXT:
            merged[-1] = TextRun(RunKind.TEXT, merged[-1].text + run.text)
        else:
            merged.append(run)
    return tuple(merged)


def text_paragraph(value: str) -> Paragraph:
    """A paragraph of one plain-text run."""
    return Paragraph((TextRun(RunKind.TEXT, value),))


def placeholder_paragraph(value: str) -> Paragraph:
    """A paragraph of one placeholder run."""
    return Paragraph((TextRun(RunKind.PLACEHOLDER, value),))


def _note(original: str) -> TextRun:
    return TextRun(RunKind.REVIEW_NOTE, f" [Copilot: {original}]")


def _placeholders(text: str) -> Iterator[TextRun]:
    """Plain ``text`` with each bracketed span, e.g. ``[Owner]``, as a placeholder run."""
    position = 0
    for match in BRACKETED.finditer(text):
        if match.start() > position:
            yield TextRun(RunKind.TEXT, text[position : match.start()])
        yield TextRun(RunKind.PLACEHOLDER, match.group(0))
        position = match.end()
    if position < len(text):
        yield TextRun(RunKind.TEXT, text[position:])


class DeckValues:
    """Fact values, Claim runs and effective values of one deck."""

    def __init__(self, registry: FactRegistry, state: EffectiveState, claims: ClaimIndex) -> None:
        """Take facts from ``registry``, values from ``state``, verdicts from ``claims``."""
        self._registry = registry
        self._claims = claims
        self._items = {entry.item.key: entry for entry in state.items}

    def runs(self, text: str) -> tuple[TextRun, ...]:
        """``text`` with each fact token replaced by its value (or the placeholder)."""
        runs: list[TextRun] = []
        for part in split_fact_tokens(text):
            if not isinstance(part, FactRef):
                runs.extend(_placeholders(part))
            elif part.fact_id in self._registry:
                runs.append(TextRun(RunKind.TEXT, resolve_fact(self._registry, part.fact_id).text))
            else:
                runs.append(TextRun(RunKind.PLACEHOLDER, MISSING_FIGURE))
        return _merged(runs)

    def text(self, text: str) -> str:
        """``text`` with its fact tokens filled in, as one string (a table header, a note)."""
        return "".join(run.text for run in self.runs(text))

    def owner(self, owner: str | None) -> Paragraph:
        """An owner, or the ``[Owner]`` placeholder when there is none."""
        return Paragraph(self.runs(OWNER_PLACEHOLDER if owner is None else owner))

    def claim(self, claim: PackClaim, *, bullet: bool = False) -> Paragraph:
        """A Claim's runs, then its Citation run, then the unverified marker if it is one."""
        runs = list(self.runs(claim.text))
        if claim.citations:
            runs.append(TextRun(RunKind.CITATION, f" {pack_citation_label(claim.citations)}"))
        if self._claims.reason(claim.text, claim.citations) is not None:
            runs.append(TextRun(RunKind.UNVERIFIED, f" {UNVERIFIED_MARK}"))
        return Paragraph(tuple(runs), bullet=bullet)

    def claims(self, claims: Iterable[PackClaim]) -> tuple[Paragraph, ...]:
        """Each Claim as a bullet paragraph."""
        return tuple(self.claim(claim, bullet=True) for claim in claims)

    def entry(self, kind: OverrideKind, target_id: str) -> EffectiveItem | None:
        """The effective Review Item of this kind and ID; None if there is none."""
        return self._items.get((kind, target_id))

    def label(self, subject_id: str) -> Paragraph:
        """A RAG subject's label from its Review Item, or its ID when unknown."""
        entry = self.entry(OverrideKind.RAG_STATUS, subject_id)
        return text_paragraph(subject_id if entry is None else entry.item.label)

    def rag(self, subject_id: str) -> Cell:
        """The effective RAG Status chip of a subject; the placeholder when unknown."""
        entry = self.entry(OverrideKind.RAG_STATUS, subject_id)
        if entry is None:
            return placeholder_paragraph(STATUS_PLACEHOLDER)
        statuses = {status.value: status for status in RagStatus}
        status = statuses.get(entry.value)
        original = entry.item.original
        words = status_words(original, statuses[original]) if original in statuses else original
        notes = () if entry.override is None else (_note(words),)
        return RagChip(status_words(entry.value, status), status, notes)

    def value(self, kind: OverrideKind, target_id: str, placeholder: str) -> Paragraph:
        """The effective value of a Review Item with its review note; placeholder if unknown."""
        entry = self.entry(kind, target_id)
        if entry is None:
            return placeholder_paragraph(placeholder)
        runs = [TextRun(RunKind.TEXT, entry.value)]
        if entry.override is not None:
            runs.append(_note(entry.item.original))
        return Paragraph(tuple(runs))

    def false_positive(self, risk_id: str) -> bool:
        """Whether the Risk's Signal is dismissed as a false positive."""
        entry = self.entry(OverrideKind.SIGNAL, risk_id)
        return entry is not None and entry.value == FALSE_POSITIVE_TEXT
