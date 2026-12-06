"""The view layout tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import (
    AlignDrawingViewInput,
    MoveDrawingViewInput,
    SetViewScaleInput,
    register_drawing_tools,
)


def test_inputs_validate() -> None:
    assert MoveDrawingViewInput(view=" V ", position_mm=[1, 2]).position_mm == [1, 2]
    assert AlignDrawingViewInput(view="V", direction="NONE").to_view is None
    assert SetViewScaleInput(view="V", scale="sheet").scale == "sheet"
    for model, kwargs in (
        (MoveDrawingViewInput, {"view": "V", "position_mm": [1]}),
        (MoveDrawingViewInput, {"view": "V", "position_mm": None}),
        (AlignDrawingViewInput, {"view": "V"}),
        (AlignDrawingViewInput, {"view": "V", "to_view": "W", "direction": "up"}),
        (SetViewScaleInput, {"view": "V", "scale": "big"}),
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
            "position_x": 120,
            "position_y": 150,
        }
    )
    await mock_adapter.create_projected_view("Drawing View1", "below")

    moved = await tools["move_drawing_view"](
        {"view": "Drawing View2", "position_mm": [250, 60]}
    )
    aligned = await tools["align_drawing_view"](
        {"view": "Drawing View2", "to_view": "Drawing View1"}
    )
    freed = await tools["align_drawing_view"](
        {"view": "Drawing View2", "direction": "none"}
    )
    scaled = await tools["set_view_scale"]({"view": "Drawing View2", "scale": 2})
    bad = await tools["move_drawing_view"](
        {"view": "Drawing View2", "position_mm": [1]}
    )

    assert (
        moved["message"]
        == "Moved Drawing View2: centre [250.0, 60.0] mm, scale 1:1, free"
    )
    assert aligned["message"].startswith(
        "Aligned (horizontal with Drawing View1) Drawing View2: centre [250.0, 150.0]"
    )
    assert freed["message"].startswith("Freed Drawing View2")
    assert scaled["data"]["scale"] == "2:1"
    assert bad["status"] == "error" and bad["error_type"] == "invalid_input"


@pytest.mark.asyncio
async def test_a_held_view_is_named(mcp_server, mock_config) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    class _Held:
        async def move_drawing_view(self, *args: Any) -> AdapterResult[Any]:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={
                    "name": "Drawing View2",
                    "position_mm": [230.0, 150.0],
                    "scale": "1:1",
                    "alignment": "aligned",
                    "held_by_alignment": ["y"],
                },
            )

    await register_drawing_tools(mcp_server, _Held(), mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}

    held = await tools["move_drawing_view"](
        {"view": "Drawing View2", "position_mm": [230, 100]}
    )

    assert held["message"].endswith(
        "kept in line with its parent on y (break_alignment to free it)"
    )
