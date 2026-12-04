"""Which slide shows each location of the SteerCo Pack (``risks.rows[0].owner`` → slide 9).

:class:`PackSlides` follows the deck builder's slide order, so a number is the slide's page in
the deck. A location no slide shows (a Risk or CR Candidate the DM dismissed as a false
positive, the dropped Change requests slide) has none. The cover message is on no slide, but
it is sent with the pack, so its text counts as shown.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final

from delivery_contracts.steerco_pack import ChangeRequestKind, SteercoPack
from delivery_copilot.domain.overrides import EffectiveState
from delivery_copilot.domain.pack_writer_inputs import dismissed_ids
from delivery_copilot.domain.steerco_deck import DeckContext, slide_order
from delivery_copilot.domain.steerco_deck_view import SlideKind

COVER_MESSAGE: Final = "cover_message"
_LOCATION: Final = re.compile(r"(?P<notes>notes\.)?(?P<head>[a-z_]+)(?:\[(?P<index>\d+)\])?")
_HEADS: Final = {
    "decisions_title": SlideKind.DECISIONS,
    "decisions": SlideKind.DECISION_DETAIL,
    "change_requests_title": SlideKind.CHANGE_REQUESTS,
    "actions_title": SlideKind.ACTIONS,
    "previous_actions": SlideKind.ACTIONS,
    "next_period": SlideKind.ACTIONS,
}
"""The slide of each pack field that is not named after its slide."""


@dataclass(frozen=True)
class PackSlides:
    """The slides of one pack, in deck order, and the rows no slide shows.

    Attributes:
        order: The deck's slide kinds; a slide's number is its place, from 1.
        hidden: Locations of the rows the DM dismissed as false positives.
    """

    order: tuple[SlideKind, ...]
    hidden: tuple[str, ...] = ()

    @classmethod
    def of(cls, pack: SteercoPack, state: EffectiveState, context: DeckContext) -> PackSlides:
        """Return the slides ``pack`` has with the run's effective state."""
        dismissed = dismissed_ids(state)
        risks = [
            f"risks.rows[{index}]"
            for index, row in enumerate(pack.risks.rows)
            if row.risk_id in dismissed
        ]
        changes = [
            index
            for index, row in enumerate(pack.change_requests)
            if row.kind is ChangeRequestKind.CANDIDATE and row.change_request_id in dismissed
        ]
        visible = tuple(
            row for index, row in enumerate(pack.change_requests) if index not in changes
        )
        order = slide_order(pack.model_copy(update={"change_requests": visible}), context)
        return cls(order, (*risks, *(f"change_requests[{index}]" for index in changes)))

    def number(self, location: str) -> int | None:
        """The number of the slide showing ``location``; None if no slide does."""
        match = _LOCATION.match(location)
        if match is None or location.startswith(self.hidden):
            return None
        head = match["head"]
        kinds = {kind.value: kind for kind in SlideKind}
        kind = kinds.get(head) if match["notes"] else _HEADS.get(head, kinds.get(head))
        if kind is None or kind not in self.order:
            return None
        first = self.order.index(kind) + 1
        return first + int(match["index"] or 0) if kind is SlideKind.DECISION_DETAIL else first

    def place(self, location: str) -> str:
        """Where the DM finds ``location``: ``slide 4``, ``cover message`` or ``no slide``."""
        if location.startswith(COVER_MESSAGE):
            return "cover message"
        number = self.number(location)
        return "no slide" if number is None else f"slide {number}"

    def shows(self, location: str) -> bool:
        """Whether a slide, its notes or the cover message shows ``location``."""
        return location.startswith(COVER_MESSAGE) or self.number(location) is not None
