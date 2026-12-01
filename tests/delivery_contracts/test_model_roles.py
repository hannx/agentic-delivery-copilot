"""Model, effort, tools and Skills are configured per agent role (AD-9)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from delivery_contracts.model_roles import (
    DEFAULT_MODEL_ROLES,
    AgentRole,
    ModelRoles,
    ModelRoleSettings,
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


def test_defaults_grant_the_finance_analyst_its_tool_and_the_risk_analyst_a_skill() -> None:
    for role in AgentRole:
        settings = DEFAULT_MODEL_ROLES.settings(role)
        tools = ("hours_by_work_item",) if role is AgentRole.FINANCE_ANALYST else ()
        assert settings.allowed_tools == tools
        expected = ("raid-rubric",) if role is AgentRole.RISK_ANALYST else ()
        assert settings.skills == expected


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
    assert all(settings.max_turns == 12 for settings in DEFAULT_MODEL_ROLES.roles.values())


@pytest.mark.parametrize("value", [1, 50])
def test_max_turns_accepts_one_to_fifty(value: int) -> None:
    assert _settings(max_turns=value).max_turns == value


@pytest.mark.parametrize("value", [0, 51, -1, True, 2.0, "3"])
def test_max_turns_refuses_out_of_range_and_non_integers(value: object) -> None:
    with pytest.raises(ValidationError):
        _settings(max_turns=value)
