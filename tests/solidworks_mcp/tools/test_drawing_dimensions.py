"""The drawing dimension and hole callout tools on the mock adapter (add-drawing-details)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import (
    AddDimensionInput,
    AddHoleCalloutInput,
    AutoDimensionViewInput,
    register_drawing_tools,
)
from solidworks_mcp.tools.drawing_analysis import register_drawing_analysis_tools


def test_inputs_validate() -> None:
    dim = AddDimensionInput(view=" V ", kind="Diameter", points_mm=[[1, 2, 3]])
    assert (dim.view, dim.kind, dim.offset_mm) == ("V", "diameter", 10.0)
    assert AutoDimensionViewInput(view="V", scheme="ORDINATE").scheme == "ordinate"
    assert AddHoleCalloutInput(view="V", point_mm=[1, 2, 3]).point_mm == [1.0, 2.0, 3.0]
    for model, kwargs in (
        (AddDimensionInput, {"view": "V", "kind": "x", "points_mm": [[0, 0, 0]]}),
        (
            AddDimensionInput,
            {"view": "V", "kind": "horizontal", "points_mm": [[0, 0, 0]]},
        ),
        (
            AddDimensionInput,
            {"view": "V", "kind": "radius", "points_mm": [[0, 0, 0]], "offset_mm": 0},
        ),
        (AutoDimensionViewInput, {"view": "V", "scheme": "spiral"}),
        (AddHoleCalloutInput, {"view": "", "point_mm": [0, 0, 0]}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_drawing_tools(mcp_server, mock_adapter, mock_config)
    await register_drawing_analysis_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_drawing()
    await mock_adapter.create_drawing_view(
        {"model_path": "plate.SLDPRT", "orientation": "front"}
    )

    width = await tools["add_dimension"](
        {
            "view": "Drawing View1",
            "kind": "horizontal",
            "points_mm": [[0, 20, 10], [60, 20, 10]],
        }
    )
    auto = await tools["auto_dimension_view"]({"view": "Drawing View1"})
    callout = await tools["add_hole_callout"](
        {"view": "Drawing View1", "point_mm": [35, 20, 10]}
    )
    listed = await tools["analyze_drawing_dimensions"]()
    off = await tools["add_dimension"](
        {"view": "Drawing View1", "kind": "diameter", "points_mm": [[-9, 20, 10]]}
    )
    not_hole = await tools["add_hole_callout"](
        {"view": "Drawing View1", "point_mm": [0, 20, 10]}
    )

    arc = await tools["add_dimension"](
        {
            "view": "Drawing View1",
            "kind": "horizontal",
            "points_mm": [[0, 20, 10], [30, 25, 10]],
            "arc_condition": "max",
        }
    )
    assert arc["data"]["value"] == 35
    assert width["message"] == "Added linear dimension 60 (60.0 mm) in Drawing View1"
    assert auto["message"] == "Added 2 dimensions to Drawing View1: 60, 40"
    assert callout["message"] == "Added hole callout ⌀10 THRU in Drawing View1"
    assert listed["message"] == "4 dimensions (Drawing View1 4)"
    assert off["error_type"] == "invalid_input" and "list_edges" in off["hint"]
    assert not_hole["error_type"] == "operation_failed"


@pytest.mark.asyncio
async def test_hole_callout_needs_the_capability(mcp_server, mock_config) -> None:  # noqa: ANN001
    await register_drawing_tools(mcp_server, object(), mock_config)
    await register_drawing_analysis_tools(mcp_server, object(), mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}

    callout = await tools["add_hole_callout"]({"view": "V", "point_mm": [0, 0, 0]})
    listed = await tools["analyze_drawing_dimensions"]({})

    assert "does not support add_hole_callout" in callout["message"]
    assert "does not support analyze_drawing_dimensions" in listed["message"]
