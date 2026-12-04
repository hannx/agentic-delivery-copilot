"""Drafting the SteerCo Pack inside a Weekly Run: never fails the run, keeps within its cap."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import anyio
import pytest
from demo_fake_run import CALL_COST, FakeAnalysts, in_process_source, run_demo_week, scope_output
from fake_support_verifier import FakeVerdicts
from pydantic import BaseModel
from sample_run_pack import run_core_output, run_cover_output, run_rest_output
from typer.testing import CliRunner

from delivery_contracts.answer_key import RagStatus
from delivery_contracts.claim_revision import ClaimRevisionOutput
from delivery_contracts.error_log import ErrorLogEntry, ErrorType
from delivery_contracts.facts import Fact
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.signals import WorkItemCitation
from delivery_contracts.steerco_pack import PackClaim, PreviousAction
from delivery_contracts.support_verifier import ClaimVerdict, SupportFinding, SupportVerdicts
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.adapters.steerco_pptx import PptxSteercoRenderer
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.pack_review import PackReview, load_pack_review
from delivery_copilot.application.run_pack import REVISION_LABEL
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.justify_number import justify_number_weekly
from delivery_copilot.bootstrap.weekly_run import run_weekly
from delivery_copilot.cli.main import create_app
from delivery_copilot.domain.agent_run import STATUS_TEXTS, AgentPartStatus
from delivery_copilot.domain.cover_message import PLACEHOLDER_BULLETS
from delivery_copilot.domain.errors import UnjustifiableNumberError
from delivery_copilot.domain.followup import FollowupRecord
from delivery_copilot.domain.history import RunHistory
from delivery_copilot.domain.number_justifications import JustifyNumberCommand
from delivery_copilot.domain.override_commands import OverrideKind, RagStatusOverride
from delivery_copilot.domain.overrides import ReviewItem, make_override
from delivery_copilot.domain.pack_draft import CUT_SLIDES
from delivery_copilot.domain.pack_review import PackReviewInputs
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.ports.llm import (
    LLMBudgetExceededError,
    LLMCallError,
    LLMConfigError,
    LLMPort,
    LLMRequest,
    LLMTimeoutError,
)


class _Model(FakeAnalysts):
    """The demo's analysts and a Pack writer that answers (or raises) in turn."""

    def __init__(self, *pack: BaseModel | BaseException, cost: Decimal | None = CALL_COST) -> None:
        super().__init__()
        self.pack = pack
        self.cost = cost
        self.llm: FakeLLM | None = None

    def __call__(self, context: AgentRunContext) -> LLMPort:
        self.llm = FakeLLM(
            {**self.canned(), AgentRole.PACK_WRITER: list(self.pack)},
            tracer=context.tracer,
            cost_usd=self.cost,
        )
        return self.llm

    @property
    def pack_caps(self) -> list[Decimal | None]:
        assert self.llm is not None
        return [r.max_budget_usd for r in self.llm.requests if r.role is AgentRole.PACK_WRITER]


def _run(runs: Path, model: _Model) -> StartedRun:
    return run_demo_week(week=5, runs_dir=runs, analysts=model, draft_pack=True)


def _entries(runs: Path, started: StartedRun) -> list[ErrorLogEntry]:
    log = SqliteState(runs).error_log("PRG-ERP", started.record.run_id)
    kinds = {ErrorType.AGENT_CALL_FAILED, ErrorType.BUDGET_EXHAUSTED}
    return [entry for entry in log if entry.error_type in kinds]


def _version(runs: Path, started: StartedRun) -> PackVersion:
    return FileRunStore(runs).read_pack_version(started.record, 1)


def _page(started: StartedRun) -> str:
    return started.report_path.read_text(encoding="utf-8")


