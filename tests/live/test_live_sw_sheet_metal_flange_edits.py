"""Real-SolidWorks checks for edge flange offsets, profile edits and per-flange radius.

The plate: 100 x 60 x 2 mm on Top (x -50..50, z -30..30, top face y = 0),
R2, K 0.5. A 40 mm edge flange on its z = -30 edge adds 7342.48 mm3; with
10 / 20 mm offsets 5119.73 (70 mm wide, the reliefs cut a little); a
trapezoid 15 mm in at the top 6198.02; a five-sided outline exactly 1000 mm3
less than the full flange. R5 with K 0.5 on that flange flattens the part to
95.4248 mm along z, the hand calculation (60 - 7 + pi/2 x 6 + 40 - 7).

Measured on SW 2025, 2026-11-14 (``spikes/sheet_metal/probe_flange_profile.py``).

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_sheet_metal_features import _tools
from tests.live.test_live_sw_weldments import _show

_EDGE = [0, 0, -30]
_FULL_MM3 = 7342.4778


async def _plate_and_flange(
    adapter: Any, tools: dict[str, Any], **flange: Any
) -> dict[str, Any]:
    assert (await adapter.create_part()).is_success
    sketch = await adapter.create_sketch("Top")
    assert (await adapter.add_rectangle(-50, -30, 50, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    base = await tools["create_base_flange"](
        {"sketch_name": sketch.data, "thickness_mm": 2, "bend_radius_mm": 2}
    )
    assert base["status"] == "success", base
    result = await tools["add_edge_flange"](
        {"edge_points_mm": [_EDGE], "length_mm": 40, **flange}
    )
    _show(adapter)
    return result


def _added(data: dict[str, Any]) -> float:
    return data["volume_after_mm3"] - data["volume_before_mm3"]


def _box(adapter: Any) -> list[float]:
    result = adapter._handle_com_operation("box", adapter._sm_body_box)
    assert result.is_success, result.error
    return result.data


@pytest.mark.asyncio
async def test_an_offset_flange_is_70_mm_wide(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)

    flange = await _plate_and_flange(
        adapter, tools, start_offset_mm=10, end_offset_mm=20
    )
    evidence("add_edge_flange 40 mm, offsets 10 + 20 on the 100 mm edge", flange)
    assert flange["status"] == "success", flange
    data = flange["data"]
    profile = data["profiles"][0]["profile_mm"]
    us = sorted({round(u, 3) for u, _v in profile})
    assert us == [10.0, 80.0]
    added = _added(data)
    evidence("volume added (mm3): 70/100 of 7342.48 less the reliefs", added)
    assert added == pytest.approx(5119.73, abs=0.05)
    assert added == pytest.approx(_FULL_MM3 * 0.7, rel=0.005)

    flat = await tools["set_sheet_metal_flat"]({"flat": True})
    _show(adapter)
    assert flat["status"] == "success", flat


@pytest.mark.asyncio
async def test_a_trapezoid_and_a_five_sided_profile(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    flange = await _plate_and_flange(adapter, tools)
    assert flange["status"] == "success", flange
    name = flange["data"]["features"][0]

    trapezoid = await tools["edit_flange_profile"](
        {"feature_name": name, "profile_mm": [[0, 0], [100, 0], [85, 38], [15, 38]]}
    )
    _show(adapter)
    evidence("edit_flange_profile trapezoid, 15 mm in at the top", trapezoid)
    assert trapezoid["status"] == "success", trapezoid
    after_trapezoid = trapezoid["data"]["volume_after_mm3"]
    assert after_trapezoid - 12000 == pytest.approx(6198.02, abs=0.05)

    five = await tools["edit_flange_profile"](
        {
            "feature_name": name,
            "profile_mm": [[0, 0], [100, 0], [100, 28], [50, 38], [0, 28]],
        }
    )
    _show(adapter)
    evidence("edit_flange_profile five sides: two 500 mm2 corners off", five)
    assert five["status"] == "success", five
    assert five["data"]["volume_after_mm3"] - 12000 == pytest.approx(
        _FULL_MM3 - 1000, abs=0.05
    )


@pytest.mark.asyncio
async def test_offsets_length_and_relief_on_an_existing_flange(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    flange = await _plate_and_flange(adapter, tools)
    name = flange["data"]["features"][0]

    edited = await tools["edit_flange_profile"](
        {
            "feature_name": name,
            "start_offset_mm": 10,
            "end_offset_mm": 20,
            "length_mm": 30,
            "relief_type": "rectangular",
            "relief_width_mm": 3,
            "relief_depth_mm": 4,
        }
    )
    _show(adapter)
    evidence("edit_flange_profile offsets 10 + 20, 30 mm long, 3 x 4 relief", edited)
    assert edited["status"] == "success", edited
    data = edited["data"]
    assert data["length_mm"] == pytest.approx(30)
    assert data["relief_type"] == "rectangular"
    assert (data["relief_width_mm"], data["relief_depth_mm"]) == pytest.approx((3, 4))
    assert _box(adapter)[4] == pytest.approx(28, abs=0.01)

    obround = await tools["edit_flange_profile"](
        {"feature_name": name, "relief_type": "obround", "relief_width_mm": 3}
    )
    evidence("edit_flange_profile obround relief", obround)
    assert obround["status"] == "success", obround
    assert obround["data"]["relief_type"] == "obround"


@pytest.mark.asyncio
async def test_one_flange_at_r5_flattens_to_the_hand_calculation(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    flange = await _plate_and_flange(adapter, tools)
    name = flange["data"]["features"][0]

    radius = await tools["set_bend_radius"](
        {
            "feature_name": name,
            "radius_mm": 5,
            "bend_calculation": "k_factor",
            "k_factor": 0.5,
        }
    )
    _show(adapter)
    evidence("set_bend_radius R5, K 0.5", radius)
    assert radius["status"] == "success", radius
    assert radius["data"]["bend_radius_mm"] == pytest.approx(5)
    assert radius["data"]["part_bend_radius_mm"] == pytest.approx(2)

    flat = await tools["set_sheet_metal_flat"]({"flat": True})
    _show(adapter)
    assert flat["status"] == "success", flat
    box = _box(adapter)
    hand = 60 - 7 + math.pi / 2 * (5 + 0.5 * 2) + 40 - 7
    evidence("flat length along z (mm), hand calculation 95.4248", box[5] - box[2])
    assert box[5] - box[2] == pytest.approx(hand, abs=0.01)


@pytest.mark.asyncio
async def test_flange_edit_refusals_leave_the_part_unchanged(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    flange = await _plate_and_flange(adapter, tools)
    name = flange["data"]["features"][0]
    volume = flange["data"]["volume_after_mm3"]

    unknown = await tools["edit_flange_profile"](
        {"feature_name": "Edge-Flange9", "length_mm": 20}
    )
    evidence("edit_flange_profile on a flange that does not exist", unknown)
    assert unknown["status"] == "error"
    assert "Edge-Flange1" in unknown["message"]

    too_wide = await tools["edit_flange_profile"](
        {"feature_name": name, "start_offset_mm": 60, "end_offset_mm": 50}
    )
    evidence("edit_flange_profile offsets 60 + 50 on a 100 mm edge", too_wide)
    assert too_wide["status"] == "error"
    assert too_wide["error_type"] == "invalid_input"

    floating = await tools["edit_flange_profile"](
        {"feature_name": name, "profile_mm": [[0, 5], [100, 5], [50, 30]]}
    )
    evidence("edit_flange_profile outline off the edge", floating)
    assert floating["status"] == "error"

    after = await tools["set_bend_radius"]({"feature_name": name, "radius_mm": 2})
    assert after["status"] == "success", after
    assert after["data"]["volume_after_mm3"] == pytest.approx(volume, abs=0.01)
