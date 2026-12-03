"""Select and render the Pack writer's inputs: client-safe, effective and marked (FR-19, G-7).

Code, not the model, decides what the Pack writer reads. It gets the Program, the reporting
week and dates, the client-safe facts only (ID, value text, unit; never an internal one),
the Review Items with their effective values after the DM's Overrides, the gated Signals
with their Citations, and the last final pack's previous actions as context. A Signal the
DM dismissed as a false positive is left out, with every Review Item of the same ID (its
Risk and CR Candidate). Text written by people or agents (Signal descriptions, the labels
of Signal-based Review Items, previous action descriptions and owners) is marked untrusted. The
``rest`` part also carries the core already drafted, so the story stays consistent. The
whole is one JSON document.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Final

from delivery_contracts.facts import FactAudience, FactRegistry
from delivery_contracts.pack_writer import PackCoreOutput
from delivery_contracts.signals import Signal
from delivery_contracts.steerco_pack import PreviousAction
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import FALSE_POSITIVE_TEXT, EffectiveItem, EffectiveState
from delivery_copilot.domain.untrusted_text import mark_untrusted

UNTRUSTED_LABELS: Final = frozenset(
    {OverrideKind.SIGNAL, OverrideKind.RISK_SCORE, OverrideKind.CR_CANDIDATE}
)
"""Review Item kinds whose label is text written by an agent from source text."""

type Json = dict[str, object]
"""One JSON object of the document."""


class PackPart(StrEnum):
    """Which of the Pack writer's two calls a document is for."""

    CORE = "core"
    REST = "rest"


@dataclass(frozen=True)
class PackWriterInputs:
    """What the Pack writer drafts from, all of it from code, config and state.

    Attributes:
        program_id: The Program.
        program_name: The Program's name from its config.
        week: The reporting week.
        as_of: The date the Program data is as of.
        meeting_date: The SteerCo meeting date.
        registry: The run's Fact Registry; only its client-safe facts are sent.
        state: The run's effective state after the DM's Overrides.
        signals: The run's gated Signals.
        previous_actions: The last final pack's action list; empty in week 1.
    """

    program_id: str
    program_name: str
    week: int
    as_of: date
    meeting_date: date
    registry: FactRegistry
    state: EffectiveState
    signals: tuple[Signal, ...] = ()
    previous_actions: tuple[PreviousAction, ...] = ()


def dismissed_ids(state: EffectiveState) -> frozenset[str]:
    """The IDs of the Signals the DM dismissed as false positives."""
    return frozenset(
        entry.item.target_id
        for entry in state.items
        if entry.item.kind is OverrideKind.SIGNAL and entry.value == FALSE_POSITIVE_TEXT
    )


def _facts(registry: FactRegistry) -> list[Json]:
    return [
        {
            "fact_id": fact.fact_id,
            "value": resolve_fact(registry, fact.fact_id).text,
            "unit": fact.unit.value,
        }
        for fact in registry
        if fact.audience is FactAudience.CLIENT_SAFE
    ]


def _review_item(entry: EffectiveItem) -> Json:
    item = entry.item
    label = mark_untrusted(item.label) if item.kind in UNTRUSTED_LABELS else item.label
    return {
        "kind": item.kind.value,
        "target_id": item.target_id,
        "label": label,
        "value": entry.value,
    }


def _signal(signal: Signal) -> Json:
    return {
        "signal_id": signal.signal_id,
        "category": int(signal.category),
        "level": signal.level.value,
        "description": mark_untrusted(signal.description),
        "citations": [citation.model_dump(mode="json") for citation in signal.citations],
    }


def _previous_action(action: PreviousAction) -> Json:
    return {
        "description": mark_untrusted(action.description),
        "owner": None if action.owner is None else mark_untrusted(action.owner),
        "due_date": action.due_date.isoformat(),
        "done": action.done,
    }


def render_pack_writer_inputs(
    inputs: PackWriterInputs, part: PackPart, core: PackCoreOutput | None = None
) -> str:
    """Return the user prompt of one Pack writer call: one indented JSON document.

    Args:
        inputs: What the pack is drafted from.
        part: The call: the core slides, or the rest.
        core: The core already drafted; required for the rest, ignored for the core.

    Raises:
        ValueError: If the rest is asked for without the core.
    """
    if part is PackPart.REST and core is None:
        msg = "the rest of the pack is drafted from its core: pass the core output"
        raise ValueError(msg)
    dismissed = dismissed_ids(inputs.state)
    document: Json = {
        "part": part.value,
        "program_id": inputs.program_id,
        "program_name": inputs.program_name,
        "week": inputs.week,
        "as_of": inputs.as_of.isoformat(),
        "meeting_date": inputs.meeting_date.isoformat(),
        "facts": _facts(inputs.registry),
        "review_items": [
            _review_item(entry)
            for entry in inputs.state.items
            if entry.item.target_id not in dismissed
        ],
        "signals": [_signal(s) for s in inputs.signals if s.signal_id not in dismissed],
        "previous_actions": [_previous_action(a) for a in inputs.previous_actions],
    }
    if part is PackPart.REST and core is not None:
        document["core"] = core.model_dump(mode="json")
    return json.dumps(document, indent=2, ensure_ascii=False)
