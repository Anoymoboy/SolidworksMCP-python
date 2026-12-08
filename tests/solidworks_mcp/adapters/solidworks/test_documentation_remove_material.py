"""Removing a part's material (``SolidWorksDocumentationMixin.remove_material``).

The fakes follow the 2026-12-06 probe (com-api-pitfalls #101): an empty name
to ``SetMaterialPropertyName2`` takes the material off.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from tests.solidworks_mcp.adapters.solidworks.test_documentation import _Harness


def _part(
    material: str, sticks: bool = False, raises: bool = False
) -> tuple[SimpleNamespace, list[Any]]:
    state = {"material": material}
    calls: list[Any] = []

    def set_material(config: str, library: str, name: str) -> None:
        calls.append((config, library, name))
        if not sticks:
            state["material"] = name
        if raises:
            raise RuntimeError("The server threw an exception.")

    return (
        SimpleNamespace(
            GetType=lambda: 1,
            GetMaterialPropertyName2=lambda _config, _db: state["material"],
            SetMaterialPropertyName2=set_material,
            EditRebuild3=lambda: True,
        ),
        calls,
    )


@pytest.mark.asyncio
async def test_removes_and_reads_back() -> None:
    part, calls = _part("Plain Carbon Steel")

    removed = await _Harness(part).remove_material()
    again = await _Harness(part).remove_material("Default")

    assert removed.data == {
        "removed": "Plain Carbon Steel",
        "material": None,
        "configuration": None,
    }
    assert again.data["removed"] is None and again.data["configuration"] == "Default"
    assert calls == [("", "", ""), ("Default", "", "")]


@pytest.mark.asyncio
async def test_an_exception_that_still_removed_it_is_a_success() -> None:
    part, _calls = _part("AISI 1020", raises=True)

    result = await _Harness(part).remove_material()

    assert result.is_success and result.data["removed"] == "AISI 1020"


@pytest.mark.asyncio
async def test_a_material_that_stays_is_an_error() -> None:
    part, _calls = _part("AISI 1020", sticks=True)

    result = await _Harness(part).remove_material()

    assert result.error.endswith(
        "SOLIDWORKS did not remove the material: the part still reports AISI 1020."
    )


@pytest.mark.asyncio
async def test_guard() -> None:
    result = await _Harness().remove_material()

    assert result.error == "No active model"
