"""The weldment methods pass through CircuitBreakerAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter

_GROUPS = [{"segments": ["Line1"], "corner_treatment": "miter"}]
_CALLS = {
    "create_3d_sketch": (),
    "add_3d_line": ([0, 0, 0], [0, 0, 400]),
    "list_weldment_profiles": ("ansi inch", "square tube"),
    "add_structural_member": (
        "3DSketch1",
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
        _GROUPS,
        "bottom_mid",
    ),
    "trim_extend_members": ("end_butt1", [[200, 25, 0]], [[25, 150, 0]], "bodies", 2.0),
    "add_end_cap": ([300, 0, 20], 5.0, "inward", 3.0, 0.5, 1.0),
    "add_gusset": (
        [[100, 25, 0], [25, 100, 0]],
        50.0,
        40.0,
        5.0,
        "polygonal",
        20.0,
        "side1",
        "end",
    ),
    "get_structural_member": ("square tube 2 x 2 x 0.25(1)",),
    "edit_structural_member": (
        "square tube 2 x 2 x 0.25(1)",
        None,
        "ansi inch",
        "rectangular tube",
        [{"group": 1, "rotation_deg": 90.0}],
        [0.0, -36.0],
    ),
    "create_weldment_profile": (
        "Sketch1",
        "mcp",
        "flat tube",
        "40 x 20 x 3",
        "MY TUBE",
        True,
    ),
    "manage_cut_list": ("TUBE<1>", "Rails", {"FINISH": "BLACK"}, True, False, True),
    "insert_weldment_cut_list": ("Drawing View1", "t.sldwldtbt", 20.0, 30.0),
    "add_3d_arc": ([0, 0, 0], [1, 1, 0], [2, 0, 0]),
    "get_sketch_lengths": ("3DSketch1",),
    "trim_members_to_plane": ([[0, 0, 0]], None, [0, 45, 0], [0, 1, 0], True, 4.0),
    "miter_corner": ("3DSketch1", ["Line1", "Line2"], 3.0),
    "get_body_mass_properties": ([[0, 0, 0]],),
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
async def test_an_unknown_standard_does_not_trip_the_breaker() -> None:
    stub = _Stub(AdapterResultStatus.ERROR)
    breaker = CircuitBreakerAdapter(adapter=stub)

    for _ in range(8):
        assert (await breaker.list_weldment_profiles("din")).error == "no"

    assert len(stub.calls) == 8
