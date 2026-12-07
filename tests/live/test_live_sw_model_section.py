r"""Cutting the model on screen (add-model-section), on real SolidWorks.

A 40 x 30 x 20 mm block. Through MCP as an agent would call it:

- a cut on Right Plane at 20 mm reads back and a picture shows half the
  block;
- a cut on Front Plane at 5 mm, the other side kept, replaces it and a
  picture shows the 15 mm part behind it;
- clear takes it off; a second clear finds none; an unknown plane is
  not found; the block's volume never changes.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_model_section.py::test_cut_replace_clear

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import os
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.export import register_export_tools

    mcp = FastMCP("model-section-live")
    await register_export_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


@pytest.mark.asyncio
async def test_cut_replace_clear(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    volume = (await adapter.get_mass_properties()).data.volume

    async def picture(name: str) -> str:
        path = str(tmp_path / f"{name}.png")
        shot = await tools["export_image"](
            {"file_path": path, "format_type": "png", "width": 800, "height": 600}
        )
        assert shot["status"] == "success" and os.path.exists(path)
        evidence(f"picture {name}", path)
        return path

    right = await _call(
        tools["set_model_section"], {"plane": "Right", "offset_mm": 20}, "right 20"
    )
    await picture("right_20")
    front = await _call(
        tools["set_model_section"],
        {"plane": "Front Plane", "offset_mm": 5, "reverse": True},
        "front 5 reversed",
    )
    await picture("front_5_reversed")
    unknown = await _call(tools["set_model_section"], {"plane": "Plane9"}, "unknown")
    cleared = await _call(tools["clear_model_section"], None, "clear")
    await picture("cleared")
    again = await _call(tools["clear_model_section"], None, "clear again")
    after = (await adapter.get_mass_properties()).data.volume

    assert right["data"]["section"] == {
        "plane": "Right Plane",
        "offset_mm": 20.0,
        "reverse": False,
    }
    assert front["data"]["section"]["reverse"] is True
    assert front["data"]["replaced"]["plane"] == "Right Plane"
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
    assert cleared["data"]["removed"]["plane"] == "Front Plane"
    assert again["message"] == "No section was shown"
    assert after == pytest.approx(volume) == pytest.approx(24000.0, abs=0.01)
