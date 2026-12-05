"""The base adapter's drawing view defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "create_section_view": (
        "Drawing View1",
        [30, 20, 5],
        "horizontal",
        "K",
        True,
        [1, 2],
    ),
    "create_detail_view": ("Drawing View1", [30, 20, 5], 8, "2:1", "B", None),
    "create_projected_view": ("Drawing View1", "right", None),
    "analyze_drawing_views": (),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
