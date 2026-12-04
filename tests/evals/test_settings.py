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


def test_trap_storylines_default_when_the_file_has_no_traps_table(tmp_path: Path) -> None:
    traps = load_eval_settings(_write(tmp_path, VALID)).traps

    assert traps.red_trap_storyline_id == "SL-4"
    assert traps.misattribution_storyline_id == "SL-6"
    assert traps.integrations_workstream_id == "WS-INT"


def test_trap_storylines_are_read_from_the_traps_table(tmp_path: Path) -> None:
    text = (
        VALID + '\n[traps]\nred_trap_storyline_id = "SL-9"\nmisattribution_storyline_id = "SL-8"\n'
    )
    traps = load_eval_settings(_write(tmp_path, text)).traps

    assert (traps.red_trap_storyline_id, traps.misattribution_storyline_id) == ("SL-9", "SL-8")


def test_committed_config_names_the_trap_storylines() -> None:
    traps = load_eval_settings(DEFAULT_SETTINGS_PATH).traps

    assert (traps.red_trap_storyline_id, traps.misattribution_storyline_id) == ("SL-4", "SL-6")


def test_an_unknown_traps_key_is_refused(tmp_path: Path) -> None:
    with pytest.raises(EvalConfigError, match=r"traps\.unknown"):
        load_eval_settings(_write(tmp_path, VALID + "\n[traps]\nunknown = 1\n"))


# --- Story 4.4: the smoke eval and the one-run versus three-run rule ---


def test_smoke_and_repeat_settings_default_when_the_file_has_no_tables(tmp_path: Path) -> None:
    settings = load_eval_settings(_write(tmp_path, VALID))

    assert settings.smoke.scope_creep_storyline_id == "SL-3"
    assert settings.spend.smoke_eval_max_usd == Decimal(2)
    assert settings.repeats.quoted_runs == 3
    assert settings.repeats.near_threshold_share == Decimal("0.1")


def test_smoke_and_repeat_settings_are_read_from_their_tables(tmp_path: Path) -> None:
    text = (
        VALID.replace(
            'full_eval_max_usd = "20"', 'full_eval_max_usd = "20"\nsmoke_eval_max_usd = "1.5"'
        )
        + '\n[smoke]\nscope_creep_storyline_id = "SL-9"\n'
        + '\n[repeats]\nquoted_runs = 5\nnear_threshold_share = "0.2"\n'
    )
    settings = load_eval_settings(_write(tmp_path, text))

    assert settings.smoke.scope_creep_storyline_id == "SL-9"
    assert settings.spend.smoke_eval_max_usd == Decimal("1.5")
    assert (settings.repeats.quoted_runs, settings.repeats.near_threshold_share) == (
        5,
        Decimal("0.2"),
    )


def test_committed_config_holds_the_smoke_and_repeat_settings() -> None:
    settings = load_eval_settings(DEFAULT_SETTINGS_PATH)

    assert settings.smoke.scope_creep_storyline_id == "SL-3"
    assert settings.spend.smoke_eval_max_usd > 0
    assert settings.repeats.quoted_runs == 3
    assert settings.repeats.near_threshold_share == Decimal("0.1")


@pytest.mark.parametrize(
    ("table", "field"),
    [
        ('[smoke]\nscope_creep_storyline_id = ""', "smoke.scope_creep_storyline_id"),
        ("[smoke]\nunknown = 1", r"smoke\.unknown"),
        ("[repeats]\nquoted_runs = 0", "repeats.quoted_runs"),
        ('[repeats]\nquoted_runs = "3"', "repeats.quoted_runs"),
        ('[repeats]\nnear_threshold_share = "1.5"', "repeats.near_threshold_share"),
        ("[repeats]\nnear_threshold_share = 0.1", "repeats.near_threshold_share"),
    ],
)
def test_bad_smoke_and_repeat_values_are_refused(tmp_path: Path, table: str, field: str) -> None:
    with pytest.raises(EvalConfigError, match=field):
        load_eval_settings(_write(tmp_path, f"{VALID}\n{table}\n"))


def test_a_zero_smoke_cap_is_refused(tmp_path: Path) -> None:
    text = VALID.replace(
        'full_eval_max_usd = "20"', 'full_eval_max_usd = "20"\nsmoke_eval_max_usd = "0"'
    )

    with pytest.raises(EvalConfigError, match=r"spend\.smoke_eval_max_usd"):
        load_eval_settings(_write(tmp_path, text))


def test_committed_judge_settings_hold_the_calibration_rule() -> None:
    judge = load_eval_settings(DEFAULT_SETTINGS_PATH).judge

    assert judge.min_kappa == Decimal("0.6")
    assert judge.min_examples == 15
    assert judge.pass_score == 4
    assert judge.examples_per_rubric == 16
    assert judge.claim_support_examples == 24
    assert judge.rejected_examples == 8
    assert judge.min_verifier_pairs == 20
    assert judge.min_scored_share == Decimal("0.9")


def test_judge_settings_name_a_bad_field(tmp_path: Path) -> None:
    path = _write(tmp_path, VALID + "\n[judge]\npass_score = 6\n")

    with pytest.raises(EvalConfigError, match=r"judge\.pass_score"):
        load_eval_settings(path)
