"""Custom materials in a server-owned library (``material_library``).

The fakes follow the 2026-12-07 probe (com-api-pitfalls #105): SolidWorks
finds a library by name among the configured folders and re-reads it on each
assignment; the mass follows the library's density.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import (
    AdapterResult,
    AdapterResultStatus,
    MassProperties,
)
from solidworks_mcp.adapters.solidworks import material_library as ml
from solidworks_mcp.adapters.solidworks.material_library import (
    SolidWorksMaterialLibraryMixin,
)
from tests.solidworks_mcp.adapters.solidworks.test_documentation import _Harness

_BASE_LIBRARY = """<?xml version="1.0" encoding="utf-16"?>
<mstns:materials xmlns:mstns="http://www.solidworks.com/sldmaterials" version="2008.03">
  <classification name="Steel">
    <material name="AISI 1020">
      <shaders><cgshader2 name="PolishedSteel" /></shaders>
      <physicalproperties>
        <EX displayname="Elastic Modulus" value="0.20E+12" />
        <NUXY displayname="Poisson's Ratio" value="0.29" />
        <DENS displayname="Density" value="0.79E+04" />
        <SIGYLD displayname="Yield Strength" value="3.51571E+8" />
        <CUSTOM displayname="Odd" value="n/a" />
      </physicalproperties>
    </material>
    <material name="Weightless">
      <physicalproperties>
        <EX displayname="Elastic Modulus" value="1E+9" />
      </physicalproperties>
    </material>
  </classification>
</mstns:materials>
"""
_VOLUME_MM3 = 24000.0


def _write(path: Path, text: str, encoding: str = "utf-16") -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding=encoding)


def _setup(tmp_path: Path) -> tuple[Path, Path, SimpleNamespace]:
    """A custom folder, the built-in library and a fake ``swApp``."""
    custom = tmp_path / "Custom Materials"
    exe = tmp_path / "sw" / "SLDWORKS.exe"
    _write(
        tmp_path
        / "sw"
        / "lang"
        / "english"
        / "sldmaterials"
        / "SOLIDWORKS Materials.sldmat",
        _BASE_LIBRARY,
    )
    app = SimpleNamespace(
        GetUserPreferenceStringValue=lambda _pref: str(custom),
        GetExecutablePath=lambda: str(exe),
        GetCurrentLanguage=lambda: "english",
    )
    return custom, exe, app


def _part(custom: Path, sticks: bool = True) -> SimpleNamespace:
    """A part that resolves a library by name in ``custom``, as SolidWorks does."""
    state: dict[str, Any] = {"material": "", "density": 1000.0}

    def set_material(_config: str, library: str, name: str) -> None:
        path = custom / f"{library}.sldmat"
        props = ml.physical_properties(str(path), name) if path.exists() else {}
        if sticks and props:
            state["material"] = name
            state["density"] = props["DENS"]
        raise RuntimeError("The server threw an exception.")

    part = SimpleNamespace(
        GetType=lambda: 1,
        GetMaterialPropertyName2=lambda _config, _db: state["material"],
        SetMaterialPropertyName2=set_material,
        EditRebuild3=lambda: True,
    )
    part.state = state
    return part


class _Lib(SolidWorksMaterialLibraryMixin, _Harness):
    """The mixin, the documentation mixin's set_material and a mass read."""

    def __init__(self, model: Any = None, app: Any = None, volume: float = _VOLUME_MM3):
        super().__init__(model, app)
        self.volume = volume

    async def get_mass_properties(self) -> AdapterResult[MassProperties]:
        if self.currentModel is None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error="none")
        density = self.currentModel.state["density"]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=MassProperties(
                volume=self.volume,
                surface_area=0.0,
                mass=density * self.volume * 1e-9,
                center_of_mass=[0.0, 0.0, 0.0],
                moments_of_inertia={},
            ),
        )


# ---- pure helpers ------------------------------------------------------------------


def test_library_name() -> None:
    assert ml.library_name(None) == "MCP Materials"
    assert ml.library_name(" Shop.sldmat ") == "Shop"
    for bad in ("a/b", "C:x", ".sldmat"):
        with pytest.raises(ValueError, match="not a path"):
            ml.library_name(bad)
    with pytest.raises(ValueError, match="library is required"):
        ml.library_name("  ")
    with pytest.raises(ValueError, match="longer than 100"):
        ml.library_name("x" * 101)


def test_material_request() -> None:
    request = ml.material_request(
        " Alloy ",
        {"density_kg_m3": 2000, "elastic_modulus_mpa": 70000, "poisson_ratio": None},
    )
    assert request == {
        "name": "Alloy",
        "classification": "Custom",
        "based_on": None,
        "si": {"DENS": 2000.0, "EX": 7.0e10},
    }
    based = ml.material_request("B", {"thermal_expansion_per_k": -1e-6}, "Metal", "X")
    assert based["based_on"] == "X" and based["si"] == {"ALPX": -1e-6}


