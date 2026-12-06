r"""Motion Analysis studies (add-motion-study), on real SolidWorks.

Three discs (r 20 mm, 10 mm thick) in an assembly: the first fixed; the
second mated concentric and coincident to it, so it can only turn; the
third free. The tools go through MCP as an agent would call them:

- a 1 s study with gravity -y and a 60 rpm motor on the hinged disc:
  it turns 6 x 60 = 360 deg (72 deg every 0.2 s) and does not move; the
  free disc falls g t^2 / 2 = 4 903.3 mm (196.1 mm at 0.2 s); the fixed one
  stays;
- a motor on the fixed disc is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_motion_study.py::test_a_wheel_turns_and_a_disc_falls

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _ok, _part_template, _tools

_G = 9.80665


@pytest.mark.asyncio
async def test_a_wheel_turns_and_a_disc_falls(scratch, tmp_path):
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
    for x, y in ((0.0, 0.0), (100.0, 0.0), (0.0, 200.0)):
        assert (await adapter.insert_component(disc, x, y, 0.0)).is_success
    # list_components' order is not the insertion order; the names are.
    base, wheel, free = sorted((await adapter.list_components()).data)
    made = await adapter.add_mate(
        base, wheel, mate_type="concentric", face_a=[20, 0, 5], face_b=[20, 0, 5]
    )
    assert made.is_success, made.error
    made = await adapter.add_mate(base, wheel, "Front Plane", "Front Plane")
    assert made.is_success, made.error

    await _ok(
        tools["create_motion_study"],
        {"name": "Spin", "duration_s": 1.0, "gravity": "-y"},
        "motion study",
    )
    await _ok(
        tools["add_motion_motor"],
        {"component": wheel, "face_point_mm": [20, 0, 5], "speed_rpm": 60},
        "60 rpm motor",
    )
    refused = await tools["add_motion_motor"](
        {"component": base, "face_point_mm": [20, 0, 5], "speed_rpm": 60}
    )
    evidence("motor on the fixed disc (refused)", refused)
    ran = await _ok(tools["run_motion_study"], {}, "run")
    read = await _ok(
        tools["get_motion_results"],
        {"components": [wheel, free, base], "max_samples": 6},
        "results",
    )

    got = read["components"]
    hand_drop = _G * 1.0**2 / 2 * 1000
    evidence("hand", {"rotation_deg": 360.0, "drop_mm": round(hand_drop, 2)})
    assert ran["frames"] == 25
    assert got[wheel]["rotation_deg"] == pytest.approx(360.0, abs=0.5)
    assert got[wheel]["average_speed_rpm"] == pytest.approx(60.0, rel=0.002)
    assert [r["rotation_deg"] for r in got[wheel]["frames"]] == pytest.approx(
        [0, 72, 144, 216, 288, 360], abs=0.5
    )
    assert max(abs(v) for v in got[wheel]["displacement_mm"]) < 0.01
    assert got[free]["displacement_mm"][1] == pytest.approx(-hand_drop, rel=0.001)
    fall_02 = got[free]["frames"][1]
    assert fall_02["time_s"] == pytest.approx(0.2)
    start = got[free]["frames"][0]["origin_mm"][1]
    assert start - fall_02["origin_mm"][1] == pytest.approx(
        _G * 0.2**2 / 2 * 1000, rel=0.001
    )
    assert got[base]["displacement_mm"] == [0.0, 0.0, 0.0]
    assert got[base]["rotation_deg"] == 0.0
    assert refused["status"] == "error" and refused["error_type"] == "invalid_input"
