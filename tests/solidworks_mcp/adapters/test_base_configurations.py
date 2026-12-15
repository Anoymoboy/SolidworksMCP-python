"""The base adapter's configuration and equation defaults report a missing capability."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS = {
    "add_configuration": ("Long",),
    "list_display_states": (),
    "add_display_state": ("Blue",),
    "rename_display_state": ("Blue", "Red"),
    "apply_display_state": ("Blue",),
    "activate_configuration": ("Long",),
    "delete_configuration": ("Long",),
    "get_dimension_in_configuration": ("D1@Boss-Extrude1", "Long"),
    "set_dimension_in_configurations": ("D1@Boss-Extrude1", 20.0, "all"),
    "list_equations": (),
    "add_equation": ('"Width" = 60',),
    "edit_equation": ('"Width" = 80', 0),
    "delete_equation": (None, "Width"),
    "link_equation_file": ("C:/eq.txt", True),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
