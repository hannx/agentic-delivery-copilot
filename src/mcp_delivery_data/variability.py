"""Whether another seed gives the same kinds of storylines with different data (FR-1, Story 1.8).

A seed is profiled from its generated Program and answer key; two profiles are then compared.
The comparison lists every way the other seed fails to vary from the development seed, so a
failure names what is shared. Story 7.2 runs the same comparison on the held-out seed.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal

from delivery_contracts.answer_key import (
    AnswerKey,
    DataDefectType,
    ExpectedCRCandidate,
    ExpectedIssue,
    ExpectedRisk,
    ExpectedSignal,
)
from mcp_delivery_data.snapshots import GeneratedProgram
from mcp_delivery_data.storylines import (
    bank_gateway,
    finance_bugs,
    item_master,
    master_data_readiness,
    scope_creep,
    tax_api,
)

MIN_DIFFERENT_START_WEEKS = 4
"""At least this many of the six storyline start weeks differ from the development seed."""
MAX_SHARED_NAMES = 3
"""At most this many person display names are shared with the development seed."""

PROGRAM_SCOPE_ID = "PRG-ERP"
"""The EVM scope of the whole Program in the answer key's finance figures."""

STORYLINE_TYPES: tuple[tuple[str, str], ...] = tuple(
    (module.STORYLINE_ID, module.NAME)
    for module in (
        bank_gateway,
        master_data_readiness,
        scope_creep,
        finance_bugs,
        item_master,
        tax_api,
    )
)
"""The Phase 1 storyline types (ID, name), in script order."""


class MissingProgramFiguresError(ValueError):
    """The answer key's final week lacks the Program finance figures a profile needs."""


@dataclass(frozen=True)
class SeedProfile:
    """What must vary between seeds, and what must be the same kind, for one generated seed."""

    seed: int
    storyline_types: tuple[tuple[str, str], ...]
    start_weeks: Mapping[str, int]
    storyline_work_items: Mapping[str, frozenset[str]]
    defect_work_items: Mapping[DataDefectType, frozenset[str]]
    person_names: frozenset[str]
    figures: Mapping[str, Decimal]


def _storyline_work_items(key: AnswerKey) -> dict[str, frozenset[str]]:
    """Work Item anchors of every storyline's expected findings, over all weeks."""
    found: dict[str, set[str]] = {storyline.storyline_id: set() for storyline in key.storylines}
    for weekly in key.weeks:
        findings: tuple[
            ExpectedSignal | ExpectedRisk | ExpectedIssue | ExpectedCRCandidate, ...
        ] = (*weekly.signals, *weekly.risks, *weekly.issues, *weekly.cr_candidates)
        for item in findings:
            if item.storyline_id is not None:
                found.setdefault(item.storyline_id, set()).update(item.anchors.work_item_ids)
    return {storyline_id: frozenset(ids) for storyline_id, ids in found.items()}


def _defect_work_items(key: AnswerKey) -> dict[DataDefectType, frozenset[str]]:
    """Work Item IDs of each data defect type in the final week's answer key."""
    found: dict[DataDefectType, set[str]] = {}
    for defect in key.weeks[-1].data_defects:
        found.setdefault(defect.defect_type, set()).update(defect.work_item_ids)
    return {defect_type: frozenset(ids) for defect_type, ids in found.items()}


def _program_budget_at_completion(key: AnswerKey) -> Decimal:
    """The Program's budget at completion in the final week's finance figures."""
    finance = key.weeks[-1].finance
    if finance is None:
        msg = "the final answer-key week has no finance figures"
        raise MissingProgramFiguresError(msg)
    for figures in finance.evm:
        if figures.scope_id == PROGRAM_SCOPE_ID:
            return figures.budget_at_completion
    msg = f"the final answer-key week has no EVM figures for {PROGRAM_SCOPE_ID}"
    raise MissingProgramFiguresError(msg)


def profile_seed(program: GeneratedProgram, key: AnswerKey) -> SeedProfile:
    """Profile a generated Program and its answer key for the variability comparison.

    Raises:
        MissingProgramFiguresError: If the final week lacks the Program's finance figures.
    """
    contract = program.finance.contract
    return SeedProfile(
        seed=program.seed,
        storyline_types=tuple((s.storyline_id, s.name) for s in key.storylines),
        start_weeks={s.storyline_id: s.start_week for s in key.storylines},
        storyline_work_items=_storyline_work_items(key),
        defect_work_items=_defect_work_items(key),
        person_names=frozenset(person.display_name for person in program.structure.people),
        figures={
            "contract value": contract.contract_value,
            "planned margin": contract.planned_margin,
            "contingency reserve": program.finance.contingency_reserve.amount,
            "budget at completion": _program_budget_at_completion(key),
        },
    )


def missing_kinds(profile: SeedProfile) -> tuple[str, ...]:
    """Reasons a profile lacks a Phase 1 storyline or data defect type; empty when complete."""
    present = set(profile.storyline_types)
    reasons = [
        f"missing storyline {sid} {name}"
        for sid, name in STORYLINE_TYPES
        if (sid, name) not in present
    ]
    reasons += [
        f"unexpected storyline {sid} {name}"
        for sid, name in profile.storyline_types
        if (sid, name) not in STORYLINE_TYPES
    ]
    reasons += [
        f"missing defect type {defect.value}"
        for defect in DataDefectType
        if defect not in profile.defect_work_items
    ]
    return tuple(reasons)


def _shared_ids(label: str, dev: frozenset[str], other: frozenset[str]) -> list[str]:
    shared = sorted(dev & other)
    if not shared:
        return []
    return [f"{label} shares Work Item IDs with the development seed: {', '.join(shared)}"]


def _id_problems(dev: SeedProfile, other: SeedProfile) -> list[str]:
    problems: list[str] = []
    for storyline_id, ids in sorted(other.storyline_work_items.items()):
        problems += _shared_ids(
            storyline_id, dev.storyline_work_items.get(storyline_id, frozenset()), ids
        )
    for defect in DataDefectType:
        problems += _shared_ids(
            defect.value,
            dev.defect_work_items.get(defect, frozenset()),
            other.defect_work_items.get(defect, frozenset()),
        )
    return problems


def variation_problems(dev: SeedProfile, other: SeedProfile) -> tuple[str, ...]:
    """Every way ``other`` fails to vary from the development seed ``dev``; empty = varies enough.

    Both must have every storyline and defect type; at most ``MAX_SHARED_NAMES`` person names
    are shared; no storyline or defect type shares a Work Item ID with its counterpart; every
    key figure differs; and at least ``MIN_DIFFERENT_START_WEEKS`` start weeks differ.
    """
    profiles = (other,) if other is dev else (other, dev)
    problems = [
        f"seed {profile.seed}: {reason}"
        for profile in profiles
        for reason in missing_kinds(profile)
    ]
    shared_names = len(dev.person_names & other.person_names)
    if shared_names > MAX_SHARED_NAMES:
        problems.append(
            f"{shared_names} of {len(other.person_names)} person display names are shared"
        )
    problems += _id_problems(dev, other)
    problems += [
        f"same {name} as the development seed: {value}"
        for name, value in other.figures.items()
        if dev.figures.get(name) == value
    ]
    common = other.start_weeks.keys() & dev.start_weeks.keys()
    different = sum(1 for sid in common if dev.start_weeks[sid] != other.start_weeks[sid])
    if different < MIN_DIFFERENT_START_WEEKS:
        problems.append(
            f"only {different} of {len(common)} storyline start weeks differ "
            f"(at least {MIN_DIFFERENT_START_WEEKS} needed)"
        )
    return tuple(problems)
