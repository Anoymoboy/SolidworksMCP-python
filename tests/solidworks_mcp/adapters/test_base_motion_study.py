"""The base adapter's motion defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "create_motion_study": ("Spin", 1.0, "-y"),
    "add_motion_motor": (
        "wheel-1",
        [20.0, 0.0, 5.0],
        60.0,
        "Spin",
        {"motor_type": "rotary"},
    ),
    "add_motion_spring": (
        "a-1",
        [0.0, 30.0, 10.0],
        "b-1",
        [0.0, 0.0, 10.0],
        0.01,
        60.0,
        "Spin",
    ),
    "add_motion_force": ("b-1", [0.0, 30.0, 10.0], 1.0, "Spin"),
    "add_motion_torque": ("d-1", [20.0, 0.0, 5.0], 0.001, "Spin"),
    "add_motion_damper": (
        "a-1",
        [0.0, 30.0, 10.0],
        "b-1",
        [0.0, 0.0, 10.0],
        5e-4,
        "Spin",
    ),
    "run_motion_study": ("Spin",),
    "trace_motion_point": ("wheel-1", [5, 0, 2], "Spin", 10, [1, 2, 3]),
    "get_motion_results": (["wheel-1"], "Spin", 10),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
