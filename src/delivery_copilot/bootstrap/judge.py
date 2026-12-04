"""Composition-root parts of the eval judge: its key, its tracer and its log (Story 4.3).

Only ``copilot-judge`` (``evals.judge.cli``) uses them. The product never calls the judge;
this module is here because secrets are read nowhere else (AD-11).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from typing import Final

from delivery_copilot.adapters.trace_run import RunTracer
from delivery_copilot.bootstrap.eval_run import DEFAULT_EVAL_ROOT, trace_url
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import DEFAULT_RUNS_DIR, configure_logging

__all__ = [
    "DEFAULT_EVAL_ROOT",
    "DEFAULT_RUNS_DIR",
    "build_judge_tracer",
    "configure_judge_logging",
    "judge_api_key",
]

JUDGE_KEY: Final = "MISTRAL_API_KEY"


def judge_api_key(env: Mapping[str, str] | None = None) -> str | None:
    """Return the judge's API key from ``env`` (``os.environ`` if None); None if not set."""
    source = os.environ if env is None else env
    return source.get(JUDGE_KEY, "").strip() or None


def build_judge_tracer(
    run_id: str, env: Mapping[str, str] | None = None
) -> tuple[RunTracer, str | None]:
    """Return the tracer of one judge command and its trace's URL, if it goes to Langfuse."""
    tracer = build_tracer(run_id, env)
    return tracer, trace_url([tracer])


def configure_judge_logging(
    env: Mapping[str, str] | None = None, logger: logging.Logger | None = None
) -> None:
    """Log warnings only, redacted: the author reads examples on the same screen."""
    configure_logging(env, logger)
    (logger or logging.getLogger()).setLevel(logging.WARNING)
