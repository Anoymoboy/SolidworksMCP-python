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


@pytest.mark.asyncio
async def test_a_spring_swings_a_block(scratch, tmp_path):
    """A 0.1872 kg steel block on a 0.01 N/mm spring, stretched 10 mm.

    Two 40 x 30 x 20 mm Plain Carbon Steel blocks, the second 100 mm up and
    mated coincident (Front and Right Planes) so it only slides along y; the
    spring joins the first's top face to the second's bottom face, 70 mm
    apart, free length 60 mm; no gravity. Hand: omega = sqrt(k / m) =
    7.309 rad/s (T = 0.8597 s), y(t) = y0 - 10 + 10 cos(omega t) mm.
    """
    import math

    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    block = str(tmp_path / "motion_block.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(-20, 0, 20, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.set_material("Plain Carbon Steel")).is_success
    assert (await adapter.save_file(block)).is_success
    scratch.written_files.append(block)
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(block, 0.0, 0.0, 0.0)).is_success
    assert (await adapter.insert_component(block, 0.0, 100.0, 0.0)).is_success
    base, slider = sorted((await adapter.list_components()).data)
    for plane in ("Front Plane", "Right Plane"):
        made = await adapter.add_mate(base, slider, plane, plane, "coincident")
        assert made.is_success, made.error

    await _ok(
        tools["create_motion_study"],
        {"name": "Bounce", "duration_s": 2.0, "gravity": None},
        "motion study, no gravity",
    )
    await _ok(
        tools["add_motion_spring"],
        {
            "component_a": base,
            "face_point_a_mm": [0, 30, 10],
            "component_b": slider,
            "face_point_b_mm": [0, 0, 10],
            "stiffness_n_mm": 0.01,
            "free_length_mm": 60,
        },
        "spring",
    )
    await _ok(tools["run_motion_study"], {}, "run")
    read = await _ok(
        tools["get_motion_results"],
        {"components": [slider], "max_samples": 51},
        "results",
    )

    mass = 7800 * 40 * 30 * 20 * 1e-9
    omega = math.sqrt(10.0 / mass)
    rows = read["components"][slider]["frames"]
    y0 = rows[0]["origin_mm"][1]
    hand = [y0 - 10 + 10 * math.cos(omega * r["time_s"]) for r in rows]
    evidence(
        "hand",
        {"omega_rad_s": round(omega, 4), "period_s": round(2 * math.pi / omega, 4)},
    )
    assert len(rows) == 51
    for row, want in zip(rows, hand, strict=True):
        assert row["origin_mm"][1] == pytest.approx(want, abs=0.05)
    assert min(r["origin_mm"][1] for r in rows) == pytest.approx(y0 - 20, abs=0.2)


@pytest.mark.asyncio
async def test_a_force_pushes_a_block(scratch, tmp_path):
    """1 N along +y on a 0.1872 kg block that slides along y, no gravity.

    The same two blocks as the spring test; the force on the slider's top
    face (outward normal +y). Hand: y(t) = y0 + F t^2 / (2 m): 106.84 mm at
    0.2 s, 2 670.9 mm at 1 s. Pushing into the face (-1 N) moves it -y.
    """
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    block = str(tmp_path / "motion_block.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(-20, 0, 20, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.set_material("Plain Carbon Steel")).is_success
    assert (await adapter.save_file(block)).is_success
    scratch.written_files.append(block)
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(block, 0.0, 0.0, 0.0)).is_success
    assert (await adapter.insert_component(block, 0.0, 100.0, 0.0)).is_success
    base, slider = sorted((await adapter.list_components()).data)
    for plane in ("Front Plane", "Right Plane"):
        made = await adapter.add_mate(base, slider, plane, plane, "coincident")
        assert made.is_success, made.error

    async def push(name, force_n):  # noqa: ANN001, ANN202
        await _ok(
            tools["create_motion_study"],
            {"name": name, "duration_s": 1.0, "gravity": None},
            f"study {name}",
        )
        await _ok(
            tools["add_motion_force"],
            {"component": slider, "face_point_mm": [0, 30, 10], "force_n": force_n},
            f"{force_n} N",
        )
        await _ok(tools["run_motion_study"], {"study": name}, f"run {name}")
        read = await _ok(
            tools["get_motion_results"],
            {"components": [slider], "study": name, "max_samples": 6},
            f"results {name}",
        )
        return read["components"][slider]

    pulled = await push("Pull", 1.0)
    pushed = await push("Push", -1.0)

    mass = 7800 * 40 * 30 * 20 * 1e-9
    hand = {t: 1.0 * t**2 / (2 * mass) * 1000 for t in (0.2, 1.0)}
    evidence("hand", {f"{t} s": round(v, 2) for t, v in hand.items()})
    rows = pulled["frames"]
    y0 = rows[0]["origin_mm"][1]
    assert rows[1]["time_s"] == pytest.approx(0.2)
    assert rows[1]["origin_mm"][1] - y0 == pytest.approx(hand[0.2], rel=0.001)
    assert pulled["displacement_mm"][1] == pytest.approx(hand[1.0], rel=0.001)
    assert pushed["displacement_mm"][1] == pytest.approx(-hand[1.0], rel=0.001)


