"""The answer key: what the copilot should find each week, computed from the snapshots.

Every detection week comes from a rule in :mod:`mcp_delivery_data.detection` applied to the
rendered weekly snapshots; the storyline plan only says which records belong to which
storyline. The key is written as stable JSON to ``<out>/<seed>/answer_key.json``, a folder
under ``evals/`` that the source server cannot reach, never into the data folder.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from delivery_contracts.answer_key import (
    AnswerKey,
    ExpectedCRCandidate,
    ExpectedDataDefect,
    ExpectedFinanceFigures,
    ExpectedIssue,
    ExpectedRagStatus,
    ExpectedRisk,
    ExpectedSignal,
    RagStatus,
    RagSubjectType,
    Storyline,
    WeeklyAnswerKey,
)
from delivery_contracts.work_items import WorkItemStatus
from mcp_delivery_data import detection
from mcp_delivery_data.expected_findings import (
    Entry,
    background_entries,
    defect_entries,
    storyline_entries,
    transcript_entries,
)
from mcp_delivery_data.finance_figures import finance_figures
from mcp_delivery_data.snapshots import GeneratedProgram, Snapshot, snapshot
from mcp_delivery_data.storylines import StorylinePlan
from mcp_delivery_data.storylines import bank_gateway as sl1
from mcp_delivery_data.storylines import finance_bugs as sl4
from mcp_delivery_data.storylines import item_master as sl5
from mcp_delivery_data.storylines import master_data_readiness as sl2
from mcp_delivery_data.storylines import scope_creep as sl3
from mcp_delivery_data.storylines import tax_api as sl6

logger = logging.getLogger(__name__)

ANSWER_KEY_FILE = "answer_key.json"
PLANTED_FINANCE_BUGS = len(sl4.COSMETIC_BUGS) + len(sl4.REAL_BUGS)


class StorylineNotDetectedError(RuntimeError):
    """A planted storyline is never detected by its rule in the rendered snapshots."""


@dataclass(frozen=True)
class _Findings:
    """Everything computed from the snapshots, once for all weeks."""

    views: tuple[Snapshot, ...]
    finance: tuple[ExpectedFinanceFigures, ...]
    storylines: tuple[Storyline, ...]
    entries: tuple[Entry, ...]
    rag: dict[int, tuple[ExpectedRagStatus, ...]]


def _required(week: int | None, storyline_id: str, start: int) -> int:
    if week is None:
        msg = f"{storyline_id} is never detected in the snapshots"
        raise StorylineNotDetectedError(msg)
    if week < start:
        msg = f"{storyline_id} is detected in week {week}, before its start week {start}"
        raise StorylineNotDetectedError(msg)
    return week


def _starts(plan: StorylinePlan) -> dict[str, int]:
    """Start week of each storyline, as planted."""
    return {
        sl1.STORYLINE_ID: plan.bank_gateway.start_week,
        sl2.STORYLINE_ID: plan.master_data.start_week,
        sl3.STORYLINE_ID: plan.scope_creep.start_week,
        sl4.STORYLINE_ID: plan.finance_bugs.start_week,
        sl5.STORYLINE_ID: plan.item_master.start_week,
        sl6.STORYLINE_ID: plan.tax_api.start_week,
    }


def _both(first: int | None, second: int | None) -> int | None:
    """The first week two pieces of evidence are both in the data, if they ever are."""
    return None if first is None or second is None else max(first, second)


def _storyline_weeks(
    program: GeneratedProgram,
    views: Sequence[Snapshot],
    finance: Sequence[ExpectedFinanceFigures],
) -> dict[str, int]:
    """Detection week of each storyline, by its script's rule over the snapshots.

    SL-1's rule (Integrations overspend) is not specific to the storyline, so it counts
    only from SL-1's start week. SL-6 is detected in the first week both the Blocked
    connector and the Integration Architect's quote are in the data.

    Raises:
        StorylineNotDetectedError: If a storyline is never detected, or before it starts.
    """
    plan = program.storylines
    starts = _starts(plan)
    heard = detection.utterance_weeks(views)
    reopened = detection.first_status_weeks(views, WorkItemStatus.REOPENED)
    blocked = detection.first_status_weeks(views, WorkItemStatus.BLOCKED)
    weeks = {
        sl1.STORYLINE_ID: detection.first_overspend_week(
            finance, sl1.WORKSTREAM_ID, starts[sl1.STORYLINE_ID]
        ),
        sl2.STORYLINE_ID: detection.readiness_at_risk_week(views),
        sl3.STORYLINE_ID: reopened.get(plan.scope_creep.work_item_id),
        sl4.STORYLINE_ID: detection.open_bug_count_week(
            views, sl4.WORKSTREAM_ID, PLANTED_FINANCE_BUGS
        ),
        sl5.STORYLINE_ID: detection.blocked_critical_dependency_weeks(views).get(
            plan.item_master.dependency_id
        ),
        sl6.STORYLINE_ID: _both(
            blocked.get(plan.tax_api.work_item_id), heard.get(program.transcripts.tax_quote_id)
        ),
    }
    return {
        storyline_id: _required(week, storyline_id, starts[storyline_id])
        for storyline_id, week in weeks.items()
    }


def _storylines(plan: StorylinePlan, detected: dict[str, int]) -> tuple[Storyline, ...]:
    names = {m.STORYLINE_ID: m.NAME for m in (sl1, sl2, sl3, sl4, sl5, sl6)}
    return tuple(
        Storyline(
            storyline_id=storyline_id,
            name=names[storyline_id],
            start_week=start,
            detection_week=detected[storyline_id],
        )
        for storyline_id, start in _starts(plan).items()
    )


_RANK = {RagStatus.GREEN: 0, RagStatus.AMBER: 1, RagStatus.RED: 2}
_WS, _MS = RagSubjectType.WORKSTREAM, RagSubjectType.MILESTONE


@dataclass(frozen=True)
class _RagRule:
    """A subject has at least ``status`` from week ``first`` (until before ``until``)."""

    subject: tuple[RagSubjectType, str]
    status: RagStatus
    storyline_id: str | None
    first: int
    until: int | None = None

    def applies(self, week: int) -> bool:
        return week >= self.first and (self.until is None or week < self.until)


def _rag_rules(
    plan: StorylinePlan, detected: dict[str, int], views: Sequence[Snapshot]
) -> list[_RagRule]:
    """The script's RAG Status rule as one entry per subject, status and week range."""
    mock_cutover = plan.item_master.milestone_id
    amber = RagStatus.AMBER
    rules = [
        _RagRule((_WS, sl1.WORKSTREAM_ID), amber, sl1.STORYLINE_ID, detected[sl1.STORYLINE_ID]),
        _RagRule(
            (_MS, plan.master_data.milestone_id),
            amber,
            sl2.STORYLINE_ID,
            detected[sl2.STORYLINE_ID],
        ),
        _RagRule(
            (_WS, sl4.WORKSTREAM_ID),
            amber,
            sl4.STORYLINE_ID,
            detected[sl4.STORYLINE_ID],
            detection.all_done_week(views, plan.finance_bugs.real_ids),
        ),
        _RagRule((_MS, mock_cutover), amber, sl5.STORYLINE_ID, detected[sl5.STORYLINE_ID]),
    ]
    for milestone_id, week in detection.late_milestone_weeks(views).items():
        storyline_id = sl5.STORYLINE_ID if milestone_id == mock_cutover else None
        rules.append(_RagRule((_MS, milestone_id), RagStatus.RED, storyline_id, week))
        if milestone_id == mock_cutover:
            rules.append(_RagRule((_WS, sl5.WORKSTREAM_ID), RagStatus.RED, sl5.STORYLINE_ID, week))
    return rules


