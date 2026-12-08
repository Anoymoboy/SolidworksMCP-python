r"""Custom materials (add-create-material), on real SolidWorks.

A 40 x 30 x 20 mm block (24 000 mm3). Through MCP as an agent would call
it, create_material writes "Test Alloy" at 2000 kg/m3 to a library of its
own in the configured custom material folder and assigns it: the block
weighs 48 g. "Test Beta", based on AISI 1020 at 3000 kg/m3, keeps the
steel's 200 GPa modulus and weighs 72 g; Test Alloy rewritten at 4000 kg/m3
weighs 96 g. The user's own "Custom Materials" library is refused and left
byte for byte. Both materials are then deleted and the library file goes.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_create_material.py::test_write_assign_delete

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import os
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_remove_material import _tools
from tests.live.test_live_sw_static_simulation import _part_template
from tests.live.test_live_sw_surface_finish import _call

_LIBRARY = "MCP Live Test Materials"


async def _mass(adapter: Any, label: str) -> float:
    mass = (await adapter.get_mass_properties()).data.mass
    evidence(f"{label} mass kg", mass)
    return mass


@pytest.mark.asyncio
async def test_write_assign_delete(scratch):
    from solidworks_mcp.adapters.base import ExtrusionParameters
    from solidworks_mcp.adapters.solidworks import material_library as ml
    from solidworks_mcp.adapters.solidworks.documentation import (
        material_library_folders,
    )

    adapter = scratch.adapter
    tools = await _tools(adapter)
    folder = ml.custom_folder(material_library_folders(adapter, adapter.swApp))
    path = os.path.join(folder, f"{_LIBRARY}.sldmat")
    assert not os.path.exists(path), f"{path} is left from an earlier run"
    users = os.path.join(folder, "Custom Materials.sldmat")
    users_before = open(users, "rb").read() if os.path.exists(users) else None
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    try:
        alloy = await _call(
            tools["create_material"],
            {"name": "Test Alloy", "density_kg_m3": 2000, "library": _LIBRARY},
            "create Test Alloy",
        )
        alloy_mass = await _mass(adapter, "Test Alloy")
        beta = await _call(
            tools["create_material"],
            {
                "name": "Test Beta",
                "density_kg_m3": 3000,
                "based_on": "AISI 1020",
                "classification": "Live Test",
                "library": _LIBRARY,
            },
            "create Test Beta",
        )
        beta_mass = await _mass(adapter, "Test Beta")
        again = await _call(
            tools["create_material"],
            {
                "name": "Test Alloy",
                "density_kg_m3": 4000,
                "library": _LIBRARY,
                "replace": True,
            },
            "rewrite Test Alloy",
        )
        again_mass = await _mass(adapter, "Test Alloy at 4000")
        refused = await _call(
            tools["create_material"],
            {
                "name": "Test Alloy",
                "density_kg_m3": 1,
                "library": "Custom Materials",
                "apply": False,
            },
            "the user's library",
        )
        material = await _call(tools["get_material"], None, "material")
    finally:
        await adapter.remove_material()
        deleted = [
            await _call(
                tools["delete_material"], {"name": name, "library": _LIBRARY}, name
            )
            for name in ("Test Alloy", "Test Beta")
        ]

    assert alloy["data"]["assigned"] == "Test Alloy"
    assert alloy["data"]["density_read_kg_m3"] == pytest.approx(2000.0, rel=1e-6)
    assert alloy_mass == pytest.approx(0.048, abs=1e-6)
    assert beta["data"]["properties"]["elastic_modulus_mpa"] == pytest.approx(200000.0)
    assert beta["data"]["materials"] == ["Test Alloy", "Test Beta"]
    assert beta_mass == pytest.approx(0.072, abs=1e-6)
    assert again["data"]["replaced"] is True
    assert again_mass == pytest.approx(0.096, abs=1e-6)
    assert refused["error_type"] == "invalid_input"
    assert material["data"]["database"] == _LIBRARY
    users_after = open(users, "rb").read() if os.path.exists(users) else None
    assert users_after == users_before
    assert [d["status"] for d in deleted] == ["success", "success"]
    assert not os.path.exists(path)
