"""The mate methods pass through ConnectionPoolAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "measure_clearance": ("a", ["b", "c"]),
    "sweep_mate": ("Distance1", 30, -10, 5, ["a", "b"], [("a", "b")], False),
    "insert_components": (
        [{"file_path": "block.sldprt", "x_mm": 1, "y_mm": 2, "z_mm": 3}],
    ),
    "add_mate": (
        "a",
        "b",
        "Front Plane",
        "Front Plane",
        "distance",
        "aligned",
        5,
        0,
        None,
        None,
        None,
        "Wrist-1",
    ),
    "list_mates": ("Wrist-1",),
    "edit_mate": ("Distance1", 30, None, True, "this"),
    "delete_mate": ("Distance1", "Wrist-1"),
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
