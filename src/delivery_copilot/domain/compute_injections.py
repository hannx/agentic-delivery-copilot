"""Compute step ``injections``: one category 7 Signal per suspected injection (FR-46, AD-7).

A Signal-only step. It runs the keyword check of :mod:`delivery_copilot.domain.injections`
over the week's Transcripts and Work Items and raises one Signal, level Medium, per flagged
text, anchored to and citing its utterance (with Speaker ID) or Work Item. The description
names the kind of source only, never the text. The Weekly Run writes the matching Error Log
entries from the same check results.

The step declares no required datasets: each kind is checked when its dataset loaded, so a
Transcripts gap still leaves the Work Items checked (and the other way round). The Run Report
section names any kind that was not checked.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.facts import FactRegistry
from delivery_contracts.signals import SignalProposal, UtteranceCitation, WorkItemCitation
from delivery_copilot.domain.compute import ComputeInputs, ComputeStep
from delivery_copilot.domain.injections import SuspectedInjection, week_injections
from delivery_copilot.domain.untrusted_text import TRANSCRIPTS, WORK_ITEMS

KEY: Final = "injections"
ORDER: Final = 700
DATASETS: Final = (TRANSCRIPTS, WORK_ITEMS)
"""The datasets the check reads; either may be missing without skipping the other."""

INJECTION_LEVEL: Final = RiskLevel.MEDIUM
"""A suspected injection is flagged for the DM, not scored: every such Signal is Medium."""


def _proposal(found: SuspectedInjection, week: int) -> SignalProposal:
    if found.kind == "utterance" and found.speaker_id is not None:
        anchors = SignalAnchors(utterance_ids=(found.source_id,))
        citation: UtteranceCitation | WorkItemCitation = UtteranceCitation(
            utterance_id=found.source_id, speaker_id=found.speaker_id
        )
    else:
        anchors = SignalAnchors(work_item_ids=(found.source_id,))
        citation = WorkItemCitation(work_item_id=found.source_id)
    return SignalProposal(
        category=SignalCategory.DATA_QUALITY,
        anchors=anchors,
        citations=(citation,),
        week=week,
        level=INJECTION_LEVEL,
        description=found.description,
    )


def _signals(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[SignalProposal]:
    """Return one category 7 Signal per suspected injection in the loaded week."""
    return tuple(_proposal(found, inputs.week) for found in week_injections(inputs.snapshot))


COMPUTE: Final = ComputeStep(key=KEY, order=ORDER, datasets=(), signals=_signals)
"""The injection compute step, discovered by its module name."""
