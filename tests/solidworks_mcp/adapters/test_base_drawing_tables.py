"""The base adapter's scale, sheet order and table defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "scale_body": ([1.0, 2.0, 3.0], "centroid"),
    "add_wrap": ([0.0, 20.0, 30.0], "deboss", 2.0, True, "Sketch2"),
    "rename_sheet": ("Sheet2", "Details"),
    "reorder_sheets": (["Details", "Sheet1"],),
    "add_general_table": ([["Item", "Qty"]], [30.0, 250.0]),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
