"""Weekly meeting drafts: who attends, when, and the background lines.

Four meetings a week (times UTC): the Weekly Program status on Monday 09:30, the Finance sync
on Tuesday 14:00, Integrations and tax status on Tuesday 15:00 and the Data migration and
testing sync on Thursday 11:00. Background lines name only Work Items that are In Progress in
the tracker at the meeting and at the end of its week, and never a storyline or defect Work
Item. Planted lines (:mod:`mcp_delivery_data.transcripts.planted`) go in before the closing
line, each block kept together.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from delivery_contracts.transcripts import Participant, Transcript, Utterance
from delivery_contracts.work_items import WorkItemStatus
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.structure import ProgramStructure
from mcp_delivery_data.transcripts import lines
from mcp_delivery_data.work_items import WorkItemPlan

STATUS, FINANCE, TAX, DATA = 1, 2, 3, 4
"""Meeting numbers within a week, in time order."""
MEETING_TIMES: dict[int, tuple[int, int, int]] = {
    STATUS: (0, 9, 30),
    FINANCE: (1, 14, 0),
    TAX: (1, 15, 0),
    DATA: (3, 11, 0),
}
"""Meeting number: (weekday with Monday 0, hour, minute), UTC."""
FINANCE_TEAM_SIZE = 2
LEAD, OWNER = "Workstream Lead", "Process Owner"
FINANCE_TEAM_ROLES = ("Functional Consultant", "Business Analyst", "ERP Developer")


class TranscriptPlantingError(ValueError):
    """A meeting or a planted Transcript item cannot be drawn for this Program."""


@dataclass(frozen=True)
class Line:
    """One line of a meeting draft; ``tag`` names a planted line."""

    speaker_id: str
    text: str
    tag: str | None = None


@dataclass(frozen=True)
class Cast:
    """The Program's people, found by Workstream and role."""

    structure: ProgramStructure

    def people(self, workstream_id: str, roles: Iterable[str]) -> list[str]:
        """Person IDs holding one of ``roles`` in a Workstream, in ID order."""
        wanted = set(roles)
        return sorted(
            person.person_id
            for person in self.structure.people
            if person.role in wanted
            and self.structure.workstream_of[person.person_id] == workstream_id
        )

    def person(self, workstream_id: str, role: str) -> str:
        """The first person holding ``role`` in a Workstream.

        Raises:
            TranscriptPlantingError: If nobody holds it.
        """
        found = self.people(workstream_id, (role,))
        if not found:
            msg = f"no {role} in {workstream_id} to attend the meetings"
            raise TranscriptPlantingError(msg)
        return found[0]

    def first_name(self, person_id: str) -> str:
        """The first name of a person, from the Story 1.3 name pools."""
        display_name = next(
            p.display_name for p in self.structure.people if p.person_id == person_id
        )
        return display_name.split()[0]

    def role(self, person_id: str) -> str:
        """The role of a person."""
        return next(p.role for p in self.structure.people if p.person_id == person_id)

    def workstream_name(self, workstream_id: str) -> str:
        """The name of a Workstream."""
        return next(
            ws.name for ws in self.structure.workstreams if ws.workstream_id == workstream_id
        )

    def fixed_roster(self, number: int) -> tuple[str, ...]:
        """The people who attend a meeting every week (members drawn weekly are left out)."""
        rosters = {
            STATUS: (
                ("WS-FIN", LEAD),
                ("WS-SCM", LEAD),
                ("WS-INT", LEAD),
                ("WS-TST", "Test Lead"),
                ("WS-FIN", OWNER),
                ("WS-SCM", OWNER),
            ),
            FINANCE: (("WS-FIN", LEAD), ("WS-FIN", OWNER)),
            TAX: (("WS-INT", LEAD), ("WS-INT", "Integration Architect"), ("WS-FIN", OWNER)),
            DATA: (
                ("WS-INT", "Data Migration Specialist"),
                ("WS-TST", "Test Lead"),
                ("WS-TST", "UAT Coordinator"),
                ("WS-SCM", OWNER),
            ),
        }
        return tuple(self.person(ws, role) for ws, role in rosters[number])


def held_at(calendar: ProgramCalendar, week: int, number: int) -> datetime:
    """When meeting ``number`` of ``week`` starts."""
    weekday, hour, minute = MEETING_TIMES[number]
    return calendar.at(week, weekday, hour) + timedelta(minutes=minute)


def status_at(plan: WorkItemPlan, moment: datetime) -> WorkItemStatus | None:
    """The Work Item's status just before ``moment``; ``None`` before it exists."""
    changes = [c for c in plan.status_history if c.changed_at < moment]
    return changes[-1].status if changes else None


@dataclass(frozen=True)
class Tracker:
    """The Work Item plans a meeting may talk about."""

    plans: tuple[WorkItemPlan, ...]
    excluded: frozenset[str]
    calendar: ProgramCalendar

    def in_progress(
        self, week: int, moment: datetime, workstream_id: str, owner_id: str | None = None
    ) -> list[WorkItemPlan]:
        """In Progress at ``moment`` and at the end of ``week``; not planted; in ID order."""
        week_end = self.calendar.week_end(week)
        return sorted(
            (
                plan
                for plan in self.plans
                if plan.workstream_id == workstream_id
                and (owner_id is None or plan.owner_id == owner_id)
                and plan.work_item_id not in self.excluded
                and status_at(plan, moment) is WorkItemStatus.IN_PROGRESS
                and status_at(plan, week_end) is WorkItemStatus.IN_PROGRESS
            ),
            key=lambda plan: plan.work_item_id,
        )


