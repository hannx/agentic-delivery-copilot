"""The cover message: the plain-text note sent with the SteerCo Pack (Story 5.4, FR-21).

The Pack writer drafts three Executive Summary bullets (:class:`CoverMessageOutput`); code
does the rest. The statuses are the Executive summary slide's RAG subjects, in slide order,
each with its effective value after the DM's Overrides, uppercase as on the slide
(:func:`subject_statuses`); they open the first bullet. :func:`assemble_cover_message` puts
each fact's value in place of its token and writes the note as one plain-text string, ready
for the client-safe and number checks of Story 5.5. No Citation and no review note with the
copilot's original value is written: the note goes to the client as it is.

:func:`check_cover_message_matches_summary` makes "the same figures and statuses as the
Executive summary slide" checkable for the figures: every fact token of the bullets names
one of the slide's registered client-safe facts, the ones the model was given (the note may
use fewer figures, never others), and no digit is typed outside a token. The statuses are
the slide's by construction, since code writes them; the check guards them against a RAG
word in the bullets and against a caller passing other statuses. It also refuses a line
break in a bullet, which could forge extra lines in the plain text.
:func:`cover_message_open_items` lists what the DM must still fill in.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from typing import Final

from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import FactAudience, FactRegistry
from delivery_contracts.steerco_pack import ExecutiveSummary
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.number_checks import (
    FACT_TOKEN,
    FactRef,
    ProseText,
    split_fact_tokens,
)
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import EffectiveState
from delivery_copilot.domain.pack_checks import TextFailure, check_client_text, unverified_item
from delivery_copilot.domain.pack_draft import OpenItem
from delivery_copilot.domain.pack_writer_inputs import PackWriterInputs
from delivery_copilot.domain.steerco_deck_values import (
    BRACKETED,
    MISSING_FIGURE,
    STATUS_PLACEHOLDER,
    deck_date,
)

COVER_MESSAGE_MATCHES_SUMMARY: Final = "cover_message_matches_summary"
LOCATION: Final = "cover_message"
HEADING: Final = "Executive Summary"
BULLET_LABELS: Final = {
    "on_plan": "Where we are on plan",
    "business_help": "Where we need your help",
    "approvals": "For approval at the meeting",
}
"""Each bullet's lead-in, by its field of :class:`CoverMessageOutput`, in bullet order."""
STATUS_SEPARATOR: Final = "; "
_FACT_ID: Final = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+")
"""A well-formed fact ID, as the ``FactId`` contract pattern."""
_DIGIT: Final = re.compile(r"\d")
_LINE_BREAK: Final = re.compile(r"[\r\n]")
_HALF_TOKEN: Final = re.compile(r"\[\[fact:")
"""What is left of a half-formed fact token once the well-formed ones are removed."""
_RAG_WORD: Final = re.compile(r"\b(?:red|amber|green)\b", re.IGNORECASE)
"""A RAG Status written as a word; statuses come from code only."""


@dataclass(frozen=True)
class SubjectStatus:
    """A RAG subject of the Executive summary slide with its effective status.

    Attributes:
        subject_id: The Workstream or Milestone ID.
        label: The Review Item's label; the ID when the run has no such Review Item.
        status: The effective value, uppercase; ``[Status]`` when the ID is unknown.
    """

    subject_id: str
    label: str
    status: str

    @property
    def text(self) -> str:
        """The status as written in the note, e.g. ``Integrations: AMBER``."""
        return f"{self.label}: {self.status}"


@dataclass(frozen=True)
class CoverMessage:
    """The cover message for the DM's review, as code assembled it.

    Attributes:
        bullets: The Pack writer's three bullets, with their fact tokens.
        statuses: The slide's RAG subjects with their effective statuses, in slide order.
        text: The whole note as plain text, each fact token replaced by its value.
        open_items: What the DM must still fill in, in note order, then one ``unverified``
            item per failed client-text check.
        check: Whether the note's figures and statuses are the slide's.
        client_checks: The client-safe, number and fact-ID checks the bullets failed
            (Story 5.5, FR-42); empty when they all pass. Nothing revises the cover
            message, so each failure stays in the note as an unverified open item.
    """

    bullets: CoverMessageOutput
    statuses: tuple[SubjectStatus, ...]
    text: str
    open_items: tuple[OpenItem, ...]
    check: CheckResult
    client_checks: tuple[TextFailure, ...] = ()


