"""Select and render the Risk Analyst's inputs: relevant records only (NFR-7, FR-12).

Code, not the model, decides what the analyst reads. It gets the Program's Workstreams and
Milestones (each Milestone with the impact code computes from its data), the impact-anchor
thresholds, the facts a Risk can rest on, this week's code Signals, the Dependencies that
are not Resolved, the Assumptions not Validated, the relevant Work Items and this week's
utterances. Work Items and utterances are capped by the Program config's analyst input
limits, most relevant first (an utterance naming a selected Work Item, Dependency, Assumption
or Milestone ID before the others, each group in time order), and the analyst is told how
many were left out. Owners are
sent as roles only, never as person IDs. The whole is one JSON document.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from typing import Final

from delivery_contracts.base import ContractModel
from delivery_contracts.context import (
    Assumption,
    AssumptionStatus,
    Dependency,
    DependencyStatus,
    Milestone,
)
from delivery_contracts.facts import FactRegistry
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import Signal
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem, WorkItemStatus
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.compute_raid import milestone_consequence
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.risk import assess_impact
from delivery_copilot.domain.runs import WeekSnapshot

RISK_FACT_NAMESPACES: Final = frozenset(
    {
        "contract_value",
        "budget",
        "burn_vs_plan",
        "penalty_exposure",
        "bonus_at_risk",
        "schedule_variance_time",
        "spi_time",
        "contingency_remaining",
    }
)
"""Facts a Risk's likelihood or impact can rest on: schedule, money at stake, budget."""

INPUT_DATASETS: Final = (
    "work_items",
    "dependencies",
    "assumptions",
    "milestones",
    "transcripts",
)
"""Source datasets the Risk Analyst's inputs are selected from."""

_ID_TOKEN: Final = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
"""A word or a hyphenated record ID such as ``INT-819``."""
FLAGGED_STATUSES: Final = frozenset({WorkItemStatus.BLOCKED, WorkItemStatus.REOPENED})

type Json = dict[str, object]
"""One JSON object of the document."""


def _records[M: ContractModel](snapshot: WeekSnapshot, name: str, model: type[M]) -> list[M]:
    result = snapshot.datasets.get(name)
    if result is None:
        return []
    return [record for record in result.valid if isinstance(record, model)]


def _relevance(item: WorkItem, blocked: set[str], open_ids: set[str]) -> int | None:
    """Rank of a Work Item: lower is more relevant; None when nothing points to it."""
    linked = set(item.dependency_ids)
    checks = (
        bool(linked & blocked),
        item.status_history[-1].status in FLAGGED_STATUSES,
        item.on_critical_path,
        bool(linked & open_ids),
        item.current_due > item.baseline_due,
        item.description is not None,
    )
    return next((rank for rank, hit in enumerate(checks) if hit), None)


def _work_item(item: WorkItem) -> Json:
    return {
        "work_item_id": item.work_item_id,
        "workstream_id": item.workstream_id,
        "title": item.title,
        "type": item.type.value,
        "status": item.status_history[-1].status.value,
        "owner_role": item.owner_role,
        "on_critical_path": item.on_critical_path,
        "baseline_due": item.baseline_due.isoformat(),
        "current_due": item.current_due.isoformat(),
        "dependency_ids": list(item.dependency_ids),
        "description": item.description,
    }


def _work_items(
    items: Iterable[WorkItem], dependencies: Iterable[Dependency], limit: int
) -> tuple[list[Json], int]:
    blocked: set[str] = set()
    open_ids: set[str] = set()
    needed: dict[str, set[str]] = {}
    for dependency in dependencies:
        if dependency.status is DependencyStatus.RESOLVED:
            continue
        target = blocked if dependency.status is DependencyStatus.BLOCKED else open_ids
        target.add(dependency.dependency_id)
        for work_item_id in dependency.work_item_ids:
            needed.setdefault(work_item_id, set()).add(dependency.dependency_id)
    ranked: list[tuple[int, str, WorkItem]] = []
    for item in items:
        linked = item.model_copy(
            update={
                "dependency_ids": tuple(
                    dict.fromkeys(
                        (*item.dependency_ids, *sorted(needed.get(item.work_item_id, ())))
                    )
                )
            }
        )
        rank = _relevance(linked, blocked, open_ids)
        if rank is not None:
            ranked.append((rank, item.work_item_id, linked))
    ranked.sort(key=lambda entry: (entry[0], entry[1]))
    kept = [_work_item(item) for _, _, item in ranked[:limit]]
    return kept, len(ranked) - len(kept)


def _mentions(text: str, record_ids: frozenset[str]) -> bool:
    """Whether the text names one of the record IDs as a whole token."""
    return not record_ids.isdisjoint(_ID_TOKEN.findall(text))


