"""What code makes of the Finance Analyst's output: its checks and its Signal proposals (G-8).

Both number checks of :mod:`delivery_copilot.domain.number_checks` run over every statement
of the output against the run's Fact Registry (which by then holds any fact a query tool
registered during the call). Each analyst Signal becomes a category 7 proposal at level Low,
as code data-defect Signals have; code adds no Signal ID here (the run's merge numbers them,
``run_signals``).
"""

from __future__ import annotations

from collections.abc import Collection
from typing import Final

from delivery_contracts.answer_key import RiskLevel
from delivery_contracts.facts import FactRegistry
from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.signals import SignalProposal
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.number_checks import analyst_prose, fact_ids_known, no_literal_numbers

FINANCE_PART: Final = "finance"
"""The part of the run the Finance Analyst does; its Run Report section reads it."""
DATA_DEFECT_LEVEL: Final = RiskLevel.LOW
"""Level of a data-defect Signal, as the code data-defect check sets it."""


def finance_signal_proposals(output: FinanceAnalystOutput, week: int) -> tuple[SignalProposal, ...]:
    """Return each analyst Signal as a proposal for ``week`` at level Low, in order."""
    return tuple(
        SignalProposal(
            category=signal.category,
            anchors=signal.anchors,
            citations=signal.reason.citations,
            week=week,
            level=DATA_DEFECT_LEVEL,
            description=signal.reason.text,
        )
        for signal in output.signals
    )


def check_finance_output(
    registry: FactRegistry, output: FinanceAnalystOutput, *, known_ids: Collection[str]
) -> tuple[CheckResult, CheckResult]:
    """Run ``no_literal_numbers`` and ``fact_ids_known`` over the output's prose.

    Only the run's record IDs (``known_ids``) may hold digits: the Finance Analyst quotes no
    figure (quotes are verified only from Story 3.9) and uses no RAID anchor IDs.
    """
    prose = analyst_prose(output)
    numbers = no_literal_numbers(
        prose, known_ids=known_ids, allow_quotes=False, allow_anchor_ids=False
    )
    return numbers, fact_ids_known(prose, registry)
