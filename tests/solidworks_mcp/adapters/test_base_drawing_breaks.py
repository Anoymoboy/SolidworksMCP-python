"""The base adapter's drawing break, crop and centerline defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "create_break_view": (
        "Drawing View1",
        [50.0, 10.0, 10.0],
        [150.0, 10.0, 10.0],
        "vertical",
        "zigzag",
    ),
    "crop_view": ("Drawing View2", [20.0, 10.0, 10.0], 15.0),
    "add_centerlines": ("Drawing View3",),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
