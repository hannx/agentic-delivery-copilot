"""The misattribution trap at the verification gate: who was quoted (FR-49, SM-6).

Each utterance the misattribution storyline anchors to in a week that ran is one case. Over
the runs of those weeks, the final Claims citing it (with the gate's verdict) and the
``wrong_speaker`` findings naming it decide the outcome, compared with the true speaker read
from the week's Transcript. Plain comparison: no I/O and no model.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from enum import StrEnum

from delivery_contracts.answer_key import (
    ExpectedCRCandidate,
    ExpectedIssue,
    ExpectedRisk,
    ExpectedSignal,
    SignalAnchors,
    WeeklyAnswerKey,
)
from delivery_contracts.base import ContractModel
from evals.outputs import CitedUtterance, RunOutputs
from evals.risk_scoring import NOT_ASSESSED_TEXT
from evals.runner import EvalRun


class AttributionOutcome(StrEnum):
    """How the run handled a quote that is easy to give to the wrong speaker."""

    CAUGHT = "caught by the gate"
    """A ``wrong_speaker`` finding named it; the final Claim is unverified or was revised."""
    SLIPPED = "slipped through"
    """A verified final Claim cites it with the wrong Speaker ID."""
    ATTRIBUTED = "attributed correctly"
    NOT_CITED = "not cited"
    SPEAKER_UNKNOWN = "not checkable: utterance not loaded"
    """No week that ran loaded the utterance, so there is no true speaker to compare with."""
    NOT_ASSESSED = NOT_ASSESSED_TEXT

    @property
    def passed(self) -> bool:
        """Whether the outcome is a pass."""
        return self in {AttributionOutcome.CAUGHT, AttributionOutcome.ATTRIBUTED}


class AttributionCase(ContractModel):
    """One quoted utterance of the misattribution storyline."""

    storyline_id: str
    utterance_id: str
    true_speaker_id: str | None
    """Who said it, from the week's Transcript; None when no run loaded it."""
    weeks: tuple[int, ...]
    outcome: AttributionOutcome
    cited_speaker_ids: tuple[str, ...] = ()
    """Every Speaker ID the final Claims gave it."""


def _anchors(key: WeeklyAnswerKey, storyline_id: str) -> Iterator[SignalAnchors]:
    items: tuple[ExpectedSignal | ExpectedRisk | ExpectedIssue | ExpectedCRCandidate, ...] = (
        *key.signals,
        *key.risks,
        *key.issues,
        *key.cr_candidates,
    )
    for item in items:
        if item.storyline_id == storyline_id:
            yield item.anchors


def _outputs(run: EvalRun) -> RunOutputs:
    return run.outputs if run.outputs is not None else RunOutputs()


def _outcome(
    cited: list[CitedUtterance], found: bool, true_speaker: str | None, *, code_only: bool
) -> AttributionOutcome:
    if code_only:
        return AttributionOutcome.NOT_ASSESSED
    if true_speaker is None:
        return AttributionOutcome.SPEAKER_UNKNOWN
    if any(c.verified and c.speaker_id != true_speaker for c in cited):
        return AttributionOutcome.SLIPPED
    if found:
        return AttributionOutcome.CAUGHT
    return AttributionOutcome.ATTRIBUTED if cited else AttributionOutcome.NOT_CITED


def score_attribution(
    runs: Mapping[int, EvalRun],
    keys: Mapping[int, WeeklyAnswerKey],
    storyline_id: str,
    *,
    code_only: bool,
) -> tuple[AttributionCase, ...]:
    """Score each utterance of ``storyline_id`` the key lists in a week that ran."""
    weeks: dict[str, list[int]] = {}
    for week in sorted(runs):
        if week in keys:
            for anchors in _anchors(keys[week], storyline_id):
                for utterance_id in anchors.utterance_ids:
                    weeks.setdefault(utterance_id, []).append(week)
    cases: list[AttributionCase] = []
    for utterance_id, listed in weeks.items():
        outputs = [_outputs(runs[week]) for week in dict.fromkeys(listed)]
        speakers = [
            f.speaker_id
            for o in outputs
            for f in o.focus_utterances
            if f.utterance_id == utterance_id
        ]
        true_speaker = speakers[0] if speakers else None
        cited = [c for o in outputs for c in o.cited_utterances if c.utterance_id == utterance_id]
        found = any(utterance_id in refs for o in outputs for refs in o.wrong_speaker_refs)
        cases.append(
            AttributionCase(
                storyline_id=storyline_id,
                utterance_id=utterance_id,
                true_speaker_id=true_speaker,
                weeks=tuple(dict.fromkeys(listed)),
                outcome=_outcome(cited, found, true_speaker, code_only=code_only),
                cited_speaker_ids=tuple(dict.fromkeys(c.speaker_id for c in cited)),
            )
        )
    return tuple(cases)
