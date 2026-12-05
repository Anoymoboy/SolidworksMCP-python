"""The part feature methods pass through ConnectionPoolAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "add_shell": (["pr1:a"], 2.0, True),
    "add_draft": (["pr1:a"], "Top Plane", 5.0, True),
    "add_rib": (3.0, False, "normal", True, "Sketch3"),
    "pattern_linear": (["C"], "Axis1", 4, 20.0, True, "Top Plane", 2, 15.0, True),
    "add_hole": ([[0.0, 20.0, 0.0]], "tapped", "M6", None, "blind", 12.0, 10.0),
    "add_cosmetic_thread": ([60.0, 10.0, 0.0], "M20", 30.0),
    "combine_bodies": ("subtract", [[1.0, 0.0, 0.0]], [0.0, 0.0, 0.0]),
    "split_body": ("Right Plane",),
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
