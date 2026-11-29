"""Find pluggable domain modules by name prefix: report sections and compute steps.

Stories add a Run Report section or a compute step as one new module, never by editing a
shared list, so parallel stories do not touch the same line. Each such module exposes one
object under a known attribute (``SECTION``, ``COMPUTE``) whose ``key`` equals the module
name after the prefix.
"""

from __future__ import annotations

import importlib
import pkgutil
from typing import Protocol

from delivery_copilot.domain.errors import CopilotError


class Keyed(Protocol):
    """Anything discovered: it has a key naming its module."""

    @property
    def key(self) -> str:
        """The code name, equal to the module suffix."""
        ...


def _exposed[T: Keyed](
    module_name: str, key: str, attribute: str, kind: type[T], error: type[CopilotError]
) -> T:
    module = importlib.import_module(module_name)
    found = getattr(module, attribute, None)
    if found is None:
        msg = f"{module_name} defines no {attribute}"
        raise error(msg)
    if not isinstance(found, kind):
        msg = f"{module_name}.{attribute} is not a {kind.__name__}"
        raise error(msg)
    if found.key != key:
        msg = f"{module_name}.{attribute} has key {found.key!r}; it must be {key!r}"
        raise error(msg)
    return found


def discover_modules[T: Keyed](
    package: str, prefix: str, attribute: str, kind: type[T], error: type[CopilotError]
) -> tuple[T, ...]:
    """Return ``attribute`` of every ``<prefix><key>`` module in ``package``, by module name.

    Raises:
        CopilotError: ``error``, if a module lacks ``attribute``, it is not a ``kind``, or
            its key differs from the module's suffix.
    """
    search_path = importlib.import_module(package).__path__
    return tuple(
        _exposed(f"{package}.{info.name}", info.name.removeprefix(prefix), attribute, kind, error)
        for info in sorted(pkgutil.iter_modules(search_path), key=lambda info: info.name)
        if info.name.startswith(prefix) and not info.ispkg
    )
