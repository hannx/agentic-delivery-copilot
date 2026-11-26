"""Boundary validator: split a raw batch into valid models and quarantined records (AD-8)."""

from __future__ import annotations

import logging
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Annotated

from pydantic import Field, TypeAdapter, ValidationError
from pydantic_core import ErrorDetails

from delivery_contracts.base import ContractModel, Text

logger = logging.getLogger(__name__)

NOT_AN_OBJECT = "<record>: not an object - expected a mapping of field names to values"
"""Reason given for a raw record that is not a mapping."""

UNKNOWN_FIELD = "<unknown field>"
"""Path segment shown in place of an unexpected key, whose name is source content."""

_MASKED_KEY_ERRORS = frozenset({"extra_forbidden", "invalid_key"})
"""Error types whose last path segment is a raw key from the source."""

_SOURCE_NAME: TypeAdapter[str] = TypeAdapter(Text)


class QuarantinedRecord(ContractModel):
    """A raw record that failed validation, with where it came from and why it failed.

    Reasons hold field paths and messages only, never the record's values (FR-43). The raw
    record is kept for later inspection but left out of ``repr`` and dumps, and never logged.
    """

    index: Annotated[int, Field(ge=0)]
    source: Text
    reasons: Annotated[tuple[Text, ...], Field(min_length=1)]
    record: object = Field(repr=False, exclude=True)


@dataclass(frozen=True)
class ValidationResult[M: ContractModel]:
    """Outcome of validating a batch: every input record is either valid or quarantined."""

    valid: tuple[M, ...]
    quarantined: tuple[QuarantinedRecord, ...]

    @property
    def valid_count(self) -> int:
        """Number of records that became models."""
        return len(self.valid)

    @property
    def quarantined_count(self) -> int:
        """Number of records that were quarantined."""
        return len(self.quarantined)

    @property
    def total_count(self) -> int:
        """Number of records in the batch."""
        return self.valid_count + self.quarantined_count


def _reason(error: ErrorDetails) -> str:
    """Describe one Pydantic error by field path, type and message, without the input value."""
    loc = error["loc"]
    if error["type"] in _MASKED_KEY_ERRORS and loc:
        loc = (*loc[:-1], UNKNOWN_FIELD)
    path = ".".join(str(part) for part in loc) or "<record>"
    return f"{path}: {error['type']} - {error['msg']}"


def validate_records[M: ContractModel](
    model: type[M], raw: Iterable[object], *, source: str
) -> ValidationResult[M]:
    """Validate raw records into ``model``, quarantining the invalid ones.

    Args:
        model: The contract model each record should parse into.
        raw: Parsed records (for example from JSON), in source order.
        source: Name of the source the batch came from, kept on each quarantined record.

    Returns:
        The valid models and the quarantined records, which together account for every
        input record. One warning is logged per quarantined record.

    Raises:
        ValueError: If ``source`` is empty or blank; raised before any record is read.
    """
    try:
        _SOURCE_NAME.validate_python(source)
    except ValidationError as error:
        msg = "source must be a non-empty name"
        raise ValueError(msg) from error
    valid: list[M] = []
    quarantined: list[QuarantinedRecord] = []
    for index, record in enumerate(raw):
        if isinstance(record, Mapping):
            try:
                valid.append(model.model_validate(dict(record)))
                continue
            except ValidationError as error:
                reasons = tuple(_reason(detail) for detail in error.errors(include_input=False))
        else:
            reasons = (NOT_AN_OBJECT,)
        quarantined.append(
            QuarantinedRecord(index=index, source=source, reasons=reasons, record=record)
        )
        logger.warning(
            "Quarantined record %d from %s: %s",
            index,
            source,
            "; ".join(reasons),
            extra={"source": source, "record_index": index, "reasons": reasons},
        )
    result = ValidationResult(valid=tuple(valid), quarantined=tuple(quarantined))
    logger.log(
        logging.WARNING if quarantined else logging.INFO,
        "Validated %d records from %s: %d valid, %d quarantined",
        result.total_count,
        source,
        result.valid_count,
        result.quarantined_count,
        extra={
            "source": source,
            "total_count": result.total_count,
            "valid_count": result.valid_count,
            "quarantined_count": result.quarantined_count,
        },
    )
    return result
