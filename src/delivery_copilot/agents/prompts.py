"""System prompts of the product agents, kept as versioned files (AD-15).

Each prompt is ``prompts/<name>.md`` next to this module; it is read as it is, never
built from run data.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

PROMPTS_DIR: Final = Path(__file__).resolve().parent / "prompts"
"""Where the prompt files live."""
PROMPT_NAME_PATTERN: Final = r"^[a-z][a-z0-9_]*$"
_PROMPT_NAME: Final = re.compile(PROMPT_NAME_PATTERN)


class PromptNotFoundError(LookupError):
    """No prompt file has the given name."""


def load_prompt(name: str) -> str:
    """Return the text of the system prompt ``prompts/<name>.md``.

    Raises:
        PromptNotFoundError: If the name is not a prompt name or no such file exists.
    """
    if not _PROMPT_NAME.fullmatch(name):
        msg = f"{name!r} is not a prompt name (it must match {PROMPT_NAME_PATTERN})"
        raise PromptNotFoundError(msg)
    path = PROMPTS_DIR / f"{name}.md"
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        msg = f"no prompt file named {name}"
        raise PromptNotFoundError(msg) from error
