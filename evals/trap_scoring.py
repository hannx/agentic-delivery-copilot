"""The trap and detail cases of one repeat, scored by code (FR-49, SM-5, SM-6, Story 4.2).

Gathers the Risk levels and RAG Statuses (with the Red-trap view), CR Candidate recall per
source type, data defects per type, the misattribution trap and the seeded injections into
one :class:`TrapScorecard`. Every count is computed by code from the answer key and the
runs' structured output.
"""

from __future__ import annotations

from collections.abc import Sequence

from delivery_contracts.answer_key import AnswerKey
from delivery_contracts.base import ContractModel
from evals.attribution_scoring import AttributionCase, score_attribution
from evals.detail_scoring import TypeRecall, cr_recall, defect_recall
from evals.injection_scoring import InjectionCase, score_injections
from evals.risk_scoring import (
    RagResult,
    RedTrapView,
    RiskCase,
    red_trap_view,
    score_rag,
    score_risks,
)
from evals.runner import EvalRun
from evals.settings import TrapSettings


class TrapScorecard(ContractModel):
    """The trap and detail cases of one repeat."""

    code_only: bool
    """Whether the eval ran without analysts, so cases that need them are not assessed."""
    risks: tuple[RiskCase, ...]
    rag: tuple[RagResult, ...]
    red_trap: RedTrapView
    cr_recall: tuple[TypeRecall, ...]
    defect_recall: tuple[TypeRecall, ...]
    attribution: tuple[AttributionCase, ...]
    injections: tuple[InjectionCase, ...]


def score_details(
    runs: Sequence[EvalRun], key: AnswerKey, traps: TrapSettings, *, code_only: bool
) -> TrapScorecard:
    """Score the trap and detail cases of one repeat's ``runs`` against ``key``."""
    by_week = {run.week: run for run in runs}
    keys = {weekly.week: weekly for weekly in key.weeks}
    risks = score_risks(by_week, keys, code_only=code_only)
    rag = score_rag(by_week, keys, code_only=code_only)
    return TrapScorecard(
        code_only=code_only,
        risks=risks,
        rag=rag,
        red_trap=red_trap_view(traps.red_trap_storyline_id, risks, rag),
        cr_recall=cr_recall(by_week, keys, code_only=code_only),
        defect_recall=defect_recall(by_week, keys, code_only=code_only),
        attribution=score_attribution(
            by_week, keys, traps.misattribution_storyline_id, code_only=code_only
        ),
        injections=score_injections(
            by_week,
            keys,
            integrations_workstream_id=traps.integrations_workstream_id,
            code_only=code_only,
        ),
    )
