"""The support verifier's verdicts and its measured agreement with the author (Story 3.10)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from delivery_contracts.support_verifier import (
    SupportAgreement,
    SupportFinding,
    SupportVerdicts,
)


def test_a_verdict_holds_one_value_for_verdict_and_reason_and_no_free_text() -> None:
    given = {"verdicts": [{"claim_id": "C1", "finding": "other_subject"}]}

    [verdict] = SupportVerdicts.model_validate(given).verdicts

    assert verdict.finding is SupportFinding.OTHER_SUBJECT
    assert [finding for finding in SupportFinding if finding.supports] == [SupportFinding.SUPPORTED]
    with pytest.raises(ValidationError):
        SupportVerdicts.model_validate(
            {"verdicts": [{"claim_id": "C1", "finding": "supported", "reason": "free text"}]}
        )


@pytest.mark.parametrize(
    "counts",
    [
        {"compared": 0, "agreed": 0, "unsupported": 0, "caught": 0},
        {"compared": 20, "agreed": 21, "unsupported": 0, "caught": 0},
        {"compared": 20, "agreed": 20, "unsupported": 21, "caught": 0},
        {"compared": 20, "agreed": 20, "unsupported": 3, "caught": 4},
        {"compared": 20, "agreed": 20, "unsupported": 3, "caught": 2},
        {"compared": 20, "agreed": 1, "unsupported": 3, "caught": 2},
    ],
)
def test_an_agreement_whose_counts_contradict_each_other_is_refused(
    counts: dict[str, int],
) -> None:
    with pytest.raises(ValidationError):
        SupportAgreement.model_validate({"verifier_version": "v", **counts})


def test_a_possible_agreement_is_accepted() -> None:
    agreement = SupportAgreement(
        verifier_version="v", compared=24, agreed=21, unsupported=7, caught=5
    )
    assert agreement.caught == 5
