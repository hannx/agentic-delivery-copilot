"""Another seed gives the same kinds of storylines with different data; no held-out data is tracked.

Throwaway seeds are built in memory here and never written to the repository (owner decision
D4): the held-out seed is chosen, generated and committed only at prompt freeze (Story 7.2).
"""

from __future__ import annotations

import functools
import random
import re
import subprocess
from dataclasses import replace
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.answer_key import AnswerKey, DataDefectType
from mcp_delivery_data.answer_key_writer import build_answer_key
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.generator import (
    DEFAULT_ANSWER_KEY_OUT,
    DEFAULT_OUT,
    DEFAULT_START_DATE,
    GeneratedProgram,
    build_program,
)
from mcp_delivery_data.variability import (
    MAX_SHARED_NAMES,
    MIN_DIFFERENT_START_WEEKS,
    MissingProgramFiguresError,
    SeedProfile,
    missing_kinds,
    profile_seed,
    variation_problems,
)

CLOCK = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
DEVELOPMENT_SEED = 42
THROWAWAY_SEEDS = (3, 5, 9, 11, 13)
"""Fixed for reproducibility; visible in the repository, so never the held-out seed."""
SAMPLE_SEEDS = range(0, 1500, 25)
MIN_SAMPLE_PASS_SHARE = Decimal("0.5")
"""At least half of the sampled seeds vary enough from the development seed (40 of 60 seen).

The start-week rule holds for only about 60% of seeds, so the throwaway seeds are picked from
passing seeds; this floor shows passing is common, not a hand-picked outlier.
"""
STORYLINE_IDS = tuple(f"SL-{number}" for number in range(1, 7))
SCRIPT_NAMES = {
    "SL-1": "Bank Gateway overrun (Integrations)",
    "SL-2": "Master Data readiness: 6 of 14 critical tables",
    "SL-3": "Scope Creep: three new reports and a reopened Work Item",
    "SL-4": "Finance: 12 open bugs, 10 of them cosmetic",
    "SL-5": "Item Master risk to Mock Cutover",
    "SL-6": "Tax API misattribution trap",
}


@functools.cache
def _build(seed: int) -> tuple[GeneratedProgram, AnswerKey]:
    # Seeded, reproducible test data; not cryptography.
    program = build_program(seed, CLOCK, random.Random(seed))  # noqa: S311
    return program, build_answer_key(program)


def _profile(seed: int) -> SeedProfile:
    return profile_seed(*_build(seed))


@pytest.fixture(scope="module")
def development() -> SeedProfile:
    return _profile(DEVELOPMENT_SEED)


# --- The comparison on hand-built profiles ----------------------------------------------------


def _hand_profile(seed: int, offset: int) -> SeedProfile:
    """A profile whose names, IDs, figures and weeks are all shifted by ``offset``."""
    return SeedProfile(
        seed=seed,
        storyline_types=tuple(SCRIPT_NAMES.items()),
        start_weeks={sid: 2 + (index + offset) % 3 for index, sid in enumerate(STORYLINE_IDS)},
        storyline_work_items={
            sid: frozenset() if sid == "SL-2" else frozenset({f"WI-{offset}{index}"})
            for index, sid in enumerate(STORYLINE_IDS)
        },
        defect_work_items={
            defect: frozenset()
            if defect is DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN
            else frozenset({f"WI-{offset}9{index}"})
            for index, defect in enumerate(DataDefectType)
        },
        person_names=frozenset(f"Person {offset}-{number}" for number in range(30)),
        figures={
            "contract value": Decimal(1000 + offset),
            "planned margin": Decimal(200 + offset),
            "contingency reserve": Decimal(70 + offset),
            "budget at completion": Decimal(700 + offset),
        },
    )


def test_thresholds_are_the_story_values() -> None:
    assert MIN_DIFFERENT_START_WEEKS == 4
    assert MAX_SHARED_NAMES == 3


def test_profiles_that_differ_everywhere_have_no_problems() -> None:
    assert variation_problems(_hand_profile(1, 1), _hand_profile(2, 2)) == ()


