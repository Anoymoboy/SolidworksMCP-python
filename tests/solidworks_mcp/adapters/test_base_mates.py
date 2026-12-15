"""The base adapter's mate defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "measure_clearance": ("a", ["b", "c"]),
    "sweep_mate": ("Distance1", 30, -10, 5, ["a", "b"], [("a", "b")]),
    "list_mates": (),
    "edit_mate": ("Distance1", 30, None, True),
    "delete_mate": ("Distance1",),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
