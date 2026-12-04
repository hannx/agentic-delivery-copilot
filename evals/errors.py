"""Errors of the eval command: each carries the exit code the command ends with."""

from __future__ import annotations

from pathlib import Path
from typing import ClassVar


class EvalError(Exception):
    """A known eval failure: one message, exit code 1."""

    exit_code: ClassVar[int] = 1


class EvalUsageError(EvalError):
    """The eval was asked for wrongly (bad week range or seed): exit code 2."""

    exit_code: ClassVar[int] = 2


class EvalFileError(EvalError):
    """A file an eval command reads or writes is missing, invalid or not writable."""

    def __init__(self, message: str, path: Path) -> None:
        """Keep which file it is."""
        super().__init__(message)
        self.path = path


class EvalConfigError(EvalError):
    """The eval settings file is missing or invalid."""


class AnswerKeyError(EvalError):
    """A seed's answer key or its additions are missing or invalid."""


class HeldoutRefusedError(EvalError):
    """The held-out seed may not be run in this state (AD-12, owner decision D4)."""


class EvalScopeExistsError(EvalError):
    """A state scope folder of the eval already exists, so it would not be fresh."""


class SmokeWeekNotFoundError(EvalError):
    """No answer-key week holds everything the smoke eval needs."""


class MatcherChangelogError(EvalError):
    """The matcher changelog (``evals/matcher_changes.json``) is missing or invalid."""


class ReportWriteError(EvalError):
    """The eval report file cannot be written."""
