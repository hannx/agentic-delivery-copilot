"""``copilot-judge verifier``: the support verifier compared with the author's own labels."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fake_support_verifier import FakeVerdicts
from pydantic import BaseModel
from typer.testing import CliRunner, Result

from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES, AgentRole
from delivery_contracts.support_verifier import SupportFinding
from delivery_copilot.adapters.llm_fake import FakeLLM, Responder
from delivery_copilot.adapters.support_agreement_json import load_support_agreement
from delivery_copilot.adapters.trace_run import InMemoryTraceSink
from delivery_copilot.application.agent_steps import CheckRecorder
from delivery_copilot.application.support_verifier import SupportSession, verifier_version
from delivery_copilot.bootstrap.judge import build_judge_tracer
from delivery_copilot.domain.errors import ProgramConfigError
from delivery_copilot.domain.tracing import Usage
from delivery_copilot.ports.llm import LLMCallError, LLMConfigError, LLMRequest
from evals.judge.cli import JudgeCli, build_app
from evals.judge.examples import Example, JudgeStore, Label
from evals.judge.items import JudgeItem
from evals.judge.rubrics import RubricId, load_rubrics

SETTINGS = DEFAULT_MODEL_ROLES.settings(AgentRole.SUPPORT_VERIFIER)
SUPPORTED, SAYS_LESS = SupportFinding.SUPPORTED, SupportFinding.SAYS_LESS


class _World:
    def __init__(self, root: Path) -> None:
        self.store = JudgeStore(root / "golden")
        self.agreement = root / "support_agreement.json"
        self.verdicts: Responder = FakeVerdicts(default=SUPPORTED)
        self.llms: list[FakeLLM] = []
        self.sinks: list[InMemoryTraceSink] = []
        self.deps = JudgeCli(
            store=self.store,
            env={},
            configure_logging=lambda env: None,
            connect_verifier=self._connect,
            agreement_path=self.agreement,
        )

    def _connect(
        self, run_id: str, recorder: CheckRecorder, cap: Decimal, env: Mapping[str, str] | None
    ) -> SupportSession:
        tracer, _ = build_judge_tracer(run_id, env)
        assert isinstance(tracer.sink, InMemoryTraceSink)
        self.sinks.append(tracer.sink)
        llm = FakeLLM(
            {AgentRole.SUPPORT_VERIFIER: self.verdicts},
            tracer=tracer,
            usage=Usage(),
            cost_usd=Decimal("0.01"),
        )
        self.llms.append(llm)
        return SupportSession(llm, tracer, recorder, cap)

    def label(self, scores: list[int], version: str | None = None) -> None:
        """One labelled Claim per score; its text holds its number."""
        examples = [
            Example.from_item(
                JudgeItem(
                    rubric=RubricId.CLAIM_SUPPORT,
                    text=f"Claim text {number}",
                    evidence="Cited",
                    part="risk",
                    location="x",
                ),
                source="eval-1",
            )
            for number in range(len(scores))
        ]
        current = version or load_rubrics()[RubricId.CLAIM_SUPPORT].version
        self.store.examples.save(examples)
        self.store.labels.save(
            Label(example_id=example.example_id, rubric_version=current, score=score)
            for example, score in zip(examples, scores, strict=True)
        )

    def run(self, *args: str, typed: str = "") -> Result:
        return CliRunner().invoke(build_app(self.deps), ["verifier", *args], input=typed)


@pytest.fixture
def world(tmp_path: Path) -> _World:
    return _World(tmp_path)


def test_the_agreement_is_printed_with_each_disagreement_and_saved(world: _World) -> None:
    # 15 supported (4 or 5), 6 not: the verifier misses one of those and rejects one good one.
    world.label([5, 4, 5] * 5 + [3, 2, 1, 1, 2, 3])
    rejected = {f"Claim text {number}": SAYS_LESS for number in (0, 15, 16, 17, 18, 19)}
    world.verdicts = FakeVerdicts(rejected, default=SUPPORTED)

    result = world.run(typed="y\n")

    assert result.exit_code == 0, result.output
    assert "claude-haiku-5-5" in result.output
    assert "21 labelled Claims" in result.output
    assert "spend cap $0.50" in result.output
    assert "agreed with you on 19 of 21 Claims (kappa 0.77)" in result.output
    assert "You found 6 not supported; it caught 5 of them" in result.output
    assert "some examples were chosen because this verifier had rejected them" in result.output
    assert "Claim text 0" in result.output
    assert "Claim text 20" in result.output
    assert "Claim text 16" not in result.output
    stored = load_support_agreement(world.agreement)
    assert stored is not None
    assert stored.verifier_version == verifier_version(SETTINGS)
    assert (stored.compared, stored.agreed, stored.unsupported, stored.caught) == (21, 19, 6, 5)
    assert len(world.llms[0].requests) == 2  # at most 20 Claims in one call


def test_the_commands_trace_is_flushed_also_after_too_few_verdicts(world: _World) -> None:
    world.label([5] * 20)

    assert world.run("--yes").exit_code == 0
    world.verdicts = FakeVerdicts()
    assert world.run("--yes").exit_code == 1

    assert [sink.flushes for sink in world.sinks] == [1, 1]


def test_a_verifier_that_cannot_be_connected_is_one_error_line(world: _World) -> None:
    def broken(*_: object) -> SupportSession:
        raise LLMConfigError("a role names a missing tool")

    world.label([5] * 20)
    world.deps = replace(world.deps, connect_verifier=broken)

    result = world.run("--yes")

    assert result.exit_code == 1
    assert result.output.splitlines()[-1] == "Error: a role names a missing tool"


def test_labels_that_do_not_vary_have_no_kappa(world: _World) -> None:
    world.label([5] * 20)

    result = world.run("--yes")

    assert "20 of 20 Claims (kappa not measurable)" in result.output
    assert "You found no Claim that is not supported" in result.output


def test_too_few_labels_say_how_many_are_missing_and_call_nothing(world: _World) -> None:
    world.label([5] * 17)

    result = world.run("--yes")

    assert result.exit_code == 1
    assert "17 Claims are labelled and 20 are needed: 3 are missing" in result.output
    assert "uv run copilot-judge label" in result.output
    assert world.llms == []
    assert not world.agreement.exists()


def test_labels_of_an_older_rubric_text_do_not_count(world: _World) -> None:
    world.label([5] * 20, version="old")

    assert "20 are missing" in world.run("--yes").output
    assert world.llms == []


def test_declining_the_cost_sends_nothing(world: _World) -> None:
    world.label([5] * 20)

    result = world.run(typed="n\n")

    assert result.exit_code == 1
    assert world.llms == []


def test_with_too_few_verdicts_nothing_is_saved_and_the_reason_is_shown(world: _World) -> None:
    world.label([5] * 24)
    calls = iter((True, False))

    def answer(request: LLMRequest[Any]) -> BaseModel:
        if next(calls):
            raise LLMCallError("x", detail="not signed in")
        return FakeVerdicts(default=SUPPORTED)(request)

    world.verdicts = answer

    result = world.run("--yes")

    assert result.exit_code == 1
    assert "not signed in" in result.output
    assert "Only 4 of 24 Claims got a verdict and 20 are needed: nothing was saved" in result.output
    assert not world.agreement.exists()


def test_a_file_that_cannot_be_written_and_a_broken_config_are_one_error_line(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    world.label([5] * 20)
    world.agreement.mkdir()
    unwritable = world.run("--yes")

    def broken() -> None:
        raise ProgramConfigError("config is broken")

    monkeypatch.setattr("evals.judge.cli.support_verifier_settings", broken)
    config = world.run("--yes")

    for result, text in ((unwritable, "support_agreement.json"), (config, "config is broken")):
        assert result.exit_code == 1
        assert result.output.splitlines()[-1].startswith(f"Error: {text}")


def test_the_labelling_order_says_nothing_about_where_a_claim_is_from(world: _World) -> None:
    world.label([5] * 20)
    world.store.labels.save(())

    result = CliRunner().invoke(build_app(world.deps), ["label"], input="s\n" * 20)

    lines = result.output.splitlines()
    shown = [line.strip(" |") for line in lines if "Claim text " in line]
    ids = {e.item.text: e.example_id for e in world.store.load().examples}
    assert [ids[text] for text in shown] == sorted(ids.values())
