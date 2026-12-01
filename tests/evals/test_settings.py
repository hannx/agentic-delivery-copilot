"""Eval settings: provisional thresholds and the full-eval spend cap, validated from TOML."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest

from evals.errors import EvalConfigError
from evals.settings import DEFAULT_SETTINGS_PATH, load_eval_settings

VALID = """
[thresholds]
precision = "0.8"
recall = "0.7"
storylines_on_time = 5

[spend]
full_eval_max_usd = "20"
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "eval_config.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loads_thresholds_and_cap(tmp_path: Path) -> None:
    settings = load_eval_settings(_write(tmp_path, VALID))

    assert settings.thresholds.precision == Decimal("0.8")
    assert settings.thresholds.recall == Decimal("0.7")
    assert settings.thresholds.storylines_on_time == 5
    assert settings.spend.full_eval_max_usd == Decimal(20)


def test_committed_config_holds_the_provisional_targets() -> None:
    settings = load_eval_settings(DEFAULT_SETTINGS_PATH)

    assert settings.thresholds.precision == Decimal("0.8")
    assert settings.thresholds.recall == Decimal("0.7")
    assert settings.thresholds.storylines_on_time == 5
    assert settings.spend.full_eval_max_usd > 0


@pytest.mark.parametrize(
    ("text", "field"),
    [
        (VALID.replace('"0.8"', '"1.5"'), "thresholds.precision"),
        (VALID.replace('recall = "0.7"', "recall = 0.7"), "thresholds.recall"),
        (VALID.replace("= 5", "= -1"), "thresholds.storylines_on_time"),
        (VALID.replace('"20"', '"0"'), "spend.full_eval_max_usd"),
        (VALID + "\nunknown = 1\n", "unknown"),
    ],
)
def test_invalid_settings_name_the_field(tmp_path: Path, text: str, field: str) -> None:
    path = _write(tmp_path, text)

    with pytest.raises(EvalConfigError, match=field) as raised:
        load_eval_settings(path)
    assert str(path) in str(raised.value)


def test_missing_or_broken_file_is_an_eval_config_error(tmp_path: Path) -> None:
    with pytest.raises(EvalConfigError, match="cannot be read"):
        load_eval_settings(tmp_path / "missing.toml")
    with pytest.raises(EvalConfigError, match="not valid TOML"):
        load_eval_settings(_write(tmp_path, "[thresholds"))
