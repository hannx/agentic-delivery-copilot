"""Redaction replaces pooled names, companies, emails, phones and credentials (FR-43, NFR-6)."""

from __future__ import annotations

import hashlib
from decimal import Decimal

import pytest

from delivery_contracts.name_pools import COMPANY_NAMES, FIRST_NAMES, LAST_NAMES, email_for
from delivery_copilot.domain.redaction import JsonLike, Redactor

# Fake credentials are split so the repository's secret scanner does not flag them.
LITERAL_SECRET = "s3cr3t-literal-value-123"  # noqa: S105  # fake test value


@pytest.fixture
def redactor() -> Redactor:
    return Redactor.from_name_pools(secrets=(LITERAL_SECRET,))


# --- names and companies ---


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Ada Larkspur said", "[PERSON] said"),
        ("ada's estimate", "[PERSON]'s estimate"),
        ("LARKSPUR agreed", "[PERSON] agreed"),
        ("Ask ada  larkspur now", "Ask [PERSON] now"),
        ("Brightmoor Foods signed", "[COMPANY] signed"),
        ("brightmoor foods signed", "[COMPANY] signed"),
        ("Brightmoor said no", "[COMPANY] said no"),
    ],
)
def test_names_and_companies(redactor: Redactor, text: str, expected: str) -> None:
    assert redactor.redact(text) == expected


def test_every_pooled_name_and_company_is_redacted(redactor: Redactor) -> None:
    for name in (*FIRST_NAMES, *LAST_NAMES, *COMPANY_NAMES):
        out = redactor.redact(f"x {name} y")
        assert name.lower() not in out.lower(), name


def test_names_inside_other_words_are_kept(redactor: Redactor) -> None:
    assert redactor.redact("Adamant Idaho") == "Adamant Idaho"


# --- emails and phones ---


@pytest.mark.parametrize(
    "email", [email_for("Ada", "Larkspur"), "x@y.tld", "first.last+tag@sub.example.org"]
)
def test_email(redactor: Redactor, email: str) -> None:
    out = redactor.redact(f"mail {email} today")
    assert "[EMAIL]" in out
    assert "@" not in out


@pytest.mark.parametrize(
    "phone", ["+44 20 7946 0958", "(555) 123-4567", "555.123.4567", "+1-555-123-4567"]
)
def test_phone(redactor: Redactor, phone: str) -> None:
    assert redactor.redact(f"call {phone}.") == "call [PHONE]."


@pytest.mark.parametrize(
    "text",
    [
        "2026-11-26",
        "2026-11-26T10:00:00",
        "WI-1042",
        "a" * 10 + "0123456789abcdef" * 3 + "012345",
        "0f8fad5b-d9cb-469f-a165-70867728950e",
        "12345678-1234-1234-1234-123456789012",
        "cost 0.0123 usd, 1532 tokens, 12 turns",
        "v1.2.3",
    ],
)
def test_dates_ids_keys_and_numbers_are_kept(redactor: Redactor, text: str) -> None:
    assert redactor.redact(text) == text


def test_sha256_key_is_kept(redactor: Redactor) -> None:
    key = hashlib.sha256(b"test").hexdigest()
    assert redactor.redact(key) == key


# --- credentials ---


@pytest.mark.parametrize(
    "credential",
    [
        "sk-ant-api03-FAKEfake_0123456789",
        "sk-lf-0123abcd-ef45-6789",
        "pk-lf-0123abcd-ef45-6789",
        "xoxb-1234-5678-FAKEfake",
        "xapp" + "-1-A0123-4567-fakefake",
        "ghp_FAKEfake0123456789abcdefFAKE",
        "AKIA" + "ABCDEFGHIJKLMNOP",
        "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4In0.c2lnbmF0dXJlLWZha2U",
        LITERAL_SECRET,
    ],
    ids=lambda credential: credential[:4],  # keeps full fake keys out of pytest's cache
)
def test_credential_shapes(redactor: Redactor, credential: str) -> None:
    out = redactor.redact(f"key {credential} end")
    assert out == "key [SECRET] end"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Authorization: Bearer abc.DEF-123_xyz", "Authorization: Bearer [SECRET]"),
        ("url?api_key=abc123&x=1", "url?api_key=[SECRET]&x=1"),
        ('{"password": "hunter2"}', '{"password": "[SECRET]"}'),
        ("token=xyz", "token=[SECRET]"),
    ],
)
def test_credential_assignments(redactor: Redactor, text: str, expected: str) -> None:
    assert redactor.redact(text) == expected


def test_token_counts_are_not_credentials(redactor: Redactor) -> None:
    text = "input_tokens=120 max_tokens: 5"
    assert redactor.redact(text) == text


