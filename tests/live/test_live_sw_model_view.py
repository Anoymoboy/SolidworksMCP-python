r"""The on-screen view (add-set-view), on real SolidWorks.

A 40 x 30 x 20 mm block; the tools go through MCP as an agent would call
them:

- `set_view` top in shaded_with_edges reads back top, toward the viewer
  (0, 1, 0), that display mode, and a scale above 1 (zoomed to fit);
- the right view in wireframe reads (1, 0, 0); isometric with hidden lines
  removed reads (0.577, 0.577, 0.577);
- a second zoom to fit gives the same scale; `get_view` reads the same view;
  a drawing is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_model_view.py::test_turn_zoom_and_draw

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.export import register_export_tools

    mcp = FastMCP("model-view-live")
    await register_export_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any] | None, label: str) -> dict[str, Any]:
    result = await (tool() if args is None else tool(args))
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_turn_zoom_and_draw(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success

    top = await _call(
        tools["set_view"],
        {"orientation": "top", "display_mode": "shaded_with_edges"},
        "set_view top, shaded with edges",
    )
    assert top["status"] == "success", top
    assert top["data"]["orientation"] == "top"
    assert top["data"]["toward_viewer"] == pytest.approx([0.0, 1.0, 0.0], abs=1e-3)
    assert top["data"]["display_mode"] == "shaded_with_edges"
    assert top["data"]["scale"] > 1.0

    again = await _call(
        tools["set_view"], {"display_mode": "shaded_with_edges"}, "zoom to fit again"
    )
    assert again["data"]["scale"] == pytest.approx(top["data"]["scale"], rel=1e-6)

    right = await _call(
        tools["set_view"],
        {"orientation": "right", "display_mode": "wireframe"},
        "set_view right, wireframe",
    )
    assert right["data"]["orientation"] == "right"
    assert right["data"]["toward_viewer"] == pytest.approx([1.0, 0.0, 0.0], abs=1e-3)
    assert right["data"]["display_mode"] == "wireframe"

    iso = await _call(
        tools["set_view"],
        {"orientation": "isometric", "display_mode": "hidden_lines_removed"},
        "set_view isometric, hidden lines removed",
    )
    assert iso["data"]["toward_viewer"] == pytest.approx([0.5774] * 3, abs=1e-3)
    read = await _call(tools["get_view"], None, "get_view")
    assert read["data"]["orientation"] == "isometric"
    assert read["data"]["display_mode"] == "hidden_lines_removed"

    back = await _call(
        tools["set_view"], {"display_mode": "shaded_with_edges"}, "shaded again"
    )
    assert back["data"]["display_mode"] == "shaded_with_edges"

    assert (await adapter.create_drawing()).is_success
    drawing = await _call(tools["get_view"], None, "get_view on a drawing")
    assert drawing["status"] == "error"
