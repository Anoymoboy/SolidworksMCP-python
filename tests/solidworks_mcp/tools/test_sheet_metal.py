"""The sheet metal tools on the mock adapter (add-sheet-metal-basics)."""

from __future__ import annotations

import pytest

from solidworks_mcp.tools.sheet_metal import (
    AddEdgeFlangeInput,
    AddHemInput,
    CreateBaseFlangeInput,
    register_sheet_metal_tools,
)


async def _tools(mcp_server) -> dict:  # noqa: ANN001
    return {t.name: t.fn for t in await mcp_server.list_tools()}


def test_inputs_validate() -> None:
    assert (
        CreateBaseFlangeInput(
            sketch_name="S", thickness_mm=2, bend_radius_mm=1
        ).k_factor
        == 0.5
    )
    assert AddEdgeFlangeInput(edge_points_mm=[[0, 0, 0]], length_mm=5).angle_deg == 90
    assert AddHemInput(edge_points_mm=[[0, 0, 0]]).position == "inside"
    for model, kwargs in (
        (
            CreateBaseFlangeInput,
            {"sketch_name": "S", "thickness_mm": 0, "bend_radius_mm": 1},
        ),
        (AddEdgeFlangeInput, {"edge_points_mm": [], "length_mm": 5}),
        (
            AddEdgeFlangeInput,
            {"edge_points_mm": [[0, 0, 0]], "length_mm": 5, "angle_deg": 180},
        ),
        (AddHemInput, {"edge_points_mm": [[0, 0, 0]], "hem_type": "zigzag"}),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_registers_six_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    assert await register_sheet_metal_tools(mcp_server, mock_adapter, mock_config) == 6


@pytest.mark.asyncio
async def test_build_a_bracket(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_sheet_metal_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)

    not_yet = await tools["get_sheet_metal_parameters"]()
    assert not_yet["status"] == "error"

    await mock_adapter.create_part()
    sketch = await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(-30, -20, 30, 20)
    await mock_adapter.exit_sketch()

    base = await tools["create_base_flange"](
        {"sketch_name": sketch.data["name"], "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert base["status"] == "success", base
    assert base["message"] == "Created base flange Base-Flange1"

    params = await tools["get_sheet_metal_parameters"]()
    assert params["message"] == "Sheet metal 2.0 mm thick, bend radius 2.0 mm"

    flat = await tools["set_sheet_metal_flat"]({"flat": True})
    assert flat["message"] == "Flattened"
    fold = await tools["set_sheet_metal_flat"]({"flat": False})
    assert fold["message"] == "Folded"

    flange = await tools["add_edge_flange"](
        {"edge_points_mm": [[0, 20, 0]], "length_mm": 15}
    )
    assert flange["message"] == "Added Edge-Flange1"
    hem = await tools["add_hem"]({"edge_points_mm": [[0, -20, 0]], "length_mm": 6})
    assert hem["message"] == "Added Hem1"
    assert hem["data"]["bend_count"] == 2

    mitred = await tools["add_edge_flange"](
        {
            "edge_points_mm": [[30, 0, 0], [-30, 0, 0]],
            "length_mm": 10,
            "one_feature": True,
            "gap_mm": 0.5,
            "trim_side_bends": True,
        }
    )
    assert mitred["message"] == "Added Edge-Flange2"
    assert mitred["data"]["bend_count"] == 4
    miter = await tools["add_miter_flange"](
        {
            "edge_points_mm": [[30, 0, 0], [0, 20, 0]],
            "profile_mm": [[30, 0, 0], [30, 0, 15]],
            "gap_mm": 0.5,
            "trim_side_bends": True,
        }
    )
    assert miter["message"] == "Added Miter Flange1"
    no_profile = await tools["add_miter_flange"](
        {"edge_points_mm": [[30, 0, 0]], "profile_mm": [[1, 1, 1], [1, 1, 1]]}
    )
    assert no_profile["status"] == "error"
    bad_gap = await tools["add_edge_flange"](
        {"edge_points_mm": [[30, 0, 0]], "length_mm": 10, "gap_mm": -1}
    )
    assert bad_gap["status"] == "error"

    second = await tools["create_base_flange"](
        {"sketch_name": sketch.data["name"], "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert second["status"] == "error"
    assert "already has a base flange" in second["message"]
