"""analyze_drawing_views on the mock adapter (add-drawing-details)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing_analysis import (
    ActiveDrawingInput,
    register_drawing_analysis_tools,
)


@pytest.mark.asyncio
async def test_views_are_described(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_drawing_analysis_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    empty = await tools["analyze_drawing_views"]()
    await mock_adapter.create_drawing()
    await mock_adapter.create_drawing_view(
        {"model_path": "plate.SLDPRT", "orientation": "front"}
    )
    await mock_adapter.create_section_view("Drawing View1", [30, 20, 5])

    result = await tools["analyze_drawing_views"]({})

    assert empty["error_type"] == "wrong_document_type"
    assert result["message"] == (
        "2 views: Drawing View1 (model, 1:1), Section View A-A (section, 1:1)"
    )
    assert result["data"]["count"] == 2


@pytest.mark.asyncio
async def test_a_drawing_path_is_opened_first(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_drawing_analysis_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}

    opened = await tools["analyze_drawing_views"](
        ActiveDrawingInput(drawing_path="C:/drawings/plate.slddrw")
    )

    assert opened["status"] == "success", opened
    assert mock_adapter._current_model.type == "Drawing"


@pytest.mark.asyncio
async def test_a_drawing_that_will_not_open(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    from unittest.mock import AsyncMock

    from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

    mock_adapter.open_model = AsyncMock(
        return_value=AdapterResult(
            status=AdapterResultStatus.ERROR, error="File not found"
        )
    )
    await register_drawing_analysis_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}

    missing = await tools["analyze_drawing_views"]({"drawing_path": "C:/x.slddrw"})

    assert missing["status"] == "error" and "File not found" in missing["message"]
