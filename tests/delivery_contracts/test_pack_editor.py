"""The conversational editor's structured output: a summary and text replacements (Story 5.6)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from delivery_contracts.pack_editor import MAX_CHANGES, PackEditOutput, TextChange


def _change(location: str = "decisions[0].title", text: str = "New title") -> dict[str, str]:
    return {"location": location, "new_text": text}


def test_an_edit_holds_a_summary_and_its_changes_in_order() -> None:
    output = PackEditOutput.model_validate(
        {
            "summary": "Shorter decision title",
            "changes": [_change(), _change("notes.risks[0]", "Lead with the vendor")],
        }
    )
    assert output.changes == (
        TextChange(location="decisions[0].title", new_text="New title"),
        TextChange(location="notes.risks[0]", new_text="Lead with the vendor"),
    )


def test_an_edit_needs_one_to_twelve_changes() -> None:
    with pytest.raises(ValidationError):
        PackEditOutput.model_validate({"summary": "s", "changes": []})
    many = [_change(f"notes.risks[{index}]") for index in range(MAX_CHANGES + 1)]
    with pytest.raises(ValidationError):
        PackEditOutput.model_validate({"summary": "s", "changes": many})
    assert MAX_CHANGES == 12


def test_a_location_changed_twice_is_refused() -> None:
    with pytest.raises(ValidationError, match="once"):
        PackEditOutput.model_validate({"summary": "s", "changes": [_change(), _change()]})


@pytest.mark.parametrize("location", ["", "decisions[0]. title", "Decisions[0]", "a..b", "x[-1]"])
def test_a_location_that_is_not_a_path_is_refused(location: str) -> None:
    with pytest.raises(ValidationError):
        TextChange(location=location, new_text="t")


def test_a_blank_summary_or_text_is_refused() -> None:
    with pytest.raises(ValidationError):
        PackEditOutput.model_validate({"summary": " ", "changes": [_change()]})
    with pytest.raises(ValidationError):
        TextChange(location="notes.risks[0]", new_text="  ")
