"""The verification gate's fail, revise and re-check sequences, found in a run's trace (FR-66).

The gate records one ``claim_revision`` event per analyst and round, holding the failing
Claims and their failed checks, and one ``claim_recheck`` event once the revised Claims were
checked again, naming what passed and what still fails. Analysts run in parallel, so events
are paired by role and order, not by IDs: the failing call is the last ``agent_call`` of the
role before the ``claim_revision``, the revision call the first one after it, and the
re-check the first ``claim_recheck`` of the role and attempt after it, each searched only up to
the role's next ``claim_revision``. A round passed only if its re-check names every location sent
back as passed, and a re-check recorded as an error crashed. Real Agent SDK calls use the role
as their name too, so the same pairing works on a real run's export.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from delivery_copilot.domain.redaction import JsonLike
from delivery_copilot.domain.tracing import TraceEvent, TraceKind

CLAIM_REVISION_EVENT: Final = "claim_revision"
"""The name of a revision round's trace event."""
CLAIM_RECHECK_EVENT: Final = "claim_recheck"
"""The name of the trace event that records a revision round's re-check."""
RECHECK_CRASHED: Final = "re-check crashed"


@dataclass(frozen=True)
class TracedEvent:
    """One event of a trace and its position in it (1 for the first event)."""

    number: int
    event: TraceEvent


@dataclass(frozen=True)
class GateRevision:
    """One revision round of one analyst, as its trace shows it.

    Attributes:
        role: The analyst's role, e.g. ``risk_analyst``.
        part: The analyst's step, e.g. ``risk``, if the event names it.
        attempt: The attempt the revision makes (2 for the first revision), if named.
        failing_call: The call whose Claims failed; None if the trace holds none before.
        revision: The ``claim_revision`` event: what failed was sent back.
        revision_call: The analyst's revision call; None if the trace holds none after.
        recheck: The ``claim_recheck`` event; None if the round ended before it.
    """

    role: str
    part: str | None
    attempt: int | None
    failing_call: TracedEvent | None
    revision: TracedEvent
    revision_call: TracedEvent | None
    recheck: TracedEvent | None

    @property
    def locations(self) -> tuple[str, ...]:
        """The locations of the Claims sent back."""
        return _strings(self.revision.event.metadata.get("locations"))

    @property
    def checks(self) -> tuple[str, ...]:
        """The names of the checks they failed."""
        return _strings(self.revision.event.metadata.get("checks"))

    def _rechecked(self, key: str) -> tuple[str, ...]:
        return () if self.recheck is None else _strings(self.recheck.event.metadata.get(key))

    @property
    def passed_locations(self) -> tuple[str, ...]:
        """The locations whose revised Claim passed the re-check."""
        return self._rechecked("passed")

    @property
    def still_failing(self) -> tuple[str, ...]:
        """The locations whose revised Claim still failed."""
        return self._rechecked("still_failing")

    @property
    def not_checked(self) -> tuple[str, ...]:
        """The locations whose revised Claim could not be checked."""
        return self._rechecked("not_checked")

    @property
    def crashed(self) -> bool:
        """Whether the re-check was recorded as crashed."""
        return self.recheck is not None and self.recheck.event.is_error

    @property
    def passed(self) -> bool:
        """Whether the re-check ran and named every Claim sent back as passed."""
        locations = self.locations
        return (
            self.recheck is not None
            and not self.crashed
            and bool(locations)
            and set(locations) <= set(self.passed_locations)
        )


def _strings(value: JsonLike) -> tuple[str, ...]:
    """A list or tuple of strings as a tuple; anything else as empty."""
    if isinstance(value, list | tuple) and all(isinstance(item, str) for item in value):
        return tuple(str(item) for item in value)
    return ()


def _attempt(event: TraceEvent) -> int | None:
    value = event.metadata.get("attempt")
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _is_call(event: TraceEvent, role: str) -> bool:
    return event.kind is TraceKind.AGENT_CALL and role in {event.role, event.name}


def _is_recheck(event: TraceEvent, role: str, attempt: int | None) -> bool:
    return (
        event.kind is TraceKind.REVISION
        and event.name == CLAIM_RECHECK_EVENT
        and (event.role or "") == role
        and _attempt(event) == attempt
    )


