"""Real-SolidWorks checks for the surfacing benchmark gaps, and the surfacing benchmark replay.

The first tests build their own parts. The last replays the four surfacing benchmark
sample benchmark questions with the tools alone and checks the confirmed answers
(Q1 2220.47 mm², Q2 B (352.16 mm² measured), Q3 3722.51 mm², Q4 176.11 g).
It needs the benchmark's part: set ``SOLIDWORKS_MCP_SURFACING_BENCHMARK_DIR`` to the folder
holding ``Imported_surface_and_sketch_picture.SLDPRT`` (default
``~/Documents/SolidWorks/SurfacingBenchmark/SampleBenchmark``); it is skipped
without it. The part is copied, never opened in place.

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
from tests.live.test_live_sw_surfacing import _look, _ok, _sketch, _tools

TAN3 = math.tan(math.radians(3))
TAN5 = math.tan(math.radians(5))


async def _all_tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.modeling import register_modeling_tools

    tools = await _tools(adapter)
    mcp = FastMCP("surfacing-benchmark-live")
    await register_modeling_tools(mcp, adapter, {})
    tools.update({t.name: t.fn for t in await mcp.list_tools()})
    return tools


def _ruled_area(rails: list[tuple[list[float], list[float]]]) -> float:
    """Area of the quads between consecutive (bottom, top) point pairs."""

    def tri(a, b, c) -> float:  # noqa: ANN001
        u = [b[i] - a[i] for i in range(3)]
        v = [c[i] - a[i] for i in range(3)]
        cross = [
            u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0],
        ]
        return 0.5 * math.sqrt(sum(x * x for x in cross))

    return sum(
        tri(b0, t0, t1) + tri(b0, t1, b1)
        for (b0, t0), (b1, t1) in zip(rails, rails[1:], strict=False)
    )


# ---- reads --------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_edges_and_faces_of_a_planar_surface(scratch):
    adapter = scratch.adapter
    tools = await _all_tools(adapter)
    assert (await adapter.create_part()).is_success
    await _sketch(adapter, "Top", lambda: adapter.add_rectangle(0, 0, 100, 50))
    _ok(await tools["create_planar_surface"]({"sketch_name": "Sketch1"}))

    edges = _ok(await tools["list_edges"]({"open_only": True, "samples": 3}))
    faces = _ok(await tools["list_faces"]({}))
    _look(adapter)
    evidence("planar surface edges and faces", [edges, faces["faces"]])
    assert edges["edge_count"] == 4
    assert sorted(round(e["length_mm"], 3) for e in edges["edges"]) == [
        50,
        50,
        100,
        100,
    ]
    for edge in edges["edges"]:
        assert edge["curve"] == "line" and edge["open"] is True
        assert edge["body_kind"] == "surface"
        # the middle sample is the midpoint, half way between the ends
        middle = [
            (a + b) / 2 for a, b in zip(edge["start_mm"], edge["end_mm"], strict=True)
        ]
        assert edge["samples_mm"][1] == pytest.approx(middle, abs=1e-3)
        assert edge["mid_mm"] == pytest.approx(middle, abs=1e-3)
    (face,) = faces["faces"]
    assert face["body_kind"] == "surface" and face["body"] == "Surface-Plane1"
    assert face["area_mm2"] == pytest.approx(5000, abs=0.01)


@pytest.mark.asyncio
async def test_trace_a_sketch_picture(scratch, tmp_path):
    from PIL import Image

    adapter = scratch.adapter
    tools = await _all_tools(adapter)
    image = Image.new("RGB", (200, 100), "white")
    for col in range(50, 150):
        for row in range(30, 80):
            image.putpixel((col, row), (0, 0, 0))
    picture = tmp_path / "block.png"
    image.save(picture)
    assert (await adapter.create_part()).is_success
    assert (await adapter.create_sketch("Front")).is_success
    manager = adapter.currentModel.SketchManager
    inserted = adapter._attempt(
        lambda: manager.InsertSketchPicture(str(picture)), default=None
    )
    assert inserted is not None, "InsertSketchPicture refused the image"
    assert (await adapter.exit_sketch()).is_success
    name = adapter._last_sketch_name

    bottom = _ok(await tools["trace_sketch_picture"]({"sketch_name": name}))
    left = _ok(
        await tools["trace_sketch_picture"](
            {"sketch_name": name, "side": "left", "max_points": 5}
        )
    )
    _look(adapter)
    evidence("traced picture", [bottom, left])
    step = bottom["mm_per_pixel"]
    assert bottom["pixels"] == [200, 100] and bottom["count"] == 60
    cols = [c for c, _r in bottom["pixel_points"]]
    assert min(cols) == 50 and max(cols) == 149
    assert {r for _c, r in bottom["pixel_points"]} == {79}
    xs = [p[0] for p in bottom["points_sketch_mm"]]
    ys = {round(p[1], 3) for p in bottom["points_sketch_mm"]}
    assert len(ys) == 1  # one straight line along the block's bottom
    assert max(xs) - min(xs) == pytest.approx(99 * step, rel=0.02)
    # a Front-plane sketch: part z is 0 and part x, y are the sketch's
    for (sx, sy), part in zip(
        bottom["points_sketch_mm"], bottom["points_mm"], strict=True
    ):
        assert part == pytest.approx([sx, sy, 0], abs=1e-3)
    assert [c for c, _r in left["pixel_points"]] == [50] * 5


# ---- builds -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_sweep_with_a_sketch_guide_and_an_edge_guide(scratch):
    """A wall hanging from a guide 0.4 mm in per mm up, over a wavy floor path.

    Path P(x) = (x, 0, 44 + 5 sin(pi x / 80)); the guide is
    P(x) + (10 + 15 x / 80) * (0, 1, -0.4), so with the profile kept parallel
    to its plane each section is a straight line from P(x) to the guide. The
    edge guide is the top edge of a loft between that guide and a copy 5 mm
    higher, and must give the same wall. Measured 1520.27 mm² against the
    ruled-surface sum 1520.30 mm².
    """
    adapter = scratch.adapter
    tools = await _all_tools(adapter)
    assert (await adapter.create_part()).is_success
    xs = [80 * i / 16 for i in range(17)]

    def floor(x: float) -> list[float]:
        return [x, 0.0, 44 + 5 * math.sin(math.pi * x / 80)]

    def guide(x: float, lift: float = 0.0) -> list[float]:
        p, s = floor(x), 10 + 15 * x / 80
        return [p[0], s + lift, p[2] - 0.4 * s]

    await _sketch(
        adapter,
        "Top",
        lambda: adapter.add_spline([{"x": x, "y": -floor(x)[2]} for x in xs]),
    )
    path = adapter._last_sketch_name
    for lift in (0.0, 5.0):
        assert (await adapter.create_3d_sketch()).is_success
        points = [dict(zip("xyz", guide(x, lift), strict=True)) for x in xs]
        assert (await adapter.add_spline(points)).is_success
        assert (await adapter.exit_sketch()).is_success
    low, high = "3DSketch1", "3DSketch2"
    # The profile line in a Right-plane sketch, (u, v) -> part (0, v, -u): a
    # line in a 3D sketch leaves the profile's plane undefined.
    f0, g0 = floor(0), guide(0)
    await _sketch(
        adapter, "Right", lambda: adapter.add_line(-f0[2], f0[1], -g0[2], g0[1])
    )
    profile = adapter._last_sketch_name

    by_sketch = _ok(
        await tools["create_swept_surface"](
            {
                "profile": profile,
                "path": path,
                "guide_curves": [low],
                "orientation": "keep_normal_constant",
            }
        )
    )
    _ok(await tools["create_lofted_surface"]({"profiles": [low, high]}))
    by_edge = _ok(
        await tools["create_swept_surface"](
            {
                "profile": profile,
                "path": path,
                "guide_edge_points_mm": [guide(80)],
                "orientation": "keep_normal_constant",
            }
        )
    )
    expected = _ruled_area(
        [(floor(x), guide(x)) for x in [80 * i / 400 for i in range(401)]]
    )
    _look(adapter)
    evidence(
        "guided sweeps",
        [by_sketch["new_surface_bodies"], by_edge["new_surface_bodies"], expected],
    )
    assert by_sketch["new_surface_bodies"][0]["area_mm2"] == pytest.approx(
        expected, rel=0.01
    )
    assert by_edge["new_surface_bodies"][0]["area_mm2"] == pytest.approx(
        expected, rel=0.01
    )


@pytest.mark.asyncio
async def test_fillet_profiles_on_a_surface_corner(scratch):
    """Three L-shaped surfaces, 30 x 50 mm legs, 40 mm deep; r 5 corner fillets."""
    adapter = scratch.adapter
    tools = await _all_tools(adapter)
    assert (await adapter.create_part()).is_success
    for x in (0, 100, 200):

        async def _draw(x: float = x) -> None:
            await adapter.add_line(x, 30, x, 0)
            await adapter.add_line(x, 0, x + 50, 0)

        await _sketch(adapter, "Front", _draw)
        _ok(
            await tools["create_extruded_surface"](
                {"sketch_name": adapter._last_sketch_name, "depth_mm": 40}
            )
        )
    shapes = {}
    for x, profile, rho in (
        (0, "circular", None),
        (100, "curvature_continuous", None),
        (200, "conic_rho", 0.5),
    ):
        args = {"radius_mm": 5, "edge_points_mm": [[x, 0, 20]], "profile": profile}
        if rho is not None:
            args["rho"] = rho
        shapes[profile] = _ok(await tools["add_surface_fillet"](args))
    faces = _ok(await tools["list_faces"]({"surface_type": ["other", "cylinder"]}))
    rounds = sorted(
        (f["box_mm"]["min"][0], f["area_mm2"])
        for f in faces["faces"]
        if f["area_mm2"] < 600
    )
    _look(adapter)
    evidence("fillet profiles", [shapes, rounds])
    # a circular round of r 5 over 90 degrees and 40 mm: pi/2 * 5 * 40
    circular, continuous, conic = (area for _x, area in rounds)
    assert circular == pytest.approx(math.pi / 2 * 5 * 40, abs=0.5)
    assert continuous != pytest.approx(circular, abs=1)
    assert conic != pytest.approx(circular, abs=1)
    from solidworks_mcp.adapters.solidworks.surfacing import _flag

    model = _flag(adapter.currentModel, "FeatureByName")
    for name, check in (
        (shapes["curvature_continuous"]["feature"], lambda d: d.CurvatureContinuous),
        (
            shapes["conic_rho"]["feature"],
            lambda d: d.ConicTypeForCrossSectionProfile == 1,
        ),
    ):
        feature = _flag(model.FeatureByName(name), "GetDefinition")
        assert check(feature.GetDefinition()), name


@pytest.mark.asyncio
async def test_mirror_a_half_shell_into_one_body(scratch):
    adapter = scratch.adapter
    tools = await _all_tools(adapter)
    assert (await adapter.create_part()).is_success
    # a quarter circle r 40 from (40, 0) to (0, 40): its end lies on the Right plane
    await _sketch(adapter, "Front", lambda: adapter.add_arc(0, 0, 40, 0, 0, 40))
    _ok(
        await tools["create_extruded_surface"](
            {"sketch_name": "Sketch1", "depth_mm": 50}
        )
    )
    knitted = _ok(
        await tools["mirror_surface"](
            {"surface_names": ["Surface-Extrude1"], "mirror_plane": "Right Plane"}
        )
    )
    _look(adapter)
    evidence("mirrored half shell", knitted)
    (body,) = knitted["surface_bodies"]
    assert body["area_mm2"] == pytest.approx(math.pi * 40 * 50, abs=0.1)
    assert body["face_count"] in (1, 2) and body["open_edge_count"] in (3, 4)


# ---- the surfacing sample benchmark -------------------------------------------------------


def _benchmark_part() -> Path:
    folder = Path(
        os.environ.get(
            "SOLIDWORKS_MCP_SURFACING_BENCHMARK_DIR",
            Path.home() / "Documents/SolidWorks/SurfacingBenchmark/SampleBenchmark",
        )
    )
    part = folder / "Imported_surface_and_sketch_picture.SLDPRT"
    if not part.exists():
        pytest.skip(f"the surfacing sample benchmark part is not at {part}")
    return part


@pytest.mark.asyncio
async def test_surfacing_sample_benchmark_replay(scratch, tmp_path):
    part = tmp_path / "surfacing_replay.SLDPRT"
    shutil.copy(_benchmark_part(), part)
    scratch.written_files.append(str(part))
    adapter = scratch.adapter
    tools = await _all_tools(adapter)
    assert (await adapter.open_model(str(part))).is_success

    # Q1: side surface swept under the imported edge, 3 degrees from vertical
    edges = _ok(await tools["list_edges"]({"body": "Surface-Imported1", "samples": 41}))
    side = next(
        e
        for e in edges["edges"]
        if min(e["start_mm"][0], e["end_mm"][0]) < 10
        and max(e["start_mm"][0], e["end_mm"][0]) > 110
        and min(e["start_mm"][2], e["end_mm"][2]) > 15  # off the centre plane
    )
    top = sorted(side["samples_mm"], key=lambda p: -p[0])  # front to back
    foot = [[x, 0.0, z + y * TAN3] for x, y, z in top]
    trace = _ok(
        await tools["trace_sketch_picture"](
            {"sketch_name": "123", "pixel_box": [105, 0, 1090, 421], "max_points": 30}
        )
    )
    for x, _y, z in trace["points_mm"]:
        nearest = min(foot, key=lambda p: abs(p[0] - x))
        assert abs(nearest[2] - z) < 0.5, (x, z, nearest)
    await _sketch(
        adapter,
        "Top",
        lambda: adapter.add_spline([{"x": x, "y": -z} for x, _y, z in foot]),
    )
    path = adapter._last_sketch_name
    assert (await adapter.create_3d_sketch()).is_success
    assert (await adapter.add_3d_line(top[-1], foot[-1])).is_success
    assert (await adapter.exit_sketch()).is_success
    q1 = _ok(
        await tools["create_swept_surface"](
            {
                "profile": adapter._last_sketch_name,
                "path": path,
                "guide_edge_points_mm": [side["mid_mm"]],
                "orientation": "keep_normal_constant",
            }
        )
    )
    q1_area = q1["new_surface_bodies"][0]["area_mm2"]
    assert q1_area == pytest.approx(2220.47, abs=1.0)

    # Q2: 3 mm curvature-continuous fillet between the top and side
    knit = _ok(
        await tools["knit_surfaces"](
            {"surface_names": ["Surface-Imported1", q1["feature"]]}
        )
    )
    shared = next(
        e
        for e in _ok(await tools["list_edges"]({"body": knit["feature"]}))["edges"]
        if not e["open"]
    )
    _ok(
        await tools["add_surface_fillet"](
            {
                "radius_mm": 3,
                "edge_points_mm": [shared["mid_mm"]],
                "profile": "curvature_continuous",
            }
        )
    )
    faces = _ok(await tools["list_faces"]({}))["faces"]
    q2_area = min(f["area_mm2"] for f in faces)
    assert q2_area == pytest.approx(352.16, abs=1.0)
    assert abs(q2_area - 348.10) < 10  # answer B

    # Q3: trim the back at 5 degrees, 115 mm from the front tip
    tip = max(
        p[0]
        for e in _ok(await tools["list_edges"]({}))["edges"]
        for p in (e["start_mm"], e["end_mm"])
    )
    back = tip - 115
    await _sketch(
        adapter,
        "Front",
        lambda: adapter.add_line(back - 5 * TAN5, -5, back + 60 * TAN5, 60),
    )
    trim_line = adapter._last_sketch_name
    top_face = max(faces, key=lambda f: f["area_mm2"])
    trimmed = _ok(
        await tools["trim_surface"](
            {"trim_tool": trim_line, "pieces_mm": [top_face["point_on_face_mm"]]}
        )
    )
    q3_area = max(f["area_mm2"] for f in _ok(await tools["list_faces"]({}))["faces"])
    assert q3_area == pytest.approx(3722.51, abs=1.0)

    # Q4: mirror, cap, knit into a solid, ABS
    mirrored = _ok(
        await tools["mirror_surface"](
            {"surface_names": [trimmed["feature"]], "mirror_plane": "Front Plane"}
        )
    )
    await _sketch(adapter, "Top", lambda: adapter.add_rectangle(0, -50, 140, 50))
    bottom = _ok(
        await tools["create_planar_surface"]({"sketch_name": adapter._last_sketch_name})
    )
    back_cap = _ok(
        await tools["create_extruded_surface"](
            {"sketch_name": trim_line, "depth_mm": 100, "end_condition": "mid_plane"}
        )
    )
    shell = _ok(
        await tools["trim_surface"](
            {
                "mutual_surfaces": [
                    mirrored["feature"],
                    bottom["feature"],
                    back_cap["feature"],
                ],
                "pieces_mm": [
                    top_face["point_on_face_mm"],
                    [60, 0, 0],
                    [back + 5 * TAN5, 5, 0],
                ],
            }
        )
    )
    assert shell["new_surface_bodies"][0]["closed"] is True
    _ok(
        await tools["thicken_surface"](
            {"surface_name": shell["feature"], "fill_volume": True}
        )
    )
    assert (await adapter.set_material("ABS")).is_success
    mass = await adapter.get_mass_properties()
    assert mass.is_success, mass.error
    grams = mass.data.mass * 1000
    _look(adapter)
    evidence("surfacing benchmark replay", [q1_area, q2_area, q3_area, grams])
    assert grams == pytest.approx(176.11, abs=0.1)
