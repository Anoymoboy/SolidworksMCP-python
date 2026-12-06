"""Mock-adapter parity for surface finish symbols."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _drawing() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_drawing()
    await adapter.create_drawing_view(
        {
            "model_path": "plate.SLDPRT",
            "orientation": "front",
            "position_x": 150,
            "position_y": 150,
        }
    )
    return adapter


@pytest.mark.asyncio
async def test_symbols() -> None:
    adapter = await _drawing()

    first = await adapter.add_surface_finish(
        "drawing view1", [30, 40, 10], 1.6, method="Ground"
    )
    second = await adapter.add_surface_finish("Drawing View1", [60, 10, 10], 3.2)
    off = await adapter.add_surface_finish("Drawing View1", [30, 20, 10], 3.2)
    bad = await adapter.add_surface_finish("Drawing View1", [30, 40, 10], -1)
    unknown = await adapter.add_surface_finish("Nope", [30, 40, 10], 3.2)

    assert first.data["roughness"] == "1.6" and first.data["method"] == "Ground"
    assert first.data["attached"] is True and first.data["view"] == "Drawing View1"
    assert second.data["surface_finish_count"] == 2
    assert "is on no edge" in (off.error or "")
    assert "roughness must be a positive" in (bad.error or "")
    assert "No view named 'Nope'" in (unknown.error or "")
