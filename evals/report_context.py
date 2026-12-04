"""What the eval report is built from, and which stored eval it quotes per seed (Story 4.5).

The quoted eval of a seed is the latest stored full (not smoke) eval that called the model;
if none did, the latest code-only one. "Latest" is the largest eval ID: eval IDs are UTC
timestamps (``eval-YYYYMMDDTHHMMSSZ``), so they sort in time order.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Final

from delivery_contracts.answer_key import AnswerKey
from evals.judge.eval_scores import JudgeResults, JudgeUnreadable
from evals.matcher_changes import MatcherChange
from evals.plan import FULL_LAYER, SMOKE_LAYER
from evals.report_text import (
    CODE_ONLY_RULE,
    MAKE_ONE_TEXT,
    NO_DEV_TEXT,
    NO_FULL_EVAL_TEXT,
    PAID_RULE,
)
from evals.result import EvalResult
from evals.runner import DEV_SEED, HELDOUT_SEED

LAYER_NAMES: Final = {FULL_LAYER: "full eval", SMOKE_LAYER: "smoke eval"}
SEED_NAMES: Final = {DEV_SEED: "dev", HELDOUT_SEED: "held-out"}


@dataclass(frozen=True)
class Quoted:
    """The eval a seed's scores are quoted from, and the rule that picked it."""

    result: EvalResult
    rule: str


def called_model(result: EvalResult) -> bool:
    """Whether the eval made model calls: agent steps ran or a Follow-up was asked."""
    asked = result.followup is not None and result.followup.followup_id is not None
    return not result.code_only or asked


def layer(result: EvalResult) -> str:
    """The eval's layer: the smoke eval or a full eval."""
    return LAYER_NAMES[SMOKE_LAYER if result.smoke is not None else FULL_LAYER]


def quoted_eval(results: Sequence[EvalResult], seed: str) -> Quoted | None:
    """The eval quoted for ``seed``; None when no full eval of it is stored."""
    full = sorted(
        (item for item in results if item.smoke is None and item.request.seed == seed),
        key=lambda item: item.eval_id,
    )
    paid = [item for item in full if called_model(item)]
    if paid:
        return Quoted(result=paid[-1], rule=PAID_RULE)
    if full:
        return Quoted(result=full[-1], rule=CODE_ONLY_RULE)
    return None


@dataclass(frozen=True)
class ReportContext:
    """Everything the report reads: results, skipped folders, answer key, changelog, judge."""

    results: tuple[EvalResult, ...]
    """Sorted by eval ID."""
    skipped: tuple[str, ...]
    key: AnswerKey
    changes: tuple[MatcherChange, ...]
    judge: JudgeResults | JudgeUnreadable | None = None
    """The judge's scores and calibration; None when nothing about the judge is read."""
    dev: Quoted | None = field(init=False)
    heldout: Quoted | None = field(init=False)

    def __post_init__(self) -> None:
        """Pick the quoted eval of each seed."""
        object.__setattr__(self, "dev", quoted_eval(self.results, DEV_SEED))
        object.__setattr__(self, "heldout", quoted_eval(self.results, HELDOUT_SEED))

    @property
    def missing_text(self) -> str:
        """What a section says when the dev seed has no quoted eval."""
        if not self.results:
            return MAKE_ONE_TEXT
        return NO_DEV_TEXT if self.heldout is not None else NO_FULL_EVAL_TEXT

    def stored(self, eval_id: str) -> EvalResult | None:
        """The stored result of ``eval_id``, if any."""
        return next((item for item in self.results if item.eval_id == eval_id), None)
