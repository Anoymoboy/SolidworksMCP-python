"""The flow simulation methods pass through CircuitBreakerAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter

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


class _Stub:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def __getattr__(self, name: str) -> Any:
        async def call(*args: Any) -> AdapterResult[dict]:
            self.calls.append((name, args))
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"m": name})

        return call


@pytest.mark.parametrize("method", sorted(_CALLS))
def test_breaker_defines_its_own_passthrough(method: str) -> None:
    assert method in vars(CircuitBreakerAdapter)


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_each_call_is_forwarded_with_its_arguments(method: str) -> None:
    stub = _Stub()

    result = await getattr(CircuitBreakerAdapter(adapter=stub), method)(*_CALLS[method])

    assert result.data == {"m": method}
    assert stub.calls == [(method, _CALLS[method])]
