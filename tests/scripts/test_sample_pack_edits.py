"""The owner's pack-edits demo: v1, a clean edit to v2, a leaking edit to v3, the edit log."""

from __future__ import annotations

from pathlib import Path

import pytest
from sample_pack_edits import DEFAULT_OUT, LEAK_EDIT, PROGRAM_ID, RUN_ID, main, run_demo

from delivery_contracts.error_log import ErrorType
from delivery_copilot.domain.pack_versions import EditWarningKind


def test_the_demo_prints_both_edits_the_warning_and_the_edit_log(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert main(["--out", str(tmp_path)]) == 0
    printed = capsys.readouterr().out
    assert printed.startswith(f"Version 1 written: the Pack writer's first draft of run {RUN_ID}\n")
    assert f"SteerCo Pack version 2 of run {RUN_ID} written.\nChanged:\n" in printed
    assert "- warning internal_financials at notes.risks[0]: internal term 'margin'\n" in printed
    assert (
        f"- v3: {tmp_path.resolve()}/runs/{PROGRAM_ID}/{RUN_ID}/review/pack/steerco-pack-v3.json\n"
        in printed
    )
    assert "- v1: first draft; warnings: none\n" in printed
    assert "warnings: internal_financials\nVersions: 3; edits: 2\n" in printed
    assert "- internal_financial_leak (client_safe): Pack edit to version 3:" in printed


def test_the_demo_writes_three_versions_and_logs_no_slide_text(tmp_path: Path) -> None:
    result = run_demo(tmp_path / "runs")
    clean, leaking = result.edits
    assert [path.name for path in leaking.version_paths] == [
        "steerco-pack-v1.json",
        "steerco-pack-v2.json",
        "steerco-pack-v3.json",
    ]
    assert all(path.is_file() for path in leaking.version_paths)
    assert clean.warnings == ()
    assert leaking.entry.warnings == (EditWarningKind.INTERNAL_FINANCIALS,)
    assert [e.error_type for e in result.state.entries] == [ErrorType.INTERNAL_FINANCIAL_LEAK]
    logged = " ".join(e.summary for e in result.state.edits)
    assert LEAK_EDIT.changes[0].new_text not in logged
    assert "margin" not in logged
    assert result.state.stored_run(PROGRAM_ID, "other") is None


def test_the_demo_keeps_its_versions_in_the_out_folder_and_can_run_again(tmp_path: Path) -> None:
    assert main(["--out", str(tmp_path)]) == 0
    assert main(["--out", str(tmp_path)]) == 0
    pack = tmp_path / "runs" / PROGRAM_ID / RUN_ID / "review" / "pack"
    assert sorted(path.name for path in pack.iterdir()) == [
        "steerco-pack-v1.json",
        "steerco-pack-v2.json",
        "steerco-pack-v3.json",
    ]


def test_the_demo_writes_under_out_by_default() -> None:
    assert Path("out/pack-edits") == DEFAULT_OUT
