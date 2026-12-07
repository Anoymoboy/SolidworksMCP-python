"""The scale_body tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.part_features import (
    ScaleBodyInput,
    register_part_feature_tools,
)


def test_input_validates() -> None:
    assert ScaleBodyInput(factor=2, about="Centroid").about == "centroid"
    with pytest.raises(ValueError):
        ScaleBodyInput(factor=[1, 2])


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_part_feature_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    made = await tools["scale_body"]({"factor": 2})

    assert made["message"] == (
        "Scaled the part x[2.0, 2.0, 2.0] about the origin: 24000.0 -> 192000.0 mm³"
    )