def subject_statuses(summary: ExecutiveSummary, state: EffectiveState) -> tuple[SubjectStatus, ...]:
    """Return the slide's RAG subjects, in slide order, with their effective statuses."""
    items = {entry.item.key: entry for entry in state.items}
    statuses: list[SubjectStatus] = []
    for subject_id in summary.rag_subject_ids:
        entry = items.get((OverrideKind.RAG_STATUS, subject_id))
        if entry is None:
            statuses.append(SubjectStatus(subject_id, subject_id, STATUS_PLACEHOLDER))
        else:
            statuses.append(SubjectStatus(subject_id, entry.item.label, entry.value.upper()))
    return tuple(statuses)


def slide_fact_ids(summary: ExecutiveSummary) -> tuple[str, ...]:
    """Return the fact IDs of the slide's tokens (title, then Claims), once each, in order."""
    texts = (summary.title, *(claim.text for claim in summary.claims))
    return tuple(dict.fromkeys(fid for text in texts for fid in FACT_TOKEN.findall(text)))


def slide_client_safe_fact_ids(
    summary: ExecutiveSummary, registry: FactRegistry
) -> tuple[str, ...]:
    """Return the slide's fact IDs that are registered and client-safe, once each, in order.

    These are the only figures the cover message is drafted from and may use.
    """
    return tuple(
        fact_id
        for fact_id in slide_fact_ids(summary)
        if fact_id in registry and registry.get(fact_id).audience is FactAudience.CLIENT_SAFE
    )


def _bullets(bullets: CoverMessageOutput) -> Iterator[tuple[str, str]]:
    """Each bullet's location and text, in bullet order."""
    for name in BULLET_LABELS:
        yield f"{LOCATION}.{name}", getattr(bullets, name)


PLACEHOLDER_BULLETS: Final = CoverMessageOutput(
    on_plan="[Where we are on plan]",
    business_help="[Where we need your help]",
    approvals="[For approval at the meeting]",
)
"""The bullets of a cover message that was not drafted, for the DM to fill in."""


def cover_message_blocks(bullets: CoverMessageOutput) -> tuple[ProseText, ...]:
    """Return the bullets as client-text blocks, e.g. at ``cover_message.on_plan``."""
    return tuple(ProseText(location, text) for location, text in _bullets(bullets))


CLIENT_CHECK_REASON: Final = "the cover message is not revised"
"""Why a failed client-text check of the cover message stays in the note."""


def check_cover_message_client_text(
    bullets: CoverMessageOutput, registry: FactRegistry
) -> tuple[TextFailure, ...]:
    """Run the pack's client-text checks (Story 5.5, FR-42) on each bullet, as written.

    The statuses and intro line are written by code from effective values and config, so
    only the Pack writer's bullets are checked, with their fact tokens.
    """
    return check_client_text(cover_message_blocks(bullets), registry)


def _resolved(text: str, registry: FactRegistry) -> str:
    parts = (
        part
        if not isinstance(part, FactRef)
        else resolve_fact(registry, part.fact_id).text
        if part.fact_id in registry
        else MISSING_FIGURE
        for part in split_fact_tokens(text)
    )
    return "".join(parts)


def cover_message_text(
    bullets: CoverMessageOutput,
    statuses: tuple[SubjectStatus, ...],
    *,
    program_name: str,
    meeting_date: date,
    registry: FactRegistry,
) -> str:
    """Return the note as plain text: intro line, heading, three labelled bullets.

    The statuses open the first bullet; with none, the bullet starts with its own text.
    """
    status_line = STATUS_SEPARATOR.join(status.text for status in statuses)
    lines = [f"SteerCo Pack for {program_name}: meeting on {deck_date(meeting_date)}", "", HEADING]
    for name, label in BULLET_LABELS.items():
        text = _resolved(getattr(bullets, name), registry)
        if name == "on_plan" and status_line:
            text = f"{status_line}. {text}"
        lines.append(f"- {label}: {text}")
    return "\n".join(lines) + "\n"


def cover_message_open_items(
    bullets: CoverMessageOutput, statuses: tuple[SubjectStatus, ...], registry: FactRegistry
) -> tuple[OpenItem, ...]:
    """Return what the DM must still fill in, in note order.

    Found: each status whose subject the run does not know (``[Status]``); in the bullets,
    each bracketed placeholder and each fact token that does not resolve
    (``[Missing figure]``).
    """
    items = [
        OpenItem(f"{LOCATION}.statuses[{index}]", status.status)
        for index, status in enumerate(statuses)
        if status.status == STATUS_PLACEHOLDER
    ]
    for location, text in _bullets(bullets):
        for part in split_fact_tokens(text):
            if not isinstance(part, FactRef):
                items.extend(
                    OpenItem(location, match.group(0)) for match in BRACKETED.finditer(part)
                )
            elif part.fact_id not in registry:
                what = (
                    f"for fact {part.fact_id}"
                    if _FACT_ID.fullmatch(part.fact_id)
                    else "for a malformed fact token"
                )
                items.append(OpenItem(location, f"{MISSING_FIGURE} {what}"))
    return tuple(items)


