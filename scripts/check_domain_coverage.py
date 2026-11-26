"""Per-package coverage gate: the domain layer must reach 95% (engineering guidelines §5).

Reads the JSON report written by coverage.py. The gate is skipped while the domain
package has no statements, so the empty skeleton passes.

Usage: ``uv run python scripts/check_domain_coverage.py coverage.json``
"""

from __future__ import annotations

import json
import logging
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DOMAIN_PATH = "delivery_copilot/domain/"
DOMAIN_THRESHOLD_PERCENT = 95.0


@dataclass(frozen=True)
class GateResult:
    """Outcome of the domain coverage gate."""

    passed: bool
    message: str


# Any: the coverage.py JSON report is an untyped nested mapping.
def check_domain_coverage(
    report: Mapping[str, Any], threshold: float = DOMAIN_THRESHOLD_PERCENT
) -> GateResult:
    """Check line and branch coverage of the domain package against the threshold.

    Args:
        report: Parsed coverage.py JSON report.
        threshold: Minimum coverage in percent.

    Returns:
        Whether the gate passed, with a one-line explanation.
    """
    domain_files = [
        data
        for path, data in report.get("files", {}).items()
        if DOMAIN_PATH in path.replace("\\", "/")
    ]
    if not domain_files:
        # domain/__init__.py is always measured, so its absence means the report is wrong.
        return GateResult(False, "Domain coverage gate FAILED: report lists no domain files.")
    total = 0
    covered = 0
    for data in domain_files:
        summary = data["summary"]
        total += summary.get("num_statements", 0) + summary.get("num_branches", 0)
        covered += summary.get("covered_lines", 0) + summary.get("covered_branches", 0)
    if total == 0:
        return GateResult(True, "Domain coverage gate skipped: domain has no statements yet.")
    percent = 100 * covered / total
    passed = percent >= threshold
    verdict = "passed" if passed else "FAILED"
    return GateResult(
        passed, f"Domain coverage {verdict}: {percent:.1f}% (threshold {threshold:.0f}%)."
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Run the gate on a coverage JSON file.

    Returns:
        0 if the gate passed, 1 if coverage is too low, 2 if the report cannot be read.
    """
    args = sys.argv[1:] if argv is None else argv
    report_path = Path(args[0]) if args else Path("coverage.json")
    try:
        report = json.loads(report_path.read_text())
    except (OSError, json.JSONDecodeError) as error:
        logger.error("Cannot read coverage report %s: %s", report_path, error)
        return 2
    result = check_domain_coverage(report)
    if result.passed:
        logger.info(result.message)
        return 0
    logger.error(result.message)
    return 1


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    sys.exit(main())
