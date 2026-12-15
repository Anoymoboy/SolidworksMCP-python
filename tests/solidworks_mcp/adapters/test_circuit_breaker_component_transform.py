"""The component transform methods pass through CircuitBreakerAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "get_component_transform": ("arm-1",),
    "set_component_transform": ("arm-1", [1.0, 2.0, 3.0], [0, 0, 90], "origin"),
    "insert_component": ("a.sldprt", 1.0, 2.0, 3.0, [0, 0, 90], "origin", "Long"),
    "set_component_configuration": ("arm-1", "Long"),
    "verify_configuration_poses": (0.05,),
}


class _Stub:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    def __getattr__(self, name: str) -> Any:
        async def call(*args: Any) -> AdapterResult[dict]:
            self.calls.append((name, args))
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"m": name})

        return call


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_each_call_is_forwarded_with_its_arguments(method: str) -> None:
    stub = _Stub()

    result = await getattr(CircuitBreakerAdapter(adapter=stub), method)(*_CALLS[method])

    assert method in vars(CircuitBreakerAdapter)
    assert result.data == {"m": method}
    assert stub.calls == [(method, _CALLS[method])]