def test_same_profile_names_everything_it_shares() -> None:
    profile = _hand_profile(1, 1)
    problems = "\n".join(variation_problems(profile, profile))
    assert "30 of 30 person display names" in problems
    for storyline_id in ("SL-1", "SL-3", "SL-4", "SL-5", "SL-6"):
        assert f"{storyline_id} shares Work Item IDs" in problems
    assert "SL-2 shares" not in problems
    for defect in DataDefectType:
        shares = f"{defect.value} shares Work Item IDs" in problems
        assert shares is (defect is not DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN)
    for figure in ("contract value", "planned margin", "contingency reserve"):
        assert f"same {figure}" in problems
    assert "same budget at completion" in problems
    assert "only 0 of 6 storyline start weeks differ" in problems


def test_four_shared_names_is_one_too_many() -> None:
    dev = _hand_profile(1, 1)
    other = _hand_profile(2, 2)
    dev_names = sorted(dev.person_names)
    other_names = sorted(other.person_names)
    three = replace(other, person_names=frozenset([*dev_names[:3], *other_names[3:]]))
    four = replace(other, person_names=frozenset([*dev_names[:4], *other_names[4:]]))
    assert variation_problems(dev, three) == ()
    assert variation_problems(dev, four) == ("4 of 30 person display names are shared",)


def test_three_different_start_weeks_are_too_few() -> None:
    dev = _hand_profile(1, 1)
    other = _hand_profile(2, 2)
    weeks = dict(other.start_weeks)
    for storyline_id in ("SL-1", "SL-2", "SL-3"):
        weeks[storyline_id] = dev.start_weeks[storyline_id]
    assert variation_problems(dev, replace(other, start_weeks=weeks)) == (
        "only 3 of 6 storyline start weeks differ (at least 4 needed)",
    )


def test_a_shared_id_names_the_storyline_and_the_id() -> None:
    dev = _hand_profile(1, 1)
    other = _hand_profile(2, 2)
    work_items = dict(other.storyline_work_items)
    work_items["SL-5"] = frozenset({"WI-14", "INT-1"})
    assert variation_problems(dev, replace(other, storyline_work_items=work_items)) == (
        "SL-5 shares Work Item IDs with the development seed: WI-14",
    )


def test_a_missing_storyline_is_named() -> None:
    profile = _hand_profile(1, 1)
    without = replace(profile, storyline_types=profile.storyline_types[:-1])
    assert missing_kinds(profile) == ()
    assert missing_kinds(without) == ("missing storyline SL-6 Tax API misattribution trap",)


def test_a_wrongly_named_storyline_is_named() -> None:
    profile = _hand_profile(1, 1)
    renamed = replace(profile, storyline_types=(("SL-1", "Something else"),))
    reasons = missing_kinds(renamed)
    assert "missing storyline SL-1 Bank Gateway overrun (Integrations)" in reasons
    assert "unexpected storyline SL-1 Something else" in reasons


def test_a_missing_defect_type_is_named() -> None:
    profile = _hand_profile(1, 1)
    defects = dict(profile.defect_work_items)
    del defects[DataDefectType.HOURS_AFTER_CLOSE]
    assert missing_kinds(replace(profile, defect_work_items=defects)) == (
        "missing defect type Hours after close",
    )


def test_missing_kinds_on_either_side_are_problems() -> None:
    dev = _hand_profile(1, 1)
    other = _hand_profile(2, 2)
    without = replace(other, storyline_types=other.storyline_types[1:])
    assert variation_problems(dev, without) == (
        "seed 2: missing storyline SL-1 Bank Gateway overrun (Integrations)",
    )
    assert variation_problems(without, dev) == (
        "seed 2: missing storyline SL-1 Bank Gateway overrun (Integrations)",
    )


def test_a_different_dev_profile_with_the_same_seed_is_still_checked() -> None:
    dev = _hand_profile(1, 1)
    dev = replace(dev, storyline_types=dev.storyline_types[:-1])
    other = _hand_profile(1, 2)
    assert variation_problems(dev, other) == (
        "seed 1: missing storyline SL-6 Tax API misattribution trap",
    )


