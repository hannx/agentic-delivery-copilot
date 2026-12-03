"""Owner demo: write the fictional sample SteerCo Pack as .pptx files (Story 5.2).

Run ``uv run python scripts/render_sample_pack.py``. It builds the pack view from the sample
in ``sample_pack.py`` (invented Program, facts and RAG Statuses; no model call) and writes
the review deck, with Citations next to Claims, and the final deck, without them. Open both
in PowerPoint and Keynote to check they open without a repair prompt.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from sample_pack import sample_pack, sample_registry, sample_review

from delivery_copilot.adapters.pack_pptx import PptxPackRenderer
from delivery_copilot.domain.overrides import effective_state
from delivery_copilot.domain.pack import PackVariant
from delivery_copilot.domain.pack_view import build_pack_view

DEFAULT_OUT: Final = Path("runs/demo/sample-pack.pptx")
BOTH: Final = "both"


def _write(path: Path, variant: PackVariant) -> None:
    view = build_pack_view(
        sample_pack(), sample_registry(), effective_state(sample_review()), variant
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(PptxPackRenderer().render_pack(view))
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
    args = parser.parse_args(argv)
    out: Path = args.out
    if args.variant == BOTH:
        _write(out, PackVariant.REVIEW)
        _write(out.with_name(f"{out.stem}-final{out.suffix}"), PackVariant.FINAL)
    else:
        _write(out, PackVariant(args.variant))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
