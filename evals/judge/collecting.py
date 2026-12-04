"""Where calibration examples come from: real agent output of stored evals and runs.

Nothing is written for the purpose: an eval counts only when its run called the model, a
SteerCo Pack draft only when its run did. The held-out seed is never used for examples.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.runs import RunRecord
from evals.judge.examples import Example
from evals.judge.items import JudgeItem, pack_judge_items
from evals.outputs import RunOutputs
from evals.result import EvalResult
from evals.runner import DEV_SEED

logger = logging.getLogger(__name__)

RUN_RECORD: Final = "run.json"
FIRST_DRAFT: Final = "review/pack/steerco-pack-v1.json"
"""The Pack writer's own draft: later versions hold the DM's edits."""
DEMO_FOLDER: Final = "demo"
"""Runs of the demo scripts: their output is canned, whatever their records say."""


def _examples(
    results: Iterable[EvalResult], items: Callable[[RunOutputs], Iterable[JudgeItem]]
) -> tuple[Example, ...]:
    return tuple(
        Example.from_item(item, f"{result.eval_id}, repeat {run.repeat}, week {run.week}")
        for result in results
        if result.request.seed == DEV_SEED
        for run in result.execution.runs
        if run.agent_calls > 0 and run.outputs is not None
        for item in items(run.outputs)
    )


def eval_candidates(results: Iterable[EvalResult]) -> tuple[Example, ...]:
    """Return every judge item of the dev evals in ``results`` that called the model."""
    return _examples(results, lambda outputs: outputs.judge_items)


def rejected_candidates(results: Iterable[EvalResult]) -> tuple[Example, ...]:
    """Return the Claims the support verifier rejected in the same evals, before revision.

    Labels of final output alone would hold few Claims that are not supported, so they could
    not show whether the verifier finds those.
    """
    return _examples(results, lambda outputs: outputs.rejected_claims)


def _drafts(runs_dir: Path) -> Iterator[tuple[RunRecord, PackVersion]]:
    for path in sorted(runs_dir.glob(f"*/*/{FIRST_DRAFT}")):
        folder = path.parents[2]
        try:
            record = RunRecord.model_validate_json((folder / RUN_RECORD).read_bytes())
            draft = PackVersion.model_validate_json(path.read_bytes())
        except (OSError, ValidationError) as error:
            logger.warning("Skipped the pack of run %s: %s", folder.name, type(error).__name__)
            continue
        yield record, draft


def pack_candidates(runs_dir: Path) -> tuple[Example, ...]:
    """Return the slides of each first SteerCo Pack draft whose run called the model."""
    if runs_dir.name == DEMO_FOLDER:
        return ()
    return tuple(
        Example.from_item(item, f"run {record.run_id}, SteerCo Pack version {draft.version}")
        for record, draft in _drafts(runs_dir)
        if record.agent_budget is not None and record.agent_budget.calls > 0
        for item in pack_judge_items(draft)
    )
