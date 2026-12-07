"""The weld, datum target and layer tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import (
    AddDatumTargetInput,
    AddDrawingLayerInput,
    AddWeldSymbolInput,
    register_drawing_tools,
)


def test_inputs_validate() -> None:
    made = AddWeldSymbolInput(
        view="V",
        edge_point_mm=[0, 0, 0],
        symbol="V Groove".replace(" ", "_"),
        side="Both",
    )
    assert made.symbol == "v_groove" and made.side == "both"
    assert AddDatumTargetInput(view="V", point_mm=[0, 0, 0], label="b2").label == "B2"
    for model, kwargs in (
        (AddWeldSymbolInput, {"view": "V", "edge_point_mm": [0, 0, 0], "symbol": "x"}),
        (AddDatumTargetInput, {"view": "V", "point_mm": [0, 0, 0], "label": "A"}),
        (AddDrawingLayerInput, {"name": "L", "color": [300, 0, 0]}),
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

    weld = await tools["add_weld_symbol"](
        {
            "view": "Drawing View1",
            "edge_point_mm": [30, 40, 10],
            "symbol": "fillet",
            "size": 5,
        }
    )
    target = await tools["add_datum_target"](
        {"view": "Drawing View1", "point_mm": [30, 0, 10], "label": "A1"}
    )
    layer = await tools["add_drawing_layer"](
        {"name": "Welds", "visible": False, "current": True}
    )
    listed = await tools["list_drawing_layers"]()

    assert weld["message"] == "Added a fillet weld symbol (arrow side) on Drawing View1"
    assert target["message"] == "Added datum target A1 on Drawing View1"
    assert layer["message"] == "Added layer Welds (hidden, current)"
    assert listed["message"] == "1 layer(s): Welds"
