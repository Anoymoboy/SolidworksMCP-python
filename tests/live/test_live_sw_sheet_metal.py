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

import math
import os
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
    # An inside hem folds the plate's own edge over: 6 mm deep from the fold, it
    # adds less than a full 6 mm leg (720 mm³); 623.84 mm³ on SW 2025. (Built
    # outside, as the adapter wrongly did before 2026-11-11, it added 869.84.)
    assert 6.0 * 60.0 * 2.0 * 0.8 < added < 6.0 * 60.0 * 2.0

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


def _end_chain(z: float) -> list[list[float]]:
    """The outer edge chain at one channel end: flange, bend, web, bend, flange."""
    return [[25, 0, z], [0.644, 0.644, z], [0, 50, z], [0.644, 99.356, z], [25, 100, z]]


# One miter flange closing a channel end: 15 mm, 0.5 gap, trim side bends.
_MITER_END_MM3 = 2577.18


@pytest.mark.asyncio
async def test_channel_ends_closed_by_miter_flanges(scratch):
    """A miter flange runs round each channel end, bends included, one body."""
    from solidworks_mcp.adapters.solidworks import sheet_metal as sm

    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _channel(adapter, tools)

    for z in (0, 180):
        end = await tools["add_miter_flange"](
            {
                "edge_points_mm": _end_chain(z),
                "profile_mm": [[50, 0, z], [50, 15, z]],
                "gap_mm": 0.5,
                "trim_side_bends": True,
            }
        )
        evidence(f"add_miter_flange channel end z={z}", end)
        assert end["status"] == "success", end
        added = end["data"]["volume_after_mm3"] - end["data"]["volume_before_mm3"]
        assert added == pytest.approx(_MITER_END_MM3, abs=0.5)

    def readback() -> dict[str, Any]:
        model = adapter.currentModel
        feature = sm._flag(model, "FeatureByName").FeatureByName("Miter Flange1")
        data = sm._flag(feature, "GetDefinition").GetDefinition()
        bodies = sm._flag(model, "GetBodies2").GetBodies2(0, False)
        return {
            "gap_mm": round(data.GapDistance * 1000, 4),
            "trim_side_bends": bool(data.UsePositionTrimSideBends),
            "solid_bodies": len(bodies) if bodies else 0,
        }

    read = adapter._handle_com_operation("read_miter_flange", readback)
    evidence("miter flange definition read back", read.data)
    assert read.data == {"gap_mm": 0.5, "trim_side_bends": True, "solid_bodies": 1}


