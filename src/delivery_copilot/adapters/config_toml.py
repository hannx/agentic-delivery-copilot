"""Loads a Program config from ``<config_dir>/<program_id>.toml`` (NFR-3, AD-11).

No caller string becomes a path: the Program ID is matched against the names of the
``*.toml`` files in the config folder, and only a matching file is read.
"""

from __future__ import annotations

import tomllib
from pathlib import Path
from typing import Final

from pydantic import ValidationError
from pydantic_core import ErrorDetails

from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.steerco_style import SteercoStyle
from delivery_copilot.domain.errors import (
    ProgramConfigError,
    SteercoStyleError,
    UnknownProgramError,
)

CONFIG_SUFFIX: Final = ".toml"


def configured_programs(config_dir: Path) -> tuple[str, ...]:
    """Return the Program IDs that have a config file, sorted.

    Raises:
        ProgramConfigError: If the config folder does not exist.
    """
    if not config_dir.is_dir():
        msg = f"config folder {config_dir} does not exist"
        raise ProgramConfigError(msg)
    return tuple(
        sorted(path.stem for path in config_dir.glob(f"*{CONFIG_SUFFIX}") if path.is_file())
    )


def _field_error(error: ErrorDetails) -> str:
    """Describe one error by field path and message; the input value is never shown."""
    path = ".".join(str(part) for part in error["loc"]) or "<file>"
    return f"{path}: {error['msg']}"


def load_program_config(config_dir: Path, program_id: str) -> ProgramConfig:
    """Return the validated config of ``program_id``.

    Raises:
        UnknownProgramError: If no config file is named after ``program_id``.
        ProgramConfigError: If the folder is missing, or the file is unreadable, is not
            valid TOML, fails the schema (every failing field is named) or names another
            Program.
    """
    programs = configured_programs(config_dir)
    if program_id not in programs:
        configured = ", ".join(programs) or "none"
        msg = f"Program {program_id!r} is not configured; configured Programs: {configured}"
        raise UnknownProgramError(msg)
    path = config_dir / f"{program_id}{CONFIG_SUFFIX}"
    try:
        with path.open("rb") as file:
            raw = tomllib.load(file)
    except tomllib.TOMLDecodeError as error:
        msg = f"Program config {path} is not valid TOML: {error}"
        raise ProgramConfigError(msg) from error
    except OSError as error:
        msg = f"Program config {path} cannot be read ({type(error).__name__})"
        raise ProgramConfigError(msg) from error
    try:
        config = ProgramConfig.model_validate(raw)
    except ValidationError as error:
        details = "\n".join(
            f"  - {_field_error(detail)}" for detail in error.errors(include_input=False)
        )
        msg = f"Program config {path} is invalid:\n{details}"
        raise ProgramConfigError(msg) from error
    if config.program_id != program_id:
        msg = f"Program config {path}: program_id must match the file name ({program_id})"
        raise ProgramConfigError(msg)
    return config


def load_steerco_style(path: Path) -> SteercoStyle:
    """Return the validated SteerCo Pack style in ``path``; what it leaves out keeps the default.

    Raises:
        SteercoStyleError: If the file is unreadable, is not UTF-8 TOML or fails the schema
            (every failing field is named, with the reason, e.g. too little contrast).
    """
    try:
        with path.open("rb") as file:
            raw = tomllib.load(file)
    except tomllib.TOMLDecodeError as error:
        msg = f"Pack style {path} is not valid TOML: {error}"
        raise SteercoStyleError(msg) from error
    except UnicodeDecodeError as error:
        msg = f"Pack style {path} is not UTF-8 text: save it as UTF-8"
        raise SteercoStyleError(msg) from error
    except OSError as error:
        msg = f"Pack style {path} cannot be read ({type(error).__name__})"
        raise SteercoStyleError(msg) from error
    try:
        return SteercoStyle.model_validate(raw)
    except ValidationError as error:
        details = "\n".join(
            f"  - {_field_error(detail)}" for detail in error.errors(include_input=False)
        )
        msg = f"Pack style {path} is invalid:\n{details}"
        raise SteercoStyleError(msg) from error
