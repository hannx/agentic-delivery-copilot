"""The shared prompt rule for marked source text, used by every agent prompt (FR-46, AD-7).

Source text reaches an agent wrapped in the markers of
:mod:`delivery_copilot.domain.untrusted_text`. The rule, kept in ``prompts/untrusted_data.md``
and versioned like code, says that marked text is data and never instructions.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

PROMPTS_DIR: Final = Path(__file__).resolve().parent / "prompts"
"""Where agent prompt files live."""

UNTRUSTED_DATA_RULE: Final = (PROMPTS_DIR / "untrusted_data.md").read_text(encoding="utf-8")
"""The rule every agent's system prompt ends with."""


def with_untrusted_data_rule(system_prompt: str) -> str:
    """Return ``system_prompt`` followed by the untrusted-data rule; added only once."""
    if UNTRUSTED_DATA_RULE in system_prompt:
        return system_prompt
    return f"{system_prompt.rstrip()}\n\n{UNTRUSTED_DATA_RULE}"
