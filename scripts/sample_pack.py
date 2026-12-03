"""A fictional SteerCo Pack, its facts and its RAG Review Items (Story 5.2).

Used by ``render_sample_pack.py`` to give the owner a deck to open, and by the tests as the
full-pack example. Everything here is invented: no real client, person or figure.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from delivery_contracts.answer_key import RagSubjectType
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.signals import FactCitation, WorkItemCitation
from delivery_copilot.domain.overrides import RunReview, rag_review_items
from delivery_copilot.domain.pack import (
    ActionRow,
    ActionsSlide,
    AgendaSlide,
    AppendixSlide,
    BenefitsSlide,
    BudgetRow,
    BudgetSlide,
    ChangeRequestRow,
    ChangeRequestsSlide,
    Decision,
    DecisionOption,
    DecisionsSlide,
    ExecutiveSummarySlide,
    KpiRow,
    MilestoneRow,
    MilestonesSlide,
    PackText,
    RiskRow,
    RisksSlide,
    StatusCard,
    SteerCoPack,
)
from delivery_copilot.domain.rag_gate import GatedRag

AS_OF = date(2026, 3, 13)


def _t(text: str, *citations: FactCitation | WorkItemCitation) -> PackText:
    return PackText(text=text, citations=citations)


def _fact(identifier: str, value: str, unit: FactUnit, dataset: str) -> Fact:
    return Fact.model_validate(
        {
            "fact_id": identifier,
            "value": Decimal(value),
            "unit": unit,
            "currency": "EUR" if unit is FactUnit.MONEY else None,
            "sources": (SourceReference(dataset=dataset),),
        }
    )


def sample_registry() -> FactRegistry:
    """The client-safe facts the sample pack refers to."""
    registry = FactRegistry()
    for fact in (
        _fact("contract_value.program", "1200000", FactUnit.MONEY, "contract"),
        _fact("approved_change_requests.program", "45000", FactUnit.MONEY, "change_requests"),
        _fact("penalty_exposure.ms_05", "20000", FactUnit.MONEY, "milestone_payments"),
        _fact("uat_blocked_scenarios.program", "12", FactUnit.COUNT, "work_items"),
        _fact("dependency_critical_work_items.program", "3", FactUnit.COUNT, "work_items"),
    ):
        registry.add(fact)
    return registry


def sample_review() -> RunReview:
    """RAG Review Items as the copilot proposed them, with no Override."""
    workstream, milestone = RagSubjectType.WORKSTREAM, RagSubjectType.MILESTONE
    gated = (
        GatedRag(workstream, "WS-FIN", "Green", None),
        GatedRag(workstream, "WS-SCM", "Amber", None),
        GatedRag(workstream, "WS-DATA", "Red", None),
        GatedRag(milestone, "MS-04", "Green", None),
        GatedRag(milestone, "MS-05", "Amber", None),
        GatedRag(milestone, "MS-06", "Cannot assess", "no staffing data"),
    )
    return RunReview(items=rag_review_items(gated))


def _decisions() -> DecisionsSlide:
    test_cycle = Decision(
        decision_id="D1",
        question=_t("Approve an extra UAT cycle before go-live?"),
        detail_title=_t("An extra UAT cycle protects the go-live date at a bounded cost"),
        options=(
            DecisionOption(
                name="A. Go live as planned",
                cost=_t("No extra cost"),
                timeline=_t("Go-live unchanged"),
                risk=_t("[[fact:uat_blocked_scenarios.program]] scenarios still blocked"),
            ),
            DecisionOption(
                name="B. One extra UAT cycle",
                cost=_t("[€__] for two weeks of testing"),
                timeline=_t("Go-live two weeks later"),
                risk=_t("Blocked scenarios retested before cut-over"),
                recommended=True,
            ),
            DecisionOption(
                name="C. Phased go-live",
                cost=_t("[€__] for a second cut-over"),
                timeline=_t("Finance first, supply chain four weeks later"),
                risk=_t("Two cut-overs; interfaces run in parallel"),
            ),
        ),
        deadline=date(2026, 3, 20),
        cost_of_delay=_t("Each week without a decision moves go-live by one week"),
        approval=_t("The committee approves option B and its two-week shift."),
    )
    data_owner = Decision(
        decision_id="D2",
        question=_t("Name a business owner for master data cleansing?"),
        detail_title=_t("A named data owner unblocks migration rehearsal 2"),
        options=(
            DecisionOption(
                name="A. Business names an owner",
                cost=_t("Owner time, 2 days a week"),
                timeline=_t("Rehearsal 2 on plan"),
                risk=_t("Low"),
                recommended=True,
            ),
            DecisionOption(
                name="B. Delivery team cleanses alone",
                cost=_t("[€__] extra effort"),
                timeline=_t("Rehearsal 2 one week later"),
                risk=_t("Business rules guessed, rework likely"),
            ),
        ),
        deadline=date(2026, 3, 20),
        cost_of_delay=_t("Rehearsal 2 slips one week for each week of delay"),
        approval=_t("The committee names [Owner] as master data owner."),
    )
    return DecisionsSlide(
        title=_t("Two decisions today keep go-live and the data migration on track"),
        decisions=(test_cycle, data_owner),
    )


def sample_pack() -> SteerCoPack:
    """A full regular SteerCo Pack: two decisions, Change Requests, no overdue action."""
    blocked = WorkItemCitation(work_item_id="WI-0412")
    return SteerCoPack(
        program_name="Atlas ERP Rollout",
        meeting="Steering Committee 3",
        meeting_date=date(2026, 3, 16),
        as_of=AS_OF,
        source="Weekly Run, week 10",
        agenda=AgendaSlide(
            title=_t("Today we review progress and take two decisions"),
            items=(
                _t("Executive summary"),
                _t("Decisions required"),
                _t("Milestones, budget and risks"),
                _t("Actions and next period"),
            ),
        ),
        executive_summary=ExecutiveSummarySlide(
            title=_t("On track overall; data readiness needs committee action"),
            cards=(
                StatusCard(subject_id="WS-FIN", label="Finance", reason=_t("Build complete")),
                StatusCard(
                    subject_id="WS-SCM",
                    label="Supply chain",
                    reason=_t("Interface testing one week late"),
                ),
                StatusCard(
                    subject_id="WS-DATA",
                    label="Data migration",
                    reason=_t("No owner for master data", blocked),
                ),
            ),
            messages=(
                _t(
                    "[[fact:uat_blocked_scenarios.program]] UAT scenarios are blocked by data",
                    FactCitation(fact_id="uat_blocked_scenarios.program"),
                ),
                _t("Finance build finished on plan"),
                _t("We need two decisions today: UAT cycle and data owner"),
            ),
        ),
        decisions=_decisions(),
        milestones=MilestonesSlide(
            title=_t("Go-live holds if migration rehearsal 2 starts on time"),
            rows=(
                MilestoneRow(
                    subject_id="MS-04",
                    name="Finance build complete",
                    baseline=date(2026, 3, 6),
                    forecast=_t("6 Mar 2026"),
                    comment=_t("Done"),
                ),
                MilestoneRow(
                    subject_id="MS-05",
                    name="Migration rehearsal 2",
                    baseline=date(2026, 4, 3),
                    forecast=_t("10 Apr 2026"),
                    comment=_t("[[fact:penalty_exposure.ms_05]] penalty if late"),
                ),
                MilestoneRow(
                    subject_id="MS-06",
                    name="Go-live",
                    baseline=date(2026, 5, 4),
                    forecast=_t("[Date]"),
                    comment=_t("Depends on decision D1"),
                ),
            ),
        ),
        budget=BudgetSlide(
            title=_t("Contract value is unchanged apart from approved Change Requests"),
            rows=(
                BudgetRow(
                    line="Contract value",
                    approved=_t("[[fact:contract_value.program]]"),
                    forecast=_t("[[fact:contract_value.program]]"),
                    comment=_t("Fixed price"),
                ),
                BudgetRow(
                    line="Approved Change Requests",
                    approved=_t("[[fact:approved_change_requests.program]]"),
                    forecast=_t("[[fact:approved_change_requests.program]]"),
                    comment=_t("CR-01 and CR-02"),
                ),
            ),
        ),
        risks=RisksSlide(
            title=_t("[[fact:dependency_critical_work_items.program]] critical dependencies"),
            rows=(
                RiskRow(
                    risk=_t("Master data not cleansed before rehearsal 2", blocked),
                    owner="[Owner]",
                    rating="High",
                    ask=_t("Decision D2"),
                ),
                RiskRow(
                    risk=_t("Payroll interface specification late"),
                    owner="Client IT lead",
                    rating="Medium",
                    ask=_t("For awareness"),
                ),
                RiskRow(
                    risk=_t("Key user availability during UAT"),
                    owner="Business sponsor",
                    rating="Medium",
                    ask=_t("Confirm key users for weeks 12 and 13"),
                ),
            ),
        ),
        change_requests=ChangeRequestsSlide(
            title=_t("One new candidate Change Request for review"),
            rows=(
                ChangeRequestRow(
                    cr_id="CR-02",
                    description=_t("Extra legal entity in scope"),
                    impact=_t("Approved"),
                    status="Approved",
                ),
                ChangeRequestRow(
                    cr_id="SIG-010-004",
                    description=_t("Payroll interface beyond the agreed scope"),
                    impact=_t("[Impact]"),
                    status="Candidate",
                ),
            ),
        ),
        benefits=BenefitsSlide(
            title=_t("[Benefits are measured after go-live]"),
            rows=(
                KpiRow(
                    kpi="Month-end close duration",
                    target=_t("[Target]"),
                    current=_t("[Baseline]"),
                    comment=_t("Measured from month 2 after go-live"),
                ),
            ),
        ),
        actions=ActionsSlide(
            title=_t("All previous actions closed; three actions for the next period"),
            previous=(
                ActionRow(
                    action="Share the UAT plan",
                    owner="Delivery lead",
                    due=date(2026, 3, 6),
                    done=True,
                ),
            ),
            next_period=(
                _t("Start the extra UAT cycle if D1 is approved"),
                _t("Run migration rehearsal 2"),
                _t("Agree the payroll interface scope"),
            ),
        ),
        appendix=AppendixSlide(
            title=_t("Appendix: definitions and sources"),
            items=(
                _t(
                    "RAG: Green within plan; Amber recovery within team authority; "
                    "Red needs the committee"
                ),
                _t("All figures come from the Weekly Run of the as-of date"),
            ),
        ),
    )
