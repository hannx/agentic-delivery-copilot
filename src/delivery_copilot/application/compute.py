"""Find the compute steps: every ``compute_<key>`` module of the domain.

A story adds facts and Signal checks as one new domain module exposing ``COMPUTE`` (a
:class:`ComputeStep`), never by editing a shared list (see docs/adding-facts-and-signal-checks.md).
"""

from __future__ import annotations

from typing import Final

from delivery_copilot.application.discovery import discover_modules
from delivery_copilot.domain.compute import ComputeStep
from delivery_copilot.domain.errors import ComputeStepError

COMPUTE_MODULE_PREFIX: Final = "compute_"
COMPUTE_PACKAGE: Final = "delivery_copilot.domain"


def discover_compute_steps(package: str = COMPUTE_PACKAGE) -> tuple[ComputeStep, ...]:
    """Return the ``COMPUTE`` of every ``compute_<key>`` module in ``package``.

    Steps come back in run order (order number, then key).

    Raises:
        ComputeStepError: If a compute module has no ``COMPUTE``, it is not a
            :class:`ComputeStep`, or its key differs from the module's suffix.
    """
    steps = discover_modules(
        package, COMPUTE_MODULE_PREFIX, "COMPUTE", ComputeStep, ComputeStepError
    )
    return tuple(sorted(steps, key=lambda step: (step.order, step.key)))
