"""The 3-point arc tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.sketching import AddArc3PointInput, register_sketching_tools


def test_inputs_validate() -> None:
    made = AddArc3PointInput(start_mm=[-20, 0], end_mm=[20, 0], through_mm=[0, 20])
    assert made.through_mm == [0.0, 20.0]
    with pytest.raises(ValueError):
        AddArc3PointInput(start_mm=[0, 0], end_mm=[1, 0], through_mm=[2, 0])


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_sketching_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()
    await mock_adapter.create_sketch("Front")

    made = await tools["add_arc_3_point"](
        {"start_mm": [-20, 0], "end_mm": [20, 0], "through_mm": [0, 20]}
    )

    assert made["message"].startswith("Added arc Arc")
    assert "radius 20.0 mm, centre [0.0, 0.0], 62.831853 mm long" in made["message"]