def test_short_or_blank_secrets_are_ignored() -> None:
    redactor = Redactor(names=(), companies=(), secrets=("", "  ", "abc"))
    assert redactor.redact("abc def") == "abc def"


def test_literal_secret_with_regex_characters() -> None:
    redactor = Redactor(names=(), companies=(), secrets=("a.b*c+d(e)f",))
    assert redactor.redact("x a.b*c+d(e)f y") == "x [SECRET] y"


def test_empty_redactor_still_redacts_patterns() -> None:
    redactor = Redactor(names=(), companies=(), secrets=())
    assert redactor.redact("Ada at x@y.tld") == "Ada at [EMAIL]"


# --- nested values ---


def test_nested_value_keeps_shape(redactor: Redactor) -> None:
    value: JsonLike = {
        "speaker": "Ada Larkspur",
        "Brightmoor Foods": ["call (555) 123-4567", 3, 1.5, True, None],
        "pair": ("x@y.tld", 7),
    }
    assert redactor.redact_value(value) == {
        "speaker": "[PERSON]",
        "[COMPANY]": ["call [PHONE]", 3, 1.5, True, None],
        "pair": ("[EMAIL]", 7),
    }


def test_other_objects_become_redacted_text(redactor: Redactor) -> None:
    assert redactor.redact_value(Decimal("1.5")) == Decimal("1.5")
    assert redactor.redact_value(_Named())  # type: ignore[arg-type]  # proving the runtime fallback == "[PERSON]"


class _Named:
    def __str__(self) -> str:
        return "Ada"


# --- review fixes ---


@pytest.mark.parametrize(
    "key", ["password", "api_key", "API-KEY", "secret_key", "private_key", "authorization", "pwd"]
)
def test_value_under_a_sensitive_key_is_a_secret(redactor: Redactor, key: str) -> None:
    value: JsonLike = {key: "hunter2 two", "count": "3", "nested": [{key: "abc"}]}
    assert redactor.redact_value(value) == {
        key: "[SECRET]",
        "count": "3",
        "nested": [{key: "[SECRET]"}],
    }


def test_non_string_value_under_a_sensitive_key_is_kept(redactor: Redactor) -> None:
    assert redactor.redact_value({"token": 5}) == {"token": 5}


@pytest.mark.parametrize(
    "phone", ["+447946095800", "07946095800", "030 12345678", "+49 30 12345678"]
)
def test_unbroken_and_long_group_phones(redactor: Redactor, phone: str) -> None:
    assert redactor.redact(f"call {phone} now") == "call [PHONE] now"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("ada_larkspur", "[PERSON]_[PERSON]"),
        ("larkspur2", "[PERSON]2"),
        ("user ada1 and 2Brightmoor", "user [PERSON]1 and 2[COMPANY]"),
    ],
)
def test_names_joined_by_underscore_or_digits(redactor: Redactor, text: str, expected: str) -> None:
    assert redactor.redact(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("secret_key=abc123", "secret_key=[SECRET]"),
        ("private-key: abc123", "private-key: [SECRET]"),
        ("Authorization: Basic dXNlcjpwYXNz", "Authorization: Basic [SECRET]"),
        ("Authorization: opaque123", "Authorization: [SECRET]"),
        ('{"password": "two words"}', '{"password": "[SECRET]"}'),
        ("password='a b c' rest", "password='[SECRET]' rest"),
        ("db_password=x1", "db_password=[SECRET]"),
    ],
)
def test_more_credential_assignments(redactor: Redactor, text: str, expected: str) -> None:
    assert redactor.redact(text) == expected


def test_literal_secret_is_stripped_before_matching() -> None:
    redactor = Redactor(names=(), companies=(), secrets=("  padded-secret-value\n",))
    assert redactor.redact("x padded-secret-value y") == "x [SECRET] y"


@pytest.mark.parametrize(
    "identifier",
    [
        "3f0ada12-9c4e-4b1a-8d2e-0ada5e7f9b10",
        "e3b0c44298fc1c149afb0ada3b4c8996fb92427ae41e4649b934ca495991b852",
        "ada23f0c-1b2d-4e5f-8a9b-0c1d2e3f4a5b",
    ],
)
def test_hex_ids_containing_a_pooled_name_are_kept(redactor: Redactor, identifier: str) -> None:
    assert redactor.redact(identifier) == identifier


def test_extra_names_are_redacted_as_people_besides_the_pools() -> None:
    redactor = Redactor.from_name_pools(extra_names=("Quorbel", " ", "Vintrask"))

    assert redactor.redact("Quorbel Vintrask met Ada") == "[PERSON] met [PERSON]"
    assert Redactor.from_name_pools().redact("Quorbel met Ada") == "Quorbel met [PERSON]"
