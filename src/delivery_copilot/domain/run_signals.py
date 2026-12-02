"""The run's Signals after the analysts: merged, continued and numbered once (FR-11, AD-6).

Once every agent step has ended, code turns each analyst's validated output into Signals
(the Risk Analyst's Risks and own Signals scored by ``raid_assessment``, the Scope Analyst's
CR Candidates and own Signals by ``scope_assessment``, the Finance Analyst's Signals by
``finance_analyst_review``, whether or not their Claims passed the verification gate),
merges them with code's
Signals (``merge_signals``) and continues the merged list from the previous final week
(``continue_signals``). That continuation assigns every ``signal_id`` of the run: code
Signals keep their ordinals ahead of the analysts', each Risk ID and CR Candidate ID is its
Signal's ID, and an analyst Signal that links last week's final Signal keeps its ID. The
assessments are re-IDed with the final IDs, so every section and the eval read one numbering.

Each utterance a completed analyst reports as a suspected injection becomes a category 7
Signal of that analyst's source (``reported_injections``), merged after its own Signals, so
it folds into code's keyword Signal or another analyst's report of the same utterance. It is
raised whether or not its reason passed the gate; an unverified reason marks it unverified.

Building is pure and idempotent on code Signals already continued, so a section given
``ReportInputs`` without a stored :class:`RunSignals` builds the same one.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Final

from pydantic import BaseModel

from delivery_contracts.analyst_output import AnalystOutput, Statement, SuspectedInjection
from delivery_contracts.base import ContractModel
from delivery_contracts.context import Dependency, Milestone
from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.program import Program
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.raid import RaidEntryProposal, RaidType, RiskAnalystOutput
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_contracts.signals import Signal
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.claims import ClaimIndex, unverified_index
from delivery_copilot.domain.compute import ComputeInputs, ComputeResult
from delivery_copilot.domain.data_defects import reopened_work_items
from delivery_copilot.domain.finance_analyst_review import FINANCE_PART, finance_signal_proposals
from delivery_copilot.domain.history import PreviousWeek, RunHistory, continue_signals
from delivery_copilot.domain.raid_assessment import (
    RISK_PART,
    RiskAssessment,
    assess_risk_analyst_output,
)
from delivery_copilot.domain.reported_injections import (
    ReportedInjectionSignal,
    reported_injection_signals,
)
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.scope_assessment import (
    SCOPE_PART,
    ScopeAssessment,
    assess_scope_analyst_output,
)
from delivery_copilot.domain.signal_merge import MergedSignal, SignalSource, merge_signals
from delivery_copilot.domain.signals import assign_signal_id

if TYPE_CHECKING:
    from delivery_copilot.domain.run_report import ReportInputs

_Key = tuple[SignalSource, str]
"""A Signal as its source raised it: the source and its provisional ``signal_id``."""


@dataclass(frozen=True)
class RunSignals:
    """Every Signal of the run with its final ID, and the analysts' work re-IDed.

    Attributes:
        history: The merged Signals continued from the previous final week, with status.
        merged: The merged Signals with their final IDs, and who raised each.
        code_signals: The merged Signals that code leads, with their final IDs (merged
            level, anchors and Citations), in code's order.
        risk: The Risk Analyst's scored output; None unless its step completed.
        scope: The Scope Analyst's CR Candidates; None unless its step completed.
        finance_signals: The Finance Analyst's Signals; empty unless it completed.
        responding_signal_ids: The Signals an analyst said respond to the DM's request;
            empty when the run has no request.
        unverified_signal_ids: Each Signal holding an analyst statement the verification
            gate left unverified, with the first such statement's reason.
    """

    history: RunHistory
    merged: tuple[MergedSignal, ...]
    code_signals: tuple[Signal, ...]
    risk: RiskAssessment | None = None
    scope: ScopeAssessment | None = None
    finance_signals: tuple[Signal, ...] = ()
    responding_signal_ids: tuple[str, ...] = ()
    unverified_signal_ids: Mapping[str, str] = field(default_factory=dict)

    @property
    def signals(self) -> tuple[Signal, ...]:
        """This run's Signals with their final IDs, in order."""
        return self.history.current_signals


