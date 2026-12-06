"""The flow simulation methods pass through ConnectionPoolAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter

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

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        return None

    def is_connected(self) -> bool:
        return True

    def __getattr__(self, name: str) -> Any:
        async def call(*args: Any) -> AdapterResult[dict]:
            self.calls.append((name, args))
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"m": name})

        return call


@pytest.mark.parametrize("method", sorted(_CALLS))
def test_pool_defines_its_own_passthrough(method: str) -> None:
    assert method in vars(ConnectionPoolAdapter)


@pytest.mark.asyncio
async def test_every_call_is_forwarded() -> None:
    stub = _Stub()
    pool = ConnectionPoolAdapter(adapter_factory=lambda: stub, max_size=1)
    await pool.connect()
    try:
        for method, args in _CALLS.items():
            result = await getattr(pool, method)(*args)
            assert result.data == {"m": method}
    finally:
        await pool.disconnect()

    assert stub.calls == list(_CALLS.items())
