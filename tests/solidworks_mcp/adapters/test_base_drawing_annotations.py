"""The base adapter's drawing annotation defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "edit_drawing_annotation": (
        "RD1",
        "Drawing View1",
        None,
        [150.0, 200.0],
        {"suffix": " TYP"},
    ),
    "delete_drawing_annotation": ("DetailItem2", "Sheet1"),
    "set_drawing_view_exploded": ("Drawing View1", True),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
