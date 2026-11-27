"""Context data in generated snapshots: Master Data, SKUs, UAT map, Assumptions, Dependencies."""

from __future__ import annotations

import json
import random
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import validate_records
from delivery_contracts.context import (
    Assumption,
    AssumptionStatus,
    CleansingStatus,
    Dependency,
    MasterDataTable,
    ReadinessStatus,
    Sku,
    UatScenario,
)
from delivery_contracts.work_items import WorkItem
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.context_data import (
    CONTEXT_FILES,
    UnknownOwnerRoleError,
    link_dependencies,
    plan_context,
)
from mcp_delivery_data.generator import (
    DEFAULT_START_DATE,
    SNAPSHOT_FILES,
    GeneratedProgram,
    build_program,
    snapshot,
    write_program,
)
from mcp_delivery_data.master_data import ITEM_MASTER_ID, READY_BY_WEEK
from mcp_delivery_data.structure import build_structure
from mcp_delivery_data.work_items import plan_work_items

CLOCK = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
WEEKS = range(1, 11)
CONTEXT_MODELS: dict[str, tuple[type[ContractModel], str]] = {
    "master_data_tables": (MasterDataTable, "table_id"),
    "skus": (Sku, "sku_id"),
    "uat_scenarios": (UatScenario, "scenario_id"),
    "assumptions": (Assumption, "assumption_id"),
    "dependencies": (Dependency, "dependency_id"),
}
COUNTS = {
    "master_data_tables": 18,
    "skus": 40,
    "uat_scenarios": 60,
    "assumptions": 8,
    "dependencies": 10,
}


def _rng(seed: int) -> random.Random:
    """Return a seeded random source; reproducible test data, not cryptography."""
    return random.Random(seed)  # noqa: S311


def _build(seed: int) -> GeneratedProgram:
    return build_program(seed, CLOCK, _rng(seed))


@pytest.fixture(scope="module")
def generated() -> GeneratedProgram:
    return _build(7)


