"""Overrides: direction, the record of one, carry-forward, lapses and effective state (FR-25).

Expected values are hand-checked: RAG rank Green < Amber < Red; a Risk Score is likelihood
times impact and is compared with the copilot's score range; a false positive softens; an
accepted CR Candidate hardens and a rejected one softens.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from delivery_contracts.analyst_output import Basis, Statement
from delivery_contracts.answer_key import (
    CRSourceType,
    RagStatus,
    RagSubjectType,
    RiskLevel,
    SignalAnchors,
    SignalCategory,
)
from delivery_contracts.raid import RagStatusProposal
from delivery_contracts.signals import Signal, WorkItemCitation
from delivery_copilot.domain.override_commands import (
    CRCandidateOverride,
    CRDecision,
    FalsePositiveOverride,
    OverrideCommand,
    OverrideKind,
    RagStatusOverride,
    RiskScoreOverride,
)
from delivery_copilot.domain.overrides import (
    DM_ROLE,
    DirectionCounts,
    LapsedOverride,
    Override,
    OverrideDirection,
    ReviewedRun,
    ReviewItem,
    RunReview,
    carry_overrides,
    cr_review_item,
    direction_counts,
    effective_state,
    make_override,
    rag_review_items,
    risk_review_item,
    signal_review_item,
)
from delivery_copilot.domain.rag_gate import CANNOT_ASSESS, GatedRag
from delivery_copilot.domain.risk import RiskRatingRange
from delivery_copilot.domain.scope_assessment import CRCandidate

RECORDED = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
RUN_5 = "05-20261201T090508Z"
RUN_6 = "06-20261208T090508Z"
RUN_7 = "07-20261215T090508Z"
DEP = SignalAnchors(dependency_ids=("DEP-01",), work_item_ids=("INT-819",))
REASON = "Checked with the workstream lead"


def _rag(subject: str = "WS-FIN", status: str = "Green", rank: int | None = 0) -> ReviewItem:
    return ReviewItem(
        kind=OverrideKind.RAG_STATUS,
        target_id=subject,
        label=f"Workstream {subject}",
        original=status,
        rag_rank=rank,
    )


def _risk(
    risk_id: str = "SIG-005-004", low: int = 12, high: int = 12, anchors: SignalAnchors = DEP
) -> ReviewItem:
    return ReviewItem(
        kind=OverrideKind.RISK_SCORE,
        target_id=risk_id,
        label="The rehearsal load may fail",
        original=str(low) if low == high else f"{low}\N{EN DASH}{high}",
        score_min=low,
        score_max=high,
        anchors=anchors,
    )


def _signal(signal_id: str = "SIG-005-001", anchors: SignalAnchors = DEP) -> ReviewItem:
    return ReviewItem(
        kind=OverrideKind.SIGNAL,
        target_id=signal_id,
        label="Dependency DEP-01 is Blocked",
        original="Raised (High)",
        anchors=anchors,
    )


def _candidate(candidate_id: str = "SIG-005-009") -> ReviewItem:
    return ReviewItem(
        kind=OverrideKind.CR_CANDIDATE,
        target_id=candidate_id,
        label="One more extract",
        original="Proposed",
        anchors=SignalAnchors(work_item_ids=("INT-900",)),
    )


def _rag_command(target: str = "WS-FIN", status: RagStatus = RagStatus.RED) -> RagStatusOverride:
    return RagStatusOverride(
        kind="rag_status", run_id=RUN_5, target_id=target, status=status, reason=REASON
    )


def _score_command(likelihood: int, impact: int, target: str = "SIG-005-004") -> RiskScoreOverride:
    return RiskScoreOverride(
        kind="risk_score",
        run_id=RUN_5,
        target_id=target,
        likelihood=likelihood,
        impact=impact,
        reason=REASON,
    )


def _false_positive(target: str = "SIG-005-001", run_id: str = RUN_5) -> FalsePositiveOverride:
    return FalsePositiveOverride(kind="signal", run_id=run_id, target_id=target, reason=REASON)


def _decision(decision: CRDecision, target: str = "SIG-005-009") -> CRCandidateOverride:
    return CRCandidateOverride(
        kind="cr_candidate", run_id=RUN_5, target_id=target, decision=decision, reason=REASON
    )


def _override(
    item: ReviewItem, command: OverrideCommand, *, week: int = 5, minutes: int = 0
) -> Override:
    return make_override(
        command,
        item,
        program_id="PRG-ERP",
        week=week,
        recorded_at=RECORDED + timedelta(minutes=minutes),
    )


# --- Direction and the record of one Override ---


def test_a_rag_override_records_original_value_reason_role_time_and_direction() -> None:
    override = _override(_rag(), _rag_command())
    assert override == Override(
        program_id="PRG-ERP",
        run_id=RUN_5,
        week=5,
        kind=OverrideKind.RAG_STATUS,
        target_id="WS-FIN",
        original="Green",
        value="Red",
        reason=REASON,
        role=DM_ROLE,
        recorded_at=RECORDED,
        direction=OverrideDirection.HARDENING,
    )
    assert DM_ROLE == "Delivery Manager"


@pytest.mark.parametrize(
    ("original", "rank", "status", "direction"),
    [
        ("Green", 0, RagStatus.AMBER, OverrideDirection.HARDENING),
        ("Red", 2, RagStatus.AMBER, OverrideDirection.SOFTENING),
        ("Amber", 1, RagStatus.GREEN, OverrideDirection.SOFTENING),
        ("Amber", 1, RagStatus.AMBER, OverrideDirection.UNCHANGED),
        (CANNOT_ASSESS, None, RagStatus.AMBER, OverrideDirection.NOT_COMPARABLE),
    ],
)
def test_rag_direction_follows_green_amber_red(
    original: str, rank: int | None, status: RagStatus, direction: OverrideDirection
) -> None:
    override = _override(_rag("MS-05", original, rank), _rag_command("MS-05", status))
    assert (override.original, override.value, override.direction) == (
        original,
        status.value,
        direction,
    )


@pytest.mark.parametrize(
    ("likelihood", "impact", "score", "direction"),
    [
        (2, 4, 8, OverrideDirection.SOFTENING),  # below 12-16
        (3, 4, 12, OverrideDirection.UNCHANGED),  # the low end
        (4, 4, 16, OverrideDirection.UNCHANGED),  # the high end
        (4, 5, 20, OverrideDirection.HARDENING),  # above
    ],
)
def test_a_risk_score_is_likelihood_times_impact_compared_with_the_range(
    likelihood: int, impact: int, score: int, direction: OverrideDirection
) -> None:
    override = _override(_risk(low=12, high=16), _score_command(likelihood, impact))
    assert override.original == "12\N{EN DASH}16"
    assert override.score == score
    assert (override.likelihood, override.impact) == (likelihood, impact)
    assert override.value == (
        f"{score} (likelihood {likelihood} \N{MULTIPLICATION SIGN} impact {impact})"
    )
    assert override.direction is direction


def test_a_false_positive_softens() -> None:
    override = _override(_signal(), _false_positive())
    assert (override.value, override.direction) == ("False positive", OverrideDirection.SOFTENING)


@pytest.mark.parametrize(
    ("decision", "value", "direction"),
    [
        (CRDecision.ACCEPTED, "Accepted", OverrideDirection.HARDENING),
        (CRDecision.REJECTED, "Rejected", OverrideDirection.SOFTENING),
    ],
)
def test_a_cr_candidate_decision(
    decision: CRDecision, value: str, direction: OverrideDirection
) -> None:
    override = _override(_candidate(), _decision(decision))
    assert (override.original, override.value, override.direction) == (
        "Proposed",
        value,
        direction,
    )


def test_an_override_must_match_its_item() -> None:
    with pytest.raises(ValueError, match="does not target"):
        _override(_signal(), _rag_command())
    with pytest.raises(ValueError, match="does not target"):
        _override(_rag("WS-INT"), _rag_command("WS-FIN"))


def test_direction_counts() -> None:
    overrides = [
        _override(_rag(), _rag_command()),
        _override(_signal(), _false_positive()),
        _override(_candidate(), _decision(CRDecision.REJECTED)),
        _override(_rag("MS-05", CANNOT_ASSESS, None), _rag_command("MS-05")),
        _override(_risk(), _score_command(3, 4)),
    ]
    assert direction_counts(overrides) == DirectionCounts(
        softening=2, hardening=1, unchanged=1, not_comparable=1
    )
    assert direction_counts(()) == DirectionCounts(0, 0, 0, 0)


# --- Review Items from the run's proposals ---


def _statement(text: str) -> Statement:
    return Statement(text=text, basis=Basis.INFERENCE, citations=())


def test_rag_review_items_rank_assessed_statuses_and_not_cannot_assess() -> None:
    proposal = RagStatusProposal(
        subject_type=RagSubjectType.WORKSTREAM,
        subject_id="WS-FIN",
        status=RagStatus.GREEN,
        reason=_statement("On plan"),
    )
    gated = (
        GatedRag(RagSubjectType.WORKSTREAM, "WS-FIN", "Green", proposal=proposal),
        GatedRag(RagSubjectType.MILESTONE, "MS-05", CANNOT_ASSESS, gap="data missing: milestones"),
        GatedRag(RagSubjectType.MILESTONE, "MS-05", "Amber"),
    )
    assert rag_review_items(gated) == (
        ReviewItem(
            kind=OverrideKind.RAG_STATUS,
            target_id="WS-FIN",
            label="Workstream WS-FIN",
            original="Green",
            rag_rank=0,
        ),
        ReviewItem(
            kind=OverrideKind.RAG_STATUS,
            target_id="MS-05",
            label="Milestone MS-05",
            original=CANNOT_ASSESS,
        ),
    )


def _a_signal(signal_id: str, anchors: SignalAnchors = DEP) -> Signal:
    return Signal(
        signal_id=signal_id,
        category=SignalCategory.RISK_AND_STATUS,
        anchors=anchors,
        citations=(WorkItemCitation(work_item_id="INT-819"),),
        week=5,
        level=RiskLevel.HIGH,
        description="Dependency DEP-01 is Blocked",
    )


def test_signal_risk_and_cr_candidate_review_items() -> None:
    signal = _a_signal("SIG-005-001")
    assert signal_review_item(signal) == _signal()
    rating = RiskRatingRange(12, 16, RiskLevel.ELEVATED, RiskLevel.HIGH)
    assert risk_review_item("SIG-005-004", "The rehearsal load may fail", rating, DEP) == _risk(
        low=12, high=16
    )
    candidate = CRCandidate(
        cr_candidate_id="SIG-005-009",
        source_type=CRSourceType.TRANSCRIPT_PHRASE,
        reason=_statement("One more extract"),
        signal=_a_signal("SIG-005-009", SignalAnchors(work_item_ids=("INT-900",))),
    )
    assert cr_review_item(candidate, candidate.signal.anchors) == _candidate()


# --- Carry-forward and lapses ---


def _week(
    run_id: str, week: int, items: tuple[ReviewItem, ...], *overrides: Override
) -> ReviewedRun:
    return ReviewedRun(run_id=run_id, week=week, items=items, overrides=overrides)


def test_without_a_previous_final_run_nothing_is_carried() -> None:
    assert carry_overrides((), (_rag(),)) == ((), ())


def test_an_unchanged_target_carries_its_override() -> None:
    red = _override(_rag(), _rag_command())
    fp = _override(_signal(), _false_positive())
    week_5 = _week(RUN_5, 5, (_rag(), _signal()), red, fp)
    carried, lapsed = carry_overrides((week_5,), (_rag(), _signal()))
    assert carried == (red, fp)
    assert lapsed == ()


def test_the_last_recorded_override_per_target_wins() -> None:
    first = _override(_rag(), _rag_command(status=RagStatus.AMBER))
    second = _override(_rag(), _rag_command(status=RagStatus.RED), minutes=5)
    carried, _ = carry_overrides((_week(RUN_5, 5, (_rag(),), first, second),), (_rag(),))
    assert carried == (second,)


def test_the_order_recorded_wins_over_an_earlier_time_stamp() -> None:
    # A simulated Clock (FR-67) may stamp the later-recorded Override with an earlier time.
    recorded_first = _override(_rag(), _rag_command(status=RagStatus.AMBER), minutes=30)
    recorded_last = _override(_rag(), _rag_command(status=RagStatus.RED), minutes=0)
    carried, _ = carry_overrides(
        (_week(RUN_5, 5, (_rag(),), recorded_first, recorded_last),), (_rag(),)
    )
    assert carried == (recorded_last,)
    state = effective_state(RunReview(items=(_rag(),), overrides=(recorded_first, recorded_last)))
    [entry] = state.items
    assert entry.override == recorded_last
    assert entry.value == "Red"
    assert state.log == (recorded_first, recorded_last)


def test_a_false_positive_on_a_risks_signal_lapses_when_its_score_range_changes() -> None:
    old = _signal("SIG-005-004").model_copy(update={"score_min": 12, "score_max": 12})
    new = old.model_copy(update={"score_max": 16})
    override = _override(old, _false_positive("SIG-005-004"))
    carried, lapsed = carry_overrides((_week(RUN_5, 5, (old,), override),), (new,))
    assert carried == ()
    assert lapsed == (
        LapsedOverride(override=override, why="its Risk Score changed from 12 to 12\N{EN DASH}16"),
    )
    # A plain Signal (no Risk Score range) does not lapse on the range check.
    plain = _override(_signal(), _false_positive())
    assert carry_overrides((_week(RUN_5, 5, (_signal(),), plain),), (_signal(),)) == (
        (plain,),
        (),
    )


def test_a_signal_that_is_a_risk_takes_its_score_range() -> None:
    rating = RiskRatingRange(12, 16, RiskLevel.ELEVATED, RiskLevel.HIGH)
    item = signal_review_item(_a_signal("SIG-005-004"), rating)
    assert (item.score_min, item.score_max) == (12, 16)
    assert (signal_review_item(_a_signal("SIG-005-004")).score_min) is None


GAINED = SignalAnchors(
    dependency_ids=("DEP-01",), work_item_ids=("INT-819",), milestone_ids=("MS-05",)
)

MORE = SignalAnchors(work_item_ids=("INT-900",), milestone_ids=("MS-05",))


GAINED_TEXT = "its Signal gained an anchor: Milestone MS-05"
CHANGED_EVIDENCE = [
    (
        _rag(),
        _rag("WS-FIN", "Amber", 1),
        _rag_command(),
        "the copilot's proposal changed from Green to Amber",
    ),
    (_signal(), _signal(anchors=GAINED), _false_positive(), GAINED_TEXT),
    (_risk(), _risk(anchors=GAINED), _score_command(2, 2), GAINED_TEXT),
    (
        _risk(),
        _risk(low=12, high=16),
        _score_command(2, 2),
        "its Risk Score changed from 12 to 12\N{EN DASH}16",
    ),
    (
        _candidate(),
        _candidate().model_copy(update={"anchors": MORE}),
        _decision(CRDecision.ACCEPTED),
        GAINED_TEXT,
    ),
]


@pytest.mark.parametrize(("old", "new", "command", "why"), CHANGED_EVIDENCE)
def test_changed_evidence_lapses_the_override(
    old: ReviewItem, new: ReviewItem, command: OverrideCommand, why: str
) -> None:
    override = _override(old, command)
    carried, lapsed = carry_overrides((_week(RUN_5, 5, (old,), override),), (new,))
    assert carried == ()
    assert lapsed == (LapsedOverride(override=override, why=why),)


def test_a_missing_target_lapses_the_override() -> None:
    override = _override(_signal(), _false_positive())
    _, lapsed = carry_overrides((_week(RUN_5, 5, (_signal(),), override),), (_rag(),))
    assert lapsed == (
        LapsedOverride(override=override, why="SIG-005-001 is not proposed in this run"),
    )


def test_fewer_anchors_or_the_same_score_do_not_lapse() -> None:
    fp = _override(_signal(anchors=GAINED), _false_positive())
    score = _override(_risk(), _score_command(2, 2))
    week_5 = _week(RUN_5, 5, (_signal(anchors=GAINED), _risk()), fp, score)
    carried, lapsed = carry_overrides((week_5,), (_signal(anchors=DEP), _risk()))
    assert (carried, lapsed) == ((fp, score), ())


def test_an_override_carries_over_several_final_weeks_until_it_lapses() -> None:
    red = _override(_rag(), _rag_command())
    week_5 = _week(RUN_5, 5, (_rag(), _signal()), red)
    fp = _override(_signal(), _false_positive(run_id=RUN_6), week=6)
    week_6 = _week(RUN_6, 6, (_rag(), _signal()), fp)
    carried, lapsed = carry_overrides((week_5, week_6), (_rag(), _signal()))
    assert carried == (red, fp)
    assert lapsed == ()
    # Week 7 changes the proposal: the week-5 Override lapses there, the week-6 one stays.
    week_7_items = (_rag("WS-FIN", "Amber", 1), _signal())
    carried, lapsed = carry_overrides((week_5, week_6), week_7_items)
    assert carried == (fp,)
    assert [entry.override for entry in lapsed] == [red]


def test_an_override_lapsed_in_an_earlier_week_is_not_listed_again() -> None:
    red = _override(_rag(), _rag_command())
    week_5 = _week(RUN_5, 5, (_rag(),), red)
    week_6 = _week(RUN_6, 6, (_rag("WS-FIN", "Amber", 1),))
    assert carry_overrides((week_5, week_6), (_rag("WS-FIN", "Amber", 1),)) == ((), ())


def test_an_item_unknown_to_the_older_week_is_carried_if_the_target_is_proposed() -> None:
    fp = _override(_signal(), _false_positive())
    carried, _ = carry_overrides((_week(RUN_5, 5, (), fp),), (_signal(),))
    assert carried == (fp,)


# --- Effective state ---


def test_effective_state_applies_carried_then_own_overrides_in_time_order() -> None:
    carried_red = _override(_rag(), _rag_command())
    carried_fp = _override(_signal(), _false_positive())
    own_amber = make_override(
        RagStatusOverride(
            kind="rag_status",
            run_id=RUN_6,
            target_id="WS-FIN",
            status=RagStatus.AMBER,
            reason="Recovered",
        ),
        _rag(),
        program_id="PRG-ERP",
        week=6,
        recorded_at=RECORDED + timedelta(days=7),
    )
    later = _override(_risk(), _score_command(4, 5), week=6, minutes=60 * 24 * 7 + 5)
    earlier = _override(_risk(), _score_command(1, 1), week=6, minutes=60 * 24 * 7 + 1)
    review = RunReview(
        items=(_rag(), _signal(), _risk(), _candidate()),
        overrides=(own_amber, earlier, later),
        carried=(carried_red, carried_fp),
    )
    state = effective_state(review)
    by_target = {entry.item.target_id: entry for entry in state.items}
    assert by_target["WS-FIN"].value == "Amber"
    assert by_target["WS-FIN"].override == own_amber
    assert not by_target["WS-FIN"].carried
    assert by_target["SIG-005-001"].value == "False positive"
    assert by_target["SIG-005-001"].carried
    assert by_target["SIG-005-004"].override == later
    assert by_target["SIG-005-009"].override is None
    assert by_target["SIG-005-009"].value == "Proposed"
    assert state.log == (own_amber, earlier, later)
    assert state.counts == direction_counts((own_amber, earlier, later))
    assert [entry.item.target_id for entry in state.overridden] == [
        "WS-FIN",
        "SIG-005-001",
        "SIG-005-004",
    ]


def test_effective_state_of_a_run_without_overrides_is_the_copilots_proposal() -> None:
    state = effective_state(RunReview(items=(_rag(), _signal())))
    assert [entry.value for entry in state.items] == ["Green", "Raised (High)"]
    assert state.overridden == ()
    assert state.counts == DirectionCounts(0, 0, 0, 0)
    assert state.lapsed == ()
