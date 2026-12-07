"""Recording of the demo: the script run once on a model, checked, then kept (FR-67, AD-14).

The script: weeks 1-3 run code-only and finalised (the starting state, copied as the
recording's snapshot); week 4's Weekly Run with its analysts, a RAG Status Override chosen
from its Review Items and finalisation; week 5's Weekly Run with its SteerCo Pack, a
Follow-up question, an Override, the scripted edits (and any the owner adds) and
finalisation. Each step starts at its fixed simulated time and is kept in the manifest as
done.

A recording is written to a staging folder, reusing calls already recorded (the committed
recording, the cache of a failed attempt) and keeping every call it makes in that cache. It
replaces the recorded location only after a full replay of it passes and the leak scan finds
nothing. The real model's hooks read their own clock, so a recorded step reads the run's
clock as often as its replay.
"""

from __future__ import annotations

import functools
import shutil
import sqlite3
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from claude_agent_sdk import SdkMcpTool

from delivery_copilot.adapters.clock import SimulatedClock, SystemClock
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.llm_recording import CallRecordStore, RecordingLLM, journaled_tools
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.agents.toolbox import PRODUCT_TOOLS
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.bootstrap.demo_gate import Confirm, Echo, cost_gate, environ, secret_values
from delivery_copilot.bootstrap.demo_replay import (
    CALLS_FOLDER,
    MANIFEST_FILE,
    RUNS_FOLDER,
    SNAPSHOT_FOLDER,
    replay_demo,
)
from delivery_copilot.bootstrap.demo_steps import (
    DemoSession,
    StepOutput,
    edit_output,
    finalise_output,
    followup_output,
    override_output,
    scan_for_leaks,
    weekly_output,
)
from delivery_copilot.bootstrap.llm import build_guarded_llm
from delivery_copilot.bootstrap.tracing import build_redactor
from delivery_copilot.bootstrap.weekly_run import (
    DEFAULT_CONFIG_DIR,
    SourceFactory,
    build_source,
)
from delivery_copilot.domain.demo import (
    DemoError,
    DemoManifest,
    DemoStep,
    EditStep,
    FinaliseStep,
    FollowupStep,
    OverrideStep,
    RecordingOrigin,
    WeeklyRunStep,
    choose_rag_override,
    step_time,
)
from delivery_copilot.domain.errors import CopilotError, PackNotReadyError
from delivery_copilot.domain.overrides import OverrideDirection, ReviewItem
from delivery_copilot.ports.llm import LLMPort

PROGRAM_ID: Final = "PRG-ERP"
SNAPSHOT_WEEKS: Final = (1, 2, 3)
REVIEW_WEEK: Final = 4
PACK_WEEK: Final = 5
QUESTION: Final = "Which SKUs block most UAT scenarios?"
REVIEW_REASONS: Final = {
    OverrideDirection.HARDENING: "The data extract slipped again; the DM rates it harder",
    OverrideDirection.SOFTENING: "The extract recovery plan is agreed; the DM rates it Amber",
}
PACK_REASONS: Final = {
    OverrideDirection.HARDENING: "The rehearsal still depends on the late extract",
    OverrideDirection.SOFTENING: "The extract date is now agreed; the DM rates it Amber",
}
"""The reason of each step's Override, by whether it makes the picture harder or softer."""
SCRIPTED_EDITS: Final = (
    "Name the Client sponsor as the owner of each decision",
    "Say on the Benefits slide and in its note that benefits tracking starts after go-live",
)
"""The pack edits every recording makes; ``--edit`` adds more."""

InnerModel = Callable[[AgentRunContext, Sequence[SdkMcpTool[Any]]], LLMPort]
"""Builds the model a recording records, given the journaled tools it must call."""


class PackNotReadyForRecordingError(DemoError):
    """The recorded week's SteerCo Pack is not ready after the edits."""


class RecordingFailedError(DemoError):
    """The new recording does not replay; it is not kept."""


class NotARecordingError(DemoError):
    """The folder to record into holds files but no recording; it is never deleted."""


class LeakFoundError(DemoError):
    """A file of the new recording leaks a secret, contact data or a home-folder path."""


@dataclass(frozen=True)
class _Recorder:
    """How a recording builds each run's port: a recording port over the inner model."""

    staging: Path
    reuse: tuple[Path, ...]
    cache: Path
    inner: InnerModel | None
    guarded: Callable[[AgentRunContext], LLMPort] | None

    def __call__(self, context: AgentRunContext) -> LLMPort:
        if self.inner is None:
            assert self.guarded is not None  # noqa: S101  # set whenever inner is None
            return self.guarded(context)
        return RecordingLLM(
            self.inner(context, journaled_tools(PRODUCT_TOOLS)),
            CallRecordStore(self.staging),
            reuse=tuple(CallRecordStore(path) for path in self.reuse),
            tools=PRODUCT_TOOLS,
            cache=CallRecordStore(self.cache),
        )


