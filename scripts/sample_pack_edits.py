"""Owner demo: conversational edits of the SteerCo Pack, with versions and an edit log.

Run ``uv run python scripts/sample_pack_edits.py``. No model is called and no API key is
read: the conversational editor (Story 5.6) is a fake model with two canned edits. The Pack
writer's sample draft (Story 5.3) is saved as version 1 of a run under
``out/pack-edits/runs/`` (``--out`` to change it), so every version can be opened after the
demo; the demo run's folder is replaced on each run.
The first edit shortens a decision title: code applies it, checks the changed text and
writes version 2 with no warning. The second edit, asked to "explain the budget pressure",
writes the margin into the Risks speaker note: code still writes version 3, but warns
internal financials at that note and writes an Error Log entry. The script prints each
edit as ``copilot edit`` does, then the edit log (one row per version, no slide text) with
the version and edit counts, and the Error Log.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final

import anyio
from sample_pack_checks import FixedClock, MemoryErrorLog, leak_registry
from sample_pack_draft import sample_draft

from delivery_contracts.facts import Fact
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_editor import PackEditOutput, TextChange
from delivery_contracts.program_config import SourceConfig
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.application.pack_edits import (
    AppliedEdit,
    handle_pack_edit,
    save_first_pack_version,
)
from delivery_copilot.cli.edit import edit_text
from delivery_copilot.domain.history import StoredRun
from delivery_copilot.domain.pack_edits import PackEditCommand
from delivery_copilot.domain.pack_versions import PackEditEntry, PackEditLog
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.ports.llm import LLMPort

DEFAULT_OUT: Final = Path("out/pack-edits")
PROGRAM_ID: Final = "PRG-ERP"
RUN_ID: Final = "05-20261201T090508Z"
CREATED_AT: Final = datetime(2026, 12, 1, 9, 5, 8, tzinfo=UTC)
CLEAN_REQUEST: Final = "Shorten the first decision title"
LEAK_REQUEST: Final = "Explain the budget pressure in the risk note"
CLEAN_EDIT: Final = PackEditOutput(
    summary="Shorter title for the rehearsal decision",
    changes=(
        TextChange(
            location="decisions[0].title", new_text="A third rehearsal protects the go-live"
        ),
    ),
)
LEAK_EDIT: Final = PackEditOutput(
    summary="Risk note explains the budget pressure",
    changes=(
        TextChange(
            location="notes.risks[0]",
            new_text="Say the vendor slip eats into our margin, so the sponsor must escalate.",
        ),
    ),
)


def demo_record() -> RunRecord:
    """The demo run: week 5 of the sample Program, in review."""
    return RunRecord(
        run_id=RUN_ID,
        program_id=PROGRAM_ID,
        week=5,
        request=None,
        created_at=CREATED_AT,
        datasets=(),
        gaps=(),
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
    )


@dataclass
class MemoryPackState(MemoryErrorLog):
    """The demo run's state in memory: the run with its facts, its edit log, its Error Log."""

    edits: list[PackEditEntry] = field(default_factory=list)
    facts: tuple[Fact, ...] = field(default_factory=lambda: tuple(leak_registry()))

    def stored_run(self, program_id: str, run_id: str) -> StoredRun | None:
        """Return the demo run, in review; None for any other run."""
        if (program_id, run_id) != (PROGRAM_ID, RUN_ID):
            return None
        return StoredRun(
            record=demo_record(), previous_run_id=None, signals=(), figures=(), facts=self.facts
        )

    def followup_facts(self, program_id: str, run_id: str) -> tuple[Fact, ...]:
        """The demo run has no Follow-up facts."""
        del program_id, run_id
        return ()

    def record_pack_edit(self, entry: PackEditEntry) -> None:
        """Append ``entry``; a version out of order is refused."""
        PackEditLog((*self.edits, entry))
        self.edits.append(entry)

    def pack_edit_log(self, program_id: str, run_id: str) -> PackEditLog:
        """Return the demo run's edit log."""
        del program_id, run_id
        return PackEditLog(tuple(self.edits))


@dataclass(frozen=True)
class DemoResult:
    """What the demo did: both applied edits and the state they left."""

    edits: tuple[AppliedEdit, ...]
    state: MemoryPackState


def run_demo(runs_root: Path) -> DemoResult:
    """Save version 1 under ``runs_root``, apply the clean and the leaking edit."""
    record, store, state = demo_record(), FileRunStore(runs_root), MemoryPackState()
    store.create_run(record)
    save_first_pack_version(
        sample_draft(), record=record, store=store, edit_log=state, clock=FixedClock()
    )
    llm = FakeLLM({AgentRole.CONVERSATIONAL_EDITOR: [CLEAN_EDIT, LEAK_EDIT]})

    def editor(run: RunRecord) -> LLMPort:
        del run
        return llm

    async def edit(request: str) -> AppliedEdit:
        return await handle_pack_edit(
            PackEditCommand(run_id=RUN_ID, request=request),
            program_id=PROGRAM_ID,
            state=state,
            store=store,
            llm_factory=editor,
            clock=FixedClock(),
        )

    applied = tuple(anyio.run(edit, request) for request in (CLEAN_REQUEST, LEAK_REQUEST))
    return DemoResult(applied, state)


def _log_lines(state: MemoryPackState) -> list[str]:
    log = state.pack_edit_log(PROGRAM_ID, RUN_ID)
    lines = ["Edit log (no slide text):"]
    for entry in log.entries:
        where = f" at {', '.join(entry.locations)}" if entry.locations else ""
        warned = ", ".join(kind.value for kind in entry.warnings) or "none"
        lines.append(f"- v{entry.version}: {entry.summary}{where}; warnings: {warned}")
    lines.append(f"Versions: {log.version_count}; edits: {log.edit_count}")
    return lines


def report(result: DemoResult) -> str:
    """Return the demo's printout."""
    lines = [f"Version 1 written: the Pack writer's first draft of run {RUN_ID}", ""]
    for request, applied in zip((CLEAN_REQUEST, LEAK_REQUEST), result.edits, strict=True):
        lines += [f'copilot edit --run {RUN_ID} "{request}"', edit_text(applied), ""]
    lines += [*_log_lines(result.state), "", "Error Log:"]
    lines += [f"- {e.error_type.value} ({e.found_by}): {e.detail}" for e in result.state.entries]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Run the demo under ``--out`` and print what happened."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where the run is written")
    out: Path = parser.parse_args(argv).out
    root = out / "runs"
    shutil.rmtree(root / PROGRAM_ID / RUN_ID, ignore_errors=True)  # the demo's own run only
    here = f"{Path.cwd().resolve()}/"
    sys.stdout.write(report(run_demo(root)).replace(here, ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
