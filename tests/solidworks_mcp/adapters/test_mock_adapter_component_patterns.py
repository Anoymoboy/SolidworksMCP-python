"""Mock-adapter parity for component patterns and mirrors."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_patterns() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    on_part = await adapter.mirror_components(["component-1"], "Right Plane")
    await adapter.create_assembly()
    await adapter.insert_component("block.sldprt")

    linear = await adapter.pattern_components_linear(
        ["component-1"], [0, 15, 10], 3, 60
    )
    circular = await adapter.pattern_components_circular(
        ["component-1"], [20, 15, 0], 2
    )
    mirrored = await adapter.mirror_components(["component-1"], "Right Plane")
    unknown = await adapter.mirror_components(["nope"], "Right Plane")
    bad = (
        await adapter.pattern_components_linear([], [0, 0, 0], 3, 60),
        await adapter.pattern_components_circular(["a"], [0, 0, 0], 3, 0),
        await adapter.mirror_components(["a"], " "),
    )

    assert on_part.error
    assert len(linear.data["added"]) == 2 and linear.data["spacing_mm"] == 60.0
    assert len(circular.data["added"]) == 1 and circular.data["angle_deg"] == 360.0
    assert (
        mirrored.data["plane"] == "Right Plane"
        and len(mirrored.data["components"]) == 5
    )
    assert "No component named 'nope'" in (unknown.error or "")
    assert all(r.error for r in bad)
