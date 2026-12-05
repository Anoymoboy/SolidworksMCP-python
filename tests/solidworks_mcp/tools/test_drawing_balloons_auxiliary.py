"""The auxiliary view and balloon tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import (
    AddBalloonsInput,
    CreateAuxiliaryViewInput,
    register_drawing_tools,
)


def test_inputs_validate() -> None:
    aux = CreateAuxiliaryViewInput(
        view=" Drawing View1 ", edge_point_mm=[50, 30, 10], position_mm=[1, 2]
    )
    assert (aux.view, aux.edge_point_mm, aux.flip) == (
        "Drawing View1",
        [50.0, 30.0, 10.0],
        False,
    )
    balloons = AddBalloonsInput(view="V", layout=" Circular ")
    assert (balloons.layout, balloons.ignore_multiple) == ("circular", True)
    for model, kwargs in (
        (CreateAuxiliaryViewInput, {"view": "", "edge_point_mm": [0, 0, 0]}),
        (CreateAuxiliaryViewInput, {"view": "V", "edge_point_mm": [0, 0]}),
        (
            CreateAuxiliaryViewInput,
            {"view": "V", "edge_point_mm": [0, 0, 0], "position_mm": [1]},
        ),
        (AddBalloonsInput, {"view": " "}),
        (AddBalloonsInput, {"view": "V", "layout": "round"}),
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

    aux = await tools["create_auxiliary_view"](
        {"view": "Drawing View1", "edge_point_mm": [60, 20, 10]}
    )
    balloons = await tools["add_balloons"]({"view": "Drawing View1"})
    again = await tools["add_balloons"]({"view": "Drawing View1"})
    off_edge = await tools["create_auxiliary_view"](
        {"view": "Drawing View1", "edge_point_mm": [30, 20, 10]}
    )

    assert aux["status"] == "success" and aux["data"]["type"] == "auxiliary"
    assert aux["message"].startswith("Added auxiliary view Drawing View2 from")
    assert balloons["message"] == "Added 1 balloon(s) to Drawing View1: items 1"
    assert again["status"] == "error" and again["error_type"] == "operation_failed"
    assert "analyze_drawing_annotations" in again["hint"]
    assert off_edge["status"] == "error" and "is on no edge" in off_edge["message"]
