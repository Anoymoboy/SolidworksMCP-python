"""The base adapter's flow simulation defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "create_flow_project": ("Pipe", "internal_water"),
    "add_flow_boundary": (["pr1:a"], "inlet_velocity", 0.01, "Pipe", 300.0),
    "set_flow_heat_transfer": (True, r"Pre-Defined\Metals\Aluminum", "Pipe"),
    "add_flow_heat_source": (["pr1:a"], "power", 1.0, "Pipe"),
    "set_flow_ambient": ([0.075, 0.0, 0.0], 101325.0, 293.2, "Drag"),
    "set_flow_mesh": (5, "Drag"),
    "add_flow_lids": ([[10.0, 0.0, 0.0]], 3.0),
    "export_flow_plot": (
        "velocity",
        "xy",
        0.0,
        [-6.0, 6.0, 0.0, 200.0],
        "C:\\out\v.png",
        100,
        "Pipe",
    ),
    "add_flow_goal": (["pr1:a"], "static_pressure", "average", "Pipe"),
    "run_flow_project": ("Pipe",),
    "get_flow_results": ("Pipe",),
    "get_flow_field": (["velocity"], [[0.0, 150.0, 0.0]], "Pipe"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
