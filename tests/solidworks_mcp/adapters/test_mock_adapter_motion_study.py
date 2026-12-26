"""Mock-adapter parity for motion studies."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


async def _assembly() -> MockSolidWorksAdapter:
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    assert (await adapter.create_assembly()).is_success
    for _ in range(3):
        assert (await adapter.insert_component("disc.SLDPRT")).is_success
    return adapter


@pytest.mark.asyncio
async def test_a_wheel_turns_and_a_block_falls() -> None:
    adapter = await _assembly()
    base, wheel, block = (await adapter.list_components()).data
    assert (await adapter.add_mate(base, wheel, mate_type="concentric")).is_success

    made = await adapter.create_motion_study("Spin", 1.0, "-y")
    motor = await adapter.add_motion_motor(wheel, [20, 0, 5], 60)
    early = await adapter.get_motion_results([wheel])
    ran = await adapter.run_motion_study("Spin")
    read = await adapter.get_motion_results([wheel, block, base], max_samples=6)

    assert made.data["gravity"]["direction"] == "-y"
    assert motor.data["speed_rad_s"] == 6.283185
    assert "has no results" in (early.error or "")
    assert ran.data == {
        "study": "Spin",
        "duration_s": 1.0,
        "frames": 25,
        "features": 2,
        "solve_seconds": 0.01,
    }
    got = read.data["components"]
    assert got[wheel]["rotation_deg"] == pytest.approx(360.0)
    assert len(got[wheel]["frames"]) == 6
    assert got[block]["displacement_mm"][1] == pytest.approx(-4903.3, abs=0.1)
    assert got[base]["displacement_mm"] == [0.0, 0.0, 0.0]


@pytest.mark.asyncio
async def test_mock_reuses_a_study_with_its_motors_and_gravity() -> None:
    adapter = await _assembly()
    _base, wheel, block = (await adapter.list_components()).data
    await adapter.create_motion_study("Spin", 1.0, "-y")
    await adapter.create_motion_study("Other", 1.0, None)
    off = await adapter.create_motion_study("Spin", 0.5, None)
    await adapter.create_motion_study("Other", 1.0, None)
    await adapter.add_motion_motor(wheel, [20, 0, 5], 60)
    same = await adapter.create_motion_study("Spin", 0.5, "-y")  # active again
    ran = await adapter.run_motion_study()
    kept = await adapter.create_motion_study("Other", 2.0, "-z")
    stale = await adapter.get_motion_results([block])
    rerun = await adapter.run_motion_study()

    assert "'Spin' already has gravity -y (Gravity), and gravity null" in (
        off.error or ""
    )
    assert same.data["duration_s"] == 0.5
    assert same.data["gravity"]["direction"] == "-y"
    assert ran.data["study"] == "Spin" and ran.data["features"] == 1
    assert kept.data["gravity"]["direction"] == "-z"
    assert "has no results" in (stale.error or "")
    assert rerun.data["features"] == 2 and rerun.data["duration_s"] == 2.0


@pytest.mark.asyncio
async def test_mock_motor_profiles() -> None:
    adapter = await _assembly()
    base, wheel, block = (await adapter.list_components()).data
    await adapter.create_motion_study("Drive", 1.0, None)
    arm = await adapter.add_motion_motor(block, [20, 0, 5], 60)
    ramp = await adapter.add_motion_motor(
        wheel,
        [20, 0, 5],
        profile={
            "motion": "distance",
            "distance_deg": 90,
            "start_s": 0.2,
            "duration_s": 0.5,
            "relative_to": block,
        },
    )
    ghost = await adapter.add_motion_motor(
        wheel, [20, 0, 5], 60, profile={"relative_to": "ghost-1"}
    )
    await adapter.set_component_state(base, fixed=False)
    slide = await adapter.add_motion_motor(
        base, [0, 30, 10], profile={"motor_type": "linear", "speed_mm_s": 10}
    )
    await adapter.run_motion_study()
    read = await adapter.get_motion_results([wheel, block, base], max_samples=6)
    # A loop of relative motors stops at the first repeat.
    await adapter.add_motion_motor(
        block, [20, 0, 5], 60, profile={"relative_to": wheel}
    )
    await adapter.run_motion_study()
    looped = await adapter.get_motion_results([wheel], max_samples=6)

    assert ramp.data == {
        "study": "Drive",
        "motor": "RotaryMotor2",
        "component": wheel,
        "motor_type": "rotary",
        "motion": "distance",
        "relative_to": block,
        "distance_deg": 90.0,
        "start_s": 0.2,
        "duration_s": 0.5,
    }
    assert arm.data["speed_rad_s"] == 6.283185
    assert "not found" in (ghost.error or "")
    assert slide.data["motor"] == "LinearMotor3"
    assert slide.data["speed_mm_s"] == 10.0
    got = read.data["components"]
    assert got[wheel]["rotation_deg"] == pytest.approx(360.0 + 90.0)
    assert got[block]["rotation_deg"] == pytest.approx(360.0)
    assert got[base]["rotation_deg"] == 0.0
    assert looped.data["components"][wheel]["rotation_deg"] == pytest.approx(450.0)


@pytest.mark.asyncio
async def test_mock_motion_refusals() -> None:
    empty = MockSolidWorksAdapter({})
    await empty.connect()
    assert (
        await empty.add_motion_motor("wheel", [0, 0, 0], 60)
    ).error == "No active model"
    assert (await empty.get_motion_results(["wheel"])).error == "No active model"
    assert (
        await empty.add_motion_damper("base", [0, 30, 10], "wheel", [0, 0, 10], 5e-4)
    ).error == "No active model"
    nothing = await empty.create_motion_study("S", 1)
    await empty.create_part()
    part = await empty.run_motion_study()

    adapter = await _assembly()
    base, wheel, _block = (await adapter.list_components()).data
    bad = await adapter.create_motion_study("S", 0)
    no_study = await adapter.add_motion_motor(wheel, [0, 0, 0], 60)
    no_run = await adapter.run_motion_study("Nope")
    no_read = await adapter.get_motion_results([wheel])
    await adapter.create_motion_study("Off", 0.2, None)
    fixed = await adapter.add_motion_motor(base, [0, 0, 0], 60)
    ghost = await adapter.add_motion_motor("ghost-1", [0, 0, 0], 60)
    bad_motor = await adapter.add_motion_motor(wheel, [0, 0, 0], 0)
    await adapter.set_component_state(base, fixed=False)
    floated = await adapter.add_motion_motor(base, [0, 0, 0], 60)
    await adapter.run_motion_study()
    no_names = await adapter.get_motion_results([])
    bad_samples = await adapter.get_motion_results([wheel], max_samples=1)
    unknown = await adapter.get_motion_results(["ghost-1"])
    still = await adapter.get_motion_results([wheel])

    assert nothing.error == "No active model"
    assert part.error == "run_motion_study works on an assembly."
    assert "duration_s must be" in (bad.error or "")
    assert "has: none" in (no_study.error or "")
    assert "No motion study named 'Nope'" in (no_run.error or "")
    assert no_read.error
    assert "is fixed" in (fixed.error or "")
    assert "not found" in (ghost.error or "")
    assert "speed_rpm must be" in (bad_motor.error or "")
    assert floated.is_success
    assert "components must name" in (no_names.error or "")
    assert "max_samples must be" in (bad_samples.error or "")
    assert "not found" in (unknown.error or "")
    assert still.data["components"][wheel]["displacement_mm"] == [0.0, 0.0, 0.0]


@pytest.mark.asyncio
async def test_a_mock_spring() -> None:
    adapter = await _assembly()
    base, _wheel, block = (await adapter.list_components()).data
    early = await adapter.add_motion_spring(base, [0, 0, 0], block, [0, 0, 0], 1, 0)
    await adapter.create_motion_study("Bounce", 1.0, None)
    made = await adapter.add_motion_spring(
        base, [0, 30, 10], block, [0, 0, 10], 0.01, 60
    )
    bad = await adapter.add_motion_spring(base, [0, 0, 0], base, [0, 0, 0], 1, 0)
    ghost = await adapter.add_motion_spring(base, [0, 0, 0], "ghost-1", [0, 0, 0], 1, 0)
    ran = await adapter.run_motion_study()
    empty = MockSolidWorksAdapter({})
    await empty.connect()
    nothing = await empty.add_motion_spring("a", [0, 0, 0], "b", [0, 0, 0], 1, 0)

    assert "has: none" in (early.error or "")
    assert made.data["spring"] == "LinearSpring1"
    assert made.data["components"] == [base, block]
    assert "two components" in (bad.error or "")
    assert "not found" in (ghost.error or "")
    assert ran.data["features"] == 1
    assert nothing.error == "No active model"


@pytest.mark.asyncio
async def test_a_mock_force() -> None:
    adapter = await _assembly()
    _base, _wheel, block = (await adapter.list_components()).data
    early = await adapter.add_motion_force(block, [0, 30, 10], 1)
    await adapter.create_motion_study("Push", 1.0, None)
    made = await adapter.add_motion_force(block, [0, 30, 10], 1)
    back = await adapter.add_motion_force(block, [0, 30, 10], -1)
    bad = await adapter.add_motion_force(block, [0, 30, 10], 0)
    ghost = await adapter.add_motion_force("ghost-1", [0, 0, 0], 1)
    ran = await adapter.run_motion_study()
    empty = MockSolidWorksAdapter({})
    await empty.connect()
    nothing = await empty.add_motion_force("a", [0, 0, 0], 1)

    assert "has: none" in (early.error or "")
    assert made.data["force"] == "Force1" and made.data["direction"] == [0.0, 1.0, 0.0]
    assert back.data["direction"] == [0.0, -1.0, 0.0]
    assert "force_n must be" in (bad.error or "")
    assert "not found" in (ghost.error or "")
    assert ran.data["features"] == 2
    assert nothing.error == "No active model"


@pytest.mark.asyncio
async def test_a_mock_torque_and_damper() -> None:
    adapter = await _assembly()
    base, wheel, block = (await adapter.list_components()).data
    early = await adapter.add_motion_torque(wheel, [20, 0, 5], 1)
    await adapter.create_motion_study("Load", 1.0, None)
    torque = await adapter.add_motion_torque(wheel, [20, 0, 5], 0.001)
    damper = await adapter.add_motion_damper(base, [0, 30, 10], block, [0, 0, 10], 5e-4)
    bad = await adapter.add_motion_torque(wheel, [20, 0, 5], 0)
    bad_damper = await adapter.add_motion_damper(base, [0, 0, 0], block, [0, 0, 0], 0)
    ghost = await adapter.add_motion_torque("ghost-1", [0, 0, 0], 1)
    ghost_damper = await adapter.add_motion_damper(
        base, [0, 0, 0], "ghost-1", [0, 0, 0], 1
    )
    ran = await adapter.run_motion_study()

    assert "has: none" in (early.error or "")
    assert torque.data["torque"] == "Torque1"
    assert damper.data["damper"] == "LinearDamper1"
    assert "torque_n_m must be" in (bad.error or "")
    assert "damping_n_s_mm must be" in (bad_damper.error or "")
    assert "not found" in (ghost.error or "") and "not found" in (
        ghost_damper.error or ""
    )
    assert ran.data["features"] == 2


@pytest.mark.asyncio
async def test_trace_circle_and_origin() -> None:
    adapter = await _assembly()
    wheel = (
        await adapter.insert_component("wheel.SLDPRT", x=30, anchor="origin")
    ).data["component"]
    await adapter.create_motion_study("Spin", 1, None)
    await adapter.add_motion_motor(wheel, [20, 0, 5], 60)
    assert (await adapter.trace_motion_point(wheel, samples=1)).error
    assert "has no results" in (await adapter.trace_motion_point(wheel)).error
    await adapter.run_motion_study()
    trace = (
        await adapter.trace_motion_point(wheel, [10, 0, 3], "Spin", 5, [35, 0, 3])
    ).data
    assert [r["time_s"] for r in trace["path"]] == [0, 0.25, 0.5, 0.75, 1]
    assert [r["y_mm"] for r in trace["path"]] == pytest.approx([0, 10, 0, -10, 0])
    assert trace["bounding_box_mm"] == {"min": [20, -10, 3], "max": [40, 10, 3]}
    assert trace["path_length_mm"] == pytest.approx(40 * 2**0.5)
    assert trace["max_distance_mm"] == pytest.approx(15)
    origin = (await adapter.trace_motion_point(wheel)).data
    assert origin["path"][0]["x_mm"] == 30
    assert len(origin["path"]) == 26
    assert origin["path_length_mm"] == 0


@pytest.mark.asyncio
async def test_motion_requires_an_assembly_and_finds_a_named_study():
    adapter = MockSolidWorksAdapter({})
    for result in (
        await adapter.add_motion_motor("disc", [20, 0, 5], 60),
        await adapter.add_motion_damper("base", [0, 0, 0], "disc", [1, 0, 0], 1),
        await adapter.get_motion_results(["disc"]),
    ):
        assert result.error == "No active model"
    adapter = await _assembly()
    _, wheel, _ = (await adapter.list_components()).data
    await adapter.create_motion_study("Spin", 1.0, "-y")
    assert (
        await adapter.add_motion_motor(wheel, [20, 0, 5], 60, study="Spin")
    ).is_success
