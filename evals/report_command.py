"""``copilot eval-report``: write ``evals/report.md`` from the stored eval results (FR-55).

Reads every ``<eval_root>/<eval_id>/result.json`` (sorted by eval ID; an unreadable or
invalid one is skipped, logged and listed in the report), the dev answer key, the matcher
changelog and the judge's stored labels and scores, then writes the report built by
:func:`evals.report.build_report`. No model call, no network, no clock: the same stored
results give a byte-identical report. Besides ``evals.command``, this is the one module the
CLI imports from ``evals``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from evals.answer_key_store import DEFAULT_ANSWER_KEYS_DIR, load_answer_key
from evals.errors import EvalError, ReportWriteError
from evals.judge.eval_scores import JudgeResults, judge_file
from evals.judge.examples import DEFAULT_JUDGE_DIR, JudgeStore
from evals.judge.rubrics import load_rubrics
from evals.matcher_changes import DEFAULT_MATCHER_CHANGES_PATH, load_matcher_changes
from evals.report import build_report
from evals.result import RESULT_FILE, EvalResult
from evals.runner import DEV_SEED, SEED_FOLDERS
from evals.settings import load_eval_settings

logger = logging.getLogger(__name__)

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
DEFAULT_REPORT_PATH: Final = Path(__file__).resolve().parent / "report.md"


@dataclass(frozen=True)
class ReportRequest:
    """The options of ``copilot eval-report``."""

    eval_root: Path
    """Folder of eval folders ``<eval_root>/<eval_id>/``."""
    output: Path = DEFAULT_REPORT_PATH


@dataclass(frozen=True)
class ReportCollaborators:
    """What the report command needs from the outside, wired by the CLI."""

    echo: Callable[[str], None]
    echo_error: Callable[[str], None] | None = None
    """Where the one ``Error:`` line of a failure goes; ``echo`` if None."""
    answer_keys_dir: Path = DEFAULT_ANSWER_KEYS_DIR
    changelog_path: Path = DEFAULT_MATCHER_CHANGES_PATH
    judge_dir: Path = DEFAULT_JUDGE_DIR
    """The judge's examples, labels and scores."""

    def error(self, line: str) -> None:
        """Write an error line."""
        (self.echo_error or self.echo)(line)


def read_results(eval_root: Path) -> tuple[tuple[EvalResult, ...], tuple[str, ...]]:
    """Every stored result under ``eval_root`` and the eval folders skipped as invalid."""
    results: list[EvalResult] = []
    skipped: list[str] = []
    for path in sorted(eval_root.glob(f"*/{RESULT_FILE}")):
        folder = path.parent.name
        try:
            results.append(EvalResult.model_validate_json(path.read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError, ValidationError) as error:
            logger.warning(
                "Skipped eval result of %s: %s",
                folder,
                type(error).__name__,
                extra={"eval": folder},
            )
            skipped.append(folder)
    return tuple(results), tuple(skipped)


def _run(request: ReportRequest, collaborators: ReportCollaborators) -> int:
    key = load_answer_key(collaborators.answer_keys_dir / SEED_FOLDERS[DEV_SEED]).key
    changes = load_matcher_changes(collaborators.changelog_path)
    results, skipped = read_results(request.eval_root)
    judge = JudgeResults(
        settings=load_eval_settings(),
        rubrics=load_rubrics(),
        data=JudgeStore(collaborators.judge_dir).load(),
        eval_scores={
            item.eval_id: judge_file(request.eval_root / item.eval_id).load() for item in results
        },
    )
    report = build_report(results, skipped, key, changes, judge)
    try:
        request.output.parent.mkdir(parents=True, exist_ok=True)
        request.output.write_text(report, encoding="utf-8")
    except OSError as error:
        msg = f"the eval report {request.output} cannot be written: {error.strerror}"
        raise ReportWriteError(msg) from error
    collaborators.echo(f"Eval report: {request.output}")
    return EXIT_OK


def run_report_command(request: ReportRequest, collaborators: ReportCollaborators) -> int:
    """Write the eval report and return the exit code.

    0 when the report is written (also with no stored results); 1 when the answer key, the
    matcher changelog or a judge file is broken or the report cannot be written, with one
    ``Error:`` line.
    """
    try:
        return _run(request, collaborators)
    except EvalError as error:
        collaborators.error(f"Error: {error}")
        return EXIT_FAILED
