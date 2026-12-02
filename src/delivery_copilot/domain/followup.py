"""A Follow-up Run on a stored week: its ID, record, inputs, new facts and shown answer.

A Follow-up Run (Story 6.2, FR-10, FR-71) answers one question of the DM on a run that is
already recorded, without re-running the Weekly Run. Its ID is ``fu-<UTC timestamp>`` from the
Clock. The orchestrator reads the week through the query and read tools; its inputs (one JSON
document plus the marked question) hold the run's facts as fact IDs with their value text and
the run's Signals. A Follow-up runs only when the reloaded week is the one the run recorded:
same dataset counts, same data gaps. Every fact a query tool registers during the Follow-up
is new to the run and recorded with it. Every value shown, in the CLI or on the page, is
filled in by the one resolver (:func:`resolve_fact`); a token naming an unknown fact stays a
token, so the unverified Claim it belongs to shows what was wrong.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Iterable, Sequence
from datetime import UTC, datetime
from typing import Annotated, Final, Literal

from pydantic import AwareDatetime, Field

from delivery_contracts.analyst_output import Statement
from delivery_contracts.base import ContractModel, Text, Week
from delivery_contracts.facts import Fact, FactRegistry
from delivery_contracts.followup import FollowupAnswer
from delivery_contracts.program_config import SimpleName
from delivery_contracts.signals import Citation, FactCitation, Signal, WorkItemCitation
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.dm_request import mark_dm_request
from delivery_copilot.domain.errors import SourceChangedError
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.number_checks import FactRef, split_fact_tokens
from delivery_copilot.domain.runs import (
    RUN_TIMESTAMP_FORMAT,
    AgentBudgetRecord,
    RunRecord,
    WeekSnapshot,
)

FOLLOWUP_PREFIX: Final = "fu-"
FOLLOWUP_ID_PATTERN: Final = r"^fu-\d{8}T\d{6}Z$"
FOLLOWUPS_FOLDER: Final = "followups"
"""The folder of a run's Follow-ups, inside its run folder, beside ``review/`` and ``final/``."""
FOLLOWUP_PART: Final = "followup"
"""The part of a Follow-up's one agent step, as Error Log details name it."""
SUSPECTED_INJECTIONS_TITLE: Final = "Suspected injections:"
NO_ANSWER_TEXT: Final = "No answer: the Follow-up's agent call did not complete."


def make_followup_id(now: datetime) -> str:
    """Return the Follow-up ID ``fu-<UTC timestamp>`` of a Follow-up asked at ``now``.

    Raises:
        ValueError: If ``now`` has no timezone.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        msg = "now must carry a timezone"
        raise ValueError(msg)
    return f"{FOLLOWUP_PREFIX}{now.astimezone(UTC).strftime(RUN_TIMESTAMP_FORMAT)}"


def followup_folder_name(followup_id: str) -> str:
    """The Follow-up's folder relative to its run folder: ``followups/<id>``."""
    return f"{FOLLOWUPS_FOLDER}/{followup_id}"


class UnverifiedFollowupClaim(ContractModel):
    """A Claim of the answer the verification gate left unverified, and why."""

    location: Text
    reason: Text


class FollowupRecord(ContractModel):
    """What a Follow-up Run was: the question, the gated answer and what it added.

    It is recorded append-only in state against its Weekly Run and written as
    ``followup.json`` in its folder.
    """

    followup_id: Annotated[str, Field(pattern=FOLLOWUP_ID_PATTERN)]
    program_id: SimpleName
    run_id: SimpleName
    week: Week
    run_status: Literal["review", "final"]
    """The status of the Weekly Run when the question was asked."""
    question: Text
    asked_at: AwareDatetime
    folder: Text
    """The Follow-up's folder relative to the run folder (``followups/<id>``)."""
    status: AgentPartStatus
    status_text: Text
    detail: Text | None = None
    """Why the agent call failed, redacted by the adapter; None when it gave no reason."""
    answer: FollowupAnswer | None = None
    """The gated answer, revised Claims in place; None when the call did not complete."""
    unverified: tuple[UnverifiedFollowupClaim, ...] = ()
    revisions: Annotated[int, Field(ge=0)] = 0
    new_fact_ids: tuple[Text, ...] = ()
    agent_budget: AgentBudgetRecord | None = None

    @property
    def answered(self) -> bool:
        """Whether the orchestrator gave an answer (verified or not)."""
        return self.status is AgentPartStatus.COMPLETED and self.answer is not None


