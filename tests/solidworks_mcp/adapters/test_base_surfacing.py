"""The base adapter's surfacing defaults report a missing capability."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

from .surfacing_calls import SURFACING_CALLS


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "args"), SURFACING_CALLS.items())
async def test_default_says_the_adapter_lacks_it(name, args) -> None:
    result = await getattr(SolidWorksAdapter, name)(MockSolidWorksAdapter({}), *args)

    assert not result.is_success
    assert result.error == f"{name} is not implemented by this adapter"