def _until_next_revision(events: Sequence[TracedEvent], role: str) -> Sequence[TracedEvent]:
    """The events up to the next ``claim_revision`` of ``role``: they belong to this round."""
    for index, traced in enumerate(events):
        event = traced.event
        if event.name == CLAIM_REVISION_EVENT and (event.role or "") == role:
            return events[:index]
    return events


def find_gate_revisions(events: Sequence[TraceEvent]) -> tuple[GateRevision, ...]:
    """Return each revision round in ``events``, with the events that belong to it, in order."""
    traced = [TracedEvent(number, event) for number, event in enumerate(events, start=1)]
    found: list[GateRevision] = []
    for index, revision in enumerate(traced):
        event = revision.event
        if event.kind is not TraceKind.REVISION or event.name != CLAIM_REVISION_EVENT:
            continue
        role = event.role or ""
        attempt = _attempt(event)
        before, after = traced[:index], _until_next_revision(traced[index + 1 :], role)
        part = event.metadata.get("part")
        found.append(
            GateRevision(
                role=role,
                part=part if isinstance(part, str) else None,
                attempt=attempt,
                failing_call=next((t for t in reversed(before) if _is_call(t.event, role)), None),
                revision=revision,
                revision_call=next((t for t in after if _is_call(t.event, role)), None),
                recheck=next((t for t in after if _is_recheck(t.event, role, attempt)), None),
            )
        )
    return tuple(found)


def _result(revision: GateRevision) -> str:
    if revision.recheck is None:
        return "no re-check"
    if revision.crashed:
        return RECHECK_CRASHED
    return "passed" if revision.passed else "not passed"


def _recheck_line(revision: GateRevision, recheck: TracedEvent) -> str:
    if revision.crashed:
        return f"  #{recheck.number} {CLAIM_RECHECK_EVENT}: {RECHECK_CRASHED}"
    parts = [
        f"{label} {', '.join(locations)}"
        for label, locations in (
            ("passed", revision.passed_locations),
            ("still failing", revision.still_failing),
            ("not checked", revision.not_checked),
        )
        if locations
    ]
    return f"  #{recheck.number} {CLAIM_RECHECK_EVENT}: {'; '.join(parts) or 'nothing re-checked'}"


def _sequence_lines(revision: GateRevision, position: int, total: int) -> list[str]:
    role = revision.role
    part = f" ({revision.part})" if revision.part else ""
    attempt = "" if revision.attempt is None else f", attempt {revision.attempt}"
    lines = [f"Gate revision {position} of {total}: {role}{part}{attempt}: {_result(revision)}"]
    call = revision.failing_call
    lines.append(
        f"  (no earlier agent_call of {role} in this trace)"
        if call is None
        else f"  #{call.number} agent_call {role}: the call whose Claims failed"
    )
    sent = ", ".join(revision.locations) or "no location"
    checks = ", ".join(revision.checks) or "no check named"
    lines.append(
        f"  #{revision.revision.number} {CLAIM_REVISION_EVENT}: sent back {sent} (failed: {checks})"
    )
    call = revision.revision_call
    lines.append(
        f"  (no later agent_call of {role} in this trace)"
        if call is None
        else f"  #{call.number} agent_call {role}: the revision call"
    )
    lines.append(
        f"  (no {CLAIM_RECHECK_EVENT}: the revision call ended or the run stopped)"
        if revision.recheck is None
        else _recheck_line(revision, revision.recheck)
    )
    return lines


def describe(
    revisions: Sequence[GateRevision], *, run_id: str, trace_id: str | None
) -> tuple[str, ...]:
    """Plain lines naming the run's trace and, per revision round, the events to open.

    Each event is named by its position in the trace (``#3``), its kind and its name, which
    is also its span name in Langfuse.
    """
    lines = [
        f"Run {run_id}, no Langfuse trace ID: this run was traced in memory only."
        if trace_id is None
        else f"Run {run_id}, Langfuse trace ID {trace_id} (open it in Langfuse to see the spans"
        " below)."
    ]
    if not revisions:
        lines.append("No gate revision in this trace.")
    for position, revision in enumerate(revisions, start=1):
        lines.extend(_sequence_lines(revision, position, len(revisions)))
    return tuple(lines)
