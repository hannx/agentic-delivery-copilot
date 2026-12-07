"""The cost gate of a demo that calls a real model: the key is set, the cost is stated and agreed.

``copilot demo --record`` and ``--live`` need ``ANTHROPIC_API_KEY`` (checked, never printed),
state the worst-case cost from the Program's spend cap and ask before any call unless
``--yes``. Secrets are read only here and in the other composition roots, from an explicit
environment mapping (default ``os.environ``).
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from decimal import Decimal
from typing import Final

from delivery_copilot.bootstrap.tracing import SECRET_ENV_NAMES
from delivery_copilot.domain.demo import DemoError, worst_case_cost_usd

API_KEY: Final = "ANTHROPIC_API_KEY"
Echo = Callable[[str], None]
Confirm = Callable[[str], bool]


class DemoKeyMissingError(DemoError):
    """A recording or live run needs ``ANTHROPIC_API_KEY``."""


class DemoDeclinedError(DemoError):
    """The owner declined the cost; nothing was spent or written."""


def environ(env: Mapping[str, str] | None) -> Mapping[str, str]:
    """Return ``env``, or the process environment if None."""
    return os.environ if env is None else env


def secret_values(env: Mapping[str, str]) -> list[str]:
    """Return the secret values set in ``env``, for the leak scan."""
    return [value for name in SECRET_ENV_NAMES if (value := env.get(name))]


def cost_gate(  # noqa: PLR0913  # the cap, what is capped and how to ask
    cap: Decimal,
    *,
    runs: int,
    followups: int,
    edits: int,
    env: Mapping[str, str],
    assume_yes: bool,
    echo: Echo,
    confirm: Confirm,
    label: str,
) -> None:
    """Check the key is set (never print it), state the worst-case cost and ask.

    Each line and the question start with ``[label]``, like every other line of the run.
    """
    if not env.get(API_KEY, "").strip():
        msg = f"this needs {API_KEY} in the environment; nothing was called (docs/demo.md)"
        raise DemoKeyMissingError(msg)
    worst = worst_case_cost_usd(cap, runs=runs, followups=followups, edits=edits)
    echo(
        f"[{label}] Worst-case cost: USD {worst} ({runs} Weekly Run(s), {followups} "
        f"Follow-up(s) and {edits} edit(s), each capped at USD {cap}); reused recorded calls "
        "cost nothing."
    )
    if not assume_yes and not confirm(f"[{label}] Make real model calls for up to USD {worst}?"):
        msg = "declined: no model was called, nothing was spent and nothing was written"
        raise DemoDeclinedError(msg)
