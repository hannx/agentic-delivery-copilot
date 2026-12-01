"""What code makes of the Finance Analyst's output: its claim rules and Signal proposals (G-8).

The verification gate checks every Claim of the output (Story 3.9) with
:data:`FINANCE_CLAIM_RULES`: only the run's record IDs may hold digits, since the Finance
Analyst quotes no figure and uses no RAID anchor IDs. Each analyst Signal becomes a
category 7 proposal at level Low, as code data-defect Signals have; code adds no Signal ID
here (the run's merge numbers them, ``run_signals``).
"""

from __future__ import annotations

from typing import Final

from delivery_contracts.answer_key import RiskLevel
from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.signals import SignalProposal
from delivery_copilot.domain.claim_checks import ClaimRules

FINANCE_PART: Final = "finance"
"""The part of the run the Finance Analyst does; its Run Report section reads it."""
DATA_DEFECT_LEVEL: Final = RiskLevel.LOW
"""Level of a data-defect Signal, as the code data-defect check sets it."""
FINANCE_CLAIM_RULES: Final = ClaimRules(allow_quotes=False, allow_anchor_ids=False)
"""Only record IDs may hold digits in a Finance Analyst Claim: no quote, no anchor ID."""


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
