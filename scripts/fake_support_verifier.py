"""The fake support verifier of tests and demos: it answers from a given list of Claims.

A verdict is only ever what the caller wrote down for that Claim text; a Claim without one
gets no verdict, so the copilot shows it as not checked instead of as supported. Tests that
are not about Citation support use ``default`` to say so for every other Claim.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Final

from delivery_contracts.support_verifier import ClaimVerdict, SupportFinding, SupportVerdicts
from delivery_copilot.ports.llm import LLMRequest

_CLAIM: Final = re.compile(
    r"^Claim (\S+):\n<untrusted-data>(.*?)</untrusted-data>$", re.MULTILINE | re.DOTALL
)


def claims_of(request: LLMRequest[Any]) -> dict[str, str]:
    """Return the text of each Claim in a support verifier's request, by its Claim ID."""
    return dict(_CLAIM.findall(request.user_prompt))


class FakeVerdicts:
    """Answers a support verifier's call from the findings written down by Claim text."""

    def __init__(
        self,
        findings: Mapping[str, SupportFinding] | None = None,
        default: SupportFinding | None = None,
    ) -> None:
        """Keep the finding of each Claim text, and that of any other Claim (None: none)."""
        self.findings = dict(findings or {})
        self.default = default

    def __call__(self, request: LLMRequest[Any]) -> SupportVerdicts:
        """Return the verdicts on the Claims of ``request`` that have a finding."""
        found = {
            claim_id: self.findings.get(text, self.default)
            for claim_id, text in claims_of(request).items()
        }
        return SupportVerdicts(
            verdicts=tuple(
                ClaimVerdict(claim_id=claim_id, finding=finding)
                for claim_id, finding in found.items()
                if finding is not None
            )
        )


ALL_SUPPORTED: Final = FakeVerdicts(default=SupportFinding.SUPPORTED)
"""For tests that are not about Citation support."""
