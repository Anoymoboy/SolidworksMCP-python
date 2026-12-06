"""Heat transfer in flow projects (``flow_heat``), pure and over the flow fakes.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #86): the default
solid material is its own parameter list (32 takes a database path); a
surface heat source is feature 3 with its kind in 42 and W in 21 or W/m^2
in 22.
"""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.solidworks import flow_heat as fh
from solidworks_mcp.adapters.solidworks import flow_simulation as fs
from tests.solidworks_mcp.adapters.solidworks.test_flow_simulation import (
    _Adapter as _FlowAdapter,
)
from tests.solidworks_mcp.adapters.solidworks.test_flow_simulation import (
    _Doc,
    _Feature,
    _Model,
    doc,  # noqa: F401 - the fixture
)


class _Adapter(fh.SolidWorksFlowHeatMixin, _FlowAdapter):
    """The flow fakes' adapter with the heat methods."""


# ---- pure helpers ------------------------------------------------------------------


def test_material_path() -> None:
    assert fh.material_path("Metals\\Aluminum") == "Pre-Defined\\Metals\\Aluminum"
    assert fh.material_path(" Metals / Copper ") == "Pre-Defined\\Metals\\Copper"
    assert fh.material_path("Pre-Defined\\Glasses and Minerals\\Glass") == (
        "Pre-Defined\\Glasses and Minerals\\Glass"
    )
    assert fh.material_path("User Defined\\Mine") == "User Defined\\Mine"
    for bad in ("", " \\ ", 3):
        with pytest.raises(ValueError, match="solid_material must name"):
            fh.material_path(bad)


def test_source_request() -> None:
    assert fh.source_request("Heat Flux", -500) == {
        "kind": "heat_flux",
        "code": 1,
        "param": 22,
        "unit": "W/m^2",
        "value": -500.0,
    }
    for args, message in (
        (("glow", 1), "kind must be one of"),
        (("power", 0), "non-zero number \\(W\\)"),
        (("power", True), "non-zero"),
        (("power", float("inf")), "non-zero"),
    ):
        with pytest.raises(ValueError, match=message):
            fh.source_request(*args)


def test_read_material_shapes() -> None:
    class _Plain:
        def GetStringValue(self) -> str:  # noqa: N802
            return "Pre-Defined\\Metals\\Copper"

    class _Empty:
        def GetStringValue(self) -> None:  # noqa: N802
            return None

    assert fh.read_material(_Plain()) == "Pre-Defined\\Metals\\Copper"
    assert fh.read_material(_Empty()) == ""


# ---- set_flow_heat_transfer ------------------------------------------------------------


@pytest.mark.asyncio
async def test_set_flow_heat_transfer(doc: _Doc) -> None:  # noqa: F811
    adapter = _Adapter()
    await adapter.create_flow_project("Pipe")
    project = doc.projects["Pipe"]
    bare = await adapter.set_flow_heat_transfer(True)
    made = await adapter.set_flow_heat_transfer(True, "Metals\\Aluminum", "Pipe")
    unknown = await adapter.set_flow_heat_transfer(True, "Alloys\\Unobtainium")
    off = await adapter.set_flow_heat_transfer(False)
    not_bool = await adapter.set_flow_heat_transfer("yes")
    bad_name = await adapter.set_flow_heat_transfer(True, "")
    drawing = await _Adapter(_Model(doc_type=3)).set_flow_heat_transfer(False)

    assert bare.error == (
        "Conduction in solids needs a solid_material (e.g. 'Metals\\Aluminum')."
    )
    assert made.data == {
        "project": "Pipe",
        "conduction": True,
        "solid_material": "Pre-Defined\\Metals\\Aluminum",
    }
    assert unknown.error.startswith(
        "Flow Simulation has no solid material 'Pre-Defined\\\\Alloys\\\\Unobtainium'"
    )
    assert off.data["conduction"] is False and not project.EnableHeatTransferInSolids
    assert not_bool.error == "conduction must be true or false."
    assert "solid_material must name" in bad_name.error
    assert "set_flow_heat_transfer works on a part" in drawing.error