@pytest.mark.asyncio
async def test_sheet_metal_benchmark_q1_mass_through_the_tools(scratch):
    """sheet metal benchmark Q1: A 180, B 100, C 50, D 15, 1.2 mm 1060 Alloy -> 125.60 g."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    from fastmcp import FastMCP

    from solidworks_mcp.tools import register_tools

    mcp = FastMCP("q1")
    await register_tools(mcp, adapter, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    await _channel(adapter, tools)

    for z in (0, 180):
        end = await t["add_miter_flange"](
            {
                "edge_points_mm": _end_chain(z),
                "profile_mm": [[50, 0, z], [50, 15, z]],
                "gap_mm": 0.5,
                "trim_side_bends": True,
            }
        )
        assert end["status"] == "success", end

    # The 20 x 40 octagon (2.5 x 5 corners) in the web, 30 from an end and the
    # bottom; Right-plane sketch x runs along -z.
    assert (await t["create_sketch"]({"plane": "Right"}))["status"] == "success"
    lo, hi = -50.0, -30.0
    pts = [
        (lo + 2.5, 30), (hi - 2.5, 30), (hi, 35), (hi, 65),
        (hi - 2.5, 70), (lo + 2.5, 70), (lo, 65), (lo, 35),
    ]  # fmt: skip
    for i, a in enumerate(pts):
        b = pts[(i + 1) % len(pts)]
        line = {"x1": a[0], "y1": a[1], "x2": b[0], "y2": b[1]}
        assert (await t["add_line"](line))["status"] == "success"
    await t["exit_sketch"]()
    cut = await t["create_cut_extrude"]({"depth": 10, "end_condition": "ThroughAll"})
    assert cut["measured_change"]["volume_delta_mm3"] == pytest.approx(-930, abs=0.1)

    # Six 4 mm holes, three in each end frame.
    assert (await t["create_sketch"]({"plane": "Front"}))["status"] == "success"
    for cx, cy in ((9, 50), (40, 91), (40, 9)):
        circle = {"center_x": cx, "center_y": cy, "radius": 2}
        assert (await t["add_circle"](circle))["status"] == "success"
    await t["exit_sketch"]()
    holes = await t["create_cut_extrude"](
        {"depth": 10, "end_condition": "ThroughAllBoth"}
    )
    assert holes["status"] == "success", holes

    assert (await t["set_material"]({"material_name": "1060 Alloy"}))["status"] == (
        "success"
    )
    mass = await t["get_mass_properties"]()
    grams = mass["mass_properties"]["mass"]["value"] * 1000
    evidence("sheet metal benchmark Q1 mass (g)", round(grams, 2))
    assert grams == pytest.approx(125.60, abs=0.05)


@pytest.mark.asyncio
async def test_sheet_metal_benchmark_q6_hems_bent_inside(scratch):
    """sheet metal benchmark Q6: Q4's part, no holes, two 10 mm open hems (gap 1) inside.

    The answer key is 138.13 ± 0.50 g. Its hems stop 2 mm short of the side
    tabs ("Edit hem width"), which the tools cannot do yet, so these run the
    full edge and weigh 138.41 g, inside the key's tolerance.
    """
    adapter = scratch.adapter
    from fastmcp import FastMCP

    from solidworks_mcp.tools import register_tools

    mcp = FastMCP("q6")
    await register_tools(mcp, adapter, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    a, b, c, d = 200, 110, 40, 18

    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    for p, q in (((c, b), (0, b)), ((0, b), (0, 0)), ((0, 0), (c, 0))):
        assert (await adapter.add_line(p[0], p[1], q[0], q[1])).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await t["create_base_flange"](
        {
            "sketch_name": sketch.data,
            "thickness_mm": 1.2,
            "bend_radius_mm": 1.0,
            "depth_mm": a,
            "k_factor": 0.32,
        }
    )
    assert base["status"] == "success", base

    k = 2.2 * (1 - 0.7071067811865476)  # a point on each outer bend arc
    for z in (0, a):
        chain = [[c / 2, 0, z], [k, k, z], [0, b / 2, z], [k, b - k, z], [c / 2, b, z]]
        end = await t["add_miter_flange"](
            {
                "edge_points_mm": chain,
                "profile_mm": [[c, 0, z], [c, d, z]],
                "gap_mm": 0.5,
                "trim_side_bends": True,
            }
        )
        assert end["status"] == "success", end

    assert (await t["create_sketch"]({"plane": "Right"}))["status"] == "success"
    lo, hi = -50.0, -30.0
    pts = [
        (lo + 2.5, 30), (hi - 2.5, 30), (hi, 35), (hi, 65),
        (hi - 2.5, 70), (lo + 2.5, 70), (lo, 65), (lo, 35),
    ]  # fmt: skip
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        line = {"x1": p[0], "y1": p[1], "x2": q[0], "y2": q[1]}
        assert (await t["add_line"](line))["status"] == "success"
    await t["exit_sketch"]()
    cut = await t["create_cut_extrude"]({"depth": 10, "end_condition": "ThroughAll"})
    assert cut["status"] == "success", cut

    # The hems: on each end frame's middle strip, its free edge (x = D) on the
    # inner face, folding into the part.
    for z in (1.2, a - 1.2):
        hem = await t["add_hem"](
            {
                "edge_points_mm": [[d, b / 2, z]],
                "hem_type": "open",
                "length_mm": 10,
                "gap_mm": 1.0,
                "position": "inside",
            }
        )
        evidence(f"add_hem open 10 mm, gap 1, z={z}", hem)
        assert hem["status"] == "success", hem

    verify = await t["verify_model"]({})
    assert verify["measured"]["bounding_box_mm"]["size"] == pytest.approx(
        [c, b, a], abs=0.01
    )
    assert (await t["set_material"]({"material_name": "1060 Alloy"}))["status"] == (
        "success"
    )
    mass = await t["get_mass_properties"]()
    grams = mass["mass_properties"]["mass"]["value"] * 1000
    evidence("sheet metal benchmark Q6 mass (g)", round(grams, 2))
    assert grams == pytest.approx(138.13, abs=0.5)


async def _benchmark_part(
    adapter: Any,
    a: float,
    b: float,
    c: float,
    d: float,
    k_factor: float = 0.5,
    holes: bool = True,
) -> dict[str, Any]:
    """The sheet metal benchmark channel part built only through the tools; returns them.

    Web outer face x = 0, flanges y = 0 / b, length along z. Miter-flanged
    ends (d deep, 0.5 gap, trim side bends), the 20 x 40 octagon in the web,
    six 4 mm holes unless ``holes`` is False, and 1060 Alloy.
    """
    from fastmcp import FastMCP

    from solidworks_mcp.tools import register_tools

    mcp = FastMCP("benchmark")
    await register_tools(mcp, adapter, {})
    t = {tool.name: tool.fn for tool in await mcp.list_tools()}
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    for p, q in (((c, b), (0, b)), ((0, b), (0, 0)), ((0, 0), (c, 0))):
        assert (await adapter.add_line(p[0], p[1], q[0], q[1])).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await t["create_base_flange"](
        {
            "sketch_name": sketch.data,
            "thickness_mm": 1.2,
            "bend_radius_mm": 1.0,
            "depth_mm": a,
            "k_factor": k_factor,
        }
    )
    assert base["status"] == "success", base
    arc = 2.2 * (1 - 0.7071067811865476)  # a point on each outer bend arc
    for z in (0, a):
        chain = [[c / 2, 0, z], [arc, arc, z], [0, b / 2, z], [arc, b - arc, z]]
        chain.append([c / 2, b, z])
        end = await t["add_miter_flange"](
            {
                "edge_points_mm": chain,
                "profile_mm": [[c, 0, z], [c, d, z]],
                "gap_mm": 0.5,
                "trim_side_bends": True,
            }
        )
        assert end["status"] == "success", end
    assert (await t["create_sketch"]({"plane": "Right"}))["status"] == "success"
    lo, hi = -50.0, -30.0
    pts = [
        (lo + 2.5, 30), (hi - 2.5, 30), (hi, 35), (hi, 65),
        (hi - 2.5, 70), (lo + 2.5, 70), (lo, 65), (lo, 35),
    ]  # fmt: skip
    for i, p in enumerate(pts):
        q = pts[(i + 1) % len(pts)]
        line = {"x1": p[0], "y1": p[1], "x2": q[0], "y2": q[1]}
        assert (await t["add_line"](line))["status"] == "success"
    await t["exit_sketch"]()
    cut = await t["create_cut_extrude"]({"depth": 10, "end_condition": "ThroughAll"})
    assert cut["status"] == "success", cut
    if holes:
        assert (await t["create_sketch"]({"plane": "Front"}))["status"] == "success"
        for cx, cy in ((9, 50), (c - 10, b - 9), (c - 10, 9)):
            circle = {"center_x": cx, "center_y": cy, "radius": 2}
            assert (await t["add_circle"](circle))["status"] == "success"
        await t["exit_sketch"]()
        drilled = await t["create_cut_extrude"](
            {"depth": 10, "end_condition": "ThroughAllBoth"}
        )
        assert drilled["status"] == "success", drilled
    material = await t["set_material"]({"material_name": "1060 Alloy"})
    assert material["status"] == "success", material
    return t


@pytest.mark.asyncio
async def test_sheet_metal_benchmark_q2_mass(scratch):
    """sheet metal benchmark Q2: A 200, B 110, C 40, D 18 -> 133.37 g (the key's answer)."""
    t = await _benchmark_part(scratch.adapter, 200, 110, 40, 18)
    mass = await t["get_mass_properties"]()
    grams = mass["mass_properties"]["mass"]["value"] * 1000
    evidence("sheet metal benchmark Q2 mass (g)", round(grams, 2))
    assert grams == pytest.approx(133.37, abs=0.01)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("label", "dims", "k_factor", "x_mm"),
    [
        ("Q3", (180, 100, 50, 15), 0.40, 195.85),
        ("Q4", (200, 110, 40, 18), 0.32, 185.55),
    ],
)
async def test_sheet_metal_benchmark_flat_width(scratch, label, dims, k_factor, x_mm):
    """sheet metal benchmark Q3/Q4: the flat pattern across the unfolded channel, X."""
    t = await _benchmark_part(scratch.adapter, *dims, k_factor=k_factor)
    flat = await t["set_sheet_metal_flat"]({"flat": True})
    assert flat["status"] == "success", flat
    size = (await t["verify_model"]({}))["measured"]["bounding_box_mm"]["size"]
    evidence(f"sheet metal benchmark {label} flat bounding box (mm)", size)
    assert size[1] == pytest.approx(x_mm, abs=0.01)