def _rag_statuses(
    plan: StorylinePlan, detected: dict[str, int], views: Sequence[Snapshot]
) -> dict[int, tuple[ExpectedRagStatus, ...]]:
    """RAG Status of every Workstream and Milestone per week, by the script's rule.

    Green unless a detected storyline threatens the subject (Amber); Red when a Milestone
    with a penalty or bonus is forecast after its baseline date (that Milestone, and
    Integrations for Mock Cutover). Finance with mostly cosmetic open bugs is Amber, never
    Red (D1), until its real bugs are closed. The most severe status wins.
    """
    rules = _rag_rules(plan, detected, views)
    subjects = [(_WS, ws.workstream_id) for ws in views[-1].workstreams]
    subjects += [(_MS, m.milestone_id) for m in views[-1].milestones]
    by_week: dict[int, tuple[ExpectedRagStatus, ...]] = {}
    for view in views:
        current: dict[tuple[RagSubjectType, str], tuple[RagStatus, str | None]] = {
            subject: (RagStatus.GREEN, None) for subject in subjects
        }
        for rule in rules:
            if rule.applies(view.week) and _RANK[rule.status] > _RANK[current[rule.subject][0]]:
                current[rule.subject] = (rule.status, rule.storyline_id)
        by_week[view.week] = tuple(
            ExpectedRagStatus(
                subject_type=subject_type,
                subject_id=subject_id,
                status=status,
                storyline_id=storyline_id,
            )
            for (subject_type, subject_id), (status, storyline_id) in current.items()
        )
    return by_week


