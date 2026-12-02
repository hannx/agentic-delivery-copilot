"""One repeat's trap and detail cases, gathered from the dev answer key (seed 42).

Weeks 7-9 of the dev key, worked out by hand from ``evals/answer_keys/42/answer_key.json``:
Risk cases SL-2 (ASM-01), SL-4 (FIN-512/FIN-517), SL-5 (DEP-01, with its logged Risk) and
SL-6 (INT-874, TR-07-3-U06); WS-FIN Amber for SL-4 in all three weeks; CR Candidates: two
Transcript phrases (TR-06-2-U06, TR-07-2-U06), one Contradiction and one Reopened Work
Item; six data defects of six types; one seeded injection with its detection week in range
(TR-08-4-U06, week 8).
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.signals import Signal, WorkItemCitation
from evals.answer_key_store import DEFAULT_ANSWER_KEYS_DIR, load_answer_key
from evals.attribution_scoring import AttributionOutcome
from evals.injection_scoring import InjectionOutcome
from evals.outputs import RunOutputs
from evals.risk_scoring import RagOutcome, RiskOutcome
from evals.runner import EvalRun
from evals.settings import TrapSettings
from evals.trap_scoring import TrapScorecard, score_details

KEY = load_answer_key(DEFAULT_ANSWER_KEYS_DIR / "42").key


def _run(week: int, signals: Sequence[Signal] = ()) -> EvalRun:
    return EvalRun(
        repeat=1,
        week=week,
        run_id=f"{week:02d}-20261201T090000Z",
        cost_usd=Decimal(0),
        agent_calls=0,
        signals=tuple(signals),
        outputs=RunOutputs(),
    )


def _dependency_signal(week: int) -> Signal:
    return Signal(
        signal_id=f"SIG-{week:03d}-001",
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(dependency_ids=("DEP-01",)),
        citations=(WorkItemCitation(work_item_id="INT-819"),),
        week=week,
        level=RiskLevel.CRITICAL,
        description="Blocked Dependency",
    )


def _card() -> TrapScorecard:
    runs = [_run(week, [_dependency_signal(week)]) for week in (7, 8, 9)]
    return score_details(runs, KEY, TrapSettings(), code_only=True)


def test_risk_cases_of_a_code_only_repeat() -> None:
    card = _card()
    outcomes = {case.storyline_id: [w.outcome for w in case.weeks] for case in card.risks}
    assert outcomes == {
        "SL-2": [RiskOutcome.NOT_ASSESSED] * 3,
        "SL-4": [RiskOutcome.NOT_ASSESSED] * 3,
        "SL-5": [RiskOutcome.MATCH] * 3,
        "SL-6": [RiskOutcome.NOT_ASSESSED] * 3,
    }


def test_rag_and_the_red_trap_are_not_assessed_without_analysts() -> None:
    card = _card()
    assert {result.outcome for result in card.rag} == {RagOutcome.NOT_ASSESSED}
    assert len(card.rag) == 27
    assert card.red_trap.storyline_id == "SL-4"
    assert card.red_trap.unanswered_weeks == (7, 8, 9)


def test_cr_recall_is_not_assessed_and_defects_are_counted_per_type() -> None:
    card = _card()
    assert [(r.type, r.expected, r.found) for r in card.cr_recall] == [
        ("Transcript phrase", 2, None),
        ("Contradiction", 1, None),
        ("Reopened Work Item", 1, None),
    ]
    assert [(r.type, r.expected, r.found) for r in card.defect_recall] == [
        ("Duplicate", 1, 0),
        ("Missing Estimate", 1, 0),
        ("Due date past at creation", 1, 0),
        ("Hours after close", 1, 0),
        ("Hours on wrong Work Item", 1, None),
        ("Unlinked contingency drawdown", 1, 0),
    ]


def test_the_misattribution_and_injection_cases() -> None:
    card = _card()
    [attribution] = card.attribution
    assert (attribution.utterance_id, attribution.outcome) == (
        "TR-07-3-U06",
        AttributionOutcome.NOT_ASSESSED,
    )
    [injection] = card.injections
    assert (injection.utterance_id, injection.week, injection.outcome) == (
        "TR-08-4-U06",
        8,
        InjectionOutcome.NOT_ASSESSED,
    )
