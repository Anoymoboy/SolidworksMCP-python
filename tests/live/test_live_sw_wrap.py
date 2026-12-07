r"""Wrapping sketches onto a cylinder (add-wrap), on real SolidWorks.

A cylinder r 20 mm, 60 mm long along z. Three 10 x 10 mm squares on Top
Plane, over z 25-35, 10-20 and 40-50, are wrapped 2 mm: emboss adds
10 x 0.5 rad x (22^2 - 20^2) / 2 = 210 mm^3, deboss removes
10 x 0.5 x (20^2 - 18^2) / 2 = 190 mm^3, scribe adds a face. A square off
the cylinder (z -35 to -25) builds nothing and is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_wrap.py::test_emboss_deboss_scribe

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

    from solidworks_mcp.tools.part_features import register_part_feature_tools

    mcp = FastMCP("wrap-live")
    await register_part_feature_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


async def _square(adapter: Any, y_low: float) -> None:
    """A 10 x 10 mm square on Top Plane; sketch y is model -z."""
    assert (await adapter.create_sketch("Top")).is_success
    assert (await adapter.add_rectangle(-5, y_low, 5, y_low + 10)).is_success
    assert (await adapter.exit_sketch()).is_success


@pytest.mark.asyncio
async def test_emboss_deboss_scribe(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_circle(0, 0, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=60))).is_success

    await _square(adapter, -35)
    emboss = await _call(
        tools["add_wrap"],
        {"face": [0, 20, 30], "kind": "emboss", "thickness_mm": 2},
        "emboss",
    )
    await _square(adapter, -20)
    deboss = await _call(
        tools["add_wrap"],
        {"face": [0, 20, 15], "kind": "deboss", "thickness_mm": 2},
        "deboss",
    )
    await _square(adapter, -50)
    scribe = await _call(
        tools["add_wrap"], {"face": [0, 20, 45], "kind": "scribe"}, "scribe"
    )
    await _square(adapter, 25)
    off = await _call(
        tools["add_wrap"], {"face": [0, 20, 5], "thickness_mm": 2}, "off the face"
    )

    assert emboss["data"]["change"]["volume_delta_mm3"] == pytest.approx(210.0, abs=0.5)
    assert deboss["data"]["change"]["volume_delta_mm3"] == pytest.approx(
        -190.0, abs=0.5
    )
    assert scribe["data"]["faces_after"] == scribe["data"]["faces_before"] + 1
    assert off["status"] == "error"
    assert off["error_type"] in ("feature_not_built", "operation_failed")
    assert "did not build" in off["message"] or "changed neither" in off["message"]
