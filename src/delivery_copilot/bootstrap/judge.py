"""Composition-root parts of the eval judge: its key, its tracer and its log (Story 4.3).

Also the product's support verifier, connected outside a run so that ``copilot-judge verifier``
can compare it with the author's labels (Story 3.10): the same role settings, prompt and port.

Only ``copilot-judge`` (``evals.judge.cli``) uses them. The product never calls the judge;
this module is here because secrets are read nowhere else (AD-11).
"""

from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from decimal import Decimal
from typing import Final

from delivery_contracts.model_roles import AgentRole, ModelRoleSettings
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.support_agreement_json import save_support_agreement
from delivery_copilot.adapters.trace_run import RunTracer
from delivery_copilot.application.agent_steps import CheckRecorder
from delivery_copilot.application.support_verifier import SupportSession
from delivery_copilot.bootstrap.eval_run import DEFAULT_EVAL_ROOT, trace_url
from delivery_copilot.bootstrap.llm import build_llm_port
from delivery_copilot.bootstrap.support_verifier import DEFAULT_SUPPORT_AGREEMENT
from delivery_copilot.bootstrap.tracing import build_redactor, build_tracer
from delivery_copilot.bootstrap.weekly_run import (
    DEFAULT_CONFIG_DIR,
    DEFAULT_RUNS_DIR,
    RECORDINGS_FOLDER,
    configure_logging,
)

__all__ = [
    "DEFAULT_EVAL_ROOT",
    "DEFAULT_RUNS_DIR",
    "DEFAULT_SUPPORT_AGREEMENT",
    "build_judge_tracer",
    "configure_judge_logging",
    "connect_support_verifier",
    "judge_api_key",
    "save_support_agreement",
    "support_verifier_settings",
]

JUDGE_KEY: Final = "MISTRAL_API_KEY"
EVAL_PROGRAM: Final = "PRG-ERP"
"""The Program of the dev evals the examples come from."""


def _eval_program() -> ProgramConfig:
    return load_program_config(DEFAULT_CONFIG_DIR, EVAL_PROGRAM)


def support_verifier_settings() -> ModelRoleSettings:
    """Return the support verifier's model and effort, as the runs use them.

    Raises:
        ProgramConfigError: If the Program config is missing or invalid.
    """
    return _eval_program().model_roles.settings(AgentRole.SUPPORT_VERIFIER)


def connect_support_verifier(
    run_id: str,
    recorder: CheckRecorder,
    max_budget_usd: Decimal,
    env: Mapping[str, str] | None = None,
) -> SupportSession:
    """Return the live support verifier of one command; nothing is called yet.

    Args:
        run_id: Names the command's trace.
        recorder: Keeps what goes wrong with a call.
        max_budget_usd: The command's spend cap.
        env: Where secrets are read; ``os.environ`` if None.
    """
    config = _eval_program()
    tracer = build_tracer(run_id, env)
    llm = build_llm_port(
        "live",
        DEFAULT_RUNS_DIR / RECORDINGS_FOLDER,
        roles=config.model_roles,
        tracer=tracer,
        call_timeout_seconds=config.run_budget.call_timeout_seconds,
        redactor=build_redactor(env),
    )
    return SupportSession(llm, tracer, recorder, max_budget_usd)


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
