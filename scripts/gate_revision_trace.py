"""Owner demo: a fake-model run whose trace shows the gate catch a Claim and the analyst fix it.

Run ``uv run python scripts/gate_revision_trace.py --out out/traces``. It runs one Weekly Run
(week 5 by default) with canned analyst outputs: the Risk Analyst first cites a Work Item that
does not exist (``INT-999``), the verification gate sends that Claim back, and the revision
cites the real ``INT-819`` and passes. The run's redacted trace is written to
``<out>/<run_id>.trace.json`` and the fail, revise and re-check sequence found in it is
printed. No API key, no model call, no network: the trace stays local. Exit code 0 if the
sequence ends with the Claim passing, 1 otherwise.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from demo_fake_run import (
    DEMO_RUNS_DIR,
    DEP_ITEM,
    REHEARSAL,
    FakeAnalysts,
    risk_output,
    run_demo_week,
)
from fake_support_verifier import FakeVerdicts
from pydantic import BaseModel

from delivery_contracts.claim_revision import ClaimRevisionOutput, RevisedClaim
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.signals import WorkItemCitation
from delivery_copilot.adapters.trace_file import read_trace_file
from delivery_copilot.bootstrap.weekly_run import REPO_ROOT, trace_export_file
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.gate_trace import describe, find_gate_revisions

DEFAULT_OUT: Final = REPO_ROOT / "out" / "traces"
GATE_RUNS_DIR: Final = DEMO_RUNS_DIR.parent / "gate-revision"
"""Its own runs folder, so these runs never mix with the demo weeks."""
UNKNOWN_ITEM: Final = "INT-999"
"""A Work Item ID the synthetic Program does not hold."""
LOCATION: Final = "raid_entries[0].description"


def wrong_citation_output() -> RiskAnalystOutput:
    """The Risk Analyst's output, its first Risk citing a Work Item that does not exist."""
    data = risk_output().model_dump(mode="json")
    data["raid_entries"][0]["description"]["citations"] = [
        {"kind": "work_item", "work_item_id": UNKNOWN_ITEM}
    ]
    return RiskAnalystOutput.model_validate(data)


FIX: Final = ClaimRevisionOutput(
    claims=(
        RevisedClaim(
            location=LOCATION,
            text=REHEARSAL,
            citations=(WorkItemCitation(work_item_id=DEP_ITEM["work_item_id"]),),
        ),
    )
)
"""The revision: the same Claim citing the real Work Item."""


class RevisingAnalysts(FakeAnalysts):
    """The fake analysts, with a Risk Analyst that cites a wrong Work Item and then fixes it."""

    def canned(self) -> dict[AgentRole, Sequence[BaseModel] | FakeVerdicts]:
        """As the others, with the wrong Citation first and its fix second."""
        answers = super().canned()
        answers[AgentRole.RISK_ANALYST] = [wrong_citation_output(), FIX]
        return answers


def main(argv: Sequence[str] | None = None) -> int:
    """Run the week, print the gate revision found in its trace; return the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="Where the trace goes.")
    parser.add_argument("--week", type=int, default=5, help="Program week to run (default 5).")
    parser.add_argument("--runs-dir", type=Path, default=GATE_RUNS_DIR, help="Root of the runs.")
    options = parser.parse_args(argv)
    try:
        started = run_demo_week(
            week=options.week,
            runs_dir=options.runs_dir,
            analysts=RevisingAnalysts(),
            trace_export=options.out,
        )
        path = trace_export_file(options.out, started.record.run_id)
        export = read_trace_file(path)
    except CopilotError as error:
        sys.stderr.write(f"Error: {error}\n")
        return 1
    revisions = find_gate_revisions(export.events)
    lines = (
        f"Run {started.record.run_id} (fake analysts, no model call).",
        f"Trace export: {path}",
        *describe(revisions, run_id=export.run_id, trace_id=export.trace_id),
    )
    sys.stdout.write("\n".join(lines) + "\n")
    return 0 if revisions and revisions[-1].passed else 1


if __name__ == "__main__":
    sys.exit(main())
