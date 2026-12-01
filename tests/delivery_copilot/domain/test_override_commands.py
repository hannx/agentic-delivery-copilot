"""An Override command is validated into one typed command, and refused without a reason."""

from __future__ import annotations

import pytest

from delivery_contracts.answer_key import RagStatus
from delivery_copilot.domain.errors import InvalidOverrideError, MissingReasonError
from delivery_copilot.domain.override_commands import (
    CRCandidateOverride,
    CRDecision,
    FalsePositiveOverride,
    OverrideKind,
    RagStatusOverride,
    RiskScoreOverride,
    parse_override_command,
    require_reason,
)

RUN = "05-20261201T090508Z"


def test_a_rag_status_command_is_parsed() -> None:
    command = parse_override_command(
        {
            "kind": "rag_status",
            "run_id": RUN,
            "target_id": "WS-FIN",
            "status": "Red",
            "reason": "Cutover slipped",
        }
    )
    assert command == RagStatusOverride(
        kind="rag_status",
        run_id=RUN,
        target_id="WS-FIN",
        status=RagStatus.RED,
        reason="Cutover slipped",
    )
    assert command.override_kind is OverrideKind.RAG_STATUS


def test_each_kind_has_its_own_command() -> None:
    base = {"run_id": RUN, "target_id": "SIG-005-007", "reason": "Seen before"}
    risk = parse_override_command({**base, "kind": "risk_score", "likelihood": 3, "impact": 5})
    signal = parse_override_command({**base, "kind": "signal"})
    candidate = parse_override_command({**base, "kind": "cr_candidate", "decision": "rejected"})
    assert isinstance(risk, RiskScoreOverride)
    assert (risk.likelihood, risk.impact) == (3, 5)
    assert isinstance(signal, FalsePositiveOverride)
    assert isinstance(candidate, CRCandidateOverride)
    assert candidate.decision is CRDecision.REJECTED
    assert [c.override_kind for c in (risk, signal, candidate)] == [
        OverrideKind.RISK_SCORE,
        OverrideKind.SIGNAL,
        OverrideKind.CR_CANDIDATE,
    ]


@pytest.mark.parametrize("reason", [None, "", "   ", "\n"])
def test_a_missing_or_blank_reason_is_refused(reason: str | None) -> None:
    raw: dict[str, object] = {"kind": "signal", "run_id": RUN, "target_id": "SIG-005-007"}
    if reason is not None:
        raw["reason"] = reason
    with pytest.raises(MissingReasonError, match=r"^an Override needs a reason"):
        parse_override_command(raw)


def test_require_reason_returns_the_reason_as_given() -> None:
    assert require_reason("  Seen before ") == "  Seen before "
    with pytest.raises(MissingReasonError):
        require_reason(" ")


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        ({"likelihood": 6}, "likelihood"),
        ({"impact": 0}, "impact"),
        ({"likelihood": "3"}, "likelihood"),
        ({"target_id": "WS FIN"}, "target_id"),
        ({"run_id": "../x"}, "run_id"),
        ({"kind": "budget"}, "kind"),
    ],
)
def test_an_invalid_command_names_the_field(changes: dict[str, object], field: str) -> None:
    raw: dict[str, object] = {
        "kind": "risk_score",
        "run_id": RUN,
        "target_id": "SIG-005-007",
        "likelihood": 3,
        "impact": 4,
        "reason": "Mitigated",
        **changes,
    }
    with pytest.raises(InvalidOverrideError, match=field):
        parse_override_command(raw)


def test_an_invalid_command_message_never_repeats_the_input() -> None:
    raw = {
        "kind": "rag_status",
        "run_id": RUN,
        "target_id": "WS-FIN",
        "status": "Purple-secret",
        "reason": "Mitigated",
    }
    with pytest.raises(InvalidOverrideError) as raised:
        parse_override_command(raw)
    assert "Purple-secret" not in str(raised.value)
