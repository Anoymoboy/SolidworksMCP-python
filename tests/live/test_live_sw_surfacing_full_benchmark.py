"""Real-SolidWorks checks for the full surfacing benchmark gaps, and an benchmark replay.

The first tests build their own parts. The replay works the full surfacing benchmark
benchmark's questions that the tools can now do, with the tools alone, and checks
the answers found on 2026-11-23 (Q3 333.78 mm², Q9 102,330-102,340 mm²,
Q10 458.00 g, Q11 V1 85,499.85 mm³ at B = 67, Q13 14,988 mm²); Q14 checks
that end conditions are refused. It needs the benchmark's parts: set
``SOLIDWORKS_MCP_SURFACING_BENCHMARK_DIR`` to the folder holding ``Part-A1001.SLDPRT``
and the others (default ``~/Documents/SolidWorks/surfacing benchmark``); each question
is skipped without its part. Parts are copied, never opened in place.

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
import os
import shutil
from pathlib import Path
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_surfacing import _look, _ok, _sketch
from tests.live.test_live_sw_surfacing_benchmark_gaps import _all_tools


async def _with_sketching(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.analysis import register_analysis_tools
    from solidworks_mcp.tools.engineering_data import register_engineering_data_tools

    tools = await _all_tools(adapter)  # surfacing, sketching, modeling
    mcp = FastMCP("surfacing-full-benchmark-live")
    await register_engineering_data_tools(mcp, adapter, {})
    await register_analysis_tools(mcp, adapter, {})
    tools.update({t.name: t.fn for t in await mcp.list_tools()})
    return tools


def _done(result: dict[str, Any]) -> dict[str, Any]:
    """A non-surfacing tool's whole result (it has no ``data`` key)."""
    assert result["status"] == "success", result
    return result


# ---- sketches -----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_arc_direction_ellipse_angle_and_sketch_geometry(scratch):
    adapter = scratch.adapter
    tools = await _with_sketching(adapter)
    assert (await adapter.create_part()).is_success
    _done(await tools["create_sketch"]({"plane": "Front"}))
    _done(
        await tools["add_arc"](
            {
                "center_x": 0,
                "center_y": 0,
                "start_x": 10,
                "start_y": 0,
                "end_x": 0,
                "end_y": 10,
                "direction": "clockwise",
            }
        )
    )
    _done(
        await tools["add_ellipse"](
            {
                "center_x": 50,
                "center_y": 0,
                "major_axis": 15,
                "minor_axis": 10,
                "angle_deg": 90,
            }
        )
    )
    _done(await tools["exit_sketch"]())
    name = adapter._last_sketch_name

    sketch = _ok(await tools["get_sketch_geometry"]({"sketch_name": name}))
    _look(adapter)
    evidence("sketch geometry", sketch)
    kinds = {s["kind"]: s for s in sketch["segments"]}
    arc, ellipse = kinds["arc"], kinds["ellipse"]
    # clockwise from (10, 0) to (0, 10) is the 270 degree side
    assert arc["length_mm"] == pytest.approx(1.5 * math.pi * 10, abs=0.01)
    assert arc["radius_mm"] == pytest.approx(10, abs=1e-3)
    assert ellipse["major_point"]["sketch_mm"] == pytest.approx([50, 7.5], abs=1e-3)
    assert ellipse["minor_point"]["sketch_mm"][1] == pytest.approx(0, abs=1e-3)


# ---- ruled surface and delete hole --------------------------------------------------


