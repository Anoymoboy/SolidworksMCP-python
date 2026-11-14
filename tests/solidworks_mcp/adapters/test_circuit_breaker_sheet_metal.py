"""The sheet metal methods pass through CircuitBreakerAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter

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
    "set_sheet_metal_flat": (True,),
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
    "add_unfold": ([50, 2, 30], [[99, 1, 30]]),
    "add_fold": ([50, 2, 30], ["BaseBend1"]),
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
    def __init__(self, status: AdapterResultStatus) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.status = status

    def __getattr__(self, name: str) -> Any:
        async def call(*args: Any) -> AdapterResult[dict]:
            self.calls.append((name, args))
            return AdapterResult(status=self.status, data={"ok": True}, error="no")

        return call


@pytest.mark.parametrize("name", _CALLS)
def test_breaker_defines_its_own_passthrough(name) -> None:
    assert name in vars(CircuitBreakerAdapter)


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "args"), _CALLS.items())
async def test_each_call_is_forwarded_with_its_arguments(name, args) -> None:
    stub = _Stub(AdapterResultStatus.SUCCESS)

    result = await getattr(CircuitBreakerAdapter(adapter=stub), name)(*args)

    assert result.is_success
    assert stub.calls == [(name, args)]


@pytest.mark.asyncio
async def test_reading_parameters_of_a_plain_part_does_not_trip_the_breaker() -> None:
    stub = _Stub(AdapterResultStatus.ERROR)
    breaker = CircuitBreakerAdapter(adapter=stub)

    for _ in range(8):
        assert (await breaker.get_sheet_metal_parameters()).error == "no"

    assert len(stub.calls) == 8  # every call reached the adapter