@pytest.mark.asyncio
async def test_sheet_metal_benchmark_q5_bounding_box_area(scratch):
    """sheet metal benchmark Q5: Q4's flat pattern Bounding Box Area, from the cut list."""
    t = await _benchmark_part(scratch.adapter, 200, 110, 40, 18, k_factor=0.32)
    assert (await t["set_sheet_metal_flat"]({"flat": True}))["status"] == "success"
    cut_list = await t["get_cut_list_properties"]()
    evidence("get_cut_list_properties", cut_list)
    assert cut_list["status"] == "success", cut_list
    sheet = cut_list["data"]["cut_lists"][0]["properties"]
    assert sheet["Bounding Box Area"]["resolved"] == "42963.25"
    assert sheet["Sheet Metal Thickness"]["resolved"] == "1.2"


@pytest.mark.asyncio
@pytest.mark.parametrize("one_feature", [False, True])
@pytest.mark.parametrize(
    ("reference", "height_mm"),
    [("outer_virtual_sharp", 15), ("inner_virtual_sharp", 17), ("tangent_bend", 19)],
)
async def test_flange_length_reference(scratch, reference, height_mm, one_feature):
    """A 15 mm flange on the 2 mm, R2 plate reaches 15 / 17 / 19 mm overall.

    One feature over both long edges measures the same way as a single flange
    (it measured from the inner face in the sheet metal benchmark run, 2026-11-11).
    """
    tools = await _tools(scratch.adapter)
    await _plate(scratch.adapter, tools)
    edges = [[0, 20, 0], [0, -20, 0]] if one_feature else [[0, 20, 0]]
    flange = await tools["add_edge_flange"](
        {
            "edge_points_mm": edges,
            "length_mm": 15,
            "length_reference": reference,
            "one_feature": one_feature,
        }
    )
    assert flange["status"] == "success", flange

    from fastmcp import FastMCP

    from solidworks_mcp.tools import register_tools

    mcp = FastMCP("verify")
    await register_tools(mcp, scratch.adapter, {})
    verify = {t.name: t.fn for t in await mcp.list_tools()}["verify_model"]
    size = (await verify({}))["measured"]["bounding_box_mm"]["size"]
    evidence(f"flange {reference}: bounding box (mm)", size)
    # The plate's 2 mm runs to -z; the flange rises from its outer face.
    assert size[2] == pytest.approx(height_mm, abs=0.01)


