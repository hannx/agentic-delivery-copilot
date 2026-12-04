"""``copilot-judge`` end to end with a fake judge: collect, label, calibrate, score."""

from __future__ import annotations

import json
import shutil
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from delivery_copilot.domain.tracing import Usage
from evals.judge.cli import JudgeCli, build_app
from evals.judge.examples import Example, JudgeStore, Label
from evals.judge.items import JudgeItem
from evals.judge.mistral import NO_CREDIT
from evals.judge.port import (
    JudgeAccountError,
    JudgeInvalidReplyError,
    JudgePort,
    JudgeRateLimitedError,
    JudgeReply,
    JudgeRequest,
    JudgeScore,
)
from evals.judge.rubrics import DEFAULT_RUBRICS_DIR, RubricId, load_rubrics
from evals.outputs import RunOutputs
from evals.result import EvalResult, write_result
from evals.settings import JudgeSettings

Factory = Callable[..., EvalResult]
KEY: Mapping[str, str] = {"MISTRAL_API_KEY": "fake-key-for-tests"}
EVAL_ID = "eval-20261204T090000Z"


class _Judge:
    """Gives the score written in each text (``Risk 4``); raises ``errors`` first."""

    def __init__(self) -> None:
        self.calls = 0
        self.errors: list[Exception | None] = []

    def score(self, request: JudgeRequest) -> JudgeReply:
        self.calls += 1
        error = self.errors.pop(0) if self.errors else None
        if error is not None:
            raise error
        value = int(request.user.split("score=")[1][0])
        usage = Usage(input_tokens=1000, output_tokens=100)
        return JudgeReply(JudgeScore(reason="because", score=value), "m", usage)


class _World:
    def __init__(self, root: Path) -> None:
        self.judge = _Judge()
        self.store = JudgeStore(root / "golden")
        self.eval_root = root / "eval_runs"
        self.deps = JudgeCli(
            store=self.store,
            eval_root=self.eval_root,
            runs_dir=root / "runs",
            env=KEY,
            make_judge=self._make,
            configure_logging=lambda env: None,
        )

    def _make(self, key: str, settings: JudgeSettings) -> JudgePort:
        assert key == "fake-key-for-tests"
        return self.judge

    def run(self, *args: str, typed: str = "") -> Result:
        return CliRunner().invoke(build_app(self.deps), list(args), input=typed)

    def add_eval(self, result: EvalResult, texts: list[str]) -> None:
        items = tuple(
            JudgeItem(rubric=RubricId.RISK_DESCRIPTION, text=text, part="risk", location=text)
            for text in texts
        )
        first, *rest = result.execution.runs
        runs = (first.model_copy(update={"outputs": RunOutputs(judge_items=items)}), *rest)
        execution = result.execution.model_copy(update={"runs": runs})
        stored = result.model_copy(update={"execution": execution})
        write_result(stored, self.eval_root / result.eval_id)

    def add_labelled(self, scores: list[int]) -> None:
        """Labelled examples whose judge score will equal the label."""
        examples = [
            Example.from_item(
                JudgeItem(
                    rubric=RubricId.RISK_DESCRIPTION,
                    text=f"Risk {number} score={score}",
                    part="risk",
                    location="x",
                ),
                source="eval-1",
            )
            for number, score in enumerate(scores)
        ]
        version = load_rubrics()[RubricId.RISK_DESCRIPTION].version
        self.store.examples.save(examples)
        self.store.labels.save(
            Label(example_id=example.example_id, rubric_version=version, score=score)
            for example, score in zip(examples, scores, strict=True)
        )


@pytest.fixture
def world(tmp_path: Path) -> _World:
    return _World(tmp_path)


def test_collect_saves_up_to_16_examples_per_rubric_and_keeps_them(
    world: _World, make_result: Factory
) -> None:
    world.add_eval(make_result(EVAL_ID, code_only=False), [f"Risk {n}" for n in range(20)])

    first = world.run("collect")
    before = world.store.load().examples
    again = world.run("collect")

    assert first.exit_code == 0, first.output
    assert "Risk description: 16 examples (16 new)" in first.output
    assert "SteerCo Pack tone: 0 examples" in first.output
    assert len(before) == 16
    assert "16 examples (0 new)" in again.output
    assert world.store.load().examples == before


def test_collect_without_a_paid_eval_names_the_command_and_its_cost(
    world: _World, make_result: Factory
) -> None:
    world.add_eval(make_result(EVAL_ID), ["Risk"])

    result = world.run("collect")

    assert result.exit_code == 1
    assert "uv run copilot eval --seed dev --weeks 1-10" in result.output
    assert "$1.75" in result.output  # 10 runs x $0.1743 = $1.743, rounded up
    assert "$20.00" in result.output
    assert not world.store.folder.exists()


def test_label_saves_what_is_typed_and_resumes(world: _World, make_result: Factory) -> None:
    world.add_eval(make_result(EVAL_ID, code_only=False), ["Risk A", "Risk B"])
    world.run("collect")

    stopped = world.run("label", typed="4\nq\n")
    finished = world.run("label", typed="2\n")

    assert stopped.exit_code == 0
    assert "1 of 2" in stopped.output
    assert "uv run copilot-judge label" in stopped.output
    assert finished.exit_code == 0
    assert "uv run copilot-judge calibrate" in finished.output
    assert [label.score for label in world.store.load().labels] == [4, 2]


def test_label_without_examples_points_to_collect(world: _World) -> None:
    result = world.run("label")

    assert result.exit_code == 1
    assert "uv run copilot-judge collect" in result.output


