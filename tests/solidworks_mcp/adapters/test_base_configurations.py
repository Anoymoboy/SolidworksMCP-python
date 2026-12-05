"""The base adapter's configuration defaults report a missing capability."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS = {
    "add_configuration": ("Long",),
    "activate_configuration": ("Long",),
    "delete_configuration": ("Long",),
    "get_dimension_in_configuration": ("D1@Boss-Extrude1", "Long"),
    "set_dimension_in_configurations": ("D1@Boss-Extrude1", 20.0, "all"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