# ---- bend calculation (complete-sheet-metal-topics, phase 1) ------------------------
#
# An L of outer legs 50 and 30 mm, 20 mm deep, 2 mm thick, R2. Its flat length
# by hand: K-factor K gives (50 - 4) + (30 - 4) + pi/2 * (2 + 2K); a bend
# allowance BA gives 72 + BA; a bend deduction BD gives 80 - BD.

_SW_LANG = r"C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\english"
_ALU_GAUGES = (
    _SW_LANG + r"\Sheet Metal Gauge Tables\sample table - aluminum - metric units.xlsx"
)
_METRIC_BTL = _SW_LANG + r"\Sheetmetal Bend Tables\metric sample.btl"


async def _all_tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools import register_tools

    mcp = FastMCP("bend-calculation")
    await register_tools(mcp, adapter, {})
    return {tool.name: tool.fn for tool in await mcp.list_tools()}


async def _l_bracket(adapter: Any, t: dict[str, Any], **base: Any) -> dict[str, Any]:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert (await adapter.add_line(0, 30, 0, 0)).is_success
    assert (await adapter.add_line(0, 0, 50, 0)).is_success
    assert (await adapter.exit_sketch()).is_success
    size = {} if "gauge" in base else {"thickness_mm": 2, "bend_radius_mm": 2}
    return await t["create_base_flange"](
        {"sketch_name": sketch.data, "depth_mm": 20, **size, **base}
    )


