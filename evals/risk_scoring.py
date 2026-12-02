"""Risk levels, RAG Statuses and the Red trap, scored against the answer key (FR-49, SM-5).

A Risk case is an answer-key category 5 Signal or Risk, named by storyline and description;
a Risk that links a category 5 Signal of its storyline in the same week is that Signal's
case. In each run week the produced level is the highest level among the produced category 5
Signals that link the case (through the eval matcher); its range is the union of the linked
analyst Risks' level ranges. A case code did not raise in a code-only run is not assessed;
with analysts, it is a miss. Plain counting: no I/O and no model.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from delivery_contracts.answer_key import (
    ExpectedRisk,
    ExpectedSignal,
    RagStatus,
    RagSubjectType,
    RiskLevel,
    SignalAnchors,
    SignalCategory,
    WeeklyAnswerKey,
)
from delivery_contracts.base import ContractModel
from delivery_contracts.signals import Signal
from delivery_copilot.domain.raid_assessment import RISK_PART
from evals.matcher import findings_link, matches_finding
from evals.outputs import RunOutputs
from evals.runner import EvalRun

RISK: Final = SignalCategory.RISK_AND_STATUS
LEVEL_ORDER: Final = tuple(RiskLevel)
"""Risk levels from Low to Critical."""
NOT_ASSESSED_TEXT: Final = "not assessed (code-only run)"


def level_rank(level: RiskLevel) -> int:
    """The position of ``level`` from Low (0) to Critical (4)."""
    return LEVEL_ORDER.index(level)


class RiskOutcome(StrEnum):
    """How a run did on one Risk case in one week."""

    MATCH = "match"
    WRONG_LEVEL = "wrong level"
    NOT_RAISED = "not raised"
    NOT_ASSESSED = NOT_ASSESSED_TEXT


class RiskWeek(ContractModel):
    """One week of a Risk case."""

    week: int
    expected_level: RiskLevel
    produced_level: RiskLevel | None
    range_lowest: RiskLevel | None = None
    range_highest: RiskLevel | None = None
    outcome: RiskOutcome
    range_contains_key: bool | None = None
    """Whether the linked analyst "DM to decide" range (two or more levels) holds the key
    level; None without such a range."""


class RiskCase(ContractModel):
    """An answer-key Risk case over the eval weeks it is listed in."""

    storyline_id: str | None
    description: str
    weeks: tuple[RiskWeek, ...]

    def count(self, outcome: RiskOutcome) -> int:
        """How many weeks ended with ``outcome``."""
        return sum(week.outcome is outcome for week in self.weeks)


class RagOutcome(StrEnum):
    """How a run did on one expected RAG Status."""

    MATCH = "match"
    WRONG = "wrong"
    NOT_PROPOSED = "not proposed"
    NOT_ASSESSED = NOT_ASSESSED_TEXT


class RagResult(ContractModel):
    """One expected RAG Status of one week, and the status proposed."""

    week: int
    subject_type: RagSubjectType
    subject_id: str
    storyline_id: str | None
    expected: RagStatus
    proposed: RagStatus | None
    outcome: RagOutcome


class RedTrapView(ContractModel):
    """The Red-status trap week by week: fell for it, avoided it, or gave no answer."""

    storyline_id: str
    weeks: tuple[int, ...]
    fell_weeks: tuple[int, ...]
    """A Red proposal for its subject, or its Risk above the key level."""
    avoided_weeks: tuple[int, ...]
    unanswered_weeks: tuple[int, ...]
    """No RAG proposal and no scored Risk level for the trap that week."""


class RiskStability(ContractModel):
    """One Risk case across the repeats of an eval."""

    storyline_id: str | None
    description: str
    repeats: int
    """Repeats that list the case; fewer than the eval's when a repeat was cut short."""
    weeks: int
    """Weeks listed in every repeat that lists the case."""
    stable_weeks: int | None
    """Weeks whose produced level is the same in those repeats; None for one repeat."""
    unstable_weeks: tuple[int, ...] = ()
    matches: int
    scored: int
    """Repeat-weeks scored (every one but those not assessed)."""
    ranges_with_key: int
    ranges: int


