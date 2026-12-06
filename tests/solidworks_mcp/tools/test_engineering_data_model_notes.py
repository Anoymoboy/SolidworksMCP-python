"""The model note tools on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.engineering_data import register_engineering_data_tools


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_engineering_data_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_part()

    pointed = await tools["add_model_note"](
        {"text": "MACHINE", "position_mm": [80, 50, 10], "face_point_mm": [30, 20, 10]}
    )
    free = await tools["add_model_note"]({"text": "PN", "position_mm": [0, 0, 0]})
    listed = await tools["list_model_annotations"]()
    gone = await tools["delete_model_annotation"]({"name": "DetailItem2"})
    unknown = await tools["delete_model_annotation"]({"name": "Nope"})

    assert (
        pointed["message"]
        == "Added note DetailItem1 with a leader to the face: MACHINE"
    )
    assert free["message"] == "Added note DetailItem2: PN"
    assert listed["message"] == "2 annotation(s) on the model"
    assert gone["message"] == "Deleted DetailItem2; 1 left"
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
