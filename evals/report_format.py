"""Markdown building blocks of the eval report: sources, number cells, tables (Story 4.5).

Only formatting: every value shown was computed by the scorers or read from a stored result.
Rates and money are rounded here, once, for display.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from evals.followup_scoring import NO_TRACE_TEXT
from evals.repeats import RATE_SCORES, ScoreName

CENT: Final = Decimal("0.01")
MARKDOWN_CHARS: Final = frozenset("\\`*_[]<>|")
"""Characters that could turn text from a run (model or source text) into Markdown markup."""


@dataclass(frozen=True)
class Source:
    """Where a number comes from: an eval's section and the trace, if one is stored."""

    eval_id: str
    trace_link: str | None = None

    @property
    def anchor(self) -> str:
        """The GitHub heading slug of ``### <eval_id>``."""
        return self.eval_id.lower()

    @property
    def link(self) -> str:
        """A link to the eval's section."""
        return f"[{self.eval_id}](#{self.anchor})"

    @property
    def trace(self) -> str:
        """The trace as a link, or ``no trace``."""
        return NO_TRACE_TEXT if self.trace_link is None else f"[trace](<{self.trace_link}>)"

    def cite(self, text: str) -> str:
        """``text`` followed by its source."""
        return f"{text} ({self.link}, {self.trace})"


def money(amount: Decimal | None) -> str:
    """Dollars to the cent; ``unknown`` when no cost was reported."""
    if amount is None:
        return "unknown"
    return f"${amount.quantize(CENT, rounding=ROUND_HALF_UP)}"


def rate(value: Decimal) -> str:
    """A share with two decimals."""
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP))


def count(value: Decimal) -> str:
    """A count (or the median of counts) without trailing zeros."""
    return format(value.normalize(), "f")


def score_number(name: ScoreName, value: Decimal) -> str:
    """A score's value: two decimals for a rate, plain for a count."""
    return rate(value) if name in RATE_SCORES else count(value)


def escape(text: str) -> str:
    """Text shown as plain text in a table cell or list item: one line, no markup (FR-46)."""
    flat = " ".join(text.split())
    return "".join(f"\\{char}" if char in MARKDOWN_CHARS else char for char in flat)


def table(header: Sequence[str], rows: Sequence[Sequence[str]]) -> list[str]:
    """A Markdown table."""
    lines = [f"| {' | '.join(header)} |", f"|{'|'.join('---' for _ in header)}|"]
    lines += [f"| {' | '.join(row)} |" for row in rows]
    return lines


def bullets(lines: Sequence[str]) -> list[str]:
    """Console lines as a Markdown list, their indentation kept as nesting, text escaped."""
    depths = [(len(line) - len(line.lstrip(" "))) // 2 for line in lines]
    top = min(depths, default=0)
    return [
        f"{'  ' * (depth - top)}- {escape(line)}" for line, depth in zip(lines, depths, strict=True)
    ]