def _utterances(
    transcripts: Iterable[Transcript], week: int, limit: int, record_ids: frozenset[str]
) -> tuple[list[Json], int]:
    """This week's utterances, those naming a selected record first, each group in time order."""
    this_week = sorted(
        (transcript for transcript in transcripts if transcript.week == week),
        key=lambda transcript: (transcript.held_at, transcript.transcript_id),
    )
    found: list[Json] = []
    for transcript in this_week:
        roles = {p.speaker_id: p.role for p in transcript.participants}
        found += [
            {
                "transcript_id": transcript.transcript_id,
                "utterance_id": utterance.utterance_id,
                "speaker_id": utterance.speaker_id,
                "speaker_role": roles[utterance.speaker_id],
                "text": utterance.text,
            }
            for utterance in transcript.utterances
        ]
    found.sort(key=lambda utterance: not _mentions(str(utterance["text"]), record_ids))
    return found[:limit], max(len(found) - limit, 0)


def _milestone(milestone: Milestone, registry: FactRegistry, config: ProgramConfig) -> Json:
    anchors = config.risk_matrix.impact_anchors
    code = assess_impact(milestone_consequence(milestone, registry), anchors)
    return {
        "milestone_id": milestone.milestone_id,
        "name": milestone.name,
        "baseline_date": milestone.baseline_date.isoformat(),
        "forecast_date": milestone.forecast_date.isoformat(),
        "code_impact": None if code is None else {"impact": code.impact, "anchor": code.anchor},
    }


def _dependency(dependency: Dependency) -> Json:
    return {
        "dependency_id": dependency.dependency_id,
        "description": dependency.description,
        "owner_role": dependency.owner_role,
        "provider_type": dependency.provider_type.value,
        "needed_by": dependency.needed_by.isoformat(),
        "status": dependency.status.value,
        "work_item_ids": list(dependency.work_item_ids),
        "milestone_id": dependency.milestone_id,
    }


def _assumption(assumption: Assumption) -> Json:
    return {
        "assumption_id": assumption.assumption_id,
        "description": assumption.description,
        "owner_role": assumption.owner_role,
        "status_by_week": [
            {"week": entry.week, "status": entry.status.value}
            for entry in assumption.status_by_week
        ],
    }


def _facts(registry: FactRegistry) -> list[Json]:
    facts: list[Json] = []
    for fact in registry:
        if fact.fact_id.split(".", 1)[0] not in RISK_FACT_NAMESPACES:
            continue
        shown = resolve_fact(registry, fact.fact_id)
        facts.append({"fact_id": fact.fact_id, "value": shown.text, "unit": fact.unit.value})
    return facts


def _signal(signal: Signal) -> Json:
    return {
        "signal_id": signal.signal_id,
        "category": int(signal.category),
        "level": signal.level.value,
        "anchors": signal.anchors.model_dump(mode="json", exclude_defaults=True),
        "description": signal.description,
    }


def _thresholds(config: ProgramConfig) -> Mapping[str, list[str]]:
    anchors = config.risk_matrix.impact_anchors
    return {
        name: [str(value) for value in getattr(anchors, name)]
        for name in type(anchors).model_fields
    }


def select_risk_analyst_inputs(
    snapshot: WeekSnapshot, config: ProgramConfig, computed: ComputeResult
) -> Json:
    """Return the records the Risk Analyst reads this week, as one JSON-ready object."""
    limits = config.analyst_inputs
    dependencies = _records(snapshot, "dependencies", Dependency)
    work_items, omitted_items = _work_items(
        _records(snapshot, "work_items", WorkItem), dependencies, limits.max_work_items
    )
    open_dependencies = [
        _dependency(d) for d in dependencies if d.status is not DependencyStatus.RESOLVED
    ]
    assumptions = [
        _assumption(a)
        for a in _records(snapshot, "assumptions", Assumption)
        if a.status_by_week[-1].status is not AssumptionStatus.VALIDATED
    ]
    milestones = _records(snapshot, "milestones", Milestone)
    record_ids = frozenset(
        str(record_id)
        for record_id in (
            *(item["work_item_id"] for item in work_items),
            *(d["dependency_id"] for d in open_dependencies),
            *(a["assumption_id"] for a in assumptions),
            *(m.milestone_id for m in milestones),
        )
    )
    utterances, omitted_utterances = _utterances(
        _records(snapshot, "transcripts", Transcript),
        snapshot.week,
        limits.max_utterances,
        record_ids,
    )
    return {
        "program_id": config.program_id,
        "week": snapshot.week,
        "workstreams": [ws.model_dump(mode="json") for ws in config.workstreams],
        "impact_thresholds": _thresholds(config),
        "milestones": [_milestone(m, computed.registry, config) for m in milestones],
        "facts": _facts(computed.registry),
        "code_signals": [_signal(signal) for signal in computed.signals],
        "dependencies": open_dependencies,
        "assumptions": assumptions,
        "work_items": work_items,
        "utterances": utterances,
        "omitted": {"work_items": omitted_items, "utterances": omitted_utterances},
        "missing_datasets": [name for name in INPUT_DATASETS if name not in snapshot.datasets],
    }


def render_risk_analyst_inputs(inputs: Json) -> str:
    """Return the inputs as the user prompt: one indented JSON document, keys in order."""
    return json.dumps(inputs, indent=2, ensure_ascii=False)
