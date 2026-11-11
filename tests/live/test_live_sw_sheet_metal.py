"""Real-SolidWorks checks for the sheet metal tools.

Each test calls the registered MCP tool and asserts an observable effect: the
plate's volume, parameters read back, a flange or hem adding material and a
bend, and the same volume flat and folded. The plate is a 60 x 40 mm
rectangle on the Front plane; its 2 mm thickness goes to -Z, so the top face
is z = 0 and its long edges are at y = +/-20 mm.

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence

_PLATE_MM3 = 60.0 * 40.0 * 2.0


async def _tools(adapter: Any) -> dict[str, Any]:
    """Register the sheet metal tools against ``adapter``; name -> fn."""
    from fastmcp import FastMCP

    from solidworks_mcp.tools.sheet_metal import register_sheet_metal_tools

    mcp = FastMCP("sheet-metal-live")
    await register_sheet_metal_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _plate(adapter: Any, tools: dict[str, Any]) -> dict[str, Any]:
    """A 60 x 40 x 2 mm base-flange plate; returns the tool's result."""
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert sketch.is_success, sketch.error
    assert (await adapter.add_rectangle(-30, -20, 30, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    result = await tools["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    evidence("create_base_flange 60x40x2", result)
    assert result["status"] == "success", result
    return result


@pytest.mark.asyncio
async def test_base_flange_and_parameters(scratch):
    """A closed rectangle becomes a 2 mm plate whose gauge reads back."""
    tools = await _tools(scratch.adapter)
    result = await _plate(scratch.adapter, tools)

    data = result["data"]
    assert data["profile"] == "closed"
    assert data["volume_mm3"] == pytest.approx(_PLATE_MM3, rel=1e-3)
    params = await tools["get_sheet_metal_parameters"]()
    evidence("get_sheet_metal_parameters", params)
    assert params["status"] == "success", params
    assert params["data"]["thickness_mm"] == pytest.approx(2.0)
    assert params["data"]["bend_radius_mm"] == pytest.approx(2.0)
    assert params["data"]["bend_allowance_type"] == "k_factor"
    assert params["data"]["k_factor"] == pytest.approx(0.5)
    assert params["data"]["flattened"] is False

    again = await tools["create_base_flange"](
        {"sketch_name": "Sketch1", "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert again["status"] == "error"
    assert "already has a base flange" in again["message"]


@pytest.mark.asyncio
async def test_edge_flange_hem_and_flat_state(scratch):
    """An edge flange and a closed hem add bends; flat and folded volumes match."""
    tools = await _tools(scratch.adapter)
    await _plate(scratch.adapter, tools)

    flange = await tools["add_edge_flange"](
        {"edge_points_mm": [[0, 20, 0]], "length_mm": 15, "angle_deg": 90}
    )
    evidence("add_edge_flange 15 mm", flange)
    assert flange["status"] == "success", flange
    assert flange["data"]["bend_count"] == 1
    assert flange["data"]["volume_after_mm3"] > flange["data"]["volume_before_mm3"]

    hem = await tools["add_hem"](
        {"edge_points_mm": [[0, -20, 0]], "hem_type": "closed", "length_mm": 6}
    )
    evidence("add_hem closed 6 mm", hem)
    assert hem["status"] == "success", hem
    assert hem["data"]["bend_count"] == 2
    added = hem["data"]["volume_after_mm3"] - hem["data"]["volume_before_mm3"]
    # The 6 mm straight leg (720 mm³) plus the fold; 870 mm³ on SW 2025.
    assert 6.0 * 60.0 * 2.0 < added < 6.0 * 60.0 * 2.0 * 1.4

    folded_volume = hem["data"]["volume_after_mm3"]
    flat = await tools["set_sheet_metal_flat"]({"flat": True})
    evidence("set_sheet_metal_flat(true)", flat)
    assert flat["status"] == "success", flat
    assert flat["data"]["flattened"] is True
    assert flat["data"]["volume_mm3"] == pytest.approx(folded_volume, rel=1e-3)
    same = await tools["set_sheet_metal_flat"]({"flat": True})
    assert same["data"]["changed"] is False

    fold = await tools["set_sheet_metal_flat"]({"flat": False})
    evidence("set_sheet_metal_flat(false)", fold)
    assert fold["status"] == "success", fold
    assert fold["data"]["flattened"] is False


@pytest.mark.asyncio
async def test_errors_change_nothing(scratch):
    """A point on no edge, and a part that is not sheet metal, are errors."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _plate(adapter, tools)

    missed = await tools["add_edge_flange"](
        {"edge_points_mm": [[0, 0, 50]], "length_mm": 10}
    )
    evidence("add_edge_flange at a point on no edge", missed)
    assert missed["status"] == "error"
    assert "No edge passes through" in missed["message"]
    params = await tools["get_sheet_metal_parameters"]()
    evidence("bend count after the failed flange", params["data"]["bend_count"])
    assert params["data"]["bend_count"] == 0

    assert (await adapter.create_part()).is_success
    not_sheet = await tools["get_sheet_metal_parameters"]()
    evidence("get_sheet_metal_parameters on a plain part", not_sheet)
    assert not_sheet["status"] == "error"
    assert "not sheet metal" in not_sheet["message"]


@pytest.mark.asyncio
async def test_open_profile_needs_a_depth(scratch):
    """An open L profile is refused without depth_mm and bent with it."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert sketch.is_success, sketch.error
    assert (await adapter.add_line(0, 0, 40, 0)).is_success
    assert (await adapter.add_line(40, 0, 40, 25)).is_success
    assert (await adapter.exit_sketch()).is_success
    base = {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}

    refused = await tools["create_base_flange"](base)
    assert refused["status"] == "error"
    assert "depth_mm is required" in refused["message"]

    bent = await tools["create_base_flange"]({**base, "depth_mm": 30})
    evidence("create_base_flange open L, 30 mm deep", bent)
    assert bent["status"] == "success", bent
    assert bent["data"]["profile"] == "open"
    assert bent["data"]["parameters"]["bend_count"] == 1


# The sheet metal benchmark channel: 50 x 100 x 50 mm outer, 1.2 mm thick, R1, 180 long.
# Its thickness goes inside the sketch lines, so the web's inner face is at
# x = 1.2 and the flanges' inner faces at y = 1.2 and y = 98.8.
_CHANNEL_MM3 = 42384.93
# The three end flanges as separate features add 1504.35 + 2 x 752.18 mm3,
# overlapping at the two corners.
_THREE_SEPARATE_MM3 = 3008.71


async def _channel(adapter: Any, tools: dict[str, Any]) -> None:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert sketch.is_success, sketch.error
    for a, b in (((50, 100), (0, 100)), ((0, 100), (0, 0)), ((0, 0), (50, 0))):
        assert (await adapter.add_line(a[0], a[1], b[0], b[1])).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await tools["create_base_flange"](
        {
            "sketch_name": sketch.data,
            "thickness_mm": 1.2,
            "bend_radius_mm": 1.0,
            "depth_mm": 180,
        }
    )
    assert base["status"] == "success", base
    assert base["data"]["volume_mm3"] == pytest.approx(_CHANNEL_MM3, abs=0.05)


@pytest.mark.asyncio
async def test_channel_end_flanges_as_one_mitred_feature(scratch):
    """Three flanges closing a channel end: one feature, mitred, one body."""
    from solidworks_mcp.adapters.solidworks import sheet_metal as sm

    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _channel(adapter, tools)

    end = await tools["add_edge_flange"](
        {
            "edge_points_mm": [[1.2, 50, 0], [25, 98.8, 0], [25, 1.2, 0]],
            "length_mm": 15,
            "one_feature": True,
            "gap_mm": 0.5,
            "trim_side_bends": True,
        }
    )
    evidence("add_edge_flange channel end, one feature, gap 0.5", end)
    assert end["status"] == "success", end
    assert len(end["data"]["features"]) == 1
    assert end["data"]["bend_count"] == 5
    added = end["data"]["volume_after_mm3"] - end["data"]["volume_before_mm3"]
    assert 0 < added < _THREE_SEPARATE_MM3

    def readback() -> dict[str, Any]:
        model = adapter.currentModel
        feature = sm._flag(model, "FeatureByName").FeatureByName(
            end["data"]["features"][0]
        )
        data = sm._flag(
            sm._flag(feature, "GetDefinition").GetDefinition(), "GetEdgeCount"
        )
        bodies = sm._flag(model, "GetBodies2").GetBodies2(0, False)
        return {
            "edges": data.GetEdgeCount(),
            "gap_mm": round(data.GapDistance * 1000, 4),
            "trim_side_bends": bool(data.UsePositionTrimSideBends),
            "solid_bodies": len(bodies) if bodies else 0,
        }

    read = adapter._handle_com_operation("read_edge_flange", readback)
    evidence("edge flange definition read back", read.data)
    assert read.is_success, read.error
    assert read.data == {
        "edges": 3,
        "gap_mm": 0.5,
        "trim_side_bends": True,
        "solid_bodies": 1,
    }
