"""The base adapter's document reference defaults report a missing capability."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

_CALLS: dict[str, tuple[Any, ...]] = {
    "list_references": ("C:\\work\\a.SLDASM", True),
    "replace_references": ("C:/work/a.SLDASM", None, {"C:/old": "C:/new"}, True),
    "save_assembly_references": ("C:/work/b.SLDASM",),
    "replace_reference": (
        "C:\\work\\a.SLDASM",
        "C:\\work\\o.SLDPRT",
        "C:\\work\\n.SLDPRT",
    ),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("method", sorted(_CALLS))
async def test_base_default_says_the_adapter_lacks_it(method: str) -> None:
    result = await getattr(SolidWorksAdapter, method)(
        MockSolidWorksAdapter({}), *_CALLS[method]
    )

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
