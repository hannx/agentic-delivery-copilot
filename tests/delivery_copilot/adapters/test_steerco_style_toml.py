"""Loading a SteerCo Pack style file (TOML) at the boundary."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from delivery_contracts.steerco_style import SteercoStyle
from delivery_copilot.adapters.config_toml import load_steerco_style
from delivery_copilot.domain.errors import SteercoStyleError

STYLES = Path(__file__).resolve().parents[3] / "config" / "steerco-styles"


def test_the_committed_default_file_equals_the_built_in_default() -> None:
    assert load_steerco_style(STYLES / "default.toml") == SteercoStyle()


def test_the_committed_default_file_lists_every_setting() -> None:
    raw = tomllib.loads((STYLES / "default.toml").read_text(encoding="utf-8"))
    style = SteercoStyle()
    sections = {"fonts": style.fonts, "colours": style.colours, "rag": style.rag}
    expected = set(SteercoStyle.model_fields) - set(sections)
    assert {key for key in raw if key not in sections} == expected
    for name, model in sections.items():
        assert set(raw[name]) == set(type(model).model_fields), name


def test_a_utf8_file_with_a_byte_order_mark_loads(tmp_path: Path) -> None:
    path = tmp_path / "style.toml"
    path.write_text('brand = "Harbor"\n', encoding="utf-8-sig")
    assert load_steerco_style(path).brand == "Harbor"


@pytest.mark.parametrize("name", ["quillmere-plum.toml", "example-client.toml"])
def test_the_committed_style_files_load(name: str) -> None:
    assert load_steerco_style(STYLES / name) != SteercoStyle()


def test_the_plum_file_keeps_the_look_approved_on_2_december() -> None:
    style = load_steerco_style(STYLES / "quillmere-plum.toml")
    assert (style.fonts.title, style.fonts.body) == ("Arial", "Arial")
    assert (style.colours.title, style.colours.primary, style.colours.tint) == (
        "1B1F24",
        "5B3F8C",
        "EFE8F7",
    )


def test_a_partial_file_keeps_the_defaults(tmp_path: Path) -> None:
    path = tmp_path / "style.toml"
    path.write_text('brand = "Harbor & Finch"\n[colours]\nprimary = "#123b3a"\n', encoding="utf-8")
    style = load_steerco_style(path)
    assert (style.brand, style.colours.primary) == ("Harbor & Finch", "123B3A")
    assert style.fonts == SteercoStyle().fonts


def test_a_missing_file_is_named(tmp_path: Path) -> None:
    with pytest.raises(SteercoStyleError, match=r"nowhere\.toml"):
        load_steerco_style(tmp_path / "nowhere.toml")


def test_a_file_that_is_not_toml_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "style.toml"
    path.write_text("[fonts\ntitle = ", encoding="utf-8")
    with pytest.raises(SteercoStyleError, match="not valid TOML"):
        load_steerco_style(path)


def test_a_file_that_is_not_utf8_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "style.toml"
    path.write_text('brand = "Harbor"\n', encoding="utf-16")
    with pytest.raises(SteercoStyleError, match="UTF-8"):
        load_steerco_style(path)


def test_invalid_values_are_named_with_the_reason(tmp_path: Path) -> None:
    path = tmp_path / "style.toml"
    path.write_text('[colours]\ntext = "CCCCCC"\n', encoding="utf-8")
    with pytest.raises(SteercoStyleError, match=r"colours\.text .*contrast"):
        load_steerco_style(path)