def test_a_run_drafts_the_pack_and_saves_version_1_with_its_files(tmp_path: Path) -> None:
    model = _Model(run_core_output(), run_rest_output(), run_cover_output())
    started = _run(tmp_path, model)
    folder = started.run_folder / "review" / "pack"
    assert sorted(path.name for path in folder.iterdir()) == [
        "cover-message-v1.txt",
        "steerco-pack-v1.json",
        "steerco-pack-v1.pptx",
    ]
    assert _version(tmp_path, started).cover_message == run_cover_output()
    log = SqliteState(tmp_path).pack_edit_log("PRG-ERP", started.record.run_id)
    assert [entry.summary for entry in log.entries] == ["first draft"]
    assert _entries(tmp_path, started) == []
    assert "Open in version 1 when this run was drafted" in _page(started)
    assert "[Owner]" in _page(started)
    budget = started.record.agent_budget
    assert budget is not None
    assert budget.calls == 8  # three analysts, two verifier calls, three Pack writer calls
    assert budget.cost_usd == 8 * CALL_COST
    context = started.record.pack_context
    assert context is not None
    assert str(context.meeting_date) == "2026-04-08"
    left = Decimal(5) - 5 * CALL_COST
    assert (
        model.pack_caps[:2] == [left * 6 / 7 / 6] * 2
    )  # two drafts, four revisions, one cover message
    assert model.pack_caps[2] == left - 2 * CALL_COST


@pytest.mark.parametrize(
    "error", [LLMCallError("x", detail="exit 1"), LLMConfigError("x"), RuntimeError("secret")]
)
def test_a_failing_core_call_leaves_a_run_without_a_pack(tmp_path: Path, error: Exception) -> None:
    started = _run(tmp_path, _Model(error))
    assert started.pack is not None
    assert started.pack.version is None
    assert not (started.run_folder / "review" / "pack").exists()
    [entry] = _entries(tmp_path, started)
    assert entry.error_type is ErrorType.AGENT_CALL_FAILED
    assert entry.run_id == started.record.run_id
    page = _page(started)
    assert "<strong>SteerCo Pack</strong>" in page
    assert "This run drafted no SteerCo Pack." in page
    assert "secret" not in page
    assert started.record.pack_context is None


class _SilentVerifier(_Model):
    """A verifier whose first call times out without a cost and whose second rejects a Claim."""

    def __call__(self, context: AgentRunContext) -> LLMPort:
        main = super().__call__(context)
        rejected = SupportVerdicts(
            verdicts=(ClaimVerdict(claim_id="C1", finding=SupportFinding.OTHER_SUBJECT),)
        )
        verifier = FakeLLM(
            {AgentRole.SUPPORT_VERIFIER: [LLMTimeoutError("late"), rejected]},
            tracer=context.tracer,
        )

        class _Both:
            async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
                own = request.role is AgentRole.SUPPORT_VERIFIER
                return await (verifier if own else main).call(request)

        return _Both()

    def canned(self) -> dict[AgentRole, Sequence[BaseModel] | FakeVerdicts]:
        answers = super().canned()
        unchanged = [ClaimRevisionOutput()] * 2
        return {**answers, AgentRole.SCOPE_ANALYST: [scope_output(), *unchanged]}


def test_a_verifier_call_without_cost_stops_neither_revisions_nor_the_pack(
    tmp_path: Path,
) -> None:
    started = _run(
        tmp_path, _SilentVerifier(run_core_output(), run_rest_output(), run_cover_output())
    )

    assert started.agents is not None
    assert [part.revisions for part in started.agents.parts] == [0, 0, 2]
    assert _version(tmp_path, started).version == 1
    assert _entries(tmp_path, started) == []


def test_a_failing_rest_call_keeps_the_core(tmp_path: Path) -> None:
    started = _run(
        tmp_path, _Model(run_core_output(), LLMBudgetExceededError("x"), run_cover_output())
    )
    assert _version(tmp_path, started).cut_slides == CUT_SLIDES
    assert [e.error_type for e in _entries(tmp_path, started)] == [ErrorType.AGENT_CALL_FAILED]
    assert "Budget, Actions and Appendix slides" in _page(started)


def test_a_failing_cover_call_leaves_placeholder_bullets(tmp_path: Path) -> None:
    started = _run(tmp_path, _Model(run_core_output(), run_rest_output(), LLMCallError("x")))
    assert _version(tmp_path, started).cover_message == PLACEHOLDER_BULLETS
    assert [e.error_type for e in _entries(tmp_path, started)] == [ErrorType.AGENT_CALL_FAILED]
    assert "[Where we are on plan]" in _page(started)


