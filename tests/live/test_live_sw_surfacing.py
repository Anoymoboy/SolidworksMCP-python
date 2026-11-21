"""Real-SolidWorks checks for surfacing: surfaces from sketches, 3D curves.

Areas are checked against hand calculations: an arc of radius 40 mm
extruded 50 mm is pi*40*50 = 6283.19 mm²; a 30 mm line extruded 40 mm is
1200 mm². Measured on SW 2025, 2026-11-21.

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.evidence import evidence


async def _tools(adapter: Any) -> dict[str, Any]:
    """Register the surfacing and sketching tools against ``adapter``."""
    from fastmcp import FastMCP

    from solidworks_mcp.tools.sketching import register_sketching_tools
    from solidworks_mcp.tools.surfacing import register_surfacing_tools
    from solidworks_mcp.tools.weldments import register_weldment_tools

    mcp = FastMCP("surfacing-live")
    await register_surfacing_tools(mcp, adapter, {})
    await register_sketching_tools(mcp, adapter, {})
    await register_weldment_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


def _ok(result: dict[str, Any]) -> dict[str, Any]:
    assert result["status"] == "success", result
    return result["data"]


def _area(data: dict[str, Any]) -> float:
    (body,) = data["new_surface_bodies"]
    return body["area_mm2"]


def _look(adapter: Any) -> None:
    """Isometric, zoomed to fit, so a demo frame shows the whole part.

    Staging for the recording, not a tool call: an agent does not need it.
    """
    model = adapter.currentModel
    adapter._attempt(lambda: model.ShowNamedView2("", 7), default=None)
    adapter._zoom_to_fit(model)


async def _sketch(adapter: Any, plane: str, draw) -> None:  # noqa: ANN001
    assert (await adapter.create_sketch(plane)).is_success
    await draw()
    assert (await adapter.exit_sketch()).is_success


@pytest.mark.asyncio
async def test_extruded_surfaces_one_way_mid_plane_and_both_ways(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    await _sketch(adapter, "Front", lambda: adapter.add_arc(0, 0, -40, 0, 40, 0))
    await _sketch(adapter, "Right", lambda: adapter.add_line(-100, 0, -100, 30))
    await _sketch(adapter, "Right", lambda: adapter.add_line(100, 0, 100, 30))

    arc = _ok(
        await tools["create_extruded_surface"](
            {"sketch_name": "Sketch1", "depth_mm": 50}
        )
    )
    mid = _ok(
        await tools["create_extruded_surface"](
            {"sketch_name": "Sketch2", "depth_mm": 40, "end_condition": "mid_plane"}
        )
    )
    both = _ok(
        await tools["create_extruded_surface"](
            {"sketch_name": "Sketch3", "depth_mm": 20, "depth2_mm": 10}
        )
    )
    _look(adapter)
    evidence("extruded surfaces", [arc["new_surface_bodies"], _area(mid), _area(both)])
    assert arc["feature"] == "Surface-Extrude1"
    assert _area(arc) == pytest.approx(math.pi * 40 * 50, abs=0.1)
    assert arc["new_surface_bodies"][0]["open_edge_count"] == 4
    assert _area(mid) == pytest.approx(1200, abs=0.01)
    assert _area(both) == pytest.approx(900, abs=0.01)

    listed = _ok(await tools["list_surface_bodies"]({}))
    assert listed["count"] == 3
    assert listed["total_area_mm2"] == pytest.approx(6283.19 + 2100, abs=0.1)


@pytest.mark.asyncio
async def test_revolved_and_planar_surfaces(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success

    async def _profile() -> None:
        await adapter.add_centerline(0, -10, 0, 50)
        await adapter.add_line(20, 0, 20, 30)

    await _sketch(adapter, "Front", _profile)
    await _sketch(adapter, "Top", lambda: adapter.add_rectangle(50, 50, 90, 80))

    cylinder = _ok(await tools["create_revolved_surface"]({"sketch_name": "Sketch1"}))
    plate = _ok(await tools["create_planar_surface"]({"sketch_name": "Sketch2"}))
    cap = _ok(await tools["create_planar_surface"]({"edge_points_mm": [[20, 0, 0]]}))
    _look(adapter)
    evidence("revolved, planar, cap", [_area(cylinder), _area(plate), _area(cap)])
    assert _area(cylinder) == pytest.approx(2 * math.pi * 20 * 30, abs=0.1)
    assert _area(plate) == pytest.approx(1200, abs=0.01)
    assert _area(cap) == pytest.approx(math.pi * 20**2, abs=0.1)

    await _sketch(adapter, "Front", lambda: adapter.add_line(0, 0, 40, 0))
    open_sketch = await tools["create_planar_surface"]({"sketch_name": "Sketch3"})
    assert open_sketch["status"] == "error"
    assert "built no planar surface" in open_sketch["message"]


@pytest.mark.asyncio
async def test_swept_surface(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    await _sketch(adapter, "Top", lambda: adapter.add_line(0, 0, 0, -60))
    await _sketch(adapter, "Front", lambda: adapter.add_arc(0, 0, -10, 0, 10, 0))

    swept = _ok(
        await tools["create_swept_surface"]({"profile": "Sketch2", "path": "Sketch1"})
    )
    _look(adapter)
    evidence("swept surface", swept["new_surface_bodies"])
    assert _area(swept) == pytest.approx(math.pi * 10 * 60, abs=0.1)


@pytest.mark.asyncio
async def test_3d_splines_boundary_and_lofted_surfaces(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    for z, bulge in ((0, 10), (50, -10)):
        _ok(await tools["create_3d_sketch"]({}))
        spline = await tools["add_spline"](
            {
                "points": [
                    {"x": 0, "y": 0, "z": z},
                    {"x": 25, "y": bulge, "z": z},
                    {"x": 50, "y": 0, "z": z},
                ]
            }
        )
        assert spline["status"] == "success", spline
        assert (await adapter.exit_sketch()).is_success

    boundary = _ok(
        await tools["create_boundary_surface"](
            {"direction1": ["3DSketch1", "3DSketch2"]}
        )
    )
    loft = _ok(
        await tools["create_lofted_surface"]({"profiles": ["3DSketch1", "3DSketch2"]})
    )
    _look(adapter)
    evidence("boundary and loft", [boundary["new_surface_bodies"], _area(loft)])
    assert boundary["feature"] == "Boundary-Surface1"
    # Two splines 50 mm apart, each ~54 mm long: a ruled-like sheet.
    assert _area(boundary) == pytest.approx(2686.57, abs=1)
    assert _area(loft) == pytest.approx(_area(boundary), abs=1)


@pytest.mark.asyncio
async def test_3d_curves(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success

    curve = _ok(
        await tools["create_curve_through_points"](
            {"points_mm": [[0, 0, 0], [20, 30, 10], [40, 0, 20], [60, 30, 30]]}
        )
    )
    _ok(await tools["create_3d_sketch"]({}))
    for start, end in (([0, 0, 100], [50, 0, 100]), ([50, 0, 100], [50, 40, 120])):
        _ok(await tools["add_3d_line"]({"start_mm": start, "end_mm": end}))
    assert (await adapter.exit_sketch()).is_success
    composite = _ok(
        await tools["create_composite_curve"]({"sketch_names": ["3DSketch1"]})
    )
    await _sketch(adapter, "Top", lambda: adapter.add_circle(0, 0, 10))
    helix = _ok(
        await tools["create_helix"](
            {
                "sketch_name": "Sketch1",
                "defined_by": "height_and_pitch",
                "height_mm": 50,
                "pitch_mm": 10,
            }
        )
    )
    await _sketch(adapter, "Top", lambda: adapter.add_line(0, 0, 50, -50))
    await _sketch(adapter, "Front", lambda: adapter.add_arc(25, -40, 0, 0, 50, 0))
    projected = _ok(
        await tools["create_projected_curve"](
            {"sketch_name": "Sketch2", "onto_sketch": "Sketch3"}
        )
    )
    _look(adapter)
    evidence(
        "curves",
        [
            (d["feature"], d["feature_type"])
            for d in (curve, composite, helix, projected)
        ],
    )
    assert (curve["feature"], curve["feature_type"]) == ("Curve1", "CurveInFile")
    assert composite["feature_type"] == "CompositeCurve"
    assert helix["feature_type"] == "Helix" and helix["revolutions"] == 5
    assert projected["feature_type"] == "RefCurve"

    missing = await tools["create_extruded_surface"](
        {"sketch_name": "Sketch99", "depth_mm": 10}
    )
    assert "No feature named 'Sketch99'" in missing["message"]
