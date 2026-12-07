"""The break, crop and centerline tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import (
    CreateBreakViewInput,
    CropViewInput,
    register_drawing_tools,
)


def test_inputs_validate() -> None:
    made = CreateBreakViewInput(
        view="V", from_mm=[0, 0, 0], to_mm=[1, 0, 0], direction="Horizontal"
    )
    assert made.direction == "horizontal" and made.style == "zigzag"
    for model, kwargs in (
        (
            CreateBreakViewInput,
            {"view": "V", "from_mm": [0, 0, 0], "to_mm": [1, 0, 0], "style": "wavy"},
        ),
        (CropViewInput, {"view": "V", "center_mm": [0, 0, 0], "radius_mm": 0}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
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
    side = (await mock_adapter.create_projected_view("Drawing View1", "right")).data[
        "name"
    ]

    broke = await tools["create_break_view"](
        {"view": "Drawing View1", "from_mm": [10, 20, 10], "to_mm": [50, 20, 10]}
    )
    cropped = await tools["crop_view"](
        {"view": side, "center_mm": [30, 20, 5], "radius_mm": 5}
    )
    lines = await tools["add_centerlines"]({"view": side})

    assert broke["message"] == (
        "Broke Drawing View1: 40.0 mm of model out, 30.0 mm shorter on the sheet"
    )
    assert cropped["message"].startswith(f"Cropped {side} to a 5.0 mm circle")
    assert lines["message"] == f"Added 1 centerline(s) to {side}"