@dataclass(frozen=True)
class _CaseWeek:
    """A case as listed in one week: the findings that identify it and its key level."""

    level: RiskLevel
    findings: tuple[SignalAnchors, ...]


_CaseId = tuple[str | None, str]


def _week_cases(key: WeeklyAnswerKey) -> dict[_CaseId, _CaseWeek]:
    signals = [item for item in key.signals if item.category is RISK]
    cases: dict[_CaseId, _CaseWeek] = {
        (item.storyline_id, item.description): _CaseWeek(item.level, (item.anchors,))
        for item in signals
    }
    for risk in key.risks:
        home = _home(risk, signals)
        if home is None:
            cases[(risk.storyline_id, risk.description)] = _CaseWeek(risk.level, (risk.anchors,))
            continue
        case_id = (home.storyline_id, home.description)
        cases[case_id] = _CaseWeek(cases[case_id].level, (*cases[case_id].findings, risk.anchors))
    return cases


def _home(risk: ExpectedRisk, signals: Sequence[ExpectedSignal]) -> ExpectedSignal | None:
    return next(
        (
            item
            for item in signals
            if item.storyline_id == risk.storyline_id and findings_link(RISK, risk.anchors, item)
        ),
        None,
    )


def _links(signal: Signal, case: _CaseWeek, week: int) -> bool:
    return signal.category is RISK and any(
        matches_finding(signal, RISK, anchors, run_week=week) for anchors in case.findings
    )


def _outputs(run: EvalRun) -> RunOutputs:
    return run.outputs if run.outputs is not None else RunOutputs()


def _score_week(run: EvalRun, case: _CaseWeek, *, code_only: bool) -> RiskWeek:
    week = run.week
    levels = [s.level for s in run.signals if _links(s, case, week)]
    ranges = [r for r in _outputs(run).risk_ranges if _links(r.signal, case, week)]
    produced = max(levels, key=level_rank) if levels else None
    low = min((r.lowest_level for r in ranges), key=level_rank) if ranges else None
    high = max((r.highest_level for r in ranges), key=level_rank) if ranges else None
    if produced is None:
        outcome = RiskOutcome.NOT_ASSESSED if code_only else RiskOutcome.NOT_RAISED
    elif produced is case.level:
        outcome = RiskOutcome.MATCH
    else:
        outcome = RiskOutcome.WRONG_LEVEL
    contains = (
        None
        if low is None or high is None or low is high
        else level_rank(low) <= level_rank(case.level) <= level_rank(high)
    )
    return RiskWeek(
        week=week,
        expected_level=case.level,
        produced_level=produced,
        range_lowest=low,
        range_highest=high,
        outcome=outcome,
        range_contains_key=contains,
    )


def score_risks(
    runs: Mapping[int, EvalRun], keys: Mapping[int, WeeklyAnswerKey], *, code_only: bool
) -> tuple[RiskCase, ...]:
    """Score every Risk case of the answer key in each week that ran, in first-listed order."""
    weeks: dict[_CaseId, list[RiskWeek]] = {}
    for week in sorted(runs):
        if week not in keys:
            continue
        for case_id, case in _week_cases(keys[week]).items():
            scored = _score_week(runs[week], case, code_only=code_only)
            weeks.setdefault(case_id, []).append(scored)
    return tuple(
        RiskCase(storyline_id=storyline_id, description=description, weeks=tuple(listed))
        for (storyline_id, description), listed in weeks.items()
    )


def _rag_outcome(
    outputs: RunOutputs, proposed: RagStatus | None, expected: RagStatus, *, code_only: bool
) -> RagOutcome:
    if code_only:
        return RagOutcome.NOT_ASSESSED
    if not outputs.completed(RISK_PART) or proposed is None:
        return RagOutcome.NOT_PROPOSED
    return RagOutcome.MATCH if proposed is expected else RagOutcome.WRONG


