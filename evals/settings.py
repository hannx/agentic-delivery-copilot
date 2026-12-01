"""Eval settings: provisional score thresholds and the full-eval spend cap (TOML)."""

from __future__ import annotations

import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Final

from pydantic import Field, ValidationError

from delivery_contracts.base import ContractModel, ExactDecimal, PositiveMoney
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


class EvalSettings(ContractModel):
    """The validated eval settings file."""

    thresholds: Thresholds
    spend: SpendCaps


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
