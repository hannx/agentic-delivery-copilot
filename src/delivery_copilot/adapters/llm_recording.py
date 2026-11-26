"""Record model calls and replay them offline, keyed by role and input hash (AD-14, FR-67).

Each call is one JSON file, ``<dir>/<role>/<key>.json``, so the order in which parallel
calls finish never matters. A replay miss is an error, never a silent fallback.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from delivery_copilot.ports.llm import LLMCallError, LLMPort, LLMRequest, ReplayMissError


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class CallRecordStore:
    """One JSON file per recorded call, under a directory per role."""

    def __init__(self, directory: Path) -> None:
        """Use ``directory`` as the root of the recordings."""
        self._directory = directory

    def path(self, request: LLMRequest[Any]) -> Path:
        """Return the file that holds the record for ``request``."""
        return self._directory / request.role.value / f"{request.input_key()}.json"

    def save(self, request: LLMRequest[Any], response: BaseModel) -> None:
        """Write the record for ``request`` atomically, replacing any earlier one."""
        path = self.path(request)
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "role": request.role.value,
            "key": request.input_key(),
            "request": {
                "schema_title": request.output_schema.model_json_schema().get(
                    "title", request.output_schema.__name__
                ),
                "system_prompt_sha256": _sha256(request.system_prompt),
                "user_prompt_sha256": _sha256(request.user_prompt),
            },
            "response": response.model_dump(mode="json"),
        }
        handle, temporary = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump(record, file, indent=2, sort_keys=True)
                file.write("\n")
            Path(temporary).replace(path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    # Any: a record's response is JSON validated later against the request's schema.
    def load(self, request: LLMRequest[Any]) -> Any:
        """Return the recorded response JSON for ``request``.

        Raises:
            ReplayMissError: Nothing was recorded for this role and input key.
            LLMCallError: The record cannot be read, is not JSON or has no response.
        """
        path = self.path(request)
        try:
            return json.loads(path.read_text(encoding="utf-8"))["response"]
        except FileNotFoundError:
            raise ReplayMissError(request.role, request.input_key()) from None
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise LLMCallError(
                f"role {request.role.value}: unreadable call record {path}"
            ) from error


class RecordingLLM:
    """Passes calls to another port and records each successful answer."""

    def __init__(self, inner: LLMPort, store: CallRecordStore) -> None:
        """Wrap ``inner``, writing records to ``store``."""
        self._inner = inner
        self._store = store

    @property
    def inner(self) -> LLMPort:
        """The port whose answers are recorded."""
        return self._inner

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Call the inner port, record the answer and return it."""
        response = await self._inner.call(request)
        self._store.save(request, response)
        return response


class ReplayLLM:
    """Answers calls only from recordings; never reaches a model."""

    def __init__(self, store: CallRecordStore) -> None:
        """Read recordings from ``store``."""
        self._store = store

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Return the recorded answer for ``request``.

        Raises:
            ReplayMissError: The call was never recorded.
            LLMCallError: The recorded answer no longer fits the request's schema.
        """
        response = self._store.load(request)
        try:
            return request.output_schema.model_validate(response)
        except ValidationError as error:
            raise LLMCallError(
                f"role {request.role.value}: recorded output does not fit"
                f" {request.output_schema.__name__}"
            ) from error