def test_a_profile_missing_a_storyline_against_itself_reports_it_once() -> None:
    profile = _hand_profile(1, 1)
    without = replace(profile, storyline_types=profile.storyline_types[:-1])
    problems = variation_problems(without, without)
    assert sum("missing storyline" in problem for problem in problems) == 1


def test_a_storyline_missing_from_dev_does_not_count_as_a_different_week() -> None:
    dev = _hand_profile(1, 1)
    other = _hand_profile(2, 2)
    weeks = dict(other.start_weeks)
    for storyline_id in ("SL-2", "SL-3"):
        weeks[storyline_id] = dev.start_weeks[storyline_id]
    dev_weeks = {sid: week for sid, week in dev.start_weeks.items() if sid != "SL-1"}
    assert variation_problems(
        replace(dev, start_weeks=dev_weeks), replace(other, start_weeks=weeks)
    ) == ("only 3 of 5 storyline start weeks differ (at least 4 needed)",)


# --- The development seed against throwaway seeds ---------------------------------------------


def test_development_profile_reads_the_program_and_answer_key(development: SeedProfile) -> None:
    program, key = _build(DEVELOPMENT_SEED)
    assert development.seed == DEVELOPMENT_SEED
    assert development.person_names == {p.display_name for p in program.structure.people}
    assert development.start_weeks == {s.storyline_id: s.start_week for s in key.storylines}
    assert development.figures["contract value"] == program.finance.contract.contract_value
    assert development.figures["planned margin"] == program.finance.contract.planned_margin
    assert development.figures["contingency reserve"] == program.finance.contingency_reserve.amount
    final = key.weeks[-1].finance
    assert final is not None
    (program_evm,) = [figures for figures in final.evm if figures.scope_id == "PRG-ERP"]
    assert development.figures["budget at completion"] == program_evm.budget_at_completion
    bank = program.storylines.bank_gateway
    assert development.storyline_work_items["SL-1"] == set(bank.work_item_ids)
    assert development.storyline_work_items["SL-2"] == set()
    assert development.storyline_work_items["SL-4"]  # anchored in weeks before the final one
    defects = program.storylines.defects
    assert development.defect_work_items[DataDefectType.MISSING_ESTIMATE] == {
        defects.missing_estimate_id
    }


def test_profile_needs_the_final_program_budget() -> None:
    program, key = _build(DEVELOPMENT_SEED)
    final = key.weeks[-1]
    assert final.finance is not None
    no_finance = key.model_copy(
        update={"weeks": (*key.weeks[:-1], final.model_copy(update={"finance": None}))}
    )
    workstreams_only = final.finance.model_copy(
        update={"evm": tuple(f for f in final.finance.evm if f.scope_id != "PRG-ERP")}
    )
    no_program = key.model_copy(
        update={"weeks": (*key.weeks[:-1], final.model_copy(update={"finance": workstreams_only}))}
    )
    with pytest.raises(MissingProgramFiguresError, match="no finance figures"):
        profile_seed(program, no_finance)
    with pytest.raises(MissingProgramFiguresError, match="no EVM figures for PRG-ERP"):
        profile_seed(program, no_program)


def test_development_seed_against_itself_shares_everything(development: SeedProfile) -> None:
    problems = variation_problems(development, development)
    assert len(problems) == 1 + 5 + 5 + 4 + 1  # names, storylines, defects, figures, weeks
    storylines = ("SL-1", "SL-3", "SL-4", "SL-5", "SL-6")
    defects = [
        d.value for d in DataDefectType if d is not DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN
    ]
    kinds = {
        "names": sum("person display names are shared" in p for p in problems),
        "storylines": sum(p.startswith(tuple(f"{s} shares" for s in storylines)) for p in problems),
        "defects": sum(p.startswith(tuple(f"{d} shares" for d in defects)) for p in problems),
        "figures": sum(p.startswith("same ") for p in problems),
        "weeks": sum("storyline start weeks differ" in p for p in problems),
    }
    assert kinds == {"names": 1, "storylines": 5, "defects": 5, "figures": 4, "weeks": 1}


