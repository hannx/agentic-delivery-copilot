"""The demo's steps on one runs root, what each prints, the labelled pages and the leak scan.

:class:`DemoSession` runs each step of the demo (FR-67) through the same composition roots as
the CLI commands (``run``, ``override``, ``ask``, ``edit``, ``finalise``), each starting at its
fixed time on the simulated clock. The replayed output is labelled: each line names its
origin, each HTML page gets a visible banner and the output root an index page saying where
each output landed. :func:`scan_for_leaks` reads every file of a recording, zipped files
(``.pptx``) included, for the leak scan of :mod:`delivery_copilot.domain.demo`.
"""

from __future__ import annotations

import html
import os
import re
import sqlite3
import stat
import zipfile
from collections.abc import Iterable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final

from delivery_copilot.adapters.clock import SimulatedClock
from delivery_copilot.application.agent_steps import LLMFactory
from delivery_copilot.application.finalise import FinalisedRun
from delivery_copilot.application.followup import AnsweredFollowup
from delivery_copilot.application.overrides import RecordedOverride
from delivery_copilot.application.pack_edits import AppliedEdit
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.followup import ask_weekly
from delivery_copilot.bootstrap.pack_edit import edit_pack_weekly
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import (
    SourceFactory,
    finalise_weekly,
    override_weekly,
    run_weekly,
)
from delivery_copilot.domain.demo import (
    LeakKind,
    OverrideStep,
    RecordingOrigin,
    find_leaks,
    leak_redactor,
)
from delivery_copilot.domain.override_commands import RagStatusOverride
from delivery_copilot.domain.pack_edits import PackEditCommand

INDEX_PAGE: Final = "index.html"
BANNER_CLASS: Final = "copilot-demo-banner"
BANNERS: Final = {
    RecordingOrigin.REAL_MODEL: (
        "Recorded demo: replayed offline from a recording of real model calls. "
        "No model was called for this page."
    ),
    RecordingOrigin.FAKE_MODEL: (
        "FAKE MODEL: replayed from canned test answers, not a real model's work. "
        "No model was called for this page."
    ),
}
LABELS: Final = {RecordingOrigin.REAL_MODEL: "recorded", RecordingOrigin.FAKE_MODEL: "FAKE MODEL"}
"""What each replayed CLI line says about where its answers came from."""
_BODY: Final = re.compile(r"<body\b[^>]*>", re.IGNORECASE)


@dataclass(frozen=True)
class StepOutput:
    """What one step printed and the files it wrote, for the CLI and the index page."""

    label: str
    lines: tuple[str, ...]
    paths: tuple[Path, ...]


def weekly_output(label: str, started: StartedRun) -> StepOutput:
    """The lines and files of a Weekly Run."""
    record = started.record
    lines = [f"Weekly Run {record.run_id} (week {record.week}), Run Report: {started.report_path}"]
    if started.pack is not None and started.pack.version is not None:
        lines += [f"SteerCo Pack version 1: {path}" for path in started.pack_paths]
    return StepOutput(label, tuple(lines), (started.report_path, *started.pack_paths))


def override_output(label: str, recorded: RecordedOverride) -> StepOutput:
    """The line and page of an Override."""
    override = recorded.override
    line = (
        f"Override on run {override.run_id}: {override.target_id} {override.original} -> "
        f"{override.value}: {recorded.report_path}"
    )
    return StepOutput(label, (line,), (recorded.report_path,))


def followup_output(label: str, answered: AnsweredFollowup) -> StepOutput:
    """The line and page of a Follow-up."""
    followup = answered.followup
    line = f"Follow-up {followup.followup_id} on run {followup.run_id}: {answered.report_path}"
    return StepOutput(label, (line,), (answered.report_path,))


def edit_output(label: str, applied: AppliedEdit) -> StepOutput:
    """The lines and files of a pack edit: the new version's files."""
    version = applied.version.version
    paths = tuple(applied.version_paths[-1:])
    lines = tuple(
        f"SteerCo Pack version {version} of run {applied.record.run_id}: {path}" for path in paths
    )
    return StepOutput(label, lines, paths)


