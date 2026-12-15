"""The saved-pose check tool on the mock adapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.tools.configurations import (
    VerifyPosesInput,
    register_configuration_tools,
)


def test_input_validates() -> None:
    assert VerifyPosesInput().tolerance_mm == 0.01
    assert VerifyPosesInput(tolerance_mm=1).tolerance_mm == 1.0
    with pytest.raises(ValueError):
        VerifyPosesInput(tolerance_mm=0)


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    await register_configuration_tools(mcp_server, mock_adapter, mock_config)
    tools: dict[str, Any] = {t.name: t.fn for t in await mcp_server.list_tools()}
    await mock_adapter.create_assembly()
    await mock_adapter.insert_component("C:/parts/block.SLDPRT")
    mock_adapter._current_model.path = "C:/work/arm.SLDASM"

    checked = await tools["verify_configuration_poses"]()
    mock_adapter._current_model.path = ""
    unsaved = await tools["verify_configuration_poses"]({"tolerance_mm": 0.1})

    assert checked["message"] == (
        "All 1 configuration(s) of C:/work/arm.SLDASM reopened in their saved "
        "poses (Default)"
    )
    assert checked["data"]["all_match"] is True
    assert unsaved["status"] == "error" and unsaved["error_type"] == "invalid_input"
