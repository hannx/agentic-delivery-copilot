"""Which Claims need a Citation support verdict, and the text they are judged with (FR-39).

Code proves that a Citation exists and that a quote is word for word; it cannot read whether
the cited text supports what the analyst wrote around it. Those Claims go to a model
(Story 3.10): a Statement in the analyst's own words, with no figure, that cites only records
of the week. :func:`support_pair` is the one place that builds the text a Claim is judged
with: the support verifier, the author who labels Claims and the eval judge all read it.

What a verdict says is written here (:func:`support_result`), never by the model.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from typing import Final

from delivery_contracts.base import ContractModel
from delivery_contracts.context import Dependency
from delivery_contracts.error_log import ErrorType
from delivery_contracts.program import Program
from delivery_contracts.signals import Citation, FactCitation, UtteranceCitation
from delivery_contracts.support_verifier import SupportFinding
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claims import Claim
from delivery_copilot.domain.number_checks import FACT_TOKEN, without_quotes
from delivery_copilot.domain.numeric_tokens import numeric_tokens
from delivery_copilot.domain.runs import WeekSnapshot, last_day_of_week
from delivery_copilot.domain.untrusted_text import TRANSCRIPTS, WORK_ITEMS, unmark

CITATION_SUPPORT: Final = "citation_support"
DEPENDENCIES: Final = "dependencies"
PROGRAM: Final = "program"
FINDING_TEXTS: Final[Mapping[SupportFinding, str]] = {
    SupportFinding.SAYS_LESS: "the cited text says less than the Claim",
    SupportFinding.OTHER_SUBJECT: "the cited text is about another subject",
    SupportFinding.SAYS_OPPOSITE: "the cited text says the opposite of the Claim",
}
"""Why a Claim is not supported: the only words about it that leave the verifier."""

CAUGHT_CAVEAT: Final = "some examples were chosen because this verifier had rejected them"
"""Said wherever the share of caught Claims is shown: it looks better than on fresh text."""


@dataclass(frozen=True)
class SupportPair:
    """A Claim's text and the readable text it cites: what a support verdict is about."""

    text: str
    evidence: str


@dataclass(frozen=True)
class JudgedClaim:
    """One verdict of the support verifier on a Claim as it stood when it was judged."""

    location: str
    pair: SupportPair
    finding: SupportFinding


def _dependency_text(dependency: Dependency) -> str:
    standing = f"{dependency.status.value}, needed by {dependency.needed_by}"
    return f"Dependency {dependency.dependency_id}: {dependency.description} ({standing})"


def _work_item_text(item: WorkItem, dependencies: Mapping[str, str], as_of: date | None) -> str:
    """The item's fields, as of which day, and how its Dependencies stand.

    Dependencies cannot be cited themselves, and without the day no date can be called past.
    """
    changes = "; ".join(
        f"{change.status.value} since {change.changed_at.date()}" for change in item.status_history
    )
    fields = [
        ("Title", unmark(item.title)),
        ("Type", item.type.value),
        ("Severity", None if item.severity is None else item.severity.value),
        ("Workstream", item.workstream_id),
        ("Owner role", item.owner_role),
        ("Status history", changes),
        ("Estimate hours", None if item.estimate_hours is None else str(item.estimate_hours)),
        ("Logged hours", str(sum(entry.hours for entry in item.logged_hours))),
        ("Created", str(item.created_at.date())),
        ("Baseline dates", f"{item.baseline_start} to {item.baseline_due}"),
        ("Current dates", f"{item.current_start} to {item.current_due}"),
        ("Last day of the reporting week", None if as_of is None else str(as_of)),
        ("On the critical path", "yes" if item.on_critical_path else "no"),
        ("Depends on", ", ".join(item.dependency_ids)),
        ("Requirements", ", ".join(item.requirement_links)),
        ("Description", None if item.description is None else unmark(item.description)),
        ("Acceptance criteria", "; ".join(unmark(text) for text in item.acceptance_criteria)),
    ]
    lines = [f"{name}: {value}" for name, value in fields if value]
    waits_for = [dependencies[key] for key in item.dependency_ids if key in dependencies]
    return "\n".join([f"Work Item {item.work_item_id}", *lines, *waits_for])


def _utterance_texts(transcript: Transcript) -> Iterator[tuple[str, str]]:
    roles = {person.speaker_id: person.role for person in transcript.participants}
    for said in transcript.utterances:
        text = f"Said in a meeting by the {roles[said.speaker_id]}"
        yield said.utterance_id, f"{text} ({said.utterance_id}):\n{unmark(said.text)}"


def _records(snapshot: WeekSnapshot, name: str) -> tuple[ContractModel, ...]:
    result = snapshot.datasets.get(name)
    return () if result is None else result.valid


def cited_texts(snapshot: WeekSnapshot) -> dict[str, str]:
    """The readable text of every utterance and Work Item of the week, by its ID."""
    dependencies = {
        record.dependency_id: _dependency_text(record)
        for record in _records(snapshot, DEPENDENCIES)
        if isinstance(record, Dependency)
    }
    programs = [r for r in _records(snapshot, PROGRAM) if isinstance(r, Program)]
    as_of = last_day_of_week(programs[0], snapshot.week) if programs else None
    found: dict[str, str] = {}
    for record in (*_records(snapshot, TRANSCRIPTS), *_records(snapshot, WORK_ITEMS)):
        if isinstance(record, Transcript):
            found.update(_utterance_texts(record))
        elif isinstance(record, WorkItem):
            found[record.work_item_id] = _work_item_text(record, dependencies, as_of)
    return found


def _cited_id(citation: Citation) -> str | None:
    if isinstance(citation, FactCitation):
        return None
    if isinstance(citation, UtteranceCitation):
        return citation.utterance_id
    return citation.work_item_id


def _cited_ids(claim: Claim) -> tuple[str | None, ...]:
    return tuple(dict.fromkeys(_cited_id(citation) for citation in claim.citations))


def is_only_quote(text: str) -> bool:
    """Whether ``text`` holds nothing but quotes, which code checks word for word."""
    return not any(character.isalnum() for character in without_quotes(text))


def support_pair(claim: Claim, texts: Mapping[str, str]) -> SupportPair | None:
    """Return ``claim`` with the text it cites; None when it needs no support verdict.

    None for a suspected-injection reason, a Claim that is only a quote, holds a figure,
    cites a fact or cites nothing, and one whose cited record has no readable text.
    """
    has_figure = FACT_TOKEN.search(claim.text) or numeric_tokens(without_quotes(claim.text))
    if claim.is_injection_reason or has_figure or is_only_quote(claim.text):
        return None
    cited = [
        None if identifier is None else texts.get(identifier) for identifier in _cited_ids(claim)
    ]
    found = [text for text in cited if text is not None]
    if not found or len(found) < len(cited):
        return None
    return SupportPair(text=claim.text, evidence="\n\n".join(found))


def support_result(finding: SupportFinding, claim: Claim) -> CheckResult:
    """Return the check result of the verifier's ``finding`` on ``claim``, in fixed words."""
    if finding.supports:
        return CheckResult.ok(CITATION_SUPPORT)
    return CheckResult.failed(
        CITATION_SUPPORT,
        ErrorType.UNSUPPORTED_CLAIM,
        FINDING_TEXTS[finding],
        tuple(identifier for identifier in _cited_ids(claim) if identifier is not None),
    )
