"""How far the Citation support verifier agrees with the author (Story 3.10, FR-39).

The verifier is product code; what it is measured with is the author's own ``claim_support``
labels, made with the labelling tool of the judge. A label of 4 or 5 means the cited text
supports the Claim. The verifier is asked through the same function as in a run.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

import anyio

from delivery_contracts.model_roles import ModelRoleSettings
from delivery_contracts.support_verifier import SupportAgreement, SupportFinding
from delivery_copilot.application.support_verifier import SupportSession, verifier_version
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claim_support import CAUGHT_CAVEAT, FINDING_TEXTS, SupportPair
from evals.errors import EvalError
from evals.judge.calibration import NOT_MEASURABLE, quadratic_weighted_kappa, shown
from evals.judge.examples import JudgeData
from evals.judge.rubrics import Rubric
from evals.judge.text import one_line
from evals.settings import JudgeSettings

SUPPORTED_FROM: Final = 4
"""The lowest label that means "supported"."""


@dataclass(frozen=True)
class LabelledClaim:
    """A Claim with the text it cites and the author's score of 1 to 5."""

    pair: SupportPair
    score: int

    @property
    def supported(self) -> bool:
        """Whether the author found the Claim supported."""
        return self.score >= SUPPORTED_FROM


def labelled_claims(data: JudgeData, rubric: Rubric) -> tuple[LabelledClaim, ...]:
    """Return the examples of ``rubric`` labelled with its current text."""
    scores = {
        label.example_id: label.score
        for label in data.labels
        if label.rubric_version == rubric.version
    }
    return tuple(
        LabelledClaim(
            SupportPair(example.item.text, example.item.evidence), scores[example.example_id]
        )
        for example in data.examples
        if example.item.rubric is rubric.rubric_id and example.example_id in scores
    )


@dataclass(frozen=True)
class Comparison:
    """The verifier's findings beside the author's labels, for the Claims that have both."""

    pairs: tuple[tuple[LabelledClaim, SupportFinding], ...]

    @classmethod
    def of(
        cls, claims: Sequence[LabelledClaim], findings: Mapping[SupportPair, SupportFinding]
    ) -> Comparison:
        """Compare ``claims`` with ``findings``; a Claim without a finding is left out."""
        return cls(tuple((c, findings[c.pair]) for c in claims if c.pair in findings))

    @property
    def disagreements(self) -> tuple[tuple[LabelledClaim, SupportFinding], ...]:
        """The Claims on which the two differ."""
        return tuple((c, f) for c, f in self.pairs if c.supported is not f.supports)

    def agreement(self, verifier_version: str) -> SupportAgreement:
        """The counts to store for this version of the verifier."""
        unsupported = [finding for claim, finding in self.pairs if not claim.supported]
        return SupportAgreement(
            verifier_version=verifier_version,
            compared=len(self.pairs),
            agreed=len(self.pairs) - len(self.disagreements),
            unsupported=len(unsupported),
            caught=sum(not finding.supports for finding in unsupported),
        )

    def lines(self, agreement: SupportAgreement, settings: JudgeSettings) -> list[str]:
        """What the author reads: the agreement, then each disagreement."""
        kappa = quadratic_weighted_kappa(
            [(int(c.supported), int(f.supports)) for c, f in self.pairs]
        )
        text = NOT_MEASURABLE if kappa is None else shown(kappa, settings.min_kappa)
        caught = f"it caught {agreement.caught} of them ({CAUGHT_CAVEAT})."
        lines = [
            f"The support verifier agreed with you on {agreement.agreed} of "
            f"{agreement.compared} Claims (kappa {text}).",
            f"You found {agreement.unsupported} not supported; {caught}"
            if agreement.unsupported
            else "You found no Claim that is not supported, so this does not show whether the "
            "verifier would catch one.",
        ]
        for claim, finding in self.disagreements:
            its = "supported" if finding.supports else f"not supported: {FINDING_TEXTS[finding]}"
            lines.append(
                f"- You: {claim.score}. Verifier: {its}. Claim: {one_line(claim.pair.text)}"
            )
        return lines


@dataclass(frozen=True)
class EchoRecorder:
    """Shows what went wrong with a verifier call; there is no run to log it in."""

    echo: Callable[[str], None]

    def record(self, result: CheckResult) -> None:
        """Show the failed ``result``."""
        self.echo(one_line(result.detail))


def check_enough(claims: Sequence[LabelledClaim], settings: JudgeSettings) -> None:
    """Refuse to measure on too few labelled Claims.

    Raises:
        EvalError: Saying how many are missing and how to get them.
    """
    missing = settings.min_verifier_pairs - len(claims)
    if missing > 0:
        msg = (
            f"{len(claims)} Claims are labelled and {settings.min_verifier_pairs} are needed: "
            f"{missing} are missing. Nothing was sent. Run `uv run copilot-judge label`; if "
            "nothing is left to label, run `uv run copilot-judge collect` after another eval"
        )
        raise EvalError(msg)


def measure(
    claims: Sequence[LabelledClaim],
    session: SupportSession,
    role: ModelRoleSettings,
    settings: JudgeSettings,
    echo: Callable[[str], None],
) -> SupportAgreement | None:
    """Ask the verifier about ``claims`` and show the comparison; None with too few verdicts."""
    try:
        answers = anyio.run(session.judge, [claim.pair for claim in claims], "labelled Claims")
    finally:
        session.tracer.flush()
    found = Comparison.of(claims, answers.findings)
    for reason in dict.fromkeys(answers.not_checked.values()):
        echo(f"Some Claims were {reason}.")
    if len(found.pairs) < settings.min_verifier_pairs:
        echo(
            f"Only {len(found.pairs)} of {len(claims)} Claims got a verdict and "
            f"{settings.min_verifier_pairs} are needed: nothing was saved. Run the command again."
        )
        return None
    agreement = found.agreement(verifier_version(role))
    for line in found.lines(agreement, settings):
        echo(line)
    return agreement
