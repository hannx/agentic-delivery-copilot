"""A local JSON export of a run's redacted trace, and reading one back (Story 7.5, FR-66).

:class:`JsonTraceFileSink` is a second sink of the :class:`RunTracer`, so it only ever
receives events the tracer has already redacted (FR-43, NFR-6). It keeps them in memory and
writes ``<run_id>.trace.json`` on each flush, atomically: a reader never sees half a file.
The file names the run and its Langfuse trace ID, if the run was traced to Langfuse, so the
owner can open the same trace there. Money is written as exact decimal text, never a float.
"""

from __future__ import annotations

import dataclasses
import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Final, Literal

from pydantic import BaseModel, ConfigDict, JsonValue, ValidationError

from delivery_copilot.domain.errors import TraceFileError
from delivery_copilot.domain.redaction import JsonLike
from delivery_copilot.domain.tracing import TraceEvent, TraceKind, Usage

TRACE_FILE_SUFFIX: Final = ".trace.json"
TRACE_FORMAT: Final = "delivery-copilot-trace"
TRACE_FORMAT_VERSION: Final = 1


def trace_file_path(directory: Path, run_id: str) -> Path:
    """Return where the export of run ``run_id`` is written in ``directory``."""
    return directory / f"{run_id}{TRACE_FILE_SUFFIX}"


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class _UsageModel(_Model):
    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0


class _EventModel(_Model):
    kind: TraceKind
    name: str
    role: str | None = None
    model: str | None = None
    input: JsonValue = None
    output: JsonValue = None
    metadata: dict[str, JsonValue] = {}  # pydantic copies field defaults
    usage: _UsageModel | None = None
    cost_usd: Decimal | None = None
    budget_usd: Decimal | None = None
    is_error: bool = False
    error: str | None = None

    def event(self) -> TraceEvent:
        return TraceEvent(
            kind=self.kind,
            name=self.name,
            role=self.role,
            model=self.model,
            input=_json_like(self.input),
            output=_json_like(self.output),
            metadata={key: _json_like(value) for key, value in self.metadata.items()},
            usage=None if self.usage is None else Usage(**self.usage.model_dump()),
            cost_usd=self.cost_usd,
            budget_usd=self.budget_usd,
            is_error=self.is_error,
            error=self.error,
        )


def _json_like(value: JsonValue) -> JsonLike:
    """The same JSON value, typed as a trace event holds it."""
    if isinstance(value, list):
        return [_json_like(item) for item in value]
    if isinstance(value, dict):
        return {key: _json_like(item) for key, item in value.items()}
    return value


class _FileModel(_Model):
    format: Literal["delivery-copilot-trace"]
    version: Literal[1]
    run_id: str
    langfuse_trace_id: str | None
    events: tuple[_EventModel, ...]


@dataclasses.dataclass(frozen=True)
class TraceExport:
    """A run's exported trace: its run ID, Langfuse trace ID (if any) and redacted events."""

    run_id: str
    trace_id: str | None
    events: tuple[TraceEvent, ...]


def _json_default(value: object) -> object:
    """Write a Decimal as exact text, and anything else JSON cannot hold as its text."""
    return str(value)


def _event_json(event: TraceEvent) -> dict[str, object]:
    return {
        "kind": event.kind.value,
        "name": event.name,
        "role": event.role,
        "model": event.model,
        "input": event.input,
        "output": event.output,
        "metadata": dict(event.metadata),
        "usage": None if event.usage is None else dataclasses.asdict(event.usage),
        "cost_usd": event.cost_usd,
        "budget_usd": event.budget_usd,
        "is_error": event.is_error,
        "error": event.error,
    }


class JsonTraceFileSink:
    """Keeps a run's redacted events and writes them to one JSON file on each flush."""

    def __init__(self, directory: Path, run_id: str, trace_id: str | None = None) -> None:
        """Export run ``run_id`` into ``directory``, naming its Langfuse ``trace_id`` if any."""
        self.path = trace_file_path(directory, run_id)
        self._run_id = run_id
        self._trace_id = trace_id
        self._events: list[TraceEvent] = []

    def send(self, event: TraceEvent) -> None:
        """Keep ``event`` (already redacted) for the next flush."""
        self._events.append(event)

    def flush(self) -> None:
        """Write every event kept so far, replacing the file atomically.

        Raises:
            OSError: If the folder or file cannot be written; the tracer logs it.
        """
        document = {
            "format": TRACE_FORMAT,
            "version": TRACE_FORMAT_VERSION,
            "run_id": self._run_id,
            "langfuse_trace_id": self._trace_id,
            "events": [_event_json(event) for event in self._events],
        }
        text = json.dumps(document, indent=2, ensure_ascii=False, default=_json_default)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        partial = self.path.with_name(f"{self.path.name}.partial")
        try:
            partial.write_text(text + "\n", encoding="utf-8")
            os.replace(partial, self.path)
        except OSError:
            partial.unlink(missing_ok=True)  # never leave half a file behind
            raise


def read_trace_file(path: Path) -> TraceExport:
    """Read and validate the trace export at ``path``.

    Raises:
        TraceFileError: If the file cannot be read, is not JSON or is not a trace export.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        msg = f"{path} cannot be read ({type(error).__name__})"
        raise TraceFileError(msg) from error
    try:
        data = json.loads(text)
    except json.JSONDecodeError as error:
        msg = f"{path} is not JSON (line {error.lineno})"
        raise TraceFileError(msg) from error
    try:
        parsed = _FileModel.model_validate(data)
    except ValidationError as error:
        fields = ", ".join(".".join(map(str, item["loc"])) for item in error.errors()[:3])
        msg = f"{path} is not a trace export ({fields or 'unexpected shape'})"
        raise TraceFileError(msg) from error
    return TraceExport(
        run_id=parsed.run_id,
        trace_id=parsed.langfuse_trace_id,
        events=tuple(event.event() for event in parsed.events),
    )
