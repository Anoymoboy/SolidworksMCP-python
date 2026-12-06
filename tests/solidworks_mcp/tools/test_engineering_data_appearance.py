"""The colour tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.engineering_data import (
    SetAppearanceInput,
    register_engineering_data_tools,
)


def test_inputs_validate() -> None:
    assert (
        SetAppearanceInput(color="#FF0000", scope=" BODY ", point_mm=[1, 2, 3]).scope
        == "body"
    )
    for kwargs in (
        {"color": "red"},
        {"color": "#FF0000", "scope": "face"},
        {"color": "none"},
    ):
        with pytest.raises(ValueError):
            SetAppearanceInput(**kwargs)


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_engineering_data_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    red = await tools["set_appearance"]({"color": [255, 0, 0]})
    cleared = await tools["set_appearance"](
        {"color": "none", "scope": "face", "point_mm": [1, 2, 3]}
    )
    bad = await tools["set_appearance"]({"color": "red"})

    assert red["message"] == "Coloured the part #FF0000"
    assert cleared["message"] == "Removed the face's own colour"
    assert bad["status"] == "error" and bad["error_type"] == "invalid_input"
