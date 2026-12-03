"""Model, effort, tool allow-list and Skills per agent role (AD-9, AD-15).

The Program config (:mod:`delivery_contracts.program_config`) holds one ``ModelRoles``.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

NAME_PATTERN = r"^[a-z][a-z0-9_-]*$"
MODEL_PATTERN = r"^claude-[a-z0-9.-]+$"

Effort = Literal["low", "medium", "high", "xhigh", "max"]
"""Effort levels accepted by the Claude Agent SDK (its ``EffortLevel``)."""

DEFAULT_MAX_TURNS = 12
"""Tool calls one agent call may make before the guard stops it (AD-7 backstop)."""
MAX_TURNS_LIMIT = 50

ToolName = Annotated[str, Field(pattern=NAME_PATTERN)]
SkillName = Annotated[str, Field(pattern=NAME_PATTERN)]
SubagentName = Annotated[str, Field(pattern=NAME_PATTERN)]
TurnLimit = Annotated[int, Field(strict=True, ge=1, le=MAX_TURNS_LIMIT)]


class AgentRole(StrEnum):
    """Every agent role that calls a model."""

    RISK_ANALYST = "risk_analyst"
    FINANCE_ANALYST = "finance_analyst"
    SCOPE_ANALYST = "scope_analyst"
    PACK_WRITER = "pack_writer"
    FOLLOWUP_ORCHESTRATOR = "followup_orchestrator"
    CONVERSATIONAL_EDITOR = "conversational_editor"
    SUPPORT_VERIFIER = "support_verifier"


class SubagentSettings(BaseModel):
    """How one SDK subagent of a role calls the model: model, effort, tools and turn limit.

    The subagent's description and prompt come with the request (they are prompt text); its
    model, effort, tools and turn limit come from here (Story 6.2).
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    model: Annotated[str, Field(pattern=MODEL_PATTERN)]
    effort: Effort
    allowed_tools: tuple[ToolName, ...] = ()
    max_turns: TurnLimit = DEFAULT_MAX_TURNS
    """Turn limit of the subagent: the SDK's ``maxTurns`` and the hook's tool-call backstop."""


class ModelRoleSettings(BaseModel):
    """How one role calls the model: model, effort, tools, Skills, subagents and turn limit.

    Tool and Skill names are bare; the LLM adapter qualifies them.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    model: Annotated[str, Field(pattern=MODEL_PATTERN)]
    effort: Effort
    allowed_tools: tuple[ToolName, ...] = ()
    skills: tuple[SkillName, ...] = ()
    max_turns: TurnLimit = DEFAULT_MAX_TURNS
    """Turn limit of one call: the SDK's ``max_turns`` and the hook's tool-call backstop."""
    subagents: dict[SubagentName, SubagentSettings] = Field(default_factory=dict)
    """SDK subagents the role may start with the ``Agent`` tool, by name (Story 6.2)."""


class ModelRoles(BaseModel):
    """Settings for every agent role; a missing role is a configuration error."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    roles: dict[AgentRole, ModelRoleSettings]

    @model_validator(mode="after")
    def _every_role_configured(self) -> ModelRoles:
        missing = sorted(role.value for role in AgentRole if role not in self.roles)
        if missing:
            raise ValueError(f"model roles missing: {', '.join(missing)}")
        return self

    def settings(self, role: AgentRole) -> ModelRoleSettings:
        """Return the settings for ``role``."""
        return self.roles[role]


_SONNET = "claude-sonnet-5-5"
_OPUS = "claude-opus-5-5"
_HAIKU = "claude-haiku-5-5"

TRANSCRIPT_READER = "transcript-reader"
"""The Follow-up orchestrator's subagent that reads the week's Transcripts (Story 6.2)."""
WORK_ITEM_READER = "work-item-reader"
"""The Follow-up orchestrator's subagent that reads the week's Work Items (Story 6.2)."""
FOLLOWUP_QUERY_TOOLS = (
    "rank_skus_by_blocked_uat_scenarios",
    "hours_by_work_item",
    "work_items_blocked_by_dependency",
)
"""The Story 6.1 query tools the Follow-up orchestrator may call."""
FOLLOWUP_MAX_TURNS = 20
"""The orchestrator's turn limit: it plans, starts subagents and queries in one call."""

DEFAULT_MODEL_ROLES = ModelRoles(
    roles={
        AgentRole.RISK_ANALYST: ModelRoleSettings(
            model=_SONNET, effort="medium", skills=("raid-rubric",)
        ),
        AgentRole.FINANCE_ANALYST: ModelRoleSettings(
            model=_SONNET, effort="medium", allowed_tools=("hours_by_work_item",)
        ),
        AgentRole.SCOPE_ANALYST: ModelRoleSettings(model=_SONNET, effort="medium"),
        AgentRole.PACK_WRITER: ModelRoleSettings(
            model=_OPUS, effort="high", skills=("steerco-guideline",)
        ),
        AgentRole.FOLLOWUP_ORCHESTRATOR: ModelRoleSettings(
            model=_OPUS,
            effort="high",
            allowed_tools=FOLLOWUP_QUERY_TOOLS,
            max_turns=FOLLOWUP_MAX_TURNS,
            subagents={
                TRANSCRIPT_READER: SubagentSettings(
                    model=_SONNET, effort="medium", allowed_tools=("find_utterances",)
                ),
                WORK_ITEM_READER: SubagentSettings(
                    model=_SONNET,
                    effort="medium",
                    allowed_tools=("find_work_items", "work_items_blocked_by_dependency"),
                ),
            },
        ),
        AgentRole.CONVERSATIONAL_EDITOR: ModelRoleSettings(model=_OPUS, effort="high"),
        AgentRole.SUPPORT_VERIFIER: ModelRoleSettings(model=_HAIKU, effort="low"),
    }
)
"""Starting assignment from AD-9. Tools and Skills are added by the agent stories: the Risk
Analyst applies the ``raid-rubric`` Skill (Story 3.5); the Finance Analyst may call the
``hours_by_work_item`` query tool (Story 3.6); the Pack writer applies the
``steerco-guideline`` Skill (Story 5.3); the Follow-up orchestrator may call the query
tools and start the Transcript reader and Work Item reader subagents (Story 6.2)."""
