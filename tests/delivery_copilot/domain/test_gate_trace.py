"""Finding the verification gate's fail, revise and re-check sequences in a trace (Story 7.5)."""

from __future__ import annotations

import pytest

from delivery_copilot.domain.gate_trace import (
    CLAIM_RECHECK_EVENT,
    CLAIM_REVISION_EVENT,
    GateRevision,
    describe,
    find_gate_revisions,
)
from delivery_copilot.domain.redaction import JsonLike
from delivery_copilot.domain.tracing import TraceEvent, TraceKind

RISK, SCOPE, VERIFIER = "risk_analyst", "scope_analyst", "support_verifier"
LOCATION = "raid_entries[0].description"


def _call(role: str) -> TraceEvent:
    return TraceEvent(kind=TraceKind.AGENT_CALL, name=role, role=role)


def _tool(role: str) -> TraceEvent:
    return TraceEvent(kind=TraceKind.TOOL_CALL, name="get_work_item", role=role)


def _revision(
    role: str, attempt: int, checks: tuple[str, ...] = ("citations_exist",)
) -> TraceEvent:
    return TraceEvent(
        kind=TraceKind.REVISION,
        name=CLAIM_REVISION_EVENT,
        role=role,
        metadata={
            "part": role.split("_", maxsplit=1)[0],
            "attempt": attempt,
            "locations": [LOCATION],  # a list, as read back from a JSON export
            "checks": list(checks),
        },
    )


def _recheck(
    role: str,
    attempt: int,
    *,
    passed: tuple[str, ...] = (LOCATION,),
    failing: tuple[str, ...] = (),
    not_checked: tuple[str, ...] = (),
) -> TraceEvent:
    return TraceEvent(
        kind=TraceKind.REVISION,
        name=CLAIM_RECHECK_EVENT,
        role=role,
        metadata={
            "part": role.split("_", maxsplit=1)[0],
            "attempt": attempt,
            "passed": passed,
            "still_failing": failing,
            "not_checked": not_checked,
        },
    )


def test_fail_then_pass_pairs_the_failing_call_the_revision_call_and_the_recheck() -> None:
    events = [
        _call(RISK),  # 1: the failing call
        _call(SCOPE),  # 2
        _tool(RISK),  # 3
        _call(VERIFIER),  # 4
        _revision(RISK, 2),  # 5
        _call(SCOPE),  # 6: another analyst's call between them is not the revision call
        _call(RISK),  # 7: the revision call
        _recheck(RISK, 2),  # 8
    ]

    [found] = find_gate_revisions(events)

    assert found.role == RISK
    assert found.part == "risk"
    assert found.attempt == 2
    assert found.failing_call is not None
    assert found.failing_call.number == 1
    assert found.revision.number == 5
    assert found.revision_call is not None
    assert found.revision_call.number == 7
    assert found.recheck is not None
    assert found.recheck.number == 8
    assert found.locations == (LOCATION,)
    assert found.checks == ("citations_exist",)
    assert found.passed is True


def test_fail_twice_gives_two_revisions_the_last_still_failing() -> None:
    events = [
        _call(RISK),
        _revision(RISK, 2),
        _call(RISK),
        _recheck(RISK, 2, passed=(), failing=(LOCATION,)),
        _revision(RISK, 3),
        _call(RISK),
        _recheck(RISK, 3, passed=(), failing=(LOCATION,)),
    ]

    first, second = find_gate_revisions(events)

    assert [r.attempt for r in (first, second)] == [2, 3]
    # The second round's failing call is the first revision call.
    assert second.failing_call is not None
    assert second.failing_call.number == 3
    assert second.recheck is not None
    assert second.recheck.number == 7
    assert second.still_failing == (LOCATION,)
    assert second.passed is False


def test_parallel_analysts_are_paired_by_role() -> None:
    events = [
        _call(RISK),  # 1
        _call(SCOPE),  # 2
        _revision(RISK, 2),  # 3
        _revision(SCOPE, 2),  # 4
        _call(SCOPE),  # 5
        _call(RISK),  # 6
        _recheck(RISK, 2),  # 7
        _recheck(SCOPE, 2, passed=(), not_checked=(LOCATION,)),  # 8
    ]

    risk, scope = find_gate_revisions(events)

    assert (risk.role, scope.role) == (RISK, SCOPE)
    assert [e.number if e else None for e in (risk.failing_call, risk.revision_call)] == [1, 6]
    assert [e.number if e else None for e in (scope.failing_call, scope.revision_call)] == [2, 5]
    assert risk.recheck is not None
    assert risk.recheck.number == 7
    assert scope.recheck is not None
    assert scope.recheck.number == 8
    assert scope.not_checked == (LOCATION,)
    assert scope.passed is False


def test_a_revision_whose_call_ended_has_no_recheck() -> None:
    events = [_revision(RISK, 2), TraceEvent(kind=TraceKind.AGENT_CALL, name=RISK, role=RISK)]

    [found] = find_gate_revisions(events)

    assert found.failing_call is None  # the first output came from before the trace
    assert found.revision_call is not None
    assert found.recheck is None
    assert found.passed is False


def test_a_recheck_of_another_attempt_is_not_paired() -> None:
    [found] = find_gate_revisions([_revision(RISK, 2), _recheck(RISK, 3)])

    assert found.recheck is None


def test_a_trace_without_revisions_has_none() -> None:
    assert find_gate_revisions([_call(RISK), _recheck(RISK, 2)]) == ()


