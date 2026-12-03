"""Tests for loading a SteerCo Pack style file (Story 5.2 owner change)."""

from __future__ import annotations

from pathlib import Path

import pytest

from delivery_contracts.pack_style import PackStyle
from delivery_copilot.adapters.config_toml import load_pack_style
from delivery_copilot.domain.errors import PackStyleError

STYLES = Path(__file__).resolve().parents[3] / "config" / "pack-styles"


def test_the_committed_default_style_is_the_approved_standard() -> None:
    assert load_pack_style(STYLES / "default.toml") == PackStyle()


def test_the_committed_example_client_style_loads() -> None:
    style = load_pack_style(STYLES / "example-client.toml")
    assert style != PackStyle()
    assert style.brand == "Harbor & Finch Consulting"


def test_a_partial_file_keeps_the_defaults_for_what_it_leaves_out(tmp_path: Path) -> None:
    path = tmp_path / "style.toml"
    path.write_text(
        '[fonts]\ntitle = "Cambria"\n\n[colours]\naccent = "#00777A"\n', encoding="utf-8"
    )
    style = load_pack_style(path)
    assert (style.fonts.title, style.fonts.body) == ("Cambria", "Arial")
    assert style.colours.accent == "00777A"
    assert style.colours.primary == PackStyle().colours.primary


def test_a_missing_file_is_named(tmp_path: Path) -> None:
    with pytest.raises(PackStyleError, match=r"nowhere\.toml"):
        load_pack_style(tmp_path / "nowhere.toml")


def test_a_file_that_is_not_toml_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "style.toml"
    path.write_text("[fonts\ntitle = ", encoding="utf-8")
    with pytest.raises(PackStyleError, match="not valid TOML"):
        load_pack_style(path)


def test_invalid_values_are_named_with_the_reason(tmp_path: Path) -> None:
    path = tmp_path / "style.toml"
    path.write_text('[colours]\ntext = "CCCCCC"\n', encoding="utf-8")
    with pytest.raises(PackStyleError, match=r"colours.*text.*contrast"):
        load_pack_style(path)


def test_a_file_that_is_not_utf8_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "style.toml"
    path.write_text('brand = "Harbor"\n', encoding="utf-16")
    with pytest.raises(PackStyleError, match="UTF-8"):
        load_pack_style(path)
