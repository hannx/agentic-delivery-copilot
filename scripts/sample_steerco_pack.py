"""Owner demo: render a hand-built synthetic SteerCo Pack to ``out/steerco-sample.pptx``.

Run ``uv run python scripts/sample_steerco_pack.py`` and open the file in PowerPoint or
Keynote. Everything is synthetic and built here by hand: a pack as the Pack writer (Story
5.3) will return it, a small Fact Registry, the effective state after two DM Overrides and
one unverified Claim. No model is called and no run is read. The deck shows the FR-18 order,
the footers, Citations after each Claim, a highlighted placeholder, an ``[Unverified]`` marker,
an overridden RAG Status with the copilot's original, and a Risk left out as a false
positive. ``--out`` writes elsewhere. ``--style config/steerco-styles/<client>.toml`` draws it
in a client's brand, fonts and colours (copy ``default.toml``); without it the approved
default style is used.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Final

from delivery_contracts.answer_key import RagStatus
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.signals import FactCitation, UtteranceCitation, WorkItemCitation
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
    PreviousAction,
    RiskRow,
    RiskSection,
    SteercoPack,
)
from delivery_contracts.steerco_style import SteercoStyle
from delivery_copilot.adapters.config_toml import load_steerco_style
from delivery_copilot.adapters.steerco_pptx import PptxSteercoRenderer
from delivery_copilot.domain.claims import ClaimIndex
from delivery_copilot.domain.errors import SteercoStyleError
from delivery_copilot.domain.override_commands import (
    FalsePositiveOverride,
    OverrideCommand,
    OverrideKind,
    RagStatusOverride,
)
from delivery_copilot.domain.overrides import (
    EffectiveState,
    ReviewItem,
    RunReview,
    effective_state,
    make_override,
)
from delivery_copilot.domain.steerco_deck import DeckContext, build_deck
from delivery_copilot.domain.steerco_deck_view import SteercoDeck

DEFAULT_OUT: Final = Path("out/steerco-sample.pptx")
USAGE_ERROR: Final = 2
PROGRAM_ID: Final = "PRG-ERP"
RUN_ID: Final = "5-20261127T090000Z"
RECORDED_AT: Final = datetime(2026, 11, 28, 9, tzinfo=UTC)
CONTEXT: Final = DeckContext(
    program_name="Synthetic ERP Programme",
    run_id=RUN_ID,
    as_of=date(2026, 11, 27),
    meeting_date=date(2026, 12, 2),
    reporting_week=5,
)

WI_TEST = WorkItemCitation(work_item_id="WI-142")
WI_VENDOR = WorkItemCitation(work_item_id="WI-207")
UTT_SPONSOR = UtteranceCitation(utterance_id="TR-07-3-U06", speaker_id="SPK-01")
SLIP_CLAIM: Final = PackClaim(
    text="The second data migration rehearsal slipped by [[fact:schedule_variance_time.ms_03]]",
    citations=(WI_TEST, UTT_SPONSOR),
)
UNVERIFIED_CLAIM: Final = PackClaim(
    text="The vendor expects to recover the slip before cutover", citations=(WI_VENDOR,)
)


def sample_registry() -> FactRegistry:
    """A small Fact Registry of client-safe facts, as code would compute them."""
    registry = FactRegistry()
    contract = (SourceReference(dataset="contract"),)
    milestones = (SourceReference(dataset="milestones"),)
    for fields in (
        {
            "fact_id": "schedule_variance_time.ms_03",
            "value": Decimal("1.5"),
            "unit": FactUnit.WEEKS,
            "sources": milestones,
        },
        {"fact_id": "spi_time.total", "value": Decimal("0.9375"), "unit": FactUnit.RATIO},
        {
            "fact_id": "contract_value.total",
            "value": Decimal("2400000"),
            "unit": FactUnit.MONEY,
            "currency": "EUR",
        },
        {
            "fact_id": "approved_change_requests.total",
            "value": Decimal("85000"),
            "unit": FactUnit.MONEY,
            "currency": "EUR",
        },
        {
            "fact_id": "penalty_exposure.total",
            "value": Decimal("120000"),
            "unit": FactUnit.MONEY,
            "currency": "EUR",
        },
    ):
        registry.add(Fact.model_validate({"sources": contract, **fields}))
    return registry


def _review_items() -> tuple[ReviewItem, ...]:
    def rag(target: str, label: str, original: RagStatus, rank: int) -> ReviewItem:
        return ReviewItem(
            kind=OverrideKind.RAG_STATUS,
            target_id=target,
            label=label,
            original=original.value,
            rag_rank=rank,
        )

    return (
        rag("WS-INT", "Integrations", RagStatus.AMBER, 1),
        rag("WS-FIN", "Finance", RagStatus.GREEN, 0),
        rag("WS-TST", "Testing", RagStatus.AMBER, 1),
        rag("MS-03", "Milestone MS-03", RagStatus.AMBER, 1),
        rag("MS-04", "Milestone MS-04", RagStatus.GREEN, 0),
        ReviewItem(
            kind=OverrideKind.RISK_SCORE,
            target_id="SIG-004-001",
            label="Vendor API delivery late",
            original="12\N{EN DASH}16",
            score_min=12,
            score_max=16,
        ),
        ReviewItem(
            kind=OverrideKind.RISK_SCORE,
            target_id="SIG-005-003",
            label="Duplicate supplier records",
            original="6",
            score_min=6,
            score_max=6,
        ),
        ReviewItem(
            kind=OverrideKind.SIGNAL,
            target_id="SIG-005-003",
            label="Duplicate supplier records",
            original="Raised (Moderate)",
        ),
        ReviewItem(
            kind=OverrideKind.CR_CANDIDATE,
            target_id="SIG-005-002",
            label="Extra export format",
            original="Proposed",
        ),
    )


def sample_state() -> EffectiveState:
    """The effective state after two DM Overrides: MS-03 to Red, SIG-005-003 dismissed."""
    items = _review_items()
    commands: tuple[OverrideCommand, ...] = (
        RagStatusOverride(
            kind="rag_status",
            run_id=RUN_ID,
            target_id="MS-03",
            reason="The rehearsal slip now reaches the cutover window",
            status=RagStatus.RED,
        ),
        FalsePositiveOverride(
            kind="signal",
            run_id=RUN_ID,
            target_id="SIG-005-003",
            reason="The duplicates were test records",
        ),
    )
    by_key = {item.key: item for item in items}
    overrides = tuple(
        make_override(
            command,
            by_key[(command.override_kind, command.target_id)],
            program_id=PROGRAM_ID,
            week=CONTEXT.reporting_week,
            recorded_at=RECORDED_AT,
        )
        for command in commands
    )
    return effective_state(RunReview(items=items, overrides=overrides))


def sample_claims() -> ClaimIndex:
    """One unverified Claim, as the verification gate would leave it."""
    return ClaimIndex(
        {(UNVERIFIED_CLAIM.text, UNVERIFIED_CLAIM.citations): "support: not in the Work Item"}
    )


def _option(name: str, cost: str, timeline: str, risk: str) -> DecisionOption:
    return DecisionOption(
        name=name,
        cost=PackClaim(text=cost),
        timeline=PackClaim(text=timeline),
        risk=PackClaim(text=risk),
    )


def _decisions() -> tuple[Decision, ...]:
    return (
        Decision(
            title="Approving a third migration rehearsal protects the go-live date",
            question=PackClaim(
                text="Approve a third data migration rehearsal before cutover?",
                citations=(WI_TEST,),
            ),
            options=(
                _option(
                    "Approve",
                    "Within the existing test budget",
                    "Fits inside the current test window",
                    "Cutover risk falls",
                ),
                _option(
                    "Decline",
                    "No extra cost",
                    "No change",
                    "Cutover runs on the second rehearsal's results",
                ),
            ),
            recommendation=PackClaim(text="Approve: the rehearsal removes the main cutover risk"),
            deadline="09 Dec 2026",
            cost_of_delay=PackClaim(
                text="The rehearsal no longer fits before cutover", citations=(WI_TEST,)
            ),
            approval="The SteerCo approves a third data migration rehearsal",
            owner="Programme sponsor",
        ),
        Decision(
            title="The extra export format needs a scope decision",
            question=PackClaim(
                text="Treat the extra export format as a Change Request?",
                citations=(UTT_SPONSOR,),
            ),
            options=(
                _option("Raise a CR", "Priced as a CR: [€__]", "Planned after pricing", "Low"),
                _option("Absorb", "Unpriced work", "Squeezes the test window", "Scope creep"),
                _option("Defer", "No cost now", "Revisit after go-live", "Users wait"),
            ),
            recommendation=PackClaim(text="Raise a CR so the work is priced before it starts"),
            deadline="16 Dec 2026",
            cost_of_delay=PackClaim(text="The team keeps building unpriced work"),
            approval="The SteerCo asks for a priced Change Request",
        ),
    )


def sample_pack() -> SteercoPack:
    """A full synthetic pack as the Pack writer will return it."""
    return SteercoPack(
        executive_summary=ExecutiveSummary(
            title="Migration is [[fact:schedule_variance_time.ms_03]] behind but go-live holds",
            claims=(SLIP_CLAIM, UNVERIFIED_CLAIM),
            rag_subject_ids=("WS-INT", "WS-FIN", "WS-TST"),
        ),
        decisions_title="Two decisions are needed to protect the cutover",
        decisions=_decisions(),
        milestones=MilestoneSection(
            title="One Milestone is behind baseline and now Red",
            rows=(
                MilestoneRow(milestone_id="MS-03", name="Migration rehearsal", variance=SLIP_CLAIM),
                MilestoneRow(
                    milestone_id="MS-04",
                    name="User acceptance testing",
                    variance=PackClaim(text="On baseline", citations=(WI_TEST,)),
                ),
            ),
            so_what=(PackClaim(text="Schedule ratio is [[fact:spi_time.total]]"),),
        ),
        budget=BudgetSection(
            title="Contract value is [[fact:contract_value.total]] with approved CRs added",
            rows=(
                BudgetRow(
                    line="Contract value", figure=PackClaim(text="[[fact:contract_value.total]]")
                ),
                BudgetRow(
                    line="Approved Change Requests",
                    figure=PackClaim(
                        text="[[fact:approved_change_requests.total]]",
                        citations=(FactCitation(fact_id="approved_change_requests.total"),),
                    ),
                ),
                BudgetRow(
                    line="Penalty exposure",
                    figure=PackClaim(text="[[fact:penalty_exposure.total]]"),
                ),
                BudgetRow(
                    line="Forecast at completion", figure=PackClaim(text="[[fact:eac.total]]")
                ),
            ),
            so_what=(PackClaim(text="No new spend is requested this period"),),
        ),
        risks=RiskSection(
            title="The vendor API delivery is the top Risk this week",
            rows=(
                RiskRow(
                    risk_id="SIG-004-001",
                    description=PackClaim(text="Vendor API delivery late", citations=(WI_VENDOR,)),
                    mitigation=PackClaim(text="Weekly checkpoint with the vendor lead"),
                    owner="Integration lead",
                    ask=PackClaim(text="Sponsor to escalate with the vendor"),
                ),
                RiskRow(
                    risk_id="SIG-005-003",
                    description=PackClaim(text="Duplicate supplier records"),
                ),
            ),
            so_what=(PackClaim(text="Escalate if the API misses the next drop"),),
        ),
        change_requests_title="One CR Candidate waits for the DM's decision",
        change_requests=(
            ChangeRequestRow(
                change_request_id="SIG-005-002",
                kind=ChangeRequestKind.CANDIDATE,
                description=PackClaim(text="Extra export format", citations=(UTT_SPONSOR,)),
            ),
            ChangeRequestRow(
                change_request_id="CR-007",
                kind=ChangeRequestKind.APPROVED,
                description=PackClaim(text="Additional warehouse site"),
            ),
        ),
        benefits=ClaimSlide(
            title="Benefits tracking starts after go-live",
            claims=(PackClaim(text="Baseline measures are agreed with the business"),),
        ),
        actions_title="One previous action is overdue",
        previous_actions=(
            PreviousAction(
                description="Confirm the cutover weekend",
                owner="Programme sponsor",
                due_date=date(2026, 11, 20),
                done=True,
            ),
            PreviousAction(
                description="Sign off the data cleansing rules", due_date=date(2026, 11, 25)
            ),
        ),
        next_period=(PackClaim(text="Run the third rehearsal if approved"),),
        appendix=ClaimSlide(
            title="Method and sources",
            claims=(PackClaim(text="All figures come from the Weekly Run's Fact Registry"),),
        ),
    )


def sample_deck(pack: SteercoPack | None = None) -> SteercoDeck:
    """The deck view of ``pack`` (the sample pack by default) on the sample inputs."""
    return build_deck(
        pack or sample_pack(), sample_registry(), sample_state(), sample_claims(), CONTEXT
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Write the sample deck and print where it is."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where to write the .pptx")
    parser.add_argument(
        "--style", type=Path, help="style file (brand, fonts, colours); default: approved style"
    )
    args = parser.parse_args(argv)
    try:
        style = load_steerco_style(args.style) if args.style else SteercoStyle()
    except SteercoStyleError as error:
        sys.stderr.write(f"{error}\n")
        return USAGE_ERROR
    for font in style.untested_fonts():
        sys.stderr.write(
            f"Warning: the layout was not checked with the font {font}; "
            "look through the deck for text running out of its boxes.\n"
        )
    out: Path = args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(PptxSteercoRenderer(style).render_steerco_pack(sample_deck()))
    sys.stdout.write(f"SteerCo Pack written to {out}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
