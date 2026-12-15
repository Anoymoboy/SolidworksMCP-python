"""The configuration and equation methods pass through CircuitBreakerAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "add_configuration": ("Long", "Default", "the long one", False, True, "a child"),
    "list_display_states": (),
    "add_display_state": ("Blue",),
    "rename_display_state": ("Blue", "Red"),
    "apply_display_state": ("Blue",),
    "activate_configuration": ("Long",),
    "delete_configuration": ("Long",),
    "get_dimension_in_configuration": ("D1@Boss-Extrude1", "Long"),
    "set_dimension_in_configurations": ("D1@Boss-Extrude1", 20.0, ["Long"]),
    "list_equations": (),
    "add_equation": ('"Width" = 60',),
    "edit_equation": ('"Width" = 80', None, "Width"),
    "delete_equation": (0, None),
    "link_equation_file": ("C:/eq.txt", False),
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
