"""The drawing dimension methods pass through CircuitBreakerAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "add_dimension": (
        "Drawing View1",
        "horizontal",
        [[0, 20, 10], [35, 20, 10]],
        12.0,
        ["center", "max"],
    ),
    "auto_dimension_view": ("Drawing View1", "chain"),
    "add_hole_callout": ("Drawing View1", [35, 20, 10], 8.0),
    "analyze_drawing_dimensions": (),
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
