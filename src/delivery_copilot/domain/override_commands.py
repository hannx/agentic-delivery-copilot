"""Override commands: every ``copilot override`` is validated into one typed command (AD-13).

There is one command per Override kind, each naming the run and the target's stable ID
(Workstream or Milestone ID, Risk ID, Signal ID or CR Candidate ID) and carrying the DM's
reason. A missing or blank reason is refused with :class:`MissingReasonError` before
anything else is checked, so nothing can be recorded without one (FR-25). The commands are
a discriminated union on ``kind``, so a later channel (Slack) builds the same command.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import Annotated, Final, Literal

from pydantic import Field, TypeAdapter, ValidationError

from delivery_contracts.answer_key import RagStatus
from delivery_contracts.base import ContractModel, SourceId, Text
from delivery_contracts.program_config import SimpleName
from delivery_copilot.domain.errors import InvalidOverrideError, MissingReasonError

MISSING_REASON_TEXT: Final = (
    "an Override needs a reason: give --reason or type one when asked; nothing was recorded"
)
RATING_MIN: Final = 1
RATING_MAX: Final = 5

Rating = Annotated[int, Field(strict=True, ge=RATING_MIN, le=RATING_MAX)]
"""A likelihood or impact the DM gives: a whole number from 1 to 5."""


class OverrideKind(StrEnum):
    """What an Override changes: the four kinds the DM can override (FR-25)."""

    RAG_STATUS = "rag_status"
    RISK_SCORE = "risk_score"
    SIGNAL = "signal"
    CR_CANDIDATE = "cr_candidate"


class CRDecision(StrEnum):
    """The DM's decision on a CR Candidate."""

    ACCEPTED = "accepted"
    REJECTED = "rejected"


class _OverrideCommand(ContractModel):
    """What every Override command names: the run, the target and the DM's reason."""

    run_id: SimpleName
    target_id: SourceId
    reason: Text

    @property
    def override_kind(self) -> OverrideKind:
        """The kind of Override this command records."""
        return OverrideKind(getattr(self, "kind"))  # noqa: B009  # every subclass has `kind`


class RagStatusOverride(_OverrideCommand):
    """Set a Workstream's or Milestone's RAG Status."""

    kind: Literal["rag_status"]
    status: RagStatus


class RiskScoreOverride(_OverrideCommand):
    """Set a Risk's likelihood and impact; code computes the Risk Score from them."""

    kind: Literal["risk_score"]
    likelihood: Rating
    impact: Rating


class FalsePositiveOverride(_OverrideCommand):
    """Dismiss a Signal as a false positive."""

    kind: Literal["signal"]


class CRCandidateOverride(_OverrideCommand):
    """Accept or reject a CR Candidate."""

    kind: Literal["cr_candidate"]
    decision: CRDecision


OverrideCommand = Annotated[
    RagStatusOverride | RiskScoreOverride | FalsePositiveOverride | CRCandidateOverride,
    Field(discriminator="kind"),
]
"""One typed Override command, told apart by its ``kind``."""

_COMMAND: Final[TypeAdapter[OverrideCommand]] = TypeAdapter(OverrideCommand)


def require_reason(reason: object) -> str:
    """Return ``reason`` unchanged if it holds text.

    Raises:
        MissingReasonError: If it is missing, not text or blank.
    """
    if not isinstance(reason, str) or not reason.strip():
        raise MissingReasonError(MISSING_REASON_TEXT)
    return reason


def _field(location: tuple[int | str, ...]) -> str:
    """The failing field's name, without the kind pydantic puts first for a union."""
    kinds = {kind.value for kind in OverrideKind}
    parts = location[1:] if location and location[0] in kinds else location
    return ".".join(str(part) for part in parts) or "command"


def _problems(error: ValidationError) -> str:
    """Each failing field and why, never the value given (it may be anything)."""
    return "; ".join(
        f"{_field(issue['loc'])}: {issue['msg']}"
        for issue in error.errors(include_url=False, include_input=False)
    )


def parse_override_command(raw: Mapping[str, object]) -> OverrideCommand:
    """Validate ``raw`` into one typed Override command.

    Raises:
        MissingReasonError: If the reason is missing or blank (checked first).
        InvalidOverrideError: If any other field is missing or invalid; the message names it.
    """
    require_reason(raw.get("reason"))
    try:
        return _COMMAND.validate_python(dict(raw))
    except ValidationError as error:
        msg = f"invalid Override: {_problems(error)}"
        raise InvalidOverrideError(msg) from error