def completed_part(agents: AgentRunSummary | None, name: str) -> AgentPartResult | None:
    """The step ``name`` of the run if it completed; None otherwise."""
    if agents is None:
        return None
    part = next((p for p in agents.parts if p.part == name), None)
    if part is None or part.status is not AgentPartStatus.COMPLETED:
        return None
    return part


def _records[M: ContractModel](snapshot: WeekSnapshot, name: str, model: type[M]) -> list[M]:
    result = snapshot.datasets.get(name)
    if result is None:
        return []
    return [record for record in result.valid if isinstance(record, model)]


def reopened_ids(snapshot: WeekSnapshot, config: ProgramConfig) -> frozenset[str]:
    """The Work Items code finds reopened this week; none without the Program or Work Items."""
    week = ComputeInputs(snapshot=snapshot, config=config)
    if week.missing(("program", "work_items")):
        return frozenset()
    program = week.record("program", Program)
    found = reopened_work_items(week.records("work_items", WorkItem), program.start_date)
    return frozenset(item.work_item_id for item in found)


def analyst_output[M: BaseModel](
    agents: AgentRunSummary | None, name: str, model: type[M]
) -> M | None:
    """The validated output of step ``name`` if it completed with a ``model``; else None."""
    part = completed_part(agents, name)
    if part is None or not isinstance(part.output, model):
        return None
    return part.output


@dataclass(frozen=True)
class _Outputs:
    risk: RiskAnalystOutput | None
    finance: FinanceAnalystOutput | None
    scope: ScopeAnalystOutput | None

    @classmethod
    def of(cls, agents: AgentRunSummary | None) -> _Outputs:
        return cls(
            risk=analyst_output(agents, RISK_PART, RiskAnalystOutput),
            finance=analyst_output(agents, FINANCE_PART, FinanceAnalystOutput),
            scope=analyst_output(agents, SCOPE_PART, ScopeAnalystOutput),
        )

    def of_source(self, source: SignalSource) -> AnalystOutput | None:
        """The output of the analyst behind ``source``; None for code or a failed step."""
        by_source: dict[SignalSource, AnalystOutput | None] = {
            SignalSource.RISK: self.risk,
            SignalSource.FINANCE: self.finance,
            SignalSource.SCOPE: self.scope,
        }
        return by_source.get(source)


def _risk(
    output: RiskAnalystOutput,
    snapshot: WeekSnapshot,
    config: ProgramConfig,
    computed: ComputeResult,
) -> RiskAssessment:
    return assess_risk_analyst_output(
        output,
        week=snapshot.week,
        matrix=config.risk_matrix,
        milestones={m.milestone_id: m for m in _records(snapshot, "milestones", Milestone)},
        registry=computed.registry,
        code_signals=computed.signals,
        dependencies={d.dependency_id: d for d in _records(snapshot, "dependencies", Dependency)},
    )


def _finance(output: FinanceAnalystOutput | None, week: int) -> tuple[Signal, ...]:
    if output is None:
        return ()
    proposals = finance_signal_proposals(output, week)
    return tuple(
        assign_signal_id(proposal, ordinal=index)
        for index, proposal in enumerate(proposals, start=1)
    )


_Said = tuple[_Key, tuple[Statement | SuspectedInjection, ...]]
"""An analyst Signal as its source raised it, and the statements (or reports) it rests on."""

_Reported = Mapping[SignalSource, tuple[ReportedInjectionSignal, ...]]
"""Each analyst source's Signals raised from its suspected injections."""


def _reported(
    outputs: _Outputs, own: Mapping[SignalSource, Sequence[Signal]], week: int
) -> dict[SignalSource, tuple[ReportedInjectionSignal, ...]]:
    """Each completed analyst's injection Signals, numbered after its own Signals."""
    found: dict[SignalSource, tuple[ReportedInjectionSignal, ...]] = {}
    for source, signals in own.items():
        output = outputs.of_source(source)
        if output is not None:
            found[source] = reported_injection_signals(output.suspected_injections, signals, week)
    return found


