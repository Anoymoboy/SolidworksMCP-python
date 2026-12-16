"""The mock surfacing tools mirror the real adapter's checks and payloads."""

from __future__ import annotations

import math

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _part() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    for plane in ("Front", "Top"):
        await adapter.create_sketch(plane)
        await adapter.exit_sketch()
    return adapter


@pytest.mark.asyncio
async def test_surfaces_get_nominal_areas_and_are_listed() -> None:
    adapter = await _part()

    extrude = await adapter.create_extruded_surface("Sketch1", 50, depth2_mm=10)
    revolve = await adapter.create_revolved_surface("Sketch2", 180)
    planar = await adapter.create_planar_surface("Sketch1")
    sweep = await adapter.create_swept_surface("Sketch1", "Sketch2")
    loft = await adapter.create_lofted_surface(["Sketch1", "Sketch2"], ["Sketch1"])
    boundary = await adapter.create_boundary_surface(["Sketch1"], ["Sketch2"])

    assert extrude.data["feature"] == "Surface-Extrude1"
    assert extrude.data["new_surface_bodies"][0]["area_mm2"] == 6000.0
    assert revolve.data["new_surface_bodies"][0]["area_mm2"] == pytest.approx(
        100 * 2 * math.pi * 20 / 2, abs=1e-3
    )
    assert [r.data["feature"] for r in (planar, sweep, loft, boundary)] == [
        "Surface-Plane1",
        "Surface-Sweep1",
        "Surface-Loft1",
        "Boundary-Surface1",
    ]
    listed = await adapter.list_surface_bodies()
    assert listed.data["count"] == 6
    assert listed.data["surface_bodies"][0]["open_edge_count"] == 4


@pytest.mark.asyncio
async def test_curves_add_features_without_bodies() -> None:
    adapter = await _part()

    curve = await adapter.create_curve_through_points([[0, 0, 0], [1, 2, 3]])
    projected = await adapter.create_projected_curve("Sketch1", "Sketch2")
    on_faces = await adapter.create_projected_curve(
        "Sketch1", face_points_mm=[[0, 0, 0]]
    )
    composite = await adapter.create_composite_curve(["Sketch1"])
    helix = await adapter.create_helix("Sketch2", pitch_mm=10, revolutions=5)

    assert [r.data["feature"] for r in (curve, projected, on_faces, composite)] == [
        "Curve1",
        "Curve2",
        "Curve3",
        "CompCurve1",
    ]
    assert helix.data["height_mm"] == 50
    assert all(
        not r.data["new_surface_bodies"]
        for r in (curve, projected, on_faces, composite, helix)
    )
    assert (await adapter.create_planar_surface(edge_points_mm=[[1, 1, 1]])).is_success


@pytest.mark.asyncio
async def test_mock_errors_match_the_real_adapter() -> None:
    adapter = await _part()
    calls = [
        (
            adapter.create_extruded_surface("Sketch1", 5, "mid_plane", depth2_mm=2),
            "mid_plane",
        ),
        (adapter.create_revolved_surface("Sketch1", 400), "angle_deg"),
        (adapter.create_planar_surface(), "not both"),
        (adapter.create_planar_surface(edge_points_mm=[[1]]), "edge_points_mm"),
        (adapter.create_swept_surface("Sketch1", "Sketch1"), "different"),
        (adapter.create_swept_surface("Sketch1", ""), "needs at least 2"),
        (adapter.create_lofted_surface(["Sketch1"]), "profiles"),
        (adapter.create_lofted_surface(["Sketch1", "Sketch2"], [""]), "guide_curves"),
        (adapter.create_boundary_surface(["Sketch1"]), "two curves"),
        (adapter.create_boundary_surface(["Sketch1"], [""]), "direction2"),
        (adapter.create_curve_through_points([[0, 0, 0]]), "at least 2"),
        (
            adapter.create_curve_through_points([[0, 0, 0], [1, 1, 1]], True),
            "at least 3",
        ),
        (adapter.create_projected_curve(""), "sketch_name"),
        (adapter.create_projected_curve("Sketch1"), "not both"),
        (
            adapter.create_projected_curve("Sketch1", face_points_mm=[[1]]),
            "face_points_mm",
        ),
        (adapter.create_composite_curve(), "Give sketch_names"),
        (adapter.create_composite_curve([""]), "sketch_names"),
        (adapter.create_composite_curve(None, [[1]]), "edge_points_mm"),
        (adapter.create_helix(""), "sketch_name"),
        (adapter.create_helix("Sketch1", "spiral"), "defined_by"),
        (adapter.create_extruded_surface("Sketch9", 5), "No feature named 'Sketch9'"),
    ]
    for call, text in calls:
        result = await call
        assert not result.is_success
        assert text in result.error

    await adapter.create_sketch("Right")
    open_sketch = await adapter.create_planar_surface("Sketch1")
    assert "close it with exit_sketch" in open_sketch.error


