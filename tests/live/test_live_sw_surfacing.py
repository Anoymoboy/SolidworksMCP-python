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


# ---- phase 2: knit, fill, thicken, trim, untrim, extend, offset ----------------------


def _boxes(adapter: Any) -> dict[str, list[float]]:
    """Each surface body's bounding box [x0, y0, z0, x1, y1, z1] in mm."""
    from solidworks_mcp.adapters.solidworks.surfacing import _flag

    def _read() -> dict[str, list[float]]:
        bodies = _flag(adapter.currentModel, "GetBodies2").GetBodies2(1, False) or ()
        return {
            b.Name: [round(v * 1000, 2) for v in _flag(b, "GetBodyBox").GetBodyBox()]
            for b in bodies
        }

    result = adapter._handle_com_operation("read_surface_boxes", _read)
    assert result.is_success, result.error
    return result.data


async def _square_and_wall(adapter: Any, tools: dict[str, Any]) -> None:
    """A 100 mm square on Top, crossed by a 60 x 60 wall at x = 0."""
    assert (await adapter.create_part()).is_success
    await _sketch(adapter, "Top", lambda: adapter.add_rectangle(-50, -50, 50, 50))
    await _sketch(adapter, "Front", lambda: adapter.add_line(0, -30, 0, 30))
    _ok(await tools["create_planar_surface"]({"sketch_name": "Sketch1"}))
    _ok(
        await tools["create_extruded_surface"](
            {"sketch_name": "Sketch2", "depth_mm": 60, "end_condition": "mid_plane"}
        )
    )


