"""The base adapter's component mass defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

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
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
