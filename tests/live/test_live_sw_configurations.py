"""Configurations and dimensions per configuration (add-configurations-equations), on real SolidWorks.

A 60 x 40 mm rectangle on the Front Plane extruded 10 mm (24 000 mm³; the
depth is ``D1@Boss-Extrude1``) is built with the adapter's own tools; the
configurations go through the MCP tools as an agent would call them, and
each volume is checked against a hand value (0.1 %):

- a long variant: ``add_configuration`` makes ``Long`` (a copy, active,
  volume unchanged), ``list_configurations`` lists both, the depth set to
  20 mm in ``Long`` only gives 48 000 mm³ there; with ``Default`` activated
  the volume is 24 000 mm³, ``get_dimension`` reads 10 mm, and 20 mm in
  ``Long`` without switching;
- a value for all: 15 mm with ``configurations: "all"`` reads 15 mm in both
  and 36 000 mm³ in each; deleting the active configuration is refused and
  both remain; ``Long`` deleted once ``Default`` is active.

Run one with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_configurations.py::test_a_long_variant

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template

DEPTH = "D1@Boss-Extrude1"


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.configurations import register_configuration_tools
    from solidworks_mcp.tools.file_management import register_file_management_tools
    from solidworks_mcp.tools.modeling import register_modeling_tools

    mcp = FastMCP("configurations-live")
    await register_modeling_tools(mcp, adapter, {})
    await register_file_management_tools(mcp, adapter, {})
    await register_configuration_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _block(adapter: Any) -> None:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 60, 40)).is_success
    assert (await adapter.exit_sketch()).is_success
    made = await adapter.create_extrusion(ExtrusionParameters(depth=10))
    assert made.is_success, made.error


async def _volume(adapter: Any, label: str, hand: float) -> float:
    result = await adapter.get_body_mass_properties()
    assert result.is_success, result.error
    volume = sum(b.get("volume_mm3") or 0 for b in result.data["bodies"])
    evidence(label, {"volume_mm3": round(volume, 3), "hand_mm3": hand})
    assert volume == pytest.approx(hand, rel=0.001)
    return volume


async def _call(tool: Any, args: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tool(args)
    evidence(label, result)
    return result


@pytest.mark.asyncio
async def test_a_long_variant(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _block(adapter)

    added = await _call(
        tools["add_configuration"], {"name": "Long"}, "add_configuration Long"
    )
    assert added["status"] == "success", added
    assert added["data"]["configurations"] == ["Default", "Long"]
    assert added["data"]["active"] == "Long"
    await _volume(adapter, "Long as copied", 24000.0)

    listed = await tools["list_configurations"]()
    evidence("list_configurations", listed)
    assert listed["status"] == "success", listed
    assert listed["configurations"] == ["Default", "Long"]

    set_long = await _call(
        tools["set_dimension"],
        {"name": DEPTH, "value": 20, "configurations": ["Long"]},
        "set_dimension 20 mm in Long",
    )
    assert set_long["status"] == "success", set_long
    assert set_long["dimension_update"]["values"] == {"Long": pytest.approx(20.0)}
    await _volume(adapter, "Long at 20 mm", 48000.0)

    shown = await _call(
        tools["activate_configuration"],
        {"name": "Default"},
        "activate_configuration Default",
    )
    assert shown["status"] == "success" and shown["data"]["active"] == "Default", shown
    await _volume(adapter, "Default", 24000.0)

    here = await _call(
        tools["get_dimension"], {"name": DEPTH}, "get_dimension in Default"
    )
    assert here["dimension"]["value"] == pytest.approx(10.0)
    there = await _call(
        tools["get_dimension"],
        {"name": DEPTH, "configuration": "Long"},
        "get_dimension in Long, Default active",
    )
    assert there["dimension"]["value"] == pytest.approx(20.0)
    assert there["dimension"]["configuration"] == "Long"
    await _volume(adapter, "still Default", 24000.0)


@pytest.mark.asyncio
async def test_a_value_for_all_and_deleting(scratch):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    await _block(adapter)
    assert (await tools["add_configuration"]({"name": "Long"}))["status"] == "success"

    everywhere = await _call(
        tools["set_dimension"],
        {"name": DEPTH, "value": 15, "configurations": "all"},
        "set_dimension 15 mm in all",
    )
    assert everywhere["status"] == "success", everywhere
    assert everywhere["dimension_update"]["values"] == {
        "Default": pytest.approx(15.0),
        "Long": pytest.approx(15.0),
    }
    await _volume(adapter, "Long at 15 mm", 36000.0)

    refused = await _call(
        tools["delete_configuration"],
        {"name": "Long"},
        "delete_configuration Long (active)",
    )
    assert (
        refused["status"] == "error" and "activate another first" in refused["message"]
    )

    assert (await tools["activate_configuration"]({"name": "Default"}))[
        "status"
    ] == "success"
    await _volume(adapter, "Default at 15 mm", 36000.0)

    deleted = await _call(
        tools["delete_configuration"], {"name": "Long"}, "delete_configuration Long"
    )
    assert deleted["status"] == "success", deleted
    assert deleted["data"]["configurations"] == ["Default"]
