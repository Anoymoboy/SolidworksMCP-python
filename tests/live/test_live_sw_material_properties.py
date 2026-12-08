r"""The assigned material's physical properties (add-material-properties), live.

A 40 x 30 x 20 mm block (24000 mm^3). Through MCP as an agent would call it,
get_material_properties:

- with no material: not_found;
- with AISI 1020: density 7900 kg/m^3, elastic modulus 200000 MPa, Poisson's
  ratio 0.29, yield 351.571 MPa (the built-in library's values), and the
  block's mass / volume reads 7900 (189.6 g);
- with 6061-T6 (SS): density 2700, elastic modulus 69000 MPa, yield 275 MPa;
  mass / volume reads 2700 (64.8 g).

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_material_properties.py::test_properties_of_two_materials

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.analysis import register_analysis_tools
    from solidworks_mcp.tools.engineering_data import register_engineering_data_tools

    mcp = FastMCP("material-properties-live")
    await register_analysis_tools(mcp, adapter, {})
    await register_engineering_data_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


@pytest.mark.asyncio
async def test_properties_of_two_materials(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success

    bare = await _call(tools["get_material_properties"], None, "no material")
    await _call(tools["set_material"], {"material_name": "AISI 1020"}, "set steel")
    steel = await _call(tools["get_material_properties"], None, "AISI 1020")
    await _call(
        tools["set_material"], {"material_name": "6061-T6 (SS)"}, "set aluminium"
    )
    alu = await _call(tools["get_material_properties"], {}, "6061-T6 (SS)")

    assert bare["error_type"] == "not_found", bare
    assert steel["status"] == "success", steel
    props = steel["data"]["properties"]
    assert props["density_kg_m3"] == pytest.approx(7900.0)
    assert props["elastic_modulus_mpa"] == pytest.approx(200000.0)
    assert props["poisson_ratio"] == pytest.approx(0.29)
    assert props["yield_strength_mpa"] == pytest.approx(351.571)
    assert steel["data"]["density_read_kg_m3"] == pytest.approx(7900.0, rel=1e-6)
    assert alu["status"] == "success", alu
    props = alu["data"]["properties"]
    assert props["density_kg_m3"] == pytest.approx(2700.0)
    assert props["elastic_modulus_mpa"] == pytest.approx(69000.0, rel=1e-6)
    assert props["yield_strength_mpa"] == pytest.approx(275.0, rel=1e-6)
    assert alu["data"]["density_read_kg_m3"] == pytest.approx(2700.0, rel=1e-6)
    assert alu["data"]["classification"] == "Aluminium Alloys"
