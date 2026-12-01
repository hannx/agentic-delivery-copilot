"""Run Report section: what the verification gate did with each analyst's Claims (Story 3.9).

For each analyst step of the run: how many Claims code checked (each Statement and each
suspected-injection reason of its gated output), how many revision rounds were made, and
every Claim still unverified with its location, its text and the reason (the failed checks'
code-written details, and why it was not revised further). A step that did not complete is
named with its status: its Claims were not checked. The section says that Citation support
is not yet checked by a model (Story 3.10). A code-only run shows one line.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_contracts.analyst_output import AnalystOutput
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus
from delivery_copilot.domain.claims import analyst_claims
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec

KEY: Final = "verification_gate"
ORDER: Final = 125
NO_ANALYST_TEXT: Final = "No analyst ran in this run, so no Claim was checked."
SUPPORT_TEXT: Final = (
    "Code checked every Claim: its Citations exist, Speaker IDs and quotes match the cited"
    " utterances and Work Items, it holds no number of its own and only known facts, and it"
    " names and evaluates no person. Whether the Citations support the Claim is not yet"
    " checked by a model."
)
ALL_VERIFIED_TEXT: Final = "Every Claim passed."
NOT_CHECKED_PREFIX: Final = "Not checked: "


@dataclass(frozen=True)
class UnverifiedRow:
    """One Claim still unverified: where it is, what it says and why."""

    location: str
    text: str
    reason: str


@dataclass(frozen=True)
class AnalystGateRow:
    """What the gate did with one analyst's Claims."""

    label: str
    claims_checked: int | None
    revisions: int
    unverified: tuple[UnverifiedRow, ...]
    note: str | None = None


def _label(part: AgentPartResult) -> str:
    return f"{part.role.value.replace('_', ' ').title()} ({part.part})"


def _row(part: AgentPartResult) -> AnalystGateRow:
    if part.status is not AgentPartStatus.COMPLETED or not isinstance(part.output, AnalystOutput):
        return AnalystGateRow(
            label=_label(part),
            claims_checked=None,
            revisions=part.revisions,
            unverified=(),
            note=f"{NOT_CHECKED_PREFIX}{part.status_text}.",
        )
    return AnalystGateRow(
        label=_label(part),
        claims_checked=len(analyst_claims(part.output)),
        revisions=part.revisions,
        unverified=tuple(
            UnverifiedRow(location=u.claim.location, text=u.claim.text, reason=u.reason)
            for u in part.unverified_claims
        ),
    )


def _build(inputs: ReportInputs) -> SectionData:
    parts = () if inputs.agents is None else inputs.agents.parts
    return {
        "rows": tuple(_row(part) for part in parts),
        "empty_text": NO_ANALYST_TEXT,
        "support_text": SUPPORT_TEXT,
        "all_verified_text": ALL_VERIFIED_TEXT,
    }


SECTION: Final = SectionSpec(
    key=KEY, title="Verification gate", order=ORDER, datasets=(), build=_build
)
"""The Verification gate section, discovered by its module name."""
