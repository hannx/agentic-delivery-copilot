"""Ask the judge about items one by one: each score is saved and traced before the next call.

Stopping is normal: at a rate limit, at the spend cap or on Ctrl-C everything so far is kept
and the same command continues later. Costs are computed here from the reported tokens and
the configured prices (G-8).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum
from typing import Final

from delivery_copilot.domain.tracing import TraceEvent, TraceKind, Usage
from delivery_copilot.ports.trace import TracePort
from evals.judge.examples import ScoreRecord, item_id
from evals.judge.items import JudgeItem
from evals.judge.port import (
    JudgeCallFailedError,
    JudgeError,
    JudgeInvalidReplyError,
    JudgePort,
    JudgeRateLimitedError,
    JudgeReply,
    JudgeRequest,
)
from evals.judge.prompting import build_request, judge_version, with_reminder
from evals.judge.rubrics import Rubric, RubricId
from evals.settings import JudgeSettings

PER_MILLION: Final = Decimal(1_000_000)
CHARS_PER_TOKEN: Final = 3
"""Counts more tokens than English text has (about 4 characters each), so an estimate from it
is on the high side."""
ASKS: Final = 2
"""How often the judge is asked about one item before it is recorded as not scored."""
MAX_REFUSALS: Final = 3
"""Refused items in a row that show the request format is at fault, not the items."""
TRACE_NAME: Final = "eval_judge"


class StopReason(StrEnum):
    """Why scoring stopped before the last item."""

    PAUSED = "paused"
    SPEND_CAP = "spend cap"
    INTERRUPTED = "interrupted"


@dataclass(frozen=True)
class ScoreTask:
    """One item to score; ``repeat`` is the eval repeat it is from, None for an example."""

    item: JudgeItem
    repeat: int | None = None


@dataclass(frozen=True)
class JudgeSession:
    """What one ``calibrate`` or ``score`` command scores with."""

    judge: JudgePort
    tracer: TracePort
    settings: JudgeSettings
    rubrics: Mapping[RubricId, Rubric]
    trace_link: str | None = None


@dataclass
class ScoringOutcome:
    """What a command scored, what it left and what it spent."""

    remaining: int
    scored: int = 0
    not_scored: int = 0
    spent_usd: Decimal = Decimal(0)
    stopped: StopReason | None = None
    detail: str = ""


def cost_usd(usage: Usage, settings: JudgeSettings) -> Decimal:
    """The price of ``usage``."""
    tokens = (
        usage.input_tokens * settings.input_usd_per_million
        + usage.output_tokens * settings.output_usd_per_million
    )
    return tokens / PER_MILLION


def _call_estimate(request: JudgeRequest, settings: JudgeSettings) -> Decimal:
    tokens = (len(request.system) + len(request.user)) // CHARS_PER_TOKEN + 1
    return cost_usd(Usage(input_tokens=tokens, output_tokens=settings.max_tokens), settings)


def estimate_usd(
    tasks: Iterable[ScoreTask], rubrics: Mapping[RubricId, Rubric], settings: JudgeSettings
) -> Decimal:
    """About what scoring ``tasks`` costs, when no item is asked about twice."""
    requests = (build_request(task.item, rubrics[task.item.rubric]) for task in tasks)
    return sum((_call_estimate(request, settings) for request in requests), Decimal(0))


class _SpendCapReached(Exception):  # noqa: N818  # a signal inside this module, not an error
    pass


@dataclass
class _Scorer:
    session: JudgeSession
    spent_usd: Decimal = Decimal(0)
    item_cost: Decimal | None = field(default=Decimal(0))
    """The known cost of the item being scored; None once a call's cost was not reported."""

    def score(self, task: ScoreTask) -> ScoreRecord:
        """Ask about ``task`` up to :data:`ASKS` times and return its record."""
        request = build_request(task.item, self.session.rubrics[task.item.rubric])
        self.item_cost = Decimal(0)
        reason = ""
        for _ in range(ASKS):
            try:
                reply = self._ask(task.item, request)
            except JudgeInvalidReplyError as error:
                reason = str(error)
                request = with_reminder(request)
                continue
            return self.record(task, reply.score.score, reply.score.reason)
        return self.record(task, None, reason)

    def record(self, task: ScoreTask, value: int | None, reason: str) -> ScoreRecord:
        """The record of ``task``; ``value`` is None when there is no score."""
        session = self.session
        rubric = session.rubrics[task.item.rubric]
        return ScoreRecord(
            item_id=item_id(task.item),
            repeat=task.repeat,
            rubric=task.item.rubric,
            rubric_version=rubric.version,
            judge_version=judge_version(session.settings.model),
            score=value,
            reason=reason,
            cost_usd=self.item_cost,
            trace_link=session.trace_link,
        )

    def _ask(self, item: JudgeItem, request: JudgeRequest) -> JudgeReply:
        estimate = _call_estimate(request, self.session.settings)
        if self.spent_usd + estimate > self.session.settings.max_usd:
            raise _SpendCapReached
        try:
            reply = self.session.judge.score(request)
        except JudgeError as error:
            cost = self._charge(error.usage, estimate)
            self._trace(item, request, error, cost)
            raise
        cost = self._charge(reply.usage, estimate)
        self._trace(item, request, reply, cost)
        return reply

    def _charge(self, usage: Usage | None, estimate: Decimal) -> Decimal | None:
        """Add a call's cost; a call that reported no tokens counts its estimate to the cap."""
        if usage is None:
            self.spent_usd += estimate
            self.item_cost = None
            return None
        cost = cost_usd(usage, self.session.settings)
        self.spent_usd += cost
        if self.item_cost is not None:
            self.item_cost += cost
        return cost

    def _trace(
        self,
        item: JudgeItem,
        request: JudgeRequest,
        result: JudgeReply | JudgeError,
        cost: Decimal | None,
    ) -> None:
        error = result if isinstance(result, JudgeError) else None
        reply = result if isinstance(result, JudgeReply) else None
        self.session.tracer.record(
            TraceEvent(
                kind=TraceKind.AGENT_CALL,
                name=TRACE_NAME,
                role=TRACE_NAME,
                model=self.session.settings.model if reply is None else reply.model,
                input={"system": request.system, "user": request.user},
                output=None if reply is None else reply.score.model_dump(mode="json"),
                metadata={"rubric": item.rubric.value, "item_id": item_id(item)},
                usage=result.usage,
                cost_usd=cost,
                is_error=error is not None,
                error=None if error is None else str(error),
            )
        )


