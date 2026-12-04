"""What the judge scores: pieces of real agent output that code cannot score (FR-51).

From a run: each Claim that needs a support verdict with the text it cites (built by the
product's own :func:`~delivery_copilot.domain.claim_support.support_pair`), each Risk's description,
and the statements of each analyst part together (tone). From the Pack writer's first draft:
the text of each slide (tone). Numbers, IDs and Citations are left to code's own checks, and
a suspected-injection reason is never judged.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from typing import Final

from delivery_contracts.analyst_output import AnalystOutput
from delivery_contracts.base import ContractModel, Text
from delivery_contracts.facts import FactRegistry
from delivery_contracts.raid import RaidType, RiskAnalystOutput
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.claim_support import SupportPair, cited_texts, support_pair
from delivery_copilot.domain.claims import analyst_claims
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.number_checks import split_fact_tokens
from delivery_copilot.domain.pack_checks import pack_text_blocks
from delivery_copilot.domain.pack_draft import SlideKey
from delivery_copilot.domain.pack_versions import PackVersion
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


def _support_item(part: str, location: str, pair: SupportPair) -> JudgeItem:
    return JudgeItem(
        rubric=RubricId.CLAIM_SUPPORT,
        text=pair.text,
        evidence=pair.evidence,
        part=part,
        location=location,
    )


def _part_items(
    part: str, output: AnalystOutput, texts: Mapping[str, str], registry: FactRegistry
) -> Iterator[JudgeItem]:
    claims = [claim for claim in analyst_claims(output) if not claim.is_injection_reason]
    for claim in claims:
        pair = support_pair(claim, texts)
        if pair is not None:
            yield _support_item(part, claim.location, pair)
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
    texts = cited_texts(started.snapshot)
    return tuple(
        item
        for part in started.agents.parts
        if part.status is AgentPartStatus.COMPLETED and isinstance(part.output, AnalystOutput)
        for item in _part_items(part.part, part.output, texts, started.computed.registry)
    )


def rejected_claim_items(started: StartedRun) -> tuple[JudgeItem, ...]:
    """Return the Claims the support verifier rejected, as they stood before their revision.

    They are examples to label, never output to score: what the analyst wrote next replaced
    them.
    """
    return tuple(
        _support_item(part.part, judged.location, judged.pair)
        for part in (() if started.agents is None else started.agents.parts)
        for judged in part.judged_claims
        if not judged.finding.supports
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