def finalise_output(label: str, finalised: FinalisedRun) -> StepOutput:
    """The lines and files of a finalised run."""
    folder = finalised.final_folder
    paths = tuple(folder / name for name in finalised.pack_files)
    lines = (f"Run {finalised.record.run_id} finalised: {folder}", *(f"- {p}" for p in paths))
    return StepOutput(label, lines, (folder, *paths))


class DemoSession:
    """Runs the demo's steps on one runs root, each at its fixed simulated time.

    Args:
        runs_dir: The runs root the steps read and write.
        config_dir: Where the Program config is read.
        source_factory: Builds the source of each step that reads one.
        llm_factory: Builds each run's model port; None for a run's live guarded port.
        env: Where secrets are read for tracing and redaction.
        clock: The simulated clock every step reads.
        program_id: The demo's Program.
    """

    def __init__(  # noqa: PLR0913  # every collaborator of the steps, as a keyword
        self,
        *,
        runs_dir: Path,
        config_dir: Path,
        source_factory: SourceFactory,
        llm_factory: LLMFactory | None,
        env: Mapping[str, str],
        clock: SimulatedClock,
        program_id: str,
    ) -> None:
        """Keep the collaborators."""
        self.runs_dir = runs_dir
        self._config_dir = config_dir
        self._source_factory = source_factory
        self._llm_factory = llm_factory
        self._env = env
        self._clock = clock
        self._program_id = program_id

    def weekly(
        self, week: int, at: datetime, *, draft_pack: bool, code_only: bool = False
    ) -> StartedRun:
        """Run the Weekly Run of ``week`` at ``at``; ``code_only`` makes no model call."""
        self._clock.set(at)
        env = self._env
        return run_weekly(
            program_id=self._program_id,
            week=week,
            config_dir=self._config_dir,
            runs_dir=self.runs_dir,
            env=env,
            source_factory=self._source_factory,
            clock=self._clock,
            tracer_factory=lambda run_id: build_tracer(run_id, env),
            agent_steps=() if code_only else None,
            llm_factory=self._llm_factory,
            draft_pack=draft_pack and not code_only,
        )

    def override(self, step: OverrideStep) -> RecordedOverride:
        """Record the RAG Status Override of ``step``."""
        self._clock.set(step.at)
        command = RagStatusOverride(
            kind="rag_status",
            run_id=step.run_id,
            target_id=step.target_id,
            status=step.status,
            reason=step.reason,
        )
        return override_weekly(command=command, runs_dir=self.runs_dir, clock=self._clock)

    def ask(self, run_id: str, question: str, at: datetime) -> AnsweredFollowup:
        """Ask ``question`` on run ``run_id`` at ``at``."""
        self._clock.set(at)
        env = self._env
        return ask_weekly(
            run_id=run_id,
            question=question,
            config_dir=self._config_dir,
            runs_dir=self.runs_dir,
            env=env,
            source_factory=self._source_factory,
            clock=self._clock,
            tracer_factory=lambda followup_id: build_tracer(followup_id, env),
            llm_factory=self._llm_factory,
        )

    def edit(self, run_id: str, request: str, at: datetime) -> AppliedEdit:
        """Apply the pack edit ``request`` to run ``run_id`` at ``at``."""
        self._clock.set(at)
        env = self._env
        return edit_pack_weekly(
            command=PackEditCommand(run_id=run_id, request=request),
            config_dir=self._config_dir,
            runs_dir=self.runs_dir,
            env=env,
            source_factory=self._source_factory,
            clock=self._clock,
            tracer_factory=lambda trace_id: build_tracer(trace_id, env),
            llm_factory=self._llm_factory,
        )

    def finalise(self, run_id: str, at: datetime) -> FinalisedRun:
        """Finalise run ``run_id`` at ``at``."""
        self._clock.set(at)
        return finalise_weekly(
            run_id=run_id,
            runs_dir=self.runs_dir,
            source_factory=self._source_factory,
            clock=self._clock,
        )


