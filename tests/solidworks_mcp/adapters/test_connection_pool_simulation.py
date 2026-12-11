"""The simulation methods pass through ConnectionPoolAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "create_study": ("S", "frequency", "none", 4),
    "set_study_material": ("AISI 1020", None, "S", "Plate-1"),
    "add_fixture": (["pr1:a"], "fixed", "S"),
    "add_load": (["pr1:a"], "pressure", 2.0, "normal", False, None, None, False, None),
    "add_remote_load": (
        ["pr1:a"],
        [0.0, 0.0, 5.0],
        [0.0, 0.0, 0.0],
        "distributed",
        None,
    ),
    "mesh_study": ("high", None, None, None),
    "run_study": (None,),
    "get_study_results": (None, False),
    "set_study_beams": ("all", "beam", None, None, None, None),
    "add_gravity": ("Top Plane", False, None, None),
    "add_contact_set": (["a"], ["b"], "no_penetration", None),
    "add_bolt_connector": ({"h": 1}, {"n": 1}, 10.0, None, 1.0, "Alloy Steel", None),
    "add_pin_connector": (["a"], ["b"], False, None),
    "list_studies": (),
    "list_study_setup": ("S",),
    "remove_study_item": ("Force-1", "S"),
    "add_mesh_control": (["pr1:a"], None, 0.5, 1.5, "S"),
    "probe_study_results": ([[1.0, 2.0, 3.0]], "S"),
    "create_solid_copy": (None,),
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
