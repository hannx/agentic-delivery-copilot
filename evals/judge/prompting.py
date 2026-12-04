"""The judge prompt: the rubric is the rule, the text and its evidence are marked as data."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Final

from delivery_copilot.domain.untrusted_text import mark_untrusted
from evals.judge.items import JudgeItem
from evals.judge.port import JudgeRequest
from evals.judge.rubrics import Rubric, short_hash

PROMPT: Final = (Path(__file__).resolve().parent / "prompt.md").read_text(encoding="utf-8")
RUBRIC_PLACE: Final = "{{RUBRIC}}"


def judge_version(model: str) -> str:
    """The version of the judge: it changes with the model and with the prompt."""
    return short_hash(json.dumps([model, PROMPT]))


def build_request(item: JudgeItem, rubric: Rubric) -> JudgeRequest:
    """Return the question to the judge about ``item``."""
    blocks = [f"Text to score:\n{mark_untrusted(item.text)}"]
    if item.evidence:
        blocks.append(f"Evidence it cites:\n{mark_untrusted(item.evidence)}")
    return JudgeRequest(
        system=PROMPT.replace(RUBRIC_PLACE, f"{rubric.title}\n\n{rubric.text}"),
        user="\n\n".join(blocks),
    )