@dataclass
class Draft:
    """One meeting before its utterances are numbered."""

    number: int
    week: int
    held_at: datetime
    participants: tuple[str, ...]
    body: list[Line]
    closer: Line
    planted: list[Line] = field(default_factory=list)

    @property
    def transcript_id(self) -> str:
        """``TR-WW-N``: the week and the meeting number in the week."""
        return f"TR-{self.week:02d}-{self.number}"

    def transcript(self, cast: Cast) -> tuple[Transcript, dict[str, str]]:
        """Number the utterances; return the Transcript and each planted tag's utterance ID."""
        tags: dict[str, str] = {}
        utterances: list[Utterance] = []
        for index, line in enumerate((*self.body, *self.planted, self.closer), start=1):
            utterance_id = f"{self.transcript_id}-U{index:02d}"
            utterances.append(
                Utterance(utterance_id=utterance_id, speaker_id=line.speaker_id, text=line.text)
            )
            if line.tag is not None:
                tags[line.tag] = utterance_id
        transcript = Transcript(
            transcript_id=self.transcript_id,
            week=self.week,
            held_at=self.held_at,
            participants=tuple(
                Participant(speaker_id=person_id, role=cast.role(person_id))
                for person_id in self.participants
            ),
            utterances=tuple(utterances),
        )
        return transcript, tags


@dataclass
class _Room:
    """What drafting one meeting needs."""

    rng: random.Random
    cast: Cast
    tracker: Tracker
    week: int
    moment: datetime
    used: set[str] = field(default_factory=set)

    def say(self, speaker_id: str, options: Sequence[str]) -> Line:
        text = self.rng.choice(options).format(
            week=self.week, name=self.cast.first_name(speaker_id)
        )
        return Line(speaker_id, text)

    def _fresh(self, workstream_id: str, owner_id: str | None) -> list[WorkItemPlan]:
        """In Progress Work Items not yet named in this meeting."""
        found = self.tracker.in_progress(self.week, self.moment, workstream_id, owner_id)
        return [plan for plan in found if plan.work_item_id not in self.used]

    def status(self, speaker_id: str, workstream_id: str, *, own: bool = False) -> Line:
        """A status line on an In Progress Work Item (the speaker's own first, if ``own``)."""
        candidates = self._fresh(workstream_id, speaker_id) if own else []
        candidates = candidates or self._fresh(workstream_id, None)
        if not candidates:
            name = self.cast.workstream_name(workstream_id)
            return Line(speaker_id, self.rng.choice(lines.NOTHING_LINES).format(workstream=name))
        plan = self.rng.choice(candidates)
        self.used.add(plan.work_item_id)
        text = self.rng.choice(lines.STATUS_LINES).format(
            work_item_id=plan.work_item_id, title=plan.title
        )
        return Line(speaker_id, text)


def draft_meetings(cast: Cast, tracker: Tracker, week: int, rng: random.Random) -> dict[int, Draft]:
    """Draw the four background meetings of ``week``."""
    drafts = (_status, _finance, _tax, _data)
    return {
        number: draft(
            _Room(rng, cast, tracker, week, held_at(tracker.calendar, week, number)), number
        )
        for number, draft in enumerate(drafts, start=1)
    }


def _draft(room: _Room, number: int, participants: tuple[str, ...], body: list[Line]) -> Draft:
    chair = participants[0]
    return Draft(
        number=number,
        week=room.week,
        held_at=room.moment,
        participants=participants,
        body=[room.say(chair, lines.OPENERS[number]), *body],
        closer=room.say(chair, lines.CLOSERS),
    )


def _status(room: _Room, number: int) -> Draft:
    roster = room.cast.fixed_roster(number)
    leads, owners = roster[:4], roster[4:]
    body = [
        room.status(lead, workstream_id)
        for lead, workstream_id in zip(leads, ("WS-FIN", "WS-SCM", "WS-INT", "WS-TST"), strict=True)
    ]
    body += [room.say(owner, lines.CLIENT_LINES) for owner in owners]
    return _draft(room, number, roster, body)


def _finance(room: _Room, number: int) -> Draft:
    lead, owner = room.cast.fixed_roster(number)
    team = room.cast.people("WS-FIN", FINANCE_TEAM_ROLES)
    members = sorted(room.rng.sample(team, FINANCE_TEAM_SIZE))
    body = [room.status(member, "WS-FIN", own=True) for member in members]
    body.append(room.say(owner, lines.CLIENT_LINES))
    return _draft(room, number, (lead, owner, *members), body)


def _tax(room: _Room, number: int) -> Draft:
    lead, architect, owner = room.cast.fixed_roster(number)
    developer = room.rng.choice(room.cast.people("WS-INT", ("Integration Developer",)))
    # The Process Owner speaks first, so a planted decoy (after the body) never follows
    # the Process Owner's own background line.
    body = [
        room.say(owner, lines.TAX_OWNER_LINES),
        room.status(developer, "WS-INT", own=True),
        room.say(architect, lines.ARCHITECT_LINES),
    ]
    return _draft(room, number, (lead, architect, developer, owner), body)


def _data(room: _Room, number: int) -> Draft:
    migration, test_lead, uat, owner = room.cast.fixed_roster(number)
    body = [
        room.say(migration, lines.MIGRATION_LINES),
        room.status(test_lead, "WS-TST"),
        room.say(uat, lines.UAT_LINES),
        room.say(owner, lines.CLIENT_LINES),
    ]
    return _draft(room, number, (test_lead, migration, uat, owner), body)
