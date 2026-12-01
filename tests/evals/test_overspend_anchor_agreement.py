"""Product and answer key anchor a Workstream overspend by one rule, so they link (D2).

Seeds 10, 21 and 30 overspend the Testing Workstream from background noise alone (storyline
scripts, implementation note). Before the shared rule, the answer key anchored that finding
to the Workstream only, so a product Signal carrying Work Items could never link to it. Here
the product's own anchor rule (``finance.local_burn_work_item_ids``, used by the overspend
Signal check) is applied to each week's snapshot and compared with every expected overspend
finding through the unchanged link function.
"""

from __future__ import annotations

import random
import tomllib
from dataclasses import dataclass
from datetime import UTC, datetime, time
from pathlib import Path

import pytest

from delivery_contracts.answer_key import SignalAnchors, SignalCategory
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.domain.finance import local_burn_work_item_ids
from delivery_copilot.domain.signals import signals_link
from mcp_delivery_data.answer_key_writer import build_answer_key
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.detection import LOCAL_BURN_RATIO
from mcp_delivery_data.generator import DEFAULT_START_DATE, build_program
from mcp_delivery_data.snapshots import snapshot

CLOCK = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
RATIO = LOCAL_BURN_RATIO
"""The answer key's local-burn ratio; the Program config must use the same (tested below)."""


@dataclass(frozen=True)
class Finding:
    """A product overspend finding: only what the link function compares."""

    category: SignalCategory
    anchors: SignalAnchors


SWEEP_SEEDS = range(100)
"""The seeds of the storyline sweep (Story 1.8)."""

SL1_FIRST_WEEK_LAG = {(7, 3), (99, 2)}
"""(seed, week) where SL-1's expected overspend does not link in its detection week.

On these two seeds Integrations burn passes 15% the week before any Bank Gateway Work Item
reaches local burn; only background Work Items are at local burn then. The product links to
SL-1 one week later. Found by this sweep on 2026-12-01; the answer key's SL-1 anchors are
not changed to hide it.
"""


def _unlinked_overspends(seed: int) -> list[tuple[int, str | None]]:
    """Every expected overspend of ``seed`` the product's anchors do not link to.

    Returns (week, storyline ID) pairs, and refuses a seed with no expected overspend.
    """
    # Seeded, reproducible test data; not cryptography.
    program = build_program(seed, CLOCK, random.Random(seed))  # noqa: S311
    key = build_answer_key(program)
    checked = 0
    unlinked: list[tuple[int, str | None]] = []
    for weekly in key.weeks:
        view = snapshot(program, weekly.week)
        for expected in weekly.signals:
            if expected.category is not SignalCategory.SYSTEMIC_OVERSPEND:
                continue
            [workstream_id] = expected.anchors.workstream_ids
            produced = Finding(
                category=SignalCategory.SYSTEMIC_OVERSPEND,
                anchors=SignalAnchors(
                    workstream_ids=(workstream_id,),
                    work_item_ids=local_burn_work_item_ids(
                        view.work_items, workstream_id, week=weekly.week, ratio=RATIO
                    ),
                ),
            )
            checked += 1
            if not signals_link(produced, expected):
                unlinked.append((weekly.week, expected.storyline_id))
    assert checked > 0, seed
    return unlinked


@pytest.mark.parametrize("seed", [10, 21, 30])
def test_every_background_overspend_links_to_the_products_anchors(seed: int) -> None:
    assert _unlinked_overspends(seed) == []


@pytest.mark.slow
def test_on_seeds_0_to_99_only_two_sl1_detection_weeks_do_not_link() -> None:
    unlinked = {
        (seed, week, storyline_id)
        for seed in SWEEP_SEEDS
        for week, storyline_id in _unlinked_overspends(seed)
    }
    assert unlinked == {(seed, week, "SL-1") for seed, week in SL1_FIRST_WEEK_LAG}


def test_the_program_config_uses_the_answer_keys_local_burn_ratio(repo_root: Path) -> None:
    # The product reads its anchor ratio from the Program config; the answer key uses the
    # generator's constant. If they differ, overspend Signals stop linking (D2).
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        config = ProgramConfig.model_validate(tomllib.load(file))
    assert config.thresholds.alert_burn_ratio == LOCAL_BURN_RATIO
