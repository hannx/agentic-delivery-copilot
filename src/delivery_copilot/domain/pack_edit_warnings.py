"""The warnings of a conversational pack edit: its changed blocks, checked (FR-23, FR-42).

:func:`edit_warnings` checks the changed blocks only and turns what fails into warnings the DM
sees (the version is still written): internal financials, a number not from source, a failed
Citation, people, internal-ID or quote check, an uncited Claim, a gained placeholder.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final

from delivery_contracts.facts import FactRegistry
from delivery_contracts.signals import FactCitation
from delivery_contracts.steerco_pack import PackClaim
from delivery_copilot.domain.client_safe import CLIENT_SAFE
from delivery_copilot.domain.number_checks import (
    FACT_IDS_KNOWN,
    FACT_TOKEN,
    FactRef,
    split_fact_tokens,
)
from delivery_copilot.domain.pack_checks import TextFailure, check_client_text, pack_claims
from delivery_copilot.domain.pack_edits import AppliedChanges, ChangedText, editable_blocks
from delivery_copilot.domain.pack_numbers import NUMBER_CHECK
from delivery_copilot.domain.pack_review import PackReviewInputs
from delivery_copilot.domain.pack_versions import EditWarningKind
from delivery_copilot.domain.steerco_deck_values import BRACKETED


@dataclass(frozen=True)
class EditWarning:
    """A warning on one changed block, shown to the DM; the version is still written.

    Attributes:
        kind: What is wrong.
        location: The changed block.
        detail: Code-written reason.
    """

    kind: EditWarningKind
    location: str
    detail: str


@dataclass(frozen=True)
class EditCheck:
    """The warnings of an edit and the failed client-text checks behind them.

    Attributes:
        warnings: One per kind and changed block, in block order.
        failures: Every failed check of a changed block; each writes one Error Log entry.
    """

    warnings: tuple[EditWarning, ...]
    failures: tuple[TextFailure, ...]

    @property
    def kinds(self) -> tuple[EditWarningKind, ...]:
        """The warning kinds, each once, in order."""
        return tuple(dict.fromkeys(warning.kind for warning in self.warnings))


def _uncited(claim: PackClaim, text: str) -> str | None:
    """Why a changed Claim is uncited, or None when it is cited."""
    if not claim.citations:
        return "the Claim cites no source"
    cited = {c.fact_id for c in claim.citations if isinstance(c, FactCitation)}
    missing = [fid for fid in dict.fromkeys(FACT_TOKEN.findall(text)) if fid not in cited]
    if missing:
        return f"the Claim does not cite fact {', '.join(missing)}"
    return None


def _placeholders(text: str) -> Counter[str]:
    return Counter(
        match.group(0)
        for part in split_fact_tokens(text)
        if not isinstance(part, FactRef)
        for match in BRACKETED.finditer(part)
    )


_KINDS: Final = {
    CLIENT_SAFE: EditWarningKind.INTERNAL_FINANCIALS,
    NUMBER_CHECK: EditWarningKind.NUMBER_NOT_FROM_SOURCE,
    FACT_IDS_KNOWN: EditWarningKind.NUMBER_NOT_FROM_SOURCE,
}
"""The warning of each client-text check; every other text check warns ``text_check``."""


def _check_warning(failure: TextFailure) -> EditWarning:
    kind = _KINDS.get(failure.result.check, EditWarningKind.TEXT_CHECK)
    detail = failure.result.detail.removeprefix(f"{failure.location}: ")
    return EditWarning(kind, failure.location, detail)


def _block_warnings(
    change: ChangedText, failures: tuple[TextFailure, ...], claim: PackClaim | None
) -> Iterator[EditWarning]:
    seen: set[EditWarningKind] = set()
    for failure in failures:
        warning = _check_warning(failure)
        if warning.kind is EditWarningKind.TEXT_CHECK or warning.kind not in seen:
            seen.add(warning.kind)
            yield warning
    reason = None if claim is None else _uncited(claim, change.new)
    if reason is not None:
        yield EditWarning(EditWarningKind.UNCITED_CLAIM, change.location, reason)
    gained = _placeholders(change.new) - _placeholders(change.old)
    if gained:
        detail = f"gains placeholder {', '.join(gained)}"
        yield EditWarning(EditWarningKind.PLACEHOLDER, change.location, detail)


def edit_warnings(
    applied: AppliedChanges, registry: FactRegistry, review: PackReviewInputs | None = None
) -> EditCheck:
    """Check the changed blocks of ``applied`` and return their warnings and failures.

    Each changed block gets the client-safe, number and fact-ID checks (5.5's
    :func:`check_client_text`); a failed client-safe check warns internal financials, a
    failed number or fact-ID check warns number not from source. A changed Claim without
    Citations, or with a fact token it does not cite, warns uncited Claim; a changed block
    with a bracketed placeholder its old text did not have warns placeholder.

    Args:
        applied: The edit as applied; it holds each changed block's old text.
        registry: The run's Fact Registry, internal facts included.
        review: The run's records, to run every text check on the changed blocks; None runs
            the client-text checks alone.
    """
    version = applied.version
    blocks = {block.location: block for block in editable_blocks(version)}
    claims = dict(pack_claims(version.pack))
    every = None if review is None else review.text_failures(version)
    warnings: list[EditWarning] = []
    failures: list[TextFailure] = []
    for change in applied.changes:
        found = (
            check_client_text((blocks[change.location],), registry)
            if every is None
            else tuple(failure for failure in every if failure.location == change.location)
        )
        failures.extend(found)
        warnings.extend(_block_warnings(change, found, claims.get(change.location)))
    return EditCheck(tuple(warnings), tuple(failures))
