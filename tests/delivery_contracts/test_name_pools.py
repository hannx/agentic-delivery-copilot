"""The fictional name pools live in delivery_contracts, shared by generation and redaction."""

from __future__ import annotations

from delivery_contracts import name_pools as shared
from mcp_delivery_data import name_pools as legacy


def test_legacy_module_re_exports_the_same_objects() -> None:
    assert legacy.FIRST_NAMES is shared.FIRST_NAMES
    assert legacy.LAST_NAMES is shared.LAST_NAMES
    assert legacy.COMPANY_NAMES is shared.COMPANY_NAMES
    assert legacy.EMAIL_DOMAIN is shared.EMAIL_DOMAIN
    assert legacy.email_for is shared.email_for


def test_shared_pools_are_tuples() -> None:
    assert isinstance(shared.FIRST_NAMES, tuple)
    assert isinstance(shared.LAST_NAMES, tuple)
    assert isinstance(shared.COMPANY_NAMES, tuple)
    assert shared.email_for("Ada", "Larkspur") == "ada.larkspur@example.com"
