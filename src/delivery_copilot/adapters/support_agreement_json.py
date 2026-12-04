"""The support verifier's measured agreement with the author, as one JSON file (Story 3.10).

``copilot-judge verifier`` writes it; every run reads it. A missing file means the agreement
was not measured yet; one that cannot be used is a warning and counts as not measured.
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

from pydantic import ValidationError

from delivery_contracts.support_verifier import SupportAgreement

logger = logging.getLogger(__name__)


def load_support_agreement(path: Path) -> SupportAgreement | None:
    """Return the agreement stored in ``path``; None if there is none or it cannot be used."""
    try:
        return SupportAgreement.model_validate_json(path.read_bytes())
    except FileNotFoundError:
        return None
    except (OSError, ValidationError) as error:
        logger.warning(
            "%s cannot be used (%s): the support verifier's verdicts stay provisional",
            path.name,
            type(error).__name__,
        )
        return None


def save_support_agreement(agreement: SupportAgreement, path: Path) -> None:
    """Put ``agreement`` in ``path`` in one step.

    Raises:
        OSError: If the file cannot be written; the old file is then unchanged.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(agreement.model_dump_json(indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)