@pytest.mark.asyncio
async def test_ruled_surface_and_delete_hole(scratch):
    adapter = scratch.adapter
    tools = await _with_sketching(adapter)
    assert (await adapter.create_part()).is_success

    async def _plate() -> None:
        await adapter.add_rectangle(0, 0, 100, 50)
        await adapter.add_circle(50, 25, 10)

    await _sketch(adapter, "Top", _plate)
    plate = _ok(await tools["create_planar_surface"]({"sketch_name": "Sketch1"}))
    assert plate["new_surface_bodies"][0]["area_mm2"] == pytest.approx(
        5000 - math.pi * 100, abs=0.05
    )

    edges = _ok(await tools["list_edges"]({"open_only": True}))
    circle = next(e for e in edges["edges"] if e["curve"] == "circle")
    closed = _ok(await tools["delete_hole"]({"edge_points_mm": [circle["mid_mm"]]}))
    assert closed["new_surface_bodies"][0]["area_mm2"] == pytest.approx(5000, abs=0.05)

    # a 30 degree band, 10 mm long, off the plate's 100 mm edge at z = 0
    ruled = _ok(
        await tools["create_ruled_surface"](
            {
                "edge_points_mm": [[50, 0, 0]],
                "ruled_type": "tapered_to_vector",
                "distance_mm": 10,
                "reference_plane": "Top Plane",
                "angle_deg": 30,
            }
        )
    )
    band = ruled["new_surface_bodies"][0]
    far = _ok(await tools["list_edges"]({"body": band["name"]}))
    _look(adapter)
    evidence("ruled band and closed hole", [closed, ruled, far])
    assert band["area_mm2"] == pytest.approx(1000, abs=0.5)
    ys = sorted({round(e["mid_mm"][1], 2) for e in far["edges"] if e["length_mm"] > 50})
    assert ys[0] == pytest.approx(0, abs=0.01)
    assert abs(ys[-1]) == pytest.approx(10 * math.cos(math.radians(30)), abs=0.05)


# ---- cavity volume ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_cavity_volume_of_a_shelled_box(scratch):
    from solidworks_mcp.adapters.solidworks.features import _select_edge_by_coord

    adapter = scratch.adapter
    tools = await _with_sketching(adapter)
    assert (await adapter.create_part()).is_success
    await _sketch(adapter, "Top", lambda: adapter.add_rectangle(-50, -50, 50, 50))
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_extrusion(ExtrusionParameters(depth=100))).is_success
    model = adapter.currentModel
    model.ClearSelection2(True)
    assert _select_edge_by_coord(adapter, 0.0, 0.1, 0.0, False, 0, "FACE")
    from solidworks_mcp.adapters.solidworks.weldments import _flag

    _flag(model, "InsertFeatureShell").InsertFeatureShell(0.005, False)

    cavity = _ok(await tools["measure_cavity_volume"]({"level_mm": 50}))
    evidence("cavity of a 100 mm box shelled 5 mm, open top", cavity)
    assert cavity["total_mm3"] == pytest.approx(90 * 90 * 95, rel=1e-4)
    assert cavity["below_mm3"] == pytest.approx(90 * 90 * 45, rel=1e-4)


# ---- boundary and fill --------------------------------------------------------------


@pytest.mark.asyncio
async def test_boundary_edge_curve_and_refused_conditions(scratch):
    adapter = scratch.adapter
    tools = await _with_sketching(adapter)
    assert (await adapter.create_part()).is_success
    await _sketch(adapter, "Top", lambda: adapter.add_rectangle(0, 0, 100, 50))
    _ok(await tools["create_planar_surface"]({"sketch_name": "Sketch1"}))
    plane = _done(
        await tools["create_reference_plane"]({"reference": "Top Plane", "offset": 30})
    )
    await _sketch(
        adapter, plane["plane"]["name"], lambda: adapter.add_line(0, -60, 100, -60)
    )

    refused = await tools["create_boundary_surface"](
        {"direction1": [[50, 0, 0], "Sketch2"], "end_conditions": ["curvature_to_face"]}
    )
    assert refused["status"] == "error"
    assert "set the condition in SOLIDWORKS" in refused["message"]

    built = _ok(
        await tools["create_boundary_surface"]({"direction1": [[50, 0, 0], "Sketch2"]})
    )
    wall = built["new_surface_bodies"][0]
    # from the plate's front edge (z 0, y 0) to the line 30 up and 60 back
    assert wall["area_mm2"] == pytest.approx(100 * math.hypot(30, 60), rel=1e-3)

    evidence("boundary from an edge and a sketch", built)


# ---- the benchmark replay ----------------------------------------------------------------

BENCHMARK_DIR = Path(
    os.environ.get(
        "SOLIDWORKS_MCP_SURFACING_BENCHMARK_DIR",
        Path.home() / "Documents" / "SolidWorks" / "surfacing benchmark",
    )
)


def _benchmark_part(tmp_path: Path, name: str) -> str:
    source = BENCHMARK_DIR / name
    if not source.exists():
        pytest.skip(f"surfacing benchmark part {name} not found in {BENCHMARK_DIR}")
    copy = tmp_path / f"replay_{name}"
    shutil.copy(source, copy)
    return str(copy)


