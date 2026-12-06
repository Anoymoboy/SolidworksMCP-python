"""Ambient conditions and the global mesh (``flow_conditions``) over the flow fakes.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #87): the global
initial conditions hold 9 pressure, 10 temperature and 11-13 velocity; the
global mesh settings hold 7, the initial mesh level.
"""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.solidworks import flow_conditions as fc
from solidworks_mcp.adapters.solidworks import flow_simulation as fs
from tests.solidworks_mcp.adapters.solidworks.test_flow_simulation import (
    _Adapter as _FlowAdapter,
)
from tests.solidworks_mcp.adapters.solidworks.test_flow_simulation import (
    _Doc,
    _Model,
    doc,  # noqa: F401 - the fixture
)


class _Adapter(fc.SolidWorksFlowConditionsMixin, _FlowAdapter):
    """The flow fakes' adapter with the conditions methods."""


def test_requests() -> None:
    assert fc.ambient_request([10, 0, 0]) == {
        "velocity_mps": [10.0, 0.0, 0.0],
        "pressure_pa": None,
        "temperature_k": None,
    }
    assert fc.ambient_request(pressure_pa=2e5, temperature_k=350)["pressure_pa"] == 2e5
    assert fc.mesh_level(5) == 5
    for args, message in (
        ((), "Give velocity_mps"),
        (([1, 2],), "velocity_mps must be"),
        (([1, 2, True],), "velocity_mps must be"),
        ((None, 0), "absolute pressure above 0"),
        ((None, None, 0.5), "from 1 to 5000 K"),
    ):
        with pytest.raises(ValueError, match=message):
            fc.ambient_request(*args)
    for bad in (0, 8, 3.0, True):
        with pytest.raises(ValueError, match="whole number from 1 to 7"):
            fc.mesh_level(bad)


def test_run_needs_no_opening_without_inlets_or_outlets() -> None:
    assert fs.missing_for_run([], 1) == []
    assert "pressure opening" in fs.missing_for_run(["inlet_velocity"], 1)[0]
    assert fs.unit_of("SG Force (X) 1") == "N"


@pytest.mark.asyncio
async def test_set_flow_ambient(doc: _Doc) -> None:  # noqa: F811
    adapter = _Adapter()
    await adapter.create_flow_project("Drag")
    project = doc.projects["Drag"]
    made = await adapter.set_flow_ambient([0.075, 0, 0], 100000, 300, "Drag")
    project.GlobalInitialConditions.params.pop(13)
    partial = await adapter.set_flow_ambient(pressure_pa=101325)
    missing = await adapter.set_flow_ambient([1, 1, 1])
    bad = await adapter.set_flow_ambient()
    drawing = await _Adapter(_Model(doc_type=3)).set_flow_ambient([1, 0, 0])

    assert made.data == {
        "project": "Drag",
        "velocity_mps": [0.075, 0.0, 0.0],
        "pressure_pa": 100000.0,
        "temperature_k": 300.0,
    }
    assert partial.data["velocity_mps"] == [0.075, 0.0, None]
    assert missing.error == "Flow Simulation refused 1.0 m/s."
    assert "Give velocity_mps" in bad.error
    assert "set_flow_ambient works on a part" in drawing.error


@pytest.mark.asyncio
async def test_set_flow_mesh(doc: _Doc) -> None:  # noqa: F811
    adapter = _Adapter()
    await adapter.create_flow_project("Drag")
    project = doc.projects["Drag"]
    made = await adapter.set_flow_mesh(5)
    level = project.GlobalMeshSettings.params[7]
    level.code = 4
    refused = await adapter.set_flow_mesh(6, "Drag")
    level.code = 0

    class _Clamped(type(level)):
        def SetLongValue(self, value: int) -> int:  # noqa: N802
            self.LongValue = 4
            return 0

    project.GlobalMeshSettings.params[7] = _Clamped(7)
    clamped = await adapter.set_flow_mesh(7)
    project.GlobalMeshSettings.params = {}
    absent = await adapter.set_flow_mesh(2)
    bad = await adapter.set_flow_mesh(9)
    drawing = await _Adapter(_Model(doc_type=3)).set_flow_mesh(3)

    assert made.data == {"project": "Drag", "level": 5}
    assert refused.error == "Flow Simulation refused mesh level 6."
    assert clamped.error == "Flow Simulation set mesh level 4, not 7."
    assert absent.error == "Flow Simulation refused mesh level 2."
    assert "whole number" in bad.error
    assert "set_flow_mesh works on a part" in drawing.error
