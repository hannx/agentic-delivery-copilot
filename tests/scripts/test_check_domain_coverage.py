"""The per-package domain coverage gate (domain >= 95%, skipped while empty)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from check_domain_coverage import check_domain_coverage, main

DOMAIN_FILE = "src/delivery_copilot/domain/fact_registry.py"
ADAPTER_FILE = "src/delivery_copilot/adapters/sqlite_state.py"


# Any: mirrors the untyped JSON report written by coverage.py.
def _report(files: dict[str, tuple[int, int, int, int]]) -> dict[str, Any]:
    """Build a coverage JSON report: path -> (statements, covered, branches, covered)."""
    return {
        "files": {
            path: {
                "summary": {
                    "num_statements": statements,
                    "covered_lines": covered,
                    "num_branches": branches,
                    "covered_branches": covered_branches,
                }
            }
            for path, (statements, covered, branches, covered_branches) in files.items()
        }
    }


def test_gate_is_skipped_while_domain_has_no_statements() -> None:
    result = check_domain_coverage(
        _report({"src/delivery_copilot/domain/__init__.py": (0, 0, 0, 0)})
    )
    assert result.passed
    assert "skipped" in result.message


def test_gate_fails_when_report_has_no_domain_files() -> None:
    # A report that never mentions domain means the paths are wrong, not that domain is fine.
    result = check_domain_coverage(_report({ADAPTER_FILE: (10, 1, 0, 0)}))
    assert not result.passed
    assert "no domain files" in result.message


def test_gate_fails_below_95_percent() -> None:
    result = check_domain_coverage(_report({DOMAIN_FILE: (100, 90, 0, 0)}))
    assert not result.passed
    assert "90.0%" in result.message


def test_gate_passes_at_exactly_95_percent() -> None:
    result = check_domain_coverage(_report({DOMAIN_FILE: (100, 95, 0, 0)}))
    assert result.passed


def test_gate_counts_branches_and_ignores_other_packages() -> None:
    # Domain: (18 lines + 1 branch) / (20 + 2) = 86.4%; the fully covered adapter must not lift it.
    report = _report({DOMAIN_FILE: (20, 18, 2, 1), ADAPTER_FILE: (100, 100, 0, 0)})
    result = check_domain_coverage(report)
    assert not result.passed
    assert "86.4%" in result.message


def test_main_returns_exit_code_from_report_file(tmp_path: Path) -> None:
    failing = tmp_path / "failing.json"
    failing.write_text(json.dumps(_report({DOMAIN_FILE: (10, 5, 0, 0)})))
    passing = tmp_path / "passing.json"
    passing.write_text(json.dumps(_report({DOMAIN_FILE: (10, 10, 0, 0)})))
    assert main([str(failing)]) == 1
    assert main([str(passing)]) == 0


def test_main_reports_missing_file_without_traceback(tmp_path: Path) -> None:
    assert main([str(tmp_path / "absent.json")]) == 2


def test_main_reports_invalid_json_without_traceback(tmp_path: Path) -> None:
    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    assert main([str(broken)]) == 2
