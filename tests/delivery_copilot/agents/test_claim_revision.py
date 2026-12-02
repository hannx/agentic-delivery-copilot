"""The revision request: the analyst's own request plus the rule and the marked Claims."""

from __future__ import annotations

import dataclasses
from decimal import Decimal

from delivery_contracts.claim_revision import ClaimRevisionOutput
from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.raid import RiskAnalystOutput
from delivery_copilot.agents.claim_revision import (
    CLAIM_REVISION_RULE,
    build_claim_revision_request,
)
from delivery_copilot.agents.prompts import PROMPTS_DIR
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claim_revision import CLAIM_REVISION_OPEN, FailingClaim
from delivery_copilot.domain.claims import Claim
from delivery_copilot.ports.llm import LLMRequest, Subagent

OWN = LLMRequest(
    role=AgentRole.RISK_ANALYST,
    system_prompt="You are the Risk Analyst.",
    user_prompt="{}\n\n<dm-request>Focus on cutover</dm-request>",
    output_schema=RiskAnalystOutput,
)
FAILING = FailingClaim(
    Claim("signals[0].reason", "Blocked"),
    (CheckResult.failed("citations_exist", ErrorType.WRONG_CITATION, "cites nothing"),),
)


def test_the_rule_is_the_prompt_file() -> None:
    rule = (PROMPTS_DIR / "claim_revision.md").read_text(encoding="utf-8")
    assert rule == CLAIM_REVISION_RULE
    assert "<claim-revision>" in rule


def test_the_request_is_the_analysts_own_plus_the_rule_and_the_marked_claims() -> None:
    request = build_claim_revision_request(
        OWN, [FAILING], attempt=2, max_budget_usd=Decimal("0.25")
    )

    assert request.role is AgentRole.RISK_ANALYST
    assert request.output_schema is ClaimRevisionOutput
    assert request.max_budget_usd == Decimal("0.25")
    assert request.system_prompt == f"You are the Risk Analyst.\n\n{CLAIM_REVISION_RULE}"
    own, block = request.user_prompt.split("\n\n<claim-revision>")
    assert own == OWN.user_prompt  # the DM's request stays as it was asked
    assert f"{CLAIM_REVISION_OPEN}{block}".endswith("</claim-revision>")
    assert '"location": "signals[0].reason"' in block
    assert '"attempt": 2' in block


def test_a_revision_keeps_the_subagents_of_the_request() -> None:
    reader = Subagent("transcript-reader", "Reads utterances.", "You read utterances.")
    own = dataclasses.replace(OWN, subagents=(reader,))
    request = build_claim_revision_request(own, [FAILING], attempt=2, max_budget_usd=None)
    assert request.subagents == (reader,)
