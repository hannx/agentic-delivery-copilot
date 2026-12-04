"""The stored agreement file: none, invalid and written whole (Story 3.10)."""

from __future__ import annotations

from pathlib import Path

import pytest

from delivery_contracts.support_verifier import SupportAgreement
from delivery_copilot.adapters.support_agreement_json import (
    load_support_agreement,
    save_support_agreement,
)

AGREEMENT = SupportAgreement(verifier_version="v1", compared=24, agreed=20, unsupported=6, caught=4)


def test_no_file_means_not_measured(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    assert load_support_agreement(tmp_path / "none.json") is None
    assert caplog.text == ""


def test_the_file_round_trips(tmp_path: Path) -> None:
    path = tmp_path / "config" / "support_agreement.json"

    save_support_agreement(AGREEMENT, path)

    assert load_support_agreement(path) == AGREEMENT
    assert path.read_text(encoding="utf-8").endswith("}\n")
    assert [file.name for file in path.parent.iterdir()] == [path.name]


@pytest.mark.parametrize("content", [b"{", b'{"compared": 3}', b"\xff"])
def test_an_invalid_file_is_a_warning_and_not_measured(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, content: bytes
) -> None:
    path = tmp_path / "support_agreement.json"
    path.write_bytes(content)

    assert load_support_agreement(path) is None
    assert "support_agreement.json" in caplog.text
    assert str(tmp_path) not in caplog.text


def test_an_unreadable_file_is_a_warning(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    assert load_support_agreement(tmp_path) is None
    assert "cannot be used" in caplog.text
