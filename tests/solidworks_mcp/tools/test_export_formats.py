"""The Parasolid and 3MF export tools on the mock adapter."""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.tools.export import register_export_tools


async def _tools(mcp_server, mock_adapter, mock_config) -> dict[str, Any]:  # noqa: ANN001
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    return {t.name: t.fn for t in await mcp_server.list_tools()}


@pytest.mark.asyncio
async def test_the_tools(mcp_server, mock_adapter, mock_config, tmp_path: Any) -> None:  # noqa: ANN001
    tools = await _tools(mcp_server, mock_adapter, mock_config)
    await mock_adapter.create_part()

    parasolid = await tools["export_parasolid"]({"file_path": str(tmp_path / "a.x_t")})
    mesh = await tools["export_3mf"]({"file_path": str(tmp_path / "a.3mf")})
    wrong = await tools["export_3mf"]({"file_path": str(tmp_path / "a.stl")})

    assert parasolid["message"].startswith("Exported Parasolid (text, ")
    assert parasolid["data"]["encoding"] == "text"
    assert mesh["message"].startswith(
        "Exported 3MF: 12 triangles, box [60.0, 40.0, 10.0] mm"
    )
    assert wrong["status"] == "error" and wrong["error_type"] == "invalid_input"


@pytest.mark.asyncio
async def test_a_file_not_written(
    mcp_server, mock_adapter, mock_config, tmp_path: Any
) -> None:  # noqa: ANN001
    tools = await _tools(mcp_server, mock_adapter, mock_config)
    mock_adapter.export_file = AsyncMock(
        return_value=AdapterResult(status=AdapterResultStatus.SUCCESS, data=None)
    )

    result = await tools["export_parasolid"]({"file_path": str(tmp_path / "gone.x_b")})

    assert result["status"] == "error" and result["error_type"] == "operation_failed"
    assert "did not write 'gone.x_b'" in result["message"]
