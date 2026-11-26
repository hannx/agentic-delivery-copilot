"""During pytest no test can open an internet connection (no network in tests)."""

from __future__ import annotations

import asyncio
import socket
import tempfile
from pathlib import Path

import pytest

# Nothing listens here, and the guard fails the test before any packet is sent.
CLOSED_LOCAL_PORT = ("127.0.0.1", 9)


@pytest.mark.parametrize("family", [socket.AF_INET, socket.AF_INET6])
def test_inet_connect_fails_the_test(family: socket.AddressFamily) -> None:
    host = "::1" if family == socket.AF_INET6 else CLOSED_LOCAL_PORT[0]
    with (
        socket.socket(family, socket.SOCK_STREAM) as sock,
        pytest.raises(pytest.fail.Exception, match="network"),
    ):
        sock.connect((host, CLOSED_LOCAL_PORT[1]))


def test_inet_connect_ex_fails_the_test() -> None:
    with (
        socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock,
        pytest.raises(pytest.fail.Exception, match="network"),
    ):
        sock.connect_ex(CLOSED_LOCAL_PORT)


def test_asyncio_inet_connection_fails_the_test() -> None:
    with pytest.raises(pytest.fail.Exception, match="network"):
        asyncio.run(asyncio.open_connection(*CLOSED_LOCAL_PORT))


def test_unix_socket_and_socketpair_still_work() -> None:
    left, right = socket.socketpair()
    with left, right:
        left.sendall(b"ping")
        assert right.recv(4) == b"ping"
    # A short directory: AF_UNIX paths are limited to about 100 bytes.
    with tempfile.TemporaryDirectory(dir="/tmp") as directory:  # short path needed
        path = str(Path(directory) / "s")
        with socket.socket(socket.AF_UNIX) as server, socket.socket(socket.AF_UNIX) as client:
            server.bind(path)
            server.listen()
            client.connect(path)


def test_asyncio_event_loop_still_works() -> None:
    async def answer() -> int:
        await asyncio.sleep(0)
        return 42

    assert asyncio.run(answer()) == 42
