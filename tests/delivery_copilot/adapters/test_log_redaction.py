"""The logging filter redacts message, arguments, extra fields and exception text."""

from __future__ import annotations

import io
import logging

from delivery_copilot.adapters.log_redaction import RedactingLogFilter
from delivery_copilot.domain.redaction import Redactor

FORMAT = "%(levelname)s %(message)s who=%(who)s"


def _logger(name: str) -> tuple[logging.Logger, io.StringIO]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(logging.Formatter(FORMAT))
    handler.addFilter(RedactingLogFilter(Redactor.from_name_pools(secrets=("fake-secret-0001",))))
    logger = logging.getLogger(name)
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(logging.INFO)
    return logger, stream


def test_message_args_extra_and_exception_are_redacted() -> None:
    logger, stream = _logger("test_log_redaction.all")
    try:
        raise ValueError("Ada Larkspur used fake-secret-0001")
    except ValueError:
        logger.exception(
            "call %s at %s",
            "Ada",
            "ada.larkspur@example.com",
            extra={"who": {"name": "Larkspur", "phone": "(555) 123-4567"}},
        )
    out = stream.getvalue()
    for leaked in ("Ada", "Larkspur", "example.com", "123-4567", "fake-secret-0001"):
        assert leaked not in out, leaked
    assert "call [PERSON] at [EMAIL]" in out
    assert "ValueError: [PERSON] used [SECRET]" in out
    assert "[PHONE]" in out


def test_filter_never_drops_records() -> None:
    logger, stream = _logger("test_log_redaction.plain")
    logger.info("plain %d", 5, extra={"who": 7})
    assert stream.getvalue() == "INFO plain 5 who=7\n"


def test_stack_info_is_redacted() -> None:
    logger, stream = _logger("test_log_redaction.stack")
    logger.info("Ada here", stack_info=True, extra={"who": "x"})
    assert "Ada" not in stream.getvalue()


class _Unprintable:
    def __str__(self) -> str:
        raise RuntimeError("Ada cannot be printed")


def test_bad_format_args_fall_back_to_redacted_message() -> None:
    logger, stream = _logger("test_log_redaction.badargs")
    logger.info("Ada has %d items", "not a number", extra={"who": "Larkspur"})
    out = stream.getvalue()
    assert "Ada" not in out
    assert "Larkspur" not in out
    assert "[PERSON] has %d items" in out


def test_raising_extra_falls_back_without_leaking_or_raising() -> None:
    logger, stream = _logger("test_log_redaction.unprintable")
    try:
        raise ValueError("Ada failed")
    except ValueError:
        logger.exception("Larkspur %s", "Ada", extra={"who": _Unprintable()})
    out = stream.getvalue()
    assert out.startswith("ERROR [PERSON] %s who=")
    assert "Ada" not in out
    assert "Larkspur" not in out


def test_unprintable_message_becomes_a_fixed_placeholder() -> None:
    logger, stream = _logger("test_log_redaction.placeholder")
    logger.info(_Unprintable(), extra={"who": "Ada"})
    assert stream.getvalue() == "INFO [log message withheld: redaction failed] who=[REDACTED]\n"