async def _flat_length(t: dict[str, Any]) -> float:
    """Flatten, read the blank's length (its largest extent), fold again."""
    assert (await t["set_sheet_metal_flat"]({"flat": True}))["status"] == "success"
    size = (await t["verify_model"]({}))["measured"]["bounding_box_mm"]["size"]
    assert (await t["set_sheet_metal_flat"]({"flat": False}))["status"] == "success"
    return max(size)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("base", "value_key", "flat_mm"),
    [
        ({"k_factor": 0.4}, "k_factor", 72 + math.pi / 2 * (2 + 0.8)),
        (
            {"bend_calculation": "bend_allowance", "bend_allowance_mm": 3.0},
            "bend_allowance_mm",
            75.0,
        ),
        (
            {"bend_calculation": "bend_deduction", "bend_deduction_mm": 3.5},
            "bend_deduction_mm",
            76.5,
        ),
    ],
)
async def test_bend_calculation_sets_the_flat_length(scratch, base, value_key, flat_mm):
    """Each bend calculation gives the hand-calculated flat length of the L."""
    t = await _all_tools(scratch.adapter)
    result = await _l_bracket(scratch.adapter, t, **base)
    assert result["status"] == "success", result
    params = result["data"]["parameters"]
    evidence(f"parameters with {base}", params)
    assert params["bend_allowance_type"] == base.get("bend_calculation", "k_factor")
    assert params[value_key] == pytest.approx(base[value_key])

    flat = await _flat_length(t)
    evidence(f"flat length with {base} (mm)", flat)
    assert flat == pytest.approx(flat_mm, abs=0.01)


@pytest.mark.asyncio
async def test_bend_table(scratch):
    """SOLIDWORKS' metric sample bend table drives the bend (73.00 mm flat, SW 2025)."""
    if not os.path.exists(_METRIC_BTL):
        pytest.skip("SOLIDWORKS' metric sample bend table is not installed")
    t = await _all_tools(scratch.adapter)
    result = await _l_bracket(
        scratch.adapter, t, bend_calculation="bend_table", bend_table_path=_METRIC_BTL
    )
    assert result["status"] == "success", result
    evidence(
        "parameters with the metric sample bend table", result["data"]["parameters"]
    )
    assert (
        result["data"]["parameters"]["bend_table_path"].lower() == _METRIC_BTL.lower()
    )
    flat = await _flat_length(t)
    evidence("flat length with the metric sample bend table (mm)", flat)
    assert flat == pytest.approx(73.0, abs=0.01)


@pytest.mark.asyncio
async def test_change_the_bend_calculation_then_add_a_flange(scratch):
    """K 0.4 -> bend deduction 3.5 moves the flat to 76.5; a new flange follows it."""
    t = await _all_tools(scratch.adapter)
    assert (await _l_bracket(scratch.adapter, t, k_factor=0.4))["status"] == "success"
    assert await _flat_length(t) == pytest.approx(72 + math.pi / 2 * 2.8, abs=0.01)

    changed = await t["set_sheet_metal_bend_parameters"](
        {"bend_calculation": "bend_deduction", "bend_deduction_mm": 3.5}
    )
    evidence("set_sheet_metal_bend_parameters BD 3.5", changed)
    assert changed["status"] == "success", changed
    assert changed["data"]["bends_changed"] == 1
    assert changed["data"]["parameters"]["bend_deduction_mm"] == pytest.approx(3.5)
    flat = await _flat_length(t)
    evidence("flat length after the change (mm)", flat)
    assert flat == pytest.approx(76.5, abs=0.01)

    flange = await t["add_edge_flange"](
        {"edge_points_mm": [[50, 0, 10]], "length_mm": 15}
    )
    assert flange["status"] == "success", flange
    flat = await _flat_length(t)
    evidence("flat length with a 15 mm flange added (mm)", flat)
    # Outer legs 30 + 50 + 15, two bends of 3.5 deduction each.
    assert flat == pytest.approx(95 - 7, abs=0.01)


@pytest.mark.asyncio
async def test_gauge_table(scratch):
    """Gauge 14 of the aluminium sample is 2 mm, R2, K 0.5; an unknown gauge is refused."""
    if not os.path.exists(_ALU_GAUGES):
        pytest.skip("SOLIDWORKS' aluminium sample gauge table is not installed")
    t = await _all_tools(scratch.adapter)
    unknown = await _l_bracket(
        scratch.adapter, t, gauge_table_path=_ALU_GAUGES, gauge="Gauge 99"
    )
    evidence("create_base_flange Gauge 99", unknown)
    assert unknown["status"] == "error"
    assert "it lists Gauge 10, Gauge 12" in unknown["message"]
    assert (await t["get_sheet_metal_parameters"]())[
        "status"
    ] == "error"  # nothing built
    await t["close_model"]({"save": False})

    result = await _l_bracket(
        scratch.adapter, t, gauge_table_path=_ALU_GAUGES, gauge="Gauge 14"
    )
    assert result["status"] == "success", result
    params = result["data"]["parameters"]
    evidence("Gauge 14 parameters", params)
    assert params["gauge"] == "Gauge 14"
    assert params["thickness_mm"] == pytest.approx(2.0)
    assert params["bend_radius_mm"] == pytest.approx(2.0)
    assert params["k_factor"] == pytest.approx(0.5)
    flat = await _flat_length(t)
    evidence("Gauge 14 flat length (mm)", flat)
    assert flat == pytest.approx(72 + math.pi / 2 * 3, abs=0.01)


