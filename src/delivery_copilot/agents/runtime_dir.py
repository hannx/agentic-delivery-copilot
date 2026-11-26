"""Where product agents run: the local ``copilot-agents`` plugin (AD-15).

The directory holds only data: the plugin manifest and, from the Skill stories on,
``skills/<name>/SKILL.md``. It is the agents' working directory and their only Skill
source; the author's ``.claude/`` is never loaded.
"""

from __future__ import annotations

from pathlib import Path

AGENT_RUNTIME_DIR = Path(__file__).resolve().parent / "runtime"
"""Absolute path of the product plugin directory."""

AGENT_PLUGIN_NAME = "copilot-agents"
"""Plugin name; Skills are invoked as ``copilot-agents:<skill>``."""
