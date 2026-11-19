"""The weldment methods pass through ConnectionPoolAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter

_CALLS = {
    "create_3d_sketch": (),
    "add_3d_line": ([0, 0, 0], [0, 0, 400]),
    "list_weldment_profiles": ("iso", None),
    "add_structural_member": (
        "3DSketch1",
        "iso",
        "pipe",
        None,
        [{"segments": ["L"]}],
        "top_mid",
    ),
    "trim_extend_members": ("end_trim", [[0, 0, 0]], [[1, 1, 1]], "face", 0.0),
    "add_end_cap": ([300, 0, 20], 5.0, "outward", None, 0.4, None),
    "add_gusset": (
        [[100, 25, 0], [25, 100, 0]],
        50.0,
        50.0,
        5.0,
        "triangular",
        None,
        "both",
        "mid",
    ),
    "get_structural_member": ("pipe(1)",),
    "edit_structural_member": ("pipe(1)", "1.0 sch 40", None, None, None, "center"),
    "create_weldment_profile": ("Sketch1", "mcp", "flat tube", "1", None, False),
    "manage_cut_list": ("TUBE<1>", None, None, True, None, None),
    "insert_weldment_cut_list": ("Drawing View1", None, None, None),
    "add_3d_arc": ([0, 0, 0], [1, 1, 0], [2, 0, 0]),
    "get_sketch_lengths": ("3DSketch1",),
    "trim_members_to_plane": ([[0, 0, 0]], [0, 45, 0], None, None, False, 2.0),
    "miter_corner": ("3DSketch1", ["Line1", "Line2"], 1.5),
    "get_body_mass_properties": (None,),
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
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"ok": True})

        return call


@pytest.mark.parametrize("name", _CALLS)
def test_pool_defines_its_own_passthrough(name) -> None:
    assert name in vars(ConnectionPoolAdapter)


@pytest.mark.asyncio
async def test_every_call_is_forwarded() -> None:
    stub = _Stub()
    pool = ConnectionPoolAdapter(adapter_factory=lambda: stub, max_size=1)
    await pool.connect()
    try:
        for name, args in _CALLS.items():
            assert (await getattr(pool, name)(*args)).data == {"ok": True}
    finally:
        await pool.disconnect()

    assert stub.calls == list(_CALLS.items())
