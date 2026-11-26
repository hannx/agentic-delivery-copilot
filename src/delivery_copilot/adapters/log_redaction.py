"""A logging filter that redacts every log record before a handler formats it (FR-43)."""

from __future__ import annotations

import logging
from typing import Final

from delivery_copilot.domain.redaction import Redactor

_STANDARD_ATTRIBUTES: Final = frozenset(
    logging.LogRecord("", 0, "", 0, "", None, None).__dict__
) | {"message", "asctime", "taskName"}
"""Attributes every record has; anything else came in through ``extra``."""

_FORMATTER: Final = logging.Formatter()

FALLBACK_MESSAGE: Final = "[log message withheld: redaction failed]"
REDACTED_FIELD: Final = "[REDACTED]"


class RedactingLogFilter(logging.Filter):
    """Replaces personal data and secrets in a record's message, extras and traceback.

    The record is changed in place and never dropped: the message is formatted with its
    arguments and redacted, ``extra`` fields are redacted, and exception and stack text
    is rendered and redacted up front, so no handler can render the raw exception.
    """

    def __init__(self, redactor: Redactor) -> None:
        """Redact with ``redactor``."""
        super().__init__()
        self.redactor = redactor

    def filter(self, record: logging.LogRecord) -> bool:
        """Redact ``record`` in place and let it through; never raises.

        If the message cannot be formatted or a field cannot be redacted, the record keeps
        only its redacted raw message (or a fixed placeholder) with no arguments, extras,
        exception or stack text.
        """
        original = record.msg
        try:
            self._redact(record)
        except Exception:  # a log call must never fail; fall back instead
            self._fallback(record, original)
        return True

    def _redact(self, record: logging.LogRecord) -> None:
        redact = self.redactor.redact
        record.msg = redact(record.getMessage())
        record.args = None
        for key, value in list(record.__dict__.items()):
            if key not in _STANDARD_ATTRIBUTES:
                setattr(record, key, self.redactor.redact_value(value))
        if record.exc_info:
            record.exc_text = record.exc_text or _FORMATTER.formatException(record.exc_info)
            record.exc_info = None
        if record.exc_text:
            record.exc_text = redact(record.exc_text)
        if record.stack_info:
            record.stack_info = redact(record.stack_info)

    def _fallback(self, record: logging.LogRecord, original: object) -> None:
        try:
            record.msg = self.redactor.redact(str(original))
        except Exception:  # even str() may fail; use a fixed text
            record.msg = FALLBACK_MESSAGE
        record.args = None
        for key in list(record.__dict__):
            if key not in _STANDARD_ATTRIBUTES:
                setattr(record, key, REDACTED_FIELD)
        record.exc_info = None
        record.exc_text = None
        record.stack_info = None