@pytest.mark.asyncio
async def test_needs_a_part() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert "needs an active part" in (await adapter.list_surface_bodies()).error
    assert (
        "needs an active part"
        in (await adapter.create_extruded_surface("Sketch1", 5)).error
    )


@pytest.mark.asyncio
async def test_spline_closed_needs_three_points() -> None:
    adapter = await _part()
    await adapter.create_sketch("Front")
    two = [{"x": 0, "y": 0}, {"x": 1, "y": 1}]
    assert (
        "closed spline needs at least 3"
        in (await adapter.add_spline(two, closed=True)).error
    )
    assert (await adapter.add_spline([*two, {"x": 2, "y": 0}], closed=True)).is_success


async def _two_surfaces() -> MockSolidWorksAdapter:
    adapter = await _part()
    await adapter.create_extruded_surface("Sketch1", 20)  # 2000 mm²
    await adapter.create_planar_surface("Sketch2")  # 1000 mm²
    return adapter


@pytest.mark.asyncio
async def test_knit_fill_thicken() -> None:
    adapter = await _two_surfaces()
    knit = await adapter.knit_surfaces(["Surface-Extrude1", "Surface-Plane1"])
    assert knit.data["new_surface_bodies"][0] == {
        "name": "Surface-Knit1",
        "face_count": 2,
        "area_mm2": 3000.0,
        "edge_count": 4,
        "open_edge_count": 4,
        "closed": False,
    }
    fill = await adapter.create_filled_surface([[0, 0, 0]])
    assert fill.data["feature"] == "Surface-Fill1"
    solid = await adapter.knit_surfaces(
        ["Surface-Knit1", "Surface-Fill1"], create_solid=True
    )
    assert solid.data["surface_bodies"] == []
    assert solid.data["solid_bodies"] == [
        {"name": "Surface-Knit2", "volume_mm3": 1000.0}
    ]

    adapter = await _two_surfaces()
    thick = await adapter.thicken_surface("Surface-Extrude1", 2)
    assert thick.data["solid_bodies"] == [{"name": "Thicken1", "volume_mm3": 4000.0}]
    filled = await adapter.thicken_surface("Surface-Plane1", 0, fill_volume=True)
    assert filled.data["solid_bodies"][-1]["volume_mm3"] == 1000.0
    listed = await adapter.list_surface_bodies()
    assert listed.data["count"] == 0 and len(listed.data["solid_bodies"]) == 2


@pytest.mark.asyncio
async def test_trim_untrim_extend_offset() -> None:
    adapter = await _two_surfaces()
    trim = await adapter.trim_surface([[1, 0, 0]], trim_tool="Surface-Extrude1")
    assert trim.data["new_surface_bodies"][0]["area_mm2"] == 500.0
    by_plane = await adapter.trim_surface([[1, 0, 0]], trim_tool="Sketch1")
    assert by_plane.data["feature"] == "Surface-Trim2"

    adapter = await _two_surfaces()
    mutual = await adapter.trim_surface(
        [[1, 0, 0], [0, 1, 0]], mutual_surfaces=["Surface-Extrude1", "Surface-Plane1"]
    )
    assert mutual.data["surface_bodies"][0]["area_mm2"] == 1500.0

    untrim = await adapter.untrim_surface([0, 0, 0], "external", 50)
    assert untrim.data["new_surface_bodies"][0]["area_mm2"] == 2250.0
    kept = await adapter.untrim_surface([0, 0, 0], merge_result=False)
    assert len(kept.data["surface_bodies"]) == 2
    extend = await adapter.extend_surface(10, edge_points_mm=[[0, 0, 0]])
    assert extend.data["new_surface_bodies"][0]["area_mm2"] == 2350.0
    face = await adapter.extend_surface(1, face_point_mm=[0, 0, 0])
    assert face.data["feature"] == "Surface-Extend2"
    offset = await adapter.offset_surface([[0, 0, 0]], 0)
    assert offset.data["new_surface_bodies"][0]["area_mm2"] == 1000.0