def _risk_entry_statements(entry: RaidEntryProposal) -> tuple[Statement, ...]:
    ratings = (entry.likelihood, entry.impact)
    return (entry.description, *(r.reason for r in ratings if r is not None))


def _keyed(
    source: SignalSource,
    signals: Iterable[Signal],
    statements: Iterable[tuple[Statement | SuspectedInjection, ...]],
) -> list[_Said]:
    return [
        ((source, signal.signal_id), said) for signal, said in zip(signals, statements, strict=True)
    ]


def _injections(source: SignalSource, reported: _Reported) -> list[_Said]:
    found = reported.get(source, ())
    return _keyed(source, (r.signal for r in found), (r.reports for r in found))


def _signal_statements(
    outputs: _Outputs,
    risk: RiskAssessment | None,
    scope: ScopeAssessment | None,
    finance: Sequence[Signal],
    reported: _Reported,
) -> list[_Said]:
    """Every analyst Signal with the statements it rests on, in merge order."""
    said: list[_Said] = []
    if risk is not None and outputs.risk is not None:
        entries = [e for e in outputs.risk.raid_entries if e.raid_type is RaidType.RISK]
        said += _keyed(
            SignalSource.RISK, (r.signal for r in risk.risks), map(_risk_entry_statements, entries)
        )
        said += _keyed(SignalSource.RISK, risk.signals, ((s.reason,) for s in outputs.risk.signals))
    said += _injections(SignalSource.RISK, reported)
    if outputs.finance is not None:
        said += _keyed(
            SignalSource.FINANCE, finance, ((s.reason,) for s in outputs.finance.signals)
        )
    said += _injections(SignalSource.FINANCE, reported)
    if scope is not None and outputs.scope is not None:
        said += _keyed(
            SignalSource.SCOPE,
            (c.signal for c in scope.cr_candidates),
            ((c.reason,) for c in scope.cr_candidates),
        )
        said += _keyed(
            SignalSource.SCOPE, scope.signals, ((s.reason,) for s in outputs.scope.signals)
        )
    said += _injections(SignalSource.SCOPE, reported)
    return said


_SOURCE_PARTS: Final[Mapping[SignalSource, str]] = {
    SignalSource.RISK: RISK_PART,
    SignalSource.FINANCE: FINANCE_PART,
    SignalSource.SCOPE: SCOPE_PART,
}
"""The agent step whose gate verdicts hold for each analyst source's statements."""


def _verdict(index: ClaimIndex, said: Statement | SuspectedInjection) -> str | None:
    if isinstance(said, SuspectedInjection):
        return index.injection(said)
    return index.statement(said)


def _answers_request(said: Statement | SuspectedInjection) -> bool:
    """Whether ``said`` responds to the DM's request; a suspected injection never does."""
    return isinstance(said, Statement) and said.answers_request


def _unverified(said: Iterable[_Said], agents: AgentRunSummary | None) -> dict[_Key, str]:
    """Each analyst Signal resting on an unverified statement of its own source's step."""
    indexes: dict[SignalSource, ClaimIndex] = {
        source: unverified_index(completed_part(agents, part))
        for source, part in _SOURCE_PARTS.items()
    }
    found: dict[_Key, str] = {}
    for key, statements in said:
        index = indexes[key[0]]
        reason = next((r for s in statements if (r := _verdict(index, s)) is not None), None)
        if reason is not None:
            found[key] = reason
    return found


def _final_ids(merged: Sequence[MergedSignal], current: Sequence[Signal]) -> dict[_Key, str]:
    return {
        (member.source, member.signal.signal_id): final.signal_id
        for entry, final in zip(merged, current, strict=True)
        for member in entry.members
    }


def _re_id(
    signals: Iterable[Signal], source: SignalSource, ids: Mapping[_Key, str]
) -> tuple[Signal, ...]:
    return tuple(
        signal.model_copy(update={"signal_id": ids[(source, signal.signal_id)]})
        for signal in signals
    )


