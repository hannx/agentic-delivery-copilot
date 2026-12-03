"""Owner demo: the pack's client-safe and number checks catch a seeded margin leak.

Run ``uv run python scripts/sample_pack_checks.py``. No model is called and no API key is
read: the Pack writer (Story 5.3) runs with a fake model on the Story 5.2 sample, whose Fact
Registry here also holds an internal figure, the margin vs plan (EUR 312,500). The fake
model's first draft says the margin out loud in a speaker note. Code checks every text of
the draft (Story 5.5): the client-safe check catches the term and the value, the Pack writer
is asked to revise with the failing location, and its clean revision passes. With
``--stubborn`` the model keeps the leak in both revisions, so the note stays in the draft as
an ``unverified`` open item and the Error Log holds one entry per attempt. The script prints
each attempt's failures, the Error Log and the unverified items.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from decimal import Decimal
from typing import Final

import anyio
from sample_pack_draft import sample_core_output, sample_inputs, sample_rest_output
from sample_steerco_pack import sample_registry

from delivery_contracts.error_log import ErrorLogEntry
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_writer import PackCoreOutput
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.application.pack_writer import write_checked_steerco_pack
from delivery_copilot.domain.pack_checks import UNVERIFIED, CheckedPackDraft
from delivery_copilot.domain.pack_writer_inputs import PackWriterInputs

RUN_ID: Final = "5-20261127T090000Z"
RECORDED_AT: Final = datetime(2026, 11, 28, 9, tzinfo=UTC)
MARGIN_FACT: Final = "margin_vs_plan.total"
LEAK_NOTE: Final = "Say the margin is EUR 312,500 so the sponsor sees the stakes."


@dataclass
class MemoryErrorLog:
    """An Error Log kept in memory, for the demo and the tests."""

    entries: list[ErrorLogEntry] = field(default_factory=list)

    def record_error(self, entry: ErrorLogEntry) -> None:
        """Keep ``entry``."""
        self.entries.append(entry)

    def error_log(self, program_id: str, run_id: str) -> tuple[ErrorLogEntry, ...]:
        """Return the entries of the run, in the order written."""
        return tuple(e for e in self.entries if (e.program_id, e.run_id) == (program_id, run_id))


class FixedClock:
    """Always the same time, so the demo prints the same every run."""

    def now(self) -> datetime:
        """Return the demo's fixed time."""
        return RECORDED_AT


def leak_registry() -> FactRegistry:
    """The sample's client-safe facts plus the internal margin vs plan, as code computes it."""
    registry = sample_registry()
    registry.add(
        Fact.model_validate(  # the audience (internal) comes from the namespace rule
            {
                "fact_id": MARGIN_FACT,
                "value": Decimal(312500),
                "unit": FactUnit.MONEY,
                "currency": "EUR",
                "sources": (SourceReference(dataset="rate_card"),),
            }
        )
    )
    return registry


def leak_inputs() -> PackWriterInputs:
    """The Pack writer's sample inputs on :func:`leak_registry` (the request stays client-safe)."""
    return replace(sample_inputs(), registry=leak_registry())


def leaky_core_output() -> PackCoreOutput:
    """The core as a careless model drafts it: the margin in the Risks speaker note."""
    core = sample_core_output()
    return core.model_copy(update={"notes": core.notes.model_copy(update={"risks": (LEAK_NOTE,)})})


def checked_draft(*, stubborn: bool = False) -> tuple[CheckedPackDraft, MemoryErrorLog]:
    """Run the checked Pack writer on the fake model; return the draft and the Error Log."""
    revised = leaky_core_output() if stubborn else sample_core_output()
    canned = [leaky_core_output(), sample_rest_output(), revised, leaky_core_output()]
    llm = FakeLLM({AgentRole.PACK_WRITER: canned[: 4 if stubborn else 3]})
    log = MemoryErrorLog()

    async def write() -> CheckedPackDraft:
        return await write_checked_steerco_pack(
            llm, leak_inputs(), error_log=log, clock=FixedClock(), run_id=RUN_ID
        )

    return anyio.run(write), log


def _report(checked: CheckedPackDraft, log: MemoryErrorLog) -> str:
    lines: list[str] = []
    for attempt, failures in enumerate(checked.attempts, start=1):
        verdict = "passed" if not failures else f"{len(failures)} failed check(s)"
        lines.append(f"Attempt {attempt}: {verdict}")
        lines += [f"  - {f.result.check}: {f.result.detail}" for f in failures]
    result = "passed" if checked.passed else "unverified text kept for the DM"
    lines += ["", f"Revisions: {checked.revisions}; result: {result}", "", "Error Log:"]
    lines += [f"- {e.error_type.value} ({e.found_by}): {e.detail}" for e in log.entries] or [
        "- (empty)"
    ]
    unverified = [i for i in checked.draft.open_items if i.text.startswith(UNVERIFIED)]
    lines += ["", "Unverified open items:"]
    lines += [f"- {i.location}: {i.text}" for i in unverified] or ["- (none)"]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Run the demo and print what the checks found."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument(
        "--stubborn", action="store_true", help="the model keeps the leak in both revisions"
    )
    args = parser.parse_args(argv)
    checked, log = checked_draft(stubborn=args.stubborn)
    sys.stdout.write(_report(checked, log))
    return 0


if __name__ == "__main__":
    sys.exit(main())
