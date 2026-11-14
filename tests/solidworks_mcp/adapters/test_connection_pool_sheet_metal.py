"""The sheet metal methods pass through ConnectionPoolAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter

_CALLS = {
    "create_base_flange": (
        "Sketch1",
        2.0,
        2.0,
        0.4,
        30.0,
        True,
        "k_factor",
        None,
        None,
        None,
        None,
        None,
    ),
    "set_sheet_metal_bend_parameters": ("bend_deduction", None, None, 3.5, None),
    "get_sheet_metal_parameters": (),
    "set_sheet_metal_flat": (False,),
    "add_edge_flange": (
        [[0, 20, 0]],
        15.0,
        90.0,
        "tangent_bend",
        "bend_outside",
        1.0,
        True,
        0.5,
        True,
        10.0,
        20.0,
    ),
    "add_hem": ([[0, -20, 0]], "open", "outside", 6.0, 1.0, 0.0, 0.0, 2.0, 3.0, 0.5),
    "add_closed_corner": ([[29, 16, 10]], "underlap", 0.2, 1.0, True),
    "add_sketched_bend": (
        [0, 0, 0],
        [[0, -20, 0], [0, 20, 0]],
        [-25, 0, 0],
        60.0,
        "bend_outside",
        1.5,
        True,
    ),
    "add_unfold": ([50, 2, 30], None),
    "add_fold": ([50, 2, 30], None),
    "insert_forming_tool": ("louver", [10, 0, 5], 90.0, True),
    "pattern_forming_tool": ("louver1", [1, 0, 0], 30.0, 3),
    "edit_flange_profile": (
        "Edge-Flange1",
        10.0,
        20.0,
        30.0,
        None,
        "obround",
        3.0,
        4.0,
    ),
    "set_bend_radius": ("Edge-Flange1", 5.0, "k_factor", 0.4, None, None, None),
    "apply_gauge_table": ("alu.xlsx", "Gauge 14", 2.0),
    "check_flat_pattern": (),
    "convert_to_sheet_metal": (
        [0, 40, 0],
        1.5,
        1.5,
        [[0, 40, 30]],
        True,
        0.5,
        "overlap",
        0.8,
    ),
    "add_jog": (
        [0, 0, 0],
        [[0, -20, 0], [0, 20, 0]],
        [-25, 0, 0],
        10.0,
        "inside",
        "bend_centerline",
        45.0,
        1.5,
        True,
    ),
    "add_miter_flange": (
        [[25, 0, 0]],
        [[50, 0, 0], [50, 15, 0]],
        0.5,
        True,
        "bend_outside",
        1.0,
    ),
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