def test_development_seed_has_every_kind(development: SeedProfile) -> None:
    assert missing_kinds(development) == ()


@pytest.mark.parametrize("seed", THROWAWAY_SEEDS)
def test_throwaway_seed_varies_enough(development: SeedProfile, seed: int) -> None:
    other = _profile(seed)
    assert missing_kinds(other) == ()
    assert variation_problems(development, other) == ()


@pytest.mark.parametrize("seed", THROWAWAY_SEEDS)
def test_answer_key_storyline_types_match(seed: int) -> None:
    _, dev_key = _build(DEVELOPMENT_SEED)
    _, other_key = _build(seed)
    dev_types = [(s.storyline_id, s.name) for s in dev_key.storylines]
    other_types = [(s.storyline_id, s.name) for s in other_key.storylines]
    assert other_types == dev_types == list(SCRIPT_NAMES.items())


def test_start_weeks_vary_over_the_seed_sample(development: SeedProfile) -> None:
    """The weeks are drawn per seed, so the throwaway seeds are not hand-picked outliers."""
    weeks: dict[str, set[int]] = {storyline_id: set() for storyline_id in STORYLINE_IDS}
    incomplete: dict[int, tuple[str, ...]] = {}
    compared = passing = 0
    for seed in SAMPLE_SEEDS:
        profile = _profile(seed)
        if reasons := missing_kinds(profile):
            incomplete[seed] = reasons
        for storyline_id, week in profile.start_weeks.items():
            weeks[storyline_id].add(week)
        if seed != DEVELOPMENT_SEED:
            compared += 1
            passing += not variation_problems(development, profile)
    assert incomplete == {}
    assert passing >= MIN_SAMPLE_PASS_SHARE * compared
    assert {sid: len(seen) >= 2 for sid, seen in weeks.items()} == dict.fromkeys(
        STORYLINE_IDS, True
    )


# --- No held-out data is tracked (owner decision D4) ------------------------------------------

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_ROOTS = tuple(
    f"{folder.relative_to(REPO_ROOT).as_posix()}/"
    for folder in (DEFAULT_OUT, DEFAULT_ANSWER_KEY_OUT, REPO_ROOT / "data" / "synthetic")
)
"""Folders that hold generated data or answer keys, one sub-folder per seed."""
PLANNING_ROOTS = ("_bmad-output/",)
"""Planning documents may talk about the held-out seed by name; they hold no data."""
HELD_OUT_NAME = re.compile(r"held[-_]?out", re.IGNORECASE)
HELD_OUT_SEED = re.compile(
    r"held[-_ ]?out[-_ ]?seeds?[\"']?"  # the name: any separator, plural, a closing quote
    r"(?:\s*:\s*[A-Za-z_][\w\[\], .]*?(?=\s*=))?"  # an optional type annotation before "="
    r"(?:\s*[:=]\s*|\s+)"  # an assignment, a mapping key or a command-line argument
    r"[\[(]?\s*\d",  # the value, possibly the first in a list
    re.IGNORECASE,
)
SEED_FOLDER = re.compile(r"(?:seed[-_]?)?(\d+)", re.IGNORECASE)
SEED_NAME = re.compile(r"seed[-_]?(\d+)", re.IGNORECASE)


def held_out_paths(paths: list[str]) -> list[str]:
    """Tracked paths that name held-out data, outside the planning documents (Markdown only)."""
    return [
        path
        for path in paths
        if HELD_OUT_NAME.search(path)
        and not (path.startswith(PLANNING_ROOTS) and path.endswith(".md"))
    ]


def _is_foreign_seed_path(path: str) -> bool:
    for root in DATA_ROOTS:
        if path.startswith(root):
            folder = SEED_FOLDER.fullmatch(path.removeprefix(root).split("/", 1)[0])
            if folder and int(folder.group(1)) != DEVELOPMENT_SEED:
                return True
    return any(int(match.group(1)) != DEVELOPMENT_SEED for match in SEED_NAME.finditer(path))