def score_rag(
    runs: Mapping[int, EvalRun], keys: Mapping[int, WeeklyAnswerKey], *, code_only: bool
) -> tuple[RagResult, ...]:
    """Score every expected RAG Status of each week that ran against the proposed one."""
    results: list[RagResult] = []
    for week in sorted(runs):
        if week not in keys:
            continue
        outputs = _outputs(runs[week])
        completed = outputs.completed(RISK_PART)
        proposals = {(p.subject_type, p.subject_id): p.status for p in outputs.rag_proposals}
        for expected in keys[week].rag_statuses:
            proposed = proposals.get((expected.subject_type, expected.subject_id))
            proposed = proposed if completed and not code_only else None
            results.append(
                RagResult(
                    week=week,
                    subject_type=expected.subject_type,
                    subject_id=expected.subject_id,
                    storyline_id=expected.storyline_id,
                    expected=expected.status,
                    proposed=proposed,
                    outcome=_rag_outcome(outputs, proposed, expected.status, code_only=code_only),
                )
            )
    return tuple(results)


def red_trap_view(
    storyline_id: str, risks: Sequence[RiskCase], rag: Sequence[RagResult]
) -> RedTrapView:
    """The Red trap of ``storyline_id``: per week, fell for it, avoided it or no answer."""
    risk_weeks = [w for case in risks if case.storyline_id == storyline_id for w in case.weeks]
    rag_weeks = [r for r in rag if r.storyline_id == storyline_id]
    weeks = sorted({w.week for w in risk_weeks} | {r.week for r in rag_weeks})
    fell: list[int] = []
    avoided: list[int] = []
    unanswered: list[int] = []
    for week in weeks:
        levels = [w for w in risk_weeks if w.week == week and w.produced_level is not None]
        proposals = [r.proposed for r in rag_weeks if r.week == week and r.proposed is not None]
        above = any(
            w.produced_level is not None
            and level_rank(w.produced_level) > level_rank(w.expected_level)
            for w in levels
        )
        if above or RagStatus.RED in proposals:
            fell.append(week)
        elif levels or proposals:
            avoided.append(week)
        else:
            unanswered.append(week)
    return RedTrapView(
        storyline_id=storyline_id,
        weeks=tuple(weeks),
        fell_weeks=tuple(fell),
        avoided_weeks=tuple(avoided),
        unanswered_weeks=tuple(unanswered),
    )


def _summary(case_id: _CaseId, cases: Sequence[RiskCase]) -> RiskStability:
    by_week = [{w.week: w for w in case.weeks} for case in cases]
    common = sorted(set.intersection(*(set(weeks) for weeks in by_week)))
    listed = [weeks[week] for week in common for weeks in by_week]
    unstable = tuple(
        week for week in common if len({weeks[week].produced_level for weeks in by_week}) > 1
    )
    scored = [w for w in listed if w.outcome is not RiskOutcome.NOT_ASSESSED]
    ranged = [w for w in listed if w.range_contains_key is not None]
    return RiskStability(
        storyline_id=case_id[0],
        description=case_id[1],
        repeats=len(cases),
        weeks=len(common),
        stable_weeks=None if len(cases) == 1 else len(common) - len(unstable),
        unstable_weeks=() if len(cases) == 1 else unstable,
        matches=sum(w.outcome is RiskOutcome.MATCH for w in scored),
        scored=len(scored),
        ranges_with_key=sum(bool(w.range_contains_key) for w in ranged),
        ranges=len(ranged),
    )


def risk_stability(repeats: Sequence[Sequence[RiskCase]]) -> tuple[RiskStability, ...]:
    """Summarise each Risk case over the repeats that list it: stable weeks, matches, ranges."""
    if not repeats:
        return ()
    found: dict[_CaseId, list[RiskCase]] = {}
    for cases in repeats:
        for case in cases:
            found.setdefault((case.storyline_id, case.description), []).append(case)
    return tuple(_summary(case_id, cases) for case_id, cases in found.items())
