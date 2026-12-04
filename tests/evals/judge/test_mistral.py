"""The Mistral adapter over a fake transport: no network, no key, no real waiting."""

from __future__ import annotations

import http.client
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from delivery_copilot.domain.tracing import Usage
from evals.judge.mistral import HttpResponse, HttpsTransport, MistralJudge
from evals.judge.port import (
    JudgeAccountError,
    JudgeCallFailedError,
    JudgeError,
    JudgeInvalidReplyError,
    JudgeRateLimitedError,
    JudgeRequest,
)
from evals.settings import JudgeSettings

KEY = "fake-key-for-tests"
REQUEST = JudgeRequest(system="Rules", user="Text")
SETTINGS = JudgeSettings(retries=2, pause_seconds=Decimal(0), max_wait_seconds=Decimal(10))
NOW = datetime(2026, 12, 4, 9, 0, 0, tzinfo=UTC)


def _reply(content: str, finish: str = "stop", status: int = 200) -> HttpResponse:
    body = {
        "model": "mistral-large-4-0",
        "choices": [{"message": {"content": content}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 900, "completion_tokens": 40},
    }
    return HttpResponse(status, {}, json.dumps(body).encode())


GOOD = _reply('{"reason": "It says so", "score": 4}')


class _Transport:
    def __init__(self, *replies: HttpResponse | Exception) -> None:
        self.replies = list(replies)
        self.sent: list[tuple[Mapping[str, str], dict[str, object]]] = []

    def post(self, headers: Mapping[str, str], body: bytes) -> HttpResponse:
        self.sent.append((headers, json.loads(body)))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


class _Time:
    def __init__(self) -> None:
        self.seconds = 100.0
        self.waits: list[float] = []

    def sleep(self, seconds: float) -> None:
        self.waits.append(seconds)
        self.seconds += seconds

    def monotonic(self) -> float:
        return self.seconds


def _judge(
    transport: _Transport, time: _Time | None = None, settings: JudgeSettings = SETTINGS
) -> MistralJudge:
    clock = time or _Time()
    return MistralJudge(
        KEY,
        settings,
        transport=transport,
        sleep=clock.sleep,
        monotonic=clock.monotonic,
        now=lambda: NOW,
    )


def test_a_score_is_validated_and_returned_with_model_and_tokens() -> None:
    transport = _Transport(GOOD)

    reply = _judge(transport).score(REQUEST)

    assert (reply.score.score, reply.score.reason) == (4, "It says so")
    assert (reply.model, reply.usage) == (
        "mistral-large-4-0",
        Usage(input_tokens=900, output_tokens=40),
    )
    [(headers, body)] = transport.sent
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert body["model"] == "mistral-large-4-0"
    assert body["temperature"] == 0
    assert body["messages"] == [
        {"role": "system", "content": "Rules"},
        {"role": "user", "content": "Text"},
    ]
    schema = json.dumps(body["response_format"])
    assert '"type": "json_schema"' in schema
    assert '"strict": true' in schema
    assert '"additionalProperties": false' in schema
    assert schema.index('"reason"') < schema.index('"score"')


@pytest.mark.parametrize(
    "content",
    [
        "not json",
        '{"reason": "x", "score": 6}',
        '{"reason": "x", "score": "4"}',
        '{"reason": "x", "score": 4.5}',
        '{"reason": "  ", "score": 4}',
        '{"score": 4}',
        '{"reason": "x", "score": 4, "extra": 1}',
    ],
)
def test_a_reply_that_is_not_the_score_asked_for_is_refused(content: str) -> None:
    with pytest.raises(JudgeInvalidReplyError) as caught:
        _judge(_Transport(_reply(content))).score(REQUEST)

    assert caught.value.usage == Usage(input_tokens=900, output_tokens=40)


def test_a_cut_off_reply_and_a_body_without_choices_are_refused() -> None:
    with pytest.raises(JudgeInvalidReplyError, match="cut off"):
        _judge(_Transport(_reply('{"reason": "x", "score": 4}', "length"))).score(REQUEST)
    for body in (b"<html>", b"[]", b"{}", b'{"choices": []}', b'{"choices": [{"message": 1}]}'):
        with pytest.raises(JudgeInvalidReplyError):
            _judge(_Transport(HttpResponse(200, {}, body))).score(REQUEST)


@pytest.mark.parametrize(
    ("headers", "wait"),
    [
        ({"retry-after": "7"}, 7),
        ({"Retry-After": "7"}, 7),
        ({"retry-after-ms": "2500", "retry-after": "7"}, 2.5),
        ({"retry-after": "Fri, 04 Dec 2026 09:00:05 GMT"}, 5),
        ({"retry-after": "Fri, 04 Dec 2026 08:00:00 GMT"}, 0),
        ({"retry-after": "900"}, 10),  # capped
        ({"retry-after": "soon"}, 2),  # unreadable: the first backoff wait
        ({"retry-after": "nan"}, 2),
        ({"retry-after": "Fri, 04 Dec 2026 09:00:05 +999999999999999999"}, 2),
        ({}, 2),
    ],
)
def test_a_rate_limit_waits_as_told_and_retries(headers: dict[str, str], wait: float) -> None:
    time = _Time()

    reply = _judge(_Transport(HttpResponse(429, headers, b""), GOOD), time).score(REQUEST)

    assert reply.score.score == 4
    assert sum(time.waits) == wait


def test_backoff_doubles_and_then_gives_the_resumable_error() -> None:
    time = _Time()
    refused = HttpResponse(429, {}, b"")

    with pytest.raises(JudgeRateLimitedError):
        _judge(_Transport(refused, HttpResponse(503, {}, b""), refused), time).score(REQUEST)

    assert time.waits == [2, 4]


def test_connection_errors_and_timeouts_are_retried() -> None:
    transport = _Transport(TimeoutError("slow"), ConnectionResetError("gone"), GOOD)

    assert _judge(transport).score(REQUEST).score.score == 4


def test_calls_keep_the_minimum_pause() -> None:
    time = _Time()
    settings = SETTINGS.model_copy(update={"pause_seconds": Decimal("1.5")})
    judge = _judge(_Transport(GOOD, GOOD), time, settings)

    judge.score(REQUEST)
    judge.score(REQUEST)

    assert time.waits == [1.5]


@pytest.mark.parametrize(
    ("status", "error", "text"),
    [
        (402, JudgeAccountError, "prepaid credit"),
        (401, JudgeAccountError, "MISTRAL_API_KEY"),
        (400, JudgeCallFailedError, "HTTP 400"),
    ],
)
def test_other_refusals_are_not_retried(status: int, error: type[JudgeError], text: str) -> None:
    body = json.dumps({"message": f"bad \x1b[31m request {KEY}"}).encode()
    transport = _Transport(HttpResponse(status, {"x-secret": "header-value"}, body))

    with pytest.raises(error, match=text) as caught:
        _judge(transport).score(REQUEST)

    assert len(transport.sent) == 1
    message = str(caught.value)
    assert KEY not in message
    assert "header-value" not in message
    assert "\n" not in message
    assert "\x1b" not in message


@pytest.mark.parametrize(
    "key", ["", "two words", "smart\N{RIGHT DOUBLE QUOTATION MARK}quote", "line\nbreak"]
)
def test_a_key_that_cannot_be_a_key_is_refused_without_showing_it(key: str) -> None:
    with pytest.raises(JudgeAccountError, match="MISTRAL_API_KEY") as caught:
        MistralJudge(key, SETTINGS, transport=_Transport())
    assert not key or key not in str(caught.value)


def test_the_key_is_not_in_the_judges_repr() -> None:
    assert KEY not in repr(_judge(_Transport()))


def test_an_explained_refusal_is_read_from_detail_too() -> None:
    body = json.dumps({"detail": [{"msg": "unknown field"}]}).encode()

    with pytest.raises(JudgeCallFailedError, match="unknown field"):
        _judge(_Transport(HttpResponse(422, {}, body))).score(REQUEST)


def test_the_real_transport_sends_the_request_as_given(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[object] = []

    class _Response:
        status = 200

        def getheaders(self) -> list[tuple[str, str]]:
            return [("X-A", "b")]

        def read(self) -> bytes:
            return b"{}"

    class _Connection:
        def __init__(self, host: str, *, timeout: float) -> None:
            calls.append((host, timeout))

        def request(self, method: str, path: str, *, body: bytes, headers: object) -> None:
            calls.append((method, path, body, headers))

        def getresponse(self) -> _Response:
            return _Response()

        def close(self) -> None:
            calls.append("closed")

    monkeypatch.setattr(http.client, "HTTPSConnection", _Connection)

    response = HttpsTransport(7.0).post({"A": "1"}, b"body")

    assert response == HttpResponse(200, {"X-A": "b"}, b"{}")
    assert calls == [
        ("api.mistral.ai", 7.0),
        ("POST", "/v1/chat/completions", b"body", {"A": "1"}),
        "closed",
    ]
