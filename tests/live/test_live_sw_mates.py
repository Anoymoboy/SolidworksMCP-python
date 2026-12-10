r"""List, edit and delete mates (add-mate-editing), on real SolidWorks.

Two 40 x 30 x 20 mm blocks are saved and inserted into an assembly (the
first fixed); block 2 gets a coincident Top Plane mate and a 15 mm distance
mate between the Front Planes, made with the adapter's own tools. The mate
tools then go through MCP as an agent would call them:

- `list_mates` reports both mates with their components, the distance
  15 mm;
- `edit_mate` sets the distance to 30 mm: the free block moves 15 mm along z (its
  origin read before and after); a flip puts it 30 mm on the other side
  (60 mm from where it was); an angle on the distance mate is refused;
- `delete_mate` removes the distance mate; the coincident one stays and
  neither block moves.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_mates.py::test_a_distance_mate_changed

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

    mcp = FastMCP("mates-live")
    await register_modeling_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _call(tool: Any, args: dict[str, Any] | None, label: str) -> dict[str, Any]:
    result = await (tool() if args is None else tool(args))
    evidence(label, result)
    return result


async def _assembly(scratch: Any, tmp_path: Any) -> list[str]:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    path = str(tmp_path / "mate_block.SLDPRT")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(path, 0.0, 0.0, 0.0)).is_success
    assert (await adapter.insert_component(path, 0.08, 0.0, 0.05)).is_success
    names = (await adapter.list_components()).data
    first, second = names[0], names[1]
    made = await adapter.add_mate(first, second, "Top Plane", "Top Plane", "coincident")
    assert made.is_success, made.error
    made = await adapter.add_mate(
        first, second, "Front Plane", "Front Plane", "distance", distance=15
    )
    assert made.is_success, made.error
    return [first, second]


def _z(adapter: Any, component: str) -> float:
    from solidworks_mcp.adapters.solidworks.io import (
        _component_transforms,
        _sw_type_info,
    )

    asm = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
    return round(_component_transforms(adapter, asm)[component][11] * 1000.0, 3)


@pytest.mark.asyncio
async def test_a_distance_mate_changed(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    first, second = await _assembly(scratch, tmp_path)

    listed = await _call(tools["list_mates"], None, "list_mates")
    mates = {m["type"]: m for m in listed["data"]["mates"]}
    assert listed["data"]["count"] == 2
    assert mates["distance"]["distance_mm"] == pytest.approx(15.0)
    assert sorted(mates["distance"]["components"]) == sorted([first, second])
    name = mates["distance"]["name"]

    before = {c: _z(adapter, c) for c in (first, second)}
    longer = await _call(
        tools["edit_mate"], {"name": name, "distance_mm": 30}, "edit_mate to 30 mm"
    )
    assert longer["status"] == "success", longer
    assert len(longer["data"]["moved_components"]) == 1
    free = longer["data"]["moved_components"][0]  # the block that is not fixed
    z0, z1 = before[free], _z(adapter, free)
    flipped = await _call(tools["edit_mate"], {"name": name, "flip": True}, "flip it")
    z2 = _z(adapter, free)
    wrong = await _call(
        tools["edit_mate"], {"name": name, "angle_deg": 10}, "an angle on a distance"
    )

    assert longer["data"]["mate"]["distance_mm"] == pytest.approx(30.0)
    evidence(
        "free block z before, at 30 mm, flipped (hand: +15, then -60)", [z0, z1, z2]
    )
    assert abs(z1 - z0) == pytest.approx(15.0, abs=0.01)
    assert abs(z2 - z1) == pytest.approx(60.0, abs=0.01)
    assert flipped["data"]["mate"]["flipped"] is True
    assert wrong["status"] == "error" and wrong["error_type"] == "invalid_input"


def _transform(adapter: Any, component: str) -> list[float]:
    from solidworks_mcp.adapters.solidworks.io import (
        _component_transforms,
        _sw_type_info,
    )

    asm = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
    return [round(v, 6) for v in _component_transforms(adapter, asm)[component]]


@pytest.mark.asyncio
async def test_a_coincident_mate_flipped(scratch, tmp_path):
    """Flipped does nothing on a coincident mate; its alignment turns it."""
    adapter = scratch.adapter
    tools = await _tools(adapter)
    first, second = await _assembly(scratch, tmp_path)

    listed = await _call(tools["list_mates"], None, "list_mates")
    coincident = next(m for m in listed["data"]["mates"] if m["type"] == "coincident")
    before = {c: _transform(adapter, c) for c in (first, second)}
    flipped = await _call(
        tools["edit_mate"], {"name": coincident["name"], "flip": True}, "flip it"
    )
    after = {c: _transform(adapter, c) for c in (first, second)}
    back = await _call(
        tools["edit_mate"], {"name": coincident["name"], "flip": True}, "flip back"
    )
    restored = {c: _transform(adapter, c) for c in (first, second)}

    assert flipped["status"] == "success", flipped
    turned = [c for c in (first, second) if after[c] != before[c]]
    evidence("components the flip moved", turned)
    assert len(turned) == 1
    assert (
        flipped["data"]["mate"]["alignment"] != flipped["data"]["before"]["alignment"]
    )
    assert back["data"]["mate"]["alignment"] == flipped["data"]["before"]["alignment"]
    assert restored == before


@pytest.mark.asyncio
async def test_a_mate_deleted(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    first, second = await _assembly(scratch, tmp_path)
    listed = await _call(tools["list_mates"], None, "list_mates")
    name = next(m["name"] for m in listed["data"]["mates"] if m["type"] == "distance")

    before = {c: _z(adapter, c) for c in (first, second)}
    deleted = await _call(tools["delete_mate"], {"name": name}, "delete_mate")
    again = await _call(tools["delete_mate"], {"name": name}, "delete it again")

    assert deleted["status"] == "success", deleted
    assert [m["type"] for m in deleted["data"]["mates"]] == ["coincident"]
    assert {c: _z(adapter, c) for c in (first, second)} == pytest.approx(before)
    assert again["status"] == "error" and again["error_type"] == "not_found"
