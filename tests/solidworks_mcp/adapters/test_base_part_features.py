"""The base adapter's part feature defaults report a missing capability."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS = {
    "add_shell": ([], 2.0),
    "add_draft": (["mock:0"], "Top Plane", 5.0),
    "add_rib": (3.0,),
    "pattern_linear": (["C"], "Right Plane", 2, 10.0),
    "add_hole": ([[0.0, 0.0, 0.0]],),
    "add_cosmetic_thread": ([0.0, 0.0, 0.0], "M6", 5.0),
    "combine_bodies": ("add", [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]]),
    "split_body": ("Right Plane",),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
