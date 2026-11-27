"""Re-export of the fictional name pools, now kept in :mod:`delivery_contracts.name_pools`.

The generator and its tests keep importing from here; the objects are the same.
"""

from __future__ import annotations

from delivery_contracts.name_pools import (
    COMPANY_NAMES,
    EMAIL_DOMAIN,
    FIRST_NAMES,
    LAST_NAMES,
    email_for,
)

__all__ = ["COMPANY_NAMES", "EMAIL_DOMAIN", "FIRST_NAMES", "LAST_NAMES", "email_for"]
