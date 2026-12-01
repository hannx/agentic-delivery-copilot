"""CI: no prompt or Skill file holds a storyline-specific string of an answer key (FR-70).

Prompts and Skills are scanned for every answer key under ``evals/answer_keys/`` (the
development key now; the held-out key once it is committed at prompt freeze).
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path

import pytest

import delivery_copilot.agents
from delivery_contracts.answer_key import AnswerKey
from evals.leakage import (
    ANSWER_KEYS_DIR,
    Leak,
    PromptLeakError,
    check_no_leaks,
    find_leaks,
    forbidden_strings,
    load_answer_keys,
)

AGENTS_DIR = Path(delivery_copilot.agents.__file__).resolve().parent


@pytest.fixture(scope="module")
def development_key() -> AnswerKey:
    return AnswerKey.model_validate(
        json.loads((ANSWER_KEYS_DIR / "42" / "answer_key.json").read_text(encoding="utf-8"))
    )


def test_every_committed_answer_key_is_loaded() -> None:
    keys = load_answer_keys(ANSWER_KEYS_DIR)
    assert [key.program_id for key in keys] == ["PRG-ERP"]


def test_forbidden_strings_are_names_ids_and_figures(development_key: AnswerKey) -> None:
    forbidden = forbidden_strings(development_key)

    assert "Tax API misattribution trap" in forbidden  # a storyline name
    assert "INT-819" in forbidden  # a Work Item ID
    assert "DEP-01" in forbidden  # a Dependency ID
    assert "TR-05-1-U08" in forbidden  # an utterance ID
    assert "SKU-11526" in forbidden  # a Pareto SKU
    figures = {str(week.finance.planned_margin) for week in development_key.weeks if week.finance}
    assert figures <= forbidden
    # Short numbers would match any text; they are not storyline-specific.
    assert not {"0", "1", "5", "20", "0.00"} & forbidden


def test_the_prompt_and_skill_files_hold_no_answer_key_string() -> None:
    # Fails naming each file and string (check_no_leaks builds the message).
    check_no_leaks(AGENTS_DIR, ANSWER_KEYS_DIR)


def test_a_planted_string_fails_naming_the_file_and_the_string(tmp_path: Path) -> None:
    skill = tmp_path / "skills" / "demo" / "SKILL.md"
    skill.parent.mkdir(parents=True)
    skill.write_text("Watch Dependency DEP-01 closely.\n", encoding="utf-8")
    (tmp_path / "prompt.md").write_text("Nothing specific here.\n", encoding="utf-8")

    with pytest.raises(PromptLeakError) as caught:
        check_no_leaks(tmp_path, ANSWER_KEYS_DIR)

    message = str(caught.value)
    assert "skills/demo/SKILL.md" in message
    assert "'DEP-01'" in message
    assert "prompt.md" not in message


def test_figures_match_only_as_whole_numbers(tmp_path: Path) -> None:
    page = tmp_path / "prompt.md"
    page.write_text("Margin was 123456.78 and 98765.4321 is a ratio; 112345.789 is not.\n")
    forbidden = {"123456.78", "12345.78", "98765.43"}

    leaks = find_leaks((page,), forbidden, root=tmp_path)

    assert leaks == (Leak(path="prompt.md", string="123456.78"),)


def test_money_figures_also_match_with_thousands_separators(tmp_path: Path) -> None:
    key = AnswerKey.model_validate(
        json.loads((ANSWER_KEYS_DIR / "42" / "answer_key.json").read_text(encoding="utf-8"))
    )
    margin = next(week.finance.planned_margin for week in key.weeks if week.finance)
    page = tmp_path / "prompt.md"
    page.write_text(f"The plan is {margin:,} this year.\n", encoding="utf-8")

    leaks = find_leaks((page,), forbidden_strings(key), root=tmp_path)

    assert Leak(path="prompt.md", string=f"{margin:,}") in leaks
    assert margin > Decimal(1000)


def test_no_answer_key_fails_the_check(tmp_path: Path) -> None:
    with pytest.raises(PromptLeakError, match="no answer key found"):
        check_no_leaks(tmp_path, tmp_path / "answer_keys")


def test_names_match_ignoring_case(tmp_path: Path) -> None:
    page = tmp_path / "prompt.md"
    page.write_text("Remember the TAX API MISATTRIBUTION TRAP.\n", encoding="utf-8")

    leaks = find_leaks((page,), {"Tax API misattribution trap"}, root=tmp_path)

    assert leaks == (Leak(path="prompt.md", string="Tax API misattribution trap"),)


def test_a_figure_without_trailing_zeros_also_matches_with_separators(tmp_path: Path) -> None:
    key = AnswerKey.model_validate(
        json.loads((ANSWER_KEYS_DIR / "42" / "answer_key.json").read_text(encoding="utf-8"))
    )
    forbidden = forbidden_strings(key)
    # A money figure such as 1234.50 is also written 1,234.5.
    written = next(
        f"{value.normalize():,f}"
        for week in key.weeks
        if week.finance
        for value in (
            week.finance.planned_margin,
            week.finance.contingency_used,
            week.finance.contingency_remaining,
            *(evm.actual_cost for evm in week.finance.evm),
        )
        if value > Decimal(1000) and str(value).endswith("0") and "." in f"{value.normalize():f}"
    )
    page = tmp_path / "prompt.md"
    page.write_text(f"About {written} in total.\n", encoding="utf-8")

    assert written in forbidden
    assert Leak(path="prompt.md", string=written) in find_leaks((page,), forbidden, root=tmp_path)


def test_the_scope_analyst_prompt_is_scanned(tmp_path: Path) -> None:
    prompt = AGENTS_DIR / "prompts" / "scope_analyst.md"
    assert prompt.is_file()
    planted = tmp_path / "prompts" / "scope_analyst.md"
    planted.parent.mkdir()
    planted.write_text(prompt.read_text(encoding="utf-8") + "\nWatch FIN-481.\n", "utf-8")

    with pytest.raises(PromptLeakError) as caught:
        check_no_leaks(tmp_path, ANSWER_KEYS_DIR)

    assert "prompts/scope_analyst.md" in str(caught.value)
    assert "'FIN-481'" in str(caught.value)
