"""Composition-root part of the Citation support verifier (Story 3.10)."""

from __future__ import annotations

from pathlib import Path
from typing import Final

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.adapters.support_agreement_json import load_support_agreement
from delivery_copilot.application.support_verifier import SupportVerifier

DEFAULT_SUPPORT_AGREEMENT: Final = (
    Path(__file__).resolve().parents[3] / "config" / "support_agreement.json"
)
"""The verifier's measured agreement with the author; absent until it is measured."""


def build_support_verifier(
    config: ProgramConfig, agreement_path: Path = DEFAULT_SUPPORT_AGREEMENT
) -> SupportVerifier:
    """Return the verifier of ``config``'s runs, with its agreement if measured as it is now."""
    settings = config.model_roles.settings(AgentRole.SUPPORT_VERIFIER)
    return SupportVerifier.with_agreement(settings, load_support_agreement(agreement_path))
