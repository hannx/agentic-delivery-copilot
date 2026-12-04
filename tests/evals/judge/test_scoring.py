"""Scoring item by item: saved and traced each time, within the spend cap, resumable."""

from __future__ import annotations

from decimal import Decimal

import pytest

from delivery_copilot.adapters.trace_run import InMemoryTraceSink, RunTracer
from delivery_copilot.domain.redaction import Redactor
from delivery_copilot.domain.tracing import Usage
from evals.judge.examples import ScoreRecord, item_id
from evals.judge.items import JudgeItem
from evals.judge.port import (
    JudgeAccountError,
    JudgeInvalidReplyError,
    JudgeRateLimitedError,
    JudgeReply,
    JudgeRequest,
    JudgeScore,
)
from evals.judge.rubrics import RubricId, load_rubrics
from evals.judge.scoring import JudgeSession, ScoreTask, StopReason, estimate_usd, score_tasks
from evals.settings import JudgeSettings

USAGE = Usage(input_tokens=1000, output_tokens=100)
# 1000 x $0.70 / 1M + 100 x $2.10 / 1M = 0.0007 + 0.00021 = 0.00091
COST = Decimal("0.00091")
SETTINGS = JudgeSettings()


class _Judge:
    def __init__(self, *replies: int | BaseException) -> None:
        self.replies = list(replies)
        self.requests: list[JudgeRequest] = []

    def score(self, request: JudgeRequest) -> JudgeReply:
        self.requests.append(request)
        reply = self.replies.pop(0)
        if isinstance(reply, BaseException):
            raise reply
        return JudgeReply(JudgeScore(reason="Ada said so", score=reply), "m-1", USAGE)


class _Run:
    def __init__(self, *replies: int | BaseException, settings: JudgeSettings = SETTINGS) -> None:
        self.judge = _Judge(*replies)
        self.sink = InMemoryTraceSink()
        self.saved: list[ScoreRecord] = []
        self.session = JudgeSession(
            judge=self.judge,
            tracer=RunTracer(self.sink, Redactor(names=["Ada"], companies=[], secrets=[])),
            settings=settings,
            rubrics=load_rubrics(),
            trace_link="https://traces.example/1",
        )


def _tasks(*texts: str) -> list[ScoreTask]:
    return [
        ScoreTask(JudgeItem(rubric=RubricId.RISK_DESCRIPTION, text=text, part="risk", location="x"))
        for text in texts
    ]


def test_each_score_is_saved_and_traced_once_with_model_tokens_and_cost() -> None:
    run = _Run(4, 2)
    tasks = _tasks("A", "B")

    outcome = score_tasks(tasks, run.session, run.saved.append)

    assert (outcome.scored, outcome.remaining, outcome.stopped) == (2, 0, None)
    assert outcome.spent_usd == 2 * COST
    assert [(record.item_id, record.score) for record in run.saved] == [
        (item_id(tasks[0].item), 4),
        (item_id(tasks[1].item), 2),
    ]
    assert run.saved[0].cost_usd == COST
    assert run.saved[0].trace_link == "https://traces.example/1"
    event = run.sink.events[0]
    assert len(run.sink.events) == 2
    assert (event.model, event.usage, event.cost_usd, event.is_error) == ("m-1", USAGE, COST, False)
    assert event.output == {"reason": "[PERSON] said so", "score": 4}
    assert run.sink.flushes == 1


def test_a_bad_reply_is_asked_once_more_then_recorded_as_not_scored() -> None:
    bad = JudgeInvalidReplyError("the reply was not JSON", USAGE)
    run = _Run(bad, 3, bad, bad, 5)

    outcome = score_tasks(_tasks("A", "B", "C"), run.session, run.saved.append)

    assert [record.score for record in run.saved] == [3, None, 5]
    assert "not JSON" in run.saved[1].reason
    assert run.saved[1].cost_usd == 2 * COST
    assert (outcome.scored, outcome.not_scored) == (2, 1)
    assert [event.is_error for event in run.sink.events] == [True, False, True, True, False]
    assert run.sink.events[0].cost_usd == COST


def test_a_rate_limit_pauses_with_everything_so_far_saved() -> None:
    run = _Run(4, JudgeRateLimitedError("busy", Usage()))

    outcome = score_tasks(_tasks("A", "B", "C"), run.session, run.saved.append)

    assert (outcome.stopped, outcome.remaining) == (StopReason.PAUSED, 2)
    assert len(run.saved) == 1
    assert run.sink.events[1].is_error
    assert run.sink.flushes == 1


def test_ctrl_c_stops_with_everything_so_far_saved() -> None:
    run = _Run(4, KeyboardInterrupt())

    outcome = score_tasks(_tasks("A", "B"), run.session, run.saved.append)

    assert (outcome.stopped, outcome.remaining) == (StopReason.INTERRUPTED, 1)
    assert len(run.saved) == 1


def test_an_account_error_is_traced_and_raised() -> None:
    run = _Run(JudgeAccountError("no credit", Usage()))

    with pytest.raises(JudgeAccountError):
        score_tasks(_tasks("A"), run.session, run.saved.append)

    assert run.sink.events[0].is_error
    assert run.sink.flushes == 1


def test_no_call_is_made_that_could_pass_the_spend_cap() -> None:
    one_call = estimate_usd(_tasks("A"), load_rubrics(), SETTINGS)
    run = _Run(4, 4, settings=SETTINGS.model_copy(update={"max_usd": one_call}))

    outcome = score_tasks(_tasks("A", "B"), run.session, run.saved.append)

    assert (outcome.stopped, outcome.scored, outcome.remaining) == (StopReason.SPEND_CAP, 1, 1)


def test_the_estimate_is_never_below_a_call_of_its_size() -> None:
    # An English text has about 4 characters per token; the estimate counts 3.
    assert estimate_usd([], load_rubrics(), SETTINGS) == 0
    assert estimate_usd(_tasks("A" * 4000), load_rubrics(), SETTINGS) > COST
