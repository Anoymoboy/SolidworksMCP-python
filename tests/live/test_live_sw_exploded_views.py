r"""Exploded views (add-exploded-views), on real SolidWorks.

Two 40 x 30 x 20 mm blocks are saved and inserted into an assembly with the
adapter's own tools; the explode tools go through MCP as an agent would call
them, and each block's origin is read before and after:

- a step pulls one block 30 mm along x and a second one 40 mm along -z: the
  reply's moves are [30, 0, 0] and [0, 0, -40], the steps list those
  distances, and the other block does not move;
- collapsing puts the block back where it started, exploding moves it out
  again; deleting the first step leaves one step; an unknown component is
  refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_exploded_views.py::test_a_block_pulled_out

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

    from solidworks_mcp.tools.modeling import register_modeling_tools

    mcp = FastMCP("exploded-views-live")
    await register_modeling_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any] | None, label: str) -> dict[str, Any]:
    result = await (tool() if args is None else tool(args))
    evidence(label, result)
    return result


def _origins(adapter: Any) -> dict[str, list[float]]:
    from solidworks_mcp.adapters.solidworks.exploded_views import origin_mm
    from solidworks_mcp.adapters.solidworks.io import (
        _component_transforms,
        _sw_type_info,
    )

    asm = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
    return {n: origin_mm(m) for n, m in _component_transforms(adapter, asm).items()}


@pytest.mark.asyncio
async def test_a_block_pulled_out(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    path = str(tmp_path / "explode_block.SLDPRT")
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
    names = (await adapter.list_components()).data
    moving, still = names[-1], names[0]
    start = _origins(adapter)

    unknown = await _call(
        tools["add_explode_step"],
        {"components": ["nothing-9"], "axis": "x", "distance_mm": 10},
        "add_explode_step on an unknown component",
    )
    out_x = await _call(
        tools["add_explode_step"],
        {"components": [moving], "axis": "x", "distance_mm": 30},
        "add_explode_step 30 mm along x",
    )
    out_z = await _call(
        tools["add_explode_step"],
        {"components": [moving], "axis": "-z", "distance_mm": 40},
        "add_explode_step 40 mm along -z",
    )

    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
    assert out_x["status"] == "success", out_x
    assert out_x["data"]["moved_mm"][moving] == [pytest.approx(30.0), 0.0, 0.0]
    assert out_z["data"]["moved_mm"][moving] == [0.0, 0.0, pytest.approx(-40.0)]
    assert [s["distance_mm"] for s in out_z["data"]["steps"]] == [
        pytest.approx(30.0),
        pytest.approx(40.0),
    ]
    exploded_at = _origins(adapter)
    evidence("origins: start, exploded", {"start": start, "exploded": exploded_at})
    assert exploded_at[still] == pytest.approx(start[still])
    assert exploded_at[moving] == pytest.approx(
        [start[moving][0] + 30, start[moving][1], start[moving][2] - 40], abs=0.01
    )

    collapsed = await _call(tools["set_exploded"], {"exploded": False}, "collapse")
    assert collapsed["data"]["exploded"] is False
    assert _origins(adapter)[moving] == pytest.approx(start[moving], abs=0.01)
    again = await _call(tools["set_exploded"], {"exploded": True}, "explode")
    assert again["data"]["exploded"] is True
    assert _origins(adapter)[moving] == pytest.approx(exploded_at[moving], abs=0.01)

    first = out_z["data"]["steps"][0]["name"]
    deleted = await _call(
        tools["delete_explode_step"], {"name": first}, "delete step 1"
    )
    assert deleted["status"] == "success", deleted
    assert len(deleted["data"]["steps"]) == 1
    listed = await _call(tools["list_explode_steps"], None, "list_explode_steps")
    assert [s["distance_mm"] for s in listed["data"]["steps"]] == [pytest.approx(40.0)]
    assert listed["data"]["exploded"] is True
