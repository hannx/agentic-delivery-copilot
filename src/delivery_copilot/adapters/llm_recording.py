"""Record model calls and replay them offline, keyed by role and input hash (AD-14, FR-67).

Each call is one JSON file, ``<dir>/<role>/<key>.json``, so the order in which parallel
calls finish never matters. A replay miss is an error, never a silent fallback.

A record also holds the product tool calls made inside the call (name and arguments), in
the order they started: a tool's handler may have a side effect, such as a query tool
registering facts, so replay runs them again before it answers. The journal that collects
them lives in a ``ContextVar`` bound around the recorded call; the SDK runs in-process tool
handlers in tasks started inside the call, which inherit the context, and parallel calls
each bind their own. Records written before tool calls were kept have none, and stay valid.

Recording first looks for the call in its own store and in the stores it may reuse (a
committed recording, a cache of a failed attempt), so a re-recording pays only for calls
that changed; every call it answers is written to its store and to its cache, if any.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import os
import tempfile
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from claude_agent_sdk import SdkMcpTool
from pydantic import BaseModel, ValidationError

from delivery_copilot.ports.llm import LLMCallError, LLMPort, LLMRequest, ReplayMissError


@dataclass(frozen=True)
class RecordedToolCall:
    """One product tool call made inside a recorded model call.

    Attributes:
        name: The tool's name in the product toolbox.
        arguments: The JSON arguments it was called with.
        is_error: Whether it ended in an error; None in records written before outcomes were
            kept, whose replay then accepts either outcome.
    """

    name: str
    # Any: SDK tool arguments are untyped JSON.
    arguments: Any
    is_error: bool | None = None

    def as_json(self) -> dict[str, Any]:
        """Return the call as it is written in a record."""
        return {"name": self.name, "arguments": self.arguments, "is_error": self.is_error}


@dataclass(frozen=True)
class RecordedCall:
    """What a record holds for replay: the answer and the tool calls made before it."""

    # Any: a record's response is JSON validated later against the request's schema.
    response: Any
    tool_calls: tuple[RecordedToolCall, ...]


_JOURNAL: ContextVar[list[RecordedToolCall] | None] = ContextVar("tool_journal", default=None)


@contextmanager
def tool_journal() -> Iterator[list[RecordedToolCall]]:
    """Collect the journaled tool calls made until the block ends."""
    calls: list[RecordedToolCall] = []
    token = _JOURNAL.set(calls)
    try:
        yield calls
    finally:
        _JOURNAL.reset(token)


def _journaled(sdk_tool: SdkMcpTool[Any]) -> SdkMcpTool[Any]:
    handler = sdk_tool.handler

    # Any: SDK tool handlers take and return untyped JSON-like dicts.
    async def journaled(args: Any) -> dict[str, Any]:
        journal = _JOURNAL.get()
        if journal is None:
            plain: dict[str, Any] = await handler(args)
            return plain
        index = len(journal)
        journal.append(RecordedToolCall(sdk_tool.name, args, is_error=True))
        result: dict[str, Any] = await handler(args)
        journal[index] = RecordedToolCall(sdk_tool.name, args, is_error=_failed(result))
        return result

    return dataclasses.replace(sdk_tool, handler=journaled)


# Any: SDK tool results are untyped JSON-like dicts.
def _failed(result: Mapping[str, Any]) -> bool:
    return bool(result.get("is_error", False))


def journaled_tools(tools: Sequence[SdkMcpTool[Any]]) -> list[SdkMcpTool[Any]]:
    """Return copies of ``tools`` that note each call in the recorded call running them.

    Outside a recorded call they only run the tool.
    """
    return [_journaled(sdk_tool) for sdk_tool in tools]


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# Any: a record is JSON read from disk.
def _tool_calls(record: Mapping[str, Any]) -> tuple[RecordedToolCall, ...]:
    return tuple(
        RecordedToolCall(str(call["name"]), call["arguments"], _outcome(call.get("is_error")))
        for call in record.get("tool_calls", ())
    )


def _outcome(value: object) -> bool | None:
    if value is None or isinstance(value, bool):
        return value
    msg = f"a tool call's is_error is {value!r}, not true, false or absent"
    raise TypeError(msg)


class CallRecordStore:
    """One JSON file per recorded call, under a directory per role."""

    def __init__(self, directory: Path) -> None:
        """Use ``directory`` as the root of the recordings."""
        self._directory = directory

    @property
    def directory(self) -> Path:
        """The root of the recordings."""
        return self._directory

    def path(self, request: LLMRequest[Any]) -> Path:
        """Return the file that holds the record for ``request``."""
        return self._directory / request.role.value / f"{request.input_key()}.json"

    def holds(self, request: LLMRequest[Any]) -> bool:
        """Return whether a record for ``request`` exists."""
        return self.path(request).is_file()

    def save(
        self,
        request: LLMRequest[Any],
        response: BaseModel,
        tool_calls: Sequence[RecordedToolCall] = (),
    ) -> None:
        """Write the record for ``request`` atomically, replacing any earlier one."""
        record = {
            "role": request.role.value,
            "input_sha256": request.input_key(),
            "request": {
                "schema_title": request.output_schema.model_json_schema().get(
                    "title", request.output_schema.__name__
                ),
                "system_prompt_sha256": _sha256(request.system_prompt),
                "user_prompt_sha256": _sha256(request.user_prompt),
            },
            "response": response.model_dump(mode="json"),
            "tool_calls": [call.as_json() for call in tool_calls],
        }
        self._write(request, json.dumps(record, indent=2, sort_keys=True) + "\n")

    def copy_from(self, other: CallRecordStore, request: LLMRequest[Any]) -> None:
        """Write ``other``'s record for ``request`` here, unchanged."""
        self._write(request, other.path(request).read_text(encoding="utf-8"))

    def _write(self, request: LLMRequest[Any], text: str) -> None:
        path = self.path(request)
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                file.write(text)
            Path(temporary).replace(path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def load_call(self, request: LLMRequest[Any]) -> RecordedCall:
        """Return the recorded response JSON and tool calls for ``request``.

        Raises:
            ReplayMissError: Nothing was recorded for this role and input key.
            LLMCallError: The record cannot be read, is not JSON, has no response or has
                malformed tool calls.
        """
        path = self.path(request)
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
            return RecordedCall(record["response"], _tool_calls(record))
        except FileNotFoundError:
            raise ReplayMissError(request.role, request.input_key()) from None
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise LLMCallError(
                f"role {request.role.value}: unreadable call record {path}"
            ) from error

    # Any: a record's response is JSON validated later against the request's schema.
    def load(self, request: LLMRequest[Any]) -> Any:
        """Return the recorded response JSON for ``request``.

        Raises:
            ReplayMissError: Nothing was recorded for this role and input key.
            LLMCallError: The record cannot be read, is not JSON or has no response.
        """
        return self.load_call(request).response


def _toolbox(tools: Sequence[SdkMcpTool[Any]]) -> dict[str, SdkMcpTool[Any]]:
    return {sdk_tool.name: sdk_tool for sdk_tool in tools}


async def _answer[T: BaseModel](
    store: CallRecordStore, request: LLMRequest[T], toolbox: Mapping[str, SdkMcpTool[Any]]
) -> T:
    """Validate the recorded answer, run its tool calls again in order, and return it."""
    recorded = store.load_call(request)
    try:
        answer = request.output_schema.model_validate(recorded.response)
    except ValidationError as error:
        raise LLMCallError(
            f"role {request.role.value}: recorded output does not fit"
            f" {request.output_schema.__name__}"
        ) from error
    for call in recorded.tool_calls:
        sdk_tool = toolbox.get(call.name)
        if sdk_tool is None:
            raise LLMCallError(
                f"role {request.role.value}: recorded tool call {call.name} is not in the toolbox"
            )
        failed = _failed(await sdk_tool.handler(call.arguments))
        if call.is_error is not None and failed != call.is_error:
            ended = {True: "failed", False: "succeeded"}
            raise LLMCallError(
                f"role {request.role.value}: tool {call.name} {ended[failed]} on replay but"
                f" {ended[call.is_error]} when recorded"
            )
    return answer


class RecordingLLM:
    """Passes calls to another port and records each successful answer.

    Args:
        inner: The port that answers calls not recorded yet; its tools should be
            :func:`journaled_tools`, so the tool calls are recorded too.
        store: Where every answered call is recorded.
        reuse: Stores whose record of a call is reused instead of calling ``inner``.
        tools: The plain tools, run again when a reused record holds tool calls.
        cache: A second store every answered call is written to, kept after a failure.
    """

    def __init__(
        self,
        inner: LLMPort,
        store: CallRecordStore,
        *,
        reuse: Sequence[CallRecordStore] = (),
        tools: Sequence[SdkMcpTool[Any]] = (),
        cache: CallRecordStore | None = None,
    ) -> None:
        """Wrap ``inner``, writing records to ``store`` (and ``cache``)."""
        self._inner = inner
        self._store = store
        self._reuse = (store, *reuse)
        self._toolbox = _toolbox(tools)
        self._cache = cache

    @property
    def inner(self) -> LLMPort:
        """The port whose answers are recorded."""
        return self._inner

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Reuse a recorded answer if one exists; otherwise call the inner port and record."""
        for source in self._reuse:
            if source.holds(request):
                answer = await _answer(source, request, self._toolbox)
                for target in (self._store, self._cache):
                    if target is not None and target is not source:
                        target.copy_from(source, request)
                return answer
        with tool_journal() as tool_calls:
            response = await self._inner.call(request)
        for target in (self._store, self._cache):
            if target is not None:
                target.save(request, response, tool_calls)
        return response


class ReplayLLM:
    """Answers calls only from recordings; never reaches a model.

    A recorded call's tool calls are run again on ``tools`` before it answers.
    """

    def __init__(self, store: CallRecordStore, tools: Sequence[SdkMcpTool[Any]] = ()) -> None:
        """Read recordings from ``store``; run recorded tool calls on ``tools``."""
        self._store = store
        self._toolbox = _toolbox(tools)

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Return the recorded answer for ``request``, after running its tool calls again.

        Raises:
            ReplayMissError: The call was never recorded.
            LLMCallError: The recorded answer no longer fits the request's schema, or a
                recorded tool call names a tool not in the toolbox.
        """
        return await _answer(self._store, request, self._toolbox)
