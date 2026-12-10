"""An error payload reaches the MCP client with ``isError: true``."""

from __future__ import annotations

from typing import Any

import pytest
from fastmcp import Client, FastMCP

from solidworks_mcp.tools.error_flag import ErrorFlagMiddleware, is_error_payload


def _server() -> FastMCP:
    mcp = FastMCP("t")
    mcp.add_middleware(ErrorFlagMiddleware())

    @mcp.tool
    async def fails() -> dict[str, Any]:
        return {"status": "error", "message": "No active model", "hint": "open one"}

    @mcp.tool
    async def works() -> dict[str, Any]:
        return {"status": "success", "message": "ok"}

    @mcp.tool
    async def raises() -> dict[str, Any]:
        raise ValueError("boom")

    return mcp


def test_is_error_payload() -> None:
    assert is_error_payload({"status": "error"})
    assert not is_error_payload({"status": "success"})
    assert not is_error_payload(["status", "error"])
    assert not is_error_payload(None)


@pytest.mark.asyncio
async def test_an_error_payload_is_flagged_and_kept() -> None:
    async with Client(_server()) as client:
        failed = await client.call_tool("fails", raise_on_error=False)
        worked = await client.call_tool("works", raise_on_error=False)
        raised = await client.call_tool("raises", raise_on_error=False)

    assert failed.is_error is True
    assert failed.structured_content == {
        "status": "error",
        "message": "No active model",
        "hint": "open one",
    }
    assert "No active model" in failed.content[0].text
    assert worked.is_error is False
    assert worked.structured_content["status"] == "success"
    assert raised.is_error is True  # already an error: left as FastMCP made it
