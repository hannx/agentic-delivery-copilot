"""Ask the support verifier whether cited text supports each Claim, in batches (FR-39).

One :class:`SupportSession` serves the verification gate of a run and the command that
compares the verifier with the author's labels, so both measure the same thing. Before each
call the spend so far is checked against the cap; a call has its own small budget and time
limit, so one that fails does not cost the run its other calls. A Claim the model gave no
single verdict on, for whatever reason, is returned as not checked with that reason: it is
never taken as supported, and nothing here raises for a model failure (NFR-4). A verdict stays
with its text: an unchanged Claim is never asked about again, so asking often cannot turn it.
"""

from __future__ import annotations

import hashlib
import json
import logging
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Final

import anyio

from delivery_contracts.model_roles import AgentRole, ModelRoleSettings
from delivery_contracts.support_verifier import SupportAgreement, SupportFinding, SupportVerdicts
from delivery_copilot.agents.support_verifier import build_support_request
from delivery_copilot.application.agent_steps import AgentStep, CheckRecorder, call_step, step_label
from delivery_copilot.domain.claim_support import SupportPair
from delivery_copilot.domain.guards import check_spend
from delivery_copilot.domain.tracing import SMALL_CALL_BUDGET_USD
from delivery_copilot.ports.llm import LLMPort
from delivery_copilot.ports.trace import TracePort

logger = logging.getLogger(__name__)

MAX_PAIRS: Final = 20
"""Claims judged in one call, at most."""
NOT_CHECKED: Final = "not checked by the model: "
CAP_REASON: Final = "the run's spend cap was reached"
UNKNOWN_SPEND_REASON: Final = "the run's spend could not be measured"
CRASH_REASON: Final = "the call crashed"
NO_VERDICT_REASON: Final = "its answer held no single verdict"
TIMEOUT_REASON: Final = "the call was stopped because it took too long"
CALL_TIMEOUT_SECONDS: Final = 120
"""Wall time after which one verifier call is stopped."""
VERSION_LENGTH: Final = 12
_SAMPLE: Final = {"C1": SupportPair("Text", "Evidence")}


def verifier_version(settings: ModelRoleSettings) -> str:
    """The version of the verifier: it changes with its model, effort, prompt and schema."""
    asked = build_support_request(_SAMPLE, max_budget_usd=None).input_key()
    content = json.dumps([settings.model, settings.effort, asked])
    return hashlib.sha256(content.encode("utf-8")).hexdigest()[:VERSION_LENGTH]


@dataclass(frozen=True)
class SupportVerifier:
    """Switches the support verifier on in a verification gate.

    Attributes:
        agreement: Its measured agreement with the author; None while its verdicts are
            provisional.
    """

    agreement: SupportAgreement | None = None

    @classmethod
    def with_agreement(
        cls, settings: ModelRoleSettings, stored: SupportAgreement | None
    ) -> SupportVerifier:
        """Return the verifier; ``stored`` counts only if measured with its current version."""
        current = stored is not None and stored.verifier_version == verifier_version(settings)
        return cls(stored if current else None)


@dataclass(frozen=True)
class SupportAnswers:
    """What the verifier found for each pair, and why a pair has no verdict."""

    findings: Mapping[SupportPair, SupportFinding]
    not_checked: Mapping[SupportPair, str]


@dataclass
class SupportSession:
    """The verifier's calls of one run or command, under one spend cap.

    Attributes:
        llm: The port the calls go through.
        tracer: Gives the spend so far.
        recorder: Keeps what went wrong with a call.
        max_budget_usd: The spend cap of everything ``tracer`` saw.
    """

    llm: LLMPort
    tracer: TracePort
    recorder: CheckRecorder
    max_budget_usd: Decimal
    _findings: dict[SupportPair, SupportFinding] = field(default_factory=dict)
    _cap_recorded: bool = False

    async def judge(self, pairs: Iterable[SupportPair], part: str) -> SupportAnswers:
        """Judge ``pairs`` of the step ``part``; each gets a finding or a reason for none."""
        wanted = tuple(dict.fromkeys(pairs))
        new = [pair for pair in wanted if pair not in self._findings]
        not_checked: dict[SupportPair, str] = {}
        for start in range(0, len(new), MAX_PAIRS):
            batch = new[start : start + MAX_PAIRS]
            reason = await self._judge_batch(batch, part)
            not_checked.update(
                (pair, f"{NOT_CHECKED}{reason}") for pair in batch if pair not in self._findings
            )
        return SupportAnswers(
            findings={pair: self._findings[pair] for pair in wanted if pair in self._findings},
            not_checked=not_checked,
        )

    async def _judge_batch(self, batch: Sequence[SupportPair], part: str) -> str:
        """Keep the findings on ``batch``; return why those without one have none."""
        cost = self.tracer.cost_summary()
        spend = check_spend(cost.cost_usd, self.max_budget_usd, cost.calls_without_cost)
        if not spend.passed:
            if not self._cap_recorded:
                detail = f"Citation support not checked, from {part} on: {spend.detail}"
                self.recorder.record(replace(spend, detail=detail))
                self._cap_recorded = True
            return UNKNOWN_SPEND_REASON if cost.calls_without_cost else CAP_REASON
        budget = min(SMALL_CALL_BUDGET_USD, self.max_budget_usd - cost.cost_usd)
        try:
            with anyio.move_on_after(CALL_TIMEOUT_SECONDS):
                return await self._call(batch, part, budget)
            logger.warning("support verifier call of %s timed out", part)
            return TIMEOUT_REASON
        except Exception as error:  # a crashing call must not stop the run (NFR-4)
            # Type only: the message could hold source text or a local path.
            logger.warning("support verifier call of %s crashed: %s", part, type(error).__name__)
            return CRASH_REASON

    async def _call(self, batch: Sequence[SupportPair], part: str, budget: Decimal) -> str:
        pairs = {f"C{number}": pair for number, pair in enumerate(batch, start=1)}
        request = build_support_request(pairs, max_budget_usd=budget)
        step = AgentStep(
            f"{part} Citation support", AgentRole.SUPPORT_VERIFIER, build=lambda _inputs: request
        )
        result = await call_step(step, request, self.llm, self.recorder, label=step_label(step))
        if not isinstance(result.output, SupportVerdicts):
            return f"the call ended ({result.status_text})"
        verdicts = result.output.verdicts
        counts = Counter(verdict.claim_id for verdict in verdicts)
        self._findings.update(
            (pairs[verdict.claim_id], verdict.finding)
            for verdict in verdicts
            if verdict.claim_id in pairs and counts[verdict.claim_id] == 1
        )
        missing = sum(counts[claim_id] != 1 for claim_id in pairs)
        unknown = sum(count for claim_id, count in counts.items() if claim_id not in pairs)
        if missing or unknown:
            logger.warning(
                "support verifier: %d of %d Claims got no single verdict, "
                "%d verdicts were for no Claim",
                missing,
                len(pairs),
                unknown,
            )
        return NO_VERDICT_REASON
