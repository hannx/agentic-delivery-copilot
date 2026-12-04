"""The judge port over Mistral's chat completions API (docs.mistral.ai, read 2026-12-04).

Plain HTTPS from the standard library, behind a small transport that tests replace. Calls
keep a minimum pause; a rate limit, a server error or a lost connection is retried after the
wait the API names (or a doubling one), and then ends in an error that can be resumed. The
key is only ever put in the request header: no error text or ``repr`` holds it.
"""

from __future__ import annotations

import email.utils
import http.client
import json
import math
import re
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Any, Final, Protocol

from pydantic import BaseModel, ValidationError

from delivery_copilot.domain.tracing import Usage
from evals.judge.port import (
    JudgeAccountError,
    JudgeCallFailedError,
    JudgeInvalidReplyError,
    JudgeRateLimitedError,
    JudgeReply,
    JudgeRequest,
    JudgeScore,
)
from evals.judge.text import one_line
from evals.settings import JudgeSettings

API_HOST: Final = "api.mistral.ai"
API_PATH: Final = "/v1/chat/completions"
SEED: Final = 42
MAX_DETAIL: Final = 200
MILLISECONDS: Final = 1000
KEY_NAME: Final = "MISTRAL_API_KEY"
NO_CREDIT: Final = (
    "Mistral has no free API usage: add prepaid credit to the account (Admin, Billing), then "
    "run the same command again"
)
KEY_REFUSED: Final = f"Mistral refused the key in {KEY_NAME}: check it, or make a new one"
KEY_MALFORMED: Final = (
    f"{KEY_NAME} is empty or holds spaces or other characters no key has: paste the key again"
)
_KEY: Final = re.compile(r"[\x21-\x7e]+")
_NUMBER: Final = re.compile(r"[0-9]+(?:\.[0-9]+)?")
RESPONSE_FORMAT: Final = {
    "type": "json_schema",
    "json_schema": {
        "name": "judge_score",
        "strict": True,
        "schema": {
            "type": "object",
            "properties": {
                "reason": {"type": "string", "description": "Why, in one or two sentences."},
                "score": {"type": "integer", "description": "The score, 1 to 5."},
            },
            "required": ["reason", "score"],
            "additionalProperties": False,
        },
    },
}


@dataclass(frozen=True)
class HttpResponse:
    """What the API answered."""

    status: int
    headers: Mapping[str, str]
    body: bytes


class HttpTransport(Protocol):
    """Sends one request to the chat completions API."""

    def post(self, headers: Mapping[str, str], body: bytes) -> HttpResponse:
        """Return the response.

        Raises:
            OSError: If there is no connection or it timed out.
            http.client.HTTPException: If the response is broken.
        """
        ...


@dataclass(frozen=True)
class HttpsTransport:
    """The real transport: one HTTPS connection per request."""

    timeout: float

    def post(self, headers: Mapping[str, str], body: bytes) -> HttpResponse:
        """Send ``body`` and return the response."""
        connection = http.client.HTTPSConnection(API_HOST, timeout=self.timeout)
        try:
            connection.request("POST", API_PATH, body=body, headers=dict(headers))
            response = connection.getresponse()
            return HttpResponse(response.status, dict(response.getheaders()), response.read())
        finally:
            connection.close()


class _Message(BaseModel):
    content: str


class _Choice(BaseModel):
    message: _Message
    finish_reason: str | None = None


class _Completion(BaseModel):
    model: str
    choices: tuple[_Choice, ...]


def _json(body: bytes) -> Any:  # Any: whatever JSON the API sent; None if it is not JSON
    try:
        return json.loads(body)
    except (ValueError, RecursionError):
        return None


def _usage(data: object) -> Usage | None:
    usage = data.get("usage") if isinstance(data, dict) else None
    if not isinstance(usage, dict):
        return None
    counts = [usage.get("prompt_tokens"), usage.get("completion_tokens")]
    known = [c for c in counts if isinstance(c, int) and not isinstance(c, bool) and c >= 0]
    if len(known) != len(counts):
        return None
    return Usage(input_tokens=known[0], output_tokens=known[1])


def _parse(body: bytes) -> JudgeReply:
    data = _json(body)
    usage = _usage(data)
    try:
        completion = _Completion.model_validate(data)
        choice = completion.choices[0]
    except (ValidationError, IndexError) as error:
        msg = "the judge's reply was not a chat completion"
        raise JudgeInvalidReplyError(msg, usage) from error
    if choice.finish_reason == "length":
        msg = "the judge's reply was cut off (max_tokens)"
        raise JudgeInvalidReplyError(msg, usage)
    try:
        score = JudgeScore.model_validate_json(choice.message.content)
    except ValidationError as error:
        msg = "the judge's reply was not a reason and a whole score from 1 to 5"
        raise JudgeInvalidReplyError(msg, usage) from error
    return JudgeReply(score, completion.model, usage)


