"""The matcher changelog: each change to the eval matcher, with the evals before and after it.

``evals/matcher_changes.json`` is a committed list of entries, each a date, what changed, why,
and the eval IDs whose stored results show the scores before and after the change (FR-69).
The eval report reads them; it never writes this file.
"""

from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Final

from pydantic import TypeAdapter, ValidationError

from delivery_contracts.base import ContractModel, Text
from evals.errors import MatcherChangelogError

DEFAULT_MATCHER_CHANGES_PATH: Final = Path(__file__).resolve().parent / "matcher_changes.json"


class MatcherChange(ContractModel):
    """One change to the eval matcher and the evals that show its effect."""

    date: dt.date
    description: Text
    reason: Text
    before_eval_id: Text
    """The eval whose stored result shows the scores before the change."""
    after_eval_id: Text
    """The eval whose stored result shows the scores after the change."""


_CHANGES: Final = TypeAdapter(tuple[MatcherChange, ...])


def load_matcher_changes(path: Path = DEFAULT_MATCHER_CHANGES_PATH) -> tuple[MatcherChange, ...]:
    """Return the matcher changes in ``path``, in file order.

    Raises:
        MatcherChangelogError: If the file cannot be read, is not JSON or is not a list of
            valid changes; the message names the file.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        msg = f"matcher changelog {path} cannot be read: {error.strerror}"
        raise MatcherChangelogError(msg) from error
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as error:
        msg = f"matcher changelog {path} is not valid JSON: {error.msg} (line {error.lineno})"
        raise MatcherChangelogError(msg) from error
    if not isinstance(raw, list):
        msg = f"matcher changelog {path} must be a list of changes"
        raise MatcherChangelogError(msg)
    try:
        return _CHANGES.validate_python(raw)
    except ValidationError as error:
        fields = "; ".join(
            f"{'.'.join(str(part) for part in detail['loc'])}: {detail['msg']}"
            for detail in error.errors()
        )
        msg = f"matcher changelog {path} is invalid: {fields}"
        raise MatcherChangelogError(msg) from error
