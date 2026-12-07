r"""Removing a part's material (add-remove-material), on real SolidWorks.

A 40 x 30 x 20 mm block (24 000 mm3) in Plain Carbon Steel weighs 187.2 g.
Through MCP as an agent would call it, remove_material takes the steel off:
the part reports no material and weighs 24 g (the 1000 kg/m3 default); a
second call reports there was none.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_remove_material.py::test_steel_comes_off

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

    mcp = FastMCP("remove-material-live")
    await register_engineering_data_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


@pytest.mark.asyncio
async def test_steel_comes_off(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.set_material("Plain Carbon Steel")).is_success
    steel = (await adapter.get_mass_properties()).data.mass
    evidence("steel mass kg", steel)

    removed = await _call(tools["remove_material"], None, "remove")
    bare = (await adapter.get_mass_properties()).data.mass
    evidence("mass kg after", bare)
    material = await _call(tools["get_material"], None, "material after")
    again = await _call(tools["remove_material"], None, "remove again")

    assert steel == pytest.approx(0.1872, abs=1e-6)
    assert removed["data"]["removed"] == "Plain Carbon Steel"
    assert bare == pytest.approx(0.024, abs=1e-6)
    assert not material["data"]["material"]
    assert again["message"] == "The part had no material; none now"
