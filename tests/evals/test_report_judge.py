"""The "Judge calibration" section: score, agreement and threshold per rubric (Story 4.3)."""

from __future__ import annotations

import shutil
from collections.abc import Callable
from pathlib import Path

import pytest

from delivery_contracts.answer_key import AnswerKey
from evals.judge.eval_scores import JudgeResults, eval_tasks, judge_file
from evals.judge.examples import Example, JudgeData, Label, ScoreRecord, item_id
from evals.judge.items import JudgeItem
from evals.judge.prompting import judge_version
from evals.judge.rubrics import DEFAULT_RUBRICS_DIR, Rubric, RubricId, RubricStatus, load_rubrics
from evals.outputs import RunOutputs
from evals.report import build_report
from evals.report_command import ReportCollaborators, ReportRequest, run_report_command
from evals.result import EvalResult, write_result
from evals.settings import EvalSettings, load_eval_settings

Factory = Callable[..., EvalResult]
EVAL_ID = "eval-20261204T090000Z"
TRACE = "https://traces.example/1"
RUBRICS = {
    rubric_id: Rubric(rubric_id, rubric_id.value, "- 5: best", RubricStatus.APPROVED, "v1")
    for rubric_id in RubricId
} | {
    RubricId.RISK_DESCRIPTION: Rubric(
        RubricId.RISK_DESCRIPTION, "Risk | description", "- 5: best", RubricStatus.APPROVED, "v2"
    )
}
RISK = RUBRICS[RubricId.RISK_DESCRIPTION]
SETTINGS: EvalSettings = load_eval_settings()


def _item(text: str) -> JudgeItem:
    return JudgeItem(rubric=RubricId.RISK_DESCRIPTION, text=text, part="risk", location="x")


def _record(item: JudgeItem, score: int, repeat: int | None = None) -> ScoreRecord:
    return ScoreRecord(
        item_id=item_id(item),
        repeat=repeat,
        rubric=item.rubric,
        rubric_version=RISK.version,
        judge_version=judge_version(SETTINGS.judge.model),
        score=score,
        reason="because",
        trace_link=TRACE,
    )


def _data(labels: list[int], scores: list[int]) -> JudgeData:
    examples = [Example.from_item(_item(f"Example {n}"), "eval-1") for n in range(len(labels))]
    return JudgeData(
        examples=tuple(examples),
        labels=tuple(
            Label(example_id=example.example_id, rubric_version=RISK.version, score=score)
            for example, score in zip(examples, labels, strict=True)
        ),
        scores=tuple(
            _record(example.item, score) for example, score in zip(examples, scores, strict=False)
        ),
    )


def _scored(result: EvalResult, scores: list[int]) -> tuple[EvalResult, tuple[ScoreRecord, ...]]:
    items = tuple(_item(f"Output {n}") for n in range(len(scores)))
    first, *rest = result.execution.runs
    runs = (first.model_copy(update={"outputs": RunOutputs(judge_items=items)}), *rest)
    execution = result.execution.model_copy(update={"runs": runs})
    stored = result.model_copy(update={"execution": execution})
    tasks = eval_tasks(stored, SETTINGS.judge)
    records = tuple(
        _record(task.item, score, task.repeat) for task, score in zip(tasks, scores, strict=True)
    )
    return stored, records


def _section(report: str) -> str:
    start = report.index("## Judge calibration\n")
    return report[start : report.index("\n## ", start + 1)]


def _report(result: EvalResult, key: AnswerKey, judge: JudgeResults) -> str:
    return _section(build_report([result], (), key, (), judge))