def _re_id_risk(risk: RiskAssessment, ids: Mapping[_Key, str]) -> RiskAssessment:
    risks = []
    for assessed in risk.risks:
        final = ids[(SignalSource.RISK, assessed.signal.signal_id)]
        signal = assessed.signal.model_copy(update={"signal_id": final})
        risks.append(replace(assessed, risk_id=final, signal=signal))
    signals = _re_id(risk.signals, SignalSource.RISK, ids)
    return replace(risk, risks=tuple(risks), signals=signals)


def _re_id_scope(scope: ScopeAssessment, ids: Mapping[_Key, str]) -> ScopeAssessment:
    candidates = []
    for candidate in scope.cr_candidates:
        final = ids[(SignalSource.SCOPE, candidate.signal.signal_id)]
        signal = candidate.signal.model_copy(update={"signal_id": final})
        candidates.append(replace(candidate, cr_candidate_id=final, signal=signal))
    signals = _re_id(scope.signals, SignalSource.SCOPE, ids)
    return replace(scope, cr_candidates=tuple(candidates), signals=signals)


def build_run_signals(  # noqa: PLR0913  # the run's inputs, each a keyword
    *,
    snapshot: WeekSnapshot,
    config: ProgramConfig,
    computed: ComputeResult,
    agents: AgentRunSummary | None,
    previous: PreviousWeek | None,
    request: str | None,
) -> RunSignals:
    """Merge the run's code and analyst Signals and give every one its final ID.

    Code-led merged Signals claim open Signals of the previous final week first. Responding
    Signals are listed only when the run carries a DM ``request``.

    Raises:
        ValueError: If a Signal ID would need an ordinal above 999.
    """
    outputs = _Outputs.of(agents)
    risk = None if outputs.risk is None else _risk(outputs.risk, snapshot, config, computed)
    scope = (
        None
        if outputs.scope is None
        else assess_scope_analyst_output(
            outputs.scope,
            week=snapshot.week,
            reopened_ids=reopened_ids(snapshot, config),
            first_ordinal=1,
        )
    )
    finance = _finance(outputs.finance, snapshot.week)
    own: dict[SignalSource, Sequence[Signal]] = {
        SignalSource.RISK: () if risk is None else risk.all_signals,
        SignalSource.FINANCE: finance,
        SignalSource.SCOPE: () if scope is None else scope.all_signals,
    }
    reported = _reported(outputs, own, snapshot.week)
    merged = merge_signals(
        {SignalSource.CODE: computed.signals}
        | {
            source: (*signals, *(r.signal for r in reported.get(source, ())))
            for source, signals in own.items()
        }
    )
    code_led = sum(entry.sources[0] is SignalSource.CODE for entry in merged)
    history = continue_signals([entry.signal for entry in merged], previous, first_claim=code_led)
    current = history.current_signals
    ids = _final_ids(merged, current)
    said = _signal_statements(outputs, risk, scope, finance, reported)
    flagged = [key for key, st in said if any(map(_answers_request, st))]
    if request is None:
        flagged = []
    responding = (ids[key] for key in flagged)
    unverified: dict[str, str] = {}
    for key, reason in _unverified(said, agents).items():
        unverified.setdefault(ids[key], reason)
    final = tuple(
        replace(entry, signal=signal) for entry, signal in zip(merged, current, strict=True)
    )
    return RunSignals(
        history=history,
        merged=final,
        code_signals=tuple(e.signal for e in final if e.sources[0] is SignalSource.CODE),
        risk=None if risk is None else _re_id_risk(risk, ids),
        scope=None if scope is None else _re_id_scope(scope, ids),
        finance_signals=_re_id(finance, SignalSource.FINANCE, ids),
        responding_signal_ids=tuple(dict.fromkeys(responding)),
        unverified_signal_ids=unverified,
    )


def run_signals_of(inputs: ReportInputs) -> RunSignals:
    """The run's Signals: those stored with the inputs, or built from them."""
    if inputs.run_signals is not None:
        return inputs.run_signals
    return build_run_signals(
        snapshot=inputs.snapshot,
        config=inputs.config,
        computed=inputs.computed,
        agents=inputs.agents,
        previous=inputs.history.previous,
        request=inputs.record.request,
    )