@pytest.fixture(scope="module")
def written(generated: GeneratedProgram, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_program(generated, tmp_path_factory.mktemp("context"))


def _load(root: Path, week: int, name: str) -> Any:
    return json.loads((root / f"week-{week:02d}" / f"{name}.json").read_text())


def _records[M: ContractModel](root: Path, week: int, name: str, model: type[M]) -> list[M]:
    return [model.model_validate(raw) for raw in _load(root, week, name)]


def _independent_pareto(scenarios: list[UatScenario]) -> list[str]:
    """Pareto set computed here, independently: rank by primary count, take until >= 80%."""
    counts = Counter(s.primary_blocking_sku_id for s in scenarios if s.blocking_sku_ids)
    total = sum(counts.values())
    ranked = sorted(counts.items(), key=lambda pair: (-pair[1], pair[0]))
    chosen: list[str] = []
    covered = 0
    for sku_id, count in ranked:
        if 5 * covered >= 4 * total:
            break
        chosen.append(str(sku_id))
        covered += count
    return chosen


def test_snapshot_files_include_the_context_files() -> None:
    assert set(CONTEXT_FILES) == set(COUNTS)
    assert set(CONTEXT_FILES) <= set(SNAPSHOT_FILES)
    assert len(SNAPSHOT_FILES) == len(set(SNAPSHOT_FILES))


@pytest.mark.parametrize("week", WEEKS)
def test_every_week_has_valid_sorted_context_records(written: Path, week: int) -> None:
    for name, (model, key) in CONTEXT_MODELS.items():
        raw = _load(written, week, name)
        assert len(raw) == COUNTS[name], name
        result = validate_records(model, raw, source=name)
        assert result.quarantined_count == 0, name
        ids = [record[key] for record in raw]
        assert ids == sorted(ids), name
    tables = _records(written, week, "master_data_tables", MasterDataTable)
    assert sum(table.critical for table in tables) == 14


def test_readiness_never_falls_and_status_matches(written: Path) -> None:
    previous: dict[str, Decimal] = {}
    for week in WEEKS:
        skus = _records(written, week, "skus", Sku)
        for table in _records(written, week, "master_data_tables", MasterDataTable):
            pct = table.readiness_pct
            assert pct == pct.to_integral_value()
            assert pct >= previous.get(table.table_id, Decimal(0))
            previous[table.table_id] = pct
            if table.table_id == ITEM_MASTER_ID:
                cleansed = sum(s.cleansing_status is CleansingStatus.CLEANSED for s in skus)
                assert pct == Decimal(100 * cleansed // len(skus))
                started = any(s.cleansing_status is not CleansingStatus.NOT_STARTED for s in skus)
                if not started:
                    assert table.readiness_status is ReadinessStatus.NOT_STARTED
                elif pct == 100:
                    assert table.readiness_status is ReadinessStatus.READY
                else:
                    assert table.readiness_status is ReadinessStatus.IN_PROGRESS
                assert all(s.table_id == ITEM_MASTER_ID for s in skus)
                continue
            expected = (
                ReadinessStatus.NOT_STARTED
                if pct == 0
                else ReadinessStatus.READY
                if pct == 100
                else ReadinessStatus.IN_PROGRESS
            )
            assert table.readiness_status is expected


def test_assumption_histories_cover_weeks_one_to_n(written: Path) -> None:
    for week in WEEKS:
        for assumption in _records(written, week, "assumptions", Assumption):
            weeks = [entry.week for entry in assumption.status_by_week]
            assert weeks == list(range(1, week + 1))


def test_owner_roles_are_held_in_the_program(written: Path) -> None:
    roles = {person["role"] for person in _load(written, 10, "people")}
    for name in ("master_data_tables", "assumptions", "dependencies"):
        for record in _load(written, 10, name):
            assert record["owner_role"] in roles, (name, record["owner_role"])


@pytest.mark.parametrize("week", WEEKS)
def test_dependencies_link_week_one_work_items_both_ways(written: Path, week: int) -> None:
    week_one = {item["work_item_id"] for item in _load(written, 1, "work_items")}
    dependencies = _records(written, week, "dependencies", Dependency)
    naming: dict[str, set[str]] = {}
    for dependency in dependencies:
        assert set(dependency.work_item_ids) <= week_one
        for work_item_id in dependency.work_item_ids:
            naming.setdefault(work_item_id, set()).add(dependency.dependency_id)
    for item in _records(written, week, "work_items", WorkItem):
        assert set(item.dependency_ids) == naming.get(item.work_item_id, set())
        assert list(item.dependency_ids) == sorted(item.dependency_ids)


def test_each_blocked_scenario_has_exactly_one_primary_blocker(written: Path) -> None:
    for scenario in _records(written, 10, "uat_scenarios", UatScenario):
        if scenario.blocking_sku_ids:
            assert scenario.primary_blocking_sku_id in scenario.blocking_sku_ids
        else:
            assert scenario.primary_blocking_sku_id is None


def test_uat_map_is_static_across_weeks(written: Path) -> None:
    first = _load(written, 1, "uat_scenarios")
    assert all(_load(written, week, "uat_scenarios") == first for week in WEEKS)


def test_follow_up_answer_matches_an_independent_pareto(
    generated: GeneratedProgram, written: Path
) -> None:
    scenarios = _records(written, 10, "uat_scenarios", UatScenario)
    answer = generated.context.follow_up
    assert list(answer.pareto_sku_ids) == _independent_pareto(scenarios)
    blocked = [s for s in scenarios if s.blocking_sku_ids]
    counts = Counter(s.primary_blocking_sku_id for s in blocked)
    covered = sum(counts[sku_id] for sku_id in answer.pareto_sku_ids)
    assert covered * 100 >= len(blocked) * 80
    without_last = covered - counts[answer.pareto_sku_ids[-1]]
    assert without_last * 100 < len(blocked) * 80


def test_answer_key_never_reaches_the_data_folder(
    generated: GeneratedProgram, written: Path
) -> None:
    question = generated.context.follow_up.question
    for path in written.rglob("*.json"):
        assert question not in path.read_text(), path
        assert "pareto" not in path.read_text().lower(), path


def test_context_text_is_fictional(
    written: Path, find_denylisted: Callable[[str], list[str]]
) -> None:
    for week in WEEKS:
        for name in CONTEXT_FILES:
            text = (written / f"week-{week:02d}" / f"{name}.json").read_text()
            assert find_denylisted(text) == [], (week, name)


def test_link_dependencies_leaves_unnamed_work_items_alone(generated: GeneratedProgram) -> None:
    view = snapshot(generated, 1)
    unlinked = tuple(item.model_copy(update={"dependency_ids": ()}) for item in view.work_items)
    assert link_dependencies(unlinked, ()) == unlinked
    assert link_dependencies(unlinked, view.context.dependencies) == view.work_items


def test_different_seed_gives_different_skus_and_pareto_set(
    generated: GeneratedProgram, written: Path, tmp_path: Path
) -> None:
    other = _build(8)
    other_root = write_program(other, tmp_path)
    first_ids = [s["sku_id"] for s in _load(written, 10, "skus")]
    other_ids = [s["sku_id"] for s in _load(other_root, 10, "skus")]
    assert first_ids != other_ids
    assert other.context.follow_up.pareto_sku_ids != generated.context.follow_up.pareto_sku_ids
    for week in WEEKS:
        for name, (model, _) in CONTEXT_MODELS.items():
            result = validate_records(model, _load(other_root, week, name), source=name)
            assert result.quarantined_count == 0
    scenarios = _records(other_root, 10, "uat_scenarios", UatScenario)
    assert list(other.context.follow_up.pareto_sku_ids) == _independent_pareto(scenarios)


def test_plan_refuses_owner_roles_nobody_holds(generated: GeneratedProgram) -> None:
    structure = replace(
        generated.structure,
        people=tuple(p for p in generated.structure.people if p.role != "UAT Coordinator"),
    )
    with pytest.raises(UnknownOwnerRoleError, match="UAT Coordinator"):
        plan_context(
            structure,
            generated.calendar,
            generated.work_item_plans,
            generated.milestone_plans,
            _rng(7),
        )


def test_asm_01_is_open_until_week_six_then_invalidated(written: Path) -> None:
    """SL-2 plants ASM-01: critical tables are never all Ready, so it is Invalidated in week 7."""
    for week in WEEKS:
        tables = _records(written, week, "master_data_tables", MasterDataTable)
        assert not all(t.readiness_status is ReadinessStatus.READY for t in tables if t.critical), (
            week
        )
    asm_01 = next(
        a for a in _records(written, 10, "assumptions", Assumption) if a.assumption_id == "ASM-01"
    )
    for entry in asm_01.status_by_week:
        expected = (
            AssumptionStatus.OPEN if entry.week <= READY_BY_WEEK else AssumptionStatus.INVALIDATED
        )
        assert entry.status is expected, entry.week


def test_context_draws_leave_story_1_3_draws_unchanged(generated: GeneratedProgram) -> None:
    """Base plans equal the generator's, except the Work Items the storyline plan touched."""
    rng = _rng(7)
    calendar = ProgramCalendar.from_clock(CLOCK)
    structure = build_structure(calendar, rng)
    plans = plan_work_items(structure, calendar, rng)
    assert structure == generated.structure
    storylines = generated.storylines
    final = {p.work_item_id: p for p in generated.work_item_plans}
    untouched = [p for p in plans if p.work_item_id not in storylines.touched_ids]
    assert len(untouched) > len(plans) / 2
    for plan in untouched:
        new_id = storylines.id_map[plan.work_item_id]
        assert final[new_id] == replace(plan, work_item_id=new_id)
