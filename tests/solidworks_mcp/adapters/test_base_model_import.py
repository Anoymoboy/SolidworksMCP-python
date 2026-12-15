"""The base adapter's model import defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "import_model": ("C:/parts/bracket.step", "C:/parts/bracket.sldprt", [1]),
    "validate_export": ("C:/parts/bracket.step", {"volume_mm3": 42}, 1.0),
    "import_dxf": ("C:/parts/plate.dxf", "in", "C:/parts/plate.sldprt"),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