@pytest.mark.asyncio
async def test_knit_fill_and_knit_into_a_solid(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    await _sketch(adapter, "Top", lambda: adapter.add_rectangle(0, 0, 20, 20))
    _ok(
        await tools["create_extruded_surface"](
            {"sketch_name": "Sketch1", "depth_mm": 20}
        )
    )
    _ok(await tools["create_planar_surface"]({"sketch_name": "Sketch1"}))

    knit = _ok(
        await tools["knit_surfaces"](
            {"surface_names": ["Surface-Extrude1", "Surface-Plane1"]}
        )
    )
    fill = _ok(
        await tools["create_filled_surface"](
            {
                "edge_points_mm": [
                    [10, 20, 0],
                    [20, 20, -10],
                    [10, 20, -20],
                    [0, 20, -10],
                ]
            }
        )
    )
    solid = _ok(
        await tools["knit_surfaces"](
            {"surface_names": ["Surface-Knit1", "Surface-Fill1"], "create_solid": True}
        )
    )
    _look(adapter)
    evidence(
        "open box, top patch, closed box",
        [knit["new_surface_bodies"], _area(fill), solid["solid_bodies"]],
    )
    (box,) = knit["new_surface_bodies"]
    assert (box["face_count"], box["area_mm2"], box["open_edge_count"]) == (5, 2000, 4)
    assert _area(fill) == pytest.approx(400, abs=0.01)
    assert solid["solid_bodies"] == [{"name": "Surface-Knit2", "volume_mm3": 8000.0}]
    assert solid["surface_bodies"] == []


@pytest.mark.asyncio
async def test_thicken_a_surface(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success
    await _sketch(adapter, "Front", lambda: adapter.add_arc(0, 0, -40, 0, 40, 0))
    _ok(
        await tools["create_extruded_surface"](
            {"sketch_name": "Sketch1", "depth_mm": 50}
        )
    )

    thick = _ok(
        await tools["thicken_surface"](
            {"surface_name": "Surface-Extrude1", "thickness_mm": 2}
        )
    )
    _look(adapter)
    evidence("2 mm thicken of the r40 arc surface", thick["solid_bodies"])
    # Outward: half an annulus 40..42 mm, 50 mm long.
    expected = math.pi / 2 * (42**2 - 40**2) * 50
    assert thick["solid_bodies"][0]["volume_mm3"] == pytest.approx(expected, abs=0.1)


@pytest.mark.asyncio
async def test_trim_keep_remove_mutual_and_by_plane(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)

    await _square_and_wall(adapter, tools)
    keep = _ok(
        await tools["trim_surface"](
            {"pieces_mm": [[25, 0, 10]], "trim_tool": "Surface-Extrude1"}
        )
    )
    kept_box = _boxes(adapter)["Surface-Trim1"]
    _look(adapter)
    evidence("kept the half at x = 25", [_area(keep), kept_box])
    assert _area(keep) == pytest.approx(5000, abs=0.01)
    assert kept_box[0] == pytest.approx(0, abs=0.01) and kept_box[3] == 50

    await _square_and_wall(adapter, tools)
    _ok(
        await tools["trim_surface"](
            {
                "pieces_mm": [[25, 0, 10]],
                "trim_tool": "Surface-Extrude1",
                "keep_pieces": False,
            }
        )
    )
    assert _boxes(adapter)["Surface-Trim1"][3] == pytest.approx(0, abs=0.01)

    await _square_and_wall(adapter, tools)
    mutual = _ok(
        await tools["trim_surface"](
            {
                "pieces_mm": [[25, 0, 10], [0, 15, 10]],
                "mutual_surfaces": ["Surface-Plane1", "Surface-Extrude1"],
            }
        )
    )
    _look(adapter)
    evidence(
        "mutual trim: half the square plus the wall above it",
        mutual["new_surface_bodies"],
    )
    assert _area(mutual) == pytest.approx(5000 + 30 * 60, abs=0.01)

    plane = await tools["trim_surface"](
        {"pieces_mm": [[25, 5, 10]], "trim_tool": "Right Plane"}
    )
    assert plane["status"] == "error"
    assert "No face passes through [25, 5, 10]" in plane["message"]


@pytest.mark.asyncio
async def test_untrim_extend_and_offset(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part()).is_success

    async def _plate() -> None:
        await adapter.add_rectangle(0, 0, 40, 30)
        await adapter.add_circle(20, 15, 5)

    await _sketch(adapter, "Top", _plate)
    _ok(await tools["create_planar_surface"]({"sketch_name": "Sketch1"}))
    untrim = _ok(
        await tools["untrim_surface"](
            {"face_point_mm": [5, 0, -5], "edges": "internal"}
        )
    )
    extend = _ok(
        await tools["extend_surface"](
            {"distance_mm": 10, "edge_points_mm": [[40, 0, -15]]}
        )
    )
    offset = _ok(
        await tools["offset_surface"](
            {"face_points_mm": [[20, 0, -15]], "distance_mm": 5}
        )
    )
    _look(adapter)
    evidence(
        "hole closed, one edge out 10 mm, offset 5 mm",
        [_area(untrim), _area(extend), _area(offset)],
    )
    assert _area(untrim) == pytest.approx(1200, abs=0.01)
    assert _area(extend) == pytest.approx(1500, abs=0.01)
    assert _area(offset) == pytest.approx(1500, abs=0.01)
    assert _boxes(adapter)["Surface-Offset1"][1] == pytest.approx(5, abs=0.01)


# ---- phase 3: move face, delete face, fillets, cut with surface ----------------------


async def _block(adapter: Any) -> None:
    """A 40 x 30 x 20 mm block: top face at y = 20."""
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part()).is_success
    await _sketch(adapter, "Top", lambda: adapter.add_rectangle(0, 0, 40, 30))
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success


def _volume(data: dict[str, Any]) -> float:
    (solid,) = data["solid_bodies"]
    return solid["volume_mm3"]


@pytest.mark.asyncio
async def test_move_face_offset_translate_rotate(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)

    volumes = []
    for args in (
        {"move_type": "offset", "distance_mm": 5},
        {"move_type": "translate", "translate_mm": [5, 0, 0]},
        {"move_type": "rotate", "origin_mm": [40, 0, 0], "angles_deg": [0, 0, 10]},
    ):
        await _block(adapter)
        face = [20, 20, -15] if args["move_type"] == "offset" else [40, 10, -15]
        volumes.append(
            _volume(_ok(await tools["move_face"]({"face_points_mm": [face], **args})))
        )
    _look(adapter)
    evidence("top up 5 mm, end out 5 mm, end turned 10°", volumes)
    assert volumes[0] == pytest.approx(40 * 30 * 25, abs=0.01)
    assert volumes[1] == pytest.approx(45 * 30 * 20, abs=0.01)
    # The end leans 10° about its bottom edge: the block loses a wedge.
    assert volumes[2] == pytest.approx(
        24000 - 0.5 * 20 * 20 * math.tan(math.radians(10)) * 30, abs=1
    )


@pytest.mark.asyncio
async def test_delete_face_and_patch_a_fillet(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)

    await _block(adapter)
    opened = _ok(await tools["delete_face"]({"face_points_mm": [[20, 20, -15]]}))
    assert opened["solid_bodies"] == []
    (shell,) = opened["new_surface_bodies"]
    assert (shell["face_count"], shell["area_mm2"]) == (5, 4000)

    await _block(adapter)
    assert (await adapter.add_fillet(5, ["0.04,0.02,-0.015"])).is_success
    corner = [35 + 5 * math.cos(math.pi / 4), 15 + 5 * math.sin(math.pi / 4), -15]
    patched = _ok(
        await tools["delete_face"](
            {"face_points_mm": [corner], "mode": "delete_and_patch"}
        )
    )
    _look(adapter)
    evidence(
        "open box from the block; fillet removed, sharp corner back",
        [shell, _volume(patched)],
    )
    assert _volume(patched) == pytest.approx(24000, abs=0.01)


@pytest.mark.asyncio
async def test_surface_fillets_edge_and_face(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)

    assert (await adapter.create_part()).is_success

    async def _l_shape() -> None:
        await adapter.add_line(0, 0, 40, 0)
        await adapter.add_line(40, 0, 40, 30)

    await _sketch(adapter, "Front", _l_shape)
    _ok(
        await tools["create_extruded_surface"](
            {"sketch_name": "Sketch1", "depth_mm": 30}
        )
    )
    edge = _ok(
        await tools["add_surface_fillet"](
            {"radius_mm": 5, "edge_points_mm": [[40, 0, 15]]}
        )
    )
    # 2100 mm², less 2 x 5 mm strips, plus a quarter round r5 x 30 mm.
    assert _area(edge) == pytest.approx(2100 - 300 + math.pi / 2 * 5 * 30, abs=0.01)

    areas = []
    for side in ([35, 3, 0], [25, 3, 0]):
        assert (await adapter.create_part()).is_success
        await _sketch(adapter, "Top", lambda: adapter.add_rectangle(0, -20, 40, 20))
        await _sketch(adapter, "Front", lambda: adapter.add_line(30, 0, 30, 30))
        _ok(await tools["create_planar_surface"]({"sketch_name": "Sketch1"}))
        _ok(
            await tools["create_extruded_surface"](
                {"sketch_name": "Sketch2", "depth_mm": 40, "end_condition": "mid_plane"}
            )
        )
        face = _ok(
            await tools["add_surface_fillet"](
                {
                    "radius_mm": 5,
                    "face1_points_mm": [[10, 0, 10]],
                    "face2_points_mm": [[30, 15, 10]],
                    "side_point_mm": side,
                }
            )
        )
        areas.append(_area(face))
        box = _boxes(adapter)["Fillet1"]
        # The fillet sits on the side point's side of the wall (x = 30).
        assert (box[0] >= 29.99) == (side[0] > 30), box
    _look(adapter)
    evidence(
        "edge fillet; face fillet on the +x side, then the -x side",
        [_area(edge), *areas],
    )
    # Wall 30 x 40 less 5 mm, the floor on that side less 5 mm, plus the round.
    rounded = math.pi / 2 * 5 * 40
    assert areas[0] == pytest.approx(25 * 40 + 5 * 40 + rounded, abs=0.01)
    assert areas[1] == pytest.approx(25 * 40 + 25 * 40 + rounded, abs=0.01)


@pytest.mark.asyncio
async def test_cut_with_surface(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)

    await _block(adapter)
    await _sketch(adapter, "Front", lambda: adapter.add_line(-10, 10, 50, 10))
    _ok(
        await tools["create_extruded_surface"](
            {"sketch_name": "Sketch2", "depth_mm": 60, "end_condition": "mid_plane"}
        )
    )
    cut = _ok(await tools["cut_with_surface"]({"surface_name": "Surface-Extrude1"}))
    _look(adapter)
    evidence("block cut at y = 10 by a surface", cut["solid_bodies"])
    assert _volume(cut) == pytest.approx(12000, abs=0.01)