# ---- faults the sheet metal benchmark run exposed (2026-11-11) ------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("one_feature", [False, True])
@pytest.mark.parametrize(
    ("angle", "height_mm"),
    # 15 mm to the outer virtual sharp on the 2 mm plate (z from -2):
    # 15 sin(a) + t cos(a) rises above z = -2, plus the plate (probed SW 2025).
    [(45.0, 12.0208), (120.0, 12.9904)],
)
async def test_flanges_at_other_angles_measure_to_the_outer_sharp(
    scratch, angle, height_mm, one_feature
):
    """Two flanges at 45 / 120 degrees, separate or one feature, reach the same
    height (one feature measured to the inner sharp before 2026-11-12)."""
    t = await _all_tools(scratch.adapter)
    await _plate(scratch.adapter, t)
    flange = await t["add_edge_flange"](
        {
            "edge_points_mm": [[0, 20, 0], [0, -20, 0]],
            "length_mm": 15,
            "angle_deg": angle,
            "one_feature": one_feature,
        }
    )
    evidence(f"add_edge_flange {angle} deg, one_feature={one_feature}", flange)
    assert flange["status"] == "success", flange
    size = (await t["verify_model"]({}))["measured"]["bounding_box_mm"]["size"]
    evidence("bounding box (mm)", size)
    assert size[2] == pytest.approx(height_mm, abs=0.01)


async def _top_feature_names(adapter: Any) -> list[str]:
    result = adapter._handle_com_operation(
        "tree", lambda: [str(f.Name) for f in adapter._sm_top_features()]
    )
    assert result.is_success, result.error
    return result.data


@pytest.mark.asyncio
async def test_flange_failing_on_a_later_edge_leaves_the_part_as_it_was(scratch):
    """A flange call that fails part-way removes the flanges it already built."""
    adapter = scratch.adapter
    t = await _all_tools(adapter)
    await _plate(adapter, t)
    before = await _top_feature_names(adapter)

    # The second point names the same edge, which the first flange used up.
    # Both points resolve up front; the first flange is built, then the second
    # point's look-up fails, so the first flange must be removed again.
    failed = await t["add_edge_flange"](
        {"edge_points_mm": [[0, 20, 0], [0, 20, 0]], "length_mm": 15}
    )
    evidence("add_edge_flange on one edge twice", failed)
    assert failed["status"] == "error", failed

    after = await _top_feature_names(adapter)
    evidence("top-level features before / after", {"before": before, "after": after})
    assert after == before
    assert (await t["get_sheet_metal_parameters"]())["data"]["bend_count"] == 0


@pytest.mark.asyncio
async def test_mass_properties_of_a_rolled_back_part(scratch):
    """No solid body: the error says why and how to roll the tree forward."""
    adapter = scratch.adapter
    t = await _all_tools(adapter)
    await _plate(adapter, t)

    def _roll(where: int, name: str) -> Any:
        manager = adapter.currentModel.FeatureManager
        from solidworks_mcp.adapters.solidworks.sheet_metal import _flag

        return _flag(manager, "EditRollback").EditRollback(where, name)

    # swMoveRollbackBarToBeforeFeature = 3, swMoveRollbackBarToEnd = 1
    assert adapter._handle_com_operation("rb", _roll, 3, "Base-Flange1").data
    rolled = await t["get_mass_properties"]()
    evidence("get_mass_properties rolled back", rolled)
    assert rolled["status"] == "error"
    assert rolled["error_type"] == "no_solid_body"
    assert 'EditRollback(1, "")' in rolled["hint"]

    assert adapter._handle_com_operation("fw", _roll, 1, "").data
    mass = await t["get_mass_properties"]()
    assert mass["status"] == "success", mass
    volume = mass["mass_properties"]["volume"]["value"]
    assert volume == pytest.approx(_PLATE_MM3, rel=1e-3)
