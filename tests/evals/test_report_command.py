"""``copilot eval-report``: read stored results, write the report, exit 0 or 1 (Story 4.5)."""

from __future__ import annotations

import json
import logging
import shutil
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from evals.answer_key_store import DEFAULT_ANSWER_KEYS_DIR
from evals.errors import MatcherChangelogError
from evals.matcher_changes import DEFAULT_MATCHER_CHANGES_PATH, MatcherChange, load_matcher_changes
from evals.report_command import (
    ReportCollaborators,
    ReportRequest,
    run_report_command,
)
from evals.result import EvalResult, write_result

Factory = Callable[..., EvalResult]
EVAL_ID = "eval-20261202T120000Z"


class _Console:
    def __init__(self) -> None:
        self.lines: list[str] = []
        self.errors: list[str] = []


def _collaborators(tmp_path: Path, console: _Console, **overrides: Path) -> ReportCollaborators:
    changelog = tmp_path / "matcher_changes.json"
    if not changelog.exists():
        changelog.write_text("[]\n", encoding="utf-8")
    options: dict[str, Path] = {
        "answer_keys_dir": DEFAULT_ANSWER_KEYS_DIR,
        "changelog_path": changelog,
        "judge_dir": tmp_path / "judge",
    } | overrides
    return ReportCollaborators(
        echo=console.lines.append, echo_error=console.errors.append, **options
    )


def _run(tmp_path: Path, console: _Console, **overrides: Path) -> int:
    request = ReportRequest(eval_root=tmp_path / "eval_runs", output=tmp_path / "report.md")
    return run_report_command(request, _collaborators(tmp_path, console, **overrides))


def test_the_report_is_written_from_the_stored_results(
    tmp_path: Path, make_result: Factory
) -> None:
    write_result(make_result(EVAL_ID), tmp_path / "eval_runs" / EVAL_ID)
    console = _Console()

    code = _run(tmp_path, console)

    assert code == 0
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert f"### {EVAL_ID}\n" in report
    assert str(tmp_path) not in report
    assert console.lines == [f"Eval report: {tmp_path / 'report.md'}"]
    assert console.errors == []


def test_two_runs_give_byte_identical_reports(tmp_path: Path, make_result: Factory) -> None:
    write_result(make_result(EVAL_ID), tmp_path / "eval_runs" / EVAL_ID)
    console = _Console()

    _run(tmp_path, console)
    first = (tmp_path / "report.md").read_bytes()
    _run(tmp_path, console)

    assert (tmp_path / "report.md").read_bytes() == first


def test_a_missing_eval_root_still_writes_the_report(tmp_path: Path) -> None:
    console = _Console()

    assert _run(tmp_path, console) == 0
    assert "No stored eval results" in (tmp_path / "report.md").read_text(encoding="utf-8")


def test_an_invalid_result_is_skipped_listed_and_logged(
    tmp_path: Path, make_result: Factory, caplog: pytest.LogCaptureFixture
) -> None:
    write_result(make_result(EVAL_ID), tmp_path / "eval_runs" / EVAL_ID)
    broken = tmp_path / "eval_runs" / "eval-20261130T080000Z"
    broken.mkdir(parents=True)
    (broken / "result.json").write_text("not json", encoding="utf-8")
    console = _Console()

    with caplog.at_level(logging.WARNING):
        code = _run(tmp_path, console)

    assert code == 0
    report = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "- eval-20261130T080000Z" in report
    assert f"### {EVAL_ID}\n" in report
    assert "eval-20261130T080000Z" in caplog.text


def test_a_result_that_is_not_utf8_is_skipped_not_fatal(
    tmp_path: Path, make_result: Factory
) -> None:
    write_result(make_result(EVAL_ID), tmp_path / "eval_runs" / EVAL_ID)
    broken = tmp_path / "eval_runs" / "eval-20261130T080000Z"
    broken.mkdir(parents=True)
    (broken / "result.json").write_bytes(b"\xff\xfe not utf-8")

    code = _run(tmp_path, _Console())

    assert code == 0
    assert "- eval-20261130T080000Z" in (tmp_path / "report.md").read_text(encoding="utf-8")


def test_a_broken_changelog_exits_1_with_one_error_line(tmp_path: Path) -> None:
    (tmp_path / "matcher_changes.json").write_text("{", encoding="utf-8")
    console = _Console()

    assert _run(tmp_path, console) == 1
    assert len(console.errors) == 1
    assert console.errors[0].startswith("Error: ")
    assert not (tmp_path / "report.md").exists()


def test_a_broken_answer_key_exits_1_with_one_error_line(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    shutil.copytree(DEFAULT_ANSWER_KEYS_DIR / "42", keys / "42")
    (keys / "42" / "answer_key.json").write_text("{}", encoding="utf-8")
    console = _Console()

    assert _run(tmp_path, console, answer_keys_dir=keys) == 1
    assert len(console.errors) == 1
    assert console.errors[0].startswith("Error: ")


# --- the matcher changelog ---


def test_an_empty_changelog_has_no_change(tmp_path: Path) -> None:
    path = tmp_path / "changes.json"
    path.write_text("[]", encoding="utf-8")

    assert load_matcher_changes(path) == ()


def test_a_change_is_read_with_its_eval_ids(tmp_path: Path) -> None:
    path = tmp_path / "changes.json"
    entry = {
        "date": "2026-12-01",
        "description": "Week no later than the run week",
        "reason": "Early detection counts",
        "before_eval_id": "eval-20261130T080000Z",
        "after_eval_id": EVAL_ID,
    }
    path.write_text(json.dumps([entry]), encoding="utf-8")

    assert load_matcher_changes(path) == (
        MatcherChange(
            date=date(2026, 12, 1),
            description="Week no later than the run week",
            reason="Early detection counts",
            before_eval_id="eval-20261130T080000Z",
            after_eval_id=EVAL_ID,
        ),
    )


@pytest.mark.parametrize(
    "text", ["{", '{"changes": []}', '[{"date": "2026-12-01"}]', '[{"date": "x"}]']
)
def test_an_invalid_changelog_is_refused_naming_the_file(tmp_path: Path, text: str) -> None:
    path = tmp_path / "changes.json"
    path.write_text(text, encoding="utf-8")

    with pytest.raises(MatcherChangelogError) as raised:
        load_matcher_changes(path)

    assert str(path) in str(raised.value)
    assert raised.value.exit_code == 1


def test_a_missing_changelog_is_refused(tmp_path: Path) -> None:
    with pytest.raises(MatcherChangelogError):
        load_matcher_changes(tmp_path / "missing.json")


def test_the_committed_changelog_starts_empty() -> None:
    assert load_matcher_changes(DEFAULT_MATCHER_CHANGES_PATH) == ()


def test_an_unwritable_output_exits_1_with_one_error_line(tmp_path: Path) -> None:
    (tmp_path / "blocked").write_text("a file, not a folder", encoding="utf-8")
    console = _Console()
    request = ReportRequest(eval_root=tmp_path / "e", output=tmp_path / "blocked" / "report.md")

    code = run_report_command(request, _collaborators(tmp_path, console))

    assert code == 1
    assert len(console.errors) == 1
    assert console.errors[0].startswith("Error: the eval report")
