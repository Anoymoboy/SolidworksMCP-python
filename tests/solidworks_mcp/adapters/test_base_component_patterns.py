"""The base adapter's component pattern defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "create_mold_cavity": ("block-1", ["core-1"], 10.0, "mold_origin"),
    "mirror_components": (["block-1"], "Right Plane"),
    "pattern_components_circular": (["block-1"], [20.0, 15.0, 0.0], 4, 360.0),
    "pattern_components_linear": (["block-1"], [0.0, 15.0, 10.0], 3, 60.0, True),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
