"""The base adapter's weldment defaults report a missing capability."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS = {
    "create_3d_sketch": (),
    "add_3d_line": ([0, 0, 0], [1, 0, 0]),
    "list_weldment_profiles": (),
    "add_structural_member": ("3DSketch1", "iso", "pipe", None, []),
}


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "args"), _CALLS.items())
async def test_default_says_the_adapter_lacks_it(name, args) -> None:
    result = await getattr(SolidWorksAdapter, name)(MockSolidWorksAdapter({}), *args)

    assert not result.is_success
    assert result.error == f"{name} is not implemented by this adapter"
