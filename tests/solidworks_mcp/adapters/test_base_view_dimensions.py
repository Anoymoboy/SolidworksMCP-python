"""The base adapter's drawing dimension defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "add_dimension": ("Drawing View1", "horizontal", [[0, 20, 10], [60, 20, 10]], 12.0),
    "auto_dimension_view": ("Drawing View1", "chain"),
    "add_hole_callout": ("Drawing View1", [35, 20, 10], 8.0),
    "analyze_drawing_dimensions": (),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
