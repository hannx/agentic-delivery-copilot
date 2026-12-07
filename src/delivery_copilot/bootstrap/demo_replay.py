"""Replay of the demo: a recording's steps run again offline, every output labelled (FR-67).

The recording's starting state is copied into the output folder; then its manifest is
followed step by step with every model call answered by the replay port, which also runs the
tool calls recorded inside each call again. A call that was never recorded stops the demo,
naming the step, the role and the input key, and how to re-record. A fake-model recording
replays only when asked for explicitly. Each CLI line names its origin, each HTML page gets a
banner and the output root an index page.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel, ValidationError

from delivery_copilot.adapters.clock import SimulatedClock
from delivery_copilot.adapters.llm_recording import CallRecordStore, ReplayLLM
from delivery_copilot.agents.toolbox import PRODUCT_TOOLS
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.bootstrap.demo_gate import API_KEY, Echo
from delivery_copilot.bootstrap.demo_steps import (
    INDEX_PAGE,
    LABELS,
    DemoSession,
    StepOutput,
    edit_output,
    finalise_output,
    followup_output,
    label_pages,
    override_output,
    weekly_output,
    write_index,
)
from delivery_copilot.bootstrap.weekly_run import DEFAULT_CONFIG_DIR, SourceFactory, build_source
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
    describe_step,
    step_time,
)
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.ports.llm import LLMError, LLMPort, LLMRequest, ReplayMissError

MANIFEST_FILE: Final = "manifest.json"
CALLS_FOLDER: Final = "calls"
SNAPSHOT_FOLDER: Final = "snapshot"
RUNS_FOLDER: Final = "runs"
OUT_MARKER: Final = ".copilot-demo"
"""Marks a folder as a demo output, so a replay may replace its runs."""
RECORD_COMMAND: Final = "uv run copilot demo --record"


class NothingRecordedError(DemoError):
    """No recording exists at the recorded location yet."""


class FakeRecordingRefusedError(DemoError):
    """A fake-model recording was asked for without ``--allow-fake-model``."""


class OutFolderNotDemoError(DemoError):
    """The output folder holds other files; a replay never deletes them."""


class ReplayStoppedError(DemoError):
    """A step could not be replayed: a call was never recorded, or the step failed."""


@dataclass(frozen=True)
class ReplayedDemo:
    """A finished replay: how many steps ran, where the output is, and its origin."""

    steps: int
    out: Path
    origin: RecordingOrigin
    index: Path


def prepare_out(out: Path) -> None:
    """Make ``out`` a fresh demo output, refusing a folder that holds anything else."""
    if out.exists() and any(out.iterdir()) and not (out / OUT_MARKER).exists():
        msg = f"{out} is not a demo output folder; give a new or empty folder with --out"
        raise OutFolderNotDemoError(msg)
    shutil.rmtree(out / RUNS_FOLDER, ignore_errors=True)
    (out / INDEX_PAGE).unlink(missing_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    (out / OUT_MARKER).write_text("Written by copilot demo; its runs are replaced each time.\n")


def _load_manifest(recording: Path) -> DemoManifest:
    path = recording / MANIFEST_FILE
    if not path.is_file():
        msg = (
            f"nothing recorded yet at {recording}: record the demo once with "
            f"`{RECORD_COMMAND}` (needs {API_KEY}; see docs/demo.md)"
        )
        raise NothingRecordedError(msg)
    try:
        return DemoManifest.model_validate_json(path.read_text(encoding="utf-8"))
    except (OSError, ValidationError) as error:
        msg = f"the recording's manifest {path} cannot be read; re-record with `{RECORD_COMMAND}`"
        raise DemoError(msg) from error


@dataclass
class _ReplayWatch:
    """Builds each run's replay port and notes every call it could not answer."""

    calls: Path
    failures: list[tuple[LLMRequest[Any], LLMError]] = field(default_factory=list)

    def __call__(self, context: AgentRunContext) -> LLMPort:
        del context  # replay reads only the recording
        return _WatchedReplay(ReplayLLM(CallRecordStore(self.calls), PRODUCT_TOOLS), self)

    def check(self, step: str) -> None:
        """Stop the demo if a call of ``step`` was not answered."""
        if not self.failures:
            return
        request, error = self.failures[0]
        what = "no recorded call" if isinstance(error, ReplayMissError) else str(error)
        msg = (
            f"{step}: {what} for role {request.role.value}, input key {request.input_key()}. "
            f"The code no longer matches the recording: re-record it with `{RECORD_COMMAND}` "
            "(docs/demo.md)"
        )
        raise ReplayStoppedError(msg)


