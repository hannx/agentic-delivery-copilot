"""What happened to each agent step of a run, and the run's spend cap line (FR-44, FR-47).

The agent step runner fills an :class:`AgentRunSummary`; the Run Report shows its
incomplete parts and budget line, and the run record keeps its budget. Cost and tokens are
the trace data's sums (FR-54); they are rounded only here, for display.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.support_verifier import SupportAgreement
from delivery_copilot.domain.claims import UnverifiedClaim
from delivery_copilot.domain.tracing import RunCost

if TYPE_CHECKING:
    from delivery_copilot.domain.claim_support import JudgedClaim

USD_QUANTUM: Final = Decimal("0.0001")
"""Spend cap and cost are shown in US dollars to four decimal places."""


class AgentPartStatus(StrEnum):
    """How one agent step of a run ended."""

    COMPLETED = "completed"
    NOT_RUN = "not_run"
    STOPPED_AT_CAP = "stopped_at_cap"
    TURN_LIMIT = "turn_limit"
    TIMED_OUT = "timed_out"
    FAILED = "failed"


STATUS_TEXTS: Final[Mapping[AgentPartStatus, str]] = {
    AgentPartStatus.COMPLETED: "Completed",
    AgentPartStatus.NOT_RUN: "Not run: the run's spend cap was reached",
    AgentPartStatus.STOPPED_AT_CAP: "Stopped: the call reached its share of the run's spend cap",
    AgentPartStatus.TURN_LIMIT: "Stopped: the call reached its turn limit",
    AgentPartStatus.TIMED_OUT: "Stopped: the call timed out",
    AgentPartStatus.FAILED: "Failed: the agent call did not complete",
}
"""What the Run Report says of each status; fixed, dry texts."""


@dataclass(frozen=True)
class AgentPartResult:
    """One agent step's outcome.

    Attributes:
        part: The part of the run the step does, e.g. ``risk``.
        role: The agent role that made the call.
        status: How the step ended.
        output: The validated structured output, when the step completed.
        unverified_claims: The Claims of its output that still failed a check after the
            verification gate's revise loop (each failure also an Error Log entry), and those
            a check could not be made for (no failed check, a reason); they are kept in the
            output and shown as unverified.
        revisions: How many revision rounds the verification gate ran for the step.
        judged_claims: Every verdict of the support verifier on the step's Claims, those on
            texts that were revised afterwards included.
        detail: Why a failed call failed, in the model runtime's words, redacted by the
            adapter; None when it gave no reason.
    """

    part: str
    role: AgentRole
    status: AgentPartStatus
    output: BaseModel | None = field(default=None, compare=False)
    unverified_claims: tuple[UnverifiedClaim, ...] = ()
    revisions: int = 0
    judged_claims: tuple[JudgedClaim, ...] = ()
    detail: str | None = None

    @property
    def status_text(self) -> str:
        """The Run Report's text for this step's status."""
        return STATUS_TEXTS[self.status]


@dataclass(frozen=True)
class SupportStatus:
    """The support verifier's standing in a run it took part in.

    Attributes:
        agreement: Its measured agreement with the author; None while it is provisional.
    """

    agreement: SupportAgreement | None


@dataclass(frozen=True)
class AgentRunSummary:
    """Every agent step of a run, its spend cap and the cost summed from the traces.

    Attributes:
        max_budget_usd: The run's spend cap.
        cost: What its calls cost.
        parts: The steps, in run order.
        support: The support verifier's standing; None when the run had none.
    """

    max_budget_usd: Decimal
    cost: RunCost
    parts: tuple[AgentPartResult, ...]
    support: SupportStatus | None = None

    @property
    def incomplete_parts(self) -> tuple[AgentPartResult, ...]:
        """The steps that did not complete, in run order."""
        return tuple(part for part in self.parts if part.status is not AgentPartStatus.COMPLETED)


def _usd(amount: Decimal) -> Decimal:
    return amount.quantize(USD_QUANTUM, rounding=ROUND_HALF_UP)


def format_budget_line(summary: AgentRunSummary) -> str:
    """Return the spend cap line: cap, cost, calls and tokens (half up, 4 places)."""
    cost = summary.cost
    usage = cost.usage
    calls = "agent call" if cost.calls == 1 else "agent calls"
    if cost.calls_without_cost:
        spent = (
            f"cost not complete: {cost.calls_without_cost} of {cost.calls} {calls} reported no cost"
        )
    else:
        spent = f"spent USD {_usd(cost.cost_usd)} in {cost.calls} {calls}"
    tokens = (
        f"tokens: {usage.input_tokens} input, {usage.output_tokens} output,"
        f" {usage.total_tokens} total"
    )
    return f"Spend cap USD {_usd(summary.max_budget_usd)}; {spent}; {tokens}"
