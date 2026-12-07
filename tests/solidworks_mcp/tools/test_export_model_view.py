"""The view tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.export import SetViewInput, register_export_tools


def test_input() -> None:
    assert SetViewInput().zoom_to_fit is True
    with pytest.raises(ValueError):
        SetViewInput(orientation="sideways")


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    shown = await tools["set_view"](
        {"orientation": "top", "display_mode": "hidden_lines_removed"}
    )
    read = await tools["get_view"]()
    await mock_adapter.create_drawing()
    drawing = await tools["get_view"]()

    assert shown["message"] == "The view is: top, hidden_lines_removed, scale 4.5"
    assert read["data"]["toward_viewer"] == [0.0, 1.0, 0.0]
    assert (
        drawing["status"] == "error" and drawing["error_type"] == "wrong_document_type"
    )
