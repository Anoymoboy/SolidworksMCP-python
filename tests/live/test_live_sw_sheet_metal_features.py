"""Real-SolidWorks checks for the later sheet metal features: closed corner,
sketched bend and jog.

The box is a 60 x 40 x 2 mm plate on the Front plane (top face z = 0) with
20 mm edge flanges, one feature each, on its y = +20 and x = +30 edges. The
flanges stand up to z = 18 and trim each other, leaving an open 2 x 4 mm
corner: the x = +30 flange (x 28..30) ends at y = 16 and the y = +20 flange
(y 18..20) runs to x = 30. Measured on SW 2025, 2026-11-12.

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence

# A point on the x = +30 flange's end face at the open corner.
_X_FLANGE_END = [29, 16, 10]


async def _tools(adapter: Any) -> dict[str, Any]:
    """Register the sheet metal tools against ``adapter``; name -> fn."""
    from fastmcp import FastMCP

    from solidworks_mcp.tools.sheet_metal import register_sheet_metal_tools

    mcp = FastMCP("sheet-metal-features-live")
    await register_sheet_metal_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _box_corner(adapter: Any, tools: dict[str, Any]) -> None:
    """The plate with flanges on its y = +20 and x = +30 edges."""
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert sketch.is_success, sketch.error
    assert (await adapter.add_rectangle(-30, -20, 30, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await tools["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert base["status"] == "success", base
    for edge in ([0, 20, 0], [30, 0, 0]):
        flange = await tools["add_edge_flange"](
            {"edge_points_mm": [edge], "length_mm": 20}
        )
        assert flange["status"] == "success", flange


def _face_plane(adapter: Any, point_mm: list[float], axis: int) -> float:
    """Where the flat face nearest a point sits along ``axis`` (0 x, 1 y, 2 z), mm."""
    from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker
    from solidworks_mcp.adapters.solidworks.sheet_metal import _flag

    def _read() -> list[float]:
        target = tuple(v / 1000.0 for v in point_mm)
        face, _ = _BodyEntityPicker(adapter).nearest("GetFaces", target)
        # GetBox pads the box a little; the middle is the face's plane.
        box = [v * 1000.0 for v in _flag(face, "GetBox").GetBox()]
        return (box[axis] + box[axis + 3]) / 2.0

    result = adapter._handle_com_operation("read_face_box", _read)
    assert result.is_success, result.error
    return result.data


def _body_count(adapter: Any) -> int:
    from solidworks_mcp.adapters.solidworks.sheet_metal import _flag

    def _count() -> int:
        model = _flag(adapter.currentModel, "GetBodies2")
        return len(model.GetBodies2(0, True) or ())

    result = adapter._handle_com_operation("count_bodies", _count)
    assert result.is_success, result.error
    return result.data


@pytest.mark.asyncio
async def test_underlap_corner_stops_short_of_the_neighbour(scratch):
    """Underlap: the extended face ends gap_mm before the neighbour's inner face."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _box_corner(adapter, tools)

    corner = await tools["add_closed_corner"](
        {
            "face_points_mm": [_X_FLANGE_END],
            "corner_type": "underlap",
            "gap_mm": 0.1,
            "overlap_ratio": 1,
            "open_bend_region": True,
        }
    )
    evidence("add_closed_corner underlap 0.1", corner)
    assert corner["status"] == "success", corner
    data = corner["data"]
    assert data["features"] == ["Closed Corner1"]
    assert data["corner_type"] == "underlap"
    assert data["gap_mm"] == pytest.approx(0.1)
    assert data["overlap_ratio"] == pytest.approx(1.0)
    assert data["open_bend_region"] is True
    assert data["volume_after_mm3"] > data["volume_before_mm3"]
    assert _body_count(adapter) == 1
    # The x-flange's end moved from y = 16 to 0.1 mm before the y-flange's
    # inner face (y = 18); the y-flange still runs to x = 30.
    end = _face_plane(adapter, [29, 17.9, 10], axis=1)
    evidence("extended end face at y", end)
    assert end == pytest.approx(17.9, abs=0.005)
    assert _face_plane(adapter, [30, 19, 10], axis=0) == pytest.approx(30.0, abs=0.005)


@pytest.mark.asyncio
async def test_overlap_corner_covers_the_neighbour(scratch):
    """Overlap: the extended face runs flush over the neighbour, trimmed by the gap."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _box_corner(adapter, tools)

    corner = await tools["add_closed_corner"](
        {"face_points_mm": [_X_FLANGE_END], "corner_type": "overlap", "gap_mm": 0.1}
    )
    evidence("add_closed_corner overlap 0.1", corner)
    assert corner["status"] == "success", corner
    assert corner["data"]["corner_type"] == "overlap"
    assert _body_count(adapter) == 1
    # The x-flange's end is flush with the y-flange's outer face (y = 20) and
    # the y-flange now stops 0.1 mm before the x-flange's inner face (x = 28).
    assert _face_plane(adapter, [29, 20, 10], axis=1) == pytest.approx(20.0, abs=0.005)
    neighbour_end = _face_plane(adapter, [27.9, 19, 10], axis=0)
    evidence("trimmed neighbour end face at x", neighbour_end)
    assert neighbour_end == pytest.approx(27.9, abs=0.005)


@pytest.mark.asyncio
async def test_closed_corner_errors_leave_the_part_alone(scratch):
    """A point on no face, and an end face with no flange to meet, add nothing."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _box_corner(adapter, tools)

    missed = await tools["add_closed_corner"]({"face_points_mm": [[0, 0, 50]]})
    evidence("add_closed_corner at a point on no face", missed)
    assert missed["status"] == "error"
    assert "No face passes through" in missed["message"]

    # The y = +20 flange's far end (x = -30) has no neighbouring flange.
    lone = await tools["add_closed_corner"]({"face_points_mm": [[-30, 19, 10]]})
    evidence("add_closed_corner on an end face with no neighbour", lone)
    assert lone["status"] == "error", lone
    assert "built no closed corner" in lone["message"]
    params = await tools["get_sheet_metal_parameters"]()
    assert params["data"]["bend_count"] == 2
    assert _body_count(adapter) == 1


