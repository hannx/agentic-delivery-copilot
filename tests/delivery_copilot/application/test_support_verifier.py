"""Judging Claims in batches: the spend cap, failed calls and partial answers (Story 3.10)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal

import anyio
import pytest
from fake_support_verifier import ALL_SUPPORTED, claims_of
from pydantic import BaseModel

from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES, AgentRole
from delivery_contracts.support_verifier import (
    ClaimVerdict,
    SupportAgreement,
    SupportFinding,
    SupportVerdicts,
)
from delivery_copilot.adapters.llm_fake import Canned, FakeLLM
from delivery_copilot.application import support_verifier
from delivery_copilot.application.support_verifier import (
    MAX_PAIRS,
    SupportAnswers,
    SupportSession,
    SupportVerifier,
    verifier_version,
)
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claim_support import SupportPair
from delivery_copilot.domain.tracing import RunCost, TraceEvent, TraceKind, Usage, summarize_cost
from delivery_copilot.ports.llm import LLMCallError, LLMTimeoutError

SETTINGS = DEFAULT_MODEL_ROLES.settings(AgentRole.SUPPORT_VERIFIER)


@dataclass
class _Ports:
    """The tracer and the recorder of a session."""

    events: list[TraceEvent] = field(default_factory=list)
    results: list[CheckResult] = field(default_factory=list)

    def record(self, event: TraceEvent) -> None:
        self.events.append(event)

    def cost_summary(self) -> RunCost:
        return summarize_cost(self.events)

    def flush(self) -> None:
        pass  # pragma: no cover  # a session never flushes


class _Recorder:
    def __init__(self, ports: _Ports) -> None:
        self.ports = ports

    def record(self, result: CheckResult) -> None:
        self.ports.results.append(result)


class _World:
    def __init__(self, canned: Canned, spent: str | None = "0.10") -> None:
        self.ports = _Ports()
        cost = None if spent is None else Decimal(spent)
        self.ports.record(TraceEvent(kind=TraceKind.AGENT_CALL, name="analyst", cost_usd=cost))
        self.llm = FakeLLM(canned, tracer=self.ports, usage=Usage(), cost_usd=Decimal("0.10"))
        self.session = SupportSession(self.llm, self.ports, _Recorder(self.ports), Decimal("1.00"))

    def judge(self, pairs: Sequence[SupportPair]) -> SupportAnswers:
        return anyio.run(self.session.judge, pairs, "risk")


def _pairs(count: int) -> list[SupportPair]:
    return [SupportPair(f"Claim text {number}", "Cited") for number in range(count)]


def _verdicts(*found: tuple[str, SupportFinding]) -> SupportVerdicts:
    return SupportVerdicts(verdicts=tuple(ClaimVerdict(claim_id=i, finding=f) for i, f in found))


def _canned(*outputs: BaseModel | BaseException) -> Canned:
    return {AgentRole.SUPPORT_VERIFIER: outputs}


def test_claims_are_judged_in_batches_each_with_its_own_small_budget() -> None:
    world = _World({AgentRole.SUPPORT_VERIFIER: ALL_SUPPORTED})
    pairs = _pairs(MAX_PAIRS + 1)

    answers = world.judge([*pairs, pairs[0]])  # the same pair twice is judged once

    assert MAX_PAIRS == 20
    assert answers.findings == dict.fromkeys(pairs, SupportFinding.SUPPORTED)
    assert answers.not_checked == {}
    assert [len(claims_of(request)) for request in world.llm.requests] == [20, 1]
    assert [r.max_budget_usd for r in world.llm.requests] == [Decimal("0.05")] * 2


def test_a_call_never_gets_more_than_what_is_left_of_the_cap() -> None:
    world = _World({AgentRole.SUPPORT_VERIFIER: ALL_SUPPORTED}, spent="0.98")

    world.judge(_pairs(1))

    assert [r.max_budget_usd for r in world.llm.requests] == [Decimal("0.02")]


def test_a_call_that_takes_too_long_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    assert support_verifier.CALL_TIMEOUT_SECONDS == 120
    monkeypatch.setattr(support_verifier, "CALL_TIMEOUT_SECONDS", 0.01)
    world = _World({AgentRole.SUPPORT_VERIFIER: ALL_SUPPORTED})

    async def hang(request: object) -> None:
        await anyio.sleep_forever()

    monkeypatch.setattr(world.llm, "call", hang)

    answers = world.judge(_pairs(1))

    assert answers.not_checked == {
        _pairs(1)[0]: "not checked by the model: the call was stopped because it took too long"
    }


def test_the_same_claim_on_the_same_text_keeps_its_verdict() -> None:
    # Asked again, a model could pass what it rejected: unchanged text is never asked again.
    world = _World(_canned(_verdicts(("C1", SupportFinding.SAYS_LESS))))
    world.judge(_pairs(1))

    again = world.judge(_pairs(1))

    assert again.findings == {_pairs(1)[0]: SupportFinding.SAYS_LESS}
    assert len(world.llm.requests) == 1


@pytest.mark.parametrize("spent", ["1.00", None])
def test_at_the_cap_or_with_unknown_spend_nothing_is_called_and_one_entry_is_written(
    spent: str | None,
) -> None:
    world = _World({AgentRole.SUPPORT_VERIFIER: ALL_SUPPORTED}, spent=spent)

    first = world.judge(_pairs(MAX_PAIRS + 1))
    second = world.judge(_pairs(MAX_PAIRS + 2))

    assert world.llm.requests == []
    assert first.findings == second.findings == {}
    assert set(first.not_checked.values()) == {
        "not checked by the model: the run's spend cap was reached"
        if spent
        else "not checked by the model: the run's spend could not be measured"
    }
    [entry] = world.ports.results
    assert entry.error_type is ErrorType.BUDGET_EXHAUSTED
    assert entry.detail.startswith("Citation support not checked, from risk on: ")


def test_the_cap_reached_between_two_calls_leaves_the_rest_not_checked() -> None:
    world = _World({AgentRole.SUPPORT_VERIFIER: ALL_SUPPORTED}, spent="0.95")

    answers = world.judge(_pairs(MAX_PAIRS + 1))

    assert len(answers.findings) == MAX_PAIRS
    assert list(answers.not_checked) == [_pairs(MAX_PAIRS + 1)[-1]]


@pytest.mark.parametrize(
    ("error", "reason", "logged"),
    [
        (
            LLMCallError("bad", detail="no JSON"),
            "the call ended (Failed: the agent call did not complete)",
            ["risk Citation support (support_verifier) failed: no JSON"],
        ),
        (LLMTimeoutError("late"), "the call ended (Stopped: the call timed out)", []),
        (RuntimeError("boom"), "the call crashed", []),
    ],
)
def test_a_failed_call_leaves_only_its_own_claims_not_checked(
    error: Exception, reason: str, logged: list[str]
) -> None:
    world = _World(_canned(error, _verdicts(("C1", SupportFinding.SUPPORTED))))
    pairs = _pairs(MAX_PAIRS + 1)

    answers = world.judge(pairs)

    assert answers.findings == {pairs[-1]: SupportFinding.SUPPORTED}
    assert answers.not_checked == dict.fromkeys(pairs[:-1], f"not checked by the model: {reason}")
    assert [result.detail for result in world.ports.results] == logged


def test_a_claim_without_exactly_one_verdict_is_not_checked(
    caplog: pytest.LogCaptureFixture,
) -> None:
    supported = SupportFinding.SUPPORTED
    answer = _verdicts(("C1", supported), ("C2", supported), ("C2", supported), ("C9", supported))
    world = _World(_canned(answer))
    pairs = _pairs(3)

    answers = world.judge(pairs)

    assert answers.findings == {pairs[0]: supported}
    assert answers.not_checked == dict.fromkeys(
        pairs[1:], "not checked by the model: its answer held no single verdict"
    )
    assert "2 of 3 Claims got no single verdict, 1 verdicts were for no Claim" in caplog.text


def test_the_version_changes_with_the_model_the_effort_and_the_prompt(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    version = verifier_version(SETTINGS)
    other_model = SETTINGS.model_copy(update={"model": "claude-sonnet-5-5"})
    other_effort = SETTINGS.model_copy(update={"effort": "high"})

    assert version == verifier_version(SETTINGS)
    assert len({version, verifier_version(other_model), verifier_version(other_effort)}) == 3
    monkeypatch.setattr("delivery_copilot.agents.support_verifier.SUPPORT_PROMPT", "Another")
    assert verifier_version(SETTINGS) != version


def test_an_agreement_counts_only_for_the_version_it_was_measured_with() -> None:
    def stored(version: str) -> SupportAgreement:
        return SupportAgreement(
            verifier_version=version, compared=24, agreed=20, unsupported=6, caught=4
        )

    current = stored(verifier_version(SETTINGS))

    assert SupportVerifier.with_agreement(SETTINGS, current).agreement == current
    assert SupportVerifier.with_agreement(SETTINGS, stored("old")).agreement is None
    assert SupportVerifier.with_agreement(SETTINGS, None).agreement is None
    assert support_verifier.SupportVerifier().agreement is None
