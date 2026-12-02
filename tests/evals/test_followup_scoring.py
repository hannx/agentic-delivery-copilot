"""The Follow-up case (catalogue eval 11): the answer's SKU set against the answer key.

The expected set is the dev answer key's ``follow_up.pareto_sku_ids`` (8 SKUs). Every
expected value below is worked out by hand from the scenario rows of the spec.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from delivery_contracts.analyst_output import Basis, Statement
from delivery_contracts.answer_key import FollowUpAnswer
from delivery_contracts.followup import FollowupAnswer
from delivery_contracts.signals import FactCitation
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.followup import FollowupRecord, UnverifiedFollowupClaim
from delivery_copilot.domain.runs import AgentBudgetRecord
from evals.followup_scoring import (
    FollowupOutcome,
    followup_cost,
    followup_failed,
    followup_lines,
    followup_not_assessed,
    followup_not_run,
    score_followup,
)

QUESTION = "Which 20% of SKUs block 80% of UAT scenarios?"
KEY_SKUS = (
    "SKU-11526",
    "SKU-29484",
    "SKU-95848",
    "SKU-24802",
    "SKU-30568",
    "SKU-39358",
    "SKU-91033",
    "SKU-63907",
)
EXPECTED = FollowUpAnswer(question=QUESTION, pareto_sku_ids=KEY_SKUS)
RUN_ID = "10-20261201T090010Z"
NO_TRACE = "no trace"


def _claim(text: str) -> Statement:
    return Statement(
        text=text,
        basis=Basis.FACT,
        citations=(FactCitation(fact_id="pareto_sku_count.program"),),
    )


def _record(
    *claim_texts: str,
    unverified: tuple[str, ...] = (),
    status: AgentPartStatus = AgentPartStatus.COMPLETED,
) -> FollowupRecord:
    answer = (
        FollowupAnswer(claims=tuple(_claim(text) for text in claim_texts)) if claim_texts else None
    )
    return FollowupRecord(
        followup_id="fu-20261201T090100Z",
        program_id="PRG-ERP",
        run_id=RUN_ID,
        week=10,
        run_status="final",
        question=QUESTION,
        asked_at=datetime(2026, 12, 1, 9, 1, tzinfo=UTC),
        folder="followups/fu-20261201T090100Z",
        status=status,
        status_text="completed" if status is AgentPartStatus.COMPLETED else "stopped at the cap",
        answer=answer,
        unverified=tuple(
            UnverifiedFollowupClaim(location=location, reason="a number was written")
            for location in unverified
        ),
    )


def _skus(ids: tuple[str, ...]) -> str:
    return f"The blockers are {', '.join(ids)}."


def test_the_right_set_with_every_claim_verified_passes() -> None:
    # Order in the answer differs from the key's: a set comparison ignores it.
    record = _record(_skus(tuple(reversed(KEY_SKUS))), "Cleansing them first helps.")

    case = score_followup(record, EXPECTED, None, Decimal("0.16"))

    assert case.outcome is FollowupOutcome.PASS
    assert case.matched_count == 8
    assert case.missing_sku_ids == ()
    assert case.extra_sku_ids == ()
    assert (case.cited_claims, case.claims, case.every_claim_cited) == (2, 2, True)
    assert followup_lines(case) == [
        "Follow-up case (UJ-1): pass",
        f"  Question: {QUESTION}",
        f"  Run {RUN_ID}; SKUs 8 of 8 match the answer key; every Claim cited: yes (2 of 2)",
        "  Cost $0.16; trace: no trace",
    ]


def test_a_wrong_set_fails_listing_missing_and_extra_skus() -> None:
    named = (*KEY_SKUS[:-1], "SKU-00001")
    record = _record(_skus(named))

    case = score_followup(record, EXPECTED, "https://trace.example/t/1", Decimal("0.16"))

    assert case.outcome is FollowupOutcome.FAIL
    assert case.missing_sku_ids == ("SKU-63907",)
    assert case.extra_sku_ids == ("SKU-00001",)
    lines = followup_lines(case)
    assert lines[0] == "Follow-up case (UJ-1): fail"
    assert (
        f"  Run {RUN_ID}; SKUs 7 of 8 match the answer key; every Claim cited: yes (1 of 1)"
    ) in lines
    assert "  Missing SKUs: SKU-63907; extra SKUs: SKU-00001" in lines
    assert lines[-1] == "  Cost $0.16; trace: https://trace.example/t/1"


def test_skus_are_read_from_every_claim_and_counted_once() -> None:
    record = _record(_skus(KEY_SKUS[:4]), _skus(KEY_SKUS[3:]))

    case = score_followup(record, EXPECTED, None, Decimal(0))

    assert case.outcome is FollowupOutcome.PASS
    assert case.found_sku_ids == tuple(sorted(KEY_SKUS))


def test_an_unverified_claim_keeps_the_set_pass_but_not_every_claim_cited() -> None:
    record = _record(_skus(KEY_SKUS), "The top SKU blocks 12 scenarios.", unverified=("claims[1]",))

    case = score_followup(record, EXPECTED, None, Decimal("0.16"))

    assert case.outcome is FollowupOutcome.PASS
    assert (case.cited_claims, case.claims, case.every_claim_cited) == (1, 2, False)
    assert "every Claim cited: no (1 of 2)" in followup_lines(case)[2]


def test_no_answer_fails_with_the_status_text() -> None:
    record = _record(status=AgentPartStatus.STOPPED_AT_CAP)

    case = score_followup(record, EXPECTED, None, None)

    assert case.outcome is FollowupOutcome.FAIL
    assert case.every_claim_cited is False
    assert case.claims == 0
    lines = followup_lines(case)
    assert lines[0] == "Follow-up case (UJ-1): fail"
    assert f"  Run {RUN_ID}; no answer: stopped at the cap; every Claim cited: no" in lines
    assert lines[-1] == "  Cost unknown; trace: no trace"


def test_code_only_is_not_assessed() -> None:
    case = followup_not_assessed(EXPECTED)

    assert case.outcome is FollowupOutcome.NOT_ASSESSED
    assert followup_lines(case) == [
        "Follow-up case (UJ-1): not assessed (code-only run)",
        f"  Question: {QUESTION}",
    ]


def test_not_run_names_the_reason() -> None:
    case = followup_not_run(EXPECTED, "the spend cap was reached")

    assert case.outcome is FollowupOutcome.NOT_RUN
    assert followup_lines(case) == [
        "Follow-up case (UJ-1): not run: the spend cap was reached",
        f"  Question: {QUESTION}",
    ]


def test_an_error_fails_with_its_text() -> None:
    case = followup_failed(EXPECTED, RUN_ID, "the source could not be reached")

    assert case.outcome is FollowupOutcome.FAIL
    assert case.every_claim_cited is False
    assert followup_lines(case) == [
        "Follow-up case (UJ-1): fail",
        f"  Question: {QUESTION}",
        f"  Run {RUN_ID}; error: the source could not be reached; every Claim cited: no",
        "  Cost unknown; trace: no trace",
    ]


def test_the_cost_is_zero_without_calls_and_unknown_when_a_call_reported_none() -> None:
    record = _record(_skus(KEY_SKUS))
    assert followup_cost(record) == Decimal(0)
    budget = AgentBudgetRecord(
        max_budget_usd=Decimal(5),
        cost_usd=None,
        calls=1,
        calls_without_cost=1,
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
    )
    assert followup_cost(record.model_copy(update={"agent_budget": budget})) is None
    known = budget.model_copy(update={"cost_usd": Decimal("0.16"), "calls_without_cost": 0})
    assert followup_cost(record.model_copy(update={"agent_budget": known})) == Decimal("0.16")


def test_a_sku_inside_a_longer_token_is_not_read() -> None:
    record = _record(_skus(KEY_SKUS), "Also XSKU-11111 and SKU-22222-B and SKU-33333x.")

    case = score_followup(record, EXPECTED, None, Decimal(0))

    assert case.outcome is FollowupOutcome.PASS
    assert case.extra_sku_ids == ()
