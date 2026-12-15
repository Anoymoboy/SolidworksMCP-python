"""The base adapter's component transform defaults report a missing capability."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("method", "args"),
    [
        ("get_component_transform", ("arm-1",)),
        ("set_component_transform", ("arm-1", [1.0, 2.0, 3.0], [0, 0, 90], "origin")),
        ("set_component_configuration", ("arm-1", "Long")),
        ("verify_configuration_poses", (0.05,)),
    ],
)
async def test_base_default_says_the_adapter_lacks_it(method, args) -> None:
    result = await getattr(SolidWorksAdapter, method)(MockSolidWorksAdapter({}), *args)

    assert not result.is_success
    assert result.error == f"{method} is not implemented by this adapter"
