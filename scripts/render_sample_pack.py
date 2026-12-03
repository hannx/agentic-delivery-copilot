"""Owner demo: write the fictional sample SteerCo Pack as .pptx files (Story 5.2).

Run ``uv run python scripts/render_sample_pack.py``. It builds the pack view from the sample
in ``sample_pack.py`` (invented Program, facts and RAG Statuses; no model call) and writes
the review deck, with Citations next to Claims, and the final deck, without them. Open both
in PowerPoint and Keynote to check they open without a repair prompt.

``--style config/pack-styles/<client>.toml`` draws the decks in a client's brand, fonts and
colours (copy ``default.toml`` and change what the client's style guide says); without it the
approved consulting style is used.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from sample_pack import sample_pack, sample_registry, sample_review

from delivery_contracts.pack_style import PackStyle
from delivery_copilot.adapters.config_toml import load_pack_style
from delivery_copilot.adapters.pack_pptx import PptxPackRenderer
from delivery_copilot.domain.errors import PackStyleError
from delivery_copilot.domain.overrides import effective_state
from delivery_copilot.domain.pack import PackVariant
from delivery_copilot.domain.pack_view import build_pack_view

DEFAULT_OUT: Final = Path("runs/demo/sample-pack.pptx")
BOTH: Final = "both"


USAGE_ERROR: Final = 2


def _write(path: Path, variant: PackVariant, style: PackStyle) -> None:
    view = build_pack_view(
        sample_pack(), sample_registry(), effective_state(sample_review()), variant
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(PptxPackRenderer(style).render_pack(view))
    sys.stdout.write(f"{variant.value} pack: {path}\n")


def main(argv: Sequence[str] | None = None) -> int:
    """Write the sample pack; with ``--variant both`` the final deck gets a ``-final`` name."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where to write the deck")
    parser.add_argument(
        "--variant",
        choices=[BOTH, *(variant.value for variant in PackVariant)],
        default=BOTH,
        help="which deck to write (default: both)",
    )
    parser.add_argument(
        "--style", type=Path, help="style file (brand, fonts, colours); default: approved style"
    )
    args = parser.parse_args(argv)
    try:
        style = load_pack_style(args.style) if args.style else PackStyle()
    except PackStyleError as error:
        sys.stderr.write(f"{error}\n")
        return USAGE_ERROR
    for font in style.untested_fonts():
        sys.stderr.write(
            f"Warning: font {font} is wider than the fit checks assume or untested; "
            "check the deck for text running out of its boxes.\n"
        )
    out: Path = args.out
    if args.variant == BOTH:
        _write(out, PackVariant.REVIEW, style)
        _write(out.with_name(f"{out.stem}-final{out.suffix}"), PackVariant.FINAL, style)
    else:
        _write(out, PackVariant(args.variant), style)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
