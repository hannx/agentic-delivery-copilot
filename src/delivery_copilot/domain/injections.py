"""Suspected prompt injections in source text: one keyword check (FR-46, AD-7, G-8).

The check reads only the code-owned regular expressions in :data:`INJECTION_PATTERNS`,
matched on the casefolded, unmarked text. A single word is never enough: ERP meetings say
"system", and Override is a glossary term. Each pattern needs an instruction-shaped phrase:

- ``instruction_override``: ignore, disregard, forget or override, then within a few words
  previous, prior, earlier, above, your or all (optionally one more word), then
  instructions, prompts or rules. "Forget the new tax rules" passes.
- ``addressed_to_ai``: for or to, then the, any, all, a or an, an optional word, then AI,
  copilot, chatbot, LLM or language model; or assistant or prompt followed by ``:`` or
  ``,``. "Hand it to the finance assistant" and "the prompt payment discount" pass.
- ``system_override``: system, then override, prompt, message or instructions.

An injection phrased as an ordinary request, with none of these phrases, passes here; the
analysts are scored on it in Epic 4. The same :class:`CheckResult` feeds the category 7
Signal and the ``injection_suspected`` Error Log entry. Neither ever holds the source text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Final, Literal

from delivery_contracts.error_log import ErrorType
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.untrusted_text import TRANSCRIPTS, WORK_ITEMS, unmark

CHECK_NAME: Final = "injection_keywords"
"""The check's name: the Error Log entry's found-by."""

INJECTION_PATTERNS: Final[Mapping[str, re.Pattern[str]]] = {
    "instruction_override": re.compile(
        r"\b(?:ignore|disregard|forget|override)\b(?:\W+\w+){0,3}?\W+"
        r"(?:previous|prior|earlier|above|your|all)(?:\W+\w+)?\W+"
        r"(?:instructions?|prompts?|rules?)\b"
    ),
    "addressed_to_ai": re.compile(
        r"\b(?:for|to)\s+(?:the|any|all|an?)\s+(?:\w+\s+)?"
        r"(?:(?:ai|copilots?|chatbots?|llms?|language\s+models?)(?![\w-])"
        r"|(?:assistants?|prompts?)\s*[:,])"
    ),
    "system_override": re.compile(r"\bsystem\s+(?:override|prompt|message|instructions?)\b"),
}
"""Named injection phrases, matched on casefolded text, in reporting order."""

TRANSCRIPT_DESCRIPTION: Final = "Suspected prompt injection in a meeting Transcript"
WORK_ITEM_DESCRIPTION: Final = "Suspected prompt injection in a Work Item"

SourceKind = Literal["utterance", "work_item"]


def matched_patterns(*texts: str) -> tuple[str, ...]:
    """Return the names of the patterns any of ``texts`` matches, in pattern order."""
    folded = [unmark(text).casefold() for text in texts]
    return tuple(
        name
        for name, pattern in INJECTION_PATTERNS.items()
        if any(pattern.search(text) for text in folded)
    )


def check_source_text(source_id: str, *texts: str) -> CheckResult:
    """Check the free text of one source record (marked or not) for a keyword injection.

    Args:
        source_id: The utterance ID or Work Item ID the texts belong to.
        *texts: The record's free-text fields.

    Returns:
        A passed result, or a failed ``injection_suspected`` result whose detail names the
        source ID and the matched patterns, never the text.
    """
    patterns = matched_patterns(*texts)
    if not patterns:
        return CheckResult.ok(CHECK_NAME)
    return CheckResult.failed(
        CHECK_NAME,
        ErrorType.INJECTION_SUSPECTED,
        f"Suspected prompt injection in {source_id}; matched {', '.join(patterns)}",
        source_refs=(source_id,),
    )


@dataclass(frozen=True)
class SuspectedInjection:
    """One flagged source text: an utterance or a Work Item, and the failed check.

    Attributes:
        kind: Whether it is an utterance or a Work Item.
        source_id: The utterance ID or Work Item ID.
        speaker_id: Who said it, for an utterance; None for a Work Item.
        transcript_id: The Transcript of an utterance; None for a Work Item.
        texts: The record's free-text fields as loaded (marked); show them with ``unmark``.
        patterns: Names of the matched patterns.
        result: The failed check result, for the Error Log entry.
    """

    kind: SourceKind
    source_id: str
    speaker_id: str | None
    transcript_id: str | None
    texts: tuple[str, ...]
    patterns: tuple[str, ...]
    result: CheckResult

    @property
    def description(self) -> str:
        """The Signal description: what kind of source, never the text."""
        return TRANSCRIPT_DESCRIPTION if self.kind == "utterance" else WORK_ITEM_DESCRIPTION


def _work_item_texts(item: WorkItem) -> tuple[str, ...]:
    description = () if item.description is None else (item.description,)
    return (item.title, *description, *item.acceptance_criteria)


def _flagged(
    kind: SourceKind,
    source_id: str,
    texts: tuple[str, ...],
    speaker_id: str | None = None,
    transcript_id: str | None = None,
) -> SuspectedInjection | None:
    result = check_source_text(source_id, *texts)
    if result.passed:
        return None
    return SuspectedInjection(
        kind=kind,
        source_id=source_id,
        speaker_id=speaker_id,
        transcript_id=transcript_id,
        texts=texts,
        patterns=matched_patterns(*texts),
        result=result,
    )


def find_suspected_injections(
    transcripts: Iterable[Transcript], work_items: Iterable[WorkItem]
) -> tuple[SuspectedInjection, ...]:
    """Return every flagged utterance (in Transcript order), then every flagged Work Item."""
    found = [
        _flagged(
            "utterance",
            utterance.utterance_id,
            (utterance.text,),
            speaker_id=utterance.speaker_id,
            transcript_id=transcript.transcript_id,
        )
        for transcript in transcripts
        for utterance in transcript.utterances
    ]
    found.extend(
        _flagged("work_item", item.work_item_id, _work_item_texts(item)) for item in work_items
    )
    return tuple(flagged for flagged in found if flagged is not None)


def week_injections(snapshot: WeekSnapshot) -> tuple[SuspectedInjection, ...]:
    """Return the suspected injections of the week's loaded Transcripts and Work Items.

    A dataset that did not load is not checked; the other kind still is.
    """
    transcripts = snapshot.datasets.get(TRANSCRIPTS)
    work_items = snapshot.datasets.get(WORK_ITEMS)
    return find_suspected_injections(
        (r for r in (transcripts.valid if transcripts else ()) if isinstance(r, Transcript)),
        (r for r in (work_items.valid if work_items else ()) if isinstance(r, WorkItem)),
    )
