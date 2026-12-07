"""The base adapter's drawing weld, datum target and layer defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "add_weld_symbol": (
        "Drawing View1",
        [30.0, 40.0, 10.0],
        "fillet",
        "5",
        "50",
        "both",
        True,
        True,
    ),
    "add_datum_target": ("Drawing View1", [30.0, 0.0, 10.0], "A1"),
    "add_drawing_layer": ("Welds", "weld notes", [255, 0, 0], False, True),
    "list_drawing_layers": (),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
