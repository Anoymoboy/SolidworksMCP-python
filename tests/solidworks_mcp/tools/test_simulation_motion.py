"""The motion study tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.simulation import (
    AddMotionDamperInput,
    AddMotionForceInput,
    AddMotionMotorInput,
    AddMotionSpringInput,
    AddMotionTorqueInput,
    CreateMotionStudyInput,
    TraceMotionPointInput,
    register_simulation_tools,
)


def test_inputs_validate() -> None:
    assert CreateMotionStudyInput(name="S", duration_s=1, gravity="Y").gravity == "+y"
    assert CreateMotionStudyInput(name="S", duration_s=1, gravity=None).gravity is None
    for model, kwargs in (
        (TraceMotionPointInput, {"component": "wheel", "samples": 1}),
        (TraceMotionPointInput, {"component": "wheel", "samples": 3.5}),
        (TraceMotionPointInput, {"component": "wheel", "point_mm": [0, 1]}),
        (TraceMotionPointInput, {"component": "wheel", "reference_mm": [0, 1]}),
        (CreateMotionStudyInput, {"name": "S", "duration_s": 0}),
        (CreateMotionStudyInput, {"name": "S", "duration_s": 1, "gravity": "up"}),
        (
            AddMotionMotorInput,
            {"component": "w", "face_point_mm": [0, 0], "speed_rpm": 1},
        ),
        (
            AddMotionMotorInput,
            {"component": "w", "face_point_mm": [0, 0, 0], "speed_rpm": 0},
        ),
        (
            AddMotionMotorInput,
            {
                "component": "w",
                "face_point_mm": [0, 0, 0],
                "motion": "distance",
                "distance_deg": 90,
            },
        ),
        (
            AddMotionMotorInput,
            {
                "component": "w",
                "face_point_mm": [0, 0, 0],
                "motor_type": "linear",
                "speed_rpm": 60,
            },
        ),
        (
            AddMotionForceInput,
            {"component": "b", "face_point_mm": [0, 0, 0], "force_n": 0},
        ),
        (
            AddMotionTorqueInput,
            {"component": "w", "face_point_mm": [0, 0, 0], "torque_n_m": 0},
        ),
        (
            AddMotionDamperInput,
            {
                "component_a": "a",
                "face_point_a_mm": [0, 0, 0],
                "component_b": "b",
                "face_point_b_mm": [0, 0, 0],
                "damping_n_s_mm": 0,
            },
        ),
        (
            AddMotionSpringInput,
            {
                "component_a": "a",
                "face_point_a_mm": [0, 0, 0],
                "component_b": "b",
                "face_point_b_mm": [0, 0, 0],
                "stiffness_n_mm": 0,
                "free_length_mm": 1,
            },
        ),
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    for _ in range(3):
        await mock_adapter.insert_component("disc.SLDPRT", anchor="origin")
    base, wheel, block = (await mock_adapter.list_components()).data
    await mock_adapter.add_mate(base, wheel, mate_type="concentric")

    made = await tools["create_motion_study"]({"name": "Spin", "duration_s": 1.0})
    motor = await tools["add_motion_motor"](
        {"component": wheel, "face_point_mm": [20, 0, 5], "speed_rpm": 60}
    )
    spring = await tools["add_motion_spring"](
        {
            "component_a": base,
            "face_point_a_mm": [0, 30, 10],
            "component_b": block,
            "face_point_b_mm": [0, 0, 10],
            "stiffness_n_mm": 0.01,
            "free_length_mm": 60,
        }
    )
    force = await tools["add_motion_force"](
        {"component": block, "face_point_mm": [0, 30, 10], "force_n": 1}
    )
    torque = await tools["add_motion_torque"](
        {"component": wheel, "face_point_mm": [20, 0, 5], "torque_n_m": 0.001}
    )
    damper = await tools["add_motion_damper"](
        {
            "component_a": base,
            "face_point_a_mm": [0, 30, 10],
            "component_b": block,
            "face_point_b_mm": [0, 0, 10],
            "damping_n_s_mm": 0.0005,
        }
    )
    ramp = await tools["add_motion_motor"](
        {
            "component": block,
            "face_point_mm": [20, 0, 5],
            "motion": "distance",
            "distance_deg": 90,
            "duration_s": 0.5,
            "relative_to": wheel,
        }
    )
    await mock_adapter.set_component_state(base, fixed=False)
    swing = await tools["add_motion_motor"](
        {
            "component": base,
            "face_point_mm": [0, 30, 10],
            "motor_type": "linear",
            "motion": "oscillating",
            "amplitude_mm": 5,
            "frequency_hz": 2,
        }
    )
    slide = await tools["add_motion_motor"](
        {
            "component": block,
            "face_point_mm": [0, 30, 10],
            "motor_type": "linear",
            "speed_mm_s": -10,
        }
    )
    ran = await tools["run_motion_study"]({})
    read = await tools["get_motion_results"](
        {"components": [wheel, block], "max_samples": 3}
    )
    traced = await tools["trace_motion_point"](
        {
            "component": wheel,
            "study": "Spin",
            "point_mm": [5, 0, 0],
            "reference_mm": [0, 0, 0],
            "samples": 6,
        }
    )
    assert traced["status"] == "success"
    assert len(traced["data"]["path"]) == 6
    assert traced["data"]["max_distance_mm"] == pytest.approx(5)
    blank = await tools["run_motion_study"]()

    assert made["message"] == "Motion study Spin: 1.0 s, gravity -y"
    assert motor["message"] == f"Added RotaryMotor1: {wheel} at 60.0 rpm"
    assert ramp["message"] == (
        f"Added RotaryMotor2: {block} by 90.0 deg from 0.0 s over 0.5 s, then "
        f"held, relative to {wheel}"
    )
    assert swing["message"] == f"Added LinearMotor3: {base} swings 5.0 mm at 2.0 Hz"
    assert slide["message"] == f"Added LinearMotor3: {block} at -10.0 mm/s"
    assert spring["message"] == (
        f"Added LinearSpring1 between {base} and {block}: 0.01 N/mm, free length 60.0 mm"
    )
    assert force["message"] == f"Added Force1: 1.0 N on {block} along [0.0, 1.0, 0.0]"
    assert torque["message"] == f"Added Torque1: 0.001 N.m on {wheel}"
    assert damper["message"] == (
        f"Added LinearDamper1 between {base} and {block}: 0.0005 N.s/mm"
    )
    assert ran["message"] == "Calculated Spin: 1.0 s in 25 frames"
    assert read["message"] == (
        f"{wheel} moved [0.0, 0.0, 0.0] mm, turned 360.0 deg; "
        f"{block} moved [0.0, -4903.325, 0.0] mm, turned 0.0 deg. Whether the "
        "assembly changed since the study was calculated is not checked: after "
        "any change call run_motion_study first"
    )
    assert blank["status"] == "success"
