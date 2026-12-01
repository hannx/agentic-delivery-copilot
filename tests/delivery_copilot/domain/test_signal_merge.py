"""Code merges the run's Signals across sources with the one link function (FR-11, AD-6)."""

from __future__ import annotations

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.signals import (
    Citation,
    FactCitation,
    Signal,
    SignalProposal,
    UtteranceCitation,
    WorkItemCitation,
)
from delivery_copilot.domain.signal_merge import (
    SOURCE_LABELS,
    SignalSource,
    merge_signals,
)
from delivery_copilot.domain.signals import assign_signal_id

RISK = SignalCategory.RISK_AND_STATUS
SCOPE = SignalCategory.HIDDEN_SCOPE_CREEP


def _signal(
    ordinal: int,
    *,
    category: SignalCategory = RISK,
    work_items: tuple[str, ...] = (),
    dependencies: tuple[str, ...] = (),
    workstreams: tuple[str, ...] = (),
    level: RiskLevel = RiskLevel.MEDIUM,
    description: str = "A finding",
    citations: tuple[Citation, ...] = (FactCitation(fact_id="burn_vs_plan.program"),),
) -> Signal:
    proposal = SignalProposal(
        category=category,
        anchors=SignalAnchors(
            work_item_ids=work_items, dependency_ids=dependencies, workstream_ids=workstreams
        ),
        citations=citations,
        week=5,
        level=level,
        description=description,
    )
    return assign_signal_id(proposal, ordinal=ordinal)


def test_a_risk_on_the_code_signals_dependency_merges_into_it() -> None:
    code = _signal(1, dependencies=("DEP-01",), level=RiskLevel.HIGH, description="Code DEP-01")
    work_item = WorkItemCitation(work_item_id="INT-819")
    risk = _signal(
        9,
        dependencies=("DEP-01",),
        work_items=("INT-819",),
        level=RiskLevel.CRITICAL,
        description="Analyst DEP-01",
        citations=(work_item,),
    )

    [merged] = merge_signals({SignalSource.CODE: (code,), SignalSource.RISK: (risk,)})

    assert merged.signal.signal_id == code.signal_id
    assert merged.signal.description == "Code DEP-01"
    assert merged.signal.level is RiskLevel.CRITICAL
    assert merged.signal.anchors.dependency_ids == ("DEP-01",)
    assert merged.signal.anchors.work_item_ids == ("INT-819",)
    assert merged.signal.citations == (*code.citations, work_item)
    assert merged.sources == (SignalSource.CODE, SignalSource.RISK)
    assert [member.signal for member in merged.members] == [code, risk]


def test_within_one_source_nothing_merges() -> None:
    first = _signal(1, work_items=("INT-819",))
    second = _signal(2, work_items=("INT-819",))
    merged = merge_signals({SignalSource.RISK: (first, second)})
    assert [m.signal for m in merged] == [first, second]


def test_a_second_risk_on_one_code_signal_stays_its_own_signal() -> None:
    code = _signal(1, work_items=("INT-819",))
    risks = (_signal(4, work_items=("INT-819",)), _signal(5, work_items=("INT-819",)))
    merged = merge_signals({SignalSource.CODE: (code,), SignalSource.RISK: risks})
    assert [m.sources for m in merged] == [
        (SignalSource.CODE, SignalSource.RISK),
        (SignalSource.RISK,),
    ]
    assert merged[1].signal == risks[1]


def test_identical_anchors_win_then_most_shared_then_earliest() -> None:
    broad = _signal(1, work_items=("A-1", "A-2", "A-3"))
    exact = _signal(2, work_items=("A-1", "A-2"))
    risk = _signal(7, work_items=("A-1", "A-2"))
    merged = merge_signals({SignalSource.CODE: (broad, exact), SignalSource.RISK: (risk,)})
    assert merged[1].sources == (SignalSource.CODE, SignalSource.RISK)

    one = _signal(1, work_items=("A-1",))
    two = _signal(2, work_items=("A-1", "A-2", "A-9"))
    risk = _signal(7, work_items=("A-1", "A-2", "A-3"))
    merged = merge_signals({SignalSource.CODE: (one, two), SignalSource.RISK: (risk,)})
    assert merged[1].sources == (SignalSource.CODE, SignalSource.RISK)

    first = _signal(1, work_items=("A-1",))
    second = _signal(2, work_items=("A-1",))
    risk = _signal(7, work_items=("A-1", "A-5"))
    merged = merge_signals({SignalSource.CODE: (first, second), SignalSource.RISK: (risk,)})
    assert merged[0].sources == (SignalSource.CODE, SignalSource.RISK)


def test_sources_merge_in_fixed_order_whatever_the_mapping_order() -> None:
    scope = _signal(3, category=SCOPE, work_items=("INT-1",), description="Scope")
    code = _signal(1, category=SCOPE, work_items=("INT-1",), description="Code")
    [merged] = merge_signals({SignalSource.SCOPE: (scope,), SignalSource.CODE: (code,)})
    assert merged.signal.description == "Code"
    assert merged.sources == (SignalSource.CODE, SignalSource.SCOPE)


def test_a_later_source_can_join_a_signal_two_sources_already_hold() -> None:
    utterance = UtteranceCitation(utterance_id="TR-05-1-U01", speaker_id="P-001")
    code = _signal(1, work_items=("INT-1",))
    risk = _signal(4, work_items=("INT-1",), citations=(utterance,))
    finance = _signal(8, work_items=("INT-1",), level=RiskLevel.LOW, citations=(utterance,))
    [merged] = merge_signals(
        {
            SignalSource.CODE: (code,),
            SignalSource.RISK: (risk,),
            SignalSource.FINANCE: (finance,),
        }
    )
    assert merged.sources == (SignalSource.CODE, SignalSource.RISK, SignalSource.FINANCE)
    assert merged.signal.citations == (*code.citations, utterance)
    assert merged.signal.level is RiskLevel.MEDIUM


def test_other_categories_and_unlinked_signals_stay_apart() -> None:
    code = _signal(1, work_items=("INT-1",))
    scope = _signal(2, category=SCOPE, work_items=("INT-1",))
    risk = _signal(3, work_items=("INT-2",))
    merged = merge_signals(
        {SignalSource.CODE: (code,), SignalSource.RISK: (risk,), SignalSource.SCOPE: (scope,)}
    )
    assert [m.sources for m in merged] == [
        (SignalSource.CODE,),
        (SignalSource.RISK,),
        (SignalSource.SCOPE,),
    ]


def test_each_source_has_a_page_label() -> None:
    assert SOURCE_LABELS == {
        SignalSource.CODE: "Code",
        SignalSource.RISK: "Risk Analyst",
        SignalSource.FINANCE: "Finance Analyst",
        SignalSource.SCOPE: "Scope Analyst",
    }
