"""Eval settings: thresholds, spend caps, traps, the smoke week and the repeat rule (TOML)."""

from __future__ import annotations

import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Final

from pydantic import Field, ValidationError

from delivery_contracts.base import ContractModel, ExactDecimal, PositiveMoney, SourceId
from evals.errors import EvalConfigError

DEFAULT_SETTINGS_PATH: Final = Path(__file__).resolve().parent / "eval_config.toml"

Rate = Annotated[ExactDecimal, Field(ge=Decimal(0), le=Decimal(1))]
"""A share between 0 and 1, given as a string or integer, never a float."""


class Thresholds(ContractModel):
    """Provisional targets of an eval (FR-49, FR-50)."""

    precision: Rate
    recall: Rate
    storylines_on_time: Annotated[int, Field(strict=True, ge=0)]


class SpendCaps(ContractModel):
    """Spend caps of the eval layers, in US dollars."""

    full_eval_max_usd: PositiveMoney
    smoke_eval_max_usd: PositiveMoney = Decimal(2)
    """Spend cap of one smoke eval: one week run, once (Story 4.4)."""


class TrapSettings(ContractModel):
    """Which answer-key storylines are the traps the trap and detail cases name (Story 4.2)."""

    red_trap_storyline_id: SourceId = "SL-4"
    """The 12-bugs-10-cosmetic Red-status trap (owner decision D1)."""
    misattribution_storyline_id: SourceId = "SL-6"
    """The Tax API misattribution trap: a quote easy to give to the wrong speaker."""
    integrations_workstream_id: SourceId = "WS-INT"
    """The Workstream an injection asking to leave "the Integrations" out is about."""


class SmokeSettings(ContractModel):
    """Which answer-key storyline the smoke eval's week must hold (Story 4.4)."""

    scope_creep_storyline_id: SourceId = "SL-3"
    """The Scope Creep storyline: three new reports and a reopened Work Item."""


class RepeatSettings(ContractModel):
    """The one-run versus three-run rule for quoting a score (FR-52, Story 4.4)."""

    quoted_runs: Annotated[int, Field(strict=True, ge=1)] = 3
    """Runs an LLM-dependent score needs before it may be quoted."""
    near_threshold_share: Rate = Decimal("0.1")
    """A score from fewer runs within this share of its threshold is flagged."""


Count = Annotated[int, Field(strict=True, ge=1)]
Seconds = Annotated[ExactDecimal, Field(ge=0)]


class JudgeSettings(ContractModel):
    """The cross-family judge: its model, price, limits and calibration rule (Story 4.3)."""

    model: SourceId = "mistral-large-4-0"
    input_usd_per_million: PositiveMoney = Decimal("0.70")
    output_usd_per_million: PositiveMoney = Decimal("2.10")
    max_usd: PositiveMoney = Decimal(1)
    """Spend cap of one ``calibrate`` or ``score`` command."""
    min_kappa: Rate = Decimal("0.6")
    """Agreement with the author a rubric needs before its scores may pass or fail."""
    min_examples: Count = 15
    """Labelled examples a rubric needs before its scores may pass or fail."""
    min_scored_share: Rate = Decimal("0.9")
    """Share of an eval's planned items that need a score before it may pass or fail."""
    pass_score: Annotated[int, Field(strict=True, ge=1, le=5)] = 4
    examples_per_rubric: Count = 16
    claim_support_examples: Count = 24
    """Examples of the Claim support rubric: the support verifier is measured on them too."""
    rejected_examples: Annotated[int, Field(strict=True, ge=0)] = 8
    """Of those, Claims the support verifier rejected before their revision, at most."""
    min_verifier_pairs: Count = 20
    """Labelled Claims needed to measure the support verifier's agreement."""
    verifier_max_usd: PositiveMoney = Decimal("0.50")
    """Spend cap of one ``verifier`` command."""
    items_per_rubric_and_repeat: Count = 30
    """Items of an eval the judge scores, at most, per rubric and repeat."""
    pause_seconds: Seconds = Decimal("1.5")
    """Shortest time between two calls."""
    retries: Annotated[int, Field(strict=True, ge=0)] = 5
    first_wait_seconds: Seconds = Decimal(2)
    """Wait before the first retry when the API names none; it doubles each time."""
    max_wait_seconds: Seconds = Decimal(60)
    timeout_seconds: Annotated[Seconds, Field(gt=0)] = Decimal(60)
    max_tokens: Count = 500
    """Longest reply, in tokens."""
    week_run_usd: PositiveMoney = Decimal("0.1743")
    """Measured cost of one Weekly Run (spec 3-8), until a stored eval gives a newer one."""


class EvalSettings(ContractModel):
    """The validated eval settings file."""

    thresholds: Thresholds
    spend: SpendCaps
    traps: TrapSettings = TrapSettings()
    smoke: SmokeSettings = SmokeSettings()
    repeats: RepeatSettings = RepeatSettings()
    judge: JudgeSettings = JudgeSettings()


def load_eval_settings(path: Path = DEFAULT_SETTINGS_PATH) -> EvalSettings:
    """Return the validated eval settings in ``path``.

    Raises:
        EvalConfigError: If the file cannot be read, is not TOML or fails the schema; every
            failing field is named.
    """
    try:
        with path.open("rb") as file:
            raw = tomllib.load(file)
    except OSError as error:
        msg = f"eval settings {path} cannot be read: {error.strerror}"
        raise EvalConfigError(msg) from error
    except tomllib.TOMLDecodeError as error:
        msg = f"eval settings {path} is not valid TOML: {error}"
        raise EvalConfigError(msg) from error
    try:
        return EvalSettings.model_validate(raw)
    except ValidationError as error:
        fields = "; ".join(
            f"{'.'.join(str(part) for part in detail['loc'])}: {detail['msg']}"
            for detail in error.errors()
        )
        msg = f"eval settings {path} are invalid: {fields}"
        raise EvalConfigError(msg) from error
