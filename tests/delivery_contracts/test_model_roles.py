"""Model, effort, tools and Skills are configured per agent role (AD-9)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from delivery_contracts.model_roles import (
    DEFAULT_MODEL_ROLES,
    FOLLOWUP_QUERY_TOOLS,
    AgentRole,
    ModelRoles,
    ModelRoleSettings,
    SubagentSettings,
)

ANALYSTS = {AgentRole.RISK_ANALYST, AgentRole.FINANCE_ANALYST, AgentRole.SCOPE_ANALYST}
OPUS_ROLES = {
    AgentRole.PACK_WRITER,
    AgentRole.FOLLOWUP_ORCHESTRATOR,
    AgentRole.CONVERSATIONAL_EDITOR,
}


def _settings(**overrides: object) -> ModelRoleSettings:
    values: dict[str, object] = {"model": "claude-sonnet-5-5", "effort": "medium"}
    values.update(overrides)
    return ModelRoleSettings.model_validate(values)


def test_roles_are_the_seven_agents() -> None:
    assert {role.value for role in AgentRole} == {
        "risk_analyst",
        "finance_analyst",
        "scope_analyst",
        "pack_writer",
        "followup_orchestrator",
        "conversational_editor",
        "support_verifier",
    }


def test_defaults_follow_ad9() -> None:
    for role in ANALYSTS:
        assert DEFAULT_MODEL_ROLES.settings(role).model == "claude-sonnet-5-5"
    for role in OPUS_ROLES:
        assert DEFAULT_MODEL_ROLES.settings(role).model == "claude-opus-5-5"
    assert DEFAULT_MODEL_ROLES.settings(AgentRole.SUPPORT_VERIFIER).model == "claude-haiku-5-5"


def test_defaults_grant_the_finance_analyst_its_tool_and_two_roles_a_skill() -> None:
    for role in AgentRole:
        settings = DEFAULT_MODEL_ROLES.settings(role)
        tools = {
            AgentRole.FINANCE_ANALYST: ("hours_by_work_item",),
            AgentRole.FOLLOWUP_ORCHESTRATOR: FOLLOWUP_QUERY_TOOLS,
        }.get(role, ())
        assert settings.allowed_tools == tools
        expected = {
            AgentRole.RISK_ANALYST: ("raid-rubric",),
            AgentRole.PACK_WRITER: ("steerco-guideline",),
        }.get(role, ())
        assert settings.skills == expected
        if role is not AgentRole.FOLLOWUP_ORCHESTRATOR:
            assert settings.subagents == {}


def test_every_role_must_be_configured() -> None:
    roles: dict[AgentRole, ModelRoleSettings] = {
        role: _settings() for role in AgentRole if role is not AgentRole.SUPPORT_VERIFIER
    }
    with pytest.raises(ValidationError, match="support_verifier"):
        ModelRoles(roles=roles)


def test_settings_are_frozen() -> None:
    settings = _settings()
    with pytest.raises(ValidationError):
        settings.model = "claude-opus-5-5"  # type: ignore[misc]  # proving frozen at runtime


@pytest.mark.parametrize("model", ["gpt-5", "", "sonnet"])
def test_model_must_be_a_claude_model(model: str) -> None:
    with pytest.raises(ValidationError):
        _settings(model=model)


def test_effort_must_be_an_sdk_effort_level() -> None:
    with pytest.raises(ValidationError):
        _settings(effort="extreme")


@pytest.mark.parametrize("name", ["Read", "Skill(x)", "has space", "1st", "a:b", ""])
def test_tool_and_skill_names_are_plain_lowercase(name: str) -> None:
    with pytest.raises(ValidationError):
        _settings(allowed_tools=(name,))
    with pytest.raises(ValidationError):
        _settings(skills=(name,))


def test_valid_tool_and_skill_names_are_kept() -> None:
    settings = _settings(allowed_tools=["get_facts", "list-work-items"], skills=["raid"])
    assert settings.allowed_tools == ("get_facts", "list-work-items")
    assert settings.skills == ("raid",)


# --- turn limit per role (Story 3.2) ---


def test_max_turns_defaults_to_twelve() -> None:
    assert _settings().max_turns == 12
    for role, settings in DEFAULT_MODEL_ROLES.roles.items():
        assert settings.max_turns == (20 if role is AgentRole.FOLLOWUP_ORCHESTRATOR else 12)


# --- subagents (Story 6.2) ---


def test_the_orchestrator_has_two_sonnet_readers_with_their_own_tools() -> None:
    settings = DEFAULT_MODEL_ROLES.settings(AgentRole.FOLLOWUP_ORCHESTRATOR)
    assert settings.model == "claude-opus-5-5"
    assert settings.allowed_tools == (
        "rank_skus_by_blocked_uat_scenarios",
        "hours_by_work_item",
        "work_items_blocked_by_dependency",
    )
    assert settings.subagents == {
        "transcript-reader": SubagentSettings(
            model="claude-sonnet-5-5", effort="medium", allowed_tools=("find_utterances",)
        ),
        "work-item-reader": SubagentSettings(
            model="claude-sonnet-5-5",
            effort="medium",
            allowed_tools=("find_work_items", "work_items_blocked_by_dependency"),
        ),
    }


@pytest.mark.parametrize(
    "subagent",
    [
        {"model": "gpt-5", "effort": "low"},
        {"model": "claude-sonnet-5-5", "effort": "extreme"},
        {"model": "claude-sonnet-5-5", "effort": "low", "allowed_tools": ["Read"]},
        {"model": "claude-sonnet-5-5", "effort": "low", "max_turns": 51},
        {"model": "claude-sonnet-5-5", "effort": "low", "skills": ["raid"]},
    ],
)
def test_subagent_settings_are_checked_like_a_roles(subagent: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _settings(subagents={"reader": subagent})


@pytest.mark.parametrize("name", ["Reader", "has space", "1st", ""])
def test_subagent_names_are_plain_lowercase(name: str) -> None:
    with pytest.raises(ValidationError):
        _settings(subagents={name: {"model": "claude-sonnet-5-5", "effort": "low"}})


@pytest.mark.parametrize("value", [1, 50])
def test_max_turns_accepts_one_to_fifty(value: int) -> None:
    assert _settings(max_turns=value).max_turns == value


@pytest.mark.parametrize("value", [0, 51, -1, True, 2.0, "3"])
def test_max_turns_refuses_out_of_range_and_non_integers(value: object) -> None:
    with pytest.raises(ValidationError):
        _settings(max_turns=value)
