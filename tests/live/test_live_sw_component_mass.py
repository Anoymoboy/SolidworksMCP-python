r"""Mass properties of each assembly component (add-component-mass), on real SolidWorks.

A 40 x 30 x 20 mm block (24 000 mm³, no material: 1 000 kg/m³) and a
30 x 30 x 10 mm plate in Plain Carbon Steel (9 000 mm³ at 7 800 kg/m³) are
built, saved and put in an assembly, the plate at x = 80 mm. The tool goes
through MCP as an agent would call it:

- every component: the plate reads 70.2 g, the block 24 g, and they sum to
  the assembly's 94.2 g; the plate's material reads back;
- one component by name, case ignored; an unknown name is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_component_mass.py::test_block_and_steel_plate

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

    mcp = FastMCP("component-mass-live")
    await register_analysis_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _part(scratch: Any, path: str, w: float, h: float, d: float) -> None:
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, w, h)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=d))).is_success
    assert (await adapter.save_file(path)).is_success
    scratch.written_files.append(path)


@pytest.mark.asyncio
async def test_block_and_steel_plate(scratch, tmp_path):
    adapter = scratch.adapter
    tools = await _tools(adapter)
    block = str(tmp_path / "mass_block.SLDPRT")
    plate = str(tmp_path / "mass_plate.SLDPRT")
    await _part(scratch, block, 40, 30, 20)
    await _part(scratch, plate, 30, 30, 10)
    steel = await adapter.set_material("Plain Carbon Steel")
    assert steel.is_success, steel.error
    assert (await adapter.save_file(plate)).is_success
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(block, 0.0, 0.0, 0.0)).is_success
    assert (await adapter.insert_component(plate, 0.08, 0.0, 0.0)).is_success

    every = await _call(tools["get_component_mass_properties"], None, "every component")
    one = await _call(
        tools["get_component_mass_properties"],
        {"components": ["MASS_PLATE-1"]},
        "the plate by name",
    )
    unknown = await _call(
        tools["get_component_mass_properties"],
        {"components": ["nothing-9"]},
        "an unknown component",
    )

    assert every["status"] == "success", every
    rows = {c["name"]: c for c in every["data"]["components"]}
    assert rows["mass_plate-1"]["mass_g"] == pytest.approx(70.2, rel=1e-3)
    assert rows["mass_plate-1"]["volume_mm3"] == pytest.approx(9000.0, rel=1e-4)
    assert rows["mass_plate-1"]["material"] == "Plain Carbon Steel"
    assert rows["mass_block-1"]["mass_g"] == pytest.approx(24.0, rel=1e-3)
    assert every["data"]["assembly_mass_g"] == pytest.approx(94.2, rel=1e-3)
    assert every["data"]["listed_mass_g"] == pytest.approx(94.2, rel=1e-3)
    assert [c["name"] for c in one["data"]["components"]] == ["mass_plate-1"]
    assert one["data"]["assembly_mass_g"] == pytest.approx(94.2, rel=1e-3)
    assert unknown["status"] == "error" and unknown["error_type"] == "not_found"