def test_a_calibrated_rubric_shows_score_kappa_n_and_pass(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    result, records = _scored(make_result(EVAL_ID, code_only=False), [5, 5, 4])
    labels = [1, 2, 3, 4, 5] * 3
    judge = JudgeResults(SETTINGS, RUBRICS, _data(labels, labels), {EVAL_ID: records})

    [row] = [
        line
        for line in _report(result, dev_key, judge).splitlines()
        if "Risk \\| description" in line
    ]

    assert "Approved by owner" in row
    # 14/3 = 4.67
    assert "median 4.67 (min 4.67, max 4.67) over 1 repeat; 3 of 3 items scored" in row
    assert f"([{EVAL_ID}](#{EVAL_ID.lower()}), [trace](<{TRACE}>))" in row
    assert "| pass (4 of 5 or more) |" in row
    assert "| 1.00 (" in row
    assert "golden/judge/labels.json" in row
    assert "| 15 |" in row
    assert "not run yet" in row  # held-out


def test_too_few_labels_give_a_score_without_pass_or_fail(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    result, records = _scored(make_result(EVAL_ID, code_only=False), [5])
    labels = [1, 5] * 7
    judge = JudgeResults(SETTINGS, RUBRICS, _data(labels, labels), {EVAL_ID: records})

    section = _report(result, dev_key, judge)

    assert "no pass or fail: 14 labelled examples with a judge score, 15 needed" in section
    assert "median 5.00" in section


def test_labels_without_judge_scores_are_shown_as_unfinished(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    judge = JudgeResults(SETTINGS, RUBRICS, _data([4, 5], []), {})

    section = _report(make_result(EVAL_ID, code_only=False), dev_key, judge)

    assert "2 labelled, 2 not scored by the judge yet" in section


def test_no_judge_data_reads_not_run_yet_and_changes_nothing_else(
    make_result: Factory, dev_key: AnswerKey
) -> None:
    result = make_result(EVAL_ID)
    empty = JudgeResults(SETTINGS, RUBRICS, JudgeData(), {})

    report = build_report([result], (), dev_key, (), empty)

    assert "Judge calibration: not run yet" in _section(report)
    assert "docs/judge-calibration-guide.md" in _section(report)
    assert report == build_report([result], (), dev_key, ())


def _command(tmp_path: Path, result: EvalResult) -> tuple[ReportCollaborators, ReportRequest]:
    write_result(result, tmp_path / "eval_runs" / result.eval_id)
    (tmp_path / "changes.json").write_text("[]", encoding="utf-8")
    rubrics = tmp_path / "rubrics"
    shutil.copytree(DEFAULT_RUBRICS_DIR, rubrics)
    collaborators = ReportCollaborators(
        echo=lambda line: None,
        changelog_path=tmp_path / "changes.json",
        judge_dir=tmp_path / "judge",
        rubrics_dir=rubrics,
    )
    request = ReportRequest(eval_root=tmp_path / "eval_runs", output=tmp_path / "report.md")
    return collaborators, request


def test_the_report_command_reads_the_stored_judge_files(
    tmp_path: Path, make_result: Factory
) -> None:
    result, records = _scored(make_result(EVAL_ID, code_only=False), [4])
    collaborators, request = _command(tmp_path, result)
    version = load_rubrics(collaborators.rubrics_dir)[RubricId.RISK_DESCRIPTION].version
    judge_file(request.eval_root / EVAL_ID).save(
        record.model_copy(update={"rubric_version": version}) for record in records
    )

    assert run_report_command(request, collaborators) == 0
    assert "median 4.00" in _section(request.output.read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("broken", "text"),
    [
        ("judge/labels.json", "{"),
        (f"eval_runs/{EVAL_ID}/judge.json", "{"),
        ("rubrics/claim_support.md", "# Claim support\n\nStatus: Aproved\n\ntext\n"),
    ],
)
def test_an_unreadable_judge_file_is_named_in_its_section_only(
    tmp_path: Path, make_result: Factory, broken: str, text: str
) -> None:
    collaborators, request = _command(tmp_path, make_result(EVAL_ID, code_only=False))
    path = tmp_path / broken
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")

    assert run_report_command(request, collaborators) == 0

    report = request.output.read_text(encoding="utf-8")
    assert f"could not be read: `{path.parent.name}/{path.name}`" in _section(report)
    assert str(tmp_path) not in report
    assert "## Eval runs" in report


def test_the_judge_file_of_an_eval_that_is_not_quoted_is_not_read(
    tmp_path: Path, make_result: Factory
) -> None:
    collaborators, request = _command(tmp_path, make_result(EVAL_ID, code_only=False))
    older = request.eval_root / "eval-20261201T090000Z"
    write_result(make_result(older.name, code_only=False), older)
    (older / "judge.json").write_text("{", encoding="utf-8")

    run_report_command(request, collaborators)

    section = _section(request.output.read_text(encoding="utf-8"))
    assert "Judge calibration: not run yet" in section
