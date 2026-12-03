"""Offline proof that agents load only the product plugin's Skills (AD-15).

The bundled Claude Code CLI is started with the adapter's own argv, a temporary
HOME holding a user-level Skill, a dead local API URL and a dummy key, so no
request leaves the machine and nothing is spent. The ``system/init`` message
lists what the session loaded. A control run with user and project settings
shows the test can see those Skills when they do load.
"""

from __future__ import annotations

import dataclasses
import json
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import claude_agent_sdk
import pytest
from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport
from pydantic import BaseModel

from delivery_contracts.model_roles import (
    DEFAULT_MODEL_ROLES,
    AgentRole,
    ModelRoles,
    ModelRoleSettings,
)
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.agents.runtime_dir import AGENT_RUNTIME_DIR
from delivery_copilot.agents.toolbox import PRODUCT_TOOLS
from delivery_copilot.ports.llm import LLMRequest

BUNDLED_CLI = Path(claude_agent_sdk.__file__).parent / "_bundled" / "claude"
TIMEOUT_SECONDS = 60
DEAD_API_URL = "http://127.0.0.1:9"
STDERR_TAIL_CHARS = 2000

pytestmark = pytest.mark.skipif(
    not BUNDLED_CLI.is_file(), reason="the SDK wheel has no bundled Claude Code CLI"
)


class Answer(BaseModel):
    """A test output schema."""

    ok: bool


def _request() -> LLMRequest[Answer]:
    return LLMRequest(
        role=AgentRole.RISK_ANALYST,
        system_prompt="You are an offline test.",
        user_prompt="hi",
        output_schema=Answer,
    )


def _argv(adapter: ClaudeSdkLLM) -> tuple[list[str], Path]:
    options = adapter.build_options(_request())
    with_cli = dataclasses.replace(options, cli_path=str(BUNDLED_CLI))
    return SubprocessCLITransport("hi", with_cli)._build_command(), Path(str(options.cwd))


def _home(tmp_path: Path) -> Path:
    home = tmp_path / "home"
    skill = home / ".claude" / "skills" / "home-only"
    skill.mkdir(parents=True)
    (skill / "SKILL.md").write_text(
        "---\nname: home-only\ndescription: A user-level Skill.\n---\nNever load me.\n"
    )
    return home


def _send(process: subprocess.Popen[str], message: dict[str, Any]) -> None:
    assert process.stdin is not None
    process.stdin.write(json.dumps(message) + "\n")
    process.stdin.flush()


# Any: CLI stream messages are untyped JSON objects.
def _read_init(process: subprocess.Popen[str]) -> dict[str, Any]:
    """Return the CLI's system/init message, answering its MCP requests with errors."""
    assert process.stdout is not None
    for line in process.stdout:
        try:
            message = json.loads(line)
        except ValueError:
            continue  # the CLI may print plain-text lines; only JSON messages matter
        if not isinstance(message, dict):
            continue
        if message.get("type") == "control_request":
            # Nobody serves the in-process MCP server here; refuse so the CLI moves on.
            _send(
                process,
                {
                    "type": "control_response",
                    "response": {
                        "subtype": "error",
                        "request_id": message["request_id"],
                        "error": "offline test",
                    },
                },
            )
        elif message.get("type") == "system" and message.get("subtype") == "init":
            return message
    raise AssertionError("the CLI exited without a system/init message")


def _init_message(argv: list[str], cwd: Path, home: Path) -> dict[str, Any]:
    env = {
        "HOME": str(home),
        "PATH": "/usr/bin:/bin",
        "ANTHROPIC_BASE_URL": DEAD_API_URL,
        "ANTHROPIC_API_KEY": "dummy-offline-key",
        # No telemetry, error reports or update checks: the run stays on this machine.
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "DISABLE_TELEMETRY": "1",
        "DISABLE_ERROR_REPORTING": "1",
        "DISABLE_AUTOUPDATER": "1",
    }
    # stderr goes to a file, not a pipe, so it can never fill up and block the CLI.
    stderr_path = home.parent / "cli-stderr.log"
    with (
        stderr_path.open("w") as stderr,
        subprocess.Popen(
            argv,
            cwd=cwd,
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=stderr,
            text=True,
        ) as process,
    ):
        try:
            _send(
                process,
                {
                    "type": "user",
                    "message": {"role": "user", "content": "hi"},
                    "parent_tool_use_id": None,
                    "session_id": "",
                },
            )
            return _run_with_timeout(process)
        except (AssertionError, TimeoutError) as error:
            process.kill()
            process.wait()
            tail = stderr_path.read_text(errors="replace")[-STDERR_TAIL_CHARS:]
            raise AssertionError(f"{error!r}\nCLI stderr tail:\n{tail}") from error
        finally:
            process.kill()


def _run_with_timeout(process: subprocess.Popen[str]) -> dict[str, Any]:
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(_read_init, process)
        try:
            return future.result(timeout=TIMEOUT_SECONDS)
        except TimeoutError:
            process.kill()
            raise


def _skills(init: dict[str, Any]) -> list[str]:
    return [str(skill) for skill in init.get("skills", [])]


def test_repo_and_user_skills_do_not_load_but_the_product_plugin_does(tmp_path: Path) -> None:
    argv, cwd = _argv(ClaudeSdkLLM(DEFAULT_MODEL_ROLES, AGENT_RUNTIME_DIR, tools=PRODUCT_TOOLS))
    init = _init_message(argv, cwd, _home(tmp_path))

    skills = _skills(init)
    assert "home-only" not in skills
    assert [s for s in skills if "bmad" in s] == []
    plugins = {p["name"]: p.get("path") for p in init.get("plugins", [])}
    assert plugins.get("copilot-agents") == str(AGENT_RUNTIME_DIR)
    assert init["cwd"] == str(AGENT_RUNTIME_DIR)
    # The Risk Analyst applies the product's raid-rubric Skill (Story 3.5).
    assert "copilot-agents:raid-rubric" in skills
    assert "copilot-agents:steerco-guideline" in skills
    assert set(init["tools"]) == {"Skill", "StructuredOutput"}


def test_product_plugin_skill_loads_qualified(tmp_path: Path) -> None:
    runtime = tmp_path / "runtime"
    shutil.copytree(AGENT_RUNTIME_DIR, runtime)
    skill = runtime / "skills" / "demo-skill"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo-skill\ndescription: A product Skill.\n---\nLoad me.\n"
    )
    roles = dict(DEFAULT_MODEL_ROLES.roles)
    roles[AgentRole.RISK_ANALYST] = ModelRoleSettings(
        model="claude-sonnet-5-5", effort="medium", skills=("demo-skill",)
    )
    argv, cwd = _argv(ClaudeSdkLLM(ModelRoles(roles=roles), runtime, tools=PRODUCT_TOOLS))

    init = _init_message(argv, cwd, _home(tmp_path))

    assert "copilot-agents:demo-skill" in _skills(init)
    assert "home-only" not in _skills(init)
    assert set(init["tools"]) == {"Skill", "StructuredOutput"}


def test_control_run_with_author_settings_loads_their_skills(
    tmp_path: Path, repo_root: Path
) -> None:
    argv, _ = _argv(ClaudeSdkLLM(DEFAULT_MODEL_ROLES, AGENT_RUNTIME_DIR, tools=PRODUCT_TOOLS))
    assert "--setting-sources=" in argv
    control = [
        "--setting-sources=user,project" if arg == "--setting-sources=" else arg for arg in argv
    ]
    init = _init_message(control, repo_root, _home(tmp_path))

    skills = _skills(init)
    assert "home-only" in skills
    assert any("bmad" in s for s in skills)
