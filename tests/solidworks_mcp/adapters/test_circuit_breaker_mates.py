"""The mate methods pass through CircuitBreakerAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter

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

    def __getattr__(self, name: str) -> Any:
        async def call(*args: Any) -> AdapterResult[dict]:
            self.calls.append((name, args))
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
