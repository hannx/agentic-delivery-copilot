"""The finalisation demo: a refusal with its list, the fixes, then a final folder."""

from __future__ import annotations

from pathlib import Path

import pytest
from sample_pack_finalise import main


def test_the_demo_is_refused_then_fixed_then_final_and_can_run_again(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--out", str(tmp_path)]) == 0
    first = capsys.readouterr().out
    refusal, fixed = first.split("$ copilot edit", 1)
    assert "11 readiness checks failed" in refusal
    assert "steerco-pack-send-copy.pptx" in fixed
    assert "Nothing was sent" in fixed
    assert "cites [INT-999] → [INT-819]" in fixed
    assert main(["--out", str(tmp_path)]) == 0
    assert capsys.readouterr().out == first