def _findings(program: GeneratedProgram) -> _Findings:
    weeks = range(1, program.structure.program.weeks + 1)
    views = tuple(snapshot(program, week) for week in weeks)
    finance = tuple(finance_figures(view) for view in views)
    plan = program.storylines
    detected = _storyline_weeks(program, views, finance)
    storylines = _storylines(plan, detected)
    starts = {s.storyline_id: s.start_week for s in storylines}
    entries = (
        background_entries(plan, starts, detected[sl1.STORYLINE_ID], views, finance)
        + storyline_entries(plan, program.transcripts, detected, views)
        + transcript_entries(plan, program.transcripts, views)
        + defect_entries(views)
    )
    return _Findings(
        views=views,
        finance=finance,
        storylines=storylines,
        entries=tuple(entries),
        rag=_rag_statuses(plan, detected, views),
    )


def _weekly(findings: _Findings, week: int) -> WeeklyAnswerKey:
    listed = [e.item for e in findings.entries if e.first <= week <= e.last]
    return WeeklyAnswerKey(
        week=week,
        signals=tuple(i for i in listed if isinstance(i, ExpectedSignal)),
        risks=tuple(i for i in listed if isinstance(i, ExpectedRisk)),
        issues=tuple(i for i in listed if isinstance(i, ExpectedIssue)),
        cr_candidates=tuple(i for i in listed if isinstance(i, ExpectedCRCandidate)),
        data_defects=tuple(i for i in listed if isinstance(i, ExpectedDataDefect)),
        rag_statuses=findings.rag[week],
        finance=findings.finance[week - 1],
    )


def _check_week(program: GeneratedProgram, week: int) -> None:
    weeks = program.structure.program.weeks
    if not 1 <= week <= weeks:
        msg = f"week must be within the Program (1-{weeks}), got {week}"
        raise ValueError(msg)


def weekly_answer_key(program: GeneratedProgram, week: int) -> WeeklyAnswerKey:
    """Return what the copilot should find in ``week``.

    Raises:
        ValueError: If ``week`` is outside the Program.
    """
    _check_week(program, week)
    return _weekly(_findings(program), week)


def build_answer_key(program: GeneratedProgram) -> AnswerKey:
    """Return the full, validated answer key of a generated Program.

    Raises:
        StorylineNotDetectedError: If a planted storyline is never detected by its rule.
    """
    findings = _findings(program)
    return AnswerKey(
        program_id=program.structure.program.program_id,
        storylines=findings.storylines,
        weeks=tuple(_weekly(findings, view.week) for view in findings.views),
        follow_up=program.context.follow_up,
    )


def save_answer_key(key: AnswerKey, seed: int, out_root: Path) -> Path:
    """Write a built answer key as stable JSON to ``<out_root>/<seed>/answer_key.json``."""
    folder = out_root / str(seed)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ANSWER_KEY_FILE
    text = json.dumps(key.model_dump(mode="json"), sort_keys=True, indent=2) + "\n"
    path.write_text(text, encoding="utf-8")
    logger.info("Wrote the answer key to %s", path)
    return path


def write_answer_key(program: GeneratedProgram, out_root: Path) -> Path:
    """Build the answer key and write it to ``<out_root>/<seed>/answer_key.json``."""
    return save_answer_key(build_answer_key(program), program.seed, out_root)