class _WatchedReplay:
    """The replay port, noting each failed call in the watch before re-raising it."""

    def __init__(self, port: LLMPort, watch: _ReplayWatch) -> None:
        self._port = port
        self._watch = watch

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        try:
            return await self._port.call(request)
        except LLMError as error:
            self._watch.failures.append((request, error))
            raise


def _replay_step(session: DemoSession, step: DemoStep, label: str) -> StepOutput:
    """Run one manifest step as recorded and check it gets the recorded IDs."""
    match step:
        case WeeklyRunStep():
            started = session.weekly(step.week, step.at, draft_pack=step.draft_pack)
            _same(step.run_id, started.record.run_id, "run ID")
            return weekly_output(label, started)
        case OverrideStep():
            return override_output(label, session.override(step))
        case FollowupStep():
            answered = session.ask(step.run_id, step.question, step.at)
            _same(step.followup_id, answered.followup.followup_id, "Follow-up ID")
            return followup_output(label, answered)
        case EditStep():
            return edit_output(label, session.edit(step.run_id, step.request, step.at))
        case FinaliseStep():
            return finalise_output(label, session.finalise(step.run_id, step.at))


def _same(recorded: str, replayed: str, what: str) -> None:
    if recorded != replayed:
        msg = f"the replay got {what} {replayed}, the recording has {recorded}"
        raise DemoError(msg)


def replay_demo(  # noqa: PLR0913  # every collaborator is injectable for tests
    *,
    recording: Path,
    out: Path,
    allow_fake_model: bool = False,
    config_dir: Path = DEFAULT_CONFIG_DIR,
    source_factory: SourceFactory = build_source,
    echo: Echo,
) -> ReplayedDemo:
    """Replay the recording at ``recording`` into ``out``; no model is ever called.

    Raises:
        NothingRecordedError: No manifest exists; nothing is written.
        FakeRecordingRefusedError: A fake-model recording without ``allow_fake_model``.
        OutFolderNotDemoError: ``out`` holds files a demo did not write.
        ReplayStoppedError: A step's call was never recorded, or the step failed.
    """
    manifest = _load_manifest(recording)
    if manifest.origin is RecordingOrigin.FAKE_MODEL and not allow_fake_model:
        msg = (
            f"{recording} is a fake-model recording (canned test answers); "
            "replay it only with --allow-fake-model"
        )
        raise FakeRecordingRefusedError(msg)
    prepare_out(out)
    runs = out / RUNS_FOLDER
    shutil.copytree(recording / SNAPSHOT_FOLDER, runs)
    watch = _ReplayWatch(recording / CALLS_FOLDER)
    session = DemoSession(
        runs_dir=runs,
        config_dir=config_dir,
        source_factory=source_factory,
        llm_factory=watch,
        env={},
        clock=SimulatedClock(manifest.steps[0].at if manifest.steps else step_time(1, 0)),
        program_id=manifest.program_id,
    )
    label = LABELS[manifest.origin]
    outputs: list[StepOutput] = []
    for number, step in enumerate(manifest.steps, start=1):
        described = describe_step(number, step)
        try:
            output = _replay_step(session, step, described)
        except CopilotError as error:
            watch.check(described)
            msg = f"{described}: {error}; re-record with `{RECORD_COMMAND}` (docs/demo.md)"
            raise ReplayStoppedError(msg) from error
        watch.check(described)
        outputs.append(output)
        for line in output.lines:
            echo(f"[{label}] {line}")
    label_pages(runs, manifest.origin)
    index = write_index(out, manifest.origin, outputs)
    echo(f"[{label}] Index of every output: {index}")
    return ReplayedDemo(steps=len(manifest.steps), out=out, origin=manifest.origin, index=index)