def test_odd_metadata_is_read_as_unknown() -> None:
    event = TraceEvent(
        kind=TraceKind.REVISION,
        name=CLAIM_REVISION_EVENT,
        role=None,
        metadata={"attempt": "two", "locations": "x", "checks": [1]},
    )

    [found] = find_gate_revisions([event])

    assert (found.role, found.part, found.attempt) == ("", None, None)
    assert (found.locations, found.checks) == ((), ())


def _passed_sequence() -> tuple[GateRevision, ...]:
    return find_gate_revisions([_call(RISK), _revision(RISK, 2), _call(RISK), _recheck(RISK, 2)])


def test_describe_names_the_trace_id_and_the_spans_to_open() -> None:
    lines = describe(_passed_sequence(), run_id="05-X", trace_id="abc123")

    assert lines == (
        "Run 05-X, Langfuse trace ID abc123 (open it in Langfuse to see the spans below).",
        "Gate revision 1 of 1: risk_analyst (risk), attempt 2: passed",
        "  #1 agent_call risk_analyst: the call whose Claims failed",
        f"  #2 claim_revision: sent back {LOCATION} (failed: citations_exist)",
        "  #3 agent_call risk_analyst: the revision call",
        f"  #4 claim_recheck: passed {LOCATION}",
    )


def test_describe_says_when_there_is_no_langfuse_trace_and_what_did_not_pass() -> None:
    revisions = find_gate_revisions(
        [
            _revision(RISK, 2),
            _call(RISK),
            _recheck(RISK, 2, passed=(), failing=(LOCATION,), not_checked=("other",)),
            _revision(RISK, 3),
        ]
    )

    lines = describe(revisions, run_id="05-X", trace_id=None)

    assert lines[0] == "Run 05-X, no Langfuse trace ID: this run was traced in memory only."
    assert lines[1] == "Gate revision 1 of 2: risk_analyst (risk), attempt 2: not passed"
    assert "  (no earlier agent_call of risk_analyst in this trace)" in lines
    assert f"  #3 claim_recheck: still failing {LOCATION}; not checked other" in lines
    assert lines[-5:] == (
        "Gate revision 2 of 2: risk_analyst (risk), attempt 3: no re-check",
        "  #2 agent_call risk_analyst: the call whose Claims failed",
        f"  #4 claim_revision: sent back {LOCATION} (failed: citations_exist)",
        "  (no later agent_call of risk_analyst in this trace)",
        "  (no claim_recheck: the revision call ended or the run stopped)",
    )


def test_describe_without_revisions_says_so() -> None:
    assert describe((), run_id="05-X", trace_id="abc")[-1] == "No gate revision in this trace."


@pytest.mark.parametrize(
    "metadata",
    [
        {"attempt": 2, "passed": [], "still_failing": [], "not_checked": []},
        {"attempt": 2, "passed": "x", "still_failing": 3},
        {"attempt": 2},
    ],
    ids=["empty", "malformed", "missing"],
)
def test_a_recheck_that_does_not_name_every_location_as_passed_is_not_passed(
    metadata: dict[str, JsonLike],
) -> None:
    recheck = TraceEvent(
        kind=TraceKind.REVISION, name=CLAIM_RECHECK_EVENT, role=RISK, metadata=metadata
    )

    [found] = find_gate_revisions([_revision(RISK, 2), _call(RISK), recheck])

    assert found.recheck is not None
    assert found.passed is False


def test_a_revision_without_locations_is_not_passed() -> None:
    revision = TraceEvent(
        kind=TraceKind.REVISION, name=CLAIM_REVISION_EVENT, role=RISK, metadata={"attempt": 2}
    )

    [found] = find_gate_revisions([revision, _call(RISK), _recheck(RISK, 2)])

    assert found.passed is False


def test_the_search_after_a_revision_stops_at_the_next_revision_of_the_role() -> None:
    events = [
        _revision(RISK, 2),  # 1: its call ended, so no call and no re-check of its own
        _revision(RISK, 2),  # 2: a later round, mislabelled with the same attempt
        _call(RISK),  # 3
        _recheck(RISK, 2),  # 4
    ]

    first, second = find_gate_revisions(events)

    assert (first.revision_call, first.recheck) == (None, None)
    assert second.revision_call is not None
    assert second.revision_call.number == 3
    assert second.recheck is not None
    assert second.recheck.number == 4


def test_another_roles_revision_does_not_stop_the_search() -> None:
    events = [_revision(RISK, 2), _revision(SCOPE, 2), _call(RISK), _recheck(RISK, 2)]

    risk, _ = find_gate_revisions(events)

    assert risk.passed is True


def test_a_crashed_recheck_is_described_as_crashed() -> None:
    crashed = TraceEvent(
        kind=TraceKind.REVISION,
        name=CLAIM_RECHECK_EVENT,
        role=RISK,
        metadata={"part": "risk", "attempt": 2, "passed": []},
        is_error=True,
        error="not revised further: the revision crashed",
    )

    [found] = find_gate_revisions([_revision(RISK, 2), _call(RISK), crashed])
    lines = describe((found,), run_id="05-X", trace_id=None)

    assert found.passed is False
    assert lines[1] == "Gate revision 1 of 1: risk_analyst (risk), attempt 2: re-check crashed"
    assert lines[-1] == "  #3 claim_recheck: re-check crashed"
