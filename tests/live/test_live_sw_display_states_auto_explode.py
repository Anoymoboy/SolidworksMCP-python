r"""Derived configurations, display states and auto-explode (add-display-states-auto-explode), on real SolidWorks.

A 40 x 30 x 20 mm box gets a derived configuration "Long" (a child of
Default, with a comment); its display states are listed, one is added,
renamed and the first applied again; an unknown name is refused. Two boxes
mated 30 mm apart along z are exploded automatically: at least one moves,
along z only, and a second auto-explode is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_display_states_auto_explode.py::test_states_and_auto_explode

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

    from solidworks_mcp.tools.configurations import register_configuration_tools
    from solidworks_mcp.tools.modeling import register_modeling_tools

    mcp = FastMCP("display-states-live")
    await register_configuration_tools(mcp, adapter, {})
    await register_modeling_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any] | None, label: str) -> dict[str, Any]:
    result = await (tool() if args is None else tool(args))
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_states_and_auto_explode(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    path = str(tmp_path / "states_box.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)

    child = await _call(
        tools["add_configuration"],
        {"name": "Long", "derived": True, "comment": "a longer one"},
        "add_configuration derived",
    )
    states = await _call(tools["list_display_states"], None, "list_display_states")
    first = states["data"]["display_states"][0]
    added = await _call(
        tools["add_display_state"], {"name": "Painted"}, "add_display_state"
    )
    renamed = await _call(
        tools["rename_display_state"],
        {"name": "Painted", "new_name": "Blue"},
        "rename_display_state",
    )
    applied = await _call(
        tools["apply_display_state"], {"name": first}, "apply_display_state"
    )
    unknown = await _call(
        tools["apply_display_state"], {"name": "Red"}, "apply unknown (refused)"
    )

    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(path, 0.0, 0.0, 0.0)).is_success
    assert (await adapter.insert_component(path, 0.0, 0.0, 0.05)).is_success
    names = sorted((await adapter.list_components()).data)
    mate = await adapter.add_mate(
        names[0], names[1], "Front Plane", "Front Plane", "distance", distance=30
    )
    assert mate.is_success, mate.error
    exploded = await _call(tools["auto_explode"], None, "auto_explode")
    again = await _call(tools["auto_explode"], None, "auto_explode again (refused)")

    assert child["data"]["parent"] == "Default"
    assert child["data"]["comment"] == "a longer one"
    assert child["data"]["active"] == "Long"
    assert states["data"]["configuration"] == "Long"
    assert added["data"]["active"] == "Painted"
    assert renamed["data"]["display_states"].count("Blue") == 1
    assert "Painted" not in renamed["data"]["display_states"]
    assert applied["data"]["active"] == first
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
    moves = exploded["data"]["moved_mm"]
    assert exploded["data"]["exploded"] is True and exploded["data"]["moved"]
    for name in exploded["data"]["moved"]:
        x, y, z = moves[name]
        assert abs(x) < 0.01 and abs(y) < 0.01 and abs(z) > 1.0  # along the mate's z
    assert again["status"] == "error" and again["error_type"] == "invalid_input"
