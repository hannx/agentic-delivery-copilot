"""AC (Story 3.10): a real but irrelevant Citation is caught in a run and in a Follow-up.

The runs are the owner's demo (``demo_fake_run.py``): seed 42 week 5 through the real source,
where the fake Scope Analyst cites a sentence about another Work Item and never corrects it.
"""

from __future__ import annotations

import shutil
from decimal import Decimal
from pathlib import Path

import pytest
from demo_fake_run import (
    APPROVAL_STEP,
    IRRELEVANT,
    PROGRAM_ID,
    REJECTING,
    CarelessAnalysts,
    in_process_source,
)

from delivery_contracts.claim_revision import ClaimRevisionOutput
from delivery_contracts.error_log import ErrorType
from delivery_contracts.followup import FollowupAnswer
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.support_verifier import SupportAgreement
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.support_agreement_json import save_support_agreement
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.support_verifier import verifier_version
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.followup import ask_weekly
from delivery_copilot.bootstrap.weekly_run import run_weekly
from delivery_copilot.domain.tracing import Usage
from delivery_copilot.ports.llm import LLMPort

REASON = "citation_support: the cited text is about another subject"
PROVISIONAL = "provisional: the model&#39;s agreement with the author is not measured yet"


class _World:
    def __init__(self, root: Path, repo_root: Path) -> None:
        self.runs = root / "runs"
        self.agreement = root / "support_agreement.json"
        self.config_dir = root / "programs"
        shutil.copytree(repo_root / "config" / "programs", self.config_dir)

    def measure(self) -> None:
        """Store an agreement of the verifier as it is configured now."""
        roles = load_program_config(self.config_dir, PROGRAM_ID).model_roles
        version = verifier_version(roles.settings(AgentRole.SUPPORT_VERIFIER))
        agreement = SupportAgreement(
            verifier_version=version, compared=24, agreed=20, unsupported=6, caught=4
        )
        save_support_agreement(agreement, self.agreement)

    def run(self) -> tuple[StartedRun, str]:
        started = run_weekly(
            program_id=PROGRAM_ID,
            week=5,
            config_dir=self.config_dir,
            runs_dir=self.runs / str(len(list(self.runs.glob("*")))),
            env={},
            source_factory=in_process_source,
            llm_factory=CarelessAnalysts(),
            draft_pack=False,
            support_agreement=self.agreement,
        )
        return started, started.report_path.read_text(encoding="utf-8")


@pytest.fixture
def world(tmp_path: Path, repo_root: Path) -> _World:
    return _World(tmp_path, repo_root)


def test_the_run_report_shows_the_claim_unverified_and_provisional(world: _World) -> None:
    started, page = world.run()

    scope = page[page.index('id="section-scope"') :]
    for section in (scope, page[page.index('id="section-verification_gate"') :]):
        shown = section[: section.index("</section>")]
        assert APPROVAL_STEP in shown
        assert REASON in shown
        assert PROVISIONAL in shown
    entries = [e for e in started.error_log if e.error_type is ErrorType.UNSUPPORTED_CLAIM]
    assert len(entries) == 3
    assert all(e.source_refs == (IRRELEVANT["utterance_id"],) for e in entries)
    log = page[page.index('id="section-error_log"') :]
    assert "unsupported_claim" in log[: log.index("</section>")]


def test_a_measured_agreement_is_shown_until_the_verifier_changes(world: _World) -> None:
    world.measure()

    _, measured = world.run()
    config = world.config_dir / f"{PROGRAM_ID}.toml"
    text = config.read_text(encoding="utf-8")
    config.write_text(text.replace("claude-haiku-5-5", "claude-haiku-6"), encoding="utf-8")
    _, changed = world.run()

    assert "agreed with the author on 20 of 24 labelled Claims" in measured
    assert "provisional:" not in measured
    assert "labelled Claims" not in changed
    assert PROVISIONAL in changed


def test_a_follow_up_is_checked_too(world: _World) -> None:
    started, _ = world.run()
    claim = {"text": APPROVAL_STEP, "basis": "fact", "citations": [IRRELEVANT]}
    answer = FollowupAnswer.model_validate({"claims": [{**claim, "answers_request": True}]})

    def llm(context: AgentRunContext) -> LLMPort:
        return FakeLLM(
            {
                AgentRole.FOLLOWUP_ORCHESTRATOR: [answer, *[ClaimRevisionOutput()] * 2],
                AgentRole.SUPPORT_VERIFIER: REJECTING,
            },
            tracer=context.tracer,
            usage=Usage(),
            cost_usd=Decimal("0.05"),
        )

    answered = ask_weekly(
        run_id=started.record.run_id,
        question="What did the client ask for?",
        config_dir=world.config_dir,
        runs_dir=world.runs / "0",
        env={},
        source_factory=in_process_source,
        llm_factory=llm,
        support_agreement=world.agreement,
    )

    page = answered.report_path.read_text(encoding="utf-8")
    assert f"Unverified: {REASON}" in page
    assert PROVISIONAL in page
