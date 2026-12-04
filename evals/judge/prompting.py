"""The judge prompt: the rubric is the rule, the text and its evidence are marked as data."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Final

from delivery_copilot.domain.untrusted_text import mark_untrusted
from evals.judge.items import JudgeItem
from evals.judge.port import JudgeRequest
from evals.judge.rubrics import Rubric, RubricId, RubricStatus, short_hash

PROMPT: Final = (Path(__file__).resolve().parent / "prompt.md").read_text(encoding="utf-8")
RUBRIC_PLACE: Final = "{{RUBRIC}}"
TEXT_HEAD: Final = "Text to score:"
EVIDENCE_HEAD: Final = "Evidence it cites:"
REMINDER: Final = (
    "Your previous answer could not be used. Answer only with JSON holding `reason`, one or two "
    "sentences, and then `score`, a whole number from 1 to 5."
)
SAMPLE_RUBRIC: Final = Rubric(RubricId.CLAIM_SUPPORT, "Title", "Text", RubricStatus.DRAFT, "")
SAMPLE_ITEM: Final = JudgeItem(
    rubric=RubricId.CLAIM_SUPPORT, text="Text", evidence="Evidence", part="", location=""
)


def judge_version(model: str) -> str:
    """The version of the judge: it changes with the model and with anything it is asked."""
    sample = with_reminder(build_request(SAMPLE_ITEM, SAMPLE_RUBRIC))
    return short_hash(json.dumps([model, sample.system, sample.user]))


def build_request(item: JudgeItem, rubric: Rubric) -> JudgeRequest:
    """Return the question to the judge about ``item``."""
    blocks = [f"{TEXT_HEAD}\n{mark_untrusted(item.text)}"]
    if item.evidence:
        blocks.append(f"{EVIDENCE_HEAD}\n{mark_untrusted(item.evidence)}")
    return JudgeRequest(
        system=PROMPT.replace(RUBRIC_PLACE, f"{rubric.title}\n\n{rubric.text}"),
        user="\n\n".join(blocks),
    )


def with_reminder(request: JudgeRequest) -> JudgeRequest:
    """``request`` for the second ask: the same question alone would get the same answer."""
    return replace(request, user=f"{request.user}\n\n{REMINDER}")