@pytest.mark.parametrize(
    ("properties", "based_on", "message"),
    [
        ({"colour": 1}, None, "Unknown material propert"),
        ({}, None, "density_kg_m3 is required"),
        ({"density_kg_m3": "x"}, None, "density_kg_m3 must be a number"),
        ({"density_kg_m3": math.inf}, None, "must be a number"),
        ({"density_kg_m3": 0}, None, "density_kg_m3 must be positive"),
        ({"poisson_ratio": 0.5}, "X", "between 0 and 0.5"),
        ({}, " ", "based_on is required"),
    ],
)
def test_material_request_refuses(properties, based_on, message) -> None:
    with pytest.raises(ValueError, match=message):
        ml.material_request("A", properties, None, based_on)


def test_user_units_and_custom_folder() -> None:
    assert ml.user_units({"DENS": 2000.0, "EX": 7e10, "ODD": 1.0}) == {
        "density_kg_m3": 2000.0,
        "elastic_modulus_mpa": 70000.0,
    }
    builtin = os.path.join("x", "lang", "english", "sldmaterials")
    assert ml.custom_folder([builtin, "C:/mine"]) == "C:/mine"
    with pytest.raises(LookupError, match="No custom material folder"):
        ml.custom_folder([builtin])


def test_files(tmp_path: Path) -> None:
    owned = tmp_path / "Owned.sldmat"
    _write(owned, f"<!-- {ml.MARKER} --><x/>", encoding="utf-8")
    broken = tmp_path / "Broken.sldmat"
    _write(broken, "<not xml")

    assert ml.is_owned(str(owned))
    assert not ml.is_owned(str(tmp_path / "missing.sldmat"))
    assert ml.physical_properties(str(broken), "A") == {}
    assert ml.physical_properties(str(owned), "A") == {}
    assert ml.read_library(str(broken)) == []

    materials = [
        {"name": 'A & "B"', "classification": "C<1>", "si": {"DENS": 2000.0}},
        {"name": "D", "classification": "C<1>", "si": {"EX": 1e9, "ODD": 2.0}},
    ]
    _write(tmp_path / "Round.sldmat", ml.render_library(materials))
    assert ml.read_library(str(tmp_path / "Round.sldmat")) == materials
    assert ml.is_owned(str(tmp_path / "Round.sldmat"))


# ---- create_material ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_creates_assigns_and_reads_the_density(tmp_path: Path) -> None:
    custom, _exe, app = _setup(tmp_path)
    part = _part(custom)

    result = await _Lib(part, app).create_material(
        "Test Alloy", {"density_kg_m3": 2000, "yield_strength_mpa": 150}
    )

    path = str(custom / "MCP Materials.sldmat")
    assert result.is_success, result.error
    assert result.data == {
        "material": "Test Alloy",
        "classification": "Custom",
        "library": "MCP Materials",
        "path": path,
        "based_on": None,
        "replaced": False,
        "properties": {"density_kg_m3": 2000.0, "yield_strength_mpa": 150.0},
        "materials": ["Test Alloy"],
        "applied": True,
        "assigned": "Test Alloy",
        "density_read_kg_m3": 2000.0,
    }
    assert ml.is_owned(path)


@pytest.mark.asyncio
async def test_a_second_material_and_replace(tmp_path: Path) -> None:
    custom, _exe, app = _setup(tmp_path)
    lib = _Lib(_part(custom), app)
    await lib.create_material("A", {"density_kg_m3": 2000}, apply=False)
    await lib.create_material("B", {"density_kg_m3": 3000}, "Other", apply=False)

    again = await lib.create_material("a", {"density_kg_m3": 4000})
    replaced = await lib.create_material("a", {"density_kg_m3": 4000}, replace=True)

    assert again.error.endswith(
        "The library 'MCP Materials' already holds a material 'A'; set replace to "
        "overwrite it."
    )
    assert replaced.data["replaced"] is True
    assert replaced.data["materials"] == ["a", "B"]
    assert replaced.data["density_read_kg_m3"] == 4000.0


