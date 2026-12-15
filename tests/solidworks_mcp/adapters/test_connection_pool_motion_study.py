"""The motion methods pass through ConnectionPoolAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter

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
