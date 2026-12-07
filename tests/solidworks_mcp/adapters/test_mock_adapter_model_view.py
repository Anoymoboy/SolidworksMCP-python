"""Mock-adapter parity for the on-screen view."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_set_and_get() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    start = await adapter.get_view()
    right = await adapter.set_view("right", True, "wireframe")
    unfitted = await adapter.set_view("top", False)
    read = await adapter.get_view()
    bad = await adapter.set_view(display_mode="glossy")
    await adapter.create_drawing()
    drawing = await adapter.get_view()
    drawing_set = await adapter.set_view("top")

    assert start.data["orientation"] == "isometric" and start.data["scale"] == 1.0
    assert right.data["toward_viewer"] == [1.0, 0.0, 0.0]
    assert right.data["display_mode"] == "wireframe" and right.data["scale"] == 4.5
    assert unfitted.data["scale"] == 1.0
    assert read.data["orientation"] == "top"
    assert "display_mode must be one of" in (bad.error or "")
    assert "get_view needs an active assembly or part document" in (drawing.error or "")
    assert "set_view needs an active assembly or part document" in (
        drawing_set.error or ""
    )
