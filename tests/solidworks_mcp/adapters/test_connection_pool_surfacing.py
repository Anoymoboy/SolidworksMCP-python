"""The surfacing methods pass through ConnectionPoolAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter

from .surfacing_calls import SURFACING_CALLS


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
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"ok": True})

        return call


@pytest.mark.parametrize("name", SURFACING_CALLS)
def test_pool_defines_its_own_passthrough(name) -> None:
    assert name in vars(ConnectionPoolAdapter)


@pytest.mark.asyncio
async def test_every_call_is_forwarded() -> None:
    stub = _Stub()
    pool = ConnectionPoolAdapter(adapter_factory=lambda: stub, max_size=1)
    await pool.connect()
    try:
        for name, args in SURFACING_CALLS.items():
            assert (await getattr(pool, name)(*args)).data == {"ok": True}
    finally:
        await pool.disconnect()

    assert stub.calls == list(SURFACING_CALLS.items())
