"""Material properties and library lookup for set_study_material (add-static-simulation)."""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from solidworks_mcp.adapters.solidworks import documentation as doc

_LIBRARY = """<?xml version="1.0" encoding="UTF-16"?>
<mstns:materials xmlns:mstns="http://www.solidworks.com/sldmaterials" version="2008.03">
  <classification name="Steel">
    <material name="Plain Carbon Steel" matid="1">
      <physicalproperties>
        <EX displayname="Elastic Modulus" value="0.21E+12"/>
        <NUXY displayname="Poisson's Ratio" value="0.28"/>
        <SIGXT value="4.1E+8"/>
        <SIGYLD displayname="Yield Strength" value="2.20594E+8"/>
      </physicalproperties>
    </material>
    <material name="Odd Steel" matid="2">
      <physicalproperties>
        <EX value="not-a-number"/>
      </physicalproperties>
    </material>
  </classification>
</mstns:materials>
"""


@pytest.fixture
def library(tmp_path: Path) -> Path:
    path = tmp_path / "SolidWorks Materials.sldmat"
    path.write_text(_LIBRARY, encoding="utf-16")
    return path


def test_material_properties_reads_si_values_as_mpa(library: Path) -> None:
    props = doc.material_properties(str(library), "Plain Carbon Steel")

    assert props == {
        "elastic_modulus_mpa": 210000.0,
        "poisson_ratio": 0.28,
        "yield_strength_mpa": 220.594,
        "tensile_strength_mpa": 410.0,
    }


def test_material_properties_missing_or_bad_values(
    library: Path, tmp_path: Path
) -> None:
    odd = doc.material_properties(str(library), "Odd Steel")
    assert odd == {
        "elastic_modulus_mpa": None,
        "poisson_ratio": None,
        "yield_strength_mpa": None,
        "tensile_strength_mpa": None,
    }
    assert doc.material_properties(str(library), "Unobtainium") is None
    assert doc.material_properties(str(tmp_path / "missing.sldmat"), "x") is None


def test_list_payload_is_unchanged_by_the_properties(library: Path) -> None:
    entries = doc._parse_material_library(str(library))
    assert entries[0] == {
        "name": "Plain Carbon Steel",
        "classification": "Steel",
        "database": "SolidWorks Materials",
    }


def test_find_library_material(library: Path, tmp_path: Path) -> None:
    files = doc.library_files([str(tmp_path), str(tmp_path / "nope")])
    assert files == [str(library)]

    assert doc.find_library_material(files, "Plain Carbon Steel") == (
        str(library),
        "SolidWorks Materials",
    )
    found = doc.find_library_material(
        files, "Plain Carbon Steel", "SOLIDWORKS Materials"
    )
    assert found is not None and found[1] == "SolidWorks Materials"
    assert doc.find_library_material(files, "Plain Carbon Steel", "Custom") is None
    assert doc.find_library_material(files, "Unobtainium") is None


def test_material_library_folders_adds_the_built_in_folder() -> None:
    # The folder is read from disk, so it is built with the host's os.path:
    # use a host-style install path (C:\SW on Windows, /SW on the Linux CI).
    install = os.path.join(os.path.abspath(os.sep), "SW")
    app = SimpleNamespace(
        GetUserPreferenceStringValue=lambda _p: r"C:\Custom; ",
        GetExecutablePath=lambda: os.path.join(install, "SLDWORKS.exe"),
        GetCurrentLanguage=lambda: "english",
    )
    adapter = SimpleNamespace(_attempt=lambda fn, default=None: fn())

    folders = doc.material_library_folders(adapter, app)

    assert folders == [
        r"C:\Custom",
        os.path.join(install, "lang", "english", "sldmaterials"),
    ]