@pytest.mark.asyncio
async def test_phase_2_mock_errors() -> None:
    adapter = await _part()
    calls = [
        (adapter.knit_surfaces(["A"]), "needs at least 2"),
        (adapter.knit_surfaces(["A", "B"], gap_tolerance_mm=0), "gap_tolerance_mm"),
        (adapter.knit_surfaces(["A", "B"]), "No surface body named 'A'"),
        (adapter.create_filled_surface([]), "edge_points_mm"),
        (adapter.thicken_surface("A", 1, "up"), "side must be one of"),
        (adapter.thicken_surface("A", 0), "thickness_mm"),
        (adapter.trim_surface([[0, 0, 0]]), "not both"),
        (
            adapter.trim_surface([[0, 0, 0]], trim_tool="Nope"),
            "No feature named 'Nope'",
        ),
        (
            adapter.trim_surface([[0, 0, 0]], trim_tool="Sketch1"),
            "no surface for the tool",
        ),
        (adapter.untrim_surface([0, 0], "all"), "face_point_mm"),
        (adapter.untrim_surface([0, 0, 0], "all", 500), "distance_pct"),
        (adapter.untrim_surface([0, 0, 0]), "no surface to untrim"),
        (adapter.extend_surface(5), "edge_points_mm (those edges)"),
        (adapter.extend_surface(5, face_point_mm=[0, 0, 0]), "no surface to extend"),
        (adapter.offset_surface([[0, 0, 0]], -1), "distance_mm"),
    ]
    for call, text in calls:
        result = await call
        assert not result.is_success
        assert text in result.error, (text, result.error)

    await adapter.create_sketch("Right")
    assert (
        "close it with exit_sketch"
        in (await adapter.offset_surface([[0, 0, 0]], 1)).error
    )
    bare = MockSolidWorksAdapter({})
    await bare.connect()
    assert "needs an active part" in (await bare.offset_surface([[0, 0, 0]], 1)).error


@pytest.mark.asyncio
async def test_phase_3_mock() -> None:
    adapter = await _two_surfaces()
    fillet = await adapter.add_surface_fillet(
        5, face1_points_mm=[[0, 0, 0]], face2_points_mm=[[1, 1, 1]]
    )
    assert fillet.data["surface_bodies"] == [
        {
            "name": "Fillet1",
            "face_count": 3,
            "area_mm2": 3000.0,
            "edge_count": 4,
            "open_edge_count": 4,
            "closed": False,
        }
    ]
    assert "no solid body to cut" in (await adapter.cut_with_surface("Fillet1")).error
    await adapter.thicken_surface("Fillet1", 1)  # a 3000 mm³ solid
    moved = await adapter.move_face([[0, 0, 0]], "offset", 2)
    assert moved.data["solid_bodies"][0]["volume_mm3"] == 5000.0
    await adapter.move_face([[0, 0, 0]], "translate", translate_mm=[1, 0, 0])
    cut = await adapter.cut_with_surface("Sketch1", flip=True)
    assert cut.data["solid_bodies"] == [{"name": "SurfaceCut1", "volume_mm3": 2500.0}]
    deleted = await adapter.delete_face([[0, 0, 0]])
    assert deleted.data["new_surface_bodies"][0]["face_count"] == 5
    patched = await adapter.delete_face([[0, 0, 0]], "delete_and_patch")
    assert patched.data["new_surface_bodies"] == []

    for call, text in (
        (adapter.move_face([[0, 0, 0]], "spin"), "move_type"),
        (adapter.delete_face([[0, 0, 0]], "erase"), "mode"),
        (adapter.add_surface_fillet(0, [[0, 0, 0]]), "radius_mm"),
        (adapter.cut_with_surface(""), "surface_name"),
        (adapter.cut_with_surface("Nope"), "No feature named 'Nope'"),
    ):
        assert text in (await call).error
    empty = await _part()
    assert (
        "no surface to fillet" in (await empty.add_surface_fillet(5, [[0, 0, 0]])).error
    )


