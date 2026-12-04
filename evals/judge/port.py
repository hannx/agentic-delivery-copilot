"""The judge port: one text in, one validated score out, and how a call can fail (AD-9).

Only the eval judge uses it. Adapters validate every reply at the boundary; an error message
never holds the API key.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Protocol

from pydantic import Field

from delivery_contracts.base import ContractModel, Text
from delivery_copilot.domain.tracing import Usage
from evals.errors import EvalError

ScoreValue = Annotated[int, Field(strict=True, ge=1, le=5)]
"""A rubric score: a whole number from 1 to 5."""


class JudgeScore(ContractModel):
    """What the judge returns: the reason first, then the score it leads to."""

    reason: Text
    score: ScoreValue


@dataclass(frozen=True)
class JudgeRequest:
    """One question to the judge: the rules, and the untrusted text to score."""

    system: str
    user: str


@dataclass(frozen=True)
class JudgeReply:
    """A validated score with the model that gave it and its token counts, if reported."""

    score: JudgeScore
    model: str
    usage: Usage | None


class JudgePort(Protocol):
    """Scores one text."""

    def score(self, request: JudgeRequest) -> JudgeReply:
        """Return the judge's score.

        Raises:
            JudgeError: If there is no valid score; the subclass says what to do next.
        """
        ...


class JudgeError(EvalError):
    """The judge gave no valid score."""

    def __init__(self, message: str, usage: Usage | None = None) -> None:
        """Keep the tokens the failed call used; None when they are not known."""
        super().__init__(message)
        self.usage = usage


class JudgeRateLimitedError(JudgeError):
    """The API was rate limited or not reachable after every retry: resume later."""


class JudgeAccountError(JudgeError):
    """The key or the account is refused: the owner must act, so it is not retried."""


class JudgeInvalidReplyError(JudgeError):
    """The reply was not the score that was asked for."""


class JudgeCallFailedError(JudgeError):
    """The API refused the request for another reason."""