class MistralJudge:
    """Scores one text per call with a Mistral model."""

    def __init__(  # noqa: PLR0913  # the clocks and the transport are injected for tests
        self,
        key: str,
        settings: JudgeSettings,
        *,
        transport: HttpTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        """Use ``key`` with the model and limits of ``settings``.

        Raises:
            JudgeAccountError: If ``key`` cannot be a key.
        """
        if not _KEY.fullmatch(key):
            raise JudgeAccountError(KEY_MALFORMED, Usage())
        self._key = key
        self._settings = settings
        self._transport = transport or HttpsTransport(float(settings.timeout_seconds))
        self._sleep = sleep
        self._monotonic = monotonic
        self._now = now
        self._last_call: float | None = None

    def score(self, request: JudgeRequest) -> JudgeReply:
        """Return the judge's score.

        Raises:
            JudgeRateLimitedError: If every retry was refused or lost.
            JudgeAccountError: If the key is refused or the account has no credit.
            JudgeInvalidReplyError: If the reply is not a valid score.
            JudgeCallFailedError: If the API refused the request for another reason.
        """
        body = self._body(request)
        for attempt in range(self._settings.retries + 1):
            response = self._post(body)
            if response is not None and not _is_retryable(response.status):
                return self._result(response)
            if attempt < self._settings.retries:
                self._wait(self._retry_wait(response, attempt))
        if response is None:
            raise JudgeRateLimitedError("the judge's API could not be reached")
        msg = f"the judge's API is busy or rate limited (HTTP {response.status})"
        raise JudgeRateLimitedError(msg, Usage())

    def _body(self, request: JudgeRequest) -> bytes:
        return json.dumps(
            {
                "model": self._settings.model,
                "messages": [
                    {"role": "system", "content": request.system},
                    {"role": "user", "content": request.user},
                ],
                "temperature": 0,
                "random_seed": SEED,
                "max_tokens": self._settings.max_tokens,
                "response_format": RESPONSE_FORMAT,
            }
        ).encode("utf-8")

    def _post(self, body: bytes) -> HttpResponse | None:
        """The API's response; None when the connection failed or timed out."""
        if self._last_call is not None:
            since = self._monotonic() - self._last_call
            self._wait(float(self._settings.pause_seconds) - since)
        headers = {
            "Authorization": f"Bearer {self._key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        try:
            return self._transport.post(headers, body)
        except (OSError, http.client.HTTPException):
            return None
        finally:
            self._last_call = self._monotonic()

    def _wait(self, seconds: float) -> None:
        if seconds > 0:
            self._sleep(seconds)

    def _retry_wait(self, response: HttpResponse | None, attempt: int) -> float:
        asked = None if response is None else self._retry_after(response.headers)
        wait = float(self._settings.first_wait_seconds) * 2**attempt if asked is None else asked
        return min(wait, float(self._settings.max_wait_seconds))

    def _retry_after(self, headers: Mapping[str, str]) -> float | None:
        """The wait the API asks for, in seconds; None when it names none we can read."""
        lower = {name.lower(): value.strip() for name, value in headers.items()}
        milliseconds = lower.get("retry-after-ms", "")
        if _NUMBER.fullmatch(milliseconds):
            return float(milliseconds) / MILLISECONDS
        value = lower.get("retry-after", "")
        if _NUMBER.fullmatch(value):
            return float(value)
        try:
            until = email.utils.parsedate_to_datetime(value)
            until = until if until.tzinfo else until.replace(tzinfo=UTC)
            return math.ceil(max((until - self._now()).total_seconds(), 0))
        except (ValueError, OverflowError):
            return None

    def _result(self, response: HttpResponse) -> JudgeReply:
        if response.status == HTTPStatus.OK:
            return _parse(response.body)
        if response.status == HTTPStatus.PAYMENT_REQUIRED:
            raise JudgeAccountError(NO_CREDIT, Usage())
        if response.status in {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}:
            raise JudgeAccountError(KEY_REFUSED, Usage())
        data = _json(response.body)
        detail = (data.get("message") or data.get("detail")) if isinstance(data, dict) else None
        text = one_line(str(detail or "no reason given").replace(self._key, "[SECRET]"))
        msg = f"the judge's API refused the request (HTTP {response.status}): {text[:MAX_DETAIL]}"
        raise JudgeCallFailedError(msg, Usage())


def _is_retryable(status: int) -> bool:
    return (
        status in {HTTPStatus.TOO_MANY_REQUESTS, HTTPStatus.REQUEST_TIMEOUT}
        or status >= HTTPStatus.INTERNAL_SERVER_ERROR
    )