@pytest.mark.asyncio
async def test_benchmark_gap_mock() -> None:
    adapter = await _two_surfaces()  # Surface-Extrude1 2000 mm², Surface-Plane1
    edges = await adapter.list_edges(body="Surface-Extrude1", samples=3)
    assert edges.data["edge_count"] == 4 and edges.data["truncated"] is False
    first = edges.data["edges"][0]
    assert first["open"] is True and first["length_mm"] == 10.0
    assert first["samples_mm"] == [[0.0, 0.0, 0.0], [5.0, 0.0, 0.0], [10.0, 0.0, 0.0]]
    one = await adapter.list_edges(samples=1, limit=1, open_only=True)
    assert one.data["edges"][0]["samples_mm"] == [[5.0, 0.0, 0.0]]
    assert one.data["truncated"] is True
    adapter._sf_mock()[0]["open_edge_count"] = 1  # three closed edges
    opened = await adapter.list_edges(body="Surface-Extrude1", open_only=True)
    assert opened.data["edge_count"] == 1
    assert "No body named 'X'" in (await adapter.list_edges(body="X")).error
    assert "samples" in (await adapter.list_edges(samples=999)).error

    copy = await adapter.mirror_surface(["Surface-Plane1"], "Front Plane", knit=False)
    assert copy.data["new_surface_bodies"][0]["name"] == "Mirror1[Surface-Plane1]"
    knitted = await adapter.mirror_surface(["Surface-Extrude1"], "Front Plane")
    assert knitted.data["new_surface_bodies"][0]["area_mm2"] == 4000.0
    assert "mirror_plane" in (await adapter.mirror_surface(["A"], "")).error
    assert (
        "No surface body named 'A'"
        in (await adapter.mirror_surface(["A"], "Front Plane")).error
    )

    traced = await adapter.trace_sketch_picture("Sketch1")
    assert "holds 0 picture(s)" in traced.error
    assert (
        "No sketch named 'Nope'" in (await adapter.trace_sketch_picture("Nope")).error
    )
    assert (
        "side must be"
        in (await adapter.trace_sketch_picture("Sketch1", side="up")).error
    )

    swept = await adapter.create_swept_surface(
        "Sketch1", "Sketch2", orientation="follow_first_and_second_guide"
    )
    assert "needs at least 2 guide" in swept.error
    fillet = await adapter.add_surface_fillet(3, [[0, 0, 0]], profile="conic_rho")
    assert "needs rho" in fillet.error


@pytest.mark.asyncio
async def test_benchmark_gap_reads_need_a_part() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert not (await adapter.list_edges()).is_success
    assert not (await adapter.trace_sketch_picture("Sketch1")).is_success


@pytest.mark.asyncio
async def test_full_benchmark_mock() -> None:
    adapter = await _part()
    sketch = await adapter.get_sketch_geometry("Sketch1")
    assert sketch.data["segments"] == [] and sketch.data["count"] == 0
    assert "No sketch named 'X'" in (await adapter.get_sketch_geometry("X")).error
    assert "sketch_name" in (await adapter.get_sketch_geometry("")).error

    assert "no surface body" in (await adapter.delete_hole([[0, 0, 0]])).error
    ruled = await adapter.create_ruled_surface([[0, 0, 0], [1, 0, 0]], "sweep", 5)
    assert ruled.data["new_surface_bodies"][0]["area_mm2"] == 100.0
    bad = await adapter.create_ruled_surface([[0, 0, 0]], "tapered_to_vector", 5)
    assert "needs a reference_plane" in bad.error
    hole = await adapter.delete_hole([[0, 0, 0]])
    assert hole.data["feature"] == "DeleteHole1"
    assert [b["name"] for b in hole.data["surface_bodies"]] == ["DeleteHole1"]
    assert "edge_points_mm" in (await adapter.delete_hole([])).error

    assert "Shell feature" in (await adapter.measure_cavity_volume(10)).error
    assert "axis" in (await adapter.measure_cavity_volume(10, "w")).error


@pytest.mark.asyncio
async def test_mock_fill_checks_curvature_control() -> None:
    adapter = await _two_surfaces()
    refused = await adapter.create_filled_surface([[0, 0, 0]], "curvature", True)
    assert "cannot be set through the SOLIDWORKS API" in refused.error
    assert (
        "curvature_control"
        in (await adapter.create_filled_surface([[0, 0, 0]], "smooth")).error
    )
    edged = await adapter.create_boundary_surface([[0, 0, 0], "Sketch1"])
    assert edged.data["feature"].startswith("Boundary-Surface")
    refused = await adapter.create_boundary_surface(
        ["Sketch1", "Sketch2"], end_conditions=["curvature_to_face"]
    )
    assert "set the condition in SOLIDWORKS" in refused.error


@pytest.mark.asyncio
async def test_full_benchmark_mock_reads_need_a_part() -> None:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert not (await adapter.get_sketch_geometry("Sketch1")).is_success
    assert not (await adapter.measure_cavity_volume(10)).is_success


@pytest.mark.asyncio
async def test_boundary_cut_on_extrusion_and_merged_boss() -> None:
    adapter = await _part()
    curves = ["Sketch1", "Sketch2"]
    assert "two curves" in (await adapter.create_boundary_cut(["Sketch1"])).error
    assert (
        "No feature"
        in (await adapter.create_boundary_boss(["Sketch1", "Missing"])).error
    )
    assert (await adapter.create_extrusion("Sketch1", depth=60)).is_success
    cut = await adapter.create_boundary_cut(curves)
    assert cut.data["volume_change_mm3"] == -30000
    boss = await adapter.create_boundary_boss(curves)
    assert len(boss.data["solid_bodies"]) == 1
    assert boss.data["feature"] == "Boundary1"
    assert boss.data["solid_bodies"][0]["volume_mm3"] == 31000
