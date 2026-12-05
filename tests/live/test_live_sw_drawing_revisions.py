r"""Revision tables (add-revision-tables), on real SolidWorks.

A new drawing; the revision tools go through MCP as an agent would call
them, and each reply is the table read back:

- revision A "Initial release" makes the table (`table_created`), dated
  today by SOLIDWORKS;
- a second revision with no label, "Hole moved", dated 2026-12-06 and
  approved by "MS", becomes B, and B is current;
- A again is refused, and `list_revisions` still shows two rows.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_drawing_revisions.py::test_two_revisions

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.drawing import register_drawing_tools

    mcp = FastMCP("drawing-revisions-live")
    await register_drawing_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any] | None, label: str) -> dict[str, Any]:
    result = await (tool() if args is None else tool(args))
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_two_revisions(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_drawing()).is_success

    empty = await _call(
        tools["list_revisions"], None, "list_revisions on a new drawing"
    )
    first = await _call(
        tools["add_revision"],
        {"description": "Initial release", "revision": "A"},
        "add_revision A",
    )
    second = await _call(
        tools["add_revision"],
        {"description": "Hole moved", "date": "2026-12-06", "approved": "MS"},
        "add_revision with no label",
    )
    again = await _call(
        tools["add_revision"], {"description": "Copy", "revision": "A"}, "A again"
    )
    listed = await _call(tools["list_revisions"], None, "list_revisions")

    assert empty["data"]["table"] is False
    assert first["status"] == "success", first
    assert first["data"]["table_created"] is True
    assert first["data"]["added"]["revision"] == "A"
    assert first["data"]["added"]["description"] == "Initial release"
    assert first["data"]["added"]["date"]  # SOLIDWORKS fills today's date
    assert second["status"] == "success", second
    assert second["data"]["added"] == {
        "zone": None,
        "revision": "B",
        "description": "Hole moved",
        "date": "2026-12-06",
        "approved": "MS",
    }
    assert again["status"] == "error" and again["error_type"] == "invalid_input"
    assert listed["data"]["count"] == 2 and listed["data"]["current"] == "B"