async def _open(tools: dict[str, Any], path: str) -> None:
    _done(await tools["open_model"]({"file_path": path}))


@pytest.mark.asyncio
async def test_replay_q3_delete_hole(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _with_sketching(adapter)
    await _open(tools, _benchmark_part(tmp_path, "Part-A1001.SLDPRT"))
    _done(await tools["delete_feature"]({"name": "Surface-Imported3"}))
    closed = _ok(
        await tools["delete_hole"](
            {
                "edge_points_mm": [
                    [127.999, 0.5639, -32.2778],
                    [120.0016, 0.7677, -32.2809],
                ]
            }
        )
    )
    evidence("surfacing benchmark Q3", closed)
    (pad,) = closed["new_surface_bodies"]
    assert pad["face_count"] == 2
    assert pad["area_mm2"] == pytest.approx(333.78, abs=0.01)


@pytest.mark.asyncio
async def test_replay_q9_tapered_flange(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _with_sketching(adapter)
    await _open(tools, _benchmark_part(tmp_path, "Part-C1001.SLDPRT"))
    _ok(
        await tools["create_ruled_surface"](
            {
                "edge_points_mm": [[169.3188, 247.5004, 1.6803]],
                "ruled_type": "tapered_to_vector",
                "distance_mm": 70,
                "reference_plane": "Top Plane",
                "angle_deg": 30,
                "flip": True,
            }
        )
    )
    trimmed = _ok(
        await tools["trim_surface"](
            {"trim_tool": "Surface-Imported1", "pieces_mm": [[171.82, 243.17, 1.67]]}
        )
    )
    evidence("surfacing benchmark Q9", trimmed)
    area = trimmed["new_surface_bodies"][0]["area_mm2"]
    assert 102_330 <= area <= 102_340


@pytest.mark.asyncio
async def test_replay_q10_guided_solid_sweep(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _with_sketching(adapter)
    await _open(tools, _benchmark_part(tmp_path, "Part-D1001.SLDPRT"))
    _ok(
        await tools["create_projected_curve"](
            {"sketch_name": "Sketch3", "onto_sketch": "Sketch2"}
        )
    )
    plane = _done(
        await tools["create_reference_plane"]({"reference": "Front Plane", "offset": 4})
    )
    _done(await tools["create_sketch"]({"plane": plane["plane"]["name"]}))
    _done(
        await tools["add_ellipse"](
            {
                "center_x": -100,
                "center_y": 0,
                "major_axis": 15,
                "minor_axis": 10,
                "angle_deg": 90,
            }
        )
    )
    _done(await tools["exit_sketch"]())
    profile = adapter._last_sketch_name
    _done(
        await tools["create_sweep"](
            {"path": "Sketch2", "profile": profile, "guide_curves": ["Curve1"]}
        )
    )
    mass = _done(await tools["get_mass_properties"]({}))
    evidence("surfacing benchmark Q10", mass)
    grams = mass["mass_properties"]["mass"]["value"] * 1000
    assert grams == pytest.approx(458.00, abs=0.5)


@pytest.mark.asyncio
async def test_replay_q11_fill_line(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _with_sketching(adapter)
    await _open(tools, _benchmark_part(tmp_path, "Part-H1001.SLDPRT"))
    dims = _done(await tools["list_model_dimensions"]({}))
    names = [d["full_name"] for d in dims["data"]]
    assert names.count("B@Sketch1") == 1
    _done(await tools["set_dimension"]({"name": "B@Sketch1", "value": 67}))
    sketch = _ok(await tools["get_sketch_geometry"]({"sketch_name": "Sketch1"}))
    waist = next(
        s
        for s in sketch["segments"]
        if s["kind"] == "line"
        and abs(s["start"]["sketch_mm"][0] + 33.5) < 1e-3
        and abs(s["end"]["sketch_mm"][0] + 33.5) < 1e-3
    )
    level = max(waist["start"]["sketch_mm"][1], waist["end"]["sketch_mm"][1])
    cavity = _ok(await tools["measure_cavity_volume"]({"level_mm": level}))
    evidence("surfacing benchmark Q11", [level, cavity])
    assert 567_000 <= cavity["below_mm3"] <= 568_000
    assert cavity["above_mm3"] == pytest.approx(85_499.85, abs=1)


@pytest.mark.asyncio
async def test_replay_q13_and_q14_handle(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _with_sketching(adapter)
    await _open(tools, _benchmark_part(tmp_path, "Part-J1001v2.SLDPRT"))

    def _arcs(centre_y, lobe_dx, lobe_r, top_r, bottom_r):
        o = (31.0, centre_y)
        left = (
            31 - lobe_dx[0],
            centre_y + math.sqrt((top_r - lobe_r[0]) ** 2 - lobe_dx[0] ** 2),
        )
        right = (
            31 + lobe_dx[1],
            centre_y + math.sqrt((top_r - lobe_r[1]) ** 2 - lobe_dx[1] ** 2),
        )
        d = math.dist(left, right)
        rp, rq = bottom_r + lobe_r[0], bottom_r + lobe_r[1]
        a = (rp**2 - rq**2 + d**2) / (2 * d)
        h = math.sqrt(rp**2 - a**2)
        mx = left[0] + a * (right[0] - left[0]) / d
        my = left[1] + a * (right[1] - left[1]) / d
        ux, uy = -(right[1] - left[1]) / d, (right[0] - left[0]) / d
        c = min(
            [(mx + h * ux, my + h * uy), (mx - h * ux, my - h * uy)], key=lambda p: p[1]
        )

        def along(p, q, r):
            k = r / math.dist(p, q)
            return (p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k)

        tl, tr = along(o, left, top_r), along(o, right, top_r)
        bl, br = along(c, left, bottom_r), along(c, right, bottom_r)
        return [
            (o, tr, tl, "counterclockwise"),
            (left, tl, bl, "counterclockwise"),
            (c, bl, br, "clockwise"),
            (right, br, tr, "counterclockwise"),
        ]

    _done(await tools["create_sketch"]({"plane": "Front"}))
    for centre, start, end, direction in _arcs(170, (38, 35), (25, 26), 74, 120):
        _done(
            await tools["add_arc"](
                {
                    "center_x": centre[0],
                    "center_y": centre[1],
                    "start_x": start[0],
                    "start_y": start[1],
                    "end_x": end[0],
                    "end_y": end[1],
                    "direction": direction,
                }
            )
        )
    _done(await tools["exit_sketch"]())
    hole = adapter._last_sketch_name
    _ok(
        await tools["trim_surface"](
            {"trim_tool": hole, "pieces_mm": [[31, 200, 46.42]], "keep_pieces": False}
        )
    )
    faces = _ok(await tools["list_faces"]({"min_area_mm2": 10000}))
    handle = [f for f in faces["faces"] if abs(f["area_mm2"] - 14988.30) < 1]
    evidence("surfacing benchmark Q13", faces["faces"])
    assert handle, "the handle face is not 14,988 mm²"

    # a contact fill of the hole builds; the options the API cannot set are refused
    hole_edges = [
        [29.683, 181.0471, 60.2345],
        [-28.1674, 187.6344, 41.0582],
        [28.3851, 243.9537, 16.8857],
        [88.011, 189.0097, 37.0047],
    ]
    refused_fill = await tools["create_filled_surface"](
        {"edge_points_mm": hole_edges, "optimize_surface": True}
    )
    assert refused_fill["status"] == "error"
    contact = _ok(await tools["create_filled_surface"]({"edge_points_mm": hole_edges}))
    evidence("contact fill of the handle hole", contact)
    assert contact["new_surface_bodies"][0]["area_mm2"] == pytest.approx(
        8396.46, abs=0.05
    )

    _done(await tools["create_sketch"]({"plane": "Front"}))
    (top,) = _arcs(163, (30, 30), (13, 13), 65, 120)[:1]
    _done(
        await tools["add_arc"](
            {
                "center_x": top[0][0],
                "center_y": top[0][1],
                "start_x": top[1][0],
                "start_y": top[1][1],
                "end_x": top[2][0],
                "end_y": top[2][1],
            }
        )
    )
    _done(await tools["exit_sketch"]())
    arc = adapter._last_sketch_name
    refused = await tools["create_boundary_surface"](
        {
            "direction1": [[28.3851, 243.9537, 16.8857], arc],
            "end_conditions": ["curvature_to_face", "direction_vector"],
        }
    )
    assert refused["status"] == "error"
    assert "curvature_to_face" in refused["message"]
