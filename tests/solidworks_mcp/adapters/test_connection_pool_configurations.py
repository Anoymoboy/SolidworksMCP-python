"""The configuration and equation methods pass through ConnectionPoolAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "add_configuration": ("Long", "Default", "the long one", False, True, "a child"),
    "list_display_states": (),
    "add_display_state": ("Blue",),
    "rename_display_state": ("Blue", "Red"),
    "apply_display_state": ("Blue",),
    "activate_configuration": ("Long",),
    "delete_configuration": ("Long",),
    "get_dimension_in_configuration": ("D1@Boss-Extrude1", "Long"),
    "set_dimension_in_configurations": ("D1@Boss-Extrude1", 20.0, ["Long"]),
    "list_equations": (),
    "add_equation": ('"Width" = 60',),
    "edit_equation": ('"Width" = 80', None, "Width"),
    "delete_equation": (0, None),
    "link_equation_file": ("C:/eq.txt", False),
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
