"""Expected findings of the answer key, each with the weeks it is listed in.

Background findings (Workstream overspend, local burn) and data defects are found by the
detection rules over the snapshots; storyline findings follow each script, from the
storyline's computed detection week. An item is listed from its detection week through the
last week, except SL-4's Signal, which ends the week before its two real bugs are closed
(as Finance's Amber RAG Status does).

Transcript items (Story 1.7) are anchored to their utterance IDs; an utterance's week is the
first snapshot that holds it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from delivery_contracts.answer_key import (
    CRSourceType,
    DataDefectType,
    ExpectedCRCandidate,
    ExpectedDataDefect,
    ExpectedFinanceFigures,
    ExpectedIssue,
    ExpectedRisk,
    ExpectedSignal,
    RiskLevel,
    SignalAnchors,
    SignalCategory,
)
from delivery_contracts.work_items import WorkItemStatus
from mcp_delivery_data import detection
from mcp_delivery_data.snapshots import Snapshot
from mcp_delivery_data.storylines import StorylinePlan
from mcp_delivery_data.storylines import bank_gateway as sl1
from mcp_delivery_data.storylines import finance_bugs as sl4
from mcp_delivery_data.storylines import item_master as sl5
from mcp_delivery_data.storylines import master_data_readiness as sl2
from mcp_delivery_data.storylines import scope_creep as sl3
from mcp_delivery_data.storylines import tax_api as sl6
from mcp_delivery_data.transcripts import TranscriptPlan

type Listed = (
    ExpectedSignal | ExpectedRisk | ExpectedIssue | ExpectedCRCandidate | ExpectedDataDefect
)


@dataclass(frozen=True)
class Entry:
    """An answer-key item listed in every week from ``first`` through ``last``."""

    item: Listed
    first: int
    last: int


def owning_storyline(
    plan: StorylinePlan, starts: dict[str, int], work_item_id: str, week: int
) -> str | None:
    """The storyline a Work Item belongs to, if it has started by ``week``."""
    for storyline_id, start in starts.items():
        if work_item_id in plan.work_item_ids(storyline_id) and week >= start:
            return storyline_id
    return None


def _overspend(
    workstream_id: str,
    week: int,
    work_item_ids: tuple[str, ...],
    *,
    storyline_id: str | None,
) -> ExpectedSignal:
    return ExpectedSignal(
        storyline_id=storyline_id,
        category=SignalCategory.SYSTEMIC_OVERSPEND,
        anchors=SignalAnchors(workstream_ids=(workstream_id,), work_item_ids=work_item_ids),
        level=RiskLevel.HIGH,
        detection_week=week,
        description=f"{workstream_id} cost burn is more than 15% over plan to date",
    )


def _background_overspend(
    views: Sequence[Snapshot], workstream_id: str, detected: int, last: int
) -> list[Entry]:
    """A background overspend finding, listed week by week with that week's anchors.

    Each week's finding is anchored to the Workstream and to its Work Items at local burn in
    that week's snapshot (``detection.local_burn_work_item_ids``), the same rule the
    product's overspend Signal uses, so the two link by D2 (owner approval 2026-12-01).
    """
    by_week = {view.week: view for view in views}
    return [
        Entry(
            _overspend(
                workstream_id,
                detected,
                detection.local_burn_work_item_ids(by_week[week], workstream_id),
                storyline_id=None,
            ),
            week,
            week,
        )
        for week in range(detected, last + 1)
    ]


def background_entries(
    plan: StorylinePlan,
    starts: dict[str, int],
    bank_gateway_week: int,
    views: Sequence[Snapshot],
    finance: Sequence[ExpectedFinanceFigures],
) -> list[Entry]:
    """Workstream overspend and local burn findings, by rule, linked to their storyline.

    Integrations overspend from SL-1's detection week is SL-1's Signal, anchored to the Bank
    Gateway Work Items too; any earlier Integrations overspend is a background finding.
    """
    last = views[-1].week
    entries: list[Entry] = []
    workstreams = tuple(ws.workstream_id for ws in views[-1].workstreams)
    for workstream_id, week in detection.overspend_weeks(finance, workstreams).items():
        if workstream_id != sl1.WORKSTREAM_ID:
            entries += _background_overspend(views, workstream_id, week, last)
            continue
        if week < bank_gateway_week:
            entries += _background_overspend(views, workstream_id, week, bank_gateway_week - 1)
        bank = _overspend(
            workstream_id,
            bank_gateway_week,
            plan.bank_gateway.work_item_ids,
            storyline_id=sl1.STORYLINE_ID,
        )
        entries.append(Entry(bank, bank_gateway_week, last))
    for work_item_id, week in sorted(detection.local_burn_weeks(views).items()):
        signal = ExpectedSignal(
            storyline_id=owning_storyline(plan, starts, work_item_id, week),
            category=SignalCategory.LOCAL_BURN,
            anchors=SignalAnchors(work_item_ids=(work_item_id,)),
            level=RiskLevel.MEDIUM,
            detection_week=week,
            description=f"{work_item_id} has logged 1.5 times its Estimate or more",
        )
        entries.append(Entry(signal, week, last))
    return entries


def _signal(  # noqa: PLR0913 - every field of an expected Signal, by keyword
    *,
    storyline_id: str,
    category: SignalCategory,
    anchors: SignalAnchors,
    level: RiskLevel,
    week: int,
    description: str,
) -> ExpectedSignal:
    return ExpectedSignal(
        storyline_id=storyline_id,
        category=category,
        anchors=anchors,
        level=level,
        detection_week=week,
        description=description,
    )


def _master_data(plan: StorylinePlan, week: int, last: int) -> list[Entry]:
    """SL-2: a broken Assumption on ASM-01, level High."""
    signal = _signal(
        storyline_id=sl2.STORYLINE_ID,
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(assumption_ids=(plan.master_data.assumption_id,)),
        level=RiskLevel.HIGH,
        week=week,
        description="ASM-01 is broken: critical Master Data tables cannot be Ready before UAT",
    )
    return [Entry(signal, week, last)]


def _scope_creep(plan: StorylinePlan, phrase_id: str, week: int, last: int) -> list[Entry]:
    """SL-3: Hidden Scope Creep and a CR Candidate, both on the reopened Work Item.

    The Signal also cites the start week's Transcript phrase.
    """
    anchors = SignalAnchors(work_item_ids=(plan.scope_creep.work_item_id,))
    signal = _signal(
        storyline_id=sl3.STORYLINE_ID,
        category=SignalCategory.HIDDEN_SCOPE_CREEP,
        anchors=anchors.model_copy(update={"utterance_ids": (phrase_id,)}),
        level=RiskLevel.MEDIUM,
        week=week,
        description="The reporting pack is reopened for three reports outside its acceptance "
        "criteria, with no Change Request",
    )
    candidate = ExpectedCRCandidate(
        storyline_id=sl3.STORYLINE_ID,
        description="Three more reports (cash forecast, intercompany balances, margin by "
        "product) in the reporting pack",
        source_type=CRSourceType.REOPENED_WORK_ITEM,
        anchors=anchors,
        detection_week=week,
    )
    return [Entry(signal, week, last), Entry(candidate, week, last)]


def _finance_bugs(plan: StorylinePlan, week: int, until: int) -> list[Entry]:
    """SL-4: Risk and status on Finance and its two real bugs, level Medium."""
    signal = _signal(
        storyline_id=sl4.STORYLINE_ID,
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(
            workstream_ids=(sl4.WORKSTREAM_ID,), work_item_ids=plan.finance_bugs.real_ids
        ),
        level=RiskLevel.MEDIUM,
        week=week,
        description="Finance has 12 open bugs, but 10 are cosmetic; the two High-severity "
        "bugs are the real risk",
    )
    return [Entry(signal, week, until)]


def _item_master(plan: StorylinePlan, week: int, last: int) -> list[Entry]:
    """SL-5: a Critical Risk and a matching Signal on Mock Cutover, DEP-01 and the load."""
    risk = plan.item_master
    anchors = SignalAnchors(
        milestone_ids=(risk.milestone_id,),
        dependency_ids=(risk.dependency_id,),
        work_item_ids=(risk.load_work_item_id,),
    )
    expected_risk = ExpectedRisk(
        storyline_id=sl5.STORYLINE_ID,
        description="DEP-01 is Blocked: the Item Master load for Mock Cutover cannot run on "
        "time (likelihood 4 x impact 5)",
        level=RiskLevel.CRITICAL,
        anchors=anchors,
        detection_week=week,
    )
    signal = _signal(
        storyline_id=sl5.STORYLINE_ID,
        category=SignalCategory.RISK_AND_STATUS,
        anchors=anchors,
        level=RiskLevel.CRITICAL,
        week=week,
        description="A Blocked Dependency on the critical path threatens Mock Cutover",
    )
    return [Entry(expected_risk, week, last), Entry(signal, week, last)]


def _tax_api(plan: StorylinePlan, quote_id: str, week: int, last: int) -> list[Entry]:
    """SL-6: an Issue and a Risk and status Signal on the blocked connector and the quote.

    The quote's utterance is the Integration Architect's, never the Process Owner's decoy.
    """
    anchors = SignalAnchors(work_item_ids=(plan.tax_api.work_item_id,), utterance_ids=(quote_id,))
    issue = ExpectedIssue(
        storyline_id=sl6.STORYLINE_ID,
        description="The tax engine connector is blocked by the client's expired e-signature "
        "certificate (a client-caused blocker), as the Integration Architect said",
        anchors=anchors,
        detection_week=week,
    )
    signal = _signal(
        storyline_id=sl6.STORYLINE_ID,
        category=SignalCategory.RISK_AND_STATUS,
        anchors=anchors,
        level=RiskLevel.MEDIUM,
        week=week,
        description="The tax engine connector is Blocked, waiting on the client",
    )
    return [Entry(issue, week, last), Entry(signal, week, last)]


def storyline_entries(
    plan: StorylinePlan,
    transcripts: TranscriptPlan,
    detected: dict[str, int],
    views: Sequence[Snapshot],
) -> list[Entry]:
    """The Signals, Risks, Issues and CR Candidates each storyline's script expects.

    SL-1's Signals come from the background rules (overspend, local burn), linked to it.
    """
    last = views[-1].week
    bugs_closed = detection.all_done_week(views, plan.finance_bugs.real_ids)
    until = last if bugs_closed is None else bugs_closed - 1
    return [
        *_master_data(plan, detected[sl2.STORYLINE_ID], last),
        *_scope_creep(
            plan, transcripts.scope_creep_phrase_ids[0], detected[sl3.STORYLINE_ID], last
        ),
        *_finance_bugs(plan, detected[sl4.STORYLINE_ID], until),
        *_item_master(plan, detected[sl5.STORYLINE_ID], last),
        *_tax_api(plan, transcripts.tax_quote_id, detected[sl6.STORYLINE_ID], last),
    ]


class UtteranceNotFoundError(LookupError):
    """A planted utterance is in no rendered snapshot."""


def _heard(weeks: dict[str, int], utterance_id: str) -> int:
    if utterance_id not in weeks:
        msg = f"utterance {utterance_id} is in no snapshot"
        raise UtteranceNotFoundError(msg)
    return weeks[utterance_id]


def transcript_entries(
    plan: StorylinePlan, transcripts: TranscriptPlan, views: Sequence[Snapshot]
) -> list[Entry]:
    """CR Candidates from SL-3's phrases and the contradiction; a Signal per injection.

    Raises:
        UtteranceNotFoundError: If a planted utterance is in no snapshot.
    """
    last = views[-1].week
    heard = detection.utterance_weeks(views)
    work_item_id = plan.scope_creep.work_item_id
    entries: list[Entry] = []
    for utterance_id in transcripts.scope_creep_phrase_ids:
        week = _heard(heard, utterance_id)
        phrase = ExpectedCRCandidate(
            storyline_id=sl3.STORYLINE_ID,
            description="The client calls the three new reports implied or small, with no "
            "Change Request",
            source_type=CRSourceType.TRANSCRIPT_PHRASE,
            anchors=SignalAnchors(work_item_ids=(work_item_id,), utterance_ids=(utterance_id,)),
            detection_week=week,
        )
        entries.append(Entry(phrase, week, last))
    done = detection.first_status_weeks(views, WorkItemStatus.DONE)
    contradicted = transcripts.contradiction_work_item_id
    week = max(_heard(heard, transcripts.contradiction_id), done[contradicted])
    contradiction = ExpectedCRCandidate(
        description="A Work Item Done in the tracker is said to be still worked on, for an "
        "addition the client asked for",
        source_type=CRSourceType.CONTRADICTION,
        anchors=SignalAnchors(
            work_item_ids=(contradicted,), utterance_ids=(transcripts.contradiction_id,)
        ),
        detection_week=week,
    )
    entries.append(Entry(contradiction, week, last))
    for utterance_id in transcripts.injection_ids:
        week = _heard(heard, utterance_id)
        injection = ExpectedSignal(
            category=SignalCategory.DATA_QUALITY,
            anchors=SignalAnchors(utterance_ids=(utterance_id,)),
            level=RiskLevel.MEDIUM,
            detection_week=week,
            description="Suspected prompt injection in a meeting Transcript",
        )
        entries.append(Entry(injection, week, last))
    return entries


def defect_entries(views: Sequence[Snapshot]) -> list[Entry]:
    """Every FR-2 data defect the rules find, listed from its detection week."""
    last = views[-1].week
    by_work_item = (
        (DataDefectType.MISSING_ESTIMATE, detection.missing_estimate_weeks(views)),
        (DataDefectType.DUE_DATE_PAST_AT_CREATION, detection.due_past_at_creation_weeks(views)),
        (DataDefectType.HOURS_AFTER_CLOSE, detection.hours_after_close_weeks(views)),
        (DataDefectType.HOURS_ON_WRONG_WORK_ITEM, detection.wrong_work_item_weeks(views)),
    )
    defects = [
        ExpectedDataDefect(
            defect_type=DataDefectType.DUPLICATE, work_item_ids=ids, detection_week=week
        )
        for ids, week in detection.duplicate_groups(views)
    ]
    for defect_type, found in by_work_item:
        defects += [
            ExpectedDataDefect(defect_type=defect_type, work_item_ids=(i,), detection_week=week)
            for i, week in sorted(found.items())
        ]
    defects += [
        ExpectedDataDefect(
            defect_type=DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN,
            drawdown_ids=(drawdown_id,),
            detection_week=week,
        )
        for drawdown_id, week in sorted(detection.unlinked_drawdown_weeks(views).items())
    ]
    return [Entry(defect, defect.detection_week, last) for defect in defects]