def _build_snapshot(session: DemoSession, echo: Echo) -> None:
    for week in SNAPSHOT_WEEKS:
        started = session.weekly(week, step_time(week, 0), draft_pack=False, code_only=True)
        session.finalise(started.record.run_id, step_time(week, 1))
        echo(f"[recording] Week {week} run code-only and finalised: {started.record.run_id}")


def override_step(
    items: Sequence[ReviewItem],
    *,
    run_id: str,
    at: datetime,
    reasons: Mapping[OverrideDirection, str],
) -> OverrideStep:
    """Return the demo's Override among ``items``, with the reason that fits its direction."""
    choice = choose_rag_override(items)
    return OverrideStep(
        at=at,
        run_id=run_id,
        target_id=choice.target_id,
        status=choice.status,
        reason=reasons[choice.direction],
    )


@dataclass
class _Script:
    """Runs the demo's script once, keeping each step as done, each at its fixed time."""

    session: DemoSession
    echo: Echo
    steps: list[DemoStep] = field(default_factory=list)
    week: int = REVIEW_WEEK
    index: int = 0

    def weekly(self, week: int, *, draft_pack: bool) -> str:
        self.week, self.index = week, 0
        at = self._at()
        started = self.session.weekly(week, at, draft_pack=draft_pack)
        run_id = started.record.run_id
        step = WeeklyRunStep(at=at, week=week, draft_pack=draft_pack, run_id=run_id)
        self._done(step, weekly_output("", started))
        return run_id

    def override(self, run_id: str, reasons: Mapping[OverrideDirection, str]) -> None:
        items = SqliteState(self.session.runs_dir).review_items(PROGRAM_ID, run_id)
        step = override_step(items, run_id=run_id, at=self._at(), reasons=reasons)
        self._done(step, override_output("", self.session.override(step)))

    def ask(self, run_id: str) -> None:
        at = self._at()
        answered = self.session.ask(run_id, QUESTION, at)
        followup_id = answered.followup.followup_id
        step = FollowupStep(at=at, run_id=run_id, question=QUESTION, followup_id=followup_id)
        self._done(step, followup_output("", answered))

    def edit(self, run_id: str, request: str) -> None:
        at = self._at()
        applied = self.session.edit(run_id, request, at)
        self._done(EditStep(at=at, run_id=run_id, request=request), edit_output("", applied))

    def finalise(self, run_id: str) -> None:
        at = self._at()
        finalised = self.session.finalise(run_id, at)
        self._done(FinaliseStep(at=at, run_id=run_id), finalise_output("", finalised))

    def _at(self) -> datetime:
        at = step_time(self.week, self.index)
        self.index += 1
        return at

    def _done(self, step: DemoStep, output: StepOutput) -> None:
        self.steps.append(step)
        for line in output.lines:
            self.echo(f"[recording] {line}")


def _run_script(script: _Script, edits: Sequence[str]) -> None:
    review = script.weekly(REVIEW_WEEK, draft_pack=False)
    script.override(review, REVIEW_REASONS)
    script.finalise(review)
    pack = script.weekly(PACK_WEEK, draft_pack=True)
    script.ask(pack)
    script.override(pack, PACK_REASONS)
    for request in edits:
        script.edit(pack, request)
    try:
        script.finalise(pack)
    except PackNotReadyError as error:
        msg = (
            f"{error}\nThe recorded pack is not ready. Re-run with one more "
            f'--edit "<request>" per fix; the calls already paid for are kept in the cache '
            "and reused, and the recorded location is unchanged."
        )
        raise PackNotReadyForRecordingError(msg) from error


SQLITE_SIDE_FILES: Final = ("*.sqlite3-wal", "*.sqlite3-shm")


def copy_state(runs: Path, target: Path) -> None:
    """Copy a runs root to ``target``: each state database whole, without its side files.

    Each database's write-ahead log is checkpointed into it first, so the copy holds every
    change and opens on its own.
    """
    for database in runs.rglob("*.sqlite3"):
        with closing(sqlite3.connect(database)) as connection:
            connection.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    shutil.copytree(runs, target, ignore=shutil.ignore_patterns(*SQLITE_SIDE_FILES))


def _reset(*folders: Path) -> None:
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)


