"""The registry of every in-process product tool an agent role may be granted (AD-15).

Tools wrap SourcePort, the Fact Registry and deterministic queries; they read and never
send. The analyst stories (3.5-3.7) add their tools here. The SDK adapter refuses any tool
whose name or description says it could send email, post to a channel or reach
Stakeholders, and a test checks every tool listed here (FR-38).
"""

from __future__ import annotations

from typing import Any, Final

from claude_agent_sdk import SdkMcpTool

from delivery_copilot.agents.query_tools import QUERY_TOOLS
from delivery_copilot.agents.read_tools import READ_TOOLS

# Any: SDK tools take untyped JSON-like arguments.
PRODUCT_TOOLS: Final[tuple[SdkMcpTool[Any], ...]] = (*QUERY_TOOLS, *READ_TOOLS)
"""Every product tool; roles grant them by name in the Program config."""
