"""Trace an off-axis point on a hinged wheel through one revolution."""

from __future__ import annotations

import math
from itertools import pairwise

import pytest

from tests.live.test_live_sw_static_simulation import _ok, _part_template, _tools


@pytest.mark.asyncio
async def test_motion_trace(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    disc = str(tmp_path / "motion_disc.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_circle(0, 0, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await adapter.save_file(disc)).is_success
    scratch.written_files.append(disc)
    assert (await adapter.create_assembly()).is_success
    for x, y in ((0.0, 0.0), (100.0, 0.0)):
        assert (await adapter.insert_component(disc, x, y, 0.0)).is_success
    # list_components' order is not the insertion order; the names are.
    base, wheel = sorted((await adapter.list_components()).data)
    made = await adapter.add_mate(
        base, wheel, mate_type="concentric", face_a=[20, 0, 5], face_b=[20, 0, 5]
    )
    assert made.is_success, made.error
    made = await adapter.add_mate(base, wheel, "Front Plane", "Front Plane")
    assert made.is_success, made.error

    rpm, duration, radius = 60, 1.0, 15.0
    await _ok(
        tools["create_motion_study"],
        {"name": "Spin", "duration_s": duration, "gravity": None},
        "study",
    )
    await _ok(
        tools["add_motion_motor"],
        {"component": wheel, "face_point_mm": [20, 0, 5], "speed_rpm": rpm},
        "motor",
    )
    await _ok(tools["run_motion_study"], {}, "run")
    placement = await adapter.get_component_transform(wheel)
    assert placement.is_success, placement.error
    center = placement.data["origin_mm"]
    request = {
        "component": wheel,
        "point_mm": [radius, 0, 0],
        "study": "Spin",
        "reference_mm": center,
    }
    trace = await _ok(tools["trace_motion_point"], request, "wheel path")
    rows = trace["path"]
    assert len(rows) == 26
    angles = []
    for i, row in enumerate(rows):
        assert row["time_s"] == pytest.approx(i / 25)
        x, y = row["x_mm"] - center[0], row["y_mm"] - center[1]
        assert math.hypot(x, y) == pytest.approx(radius, abs=0.05)
        angles.append(math.atan2(y, x))
    swept = sum(math.remainder(b - a, math.tau) for a, b in pairwise(angles))
    assert abs(math.degrees(swept)) == pytest.approx(6 * rpm * duration, abs=0.5)
    assert trace["max_distance_mm"] == pytest.approx(radius, abs=0.05)
    subset = await _ok(
        tools["trace_motion_point"], {**request, "samples": 6}, "six samples"
    )
    for sample, frame in zip(subset["path"], rows[::5], strict=True):
        assert sample["time_s"] == pytest.approx(frame["time_s"])
        assert sample == pytest.approx(frame, abs=0.05)