def foreign_seed_paths(paths: list[str]) -> list[str]:
    """Tracked paths of a seed other than the development seed.

    A seed folder in a data or answer-key folder, or a seed number in any path's name.
    """
    return [path for path in paths if _is_foreign_seed_path(path)]


def has_held_out_seed(text: str) -> bool:
    """Whether a file's text assigns a held-out seed value."""
    return HELD_OUT_SEED.search(text) is not None


def test_data_roots_cover_the_generator_defaults(repo_root: Path) -> None:
    assert f"{DEFAULT_OUT.relative_to(repo_root).as_posix()}/" in DATA_ROOTS
    assert f"{DEFAULT_ANSWER_KEY_OUT.relative_to(repo_root).as_posix()}/" in DATA_ROOTS
    assert "data/synthetic/" in DATA_ROOTS


def test_guard_spots_held_out_paths() -> None:
    paths = [
        "evals/held-out/answer_key.json",
        "data/synthetic/HeldOut.json",
        "src/x/held_out.py",
        "_bmad-output/planning-artifacts/held-out-key.json",
        "_bmad-output/planning-artifacts/spec-held-out.md",
        "src/mcp_delivery_data/variability.py",
    ]
    assert held_out_paths(paths) == paths[:4]


def test_guard_spots_other_seed_folders() -> None:
    paths = [
        "src/mcp_delivery_data/data/42/week-01/program.json",
        "src/mcp_delivery_data/data/7/week-01/program.json",
        "data/synthetic/1234/week-02/x.json",
        "evals/answer_keys/42/answer_key.json",
        "evals/answer_keys/9/answer_key.json",
        "data/synthetic/.gitkeep",
        "evals/golden/7/case.json",
        "src/mcp_delivery_data/data/seed-7/week-01/program.json",
        "evals/answer_keys/seed_9/answer_key.json",
        "data/synthetic/Seed12/x.json",
        "evals/answer_keys/seed-42/answer_key.json",
        "tests/mcp_delivery_data/fixtures/transcripts_seed_1234.json",
        "tests/mcp_delivery_data/fixtures/transcripts_seed_42.json",
        "docs/seed-variability.md",
    ]
    assert foreign_seed_paths(paths) == [
        paths[1],
        paths[2],
        paths[4],
        paths[7],
        paths[8],
        paths[9],
        paths[11],
    ]


def test_guard_spots_a_held_out_seed_assignment() -> None:
    held = "held"  # split, so this file never matches the guard itself
    assert has_held_out_seed(f"{held}out_seed = 1234\n")
    assert has_held_out_seed(f'"{held}-out-seed": 77')
    assert has_held_out_seed(f"{held}-out seed: 1234")
    assert has_held_out_seed(f"{held} out seed = 1234")
    assert has_held_out_seed(f"{held.upper()}_OUT_SEED: int = 1234")
    assert has_held_out_seed(f"{held.upper()}_OUT_SEED: Final = 1234")
    assert has_held_out_seed(f"{held}_out_seeds = [7]")
    assert has_held_out_seed(f"uv run evals --{held}-out-seed 7")
    assert not has_held_out_seed(f"{held}out_seed = <n>")
    assert not has_held_out_seed("seed = 42")
    assert not has_held_out_seed(f"the {held}-out seed (Story 7.2) is chosen at prompt freeze")
    assert not has_held_out_seed(f"the {held}-out seed is never visible")


def _tracked_files(repo_root: Path) -> list[str]:
    result = subprocess.run(
        ["git", "ls-files", "-z"],
        cwd=repo_root,
        capture_output=True,
        check=True,
    )
    return [name for name in result.stdout.decode(errors="surrogateescape").split("\0") if name]


def test_no_held_out_data_is_tracked(repo_root: Path) -> None:
    tracked = _tracked_files(repo_root)
    assert tracked
    assert held_out_paths(tracked) == []
    assert foreign_seed_paths(tracked) == []
    assignments = [
        name
        for name in tracked
        if (repo_root / name).is_file()
        and has_held_out_seed((repo_root / name).read_bytes().decode("utf-8", errors="replace"))
    ]
    assert assignments == []
