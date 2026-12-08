"""The component mass methods pass through ConnectionPoolAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "get_component_mass_properties": (["plate-1"],),
    "override_mass_properties": (1.25, [10.0, 20.0, 30.0], False),
    "add_bounding_box": ("Top Plane", True, False),
    "set_model_section": ("Front Plane", 5.0, True),
    "clear_model_section": (),
    "set_view": ("top", False, "wireframe"),
    "get_view": (),
    "create_material": (
        "Alloy",
        {"density_kg_m3": 2000.0},
        "Custom",
        "Shop",
        None,
        False,
        True,
    ),
    "delete_material": ("Alloy", "Shop"),
    "cast_rays": ([{"origin_mm": [0, 0, 0], "direction": [0, 0, 1]}],),
    "get_material_properties": ("Default",),
    "analyze_geometry": ("draft", [0.0, 1.0, 0.0], 2.0, None, 50),
    "convert_file_format": ("C:/a.sldprt", "step", "C:/a.step"),
    "batch_export": ("C:/in", "C:/out", "stl", ["*.sldprt"], True),
    "find_appearances": ("brushed",),
    "apply_appearance": ("oak", "face", [1.0, 2.0, 3.0]),
    "list_appearances": (),
    "remove_appearance": ("oak",),
    "remove_material": ("Default",),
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
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"m": name})

        return call


@pytest.mark.parametrize("method", sorted(_CALLS))
def test_pool_defines_its_own_passthrough(method: str) -> None:
    assert method in vars(ConnectionPoolAdapter)


@pytest.mark.asyncio
async def test_every_call_is_forwarded() -> None:
    stub = _Stub()
    pool = ConnectionPoolAdapter(adapter_factory=lambda: stub, max_size=1)
    await pool.connect()
    try:
        for method, args in _CALLS.items():
            result = await getattr(pool, method)(*args)
            assert result.data == {"m": method}
    finally:
        await pool.disconnect()

    assert stub.calls == list(_CALLS.items())
