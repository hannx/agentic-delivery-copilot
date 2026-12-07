"""Find the verification gate's fail, revise and re-check sequences in a trace export.

Run ``uv run python scripts/find_gate_revision.py <DIR>/<run_id>.trace.json`` on the file
``copilot run --trace-export <DIR>`` wrote. It prints the run's Langfuse trace ID and, for each
revision round, the events to open in order: the analyst call whose Claims failed, the
``claim_revision`` span (what failed), the revision call and the ``claim_recheck`` span (what
passed). Exit code 0 if it found at least one round, 1 if the run had no gate revision, 2 if
the file is not a trace export. Nothing is sent anywhere.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from delivery_copilot.adapters.trace_file import read_trace_file
from delivery_copilot.domain.errors import TraceFileError
from delivery_copilot.domain.gate_trace import describe, find_gate_revisions

EXIT_NONE: Final = 1
EXIT_INVALID: Final = 2


def main(argv: Sequence[str] | None = None) -> int:
    """Print the gate revisions of one trace export; return the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("trace_file", type=Path, help="A <run_id>.trace.json export.")
    options = parser.parse_args(argv)
    try:
        export = read_trace_file(options.trace_file)
    except TraceFileError as error:
        sys.stderr.write(f"Error: {error}\n")
        return EXIT_INVALID
    revisions = find_gate_revisions(export.events)
    lines = describe(revisions, run_id=export.run_id, trace_id=export.trace_id)
    sys.stdout.write("\n".join(lines) + "\n")
    return 0 if revisions else EXIT_NONE


if __name__ == "__main__":
    sys.exit(main())
