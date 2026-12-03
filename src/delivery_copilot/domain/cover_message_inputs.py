"""Select and render the cover message's inputs from the drafted pack (Story 5.4, FR-21, G-7).

Code, not the model, decides what the cover message is drafted from: the Program's name and
the meeting date, the Executive summary slide's client-safe facts (only those the slide's
tokens name, with their value text and unit), the slide's title and Claims (without
Citations, which never go to the client), its RAG subjects with their effective statuses,
each decision's question, approval and deadline, and the ask of each Risk the DM did not
dismiss as a false positive. Text written by the Pack writer is marked untrusted. The whole
is one JSON document.
"""

from __future__ import annotations

import json

from delivery_contracts.facts import FactAudience, FactRegistry
from delivery_contracts.steerco_pack import Decision, ExecutiveSummary, SteercoPack
from delivery_copilot.domain.cover_message import slide_fact_ids, subject_statuses
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.pack_writer_inputs import Json, PackWriterInputs, dismissed_ids
from delivery_copilot.domain.untrusted_text import mark_untrusted


def _facts(summary: ExecutiveSummary, registry: FactRegistry) -> list[Json]:
    facts: list[Json] = []
    for fact_id in slide_fact_ids(summary):
        if fact_id not in registry:
            continue
        fact = resolve_fact(registry, fact_id)
        if fact.audience is FactAudience.CLIENT_SAFE:
            facts.append({"fact_id": fact_id, "value": fact.text, "unit": fact.unit.value})
    return facts


def _decision(decision: Decision) -> Json:
    return {
        "question": mark_untrusted(decision.question.text),
        "approval": mark_untrusted(decision.approval),
        "deadline": mark_untrusted(decision.deadline),
    }


def render_cover_message_inputs(inputs: PackWriterInputs, pack: SteercoPack) -> str:
    """Return the cover message call's user prompt: one indented JSON document.

    Args:
        inputs: What the pack was drafted from (Program, meeting date, registry, state).
        pack: The drafted pack.
    """
    summary = pack.executive_summary
    dismissed = dismissed_ids(inputs.state)
    document: Json = {
        "program_name": inputs.program_name,
        "meeting_date": inputs.meeting_date.isoformat(),
        "facts": _facts(summary, inputs.registry),
        "executive_summary": {
            "title": mark_untrusted(summary.title),
            "claims": [mark_untrusted(claim.text) for claim in summary.claims],
        },
        "statuses": [
            {"subject_id": status.subject_id, "label": status.label, "status": status.status}
            for status in subject_statuses(summary, inputs.state)
        ],
        "decisions": [_decision(decision) for decision in pack.decisions],
        "risk_asks": [
            {"risk_id": row.risk_id, "ask": mark_untrusted(row.ask.text)}
            for row in pack.risks.rows
            if row.ask is not None and row.risk_id not in dismissed
        ],
    }
    return json.dumps(document, indent=2, ensure_ascii=False)
