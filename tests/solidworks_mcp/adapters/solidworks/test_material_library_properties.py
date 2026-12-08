"""The assigned material's physical properties (``get_material_properties``)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from solidworks_mcp.adapters.solidworks import material_library as ml
from tests.solidworks_mcp.adapters.solidworks.test_material_library import (
    _Lib,
    _part,
    _setup,
)


def _assigned(custom: Path, name: str, database: str = "") -> SimpleNamespace:
    part = _part(custom)
    part.state.update(material=name, density=7900.0)
    part.GetMaterialPropertyName2 = lambda _config, _db: (name, database)
    return part


def test_helpers() -> None:
    properties, missing = ml.describe_properties({"DENS": 7900.0, "EX": 2e11, "X": 1})

    assert properties == {"density_kg_m3": 7900.0, "elastic_modulus_mpa": 200000.0}
    assert missing == [f for f in ml.FIELDS if f not in properties]
    assert ml.not_in_library("A", None, []) == (
        "Material 'A' is not in any configured material library; searched: no folders."
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("database", ["SOLIDWORKS Materials", "Moved Library", ""])
async def test_reads_the_library_values(tmp_path: Path, database: str) -> None:
    custom, exe, app = _setup(tmp_path)

    result = await _Lib(
        _assigned(custom, "AISI 1020", database), app
    ).get_material_properties()

    library = exe.parent / "lang" / "english" / "sldmaterials"
    assert result.is_success, result.error
    assert result.data == {
        "material": "AISI 1020",
        "database": "SOLIDWORKS Materials",
        "classification": "Steel",
        "file": str(library / "SOLIDWORKS Materials.sldmat"),
        "configuration": None,
        "properties": {
            "elastic_modulus_mpa": 200000.0,
            "poisson_ratio": 0.29,
            "density_kg_m3": 7900.0,
            "yield_strength_mpa": 351.571,
        },
        "missing": [
            "shear_modulus_mpa",
            "tensile_strength_mpa",
            "thermal_conductivity_w_mk",
            "specific_heat_j_kgk",
            "thermal_expansion_per_k",
        ],
        "density_read_kg_m3": 7900.0,
    }


@pytest.mark.asyncio
async def test_refusals(tmp_path: Path) -> None:
    custom, _exe, app = _setup(tmp_path)

    bare = await _Lib(_part(custom), app).get_material_properties()
    unknown = await _Lib(
        _assigned(custom, "Unobtainium", "Gone"), app
    ).get_material_properties()
    no_part = await _Lib(None, app).get_material_properties()
    flat = await _Lib(
        _assigned(custom, "AISI 1020"), app, volume=0.0
    ).get_material_properties("Default")

    assert bare.error == ml.no_material()
    assert unknown.error.startswith(
        "Material 'Unobtainium' (library 'Gone') is not in any configured material "
        "library; searched: "
    )
    assert no_part.error == "No active model"
    assert flat.data["configuration"] == "Default"
    assert flat.data["density_read_kg_m3"] is None
