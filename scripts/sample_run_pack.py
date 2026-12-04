"""Canned Pack writer answers for the demo Program's week 5 (see ``demo_fake_run.py``).

They name the Review Items, facts and Citations that week's Weekly Run really has, so the
real pipeline drafts, checks and saves a SteerCo Pack with no model call.
"""

from __future__ import annotations

from typing import Final

from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.pack_writer import CoreNotes, PackCoreOutput, PackRestOutput, RestNotes
from delivery_contracts.signals import Citation, UtteranceCitation, WorkItemCitation
from delivery_contracts.steerco_pack import (
    BudgetRow,
    BudgetSection,
    ChangeRequestKind,
    ChangeRequestRow,
    ClaimSlide,
    Decision,
    DecisionOption,
    ExecutiveSummary,
    MilestoneRow,
    MilestoneSection,
    PackClaim,
    RiskRow,
    RiskSection,
)

EXTRACT_ITEM: Final = WorkItemCitation(work_item_id="INT-819")
EXTRA_EXTRACT: Final = UtteranceCitation(utterance_id="TR-05-2-U02", speaker_id="P-007")
BEHIND: Final = "[[fact:schedule_variance_time.program]]"
CONTRACT: Final = "[[fact:contract_value.program]]"


def _claim(text: str, *citations: Citation) -> PackClaim:
    return PackClaim(text=text, citations=citations)


def _option(name: str, cost: str, timeline: str, risk: str) -> DecisionOption:
    return DecisionOption(
        name=name, cost=_claim(cost), timeline=_claim(timeline), risk=_claim(risk)
    )


def run_core_output() -> PackCoreOutput:
    """The core slides and their notes; the decision has no owner yet."""
    return PackCoreOutput(
        executive_summary=ExecutiveSummary(
            title="The data extract now decides whether the rehearsal holds",
            claims=(
                _claim(f"The Program stands {BEHIND} against the baseline plan"),
                _claim("The legacy data extract is late and blocks the rehearsal", EXTRACT_ITEM),
            ),
            rag_subject_ids=("WS-FIN", "MS-05"),
        ),
        decisions_title="One decision protects the rehearsal date",
        decisions=(
            Decision(
                title="A partial extract lets the rehearsal start on time",
                question=_claim("Accept a partial data extract for the rehearsal?", EXTRACT_ITEM),
                options=(
                    _option("Accept", "No extra cost", "Rehearsal on time", "Some data untested"),
                    _option("Wait", "No extra cost", "Rehearsal moves", "Go-live under pressure"),
                ),
                recommendation=_claim("Accept the partial extract and add the rest later"),
                deadline="10 Apr 2026",
                cost_of_delay=_claim("The rehearsal moves with the extract", EXTRACT_ITEM),
                approval="The SteerCo accepts a partial data extract for the rehearsal",
            ),
        ),
        milestones=MilestoneSection(
            title="The next Milestone depends on the late extract",
            rows=(
                MilestoneRow(
                    milestone_id="MS-05",
                    name="Go-live readiness",
                    variance=_claim("Depends on the blocked data extract", EXTRACT_ITEM),
                ),
            ),
            so_what=(_claim("A date for the extract settles the plan"),),
        ),
        risks=RiskSection(
            title="The late data extract is the top Risk this week",
            rows=(
                RiskRow(
                    risk_id="SIG-005-002",
                    description=_claim("The rehearsal load may fail without data", EXTRACT_ITEM),
                    mitigation=_claim("Load the cleansed tables first"),
                    owner="Client data lead",
                    ask=_claim("Confirm a date for the extract"),
                ),
            ),
            so_what=(_claim("Escalate if no date is agreed at the meeting"),),
        ),
        change_requests_title="One request needs a scope decision",
        change_requests=(
            ChangeRequestRow(
                change_request_id="SIG-005-007",
                kind=ChangeRequestKind.CANDIDATE,
                description=_claim("An additional extract was requested", EXTRA_EXTRACT),
            ),
        ),
        notes=CoreNotes(
            cover=("Welcome the committee.",),
            agenda=("Name the one decision sought.",),
            executive_summary=("Lead with the extract.", "Say what a date would settle."),
            decisions=("Explain that the decision keeps the rehearsal on time.",),
            decision_details=(("Recommend the partial extract.",),),
            milestones=("Show how the Milestone depends on the extract.",),
            risks=("Ask for a date.",),
            change_requests=("Say that the request is not agreed yet.",),
        ),
    )


def run_rest_output() -> PackRestOutput:
    """Budget, Actions and Appendix and their notes."""
    return PackRestOutput(
        budget=BudgetSection(
            title="The contract value is unchanged this period",
            rows=(BudgetRow(line="Contract value", figure=_claim(CONTRACT)),),
            so_what=(_claim("No new spend is requested"),),
        ),
        actions_title="The rehearsal is the focus of the next period",
        next_period=(_claim("Start the rehearsal with the cleansed tables"),),
        appendix=ClaimSlide(
            title="Figures come from the weekly Program data",
            claims=(_claim(f"The baseline contract value is {CONTRACT}"),),
        ),
        notes=RestNotes(
            budget=("Say that nothing changed.",),
            actions=("Agree who confirms the date.",),
            appendix=("Offer this slide only if asked.",),
        ),
    )


def run_cover_output() -> CoverMessageOutput:
    """The cover message's three bullets."""
    return CoverMessageOutput(
        on_plan=f"The Program stands {BEHIND} against the baseline plan.",
        business_help="We ask for a date for the legacy data extract.",
        approvals="A partial data extract for the rehearsal.",
    )