def _token_problems(bullets: CoverMessageOutput, allowed: frozenset[str]) -> Iterator[str]:
    others: dict[str, list[str]] = {}
    malformed: list[str] = []
    for location, text in _bullets(bullets):
        if _HALF_TOKEN.search(FACT_TOKEN.sub(" ", text)):
            malformed.append(location)
        for fact_id in FACT_TOKEN.findall(text):
            if not _FACT_ID.fullmatch(fact_id):
                malformed.append(location)
            elif fact_id not in allowed:
                others.setdefault(fact_id, []).append(location)
    if others:
        listed = ", ".join(f"{fid} (in {', '.join(where)})" for fid, where in others.items())
        yield f"fact tokens not among the Executive summary slide's client-safe facts: {listed}"
    if malformed:
        yield f"malformed fact tokens in: {', '.join(dict.fromkeys(malformed))}"


def _text_problems(bullets: CoverMessageOutput) -> Iterator[str]:
    plain = [(location, FACT_TOKEN.sub(" ", text)) for location, text in _bullets(bullets)]
    breaks = [location for location, text in plain if _LINE_BREAK.search(text)]
    if breaks:
        yield f"line breaks in: {', '.join(breaks)}"
    digits = [location for location, text in plain if _DIGIT.search(text)]
    if digits:
        yield f"typed digits outside fact tokens in: {', '.join(digits)}"
    rag = [location for location, text in plain if _RAG_WORD.search(text)]
    if rag:
        yield f"RAG words in: {', '.join(rag)} (statuses come from code)"


def check_cover_message_matches_summary(
    bullets: CoverMessageOutput,
    statuses: tuple[SubjectStatus, ...],
    summary: ExecutiveSummary,
    state: EffectiveState,
    registry: FactRegistry,
) -> CheckResult:
    """Check that the note uses only the slide's client-safe figures and code's statuses.

    The statuses are the slide's by construction in :func:`assemble_cover_message`, which
    writes them; this check guards them against a RAG word in the bullets and against a
    caller passing statuses other than the slide's subjects with their effective values.

    Fails with ``number_mismatch``, listing every problem by bullet: a well-formed fact
    token that is not one of the slide's registered client-safe facts (named), a malformed
    or half-formed token, a line break, a digit typed outside a token, a RAG word, or other
    statuses. The bullets' text is never echoed.
    """
    allowed = frozenset(slide_client_safe_fact_ids(summary, registry))
    problems = [
        *_token_problems(bullets, allowed),
        *_text_problems(bullets),
    ]
    if statuses != subject_statuses(summary, state):
        problems.append("statuses are not the Executive summary's RAG subjects")
    if not problems:
        return CheckResult.ok(COVER_MESSAGE_MATCHES_SUMMARY)
    return CheckResult.failed(
        COVER_MESSAGE_MATCHES_SUMMARY, ErrorType.NUMBER_MISMATCH, "; ".join(problems)
    )


def assemble_cover_message(
    bullets: CoverMessageOutput, inputs: PackWriterInputs, summary: ExecutiveSummary
) -> CoverMessage:
    """Return the cover message: statuses from the slide, plain text, open items and check.

    Args:
        bullets: The Pack writer's three bullets.
        inputs: What the pack was drafted from: Program name, meeting date, the run's Fact
            Registry and its effective state after the DM's Overrides.
        summary: The drafted pack's Executive summary slide.
    """
    statuses = subject_statuses(summary, inputs.state)
    client_checks = check_cover_message_client_text(bullets, inputs.registry)
    open_items = (
        *cover_message_open_items(bullets, statuses, inputs.registry),
        *(unverified_item(failure, CLIENT_CHECK_REASON) for failure in client_checks),
    )
    return CoverMessage(
        bullets=bullets,
        statuses=statuses,
        text=cover_message_text(
            bullets,
            statuses,
            program_name=inputs.program_name,
            meeting_date=inputs.meeting_date,
            registry=inputs.registry,
        ),
        open_items=open_items,
        check=check_cover_message_matches_summary(
            bullets, statuses, summary, inputs.state, inputs.registry
        ),
        client_checks=client_checks,
    )
