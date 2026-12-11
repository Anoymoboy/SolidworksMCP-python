"""The simulation methods pass through CircuitBreakerAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "create_study": ("S", "static", "h", None),
    "set_study_material": ("AISI 1020", None, "S", "Plate-1"),
    "add_fixture": (["pr1:a"], "fixed", "S"),
    "add_load": (None, "force", 10.0, "Top Plane", True, "S", ["pipe[1]"], True, None),
    "add_remote_load": (
        ["pr1:a"],
        [10.0, 10.0, 10.0],
        [50.0, -50.0, 50.0],
        "rigid",
        "S",
    ),
    "mesh_study": ("draft", 2.0, "S", "standard"),
    "run_study": ("S",),
    "get_study_results": ("S", False),
    "set_study_beams": (["pipe[1]"], "truss", 27800.0, 1.0, 1.0, "S"),
    "add_gravity": ("Front Plane", True, 9.8, "S"),
    "add_contact_set": (["a"], ["b"], "free", "S"),
    "add_bolt_connector": ({"h": 1}, {"n": 1}, 10.0, 15.0, 2.0, "Alloy Steel", "S"),
    "add_pin_connector": (["a"], ["b"], True, "S"),
    "list_studies": (),
    "list_study_setup": ("S",),
    "remove_study_item": ("Force-1", "S"),
    "add_mesh_control": (["pr1:a"], None, 0.5, 1.5, "S"),
    "probe_study_results": ([[1.0, 2.0, 3.0]], "S"),
    "create_solid_copy": ("C:/parts/p_solid.sldprt",),
}


class _Stub:
    def __init__(self, fail: bool = False) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []
        self.fail = fail

    def __getattr__(self, name: str) -> Any:
        async def call(*args: Any) -> AdapterResult[dict]:
            self.calls.append((name, args))
            if self.fail:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR, error="no fixture"
                )
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"m": name})

        return call


@pytest.mark.parametrize("method", sorted(_CALLS))
def test_breaker_defines_its_own_passthrough(method: str) -> None:
    assert method in vars(CircuitBreakerAdapter)


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_each_call_is_forwarded_with_its_arguments(method: str) -> None:
    stub = _Stub()

    result = await getattr(CircuitBreakerAdapter(adapter=stub), method)(*_CALLS[method])

    assert result.data == {"m": method}
    assert stub.calls == [(method, _CALLS[method])]


@pytest.mark.asyncio
async def test_setup_errors_do_not_trip_the_breaker() -> None:
    stub = _Stub(fail=True)
    breaker = CircuitBreakerAdapter(adapter=stub)

    for _ in range(8):
        assert (await breaker.run_study("S")).error == "no fixture"

    assert len(stub.calls) == 8
