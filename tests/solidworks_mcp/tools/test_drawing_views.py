"""The section, detail and projected view tools on the mock adapter (add-drawing-details)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing import (
    CreateDetailViewInput,
    CreateProjectedViewInput,
    CreateSectionViewInput,
    register_drawing_tools,
)


def test_inputs_validate() -> None:
    section = CreateSectionViewInput(
        view=" Drawing View1 ", through_mm=[30, 20, 5], direction="Horizontal"
    )
    assert (section.view, section.direction) == ("Drawing View1", "horizontal")
    detail = CreateDetailViewInput(
        view="V", center_mm=[1, 2, 3], radius_mm=4, scale="2:1", position_mm=[5, 6]
    )
    assert detail.position_mm == [5.0, 6.0]
    assert (
        CreateDetailViewInput(view="V", center_mm=[1, 2, 3], radius_mm=4).scale is None
    )
    assert CreateProjectedViewInput(view="V", side="LEFT").side == "left"
    for model, kwargs in (
        (CreateSectionViewInput, {"view": "", "through_mm": [0, 0, 0]}),
        (CreateSectionViewInput, {"view": "V", "through_mm": [0, 0]}),
        (
            CreateSectionViewInput,
            {"view": "V", "through_mm": [0, 0, 0], "direction": "x"},
        ),
        (CreateDetailViewInput, {"view": "V", "center_mm": [0, 0, 0], "radius_mm": 0}),
        (
            CreateDetailViewInput,
            {"view": "V", "center_mm": [0, 0, 0], "radius_mm": 1, "scale": "x"},
        ),
        (CreateProjectedViewInput, {"view": "V", "side": "up"}),
        (CreateProjectedViewInput, {"view": "V", "side": "left", "position_mm": [1]}),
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

    section = await tools["create_section_view"](
        {"view": "Drawing View1", "through_mm": [30, 20, 5]}
    )
    detail = await tools["create_detail_view"](
        {"view": "Drawing View1", "center_mm": [30, 20, 10], "radius_mm": 8}
    )
    projected = await tools["create_projected_view"](
        {"view": "Drawing View1", "side": "below"}
    )
    unknown = await tools["create_section_view"](
        {"view": "Nope", "through_mm": [30, 20, 5]}
    )
    outside = await tools["create_detail_view"](
        {"view": "Drawing View1", "center_mm": [90, 20, 10], "radius_mm": 8}
    )
    bad = await tools["create_projected_view"]({"view": "Drawing View1", "side": "up"})

    assert section["message"] == (
        "Added section view Section View A-A from Drawing View1 at [225.0, 150.0] mm, "
        "scale 1:1"
    )
    assert detail["data"]["scale"] == "2:1"
    assert projected["data"]["position_mm"] == [150.0, 85.0]
    assert (
        unknown["error_type"] == "not_found"
        and "analyze_drawing_views" in unknown["hint"]
    )
    assert outside["error_type"] == "invalid_input"
    assert bad["error_type"] == "invalid_input"


@pytest.mark.asyncio
async def test_projected_view_needs_the_capability(mcp_server, mock_config) -> None:  # noqa: ANN001
    await register_drawing_tools(mcp_server, object(), mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}

    result = await tools["create_projected_view"]({"view": "V", "side": "left"})

    assert result["status"] == "error"
    assert "does not support create_projected_view" in result["message"]
