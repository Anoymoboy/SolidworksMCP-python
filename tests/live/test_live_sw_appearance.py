r"""Part, body and face colours (add-appearance), on real SolidWorks.

Two separate 20 x 20 x 10 mm blocks are extruded from one sketch (two
bodies, at x 0-20 and 40-60 mm). `set_appearance` goes through MCP as an
agent would call it, each colour read back:

- the part red (#FF0000);
- the body through (50, 10, 10) blue, 30 % transparent;
- the face through (10, 10, 10) green, then removed again;
- a point on no face is refused, and so is a colour name.

The colours are read once more after a rebuild, the body picked by its
point again (body order changes on rebuild).

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_appearance.py::test_colours_on_two_blocks

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.engineering_data import register_engineering_data_tools

    mcp = FastMCP("appearance-live")
    await register_engineering_data_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


def _reread(adapter: Any) -> dict[str, Any]:
    from solidworks_mcp.adapters.solidworks import appearance as ap
    from solidworks_mcp.adapters.solidworks.io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    adapter._attempt(lambda: model.ForceRebuild3(False))
    out = {"part": ap.describe("part", None, model.MaterialPropertyValues)["color"]}
    for scope, point, name in (
        ("body", [50.0, 10.0, 10.0], "MaterialPropertyValues2"),
        ("face", [10.0, 10.0, 10.0], "MaterialPropertyValues"),
    ):
        obj, prop = ap._target(adapter, {"scope": scope, "point_mm": point})
        assert prop == name
        out[scope] = ap.describe(scope, point, getattr(obj, prop))["color"]
    return out


@pytest.mark.asyncio
async def test_colours_on_two_blocks(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 20, 20)).is_success
    assert (await adapter.add_rectangle(40, 0, 60, 20)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=10))).is_success
    paint = tools["set_appearance"]

    red = await _call(paint, {"color": "#FF0000"}, "part red")
    blue = await _call(
        paint,
        {
            "color": [0, 0, 255],
            "scope": "body",
            "point_mm": [50, 10, 10],
            "transparency": 0.3,
        },
        "body at (50, 10, 10) blue, 30 % clear",
    )
    green = await _call(
        paint,
        {"color": "#00FF00", "scope": "face", "point_mm": [10, 10, 10]},
        "face at (10, 10, 10) green",
    )
    kept = _reread(adapter)
    evidence("after a rebuild", kept)
    cleared = await _call(
        paint,
        {"color": "none", "scope": "face", "point_mm": [10, 10, 10]},
        "face colour removed",
    )
    off = await _call(
        paint,
        {"color": "#00FF00", "scope": "face", "point_mm": [30, 10, 10]},
        "a point between the blocks",
    )
    named = await _call(paint, {"color": "red"}, "a colour name")

    assert red["data"]["color"] == "#FF0000", red
    assert blue["data"]["color"] == "#0000FF" and blue["data"]["transparency"] == 0.3
    assert green["data"]["color"] == "#00FF00", green
    assert kept == {"part": "#FF0000", "body": "#0000FF", "face": "#00FF00"}
    assert cleared["data"]["color"] is None, cleared
    assert off["status"] == "error" and off["error_type"] == "invalid_input"
    assert named["status"] == "error" and named["error_type"] == "invalid_input"