def score_tasks(
    tasks: Sequence[ScoreTask], session: JudgeSession, save: Callable[[ScoreRecord], None]
) -> ScoringOutcome:
    """Score ``tasks`` in order, calling ``save`` after each one.

    An item the API refuses is recorded as not scored once another item is accepted or the
    tasks end; :data:`MAX_REFUSALS` in a row stop the command and none of them is recorded.

    Raises:
        JudgeError: If the key, the account or every request is refused; what was scored before
            is saved.
    """
    scorer = _Scorer(session)
    outcome = ScoringOutcome(remaining=len(tasks))
    refused: list[ScoreRecord] = []

    def keep(records: Iterable[ScoreRecord]) -> None:
        for record in records:
            save(record)
            outcome.remaining -= 1
            outcome.not_scored += record.score is None
            outcome.scored += record.score is not None

    try:
        for task in tasks:
            try:
                record = scorer.score(task)
            except JudgeCallFailedError as error:
                refused.append(scorer.record(task, None, str(error)))
                if len(refused) == MAX_REFUSALS:
                    raise
                continue
            keep([*refused, record])
            refused.clear()
        keep(refused)
    except JudgeRateLimitedError as error:
        outcome.stopped, outcome.detail = StopReason.PAUSED, str(error)
    except _SpendCapReached:
        outcome.stopped = StopReason.SPEND_CAP
    except KeyboardInterrupt:
        outcome.stopped = StopReason.INTERRUPTED
    finally:
        session.tracer.flush()
    outcome.spent_usd = scorer.spent_usd
    return outcome