@pytest.mark.asyncio
async def test_based_on_copies_then_overrides(tmp_path: Path) -> None:
    custom, _exe, app = _setup(tmp_path)

    result = await _Lib(_part(custom), app).create_material(
        "Light Steel", {"density_kg_m3": 7000}, based_on="AISI 1020", library="Shop"
    )

    assert result.data["properties"] == {
        "elastic_modulus_mpa": 200000.0,
        "poisson_ratio": 0.29,
        "density_kg_m3": 7000.0,
        "yield_strength_mpa": 351.571,
    }
    assert result.data["path"] == str(custom / "Shop.sldmat")
    assert result.data["density_read_kg_m3"] == 7000.0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("based_on", "message"),
    [
        ("Unobtainium", "based_on material 'Unobtainium' is not in any configured"),
        ("Weightless", "'Weightless' has no density; give density_kg_m3."),
    ],
)
async def test_based_on_refusals(tmp_path: Path, based_on: str, message: str) -> None:
    custom, _exe, app = _setup(tmp_path)

    result = await _Lib(_part(custom), app).create_material("A", {}, based_on=based_on)

    assert message in result.error
    assert not (custom / "MCP Materials.sldmat").exists()


@pytest.mark.asyncio
async def test_the_users_library_is_left_alone(tmp_path: Path) -> None:
    custom, _exe, app = _setup(tmp_path)
    mine = custom / "Custom Materials.sldmat"
    _write(mine, _BASE_LIBRARY)

    created = await _Lib(_part(custom), app).create_material(
        "A", {"density_kg_m3": 1}, library="Custom Materials"
    )
    deleted = await _Lib(None, app).delete_material("AISI 1020", "Custom Materials")

    for result in (created, deleted):
        assert "was not written by this server, so it is left alone" in result.error
    assert mine.read_text(encoding="utf-16") == _BASE_LIBRARY


@pytest.mark.asyncio
async def test_an_assignment_that_does_not_stick(tmp_path: Path) -> None:
    custom, _exe, app = _setup(tmp_path)

    result = await _Lib(_part(custom, sticks=False), app).create_material(
        "A", {"density_kg_m3": 2000}
    )

    assert result.error.startswith(
        "Wrote 'A' to the library 'MCP Materials' but could not assign it:"
    )
    assert (custom / "MCP Materials.sldmat").exists()


@pytest.mark.asyncio
async def test_no_density_read_without_a_volume(tmp_path: Path) -> None:
    custom, _exe, app = _setup(tmp_path)

    result = await _Lib(_part(custom), app, volume=0.0).create_material(
        "A", {"density_kg_m3": 2000}
    )

    assert result.data["applied"] and result.data["density_read_kg_m3"] is None


@pytest.mark.asyncio
async def test_create_guards(tmp_path: Path) -> None:
    custom, _exe, app = _setup(tmp_path)

    bad = await _Lib(_part(custom), app).create_material("A", {})
    no_part = await _Lib(None, app).create_material("A", {"density_kg_m3": 1})
    offline = await _Lib(_part(custom), None).create_material("A", {"density_kg_m3": 1})
    unapplied = await _Lib(None, app).create_material(
        "A", {"density_kg_m3": 1}, apply=False
    )

    assert bad.error.startswith("density_kg_m3 is required")
    assert no_part.error == "No active model"
    assert offline.error == "Not connected to SolidWorks"
    assert unapplied.data["applied"] is False and unapplied.data["assigned"] is None


@pytest.mark.asyncio
async def test_no_custom_folder(tmp_path: Path) -> None:
    _custom, _exe, app = _setup(tmp_path)
    app.GetUserPreferenceStringValue = lambda _pref: ""

    result = await _Lib(None, app).create_material(
        "A", {"density_kg_m3": 1}, apply=False
    )

    assert "No custom material folder is configured" in result.error


# ---- delete_material ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_deletes_then_removes_the_empty_library(tmp_path: Path) -> None:
    custom, _exe, app = _setup(tmp_path)
    lib = _Lib(None, app)
    for name in ("A", "B"):
        await lib.create_material(name, {"density_kg_m3": 1}, apply=False)
    path = custom / "MCP Materials.sldmat"

    first = await lib.delete_material("a")
    last = await lib.delete_material("B")
    gone = await lib.delete_material("B")

    assert first.data == {
        "deleted": "A",
        "library": "MCP Materials",
        "path": str(path),
        "materials": ["B"],
    }
    assert last.data["materials"] == [] and not path.exists()
    assert f"There is no library 'MCP Materials' ({path})." in gone.error


@pytest.mark.asyncio
async def test_delete_refusals(tmp_path: Path) -> None:
    _custom, _exe, app = _setup(tmp_path)
    lib = _Lib(None, app)
    await lib.create_material("A", {"density_kg_m3": 1}, apply=False)

    unknown = await lib.delete_material("Z")
    bad = await lib.delete_material("A", "x/y")
    offline = await _Lib(None, None).delete_material("A")

    assert "The library 'MCP Materials' has no material 'Z'; it holds ['A']." in (
        unknown.error
    )
    assert "not a path" in bad.error
    assert offline.error == "Not connected to SolidWorks"
