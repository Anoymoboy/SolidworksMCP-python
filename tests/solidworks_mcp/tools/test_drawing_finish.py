"""The surface finish tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import AddSurfaceFinishInput, register_drawing_tools


def test_inputs_validate() -> None:
    made = AddSurfaceFinishInput(
        view=" Drawing View1 ",
        edge_point_mm=[30, 40, 10],
        roughness=3.2,
        machining="ANY",
    )
    assert (made.view, made.machining) == ("Drawing View1", "any")
    for kwargs in (
        {"view": "V", "edge_point_mm": [1], "roughness": 3.2},
        {"view": "V", "edge_point_mm": [1, 2, 3], "roughness": 0},
        {"view": "V", "edge_point_mm": [1, 2, 3], "roughness": 3.2, "machining": "x"},
    ):
        with pytest.raises(ValueError):
            AddSurfaceFinishInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_drawing_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_drawing()
    await mock_adapter.create_drawing_view(
        {
            "model_path": "plate.SLDPRT",
            "orientation": "front",
            "position_x": 150,
            "position_y": 150,
        }
    )

    made = await tools["add_surface_finish"](
        {
            "view": "Drawing View1",
            "edge_point_mm": [30, 40, 10],
            "roughness": 3.2,
            "method": "Milled",
        }
    )
    plain = await tools["add_surface_finish"](
        {"view": "Drawing View1", "edge_point_mm": [0, 20, 10], "roughness": 6.3}
    )
    off = await tools["add_surface_finish"](
        {"view": "Drawing View1", "edge_point_mm": [30, 20, 10], "roughness": 3.2}
    )

    assert (
        made["message"]
        == "Added surface finish Ra 3.2 (machining required, Milled) on Drawing View1"
    )
    assert (
        plain["message"]
        == "Added surface finish Ra 6.3 (machining required) on Drawing View1"
    )
    assert off["status"] == "error" and off["error_type"] == "invalid_input"
