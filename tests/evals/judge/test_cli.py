"""``copilot-judge`` end to end with a fake judge: collect, label, calibrate, score."""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from delivery_copilot.adapters.trace_run import RunTracer
from delivery_copilot.bootstrap.judge import build_judge_tracer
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
from evals.judge.rubrics import RubricId, load_rubrics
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


SETTINGS_TEXT = """
[thresholds]
precision = "0.8"
recall = "0.7"
storylines_on_time = 5

[spend]
full_eval_max_usd = "20"
"""
TITLES = {
    RubricId.CLAIM_SUPPORT: "Claim support",
    RubricId.RISK_DESCRIPTION: "Risk description",
    RubricId.RUN_REPORT_TONE: "Run Report tone",
    RubricId.STEERCO_PACK_TONE: "SteerCo Pack tone",
}


class _World:
    def __init__(self, root: Path) -> None:
        self.judge = _Judge()
        self.store = JudgeStore(root / "golden")
        self.eval_root = root / "eval_runs"
        self.rubrics_dir = root / "rubrics"
        self.rubrics_dir.mkdir()
        for rubric_id, title in TITLES.items():
            text = f"# {title}\n\nStatus: Approved by owner\n\n- 5: best\n- 1: worst\n"
            (self.rubrics_dir / f"{rubric_id.value}.md").write_text(text, encoding="utf-8")
        self.settings_path = root / "eval_config.toml"
        self.configure("")
        self.deps = JudgeCli(
            rubrics_dir=self.rubrics_dir,
            settings_path=self.settings_path,
            store=self.store,
            eval_root=self.eval_root,
            runs_dir=root / "runs",
            env=KEY,
            make_judge=self._make,
            configure_logging=lambda env: None,
        )

    def configure(self, judge: str) -> None:
        """Write the eval settings with these ``[judge]`` lines."""
        self.settings_path.write_text(f"{SETTINGS_TEXT}\n[judge]\n{judge}\n", encoding="utf-8")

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
        version = load_rubrics(self.rubrics_dir)[RubricId.RISK_DESCRIPTION].version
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


def test_collect_takes_rejected_claims_to_label_and_score_never_takes_them(
    world: _World, make_result: Factory
) -> None:
    def claims(word: str, count: int) -> tuple[JudgeItem, ...]:
        texts = [f"{word} {number} score=4" for number in range(count)]
        return tuple(
            JudgeItem(
                rubric=RubricId.CLAIM_SUPPORT, text=text, evidence="x", part="p", location="y"
            )
            for text in texts
        )

    result = make_result(EVAL_ID, code_only=False)
    first, *rest = result.execution.runs
    outputs = RunOutputs(judge_items=claims("final", 30), rejected_claims=claims("rejected", 12))
    runs = (first.model_copy(update={"outputs": outputs}), *rest)
    execution = result.execution.model_copy(update={"runs": runs})
    write_result(result.model_copy(update={"execution": execution}), world.eval_root / EVAL_ID)

    collected = world.run("collect")
    scored = world.run("score", "--yes")

    assert "Claim support: 24 examples (24 new)" in collected.output
    texts = [example.item.text for example in world.store.load().examples]
    assert sum(text.startswith("rejected") for text in texts) == 8
    assert (
        "Claim support: median 4.00 (min 4.00, max 4.00) over 1 repeat; 30 of 30" in scored.output
    )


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
    finished = world.run("label", typed="2\n\n")

    assert stopped.exit_code == 0
    assert "1 of 2" in stopped.output
    assert "uv run copilot-judge label" in stopped.output
    assert finished.exit_code == 0
    assert "uv run copilot-judge verifier" in finished.output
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
    assert "about $0.0" in result.output
    assert "at most" not in result.output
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
    world: _World,
) -> None:
    world.add_labelled([1, 5])
    path = world.rubrics_dir / "risk_description.md"
    path.write_text(path.read_text(encoding="utf-8").replace("worst", "poor"), encoding="utf-8")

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
    assert "Next:" not in paused.output
    assert "Next: uv run copilot eval-report" in done.output
    assert EVAL_ID in done.output
    assert "median 4.00 (min 4.00, max 4.00) over 1 repeat; 2 of 2 items scored" in done.output
    assert "no pass or fail" in done.output
    stored = json.loads((world.eval_root / EVAL_ID / "judge.json").read_text(encoding="utf-8"))
    assert [record["score"] for record in stored] == [5, 3]


def test_score_names_an_eval_it_cannot_score(world: _World, make_result: Factory) -> None:
    world.add_eval(make_result(EVAL_ID), [])

    nothing = world.run("score")
    unknown = world.run("score", "--eval", "eval-nope")
    empty = world.run("score", "--eval", EVAL_ID)

    assert nothing.exit_code == 1
    assert "uv run copilot eval --seed dev --weeks 1-10" in nothing.output
    assert unknown.exit_code == 2
    assert "eval-nope" in unknown.output
    assert empty.exit_code == 1
    assert f"{EVAL_ID} holds nothing for the judge" in empty.output
    assert "no stored eval" not in empty.output


def test_a_broken_labels_file_is_one_error_line(world: _World) -> None:
    world.store.folder.mkdir()
    (world.store.folder / "labels.json").write_text("{", encoding="utf-8")

    result = world.run("label")

    assert result.exit_code == 1
    assert result.output.startswith("Error: ")
    assert "labels.json" in result.output


def test_a_model_change_scores_everything_again(world: _World) -> None:
    world.add_labelled([1, 5])
    world.run("calibrate", "--yes")
    world.configure('model = "another-model"')

    result = world.run("calibrate", "--yes")

    assert world.judge.calls == 4
    assert "kappa 1.00, 2 labelled examples" in result.output


def test_the_spend_cap_stops_with_exit_1_and_the_next_run_continues(world: _World) -> None:
    world.add_labelled([1, 2, 5])
    world.configure('max_usd = "0.002"')

    capped = world.run("calibrate", "--yes")
    first_calls = world.judge.calls
    world.configure('max_usd = "1"')
    done = world.run("calibrate", "--yes")

    assert capped.exit_code == 1
    assert "The spend cap of one command is reached" in capped.output
    assert 0 < first_calls < 3
    assert done.exit_code == 0
    assert world.judge.calls == 3


def test_score_scores_only_the_named_eval(world: _World, make_result: Factory) -> None:
    other = "eval-20261203T090000Z"
    world.add_eval(make_result(EVAL_ID, code_only=False), ["a score=5"])
    world.add_eval(make_result(other, code_only=False), ["b score=2"])

    result = world.run("score", "--eval", other, "--yes")

    assert result.exit_code == 0
    assert f"Judge scores of {other}" in result.output
    assert (world.eval_root / other / "judge.json").exists()
    assert not (world.eval_root / EVAL_ID / "judge.json").exists()


def test_the_trace_link_reaches_the_saved_scores(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    link = "https://traces.example/1"

    def traced(run_id: str, env: Mapping[str, str] | None) -> tuple[RunTracer, str]:
        return build_judge_tracer(run_id, env)[0], link

    monkeypatch.setattr("evals.judge.cli.build_judge_tracer", traced)
    world.add_labelled([4])

    world.run("calibrate", "--yes")

    assert [record.trace_link for record in world.store.load().scores] == [link]
