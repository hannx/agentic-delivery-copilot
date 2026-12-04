"""The DM justifies a number of the SteerCo Pack that differs from its source (FR-27, G-4).

``copilot justify-number`` is validated into one typed :class:`JustifyNumberCommand`. It must
name a current mismatch (:func:`find_mismatch`); a :class:`NumberJustification` then keeps the
source value, the pack value, the DM's reason, role and time, like an Override. It holds for
that location, pack value and source value only: an edited number blocks again. A number
that is an internal figure, in whatever unit it is written, can only be removed.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Final, Literal

from pydantic import AwareDatetime, ValidationError

from delivery_contracts.base import ContractModel, Text
from delivery_contracts.facts import FactAudience, FactRegistry
from delivery_contracts.pack_editor import Location
from delivery_contracts.program_config import SimpleName
from delivery_copilot.domain.errors import InvalidJustificationError, UnjustifiableNumberError
from delivery_copilot.domain.numeric_tokens import (
    NumericToken,
    equal_to_rounding,
    numeric_tokens,
    shown_value,
)
from delivery_copilot.domain.override_commands import require_reason
from delivery_copilot.domain.pack_checks import pack_text_blocks
from delivery_copilot.domain.pack_numbers import NumberMismatch, number_mismatches
from delivery_copilot.domain.pack_slides import PackSlides
from delivery_copilot.domain.pack_versions import PackVersion

TELLING_DIGITS: Final = 4
"""A number written with this many digits is the internal figure it equals, whatever its unit."""


class JustifyNumberCommand(ContractModel):
    """The DM's justification of one number of a run's pack.

    Attributes:
        run_id: The run.
        location: Where the number is, as ``copilot finalise`` lists it.
        value: The number as the pack writes it.
        reason: Why it differs from its source.
    """

    run_id: SimpleName
    location: Location
    value: Text
    reason: Text


class NumberJustification(ContractModel):
    """A justified number, as recorded (append-only): both values, the DM's reason and time."""

    program_id: SimpleName
    run_id: SimpleName
    location: Text
    pack_value: Text
    source_value: Text | None
    """The nearest source value; None when no client-safe fact is of its kind."""
    reason: Text
    role: Literal["Delivery Manager"] = "Delivery Manager"
    recorded_at: AwareDatetime

    @property
    def key(self) -> tuple[str, str, str | None]:
        """What it justifies: the location, the pack value and the source value."""
        return (self.location, self.pack_value, self.source_value)


def parse_justify_number_command(raw: Mapping[str, object]) -> JustifyNumberCommand:
    """Validate ``raw`` into one typed command.

    Raises:
        MissingReasonError: If the reason is missing or blank (checked first).
        InvalidJustificationError: If any other field is invalid; the message names it.
    """
    require_reason(raw.get("reason"))
    try:
        return JustifyNumberCommand.model_validate(dict(raw))
    except ValidationError as error:
        fields = ", ".join(
            ".".join(str(part) for part in issue["loc"])
            for issue in error.errors(include_url=False, include_input=False)
        )
        msg = f"invalid justification: {fields}; nothing was recorded"
        raise InvalidJustificationError(msg) from error


def version_mismatches(
    version: PackVersion, registry: FactRegistry, slides: PackSlides | None = None
) -> tuple[NumberMismatch, ...]:
    """Return each number of the pack and its notes that differs from its source, once.

    Text no slide shows is skipped, given the version's slides. The cover message types no
    number at all: its own check refuses any.
    """
    blocks = pack_text_blocks(version.pack, version.slide_notes)
    shown = (block for block in blocks if slides is None or slides.shows(block.location))
    return tuple(dict.fromkeys(number_mismatches(shown, registry)))


def _is_internal(token: NumericToken, registry: FactRegistry) -> bool:
    units = int(token.value / token.quantum)
    for fact in registry:
        if fact.audience is not FactAudience.INTERNAL:
            continue
        if equal_to_rounding(token, fact):
            return True
        rounded = (shown_value(fact) / token.quantum).quantize(Decimal(1), ROUND_HALF_UP)
        if len(str(units)) >= TELLING_DIGITS and rounded == units:
            return True
    return False


def _normal(value: str) -> str:
    return " ".join(value.split())


def find_mismatch(
    command: JustifyNumberCommand, mismatches: Iterable[NumberMismatch], registry: FactRegistry
) -> NumberMismatch:
    """Return the current mismatch ``command`` justifies.

    Raises:
        UnjustifiableNumberError: If the number is an internal figure, or is not a current
            mismatch at that location; the message lists the current ones.
    """
    if any(_is_internal(token, registry) for token in numeric_tokens(command.value)):
        msg = (
            f"{command.value} at {command.location} is an internal figure: it can only be removed "
            "from the pack, never justified; nothing was recorded"
        )
        raise UnjustifiableNumberError(msg)
    current = tuple(mismatches)
    for mismatch in current:
        same_value = _normal(mismatch.pack_value) == _normal(command.value)
        if mismatch.location == command.location and same_value:
            return mismatch
    listed = "; ".join(f"{m.pack_value} at {m.location}" for m in current) or "none"
    msg = (
        f"{command.value} at {command.location} is not a number that differs from its source; "
        f"current ones: {listed}; nothing was recorded"
    )
    raise UnjustifiableNumberError(msg)


def make_justification(
    command: JustifyNumberCommand, mismatch: NumberMismatch, program_id: str, recorded_at: datetime
) -> NumberJustification:
    """Return the justification ``command`` records on ``mismatch``."""
    return NumberJustification(
        program_id=program_id,
        run_id=command.run_id,
        location=mismatch.location,
        pack_value=mismatch.pack_value,
        source_value=mismatch.source_value,
        reason=command.reason,
        recorded_at=recorded_at,
    )


def unjustified(
    mismatches: Iterable[NumberMismatch], justifications: Iterable[NumberJustification]
) -> tuple[NumberMismatch, ...]:
    """Return the mismatches no justification covers: same location, pack and source value."""
    justified = {justification.key for justification in justifications}
    return tuple(
        m for m in mismatches if (m.location, m.pack_value, m.source_value) not in justified
    )