# ---- sketched bend and jog ---------------------------------------------------------------
# A 100 x 40 x 2 mm plate (x -50..50, y -20..20, z -2..0), R2, K 0.5: one 90 deg
# bend uses 4.712 mm of flat. Lines run across it at x = 0; x < 0 stays put.

_ACROSS = [[0, -20, 0], [0, 20, 0]]
_PLATE_100_MM3 = 100.0 * 40.0 * 2.0


async def _long_plate(adapter: Any, tools: dict[str, Any]) -> None:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Front")
    assert sketch.is_success, sketch.error
    assert (await adapter.add_rectangle(-50, -20, 50, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await tools["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert base["status"] == "success", base


def _body_box(adapter: Any) -> list[float]:
    """[xmin, ymin, zmin, xmax, ymax, zmax] of the body, mm."""
    from solidworks_mcp.adapters.solidworks.sheet_metal import _flag

    def _read() -> list[float]:
        model = _flag(adapter.currentModel, "GetBodies2")
        body = _flag(model.GetBodies2(0, True)[0], "GetBodyBox")
        return [v * 1000.0 for v in body.GetBodyBox()]

    result = adapter._handle_com_operation("read_body_box", _read)
    assert result.is_success, result.error
    return result.data


@pytest.mark.asyncio
async def test_sketched_bend_folds_a_plate_in_two(scratch):
    """A 90 deg centreline bend at x = 0: one bend, same volume, leg at x 1.644."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _long_plate(adapter, tools)

    bend = await tools["add_sketched_bend"](
        {
            "face_point_mm": [0, 0, 0],
            "line_mm": _ACROSS,
            "fixed_point_mm": [-25, 0, 0],
        }
    )
    evidence("add_sketched_bend centreline 90", bend)
    assert bend["status"] == "success", bend
    assert bend["data"]["bend_count"] == 1
    assert bend["data"]["volume_after_mm3"] == pytest.approx(_PLATE_100_MM3, rel=1e-3)
    box = _body_box(adapter)
    evidence("body box after the bend", box)
    # The flat bend region straddles the line (2.356 each side), so the leg's
    # outer face is at -2.356 + R + T = 1.644 and the leg rises to 49.644.
    assert box[3] == pytest.approx(1.644, abs=0.01)
    assert box[5] == pytest.approx(49.644, abs=0.01)
    assert _body_count(adapter) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("angle", "flip", "z_range"),
    [(90, False, (-2.0, 10.0)), (45, False, (-2.0, 10.0)), (90, True, (-12.0, 0.0))],
)
async def test_jog_steps_by_its_outside_offset(scratch, angle, flip, z_range):
    """A 10 mm outside jog: two bends, same volume, the far part 10 mm higher."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _long_plate(adapter, tools)

    jog = await tools["add_jog"](
        {
            "face_point_mm": [0, 0, 0],
            "line_mm": _ACROSS,
            "fixed_point_mm": [-25, 0, 0],
            "offset_mm": 10,
            "angle_deg": angle,
            "flip_direction": flip,
        }
    )
    evidence(f"add_jog 10 mm outside at {angle} deg, flip {flip}", jog)
    assert jog["status"] == "success", jog
    assert jog["data"]["bend_count"] == 2
    assert jog["data"]["route"] == "two_sketched_bends"
    assert jog["data"]["volume_after_mm3"] == pytest.approx(_PLATE_100_MM3, rel=1e-3)
    box = _body_box(adapter)
    evidence("body box after the jog", box)
    # Up: fixed lower face z = -2 to far lower face z = 8 is the 10 mm outside
    # offset; the far upper face tops the box at 10. Down mirrors it.
    assert box[2] == pytest.approx(z_range[0], abs=0.01)
    assert box[5] == pytest.approx(z_range[1], abs=0.01)
    assert _body_count(adapter) == 1


@pytest.mark.asyncio
async def test_a_jog_too_low_changes_nothing(scratch):
    """3 mm cannot fit two R2 bends in 2 mm sheet: an error, no bend added."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _long_plate(adapter, tools)

    low = await tools["add_jog"](
        {
            "face_point_mm": [0, 0, 0],
            "line_mm": _ACROSS,
            "fixed_point_mm": [-25, 0, 0],
            "offset_mm": 3,
        }
    )
    evidence("add_jog 3 mm", low)
    assert low["status"] == "error"
    assert "at least 6.000 mm" in low["message"]
    params = await tools["get_sheet_metal_parameters"]()
    assert params["data"]["bend_count"] == 0
