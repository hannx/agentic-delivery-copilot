"""Program config files are found by Program ID and validated with field-named errors."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from delivery_copilot.adapters.config_toml import configured_programs, load_program_config
from delivery_copilot.domain.errors import ProgramConfigError, UnknownProgramError


@pytest.fixture
def config_dir(tmp_path: Path, repo_root: Path) -> Path:
    folder = tmp_path / "programs"
    folder.mkdir()
    shutil.copy(repo_root / "config" / "programs" / "PRG-ERP.toml", folder)
    return folder


def _rewrite(config_dir: Path, old: str, new: str) -> Path:
    path = config_dir / "PRG-ERP.toml"
    text = path.read_text()
    assert old in text
    path.write_text(text.replace(old, new, 1))
    return path


def test_loads_the_committed_config(config_dir: Path) -> None:
    config = load_program_config(config_dir, "PRG-ERP")
    assert config.program_id == "PRG-ERP"


def test_lists_configured_programs_from_file_names(config_dir: Path) -> None:
    (config_dir / "notes.txt").write_text("not a config")
    (config_dir / "PRG-B.toml").write_text("")
    assert configured_programs(config_dir) == ("PRG-B", "PRG-ERP")


@pytest.mark.parametrize("program_id", ["PRG-NOPE", "../programs/PRG-ERP", "PRG-ERP.toml", ""])
def test_unknown_program_names_the_id_and_the_configured_programs(
    config_dir: Path, program_id: str
) -> None:
    with pytest.raises(UnknownProgramError) as caught:
        load_program_config(config_dir, program_id)
    assert repr(program_id) in str(caught.value)
    assert "PRG-ERP" in str(caught.value)


def test_missing_config_folder_is_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ProgramConfigError, match="config folder"):
        load_program_config(tmp_path / "absent", "PRG-ERP")


def test_invalid_value_names_file_and_field(config_dir: Path) -> None:
    path = _rewrite(config_dir, 'workstream_overspend = "0.15"', "workstream_overspend = -1")
    with pytest.raises(ProgramConfigError) as caught:
        load_program_config(config_dir, "PRG-ERP")
    assert str(path) in str(caught.value)
    assert "thresholds.workstream_overspend" in str(caught.value)


def test_every_failing_field_is_named(config_dir: Path) -> None:
    _rewrite(config_dir, 'workstream_overspend = "0.15"', "workstream_overspend = true")
    _rewrite(config_dir, 'crediting_rule = "0/100"', 'crediting_rule = "1/99"\ncolour = 1')
    with pytest.raises(ProgramConfigError) as caught:
        load_program_config(config_dir, "PRG-ERP")
    message = str(caught.value)
    assert "thresholds.workstream_overspend" in message
    assert "earned_value.crediting_rule" in message
    assert "earned_value.colour" in message


def test_bad_band_layout_names_the_bands(config_dir: Path) -> None:
    _rewrite(config_dir, "min_score = 10", "min_score = 11")
    with pytest.raises(ProgramConfigError, match=r"risk_matrix\.bands"):
        load_program_config(config_dir, "PRG-ERP")


def test_broken_toml_names_the_file(config_dir: Path) -> None:
    path = _rewrite(config_dir, 'program_id = "PRG-ERP"', "program_id = ")
    with pytest.raises(ProgramConfigError) as caught:
        load_program_config(config_dir, "PRG-ERP")
    assert str(path) in str(caught.value)
    assert "TOML" in str(caught.value)


def test_program_id_must_match_the_file_name(config_dir: Path) -> None:
    _rewrite(config_dir, 'program_id = "PRG-ERP"', 'program_id = "PRG-OTHER"')
    with pytest.raises(ProgramConfigError, match="program_id"):
        load_program_config(config_dir, "PRG-ERP")


def test_config_values_are_not_echoed(config_dir: Path) -> None:
    _rewrite(config_dir, 'model = "claude-haiku-5-5"', 'model = "secret-looking-value"')
    with pytest.raises(ProgramConfigError) as caught:
        load_program_config(config_dir, "PRG-ERP")
    assert "secret-looking-value" not in str(caught.value)
    assert "model_roles.roles.support_verifier.model" in str(caught.value)


def test_duplicate_disabled_operation_names_the_field(config_dir: Path) -> None:
    _rewrite(
        config_dir,
        "timeout_seconds = 30",
        'timeout_seconds = 30\ndisabled_operations = ["get_finance", "get_finance"]',
    )
    with pytest.raises(ProgramConfigError, match=r"sources\.0\.disabled_operations"):
        load_program_config(config_dir, "PRG-ERP")
