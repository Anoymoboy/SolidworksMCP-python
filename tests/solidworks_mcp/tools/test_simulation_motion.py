"""The motion study tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.simulation import (
    AddMotionMotorInput,
    CreateMotionStudyInput,
    register_simulation_tools,
)


def test_inputs_validate() -> None:
    assert CreateMotionStudyInput(name="S", duration_s=1, gravity="Y").gravity == "+y"
    assert CreateMotionStudyInput(name="S", duration_s=1, gravity=None).gravity is None
    for model, kwargs in (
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
    ):
        with pytest.raises(ValueError):
            model(**kwargs)


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_simulation_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    for _ in range(3):
        await mock_adapter.insert_component("disc.SLDPRT")
    base, wheel, block = (await mock_adapter.list_components()).data
    await mock_adapter.add_mate(base, wheel, mate_type="concentric")

    made = await tools["create_motion_study"]({"name": "Spin", "duration_s": 1.0})
    motor = await tools["add_motion_motor"](
        {"component": wheel, "face_point_mm": [20, 0, 5], "speed_rpm": 60}
    )
    ran = await tools["run_motion_study"]({})
    read = await tools["get_motion_results"](
        {"components": [wheel, block], "max_samples": 3}
    )
    blank = await tools["run_motion_study"]()

    assert made["message"] == "Motion study Spin: 1.0 s, gravity -y"
    assert motor["message"] == f"Added RotaryMotor1: {wheel} at 60.0 rpm"
    assert ran["message"] == "Calculated Spin: 1.0 s in 25 frames"
    assert read["message"] == (
        f"{wheel} moved [0.0, 0.0, 0.0] mm, turned 360.0 deg; "
        f"{block} moved [0.0, -4903.325, 0.0] mm, turned 0.0 deg"
    )
    assert blank["status"] == "success"
