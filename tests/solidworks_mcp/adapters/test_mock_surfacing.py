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
