"""The owner's pack-checks demo: a seeded margin leak caught, revised or left unverified."""

from __future__ import annotations

import pytest
from sample_pack_checks import MemoryErrorLog, checked_draft, main

from delivery_contracts.error_log import ErrorType


def test_the_leak_is_caught_and_revised(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith("Attempt 1: 1 failed check(s)\n")
    assert "internal term 'margin'" in printed
    assert "Attempt 2: passed\n" in printed
    assert "Revisions: 1; result: passed\n" in printed
    assert "Unverified open items:\n- (none)\n" in printed


def test_stubborn_leaves_the_note_unverified_with_an_entry_per_attempt(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main(["--stubborn"]) == 0
    printed = capsys.readouterr().out
    assert "Attempt 3: 1 failed check(s)\n" in printed
    assert "Pack writer attempt 3: notes.risks[0]" in printed
    assert "- notes.risks[0]: unverified: failed client_safe" in printed
    checked, log = checked_draft(stubborn=True)
    assert checked.revisions == 2
    assert [e.error_type for e in log.entries] == [ErrorType.INTERNAL_FINANCIAL_LEAK] * 3
    assert log.error_log("PRG-ERP", checked_draft()[1].entries[0].run_id) == tuple(log.entries)


def test_an_empty_error_log_lists_nothing() -> None:
    assert MemoryErrorLog().error_log("PRG-ERP", "run") == ()