@pytest.mark.parametrize("cost", [Decimal("1.7"), None])
def test_at_the_cap_or_with_an_unknown_spend_no_pack_call_is_made(
    tmp_path: Path, cost: Decimal | None
) -> None:
    model = _Model(run_core_output(), run_rest_output(), run_cover_output(), cost=cost)
    started = _run(tmp_path, model)
    assert model.pack_caps == []
    assert [e.error_type for e in _entries(tmp_path, started)][-1:] == [ErrorType.BUDGET_EXHAUSTED]
    assert "SteerCo Pack not drafted" in _entries(tmp_path, started)[-1].detail
    assert "<strong>SteerCo Pack</strong>" in _page(started)


def test_the_cli_names_the_pack_and_how_to_change_it_or_what_is_missing(tmp_path: Path) -> None:
    def printed(*pack: BaseModel | BaseException) -> str:
        started = _run(tmp_path / str(len(pack)), _Model(*pack))
        app = create_app(runner=lambda **_: started, env={}, configure=lambda _env: None)
        result = CliRunner().invoke(app, ["run", "--program", "PRG-ERP", "--week", "5"])
        return f"{started.record.run_id}\n{result.stdout}"

    drafted = printed(run_core_output(), run_rest_output(), run_cover_output())
    run_id = drafted.split("\n", 1)[0]
    assert "steerco-pack-v1.pptx" in drafted
    assert f'copilot edit --run {run_id} "<request>"' in drafted
    assert "Notice: SteerCo Pack: Failed" in printed(LLMCallError("x"))


def test_when_the_pack_spends_the_cap_the_cover_message_is_not_called(tmp_path: Path) -> None:
    model = _Model(run_core_output(), run_rest_output(), run_cover_output(), cost=Decimal("0.72"))
    # Three analysts, two verifier calls and two pack calls spend the whole cap.
    started = _run(tmp_path, model)
    assert len(model.pack_caps) == 2
    assert _version(tmp_path, started).cover_message == PLACEHOLDER_BULLETS
    [entry] = _entries(tmp_path, started)
    assert entry.error_type is ErrorType.BUDGET_EXHAUSTED
    assert entry.detail.startswith("Cover message not drafted")


def test_a_weekly_run_drafts_the_pack_unless_told_not_to(tmp_path: Path) -> None:
    started = run_weekly(
        program_id="PRG-ERP",
        week=5,
        runs_dir=tmp_path,
        env={},
        source_factory=in_process_source,
        llm_factory=_Model(run_core_output(), run_rest_output(), run_cover_output()),
    )
    assert _version(tmp_path, started).version == 1


def test_a_wrong_citation_is_sent_back_then_listed_as_open(tmp_path: Path) -> None:
    core = run_core_output()
    row = core.milestones.rows[0]
    wrong = row.variance.model_copy(
        update={"citations": (WorkItemCitation(work_item_id="INT-999"),)}
    )
    rows = (row.model_copy(update={"variance": wrong}),)
    core = core.model_copy(update={"milestones": core.milestones.model_copy(update={"rows": rows})})
    model = _Model(core, run_rest_output(), core, core, run_cover_output())
    started = _run(tmp_path, model)
    assert len(model.pack_caps) == 5
    assert started.pack is not None
    [item] = [i for i in started.pack.open_items if "citations_exist" in i.text]
    assert item.location == "milestones.rows[0].variance.text"


def test_a_bad_cover_message_is_listed_as_open_and_logged(tmp_path: Path) -> None:
    cover = run_cover_output().model_copy(
        update={"approvals": "The margin allows [[fact:contract_value.program]]"}
    )
    started = _run(tmp_path, _Model(run_core_output(), run_rest_output(), cover))
    assert started.pack is not None
    found = [i.location for i in started.pack.open_items if i.location.startswith("cover_message")]
    assert found == ["cover_message.approvals", "cover_message"]
    logged = [e for e in started.error_log if e.detail.startswith("Cover message: ")]
    assert [e.error_type for e in logged] == [
        ErrorType.INTERNAL_FINANCIAL_LEAK,
        ErrorType.NUMBER_MISMATCH,
    ]


def test_each_stopped_or_failed_call_has_its_own_notice(tmp_path: Path) -> None:
    stopped = _run(tmp_path / "stopped", _Model(LLMBudgetExceededError("x")))
    assert stopped.pack is not None
    assert [n.status for n in stopped.pack.notices] == [
        STATUS_TEXTS[AgentPartStatus.STOPPED_AT_CAP]
    ]
    assert ErrorType.AGENT_CALL_FAILED in {entry.error_type for entry in stopped.error_log}
    rest = run_rest_output()
    notes = rest.notes.model_copy(update={"budget": ("The margin is safe.",)})
    leak = rest.model_copy(update={"notes": notes})
    model = _Model(run_core_output(), leak, LLMCallError("x"), run_cover_output())
    unrevised = _run(tmp_path / "unrevised", model)
    assert unrevised.pack is not None
    assert [n.what for n in unrevised.pack.notices] == [REVISION_LABEL]


