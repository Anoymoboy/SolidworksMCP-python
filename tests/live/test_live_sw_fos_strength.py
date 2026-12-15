"""Compare a cantilever's peak stress with a supplied strength on real SolidWorks."""

import pytest

from tests.live.test_live_sw_static_simulation import _bar, _ok, _tools


@pytest.mark.asyncio
async def test_cantilever_strength(scratch):
    tools = await _tools(scratch.adapter)
    fixed, free = await _bar(scratch.adapter, tools)
    await _ok(tools["create_study"], {"name": "Strength"})
    material = await _ok(
        tools["set_study_material"], {"material_name": "Plain Carbon Steel"}
    )
    assert material["yield_strength_mpa"] > 0
    await _ok(tools["add_fixture"], {"faces": [fixed]})
    # Keep the ratio large enough that rounding to four places costs < 1 ppm.
    await _ok(
        tools["add_load"],
        {
            "faces": [free],
            "load_type": "force",
            "value": 0.1,
            "direction": "Top Plane",
            "reverse": True,
        },
    )
    await _ok(tools["mesh_study"], {"element_size_mm": 2.0})
    await _ok(tools["run_study"])
    read = tools["get_study_results"]
    original = await _ok(read, {"reactions": False})
    automatic = original["factor_of_safety"]["min"]
    assert automatic > 0
    result = await _ok(read, {"strength_mpa": 100, "reactions": False})
    peak = result["von_mises_mpa"]["max"]["value"]
    fos = result["factor_of_safety"]
    assert fos["min"] == automatic
    assert fos["against_strength"]["min"] == pytest.approx(100 / peak, rel=1e-6)
