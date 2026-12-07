r"""Exploded views per configuration (add-explode-configurations), on real SolidWorks.

Two 40 x 30 x 20 mm blocks (the second at x = 80 mm) in an assembly; the
tools go through MCP as an agent would call them, and the moving block's
origin is read each time:

- View 1 pulls it 30 mm along x; `add_exploded_view` adds an empty View 2,
  where it goes 20 mm along y; showing each view puts the block 30 mm along x
  or 20 mm along y from where it started;
- the assembly gets a second configuration "Spread" whose own view pulls it
  40 mm along z; `views_by_configuration` lists two views for Default and one
  for Spread;
- from Spread, showing View 1 activates Default and puts the block 30 mm
  along x again; an unknown view is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_explode_configurations.py::test_views_per_configuration

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_exploded_views import _call, _origins
from tests.live.test_live_sw_static_simulation import _part_template


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.configurations import register_configuration_tools
    from solidworks_mcp.tools.modeling import register_modeling_tools

    mcp = FastMCP("explode-configurations-live")
    await register_modeling_tools(mcp, adapter, {})
    await register_configuration_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


@pytest.mark.asyncio
async def test_views_per_configuration(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    path = str(tmp_path / "explode_config_block.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(path, 0.0, 0.0, 0.0)).is_success
    assert (await adapter.insert_component(path, 0.08, 0.0, 0.0)).is_success
    moving = (await adapter.list_components()).data[-1]
    start = _origins(adapter)[moving]

    def moved() -> list[float]:
        return [
            round(b - a, 2) + 0.0
            for a, b in zip(start, _origins(adapter)[moving], strict=True)
        ]

    def step(axis: str, mm: float) -> dict[str, Any]:
        return {"components": [moving], "axis": axis, "distance_mm": mm}

    one = await _call(tools["add_explode_step"], step("x", 30), "View 1: 30 mm along x")
    assert one["status"] == "success", one
    view1 = one["data"]["view"]
    two = await _call(tools["add_exploded_view"], None, "add_exploded_view")
    assert two["status"] == "success", two
    view2 = two["data"]["added"]
    assert two["data"]["steps"] == [] and two["data"]["view"] == view2
    assert two["data"]["views"] == [view1, view2]
    filled = await _call(
        tools["add_explode_step"], step("y", 20), "View 2: 20 mm along y"
    )
    assert filled["status"] == "success", filled
    assert moved() == pytest.approx([0.0, 20.0, 0.0], abs=0.01)

    back1 = await _call(
        tools["set_exploded"], {"exploded": True, "view": view1}, "show View 1"
    )
    assert back1["data"]["view"] == view1
    assert [s["distance_mm"] for s in back1["data"]["steps"]] == [pytest.approx(30.0)]
    evidence("View 1 move", moved())
    assert moved() == pytest.approx([30.0, 0.0, 0.0], abs=0.01)
    back2 = await _call(
        tools["set_exploded"], {"exploded": True, "view": view2}, "show View 2"
    )
    assert back2["data"]["view"] == view2
    assert moved() == pytest.approx([0.0, 20.0, 0.0], abs=0.01)

    spread = await _call(
        tools["add_configuration"], {"name": "Spread"}, "add_configuration Spread"
    )
    assert spread["status"] == "success", spread
    assert spread["data"]["active"] == "Spread"
    in_spread = await _call(
        tools["add_explode_step"], step("z", 40), "Spread: 40 mm along z"
    )
    assert in_spread["status"] == "success", in_spread
    view3 = in_spread["data"]["view"]
    assert in_spread["data"]["configuration"] == "Spread"
    assert in_spread["data"]["views_by_configuration"] == {
        "Default": [view1, view2],
        "Spread": [view3],
    }
    assert moved() == pytest.approx([0.0, 0.0, 40.0], abs=0.01)

    across = await _call(
        tools["set_exploded"],
        {"exploded": True, "view": view1},
        "show View 1 from Spread",
    )
    assert across["status"] == "success", across
    assert across["data"]["configuration"] == "Default"
    evidence("View 1 move from Spread", moved())
    assert moved() == pytest.approx([30.0, 0.0, 0.0], abs=0.01)

    collapsed = await _call(tools["set_exploded"], {"exploded": False}, "collapse")
    assert collapsed["data"]["exploded"] is False
    assert moved() == pytest.approx([0.0, 0.0, 0.0], abs=0.01)

    unknown = await _call(
        tools["set_exploded"],
        {"exploded": True, "view": "Exploded View99"},
        "unknown view",
    )
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
