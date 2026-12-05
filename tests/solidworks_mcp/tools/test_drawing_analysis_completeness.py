"""validate_drawing_completeness on the mock adapter (add-drawing-details)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.drawing_analysis import register_drawing_analysis_tools


@pytest.mark.asyncio
async def test_findings_and_a_complete_drawing(
    mcp_server, mock_adapter, mock_config
) -> None:  # noqa: ANN001
    await register_drawing_analysis_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_drawing()

    empty = await tools["validate_drawing_completeness"]()
    mock_adapter._dimensions = {}
    await mock_adapter.create_drawing_view(
        {"model_path": "plate.SLDPRT", "orientation": "front"}
    )
    mock_adapter._mock_record_dim("Drawing View1", "linear", 60.0)
    complete = await tools["validate_drawing_completeness"]({})

    assert empty["message"] == "The drawing is not complete: no_views 1"
    assert empty["data"]["findings"][0]["message"].endswith("create_drawing_view.")
    assert complete["message"] == "The drawing is complete"