def record_demo(  # noqa: PLR0913  # every collaborator is injectable for tests
    *,
    recording: Path,
    cache: Path,
    edits: Sequence[str] = SCRIPTED_EDITS,
    assume_yes: bool = False,
    env: Mapping[str, str] | None = None,
    config_dir: Path = DEFAULT_CONFIG_DIR,
    source_factory: SourceFactory = build_source,
    inner: InnerModel | None = None,
    reuse: bool = True,
    echo: Echo,
    confirm: Confirm,
) -> DemoManifest:
    """Record the demo into ``recording``, replacing it only once the new one is checked.

    With ``inner`` None the real model is recorded (``real-model``): the key must be set and
    the owner confirms the worst-case cost first, unless ``assume_yes``. With ``inner`` (a
    fake model) the recording is labelled ``fake-model``. Calls already in ``recording`` or in
    ``cache`` are reused unless ``reuse`` is False (a fake model's answers may change while
    its prompts do not); every call made is kept in ``cache`` until a recording succeeds.

    Raises:
        NotARecordingError: ``recording`` holds files but no manifest; nothing is called.
        DemoKeyMissingError: The real model is recorded and the key is not set.
        DemoDeclinedError: The owner declined the cost.
        PackNotReadyForRecordingError: The pack is not ready after the edits.
        RecordingFailedError: The new recording does not replay, or cannot be moved in.
        LeakFoundError: A file of the new recording leaks; the message names it and the kind.
    """
    source_env = environ(env)
    _check_target(recording)
    config = load_program_config(config_dir, PROGRAM_ID)
    if inner is None:
        cost_gate(
            config.run_budget.max_budget_usd,
            runs=2,
            followups=1,
            edits=len(edits),
            env=source_env,
            assume_yes=assume_yes,
            echo=echo,
            confirm=confirm,
            label="recording",
        )
    work, staging, calls_cache, verify = (
        cache / "work",
        cache / "staging",
        cache / CALLS_FOLDER,
        cache / "verify",
    )
    _reset(work, staging, verify)
    runs = work / RUNS_FOLDER
    clock = SimulatedClock(step_time(1, 0))
    earlier = (recording / CALLS_FOLDER, calls_cache) if reuse else ()
    guarded = None
    if inner is None:
        guarded = functools.partial(
            build_guarded_llm,
            config=config,
            state=SqliteState(runs),
            clock=clock,
            hook_clock=SystemClock(),
            mode="record",
            recordings_dir=staging / CALLS_FOLDER,
            redactor=build_redactor(source_env),
            reuse_dirs=earlier,
            cache_dir=calls_cache,
        )
    session = DemoSession(
        runs_dir=runs,
        config_dir=config_dir,
        source_factory=source_factory,
        llm_factory=_Recorder(staging / CALLS_FOLDER, earlier, calls_cache, inner, guarded),
        env=source_env,
        clock=clock,
        program_id=PROGRAM_ID,
    )
    _build_snapshot(session, echo)
    copy_state(runs, staging / SNAPSHOT_FOLDER)
    script = _Script(session, echo)
    _run_script(script, edits)
    origin = RecordingOrigin.REAL_MODEL if inner is None else RecordingOrigin.FAKE_MODEL
    manifest = DemoManifest(
        program_id=PROGRAM_ID,
        origin=origin,
        snapshot_weeks=SNAPSHOT_WEEKS,
        steps=tuple(script.steps),
    )
    (staging / MANIFEST_FILE).write_text(manifest.model_dump_json(indent=2) + "\n")
    _verify(staging, verify, config_dir, source_factory)
    _check_leaks(staging, source_env)
    _replace(recording, staging)
    _reset(work, verify, calls_cache)
    echo(f"[recording] Recorded {len(manifest.steps)} steps ({origin.value}) in {recording}")
    return manifest


def _check_target(recording: Path) -> None:
    """Refuse a folder that holds files but no recording: replacing it would delete them."""
    holds_files = recording.is_dir() and any(recording.iterdir())
    if holds_files and not (recording / MANIFEST_FILE).is_file():
        msg = (
            f"{recording} holds files but no {MANIFEST_FILE}: it is not a recording, so it is "
            "not replaced; give an empty or new folder with --recording"
        )
        raise NotARecordingError(msg)


def _replace(recording: Path, staging: Path) -> None:
    """Put ``staging`` at ``recording``; the old recording comes back if the move fails."""
    _check_target(recording)
    old = recording.with_name(f"{recording.name}.old")
    _reset(old)
    recording.parent.mkdir(parents=True, exist_ok=True)
    if recording.exists():
        recording.rename(old)
    try:
        shutil.move(staging, recording)
    except OSError as error:
        _reset(recording)
        if old.exists():
            old.rename(recording)
        msg = (
            f"the new recording could not be moved in ({error}); the recorded location is unchanged"
        )
        raise RecordingFailedError(msg) from error
    _reset(old)


def _verify(staging: Path, out: Path, config_dir: Path, source_factory: SourceFactory) -> None:
    try:
        replay_demo(
            recording=staging,
            out=out,
            allow_fake_model=True,
            config_dir=config_dir,
            source_factory=source_factory,
            echo=lambda _line: None,
        )
    except CopilotError as error:
        msg = (
            f"the new recording does not replay ({error}); it was not kept, the recorded "
            "location is unchanged and the calls made are kept in the cache"
        )
        raise RecordingFailedError(msg) from error


def _check_leaks(staging: Path, env: Mapping[str, str]) -> None:
    leaks = scan_for_leaks(staging, secret_values(env))
    if leaks:
        found = "; ".join(
            f"{path.as_posix()}: {', '.join(kind.value for kind in kinds)}" for path, kinds in leaks
        )
        msg = (
            f"the new recording leaks ({found}); it was not kept, the recorded location is "
            "unchanged"
        )
        raise LeakFoundError(msg)