@pytest.mark.asyncio
async def test_a_torque_spins_a_disc_up(scratch, tmp_path):
    """0.001 N.m on a hinged steel disc (r 20 mm, 10 mm thick), no gravity.

    m = 7800 pi 0.02^2 0.01 = 0.09802 kg, I = m r^2 / 2 = 1.9604e-5 kg.m^2:
    alpha = T / I = 51.01 rad/s^2, theta = alpha t^2 / 2: 58.45 deg at
    0.2 s, 1 461.4 deg at 1 s.
    """
    import math

    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    disc = str(tmp_path / "motion_disc.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_circle(0, 0, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    assert (await adapter.set_material("Plain Carbon Steel")).is_success
    assert (await adapter.save_file(disc)).is_success
    scratch.written_files.append(disc)
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(disc, 0.0, 0.0, 0.0)).is_success
    assert (await adapter.insert_component(disc, 100.0, 0.0, 0.0)).is_success
    base, wheel = sorted((await adapter.list_components()).data)
    made = await adapter.add_mate(
        base, wheel, mate_type="concentric", face_a=[20, 0, 5], face_b=[20, 0, 5]
    )
    assert made.is_success, made.error
    assert (
        await adapter.add_mate(base, wheel, "Front Plane", "Front Plane")
    ).is_success

    await _ok(
        tools["create_motion_study"],
        {"name": "Spin up", "duration_s": 1.0, "gravity": None},
        "study",
    )
    await _ok(
        tools["add_motion_torque"],
        {"component": wheel, "face_point_mm": [20, 0, 5], "torque_n_m": 0.001},
        "torque",
    )
    await _ok(tools["run_motion_study"], {}, "run")
    read = await _ok(
        tools["get_motion_results"],
        {"components": [wheel], "max_samples": 6},
        "results",
    )

    mass = 7800 * math.pi * 0.02**2 * 0.01
    alpha = 0.001 / (mass * 0.02**2 / 2)
    hand = [math.degrees(alpha * t**2 / 2) for t in (0, 0.2, 0.4, 0.6, 0.8, 1.0)]
    evidence("hand (deg)", [round(v, 2) for v in hand])
    rows = read["components"][wheel]["frames"]
    assert [r["rotation_deg"] for r in rows] == pytest.approx(hand, rel=0.002, abs=0.05)


@pytest.mark.asyncio
async def test_a_damper_settles_a_spring(scratch, tmp_path):
    """The spring test's block with a 5e-4 N.s/mm damper alongside.

    omega_n = 7.309 rad/s, zeta = c / (2 m omega_n) = 0.1827, omega_d =
    7.186 rad/s: y = y0 - 10 + 10 e^(-zeta omega_n t) (cos omega_d t +
    zeta omega_n / omega_d sin omega_d t) mm; 69.63 mm (y0 85) at 0.4 s.
    """
    import math

    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    block = str(tmp_path / "motion_block.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(-20, 0, 20, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.set_material("Plain Carbon Steel")).is_success
    assert (await adapter.save_file(block)).is_success
    scratch.written_files.append(block)
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(block, 0.0, 0.0, 0.0)).is_success
    assert (await adapter.insert_component(block, 0.0, 100.0, 0.0)).is_success
    base, slider = sorted((await adapter.list_components()).data)
    for plane in ("Front Plane", "Right Plane"):
        assert (await adapter.add_mate(base, slider, plane, plane)).is_success
    ends = {
        "component_a": base,
        "face_point_a_mm": [0, 30, 10],
        "component_b": slider,
        "face_point_b_mm": [0, 0, 10],
    }

    await _ok(
        tools["create_motion_study"],
        {"name": "Settle", "duration_s": 2.0, "gravity": None},
        "study",
    )
    await _ok(
        tools["add_motion_spring"],
        {**ends, "stiffness_n_mm": 0.01, "free_length_mm": 60},
        "spring",
    )
    damper = await _ok(
        tools["add_motion_damper"], {**ends, "damping_n_s_mm": 5e-4}, "damper"
    )
    await _ok(tools["run_motion_study"], {}, "run")
    read = await _ok(
        tools["get_motion_results"],
        {"components": [slider], "max_samples": 51},
        "results",
    )

    mass = 7800 * 40 * 30 * 20 * 1e-9
    wn = math.sqrt(10.0 / mass)
    zeta = 0.5 / (2 * mass * wn)
    wd = wn * math.sqrt(1 - zeta**2)
    rows = read["components"][slider]["frames"]
    y0 = rows[0]["origin_mm"][1]

    def swing(t: float) -> float:
        decay = math.exp(-zeta * wn * t)
        return 10 * decay * (math.cos(wd * t) + zeta * wn / wd * math.sin(wd * t))

    evidence("hand", {"zeta": round(zeta, 4), "omega_d": round(wd, 4)})
    assert damper["damping_n_s_mm"] == pytest.approx(5e-4)
    assert "Damper" in damper["damper"], damper
    for row in rows:
        want = y0 - 10 + swing(row["time_s"])
        assert row["origin_mm"][1] == pytest.approx(want, abs=0.05)