# --- what the run carries over from the last final week, and from its Follow-ups ---

ACTION = PreviousAction(
    description="Confirm the extract date", owner="Client data lead", due_date=date(2026, 4, 20)
)


def _final_week_4(runs: Path) -> None:
    """Record a final week 4 with an open action and an Override of WS-FIN to Red."""
    state, at = SqliteState(runs), datetime(2026, 4, 1, tzinfo=UTC)
    record = RunRecord(
        run_id="04-20260401T000000Z",
        program_id="PRG-ERP",
        week=4,
        request=None,
        created_at=at,
        datasets=(),
        gaps=(),
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
    )
    item = ReviewItem(
        kind=OverrideKind.RAG_STATUS,
        target_id="WS-FIN",
        label="Workstream WS-FIN",
        original="Green",
        rag_rank=0,
    )
    command = RagStatusOverride(
        kind="rag_status",
        run_id=record.run_id,
        target_id="WS-FIN",
        reason="Late",
        status=RagStatus.RED,
    )
    state.record_run(record, RunHistory(), ())
    state.record_review_items(record, (item,))
    state.record_override(
        make_override(command, item, program_id="PRG-ERP", week=4, recorded_at=at)
    )
    state.record_pack_actions(record, (ACTION,))
    state.record_finalisation(record, at)


def test_the_last_final_weeks_actions_and_overrides_reach_the_pack(tmp_path: Path) -> None:
    _final_week_4(tmp_path)
    started = _run(tmp_path, _Model(run_core_output(), run_rest_output(), run_cover_output()))
    assert _version(tmp_path, started).pack.previous_actions == (ACTION,)
    values = {e.item.target_id: e.value for e in _loaded(tmp_path, started).state.items}
    assert values["WS-FIN"] == "Red"


def _loaded(runs: Path, started: StartedRun) -> PackReviewInputs:
    state = SqliteState(runs)
    stored = state.stored_run("PRG-ERP", started.record.run_id)
    assert stored is not None

    async def load() -> PackReview | None:
        return await load_pack_review(
            stored,
            state=state,
            source_factory=in_process_source,
            artifact=PptxSteercoRenderer(),
        )

    review = anyio.run(load)
    assert review is not None
    return review.inputs


def test_a_follow_up_fact_is_a_source_of_the_packs_numbers(tmp_path: Path) -> None:
    core = run_core_output()
    decision = core.decisions[0]
    cost = PackClaim(text="EUR 40,000 for support")
    options = (decision.options[0].model_copy(update={"cost": cost}), decision.options[1])
    core = core.model_copy(
        update={"decisions": (decision.model_copy(update={"options": options}),)}
    )
    model = _Model(core, run_rest_output(), core, core, run_cover_output())
    started = _run(tmp_path, model)
    fact = Fact.model_validate(
        {
            "fact_id": "penalty_exposure.support",
            "value": Decimal(40000),
            "unit": "money",
            "currency": "EUR",
            "sources": ({"dataset": "contract"},),
        }
    )
    followup_id = "fu-20260408T100000Z"
    followup = FollowupRecord(
        followup_id=followup_id,
        program_id="PRG-ERP",
        run_id=started.record.run_id,
        week=5,
        run_status="review",
        question="What does support cost?",
        asked_at=datetime(2026, 4, 8, 10, tzinfo=UTC),
        folder=f"followups/{followup_id}",
        status=AgentPartStatus.COMPLETED,
        status_text="Completed",
    )
    SqliteState(tmp_path).record_followup(followup, (fact,))
    assert fact.fact_id in _loaded(tmp_path, started).registry
    command = JustifyNumberCommand(
        run_id=started.record.run_id,
        location="decisions[0].options[0].cost.text",
        value="EUR 40,000",
        reason="x",
    )
    with pytest.raises(UnjustifiableNumberError, match="not a number that differs"):
        justify_number_weekly(command=command, runs_dir=tmp_path)
