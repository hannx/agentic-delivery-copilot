"""The stored result of one eval (``<eval_dir>/result.json``) and reading earlier results.

A smoke eval records its week (``smoke``); every other eval records its "Scores to quote"
(``summary``, Story 4.4). The eval report (Story 4.5) reads these results; the cost estimate
reads the measured runs of earlier evals.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from delivery_contracts.base import ContractModel
from evals.answer_key_store import AnswerKeyAddition
from evals.followup_scoring import FollowupCase
from evals.human_caught import HumanCaughtCount
from evals.repeats import ScoreSummary
from evals.risk_scoring import RiskStability
from evals.runner import EvalExecution, EvalRun
from evals.scoring import Scorecard
from evals.smoke import SmokeWeek
from evals.trap_scoring import TrapScorecard

logger = logging.getLogger(__name__)

RESULT_FILE: Final = "result.json"


class EvalRequestRecord(ContractModel):
    """What the eval was asked to run."""

    seed: str
    first_week: int
    last_week: int
    repeats: int


class RepeatScore(ContractModel):
    """The scorecard of one repeat, over the weeks it ran."""

    repeat: int
    scope: str
    """Scope folder name, relative to the eval folder."""
    scorecard: Scorecard
    details: TrapScorecard | None = None
    """The trap and detail cases (Story 4.2); None in results written before them."""


class EvalResult(ContractModel):
    """Everything one eval did: request, runs with Signals and costs, scorecards."""

    eval_id: str
    program_id: str
    request: EvalRequestRecord
    additions: tuple[AnswerKeyAddition, ...]
    agent_parts: tuple[str, ...]
    """The agent parts of the Weekly Run when the eval ran; empty means code only."""
    execution: EvalExecution
    scorecards: tuple[RepeatScore, ...]
    risk_stability: tuple[RiskStability, ...] = ()
    """Each Risk case across the repeats: stable weeks, matches and ranges (Story 4.2)."""
    code_only: bool = False
    """Whether no agent steps ran: left out by ``--code-only`` or none configured."""
    followup: FollowupCase | None = None
    """The Follow-up case (Story 6.3); None in results written before it."""
    human_caught: HumanCaughtCount = HumanCaughtCount()
    """Errors people caught that checks missed, from the DM's state (SM-C3, Story 5.8)."""
    smoke: SmokeWeek | None = None
    """The smoke eval's week (Story 4.4); None for any other eval."""
    summary: tuple[ScoreSummary, ...] = ()
    """The scores to quote over the repeats (Story 4.4); empty for a smoke eval."""


def write_result(result: EvalResult, eval_dir: Path) -> Path:
    """Write ``result`` to ``<eval_dir>/result.json`` and return the path."""
    path = eval_dir / RESULT_FILE
    eval_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")
    return path


def earlier_runs(eval_root: Path, seed: str) -> tuple[EvalRun, ...]:
    """Return every run of earlier evals of ``seed`` under ``eval_root``.

    A result file that cannot be read or is invalid is skipped with a warning.
    """
    runs: list[EvalRun] = []
    for path in sorted(eval_root.glob(f"*/{RESULT_FILE}")):
        try:
            result = EvalResult.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValidationError) as error:
            logger.warning(
                "Skipped eval result %s: %s", path, type(error).__name__, extra={"path": str(path)}
            )
            continue
        if result.request.seed == seed:
            runs += result.execution.runs
    return tuple(runs)
