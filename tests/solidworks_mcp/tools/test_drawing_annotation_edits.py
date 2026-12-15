"""The drawing annotation edit tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import (
    DeleteDrawingAnnotationInput,
    EditDrawingAnnotationInput,
    SetDrawingViewExplodedInput,
    register_drawing_tools,
)


def test_inputs_validate() -> None:
    edit = EditDrawingAnnotationInput(name="RD1", suffix=" TYP")
    assert edit.dimension_text() == {
        "prefix": None,
        "suffix": " TYP",
        "callout_above": None,
        "callout_below": None,
    }
    assert SetDrawingViewExplodedInput(view="Drawing View1").exploded is True
    for model, kwargs in (
        (EditDrawingAnnotationInput, {"name": "RD1"}),
        (EditDrawingAnnotationInput, {"name": "N", "position_mm": [1]}),
        (EditDrawingAnnotationInput, {"name": "N", "x_mm": 10}),
        (
            EditDrawingAnnotationInput,
            {"name": "N", "position_mm": [1, 2], "x_mm": 1, "y_mm": 2},
        ),
        (DeleteDrawingAnnotationInput, {"name": " "}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_drawing_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_drawing()
    placed = await mock_adapter.create_drawing_view(
        {"model_path": "plate.SLDPRT", "orientation": "front"}
    )
    view = placed.data["name"]
    await mock_adapter.add_note({"text": "OLD", "position_x": 10, "position_y": 10})
    await mock_adapter.add_dimension(view, "horizontal", [[0, 20, 10], [60, 20, 10]])

    note = await tools["edit_drawing_annotation"](
        {"name": "DetailItem1", "text": "NEW", "position_mm": [30, 40]}
    )
    dim = await tools["edit_drawing_annotation"](
        {"name": "RD1", "suffix": " TYP", "prefix": "2X "}
    )
    moved = await tools["edit_drawing_annotation"](
        {"name": "RD1", "x_mm": 50, "y_mm": 60, "suffix": ""}
    )
    again = await tools["edit_drawing_annotation"](
        {"name": "RD1", "x_mm": 0, "y_mm": 30}
    )
    assert again["data"]["old_position_mm"] == [50, 60]
    assert again["data"]["new_position_mm"] == [0, 30]
    wrong = await tools["edit_drawing_annotation"]({"name": "RD1", "text": "60"})
    gone = await tools["delete_drawing_annotation"]({"name": "DetailItem1"})
    missing = await tools["delete_drawing_annotation"]({"name": "DetailItem1"})
    out = await tools["set_drawing_view_exploded"]({"view": view})
    back = await tools["set_drawing_view_exploded"]({"view": view, "exploded": False})

    assert note["message"] == "DetailItem1 in Sheet1: text 'NEW', at [30.0, 40.0] mm"
    assert (
        dim["message"]
        == f"RD1 in {view}: prefix '2X ', suffix ' TYP', at [100.0, 180.0] mm"
    )
    assert moved["data"]["old_position_mm"] == [100, 180]
    assert moved["message"] == f"RD1 in {view}: prefix '2X ', at [50.0, 60.0] mm"
    assert wrong["status"] == "error" and wrong["error_type"] == "invalid_input"
    assert (
        gone["message"] == "Deleted note DetailItem1 from Sheet1; 1 annotation(s) left"
    )
    assert missing["status"] == "error" and missing["error_type"] == "not_found"
    assert out["message"] == f"View {view} exploded; outline None mm"
    assert back["data"]["exploded"] is False
