"""The surfacing methods pass through CircuitBreakerAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter

from .surfacing_calls import SURFACING_CALLS


class _Stub:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def __getattr__(self, name: str) -> Any:
        async def call(*args: Any) -> AdapterResult[dict]:
            self.calls.append((name, args))
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"ok": True})

        return call


@pytest.mark.parametrize("name", SURFACING_CALLS)
def test_breaker_defines_its_own_passthrough(name) -> None:
    assert name in vars(CircuitBreakerAdapter)


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "args"), SURFACING_CALLS.items())
async def test_each_call_is_forwarded_with_its_arguments(name, args) -> None:
    stub = _Stub()

    result = await getattr(CircuitBreakerAdapter(adapter=stub), name)(*args)

    assert result.is_success
    assert stub.calls == [(name, args)]


@pytest.mark.asyncio
async def test_add_spline_forwards_closed() -> None:
    stub = _Stub()
    points = [{"x": 0, "y": 0, "z": 0}, {"x": 1, "y": 1, "z": 1}]

    await CircuitBreakerAdapter(adapter=stub).add_spline(points, True)

    assert stub.calls == [("add_spline", (points, True))]
