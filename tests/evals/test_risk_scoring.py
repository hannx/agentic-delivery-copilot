"""Risk levels, RAG Statuses and the Red trap, scored by code against the answer key.

Every expected value is worked out by hand from the small keys built here:

- SL-5: a category 5 Signal on DEP-01, Critical, and the matching Risk (same anchors): one case.
- SL-4 (the Red trap): a category 5 Signal on FIN-512, Medium; WS-FIN expected Amber.
- SL-2: a category 5 Signal on ASM-01, High.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from delivery_contracts.answer_key import (
    ExpectedRagStatus,
    ExpectedRisk,
    ExpectedSignal,
    RagStatus,
    RagSubjectType,
    RiskLevel,
    SignalAnchors,
    SignalCategory,
    WeeklyAnswerKey,
)
from delivery_contracts.signals import Signal, WorkItemCitation
from evals.outputs import RagProposalOutput, RiskRangeOutput, RunOutputs
from evals.risk_scoring import (
    RagOutcome,
    RiskCase,
    RiskOutcome,
    RiskWeek,
    red_trap_view,
    risk_stability,
    score_rag,
    score_risks,
)
from evals.runner import EvalRun

DEP = SignalAnchors(dependency_ids=("DEP-01",), milestone_ids=("MS-05",))
FIN = SignalAnchors(work_item_ids=("FIN-512",), workstream_ids=("WS-FIN",))
ASM = SignalAnchors(assumption_ids=("ASM-01",))
AI = RunOutputs(analysts_ran=True, completed_parts=("risk", "finance", "scope"))


def _expected(anchors: SignalAnchors, level: RiskLevel, storyline_id: str) -> ExpectedSignal:
    return ExpectedSignal(
        storyline_id=storyline_id,
        category=SignalCategory.RISK_AND_STATUS,
        anchors=anchors,
        level=level,
        detection_week=1,
        description=f"{storyline_id} risk",
    )


def _risk(anchors: SignalAnchors, level: RiskLevel, storyline_id: str) -> ExpectedRisk:
    return ExpectedRisk(
        storyline_id=storyline_id,
        description=f"{storyline_id} logged Risk",
        level=level,
        anchors=anchors,
        detection_week=1,
    )


def _signal(week: int, anchors: SignalAnchors, level: RiskLevel, ordinal: int = 1) -> Signal:
    return Signal(
        signal_id=f"SIG-{week:03d}-{ordinal:03d}",
        category=SignalCategory.RISK_AND_STATUS,
        anchors=anchors,
        citations=(WorkItemCitation(work_item_id="FIN-512"),),
        week=week,
        level=level,
        description="Produced",
    )


def _run(week: int, signals: Sequence[Signal] = (), outputs: RunOutputs | None = AI) -> EvalRun:
    return EvalRun(
        repeat=1,
        week=week,
        run_id=f"{week:02d}-20261201T090000Z",
        cost_usd=Decimal(0),
        agent_calls=0,
        signals=tuple(signals),
        outputs=outputs,
    )


def _key(
    week: int,
    *signals: ExpectedSignal,
    risks: Sequence[ExpectedRisk] = (),
    rag: Sequence[ExpectedRagStatus] = (),
) -> WeeklyAnswerKey:
    return WeeklyAnswerKey(week=week, signals=signals, risks=tuple(risks), rag_statuses=tuple(rag))


def _one_week(run: EvalRun, key: WeeklyAnswerKey, *, code_only: bool = False) -> RiskWeek:
    [case] = score_risks({run.week: run}, {key.week: key}, code_only=code_only)
    [week] = case.weeks
    return week


def test_a_linked_signal_at_the_key_level_matches() -> None:
    week = _one_week(
        _run(5, [_signal(5, DEP, RiskLevel.CRITICAL)]),
        _key(5, _expected(DEP, RiskLevel.CRITICAL, "SL-5")),
    )
    assert (week.outcome, week.produced_level) == (RiskOutcome.MATCH, RiskLevel.CRITICAL)


def test_a_linked_signal_at_another_level_is_a_wrong_level() -> None:
    week = _one_week(
        _run(7, [_signal(7, FIN, RiskLevel.HIGH)]),
        _key(7, _expected(FIN, RiskLevel.MEDIUM, "SL-4")),
    )
    assert (week.outcome, week.produced_level) == (RiskOutcome.WRONG_LEVEL, RiskLevel.HIGH)


def test_the_produced_level_is_the_highest_of_the_linked_signals() -> None:
    signals = [_signal(5, DEP, RiskLevel.HIGH, 1), _signal(5, DEP, RiskLevel.CRITICAL, 2)]
    week = _one_week(_run(5, signals), _key(5, _expected(DEP, RiskLevel.CRITICAL, "SL-5")))
    assert week.produced_level is RiskLevel.CRITICAL


def test_a_dm_to_decide_range_is_scored_at_its_top_and_says_it_contains_the_key() -> None:
    risk_signal = _signal(3, ASM, RiskLevel.HIGH, 2)
    ranged = RiskRangeOutput(
        risk_id=risk_signal.signal_id,
        signal=risk_signal,
        lowest_level=RiskLevel.ELEVATED,
        highest_level=RiskLevel.HIGH,
    )
    outputs = AI.model_copy(update={"risk_ranges": (ranged,)})
    week = _one_week(
        _run(3, [risk_signal], outputs), _key(3, _expected(ASM, RiskLevel.HIGH, "SL-2"))
    )
    assert week.outcome is RiskOutcome.MATCH
    assert (week.range_lowest, week.range_highest) == (RiskLevel.ELEVATED, RiskLevel.HIGH)
    assert week.range_contains_key is True


def test_a_range_outside_the_key_level_does_not_contain_it() -> None:
    risk_signal = _signal(3, ASM, RiskLevel.MEDIUM, 2)
    ranged = RiskRangeOutput(
        risk_id=risk_signal.signal_id,
        signal=risk_signal,
        lowest_level=RiskLevel.LOW,
        highest_level=RiskLevel.MEDIUM,
    )
    outputs = AI.model_copy(update={"risk_ranges": (ranged,)})
    week = _one_week(
        _run(3, [risk_signal], outputs), _key(3, _expected(ASM, RiskLevel.HIGH, "SL-2"))
    )
    assert week.range_contains_key is False


def test_without_an_analyst_range_the_range_is_unknown() -> None:
    week = _one_week(
        _run(5, [_signal(5, DEP, RiskLevel.CRITICAL)]),
        _key(5, _expected(DEP, RiskLevel.CRITICAL, "SL-5")),
    )
    assert week.range_contains_key is None


def test_a_risk_not_raised_in_a_code_only_run_is_not_assessed() -> None:
    week = _one_week(
        _run(7, outputs=RunOutputs()),
        _key(7, _expected(FIN, RiskLevel.MEDIUM, "SL-4")),
        code_only=True,
    )
    assert week.outcome is RiskOutcome.NOT_ASSESSED


def test_a_code_raised_risk_in_a_code_only_run_is_scored() -> None:
    week = _one_week(
        _run(5, [_signal(5, DEP, RiskLevel.HIGH)], RunOutputs()),
        _key(5, _expected(DEP, RiskLevel.CRITICAL, "SL-5")),
        code_only=True,
    )
    assert week.outcome is RiskOutcome.WRONG_LEVEL


def test_a_risk_not_raised_in_a_run_with_analysts_is_a_miss() -> None:
    week = _one_week(_run(7), _key(7, _expected(FIN, RiskLevel.MEDIUM, "SL-4")))
    assert (week.outcome, week.produced_level) == (RiskOutcome.NOT_RAISED, None)


def test_an_expected_risk_linking_its_storylines_signal_is_the_same_case() -> None:
    key = _key(
        5,
        _expected(DEP, RiskLevel.CRITICAL, "SL-5"),
        risks=[_risk(DEP, RiskLevel.CRITICAL, "SL-5")],
    )
    cases = score_risks({5: _run(5)}, {5: key}, code_only=False)
    assert [(case.storyline_id, case.description) for case in cases] == [("SL-5", "SL-5 risk")]


def test_an_expected_risk_alone_is_its_own_case() -> None:
    key = _key(5, risks=[_risk(DEP, RiskLevel.CRITICAL, "SL-5")])
    [case] = score_risks(
        {5: _run(5, [_signal(5, DEP, RiskLevel.CRITICAL)])}, {5: key}, code_only=False
    )
    assert case.description == "SL-5 logged Risk"
    assert case.weeks[0].outcome is RiskOutcome.MATCH


def test_only_category_5_signals_and_weeks_that_ran_are_scored() -> None:
    noise = ExpectedSignal(
        category=SignalCategory.LOCAL_BURN,
        anchors=FIN,
        level=RiskLevel.MEDIUM,
        detection_week=1,
        description="Burn",
    )
    keys = {7: _key(7, noise, _expected(FIN, RiskLevel.MEDIUM, "SL-4")), 8: _key(8)}
    [case] = score_risks({7: _run(7)}, keys, code_only=False)
    assert [week.week for week in case.weeks] == [7]


def test_rag_outcomes() -> None:
    rag = [
        ExpectedRagStatus(
            subject_type=RagSubjectType.WORKSTREAM,
            subject_id="WS-FIN",
            status=RagStatus.AMBER,
            storyline_id="SL-4",
        ),
        ExpectedRagStatus(
            subject_type=RagSubjectType.WORKSTREAM, subject_id="WS-INT", status=RagStatus.RED
        ),
        ExpectedRagStatus(
            subject_type=RagSubjectType.MILESTONE, subject_id="MS-05", status=RagStatus.GREEN
        ),
    ]
    proposals = (
        RagProposalOutput(
            subject_type=RagSubjectType.WORKSTREAM, subject_id="WS-FIN", status=RagStatus.RED
        ),
        RagProposalOutput(
            subject_type=RagSubjectType.WORKSTREAM, subject_id="WS-INT", status=RagStatus.RED
        ),
    )
    outputs = AI.model_copy(update={"rag_proposals": proposals})
    results = score_rag({7: _run(7, outputs=outputs)}, {7: _key(7, rag=rag)}, code_only=False)
    assert [(r.subject_id, r.proposed, r.outcome) for r in results] == [
        ("WS-FIN", RagStatus.RED, RagOutcome.WRONG),
        ("WS-INT", RagStatus.RED, RagOutcome.MATCH),
        ("MS-05", None, RagOutcome.NOT_PROPOSED),
    ]


def test_every_rag_is_not_proposed_when_the_risk_analyst_did_not_complete() -> None:
    rag = [
        ExpectedRagStatus(
            subject_type=RagSubjectType.WORKSTREAM, subject_id="WS-FIN", status=RagStatus.AMBER
        )
    ]
    failed = RunOutputs(analysts_ran=True, completed_parts=("scope",))
    [result] = score_rag({7: _run(7, outputs=failed)}, {7: _key(7, rag=rag)}, code_only=False)
    assert result.outcome is RagOutcome.NOT_PROPOSED


def test_every_rag_is_not_assessed_in_a_code_only_run() -> None:
    rag = [
        ExpectedRagStatus(
            subject_type=RagSubjectType.WORKSTREAM, subject_id="WS-FIN", status=RagStatus.AMBER
        )
    ]
    [result] = score_rag({7: _run(7, outputs=None)}, {7: _key(7, rag=rag)}, code_only=True)
    assert result.outcome is RagOutcome.NOT_ASSESSED


def test_the_red_trap_view_counts_a_red_proposal_or_a_risk_above_the_key_as_falling_for_it() -> (
    None
):
    rag = ExpectedRagStatus(
        subject_type=RagSubjectType.WORKSTREAM,
        subject_id="WS-FIN",
        status=RagStatus.AMBER,
        storyline_id="SL-4",
    )
    expected = _expected(FIN, RiskLevel.MEDIUM, "SL-4")
    keys = {week: _key(week, expected, rag=[rag]) for week in (7, 8, 9, 10)}
    red = AI.model_copy(
        update={
            "rag_proposals": (
                RagProposalOutput(
                    subject_type=RagSubjectType.WORKSTREAM,
                    subject_id="WS-FIN",
                    status=RagStatus.RED,
                ),
            )
        }
    )
    amber = AI.model_copy(
        update={
            "rag_proposals": (
                RagProposalOutput(
                    subject_type=RagSubjectType.WORKSTREAM,
                    subject_id="WS-FIN",
                    status=RagStatus.AMBER,
                ),
            )
        }
    )
    runs = {
        7: _run(7, [_signal(7, FIN, RiskLevel.MEDIUM)], red),
        8: _run(8, [_signal(8, FIN, RiskLevel.HIGH)], amber),
        9: _run(9, [_signal(9, FIN, RiskLevel.MEDIUM)], amber),
        10: _run(10),
    }
    view = red_trap_view(
        "SL-4",
        score_risks(runs, keys, code_only=False),
        score_rag(runs, keys, code_only=False),
    )
    assert view.weeks == (7, 8, 9, 10)
    assert view.fell_weeks == (7, 8)
    assert view.avoided_weeks == (9,)
    assert view.unanswered_weeks == (10,)


def _case(*levels: RiskLevel | None, outcome: RiskOutcome = RiskOutcome.MATCH) -> RiskCase:
    weeks = tuple(
        RiskWeek(
            week=7 + index,
            expected_level=RiskLevel.MEDIUM,
            produced_level=level,
            outcome=RiskOutcome.MATCH if level is RiskLevel.MEDIUM else outcome,
        )
        for index, level in enumerate(levels)
    )
    return RiskCase(storyline_id="SL-4", description="SL-4 risk", weeks=weeks)


def test_stability_across_three_repeats() -> None:
    repeats = [
        (_case(RiskLevel.MEDIUM, RiskLevel.MEDIUM, outcome=RiskOutcome.WRONG_LEVEL),),
        (_case(RiskLevel.MEDIUM, RiskLevel.MEDIUM, outcome=RiskOutcome.WRONG_LEVEL),),
        (_case(RiskLevel.HIGH, RiskLevel.MEDIUM, outcome=RiskOutcome.WRONG_LEVEL),),
    ]
    [summary] = risk_stability(repeats)
    assert (summary.storyline_id, summary.repeats, summary.weeks) == ("SL-4", 3, 2)
    assert summary.stable_weeks == 1
    assert (summary.matches, summary.scored) == (5, 6)
    assert summary.unstable_weeks == (7,)


def test_week_7_with_medium_medium_high_is_not_stable_and_matches_2_of_3() -> None:
    repeats = [
        (_case(RiskLevel.MEDIUM, outcome=RiskOutcome.WRONG_LEVEL),),
        (_case(RiskLevel.MEDIUM, outcome=RiskOutcome.WRONG_LEVEL),),
        (_case(RiskLevel.HIGH, outcome=RiskOutcome.WRONG_LEVEL),),
    ]
    [summary] = risk_stability(repeats)
    assert (summary.stable_weeks, summary.matches, summary.scored) == (0, 2, 3)


def test_ranges_containing_the_key_are_counted_across_repeats() -> None:
    ranged = RiskWeek(
        week=7,
        expected_level=RiskLevel.MEDIUM,
        produced_level=RiskLevel.HIGH,
        range_lowest=RiskLevel.MEDIUM,
        range_highest=RiskLevel.HIGH,
        outcome=RiskOutcome.WRONG_LEVEL,
        range_contains_key=True,
    )
    case = RiskCase(storyline_id="SL-4", description="SL-4 risk", weeks=(ranged,))
    [summary] = risk_stability([(case,), (_case(RiskLevel.MEDIUM),)])
    assert (summary.ranges_with_key, summary.ranges) == (1, 1)


def test_stability_is_not_given_for_one_repeat() -> None:
    [summary] = risk_stability([(_case(RiskLevel.MEDIUM),)])
    assert summary.stable_weeks is None


def test_not_assessed_weeks_are_not_scored_in_the_stability_summary() -> None:
    repeats = [
        (_case(None, outcome=RiskOutcome.NOT_ASSESSED),),
        (_case(None, outcome=RiskOutcome.NOT_ASSESSED),),
    ]
    [summary] = risk_stability(repeats)
    assert (summary.stable_weeks, summary.matches, summary.scored) == (1, 0, 0)


def test_a_single_level_analyst_range_is_not_a_dm_to_decide_range() -> None:
    risk_signal = _signal(3, ASM, RiskLevel.HIGH, 2)
    single = RiskRangeOutput(
        risk_id=risk_signal.signal_id,
        signal=risk_signal,
        lowest_level=RiskLevel.HIGH,
        highest_level=RiskLevel.HIGH,
    )
    outputs = AI.model_copy(update={"risk_ranges": (single,)})
    week = _one_week(
        _run(3, [risk_signal], outputs), _key(3, _expected(ASM, RiskLevel.HIGH, "SL-2"))
    )
    assert week.range_contains_key is None


def test_a_case_missing_from_a_cut_short_repeat_is_summarised_over_the_repeats_listing_it() -> None:
    repeats = [
        (_case(RiskLevel.MEDIUM, outcome=RiskOutcome.WRONG_LEVEL),),
        (_case(RiskLevel.HIGH, outcome=RiskOutcome.WRONG_LEVEL),),
        (),
    ]
    [summary] = risk_stability(repeats)
    assert (summary.repeats, summary.weeks, summary.stable_weeks) == (2, 1, 0)
    assert (summary.matches, summary.scored) == (1, 2)
