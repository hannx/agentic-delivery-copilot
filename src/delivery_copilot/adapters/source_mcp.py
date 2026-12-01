"""SourcePort over the read-only MCP source server (FR-8, NFR-1, NFR-4, NFR-5, AD-3).

The adapter knows only the operations and datasets of :mod:`delivery_contracts.source`.
Every record is validated at the boundary; invalid records are quarantined and counted. A
failing operation (error reply, timeout, lost connection), a missing dataset or a list dataset
that is not a list becomes a :class:`~delivery_copilot.domain.runs.SourceGap` with a fixed
reason; source text never reaches a gap, an exception message or a log line. Every free-text
field of Transcripts and Work Items is marked as untrusted data before the week is returned
(FR-46), so it reaches any prompt delimited.

The stdio source runs ``<this interpreter> -m <module> <args>`` with the MCP SDK's default
inherited environment, which holds no secrets.
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager
from typing import Any, Final, NoReturn, Protocol

import anyio
from mcp import Client, MCPError, StdioServerParameters
from mcp_types import REQUEST_TIMEOUT, CallToolResult

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult, validate_records
from delivery_contracts.program import Program
from delivery_contracts.source import (
    DATASET_MODELS,
    OBJECT_DATASETS,
    OPERATION_DATASETS,
    PROGRAMS_DATASET,
    WEEK_OPERATIONS,
    SourceOperation,
)
from delivery_copilot.domain.errors import SourceUnavailableError
from delivery_copilot.domain.runs import GapReason, SourceGap, WeekSnapshot
from delivery_copilot.domain.untrusted_text import mark_week_text

logger = logging.getLogger(__name__)

SESSION_BUDGET_CALLS: Final = len(WEEK_OPERATIONS) + 1
"""A whole session may take this many call timeouts (all week operations plus start-up)."""

TRANSPORT_ERRORS: Final = (
    MCPError,
    TimeoutError,
    OSError,
    anyio.BrokenResourceError,
    anyio.ClosedResourceError,
    anyio.EndOfStream,
    ExceptionGroup,
)
"""Failures of the call or the session, which become data gaps; anything else propagates."""


class ToolClient(Protocol):
    """The part of an MCP client the adapter uses; ``mcp.Client`` in production."""

    # Any: tool arguments are JSON values.
    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        read_timeout_seconds: float | None = None,
    ) -> CallToolResult:
        """Call one tool and return its result."""
        ...


ClientFactory = Callable[[], AbstractAsyncContextManager[ToolClient]]
"""Opens one connected client session."""


class _OperationFailedError(Exception):
    """One operation failed; carries the fixed reason only."""

    def __init__(self, reason: GapReason) -> None:
        super().__init__(reason.value)
        self.reason = reason


def _failure_reason(error: BaseException) -> GapReason:
    """Map a call or connection failure to a fixed gap reason."""
    if isinstance(error, TimeoutError) or (
        isinstance(error, MCPError) and error.code == REQUEST_TIMEOUT
    ):
        return GapReason.TIMEOUT
    if isinstance(error, BaseExceptionGroup):
        reasons = {_failure_reason(inner) for inner in error.exceptions}
        return GapReason.TIMEOUT if reasons == {GapReason.TIMEOUT} else GapReason.CONNECTION
    return GapReason.CONNECTION


# Any: a reply holds parsed JSON keyed by dataset name.
def _reply(result: CallToolResult) -> dict[str, Any]:
    reply = result.structured_content
    if result.is_error or not isinstance(reply, dict):
        raise _OperationFailedError(GapReason.ERROR_REPLY)
    return reply


class McpSource:
    """Reads one Program week through an MCP client session."""

    def __init__(
        self,
        client_factory: ClientFactory,
        *,
        timeout_seconds: float,
        name: str = "MCP",
        disabled_operations: Iterable[SourceOperation] = (),
    ) -> None:
        """Read through sessions from ``client_factory``.

        Args:
            client_factory: Opens a connected client session.
            timeout_seconds: Longest wait for one operation.
            name: How messages name the source.
            disabled_operations: Week operations never called; each becomes a data gap.
        """
        self.client_factory = client_factory
        self.timeout_seconds = timeout_seconds
        self.name = name
        self.disabled_operations = frozenset(disabled_operations)

    @classmethod
    def stdio(
        cls,
        module: str,
        args: Sequence[str] = (),
        *,
        timeout_seconds: float,
        disabled_operations: Iterable[SourceOperation] = (),
    ) -> McpSource:
        """Return a source that runs ``python -m <module> <args>`` and talks over stdio."""
        server = StdioServerParameters(command=sys.executable, args=["-m", module, *args])

        def connect() -> AbstractAsyncContextManager[ToolClient]:
            return Client(server)

        return cls(
            connect,
            timeout_seconds=timeout_seconds,
            name=module,
            disabled_operations=disabled_operations,
        )

    async def _call(
        self, client: ToolClient, operation: SourceOperation, arguments: dict[str, object]
    ) -> dict[str, Any]:  # Any: parsed JSON
        try:
            result = await client.call_tool(
                operation.value, arguments, read_timeout_seconds=self.timeout_seconds
            )
        except TRANSPORT_ERRORS as error:
            raise _OperationFailedError(_failure_reason(error)) from error
        return _reply(result)

    async def list_programs(self) -> tuple[Program, ...]:
        """Return the Programs the source serves; invalid Program records are quarantined.

        Raises:
            SourceUnavailableError: If the source cannot be reached or gives no list.
        """
        try:
            with anyio.fail_after(self.timeout_seconds * 2):
                async with self.client_factory() as client:
                    reply = await self._call(client, SourceOperation.LIST_PROGRAMS, {})
        except _OperationFailedError as error:
            self._raise_unavailable(error.reason.value)
        except Exception as error:  # any start-up failure means no run (only its type is shown)
            self._raise_unavailable(type(error).__name__)
        records = reply.get(PROGRAMS_DATASET)
        if not isinstance(records, list):
            self._raise_unavailable(GapReason.NOT_A_LIST.value)
        result = validate_records(Program, records, source=PROGRAMS_DATASET)
        return result.valid

    def _raise_unavailable(self, why: str) -> NoReturn:
        msg = f"source {self.name} unavailable: {why}"
        raise SourceUnavailableError(msg)

    async def load_week(self, program_id: str, week: int) -> WeekSnapshot:
        """Return one validated Program week, with data gaps for whatever failed or is off.

        Gaps come in interface order of their operations. Transcript and Work Item free text
        is marked as untrusted data (:func:`mark_week_text`).
        """
        datasets: dict[str, ValidationResult[ContractModel]] = {}
        gaps = [
            _gap(op, OPERATION_DATASETS[op], GapReason.DISABLED)
            for op in WEEK_OPERATIONS
            if op in self.disabled_operations
        ]
        pending = [op for op in WEEK_OPERATIONS if op not in self.disabled_operations]
        arguments: dict[str, object] = {"program_id": program_id, "week": week}
        try:
            with anyio.fail_after(self.timeout_seconds * SESSION_BUDGET_CALLS):
                async with self.client_factory() as client:
                    while pending:
                        operation = pending[0]
                        try:
                            reply = await self._call(client, operation, arguments)
                        except _OperationFailedError as error:
                            gaps.append(
                                _gap(operation, OPERATION_DATASETS[operation], error.reason)
                            )
                        else:
                            reply_gaps, loaded = _validate_reply(operation, reply)
                            gaps.extend(reply_gaps)
                            datasets.update(loaded)
                        pending.pop(0)
        except TRANSPORT_ERRORS as error:  # a lost session degrades to gaps (NFR-4)
            reason = _failure_reason(error)
            logger.warning(
                "Source %s session failed (%s)",
                self.name,
                type(error).__name__,
                extra={"source": self.name, "error_type": type(error).__name__},
            )
            gaps.extend(_gap(op, OPERATION_DATASETS[op], reason) for op in pending)
        gaps.sort(key=lambda gap: WEEK_OPERATIONS.index(gap.operation))
        snapshot = WeekSnapshot(
            program_id=program_id, week=week, datasets=datasets, gaps=tuple(gaps)
        )
        return mark_week_text(snapshot)


def _gap(operation: SourceOperation, datasets: Sequence[str], reason: GapReason) -> SourceGap:
    logger.warning(
        "Data gap in %s (%s): %s",
        operation.value,
        ", ".join(datasets),
        reason.value,
        extra={"operation": operation.value, "datasets": tuple(datasets), "reason": reason.value},
    )
    return SourceGap(operation=operation, datasets=tuple(datasets), reason=reason)


def _validate_reply(
    operation: SourceOperation,
    reply: Mapping[str, Any],  # Any: parsed JSON
) -> tuple[list[SourceGap], dict[str, ValidationResult[ContractModel]]]:
    """Validate each dataset of one reply; return its gaps and the datasets it loaded."""
    gaps: list[SourceGap] = []
    datasets: dict[str, ValidationResult[ContractModel]] = {}
    for name in OPERATION_DATASETS[operation]:
        if name not in reply:
            gaps.append(_gap(operation, (name,), GapReason.MISSING_DATASET))
            continue
        records = reply[name]
        if name in OBJECT_DATASETS:
            records = [records]
        elif not isinstance(records, list):
            gaps.append(_gap(operation, (name,), GapReason.NOT_A_LIST))
            continue
        datasets[name] = validate_records(DATASET_MODELS[name], records, source=name)
    return gaps, datasets
