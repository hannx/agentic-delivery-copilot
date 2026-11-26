"""Fictional name pools for generated people and companies.

Every person and company name in generated data comes from these pools, and every email
address is built by :func:`email_for` on the reserved ``example.com`` domain. The pools are
public so redaction (Story 3.3) can recognise and replace exactly these names; they live in
``delivery_contracts`` because both the generator and the copilot import them.
"""

from __future__ import annotations

FIRST_NAMES: tuple[str, ...] = (
    "Ada",
    "Bram",
    "Cleo",
    "Dario",
    "Elin",
    "Fenna",
    "Gideon",
    "Hollis",
    "Ines",
    "Jorah",
    "Kaia",
    "Lennox",
    "Mara",
    "Niko",
    "Odile",
    "Pavel",
    "Quinn",
    "Rosalind",
    "Soren",
    "Talia",
    "Ulric",
    "Vesna",
    "Wren",
    "Xavi",
    "Yara",
    "Zeno",
    "Alba",
    "Bastian",
    "Corin",
    "Delphine",
    "Emrys",
    "Freya",
    "Galen",
    "Halina",
    "Ivo",
    "Juno",
    "Kestrel",
    "Linnea",
    "Matteo",
    "Nell",
)
"""Given names; combined with :data:`LAST_NAMES` they form fictional people."""

LAST_NAMES: tuple[str, ...] = (
    "Ashgrove",
    "Brindlewood",
    "Calderon",
    "Dunmere",
    "Elsworth",
    "Fairhollow",
    "Galloway",
    "Hartwell",
    "Ingleby",
    "Juniper",
    "Kestwick",
    "Larkspur",
    "Merriweather",
    "Northcote",
    "Oakhurst",
    "Pennington",
    "Quillon",
    "Ravensdale",
    "Stonebridge",
    "Thistlewood",
    "Underhill",
    "Valecourt",
    "Whitlock",
    "Yarrowby",
    "Zellwood",
    "Ambersley",
    "Blackthorn",
    "Copperfield",
    "Dovecote",
    "Emberly",
    "Fernsby",
    "Greywater",
    "Holloway",
    "Ivesdale",
    "Kingsmere",
    "Lindqvast",
    "Mossgrove",
    "Nettlefield",
    "Orchardson",
    "Pemberly",
)
"""Family names; combined with :data:`FIRST_NAMES` they form fictional people."""

COMPANY_NAMES: tuple[str, ...] = (
    "Brightmoor Foods",
    "Halvard Logistics",
    "Quillstone Consulting",
    "Tarnwick Industries",
    "Veridale Manufacturing",
    "Osterfield Retail",
    "Kelmont Testing Services",
    "Ashcombe Digital",
)
"""Fictional companies: the client, the delivery partner and the testing partner."""

EMAIL_DOMAIN = "example.com"
"""Reserved documentation domain (RFC 2606) used for every generated email address."""


def email_for(first: str, last: str) -> str:
    """Return the fictional email address ``first.last@example.com`` in lower case.

    Args:
        first: Given name from :data:`FIRST_NAMES`.
        last: Family name from :data:`LAST_NAMES`.

    Returns:
        The email address on :data:`EMAIL_DOMAIN`.
    """
    return f"{first.lower()}.{last.lower()}@{EMAIL_DOMAIN}"