def test_calibrate_scores_labelled_examples_and_prints_kappa_and_n(world: _World) -> None:
    world.add_labelled([1, 2, 3, 4, 5] * 3)

    result = world.run("calibrate", typed="y\n")

    assert result.exit_code == 0, result.output
    assert "15 texts" in result.output
    assert "at most $0.0" in result.output
    assert "Risk description: kappa 1.00, 15 labelled examples" in result.output
    assert "a threshold may be used" in result.output
    assert world.judge.calls == 15
    assert "fake-key" not in result.output

    again = world.run("calibrate")
    assert again.exit_code == 0
    assert world.judge.calls == 15  # nothing left: no call, no question


def test_nothing_left_to_score_needs_no_key(world: _World) -> None:
    world.add_labelled([1, 5])
    world.run("calibrate", "--yes")
    world.deps = replace(world.deps, env={})

    assert world.run("calibrate").exit_code == 0


def test_calibrate_without_a_key_or_labels_says_what_to_do(world: _World) -> None:
    nothing = world.run("calibrate")
    world.add_labelled([4])
    world.deps = replace(world.deps, env={})
    no_key = world.run("calibrate")

    assert (nothing.exit_code, no_key.exit_code) == (1, 1)
    assert "uv run copilot-judge label" in nothing.output
    assert "MISTRAL_API_KEY is not set" in no_key.output
    assert "docs/judge-calibration-guide.md" in no_key.output


def test_declining_the_cost_sends_nothing(world: _World) -> None:
    world.add_labelled([4])

    result = world.run("calibrate", typed="n\n")

    assert result.exit_code == 1
    assert world.judge.calls == 0


def test_a_rate_limit_pauses_and_the_next_run_continues(world: _World) -> None:
    world.add_labelled([1, 2, 5])
    world.judge.errors = [None, JudgeRateLimitedError("busy", Usage())]

    paused = world.run("calibrate", "--yes")
    resumed = world.run("calibrate", "--yes")

    assert paused.exit_code == 0
    assert "Paused" in paused.output
    assert "run the same command again" in paused.output
    assert "unfinished" in paused.output
    assert resumed.exit_code == 0
    assert world.judge.calls == 4
    assert "kappa 1.00, 3 labelled examples" in resumed.output


def test_no_credit_is_one_line_and_exit_1(world: _World) -> None:
    world.add_labelled([4])
    world.judge.errors = [JudgeAccountError(NO_CREDIT, Usage())]

    result = world.run("calibrate", "--yes")

    assert result.exit_code == 1
    assert result.output.count("prepaid credit") == 1
    assert world.judge.calls == 1


def test_retry_asks_again_about_texts_without_a_valid_score(world: _World) -> None:
    world.add_labelled([1, 5])
    bad = JudgeInvalidReplyError("not JSON", Usage())
    world.judge.errors = [bad, bad]

    first = world.run("calibrate", "--yes")
    second = world.run("calibrate", "--yes")
    third = world.run("calibrate", "--yes", "--retry")

    assert "1 got no valid score" in first.output
    assert "--retry" in first.output
    assert "1 got no valid score" in second.output
    assert "kappa 1.00, 2 labelled examples" in third.output
    assert len(world.store.load().scores) == 2


def test_a_changed_rubric_text_is_said_and_its_labels_do_not_count(
    world: _World, tmp_path: Path
) -> None:
    world.add_labelled([1, 5])
    rubrics = tmp_path / "rubrics"
    shutil.copytree(DEFAULT_RUBRICS_DIR, rubrics)
    path = rubrics / "risk_description.md"
    path.write_text(path.read_text(encoding="utf-8").replace("Vague.", "Foggy."), encoding="utf-8")
    world.deps = replace(world.deps, rubrics_dir=rubrics)

    result = world.run("calibrate", "--yes")

    assert world.judge.calls == 0
    assert "2 labels do not count: the rubric's text changed" in result.output


def test_score_scores_the_quoted_dev_eval_and_resumes(world: _World, make_result: Factory) -> None:
    world.add_eval(make_result(EVAL_ID, code_only=False), ["a score=5", "b score=3"])
    world.judge.errors = [None, JudgeRateLimitedError("busy", Usage())]

    paused = world.run("score", "--yes")
    done = world.run("score", "--yes")

    assert paused.exit_code == 0
    assert "unfinished: 1 still to score" in paused.output
    assert EVAL_ID in done.output
    assert "median 4.00 (min 4.00, max 4.00) over 1 repeat; 2 of 2 items scored" in done.output
    assert "no pass or fail" in done.output
    stored = json.loads((world.eval_root / EVAL_ID / "judge.json").read_text(encoding="utf-8"))
    assert [record["score"] for record in stored] == [5, 3]


def test_score_names_an_eval_it_cannot_score(world: _World, make_result: Factory) -> None:
    world.add_eval(make_result(EVAL_ID), [])

    nothing = world.run("score")
    unknown = world.run("score", "--eval", "eval-nope")

    assert nothing.exit_code == 1
    assert "uv run copilot eval --seed dev --weeks 1-10" in nothing.output
    assert unknown.exit_code == 2
    assert "eval-nope" in unknown.output


def test_a_broken_labels_file_is_one_error_line(world: _World) -> None:
    world.store.folder.mkdir()
    (world.store.folder / "labels.json").write_text("{", encoding="utf-8")

    result = world.run("label")

    assert result.exit_code == 1
    assert result.output.startswith("Error: ")
    assert "labels.json" in result.output
