"""The sheet metal tools on the mock adapter (add-sheet-metal-basics)."""

from __future__ import annotations

import pytest

from solidworks_mcp.tools.sheet_metal import (
    AddEdgeFlangeInput,
    AddHemInput,
    CreateBaseFlangeInput,
    SetSheetMetalBendParametersInput,
    register_sheet_metal_tools,
)


async def _tools(mcp_server) -> dict:  # noqa: ANN001
    return {t.name: t.fn for t in await mcp_server.list_tools()}


def test_inputs_validate() -> None:
    base = CreateBaseFlangeInput(sketch_name="S", thickness_mm=2, bend_radius_mm=1)
    assert base.k_factor is None  # the adapter uses the gauge table's, else 0.5
    assert base.bend_calculation == "k_factor"
    assert SetSheetMetalBendParametersInput(
        bend_calculation="bend_deduction", bend_deduction_mm=3.5
    ).bend_deduction_mm == pytest.approx(3.5)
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
        (SetSheetMetalBendParametersInput, {"bend_calculation": "guess"}),
        (
            SetSheetMetalBendParametersInput,
            {"bend_calculation": "bend_allowance", "bend_allowance_mm": 0},
        ),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_check_flat_pattern_reports_an_overlap(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    async def overlapping():
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "overlaps": True,
                "overlapping_features": ["Edge-Flange1", "Edge-Flange2"],
            },
        )

    async def unnamed():
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"overlaps": True, "overlapping_features": []},
        )

    await register_sheet_metal_tools(mcp_server, mock_adapter, mock_config)
    tool = {t.name: t.fn for t in await mcp_server.list_tools()}["check_flat_pattern"]
    mock_adapter.check_flat_pattern = overlapping
    assert (await tool())["message"] == (
        "The flat pattern overlaps itself (Edge-Flange1, Edge-Flange2)"
    )
    mock_adapter.check_flat_pattern = unnamed
    assert (await tool())[
        "message"
    ] == "The flat pattern overlaps itself (its features)"


