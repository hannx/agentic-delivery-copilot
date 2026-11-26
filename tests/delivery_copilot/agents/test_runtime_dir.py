"""The product agent runtime is a local plugin named copilot-agents (AD-15)."""

from __future__ import annotations

import json

from delivery_copilot.agents.runtime_dir import AGENT_PLUGIN_NAME, AGENT_RUNTIME_DIR


def test_runtime_dir_is_the_copilot_agents_plugin() -> None:
    manifest = json.loads((AGENT_RUNTIME_DIR / ".claude-plugin" / "plugin.json").read_text())
    assert manifest["name"] == AGENT_PLUGIN_NAME == "copilot-agents"
    assert (AGENT_RUNTIME_DIR / "skills").is_dir()
    assert AGENT_RUNTIME_DIR.is_absolute()
