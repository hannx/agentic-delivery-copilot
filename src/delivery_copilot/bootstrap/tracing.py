"""Builds the run's redactor, tracer and log redaction; the only place secrets are read.

Secrets come from an explicit environment mapping (default ``os.environ``, AD-11). With
Langfuse keys the run is traced to Langfuse, which also gets the redactor as its ``mask``
(defence in depth); without them traces stay in memory. Either way the redacted trace can
also be exported to a local JSON file.
"""

from __future__ import annotations

import logging
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Final, Protocol

from langfuse import Langfuse

from delivery_copilot.adapters.log_redaction import RedactingLogFilter
from delivery_copilot.adapters.trace_file import JsonTraceFileSink
from delivery_copilot.adapters.trace_langfuse import LangfuseClient, LangfuseTraceSink
from delivery_copilot.adapters.trace_run import InMemoryTraceSink, RunTracer, TraceSink
from delivery_copilot.domain.redaction import Redactor

logger = logging.getLogger(__name__)

SECRET_ENV_NAMES: Final = (
    "ANTHROPIC_API_KEY",
    "LANGFUSE_PUBLIC_KEY",
    "LANGFUSE_SECRET_KEY",
    "MISTRAL_API_KEY",
    "SLACK_BOT_TOKEN",
    "SLACK_APP_TOKEN",
)
"""Credential variables from ``.env.example``; their values are redacted literally."""

LANGFUSE_PUBLIC_KEY: Final = "LANGFUSE_PUBLIC_KEY"
LANGFUSE_SECRET_KEY: Final = "LANGFUSE_SECRET_KEY"  # noqa: S105  # a variable name
LANGFUSE_HOST: Final = "LANGFUSE_HOST"


class LangfuseFactory(Protocol):
    """Builds a Langfuse client; ``langfuse.Langfuse`` in production."""

    # Any: Langfuse's mask receives and returns arbitrary JSON-serialisable data.
    def __call__(
        self, *, public_key: str, secret_key: str, base_url: str | None, mask: Any
    ) -> LangfuseClient:
        """Return a client."""
        ...


def _environ(env: Mapping[str, str] | None) -> Mapping[str, str]:
    return os.environ if env is None else env


def build_redactor(
    env: Mapping[str, str] | None = None, extra_names: Iterable[str] = ()
) -> Redactor:
    """Return a redactor for the name pools, ``extra_names`` and the secret values in ``env``."""
    source = _environ(env)
    secrets = [value for name in SECRET_ENV_NAMES if (value := source.get(name))]
    return Redactor.from_name_pools(secrets=secrets, extra_names=extra_names)


def build_tracer(
    run_id: str,
    env: Mapping[str, str] | None = None,
    client_factory: LangfuseFactory = Langfuse,
    export_dir: Path | None = None,
) -> RunTracer:
    """Return the run's tracer: Langfuse if both keys are set, in memory otherwise.

    If the Langfuse client or the run's root span cannot be created, a warning naming
    only the error type is logged and traces stay in memory. With ``export_dir`` the
    redacted events are also written to ``<export_dir>/<run_id>.trace.json`` on each flush,
    naming the Langfuse trace ID if there is one (Story 7.5).

    Args:
        run_id: Seeds the Langfuse trace ID, so one run is one trace.
        env: Where secrets are read; ``os.environ`` if None.
        client_factory: Builds the Langfuse client; replaced by a fake in tests.
        export_dir: Where the local JSON export is written; None for no export.
    """
    source = _environ(env)
    redactor = build_redactor(source)
    public_key = source.get(LANGFUSE_PUBLIC_KEY)
    secret_key = source.get(LANGFUSE_SECRET_KEY)
    sink: TraceSink | None = None
    if public_key and secret_key:
        # Any: Langfuse passes arbitrary data and extra keyword arguments to its mask.
        def mask(*, data: Any, **_: Any) -> Any:
            return redactor.redact_value(data)

        try:
            client = client_factory(
                public_key=public_key,
                secret_key=secret_key,
                base_url=source.get(LANGFUSE_HOST) or None,
                mask=mask,
            )
            sink = LangfuseTraceSink(client, run_id)
        except Exception as error:  # tracing must never stop a run (NFR-4)
            # Only the type: the message could carry a key or host detail.
            logger.warning(
                "Langfuse setup failed (%s); traces stay in memory", type(error).__name__
            )
    else:
        logger.info("Langfuse keys are not set; traces stay in memory")
    trace_id = sink.trace_id if isinstance(sink, LangfuseTraceSink) else None
    export = None if export_dir is None else JsonTraceFileSink(export_dir, run_id, trace_id)
    return RunTracer(sink or InMemoryTraceSink(), redactor, export=export)


def install_log_redaction(
    redactor: Redactor, logger: logging.Logger | None = None
) -> RedactingLogFilter:
    """Add one redacting filter to every handler of ``logger`` (default: the root logger).

    Handler filters also see records propagated from child loggers, which logger filters
    do not. Call this after logging is configured; if the logger has no handler yet, a
    stderr handler is added so records never reach logging's unfiltered last resort.
    Calling it again reuses the installed filter and switches it to ``redactor``.
    """
    target = logger or logging.getLogger()
    if not target.handlers:
        target.addHandler(logging.StreamHandler())
    installed: RedactingLogFilter | None = None
    for handler in target.handlers:
        for existing in handler.filters:
            if isinstance(existing, RedactingLogFilter):
                installed = existing
    log_filter = installed or RedactingLogFilter(redactor)
    log_filter.redactor = redactor
    for handler in target.handlers:
        if log_filter not in handler.filters:
            handler.addFilter(log_filter)
    return log_filter
