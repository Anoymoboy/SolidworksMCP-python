"""Tests for solidworks_mcp.ui.schemas."""

from __future__ import annotations

import pytest

from solidworks_mcp.ui.schemas import require_safe_identifier


@pytest.mark.parametrize(
    "value", ["prefab-dashboard", "solidworks-design-knowledge", "A_1", "x" * 64]
)
def test_safe_identifiers_pass_unchanged(value: str) -> None:
    assert require_safe_identifier(value) == value


@pytest.mark.parametrize(
    "value",
    [
        "",
        " ",
        ".",
        "..",
        "../x",
        "a/b",
        "a\\b",
        "C:x",
        "C:/x",
        "/x",
        "a.json",
        "a b",
        "a\n",
        "caf\u00e9",
        "x" * 65,
    ],
)
def test_anything_that_could_name_another_folder_is_refused(value: str) -> None:
    with pytest.raises(ValueError, match="letters, digits, dashes or underscores"):
        require_safe_identifier(value)
