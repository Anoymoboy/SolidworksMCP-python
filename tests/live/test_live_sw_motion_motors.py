r"""Motor kinds and motions (add_motion_motor), on real SolidWorks.

Discs (r 20 mm, 10 mm thick), each hinged on a fixed one by a concentric
mate, in a 1 s study without gravity:

- ``arm`` at 60 rpm: 360 deg;
- ``rider`` at 60 rpm relative to ``arm``: 720 deg;
- ``ramp`` by -90 deg from 0.2 s over 0.5 s: 0 until 0.2 s, the cubic
  ramp ``90 (3x^2 - 2x^3)`` (21.75 deg at 0.36 s), then held at 90 deg;
- ``swing`` 30 deg at 2 Hz: ``15 (1 - cos 4 pi t)`` (30 deg at 0.24 s,
  0 at 0.48 s).

Blocks (40 x 30 x 20 mm) mated to slide along y, with linear motors on
their top faces (outward normal +y): 10 mm/s moves one 10 mm in 1 s; a
20 mm distance motion from 0.2 s over 0.5 s moves the other 20 mm and holds.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_motion_motors.py

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import math

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _ok, _part_template, _tools


def _ramp(t: float, start: float = 0.2, span: float = 0.5) -> float:
    x = min(max((t - start) / span, 0.0), 1.0)
    return 3 * x * x - 2 * x**3


@pytest.mark.asyncio
async def test_rotary_motor_motions(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    disc = str(tmp_path / "motor_disc.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_circle(0, 0, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await adapter.save_file(disc)).is_success
    scratch.written_files.append(disc)
    assert (await adapter.create_assembly()).is_success
    for i in range(5):
        assert (await adapter.insert_component(disc, 100.0 * i, 0, 0)).is_success
    base, arm, rider, ramp, swing = sorted((await adapter.list_components()).data)
    for disc_name in (arm, rider, ramp, swing):
        made = await adapter.add_mate(
            base,
            disc_name,
            mate_type="concentric",
            face_a=[20, 0, 5],
            face_b=[20, 0, 5],
        )
        assert made.is_success, made.error

    await _ok(
        tools["create_motion_study"],
        {"name": "Motors", "duration_s": 1.0, "gravity": None},
        "motion study",
    )
    face = [20, 0, 5]
    await _ok(
        tools["add_motion_motor"],
        {"component": arm, "face_point_mm": face, "speed_rpm": 60},
        "arm: 60 rpm",
    )
    await _ok(
        tools["add_motion_motor"],
        {
            "component": rider,
            "face_point_mm": face,
            "speed_rpm": 60,
            "relative_to": arm,
        },
        "rider: 60 rpm relative to the arm",
    )
    await _ok(
        tools["add_motion_motor"],
        {
            "component": ramp,
            "face_point_mm": face,
            "motion": "distance",
            "distance_deg": -90,
            "start_s": 0.2,
            "duration_s": 0.5,
        },
        "ramp: -90 deg from 0.2 s over 0.5 s",
    )
    await _ok(
        tools["add_motion_motor"],
        {
            "component": swing,
            "face_point_mm": face,
            "motion": "oscillating",
            "amplitude_deg": 30,
            "frequency_hz": 2,
        },
        "swing: 30 deg at 2 Hz",
    )
    refused = await tools["add_motion_motor"](
        {
            "component": arm,
            "face_point_mm": face,
            "motion": "distance",
            "distance_deg": 9,
        }
    )
    evidence("distance without duration_s (refused)", refused)
    await _ok(tools["run_motion_study"], {}, "run")
    read = await _ok(
        tools["get_motion_results"],
        {"components": [arm, rider, ramp, swing], "max_samples": 26},
        "results",
    )

    got = read["components"]
    evidence(
        "hand",
        {
            "arm_deg": 360.0,
            "rider_deg": 720.0,
            "ramp_at_0.36_deg": round(90 * _ramp(0.36), 3),
            "swing_at_0.12_deg": round(15 * (1 - math.cos(4 * math.pi * 0.12)), 3),
        },
    )
    assert got[arm]["rotation_deg"] == pytest.approx(360.0, abs=0.5)
    assert got[rider]["rotation_deg"] == pytest.approx(720.0, abs=0.5)
    for row in got[ramp]["frames"]:
        want = 90 * _ramp(row["time_s"])
        assert abs(row["rotation_deg"]) == pytest.approx(want, abs=0.05), row
    for row in got[swing]["frames"]:
        want = 15 * (1 - math.cos(4 * math.pi * row["time_s"]))
        assert abs(row["rotation_deg"]) == pytest.approx(want, abs=0.05), row
    assert refused["status"] == "error" and refused["error_type"] == "invalid_input"


@pytest.mark.asyncio
async def test_linear_motor_motions(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    block = str(tmp_path / "motor_block.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(-20, 0, 20, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.save_file(block)).is_success
    scratch.written_files.append(block)
    assert (await adapter.create_assembly()).is_success
    for i in range(3):
        assert (await adapter.insert_component(block, 0, 100.0 * i, 0)).is_success
    base, steady, step = sorted((await adapter.list_components()).data)
    for slider in (steady, step):
        for plane in ("Front Plane", "Right Plane"):
            made = await adapter.add_mate(base, slider, plane, plane, "coincident")
            assert made.is_success, made.error

    await _ok(
        tools["create_motion_study"],
        {"name": "Slides", "duration_s": 1.0, "gravity": None},
        "motion study",
    )
    top = [0, 30, 10]
    await _ok(
        tools["add_motion_motor"],
        {
            "component": steady,
            "face_point_mm": top,
            "motor_type": "linear",
            "speed_mm_s": 10,
        },
        "steady: 10 mm/s",
    )
    await _ok(
        tools["add_motion_motor"],
        {
            "component": step,
            "face_point_mm": top,
            "motor_type": "linear",
            "motion": "distance",
            "distance_mm": 20,
            "start_s": 0.2,
            "duration_s": 0.5,
        },
        "step: 20 mm from 0.2 s over 0.5 s",
    )
    side = await tools["add_motion_motor"](
        {
            "component": steady,
            "face_point_mm": top,
            "motor_type": "linear",
            "speed_rpm": 60,
        }
    )
    evidence("linear motor given rpm (refused)", side)
    await _ok(tools["run_motion_study"], {}, "run")
    read = await _ok(
        tools["get_motion_results"],
        {"components": [steady, step], "max_samples": 26},
        "results",
    )

    got = read["components"]
    assert got[steady]["displacement_mm"] == pytest.approx([0.0, 10.0, 0.0], abs=0.01)
    assert got[step]["displacement_mm"] == pytest.approx([0.0, 20.0, 0.0], abs=0.01)
    y0 = got[step]["frames"][0]["origin_mm"][1]
    for row in got[step]["frames"]:
        want = y0 + 20 * _ramp(row["time_s"])
        assert row["origin_mm"][1] == pytest.approx(want, abs=0.01), row
    assert side["status"] == "error" and side["error_type"] == "invalid_input"
