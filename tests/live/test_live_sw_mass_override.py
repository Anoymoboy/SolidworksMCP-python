r"""Overriding mass and centre of mass (add-mass-override), on real SolidWorks.

A 40 x 30 x 20 mm block (24 000 mm3) in Plain Carbon Steel weighs
24 000 mm3 x 7.8 g/cm3 = 187.2 g with its centre at (20, 15, 10) mm. The
tool goes through MCP as an agent would call it:

- the mass set to 1.25 kg reads back, the volume stays 24 000 mm3, and
  get_mass_properties sees it too;
- the centre of mass set to (10, 20, 30) mm reads back with the mass kept;
- clear puts back 187.2 g at (20, 15, 10) mm;
- clear with a mass is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_mass_override.py::test_override_and_clear

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_component_mass import _tools
from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call


@pytest.mark.asyncio
async def test_override_and_clear(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    tools = await _tools(adapter)
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.set_material("Plain Carbon Steel")).is_success
    tool = tools["override_mass_properties"]

    mass = await _call(tool, {"mass_kg": 1.25}, "mass 1.25 kg")
    seen = await adapter.get_mass_properties()
    evidence("get_mass_properties after", {"mass": seen.data.mass})
    centre = await _call(tool, {"center_of_mass_mm": [10, 20, 30]}, "centre")
    cleared = await _call(tool, {"clear": True}, "clear")
    mixed = await _call(tool, {"clear": True, "mass_kg": 2}, "clear with a mass")

    before = mass["data"]["before"]
    assert before["mass_kg"] == pytest.approx(0.1872, abs=1e-6)
    assert before["center_of_mass_mm"] == pytest.approx([20, 15, 10], abs=1e-6)
    assert mass["data"]["after"]["mass_kg"] == pytest.approx(1.25)
    assert mass["data"]["after"]["volume_mm3"] == pytest.approx(24000, abs=0.01)
    assert seen.data.mass == pytest.approx(1.25)
    after = centre["data"]["after"]
    assert after["center_of_mass_mm"] == pytest.approx([10, 20, 30], abs=1e-6)
    assert after["mass_kg"] == pytest.approx(1.25)
    restored = cleared["data"]["after"]
    assert restored["mass_kg"] == pytest.approx(0.1872, abs=1e-6)
    assert restored["center_of_mass_mm"] == pytest.approx([20, 15, 10], abs=1e-6)
    assert not restored["mass_overridden"]
    assert not restored["center_of_mass_overridden"]
    assert mixed["status"] == "error" and mixed["error_type"] == "invalid_input"