def check_source_unchanged(record: RunRecord, snapshot: WeekSnapshot) -> None:
    """Refuse a reloaded week that is not the week the run recorded.

    Raises:
        SourceChangedError: If its dataset counts or its data gaps differ from the record's.
    """
    if snapshot.dataset_loads() != record.datasets or snapshot.gaps != record.gaps:
        msg = (
            f"the source no longer gives the week run {record.run_id} recorded "
            "(dataset counts or data gaps differ); start a new Weekly Run"
        )
        raise SourceChangedError(msg)


def followup_registry(*facts: Iterable[Fact]) -> FactRegistry:
    """Return a Fact Registry holding ``facts`` in order (the run's, then its Follow-ups')."""
    registry = FactRegistry()
    for group in facts:
        for fact in group:
            registry.add(fact)
    return registry


def new_facts(registry: FactRegistry, known: Collection[str]) -> tuple[Fact, ...]:
    """Return the facts of ``registry`` not in ``known``, in registration order."""
    return tuple(fact for fact in registry if fact.fact_id not in known)


def resolve_text(text: str, registry: FactRegistry) -> str:
    """Return ``text`` with every fact token replaced by its value from :func:`resolve_fact`.

    A token naming a fact not in ``registry`` is kept as it was written.
    """
    shown: list[str] = []
    for part in split_fact_tokens(text):
        if not isinstance(part, FactRef):
            shown.append(part)
        elif part.fact_id in registry:
            shown.append(resolve_fact(registry, part.fact_id).text)
        else:
            shown.append(f"[[fact:{part.fact_id}]]")
    return "".join(shown)


def citation_label(citation: Citation) -> str:
    """A Citation as the CLI and the page name it."""
    if isinstance(citation, FactCitation):
        return f"fact {citation.fact_id}"
    if isinstance(citation, WorkItemCitation):
        return f"Work Item {citation.work_item_id}"
    return f"utterance {citation.utterance_id} (Speaker ID {citation.speaker_id})"


type Json = dict[str, object]


def _signal(signal: Signal) -> Json:
    return {
        "signal_id": signal.signal_id,
        "category": int(signal.category),
        "level": signal.level.value,
        "anchors": signal.anchors.model_dump(mode="json", exclude_defaults=True),
        "description": signal.description,
    }


def render_followup_inputs(
    question: str,
    snapshot: WeekSnapshot,
    registry: FactRegistry,
    signals: Sequence[Signal],
    run_id: str,
) -> str:
    """Return the orchestrator's task text: the week's facts and Signals, then the question.

    The JSON document names the Program, the week and the run, every fact (ID, value as
    shown, unit), every Signal and the datasets that did not load; the DM's question follows
    it in the DM request markers, outside any source text.
    """
    document: Json = {
        "program_id": snapshot.program_id,
        "week": snapshot.week,
        "run_id": run_id,
        "facts": [
            {
                "fact_id": fact.fact_id,
                "value": resolve_fact(registry, fact.fact_id).text,
                "unit": fact.unit.value,
            }
            for fact in registry
        ],
        "signals": [_signal(signal) for signal in signals],
        "missing_datasets": sorted({name for gap in snapshot.gaps for name in gap.datasets}),
    }
    text = json.dumps(document, indent=2, ensure_ascii=False)
    return f"{text}\n\n{mark_dm_request(question)}"


def _claim_lines(index: int, claim: Statement, registry: FactRegistry, reason: str | None) -> str:
    cites = ", ".join(citation_label(citation) for citation in claim.citations)
    lines = [
        f"{index}. {resolve_text(claim.text, registry)} [{claim.basis.value}]",
        f"   Cites: {cites}.",
    ]
    if reason is not None:
        lines.append(f"   Unverified: {reason}")
    return "\n".join(lines)


def answer_text(followup: FollowupRecord, registry: FactRegistry) -> str:
    """Return the Follow-up's answer as plain text, every value filled in by code.

    Each Claim is numbered with its basis and Citations; then each suspected injection with
    its source; an unverified one says why. With no answer, the text says so with the call's
    status.
    """
    if followup.answer is None:
        detail = "" if followup.detail is None else f" Reason reported: {followup.detail}"
        return f"{NO_ANSWER_TEXT} {followup.status_text}.{detail}"
    reasons = {claim.location: claim.reason for claim in followup.unverified}
    lines = [
        _claim_lines(index, claim, registry, reasons.get(f"claims[{index - 1}]"))
        for index, claim in enumerate(followup.answer.claims, start=1)
    ]
    if followup.answer.suspected_injections:
        lines.append(SUSPECTED_INJECTIONS_TITLE)
    for index, injection in enumerate(followup.answer.suspected_injections):
        label = citation_label(injection.source)
        lines.append(f"- {label}: {resolve_text(injection.reason, registry)}")
        reason = reasons.get(f"suspected_injections[{index}].reason")
        if reason is not None:
            lines.append(f"   Unverified: {reason}")
    return "\n".join(lines)
