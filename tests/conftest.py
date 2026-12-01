"""Shared fixtures for the repository-level tests, and the secret and network guards.

The secret guard (AD-11) runs for the whole pytest session: every name listed in
``.env.example`` is removed from the process environment, so no subprocess can
inherit it, and any read of such a name through ``os.environ`` or ``os.getenv``
fails the test that made it.

The network guard runs for the same session: an internet (AF_INET or AF_INET6)
``connect`` or ``connect_ex`` on a socket in this process fails the test. Unix
sockets and socket pairs stay allowed; subprocesses are out of its scope.

The model-call guard runs for the same session: ``ClaudeSdkLLM``'s default ``query`` (the
real Claude Agent SDK entry point) is replaced, so an adapter a test builds without a fake
``query`` fails that test on its first call. Tests use the fake LLM only.
"""

from __future__ import annotations

import _socket
import os
import socket
import sys
from collections.abc import Iterator, Mapping, MutableMapping
from pathlib import Path
from typing import Any

import pytest

from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM

REPO_ROOT = Path(__file__).resolve().parent.parent


def _secret_names() -> frozenset[str]:
    """Return every variable name listed in ``.env.example``."""
    names: set[str] = set()
    for line in (REPO_ROOT / ".env.example").read_text().splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            names.add(stripped.partition("=")[0].strip())
    return frozenset(names)


class SecretGuardedEnviron(MutableMapping[str, str]):
    """``os.environ`` stand-in that fails the test on any read of a secret name."""

    def __init__(self, environ: MutableMapping[str, str], secrets: frozenset[str]) -> None:
        """Wrap ``environ``, guarding ``secrets``."""
        self.wrapped = environ
        self.secrets = secrets

    def __getitem__(self, key: str) -> str:
        """Return the variable, or fail the test if ``key`` names a secret."""
        if key in self.secrets:
            pytest.fail(f"a test read the secret {key} from the environment (AD-11)")
        return self.wrapped[key]

    def __setitem__(self, key: str, value: str) -> None:
        """Set the variable in the real environment."""
        self.wrapped[key] = value

    def __delitem__(self, key: str) -> None:
        """Remove the variable from the real environment."""
        del self.wrapped[key]

    def __iter__(self) -> Iterator[str]:
        """Iterate over variable names."""
        return iter(self.wrapped)

    def __len__(self) -> int:
        """Return the number of variables."""
        return len(self.wrapped)

    def __contains__(self, key: object) -> bool:
        """Say whether a variable is set, without reading its value."""
        return key in self.wrapped

    def copy(self) -> dict[str, str]:
        """Return a plain dict copy, like ``os.environ.copy()``."""
        return dict(self.wrapped)

    def __or__(self, other: Mapping[str, str]) -> dict[str, str]:
        """Return a merged dict, like ``os.environ | {...}``."""
        return dict(self.wrapped) | dict(other)

    def __ror__(self, other: Mapping[str, str]) -> dict[str, str]:
        """Return a merged dict, like ``{...} | os.environ``."""
        return dict(other) | dict(self.wrapped)


_INET_FAMILIES = frozenset({socket.AF_INET, socket.AF_INET6})
_REAL_CONNECT = socket.socket.connect
_REAL_CONNECT_EX = socket.socket.connect_ex


def _refuse_inet(sock: _socket.socket, address: object) -> None:
    """Fail the test if ``sock`` is an internet socket."""
    if sock.family in _INET_FAMILIES:
        pytest.fail(f"a test opened a network connection to {address!r}")


# Any: socket addresses are tuples or strings depending on the address family.
def _guarded_connect(self: _socket.socket, address: Any) -> None:
    _refuse_inet(self, address)
    _REAL_CONNECT(self, address)


def _guarded_connect_ex(self: _socket.socket, address: Any) -> int:
    _refuse_inet(self, address)
    return _REAL_CONNECT_EX(self, address)


# Any: the SDK's query options type is not needed to refuse the call.
def _refuse_query(*, prompt: str, options: Any) -> Any:
    pytest.fail("a test called the real Claude Agent SDK query; use the fake LLM")


_KWDEFAULTS = ClaudeSdkLLM.__init__.__kwdefaults__ or {}
_REAL_QUERY = _KWDEFAULTS.get("query")


def pytest_configure(config: pytest.Config) -> None:
    """Guard secrets, the network and the model for the session.

    Secrets are removed from the environment and ``os.environ`` is replaced by the
    guard; internet socket connects are refused; ``ClaudeSdkLLM``'s default ``query``
    fails the test.
    """
    _KWDEFAULTS["query"] = _refuse_query
    socket.socket.connect = _guarded_connect  # type: ignore[method-assign]  # session-wide guard
    socket.socket.connect_ex = _guarded_connect_ex  # type: ignore[method-assign]  # same
    secrets = _secret_names()
    for name in secrets:
        os.environ.pop(name, None)
        if os.supports_bytes_environ:
            os.environb.pop(name.encode(), None)
    # Replacing the object is the point: the guard is a drop-in mapping for the session.
    os.environ = SecretGuardedEnviron(os.environ, secrets)  # type: ignore[assignment]  # noqa: B003


def pytest_unconfigure(config: pytest.Config) -> None:
    """Put the real ``os.environ``, socket methods and SDK query back when the session ends."""
    _KWDEFAULTS["query"] = _REAL_QUERY
    socket.socket.connect = _REAL_CONNECT  # type: ignore[method-assign]  # restoring
    socket.socket.connect_ex = _REAL_CONNECT_EX  # type: ignore[method-assign]  # restoring
    if isinstance(os.environ, SecretGuardedEnviron):
        # Restores the original object saved by pytest_configure.
        os.environ = os.environ.wrapped  # type: ignore[assignment]  # noqa: B003


@pytest.fixture(autouse=True)
def secret_guard() -> SecretGuardedEnviron:
    """Fail fast if a test or fixture replaced the guarded ``os.environ``."""
    guard = os.environ
    assert isinstance(guard, SecretGuardedEnviron), "the secret guard was removed"
    return guard


@pytest.fixture
def repo_root() -> Path:
    """Return the repository root directory."""
    return REPO_ROOT


@pytest.fixture
def venv_bin() -> Path:
    """Return the directory of the active virtual environment's executables.

    Tests run tools from here, so they run exactly what ``uv run`` would run.
    """
    return Path(sys.executable).parent
