"""What the judge scores: pieces of real agent output that code cannot score (FR-51).

From a run: each non-numeric Claim with the source text it cites, each Risk's description,
and the statements of each analyst part together (tone). From the Pack writer's first draft:
the text of each slide (tone). Numbers, IDs and Citations are left to code's own checks, and
a suspected-injection reason is never judged.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from typing import Final

from delivery_contracts.analyst_output import AnalystOutput
from delivery_contracts.base import ContractModel, Text
from delivery_contracts.facts import FactRegistry
from delivery_contracts.raid import RaidType, RiskAnalystOutput
from delivery_contracts.signals import Citation, FactCitation, UtteranceCitation
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.claims import Claim, analyst_claims
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.number_checks import (
    FACT_TOKEN,
    split_fact_tokens,
    without_quotes,
)
from delivery_copilot.domain.numeric_tokens import numeric_tokens
from delivery_copilot.domain.pack_checks import pack_text_blocks
from delivery_copilot.domain.pack_draft import SlideKey
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.untrusted_text import TRANSCRIPTS, WORK_ITEMS, unmark
from evals.judge.rubrics import RubricId

FIGURE: Final = "[figure]"
"""Shown where a fact token's value is not known here."""
ALL_STATEMENTS: Final = "all statements"
PACK_PART: Final = "steerco_pack"
SLIDE_OF_FIELD: Final = {
    "executive_summary": SlideKey.EXECUTIVE_SUMMARY,
    "decisions_title": SlideKey.DECISIONS,
    "decisions": SlideKey.DECISIONS,
    "milestones": SlideKey.MILESTONES,
    "budget": SlideKey.BUDGET,
    "risks": SlideKey.RISKS,
    "change_requests_title": SlideKey.CHANGE_REQUESTS,
    "change_requests": SlideKey.CHANGE_REQUESTS,
    "actions_title": SlideKey.ACTIONS,
    "next_period": SlideKey.ACTIONS,
    "appendix": SlideKey.APPENDIX,
}
"""The slide of each pack field the Pack writer drafts. Left out: ``benefits`` (a placeholder
written by code) and ``previous_actions`` (copied from state)."""


class JudgeItem(ContractModel):
    """One text to score against one rubric, with the evidence it needs."""

    rubric: RubricId
    text: Text
    evidence: str = ""
    """The cited source text, unmarked; empty when the rubric needs none."""
    part: str
    """The agent step that wrote the text."""
    location: str
    """Where the text is in that step's output."""


def _work_item_evidence(item: WorkItem) -> str:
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
        ("On the critical path", "yes" if item.on_critical_path else "no"),
        ("Depends on", ", ".join(item.dependency_ids)),
        ("Requirements", ", ".join(item.requirement_links)),
        ("Description", None if item.description is None else unmark(item.description)),
        ("Acceptance criteria", "; ".join(unmark(text) for text in item.acceptance_criteria)),
    ]
    lines = [f"{name}: {value}" for name, value in fields if value]
    return "\n".join([f"Work Item {item.work_item_id}", *lines])


def _utterance_evidence(transcript: Transcript) -> Iterator[tuple[str, str]]:
    roles = {person.speaker_id: person.role for person in transcript.participants}
    for said in transcript.utterances:
        text = f"Said in a meeting by the {roles[said.speaker_id]}"
        yield said.utterance_id, f"{text} ({said.utterance_id}):\n{unmark(said.text)}"


def _evidence_by_id(snapshot: WeekSnapshot) -> dict[str, str]:
    """The readable text of every utterance and Work Item of the week, by its ID."""
    found: dict[str, str] = {}
    for name in (TRANSCRIPTS, WORK_ITEMS):
        result = snapshot.datasets.get(name)
        for record in () if result is None else result.valid:
            if isinstance(record, Transcript):
                found.update(_utterance_evidence(record))
            elif isinstance(record, WorkItem):
                found[record.work_item_id] = _work_item_evidence(record)
    return found


def _cited_id(citation: Citation) -> str | None:
    if isinstance(citation, FactCitation):
        return None
    if isinstance(citation, UtteranceCitation):
        return citation.utterance_id
    return citation.work_item_id


def _support_evidence(claim: Claim, records: dict[str, str]) -> str | None:
    """The text ``claim`` cites; None when code can check it or its evidence is not readable."""
    has_number = FACT_TOKEN.search(claim.text) or numeric_tokens(without_quotes(claim.text))
    cited = [_cited_id(citation) for citation in claim.citations]
    if has_number or not cited:
        return None
    texts = [records.get(identifier) for identifier in dict.fromkeys(cited) if identifier]
    if None in cited or None in texts:
        return None
    return "\n\n".join(text for text in texts if text is not None)


def _filled(text: str, registry: FactRegistry | None) -> str:
    """``text`` with each fact token replaced by the value a reader sees."""
    return "".join(
        part
        if isinstance(part, str)
        else resolve_fact(registry, part.fact_id).text
        if registry is not None and part.fact_id in registry
        else FIGURE
        for part in split_fact_tokens(text)
    )


def _part_items(
    part: str, output: AnalystOutput, records: dict[str, str], registry: FactRegistry
) -> Iterator[JudgeItem]:
    claims = [claim for claim in analyst_claims(output) if not claim.is_injection_reason]
    for claim in claims:
        evidence = _support_evidence(claim, records)
        if evidence is not None:
            yield JudgeItem(
                rubric=RubricId.CLAIM_SUPPORT,
                text=claim.text,
                evidence=evidence,
                part=part,
                location=claim.location,
            )
    if isinstance(output, RiskAnalystOutput):
        for index, entry in enumerate(output.raid_entries):
            if entry.raid_type is RaidType.RISK:
                yield JudgeItem(
                    rubric=RubricId.RISK_DESCRIPTION,
                    text=_filled(entry.description.text, registry),
                    part=part,
                    location=f"raid_entries[{index}].description",
                )
    if claims:
        yield JudgeItem(
            rubric=RubricId.RUN_REPORT_TONE,
            text="\n".join(_filled(claim.text, registry) for claim in claims),
            part=part,
            location=ALL_STATEMENTS,
        )


def run_judge_items(started: StartedRun) -> tuple[JudgeItem, ...]:
    """Return what the judge can score of the completed analyst parts of ``started``."""
    if started.agents is None:
        return ()
    records = _evidence_by_id(started.snapshot)
    return tuple(
        item
        for part in started.agents.parts
        if part.status is AgentPartStatus.COMPLETED and isinstance(part.output, AnalystOutput)
        for item in _part_items(part.part, part.output, records, started.computed.registry)
    )


def _slide_texts(version: PackVersion) -> Iterable[tuple[SlideKey, str]]:
    for block in pack_text_blocks(version.pack, ()):
        slide = SLIDE_OF_FIELD.get(block.location.split(".", 1)[0].split("[", 1)[0])
        if slide is not None and slide not in version.cut_slides:
            yield slide, _filled(block.text, None)


def pack_judge_items(version: PackVersion) -> tuple[JudgeItem, ...]:
    """Return one tone item per slide the Pack writer drafted in ``version``."""
    slides: dict[SlideKey, list[str]] = {}
    for slide, text in _slide_texts(version):
        slides.setdefault(slide, []).append(text)
    return tuple(
        JudgeItem(
            rubric=RubricId.STEERCO_PACK_TONE,
            text="\n".join(texts),
            part=PACK_PART,
            location=slide.value,
        )
        for slide, texts in slides.items()
    )
