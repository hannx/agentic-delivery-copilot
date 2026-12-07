"""Composition root of ``copilot demo``: replay UJ-1 offline, record it, or run one week live.

The demo (FR-67, AD-14) runs the real commands on a simulated clock: the starting state is
weeks 1-3 run code-only and finalised; then week 4's Weekly Run with its analysts, a RAG
Status Override with a reason and finalisation; then week 5's Weekly Run with its SteerCo
Pack, a Follow-up question, an Override, the scripted pack edits (and any the owner adds) and
finalisation.

- **Replay** (the default) copies the recording's starting state, then follows its manifest
  step by step with every model call answered by the replay port. A call that was never
  recorded stops the demo, naming the step, the role and the input key. Every output is
  labelled with its origin.
- **Record** needs ``ANTHROPIC_API_KEY``, states the worst-case cost from the spend cap and
  asks first. It records into a staging folder, reusing calls already recorded (committed
  recording, cache of a failed attempt), replays the new recording in full, scans every file
  for leaks, and only then replaces the recorded location.
- **Live** builds the weeks before the one asked for code-only, then runs that week for real
  under the normal cap and timeout.

Replay lives in ``demo_replay``, recording in ``demo_record``, the steps in ``demo_steps`` and
the key and cost gate in ``demo_gate``. Secrets are read only from an explicit environment
mapping (default ``os.environ``).
"""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Final

from delivery_copilot.adapters.clock import SimulatedClock
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.application.agent_steps import LLMFactory
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.demo_gate import Confirm, Echo, cost_gate, environ
from delivery_copilot.bootstrap.demo_record import (
    PACK_WEEK,
    PROGRAM_ID,
    SCRIPTED_EDITS,
    record_demo,
)
from delivery_copilot.bootstrap.demo_replay import RUNS_FOLDER, prepare_out, replay_demo
from delivery_copilot.bootstrap.demo_steps import LABELS, DemoSession, weekly_output
from delivery_copilot.bootstrap.weekly_run import (
    DEFAULT_CONFIG_DIR,
    REPO_ROOT,
    SourceFactory,
    build_source,
)
from delivery_copilot.domain.demo import DemoError, step_time

DEFAULT_LIVE_WEEK: Final = PACK_WEEK
DEMO_RECORDING_DIR: Final = REPO_ROOT / "runs" / "demo-recorded"
"""The committed recording: manifest, call records and starting state."""
DEMO_CACHE_DIR: Final = REPO_ROOT / "runs" / "demo-recording-cache"
"""Git-ignored: the calls of a failed recording attempt, kept for the next one."""
DEFAULT_OUT: Final = Path("out/demo")
"""Where a replay writes; replaced at each replay."""
DEFAULT_LIVE_OUT: Final = Path("out/demo-live")
"""Where a live week writes: apart from replays, so a replay never wipes a paid run."""


def live_demo(  # noqa: PLR0913  # every collaborator is injectable for tests
    *,
    week: int,
    out: Path,
    assume_yes: bool = False,
    env: Mapping[str, str] | None = None,
    config_dir: Path = DEFAULT_CONFIG_DIR,
    source_factory: SourceFactory = build_source,
    llm_factory: LLMFactory | None = None,
    echo: Echo,
    confirm: Confirm,
) -> StartedRun:
    """Build the weeks before ``week`` code-only, then run ``week`` for real into ``out``.

    The run's calls go through its live guarded port (normal cap and timeout), or through
    ``llm_factory`` when one is given (tests pass a fake model).

    Raises:
        DemoKeyMissingError: The key is not set.
        DemoDeclinedError: The owner declined the cost.
    """
    source_env = environ(env)
    config = load_program_config(config_dir, PROGRAM_ID)
    cost_gate(
        config.run_budget.max_budget_usd,
        runs=1,
        followups=0,
        edits=0,
        env=source_env,
        assume_yes=assume_yes,
        echo=echo,
        confirm=confirm,
        label="live",
    )
    prepare_out(out)
    session = DemoSession(
        runs_dir=out / RUNS_FOLDER,
        config_dir=config_dir,
        source_factory=source_factory,
        llm_factory=llm_factory,
        env=source_env,
        clock=SimulatedClock(step_time(1, 0)),
        program_id=PROGRAM_ID,
    )
    for earlier in range(1, week):
        started = session.weekly(earlier, step_time(earlier, 0), draft_pack=False, code_only=True)
        session.finalise(started.record.run_id, step_time(earlier, 1))
        echo(f"[live] Week {earlier} run code-only and finalised: {started.record.run_id}")
    started = session.weekly(week, step_time(week, 0), draft_pack=True)
    for line in weekly_output("", started).lines:
        echo(f"[live] {line}")
    return started


def run_demo(  # noqa: PLR0913  # one keyword per CLI option and collaborator
    *,
    record: bool = False,
    live: bool = False,
    edits: Sequence[str] = (),
    week: int | None = None,
    assume_yes: bool = False,
    out: Path | None = None,
    recording: Path | None = None,
    allow_fake_model: bool = False,
    env: Mapping[str, str] | None = None,
    echo: Echo,
    confirm: Confirm,
    config_dir: Path = DEFAULT_CONFIG_DIR,
    source_factory: SourceFactory = build_source,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Run ``copilot demo``: replay by default, or record, or run one week live.

    Raises:
        DemoError: The options do not fit together, or the demo cannot go on.
        CopilotError: A step failed.
    """
    if record and live:
        raise DemoError("give --record or --live, not both")
    if week is not None and not live:
        raise DemoError("--week goes with --live")
    if edits and not record:
        raise DemoError("--edit goes with --record")
    if allow_fake_model and (record or live):
        raise DemoError("--allow-fake-model goes with a replay, not with --record or --live")
    if recording is not None and live:
        raise DemoError("--recording does not go with --live")
    if out is not None and record:
        raise DemoError("--out does not go with --record: a recording is written to --recording")
    if record:
        record_demo(
            recording=recording or DEMO_RECORDING_DIR,
            cache=DEMO_CACHE_DIR,
            edits=(*SCRIPTED_EDITS, *edits),
            assume_yes=assume_yes,
            env=env,
            config_dir=config_dir,
            source_factory=source_factory,
            echo=echo,
            confirm=confirm,
        )
        return
    if live:
        live_demo(
            week=week or DEFAULT_LIVE_WEEK,
            out=out or DEFAULT_LIVE_OUT,
            assume_yes=assume_yes,
            env=env,
            config_dir=config_dir,
            source_factory=source_factory,
            echo=echo,
            confirm=confirm,
        )
        return
    started = clock()
    replayed = replay_demo(
        recording=recording or DEMO_RECORDING_DIR,
        out=out or DEFAULT_OUT,
        allow_fake_model=allow_fake_model,
        config_dir=config_dir,
        source_factory=source_factory,
        echo=echo,
    )
    label = LABELS[replayed.origin]
    echo(
        f"[{label}] Replayed {replayed.steps} steps in {clock() - started:.1f} s; no model called."
    )