@pytest.mark.asyncio
async def test_set_flow_heat_transfer_edge_cases(doc: _Doc) -> None:  # noqa: F811
    adapter = _Adapter()
    await adapter.create_flow_project("Pipe")
    project = doc.projects["Pipe"]
    off = await adapter.set_flow_heat_transfer(False)
    off_material = await adapter.set_flow_heat_transfer(False, r"Metals\Copper")
    project.material.params = None  # a material holder with no parameters
    missing = await adapter.set_flow_heat_transfer(True, r"Metals\Copper")
    reverted = project.EnableHeatTransferInSolids
    project.material.params = [type(project.material)().params[0]]
    project.material.params[0].value = r"Pre-Defined\Metals\Copper"
    project.EnableHeatTransferInSolids = True
    kept = await adapter.set_flow_heat_transfer(True, r"Alloys\Unobtainium")

    class _Stuck(type(project)):
        @property
        def EnableHeatTransferInSolids(self) -> bool:  # noqa: N802
            return False

        @EnableHeatTransferInSolids.setter
        def EnableHeatTransferInSolids(self, value: bool) -> None:  # noqa: N802
            pass

    doc.projects["Pipe"] = doc.active = _Stuck("Pipe")
    unchanged = await adapter.set_flow_heat_transfer(True)

    assert off.data == {"project": "Pipe", "conduction": False, "solid_material": None}
    assert "set it with conduction on" in off_material.error
    assert "has no solid material" in missing.error and reverted is False
    assert "has no solid material" in kept.error
    assert project.EnableHeatTransferInSolids is True  # it was on before: kept on
    assert unchanged.error == (
        "Flow Simulation did not change heat conduction in solids."
    )


# ---- add_flow_heat_source --------------------------------------------------------------


@pytest.mark.asyncio
async def test_add_flow_heat_source(doc: _Doc) -> None:  # noqa: F811
    adapter = _Adapter()
    await adapter.create_flow_project("Pipe")
    project = doc.projects["Pipe"]
    made = await adapter.add_flow_heat_source([[15, 100, 0]], "power", 1.0)
    flux = await adapter.add_flow_heat_source([[15, 100, 0]], "heat_flux", 500, "Pipe")
    refused, unadded = _Feature(3), _Feature(3)
    refused.params[42].code = 4
    project.next = [refused]
    kind_refused = await adapter.add_flow_heat_source([[15, 100, 0]], "power", 1.0)
    project.add_ok = False
    project.next = [unadded]
    not_added = await adapter.add_flow_heat_source([[15, 100, 0]], "power", 1.0)
    bad = await adapter.add_flow_heat_source([], "power", 1.0)
    drawing = await _Adapter(_Model(doc_type=3)).add_flow_heat_source(
        [[1, 1, 1]], "power", 1.0
    )

    assert made.data == {
        "project": "Pipe",
        "name": "SG Goal 1",
        "kind": "power",
        "value": 1.0,
        "unit": "W",
        "faces": ["Revolve1//Face<5>"],
    }
    first = project.features[0]
    assert first.params[42].LongValue == 0 and first.params[21].Value == 1.0
    assert (
        project.features[1].params[22].Value == 500.0 and flux.data["unit"] == "W/m^2"
    )
    assert kind_refused.error == "Flow Simulation refused a power source."
    assert not_added.error == "Flow Simulation did not add the heat source."
    assert "faces must be" in bad.error
    assert "add_flow_heat_source works on a part" in drawing.error


def test_the_heat_mixin_is_on_the_real_adapter() -> None:
    from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

    assert issubclass(PyWin32Adapter, fh.SolidWorksFlowHeatMixin)
    assert fs.TEMPERATURE_PARAM == 10