def _banner(origin: RecordingOrigin) -> str:
    return (
        f'<div class="{BANNER_CLASS}" role="note" style="background:#7a1f1f;color:#fff;'
        f'padding:8px 12px;font:600 14px sans-serif">{html.escape(BANNERS[origin])}</div>'
    )


def label_pages(root: Path, origin: RecordingOrigin) -> None:
    """Put the origin's banner at the top of every HTML page under ``root``, once.

    A final page keeps its read-only mode; its final folder's checksum no longer matches,
    which only the demo's output copy ever sees.
    """
    banner = _banner(origin)
    for page in sorted(root.rglob("*.html")):
        text = page.read_text(encoding="utf-8")
        if BANNER_CLASS in text:
            continue
        match = _BODY.search(text)
        at = match.end() if match else 0
        mode = stat.S_IMODE(page.stat().st_mode)
        page.chmod(mode | stat.S_IWUSR)  # a final page is read-only; it gets its label too
        page.write_text(f"{text[:at]}{banner}{text[at:]}", encoding="utf-8")
        page.chmod(mode)


def write_index(out: Path, origin: RecordingOrigin, outputs: Sequence[StepOutput]) -> Path:
    """Write the output root's index page: each step and where its outputs landed."""
    items: list[str] = []
    for output in outputs:
        links = "".join(
            f'<li><a href="{html.escape(rel)}">{html.escape(rel)}</a></li>'
            for rel in (Path(os.path.relpath(path, out)).as_posix() for path in output.paths)
        )
        items.append(f"<li>{html.escape(output.label)}<ul>{links}</ul></li>")
    page = out / INDEX_PAGE
    page.write_text(
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        "<title>Delivery copilot demo</title></head><body>"
        f"{_banner(origin)}<h1>Delivery copilot demo: UJ-1</h1>"
        f"<p>Origin of the answers: {html.escape(LABELS[origin])}.</p>"
        f"<ol>{''.join(items)}</ol></body></html>\n",
        encoding="utf-8",
    )
    return page


_SQLITE_HEADER: Final = b"SQLite format 3\x00"


def _sqlite_text(path: Path) -> str:
    """Every value of every table, one per line: raw pages put unrelated values side by side."""
    lines: list[str] = []
    # Read-only and immutable: the scan never writes the database or its -wal and -shm files.
    uri = f"{path.resolve().as_uri()}?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as connection:
        tables = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        for (table,) in tables.fetchall():
            quoted = str(table).replace('"', '""')
            for row in connection.execute(f'SELECT * FROM "{quoted}"'):  # noqa: S608  # a table name read from the file itself
                lines += [str(value) for value in row if value is not None]
    return "\n".join(lines)


def _text_of(path: Path) -> str:
    """A file's text for the scan; a zip's members and a database's values one by one."""
    with path.open("rb") as file:
        if file.read(len(_SQLITE_HEADER)) == _SQLITE_HEADER:
            return _sqlite_text(path)
    if zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as archive:
            return "\n".join(
                archive.read(name).decode("utf-8", errors="replace") for name in archive.namelist()
            )
    return path.read_bytes().decode("utf-8", errors="replace")


def scan_for_leaks(
    root: Path, secrets: Iterable[str]
) -> tuple[tuple[Path, tuple[LeakKind, ...]], ...]:
    """Return each file under ``root`` that leaks, relative to it, with the kinds found.

    A file's path under ``root`` (its folder and file names) is scanned with its contents.

    A leak is a secret value from ``secrets``, a credential shape, an email address, a phone
    number or a home-folder path (:func:`~delivery_copilot.domain.demo.find_leaks`).
    """
    redactor = leak_redactor(secrets)
    found: list[tuple[Path, tuple[LeakKind, ...]]] = []
    for path in sorted(p for p in root.rglob("*") if p.is_file()):
        relative = path.relative_to(root)
        kinds = find_leaks(f"{relative.as_posix()}\n{_text_of(path)}", redactor)
        if kinds:
            found.append((relative, kinds))
    return tuple(found)