@pytest.mark.asyncio
async def test_registers_every_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    assert await register_sheet_metal_tools(mcp_server, mock_adapter, mock_config) == 19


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

    changed = await tools["set_sheet_metal_bend_parameters"](
        {"bend_calculation": "bend_deduction", "bend_deduction_mm": 3.5}
    )
    assert changed["message"] == "Bend calculation is now bend_deduction (0 bends)"
    assert changed["data"]["parameters"]["bend_deduction_mm"] == 3.5
    wrong = await tools["set_sheet_metal_bend_parameters"](
        {"bend_calculation": "bend_deduction", "k_factor": 0.4}
    )
    assert wrong["status"] == "error"
    assert "k_factor does not apply" in wrong["message"]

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
    corner = await tools["add_closed_corner"](
        {
            "face_points_mm": [[29, 16, 10]],
            "corner_type": "underlap",
            "gap_mm": 0.2,
            "overlap_ratio": 1,
        }
    )
    assert corner["message"] == "Added Closed Corner1"
    assert corner["data"]["corner_type"] == "underlap"
    assert corner["data"]["bend_count"] == 2
    butt_ratio = await tools["add_closed_corner"](
        {"face_points_mm": [[29, 16, 10]], "corner_type": "butt", "overlap_ratio": 0.5}
    )
    assert butt_ratio["status"] == "error"
    assert "overlap and underlap corners only" in butt_ratio["message"]
    bend = await tools["add_sketched_bend"](
        {
            "face_point_mm": [0, 0, 0],
            "line_mm": [[0, -20, 0], [0, 20, 0]],
            "fixed_point_mm": [-25, 0, 0],
            "position": "material_inside",
        }
    )
    assert bend["message"] == "Added Sketched Bend1"
    jog = await tools["add_jog"](
        {
            "face_point_mm": [0, 0, 0],
            "line_mm": [[0, -20, 0], [0, 20, 0]],
            "fixed_point_mm": [-25, 0, 0],
            "offset_mm": 10,
        }
    )
    assert jog["message"] == "Added a jog (Sketched Bend2, Sketched Bend3)"
    assert jog["data"]["route"] == "two_sketched_bends"
    steep = await tools["add_jog"](
        {
            "face_point_mm": [0, 0, 0],
            "line_mm": [[0, -20, 0], [0, 20, 0]],
            "fixed_point_mm": [-25, 0, 0],
            "offset_mm": 10,
            "angle_deg": 120,
        }
    )
    assert steep["status"] == "error"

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
    assert mitred["data"]["bend_count"] == 7  # 2 before, 3 from bend and jog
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
    inset = await tools["add_hem"](
        {
            "edge_points_mm": [[0, -20, 5]],
            "length_mm": 6,
            "inset_start_mm": 2,
            "inset_end_mm": 2,
            "miter_gap_mm": 0.5,
        }
    )
    assert inset["data"]["width_route"] == "split_line"
    assert inset["data"]["miter_gap_mm"] == 0.5
    offset = await tools["add_edge_flange"](
        {"edge_points_mm": [[30, 0, 0]], "length_mm": 10, "start_offset_mm": 3}
    )
    assert offset["data"]["start_offset_mm"] == 3
    name = offset["data"]["features"][0]
    edited = await tools["edit_flange_profile"](
        {"feature_name": name, "profile_mm": [[0, 0], [40, 0], [20, 10]]}
    )
    assert edited["message"] == f"Edited {name}"
    radius = await tools["set_bend_radius"](
        {
            "feature_name": name,
            "radius_mm": 5,
            "bend_calculation": "k_factor",
            "k_factor": 0.4,
        }
    )
    assert radius["message"] == f"{name} now bends at R5"
    gauge = await tools["apply_gauge_table"](
        {"gauge_table_path": "alu.xlsx", "gauge": "Gauge 14", "bend_radius_mm": 2}
    )
    assert gauge["message"] == "Applied Gauge 14: 2.0 mm thick, R2.0"
    check = await tools["check_flat_pattern"]()
    assert check["message"] == "The flat pattern does not overlap itself"
    missing = await tools["set_bend_radius"]({"feature_name": "Nope", "radius_mm": 5})
    assert missing["status"] == "error"
    assert missing["error_type"] == "invalid_input"

    second = await tools["create_base_flange"](
        {"sketch_name": sketch.data["name"], "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert second["status"] == "error"
    assert "already has a base flange" in second["message"]


@pytest.mark.asyncio
async def test_base_flange_from_a_gauge(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_sheet_metal_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    sketch = await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(-30, -20, 30, 20)
    await mock_adapter.exit_sketch()

    no_size = await tools["create_base_flange"]({"sketch_name": sketch.data["name"]})
    assert "required without a gauge" in no_size["message"]
    base = await tools["create_base_flange"](
        {
            "sketch_name": sketch.data["name"],
            "gauge_table_path": "C:/tables/aluminium.xlsx",
            "gauge": "Gauge 14",
            "bend_calculation": "bend_allowance",
            "bend_allowance_mm": 3.0,
        }
    )
    assert base["status"] == "success", base
    params = base["data"]["parameters"]
    assert params["gauge"] == "Gauge 14"
    assert params["bend_allowance_mm"] == 3.0


@pytest.mark.asyncio
async def test_unfold_and_fold_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_sheet_metal_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    sketch = await mock_adapter.create_sketch("Front")
    await mock_adapter.add_rectangle(-30, -20, 30, 20)
    await mock_adapter.exit_sketch()
    await tools["create_base_flange"](
        {"sketch_name": sketch.data["name"], "thickness_mm": 2, "bend_radius_mm": 2}
    )
    await tools["add_edge_flange"]({"edge_points_mm": [[0, 20, 0]], "length_mm": 20})
    unfold = await tools["add_unfold"]({"fixed_face_point_mm": [0, 0, 0]})
    assert unfold["message"] == "Unfolded Bend1 (Unfold1)"
    fold = await tools["add_fold"]({"fixed_face_point_mm": [0, 0, 0]})
    assert fold["message"] == "Folded Bend1 (Fold1)"
    wrong = await tools["add_fold"](
        {"fixed_face_point_mm": [0, 0, 0], "bend_names": ["X"]}
    )
    assert wrong["error_type"] == "invalid_input"


@pytest.mark.asyncio
async def test_convert_to_sheet_metal_tool(
    mcp_server, mock_adapter, mock_config
) -> None:
    await register_sheet_metal_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    args = {
        "fixed_face_point_mm": [0, 40, 0],
        "thickness_mm": 1.5,
        "bend_radius_mm": 1.5,
        "bend_edge_points_mm": [[0, 40, 30], [0, 40, -30], [50, 40, 0], [-50, 40, 0]],
    }
    done = await tools["convert_to_sheet_metal"](args)
    assert done["status"] == "success", done
    assert done["message"] == (
        "Converted to sheet metal with 4 bends (Sheet-Metal1, Convert-Solid1)"
    )
    again = await tools["convert_to_sheet_metal"](args)
    assert again["error_type"] == "invalid_input"
    assert "already sheet metal" in again["message"]


@pytest.mark.asyncio
async def test_forming_tool_tools(mcp_server, mock_adapter, mock_config) -> None:
    await register_sheet_metal_tools(mcp_server, mock_adapter, mock_config)
    tools = await _tools(mcp_server)
    await mock_adapter.create_part()
    sketch = await mock_adapter.create_sketch("Top")
    await mock_adapter.add_rectangle(-75, -40, 75, 40)
    await mock_adapter.exit_sketch()
    await tools["create_base_flange"](
        {"sketch_name": sketch.data["name"], "thickness_mm": 2, "bend_radius_mm": 2}
    )
    placed = await tools["insert_forming_tool"](
        {"tool": "louver", "face_point_mm": [10, 0, 5]}
    )
    assert placed["message"] == "Placed louver1"
    row = await tools["pattern_forming_tool"](
        {
            "feature_name": "louver1",
            "direction": [1, 0, 0],
            "spacing_mm": 30,
            "count": 3,
        }
    )
    assert row["message"] == "Patterned louver1 x3 (LPattern1)"
    wrong = await tools["pattern_forming_tool"](
        {"feature_name": "nope", "direction": [1, 0, 0], "spacing_mm": 30, "count": 3}
    )
    assert wrong["error_type"] == "invalid_input"
