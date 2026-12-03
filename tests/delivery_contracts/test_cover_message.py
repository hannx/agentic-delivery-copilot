"""The cover message's structured output: three bullets, in order (Story 5.4)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from delivery_contracts.cover_message import CoverMessageOutput

BULLETS = {
    "on_plan": "The rehearsal slipped but go-live holds",
    "business_help": "Escalate the vendor delivery",
    "approvals": "A third rehearsal",
}


def test_the_output_holds_three_bullets_in_order() -> None:
    output = CoverMessageOutput.model_validate(BULLETS)
    assert list(type(output).model_fields) == ["on_plan", "business_help", "approvals"]
    assert output.approvals == "A third rehearsal"


@pytest.mark.parametrize("name", list(BULLETS))
def test_a_blank_or_missing_bullet_is_refused(name: str) -> None:
    with pytest.raises(ValidationError):
        CoverMessageOutput.model_validate({**BULLETS, name: "  "})
    missing = {key: value for key, value in BULLETS.items() if key != name}
    with pytest.raises(ValidationError):
        CoverMessageOutput.model_validate(missing)


def test_unknown_fields_are_refused() -> None:
    with pytest.raises(ValidationError):
        CoverMessageOutput.model_validate({**BULLETS, "status": "Green"})
