"""Real-SolidWorks checks for Convert to Sheet Metal.

The box: a 100 x 60 x 40 mm block (x -50..50, z -30..30, y 0..40) with a
97 x 57 mm pocket cut 38.5 mm up from y = 0: 1.5 mm walls and a 1.5 mm top,
open underneath. Converted with the top's outer face fixed and its four outer
edges as bends, 1.5 mm thick, R1.5, K 0.5, the sheet inside the faces.

Flat, by hand: the top is 100 - 2 (r + t) = 94 by 60 - 6 = 54; each wall is
40 - (r + t) = 37 high; each bend is BA = (pi / 2)(r + K t) = 3.534 wide. So
the flat is 94 + 2 (3.534 + 37) = 175.068 by 54 + 2 (3.534 + 37) = 135.068 mm.

Measured on SW 2025, 2026-11-13 (``spikes/sheet_metal/probe_convert.py``).

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_sheet_metal_features import _body_count, _tools
from tests.live.test_live_sw_weldments import _show

T = 1.5
_FIXED = [0, 40, 0]
_EDGES = [[0, 40, 30], [0, 40, -30], [50, 40, 0], [-50, 40, 0]]
_BA = math.pi / 2 * (T + 0.5 * T)
_FLAT = [94 + 2 * (_BA + 37), T, 54 + 2 * (_BA + 37)]
_SHELLED_VOLUME = 100 * 60 * 40 - 97 * 57 * 38.5


async def _open_box(adapter: Any) -> None:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Top")
    assert (await adapter.add_rectangle(-50, -30, 50, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    block = await adapter.create_extrusion(
        ExtrusionParameters(depth=40, sketch_name=sketch.data)
    )
    assert block.is_success, block.error
    sketch = await adapter.create_sketch("Top")
    assert (await adapter.add_rectangle(-50 + T, -30 + T, 50 - T, 30 - T)).is_success
    assert (await adapter.exit_sketch()).is_success
    pocket = await adapter.create_cut_extrude(
        ExtrusionParameters(depth=40 - T, sketch_name=sketch.data)
    )
    assert pocket.is_success, pocket.error


def _extent(box: list[float]) -> list[float]:
    return [round(box[i + 3] - box[i], 3) for i in range(3)]


def _end_wall_z(adapter: Any) -> float:
    """How far the x = 50 end wall's outer face reaches along z (mm)."""
    from solidworks_mcp.adapters.solidworks.features import _BodyEntityPicker
    from solidworks_mcp.adapters.solidworks.sheet_metal import _flag

    def _read() -> float:
        face, _distance = _BodyEntityPicker(adapter).nearest(
            "GetFaces", (0.050, 0.020, 0.0)
        )
        return round(_flag(face, "GetBox").GetBox()[5] * 1000, 3)

    result = adapter._handle_com_operation("end_wall_z", _read)
    assert result.is_success, result.error
    return result.data


def _convert_args(**kwargs: Any) -> dict[str, Any]:
    return {
        "fixed_face_point_mm": _FIXED,
        "thickness_mm": T,
        "bend_radius_mm": T,
        "bend_edge_points_mm": _EDGES,
        **kwargs,
    }


@pytest.mark.asyncio
async def test_a_shelled_box_becomes_sheet_metal_and_flattens(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _open_box(adapter)

    done = await tools["convert_to_sheet_metal"](_convert_args())
    _show(adapter)
    evidence("convert_to_sheet_metal: four bends, the box keeps its size", done)
    assert done["status"] == "success", done
    data = done["data"]
    assert data["bend_count"] == 4 and len(data["bends"]) == 4
    assert data["features"][0].startswith("Sheet-Metal")
    assert data["features"][1].startswith("Convert-Solid")
    assert _extent(data["body_box_mm"]) == [100.0, 40.0, 60.0]
    assert data["volume_before_mm3"] == pytest.approx(_SHELLED_VOLUME, abs=0.01)

    flat = await tools["set_sheet_metal_flat"]({"flat": True})
    _show(adapter)
    assert flat["status"] == "success", flat
    flat_box = adapter._handle_com_operation("flat_box", adapter._sm_body_box).data
    flat_volume = adapter._handle_com_operation("flat_volume", adapter._sm_volume).data
    evidence(
        "flat extents (mm), by hand 175.068 x 1.5 x 135.068; flat area (mm2)",
        {
            "extent": _extent(flat_box),
            "hand": [round(v, 3) for v in _FLAT],
            "area_mm2": round(flat_volume / T, 2),
        },
    )
    assert _extent(flat_box) == [pytest.approx(v, abs=0.01) for v in _FLAT]
    # Flattening keeps the sheet's volume.
    assert flat_volume == pytest.approx(data["volume_after_mm3"], abs=0.01)
    assert _body_count(adapter) == 1


@pytest.mark.asyncio
async def test_overlap_and_underlap_rip_corners(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    reach = {}
    for corner in ("overlap", "underlap"):
        await _open_box(adapter)
        done = await tools["convert_to_sheet_metal"](
            _convert_args(corner_type=corner, rip_gap_mm=0.5)
        )
        _show(adapter)
        assert done["status"] == "success", done
        reach[corner] = _end_wall_z(adapter)
    # Overlap: the end wall covers half the 1.5 mm side wall (30 - 0.75).
    # Underlap: it stops the 0.5 mm gap short of the side wall (28.5 - 0.5).
    evidence("end wall reaches z (mm): overlap 29.25, underlap 28.0", reach)
    assert reach == {"overlap": 29.25, "underlap": 28.0}


@pytest.mark.asyncio
async def test_convert_refusals_leave_the_part_unchanged(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _open_box(adapter)
    rim = await tools["convert_to_sheet_metal"](
        _convert_args(bend_edge_points_mm=[[0, 0, 30], [0, 0, -30]])
    )
    features = [f["name"] for f in (await adapter.list_features()).data]
    unchanged = not any(name.startswith("Sheet-Metal") for name in features)
    done = await tools["convert_to_sheet_metal"](_convert_args())
    again = await tools["convert_to_sheet_metal"](_convert_args())
    evidence(
        "edges off the fixed face; the part unchanged; converting twice",
        [rim, {"unchanged": unchanged}, again],
    )
    assert rim["error_type"] == "invalid_input", rim
    assert "built no sheet metal" in rim["message"]
    assert unchanged
    assert done["status"] == "success", done
    assert again["error_type"] == "invalid_input"
    assert "already sheet metal" in again["message"]
