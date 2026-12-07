"""Mock-adapter parity for weld symbols, datum targets and layers."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter
from tests.solidworks_mcp.adapters.test_mock_adapter_drawing_views import _drawing


@pytest.mark.asyncio
async def test_welds_targets_and_layers() -> None:
    adapter = await _drawing()

    weld = await adapter.add_weld_symbol(
        "Drawing View1", [30, 40, 10], "fillet", 5, 50, "both", True, True
    )
    arrow = await adapter.add_weld_symbol("Drawing View1", [60, 20, 10], "square")
    bad = await adapter.add_weld_symbol("Drawing View1", [30, 40, 10], "weird")
    outside = await adapter.add_weld_symbol("Drawing View1", [900, 0, 0], "fillet")
    target = await adapter.add_datum_target("Drawing View1", [30, 0, 10], "a1")
    bad_target = await adapter.add_datum_target("Drawing View1", [30, 0, 10], "1")
    missing = await adapter.add_datum_target("Nope", [30, 0, 10], "A1")
    layer = await adapter.add_drawing_layer("Welds", "notes", [255, 0, 0], False, True)
    second = await adapter.add_drawing_layer("Notes", current=True)
    dup = await adapter.add_drawing_layer("Welds")
    bad_layer = await adapter.add_drawing_layer("a|b")
    listed = await adapter.list_drawing_layers()

    assert list(weld.data["sides"]) == ["other", "arrow"]
    assert arrow.data["weld_symbols"] == 2 and arrow.data["field_weld"] is False
    assert "symbol" in (bad.error or "") and outside.error
    assert target.data == {"view": "Drawing View1", "label": "A1", "datum_targets": 1}
    assert "datum letter" in (bad_target.error or "") and missing.error
    assert layer.data["color"] == [255, 0, 0] and not layer.data["visible"]
    assert second.data["current"]
    assert "already has a layer" in (dup.error or "") and bad_layer.error
    assert [x["current"] for x in listed.data["layers"]] == [False, True]


@pytest.mark.asyncio
async def test_layers_need_a_drawing() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    assert (await adapter.add_drawing_layer("L")).error
    assert (await adapter.list_drawing_layers()).error
