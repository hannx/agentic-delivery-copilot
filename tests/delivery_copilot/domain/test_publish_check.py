"""The publish check finds credentials and personal data in text, never printing them (Story 7.5).

Every planted secret is built at run time, so no secret-shaped literal sits in the repository.
"""

from __future__ import annotations

import pytest

from delivery_contracts.name_pools import email_for
from delivery_copilot.domain.publish_check import (
    MAX_EXCERPT,
    FindingKind,
    PublishFinding,
    scan_text,
)
from delivery_copilot.domain.redaction import Redactor

ANTHROPIC_KEY = "sk-" + "ant-" + "api03-" + "Zq7" * 8
LANGFUSE_KEY = "pk-" + "lf-" + "0a1b2c3d" * 3
HOME = "/" + "Users" + "/someone"
LOCAL_NAME = "Quorbel"
"""A name from the owner's local names file, never committed."""


@pytest.fixture
def redactor() -> Redactor:
    return Redactor.from_name_pools(extra_names=(LOCAL_NAME,))


def test_clean_text_has_no_findings(redactor: Redactor) -> None:
    text = "The gate sent raid_entries[0].description back.\nAttempt 2 passed on 2026-12-07.\n"
    assert scan_text(text, redactor) == ()


def test_text_already_redacted_has_no_findings(redactor: Redactor) -> None:
    text = '{"input": "[PERSON] asked [COMPANY] at [EMAIL] with [SECRET]"}'
    assert scan_text(text, redactor) == ()


@pytest.mark.parametrize(
    ("line", "kind", "hidden"),
    [
        (f"key {ANTHROPIC_KEY} here", FindingKind.CREDENTIAL, ANTHROPIC_KEY),
        (f'"public": "{LANGFUSE_KEY}"', FindingKind.CREDENTIAL, LANGFUSE_KEY),
        (f"write to {email_for('Ada', 'Larkspur')}", FindingKind.EMAIL, "@"),
        ("call +44 20 7946 0958 today", FindingKind.PHONE, "7946"),
        ("Brightmoor Foods signed", FindingKind.COMPANY, "Brightmoor"),
        ("Ada Larkspur said so", FindingKind.PERSON, "Larkspur"),
        (f"{LOCAL_NAME} said so", FindingKind.PERSON, LOCAL_NAME),
        (f"see {HOME}/repo/out", FindingKind.HOME_PATH, "someone"),
        ("C:\\Users\\someone\\repo", FindingKind.HOME_PATH, "someone"),
        ("-----BEGIN RSA " + "PRIVATE KEY-----", FindingKind.PRIVATE_KEY, "\n"),
    ],
)
def test_each_leak_is_named_by_line_and_kind_without_its_value(
    redactor: Redactor, line: str, kind: FindingKind, hidden: str
) -> None:
    text = f"first line is clean\n{line}\nlast line"

    [finding] = scan_text(text, redactor)

    assert (finding.line, finding.kind) == (2, kind)
    assert hidden not in finding.excerpt


def test_the_excerpt_is_the_redacted_line(redactor: Redactor) -> None:
    [finding] = scan_text(f"  token {ANTHROPIC_KEY} in {LOCAL_NAME.lower()}'s file", redactor)[:1]

    assert finding == PublishFinding(
        line=1, kind=FindingKind.CREDENTIAL, excerpt="token [SECRET] in [PERSON]'s file"
    )


def test_one_line_with_two_kinds_gives_two_findings(redactor: Redactor) -> None:
    findings = scan_text(f"Ada used {ANTHROPIC_KEY} in {HOME}", redactor)

    assert [(f.line, f.kind) for f in findings] == [
        (1, FindingKind.CREDENTIAL),
        (1, FindingKind.PERSON),
        (1, FindingKind.HOME_PATH),
    ]
    assert findings[0].excerpt == "[PERSON] used [SECRET] in /Users/[HOME]"


def test_a_long_excerpt_is_cut(redactor: Redactor) -> None:
    [finding] = scan_text("x" * 300 + " Ada", redactor)

    assert len(finding.excerpt) == MAX_EXCERPT
    assert finding.excerpt.endswith("…")


def test_a_path_that_only_contains_home_in_a_url_is_not_a_home_folder(redactor: Redactor) -> None:
    assert scan_text("https://example.org/home/page", redactor) == ()


def test_a_private_key_on_one_line_shows_no_key_body(redactor: Redactor) -> None:
    body = "MIIEow" + "IBAAKCAQEA" * 4
    marker = "-----BEGIN " + "PRIVATE KEY-----"
    end = "-----END " + "PRIVATE KEY-----"
    line = f'{{"key": "{marker}\\n{body}\\n{end}"}}'

    [finding] = scan_text(line, redactor)

    assert finding.kind is FindingKind.PRIVATE_KEY
    assert body not in finding.excerpt
    assert finding.excerpt == '{"key": "[PRIVATE KEY]'
