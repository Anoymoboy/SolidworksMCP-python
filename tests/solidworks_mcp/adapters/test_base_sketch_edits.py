"""The base adapter's sketch edit defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "sketch_trim": ("Line_1", [45, 0], "corner", "Line_2"),
    "sketch_extend": ("Line_1", [9, 0]),
    "sketch_convert_entities": (None, [[1, 2, 3]]),
    "sketch_fillet": ("Line_1", "Line_2", 5),
    "sketch_chamfer": ("Line_1", "Line_2", 5, None, 3),
    "sketch_split": ("Line_1", [30, 0]),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
