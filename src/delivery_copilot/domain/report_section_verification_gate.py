"""Run Report section: what the verification gate did with each analyst's Claims (Story 3.9).

For each analyst step of the run: how many Claims code checked (each Statement and each
suspected-injection reason of its gated output), how many revision rounds were made, and
every Claim still unverified with its location, its text and the reason (the failed checks'
code-written details, and why it was not revised further). A step that did not complete is
named with its status: its Claims were not checked. With the support verifier (Story 3.10) it
also shows how many Claims the model judged, found not supported and could not check, and how
far its verdicts are known to agree with the author's. A code-only run shows one line.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_contracts.analyst_output import AnalystOutput
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, SupportStatus
from delivery_copilot.domain.claim_support import CAUGHT_CAVEAT, CITATION_SUPPORT
from delivery_copilot.domain.claims import analyst_claims
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec

KEY: Final = "verification_gate"
ORDER: Final = 125
NO_ANALYST_TEXT: Final = "No analyst ran in this run, so no Claim was checked."
CODE_TEXT: Final = (
    "Code checked every Claim: its Citations exist, Speaker IDs and quotes match the cited"
    " utterances and Work Items, it holds no number of its own and only known facts, and it"
    " names and evaluates no person."
)
NO_MODEL_TEXT: Final = "No model checked whether the cited text supports each Claim."
MODEL_TEXT: Final = (
    "A model then judged whether the cited text supports each Claim that code cannot settle:"
    " one in the analyst's own words, without figures, that cites a record."
)
PROVISIONAL_TEXT: Final = (
    "Its verdicts are provisional: how far it agrees with the author is not measured yet for"
    " this version of it."
)
NONE_UNSUPPORTED: Final = (
    "the author found no labelled Claim unsupported, so this does not show whether it would"
    " catch one"
)
PACK_TEXT: Final = "The text of the SteerCo Pack is checked by code only."
ALL_VERIFIED_TEXT: Final = "Every Claim passed."
NOT_CHECKED_PREFIX: Final = "Not checked: "


@dataclass(frozen=True)
class UnverifiedRow:
    """One Claim still unverified: where it is, what it says and why."""

    location: str
    text: str
    reason: str


@dataclass(frozen=True)
class SupportCounts:
    """What the support verifier did with one analyst's Claims.

    Attributes:
        judged: Claims it gave a verdict on.
        not_supported: Of those, the Claims it found not supported at least once.
        still_not_supported: Of those, the Claims that still are after the revisions.
        not_checked: Claims left without a check, with the reason in the list.
    """

    judged: int
    not_supported: int
    still_not_supported: int
    not_checked: int


@dataclass(frozen=True)
class AnalystGateRow:
    """What the gate did with one analyst's Claims."""

    label: str
    claims_checked: int | None
    revisions: int
    unverified: tuple[UnverifiedRow, ...]
    note: str | None = None
    support: SupportCounts | None = None


def _label(part: AgentPartResult) -> str:
    return f"{part.role.value.replace('_', ' ').title()} ({part.part})"


def _support_counts(part: AgentPartResult) -> SupportCounts:
    rejected = {judged.location for judged in part.judged_claims if not judged.finding.supports}
    return SupportCounts(
        judged=len({judged.location for judged in part.judged_claims}),
        not_supported=len(rejected),
        still_not_supported=sum(
            any(result.check == CITATION_SUPPORT for result in unverified.failed)
            for unverified in part.unverified_claims
        ),
        not_checked=sum(not unverified.failed for unverified in part.unverified_claims),
    )


def _support_text(support: SupportStatus | None) -> str:
    if support is None:
        return NO_MODEL_TEXT
    found = support.agreement
    if found is None:
        return f"{MODEL_TEXT} {PROVISIONAL_TEXT}"
    caught = (
        f"it caught {found.caught} of the {found.unsupported} the author found not supported"
        f" ({CAUGHT_CAVEAT})"
        if found.unsupported
        else NONE_UNSUPPORTED
    )
    return (
        f"{MODEL_TEXT} Measured once on labelled examples, it agreed with the author on"
        f" {found.agreed} of {found.compared} labelled Claims; {caught}."
    )


def _row(part: AgentPartResult, support: SupportStatus | None) -> AnalystGateRow:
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
        support=None if support is None else _support_counts(part),
    )


def _build(inputs: ReportInputs) -> SectionData:
    parts = () if inputs.agents is None else inputs.agents.parts
    support = None if inputs.agents is None else inputs.agents.support
    return {
        "rows": tuple(_row(part, support) for part in parts),
        "empty_text": NO_ANALYST_TEXT,
        "check_texts": (CODE_TEXT, _support_text(support), PACK_TEXT),
        "all_verified_text": ALL_VERIFIED_TEXT,
    }


SECTION: Final = SectionSpec(
    key=KEY, title="Verification gate", order=ORDER, datasets=(), build=_build
)
"""The Verification gate section, discovered by its module name."""
