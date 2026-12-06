"""Reading back Parasolid and 3MF exports (``export_formats``)."""

from __future__ import annotations

import zipfile
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import export_formats as ef


def test_checked_path() -> None:
    assert ef.checked_path(" C:/out/a.X_T ", "parasolid") == "C:/out/a.X_T"
    assert ef.checked_path("a.x_b", "parasolid") == "a.x_b"
    assert ef.checked_path("a.3mf", "3mf") == "a.3mf"
    for bad in ("", None):
        with pytest.raises(ValueError, match="file_path must be a path ending in .3mf"):
            ef.checked_path(bad, "3mf")
    with pytest.raises(ValueError, match=r"must end in .x_t or .x_b .*'a.step'"):
        ef.checked_path("a.step", "parasolid")


def test_parasolid(tmp_path: Any) -> None:
    text = tmp_path / "a.x_t"
    text.write_bytes(b"**ABC**\n**PARASOLID !\n")
    binary = tmp_path / "a.x_b"
    binary.write_bytes(b"PS\x00\x01")
    odd = tmp_path / "odd.x_t"
    odd.write_bytes(b"not a part")

    assert ef.read_parasolid(str(text))["encoding"] == "text"
    assert ef.read_parasolid(str(binary)) == {
        "file_path": str(binary),
        "format": "Parasolid",
        "encoding": "binary",
        "file_size_bytes": 4,
    }
    with pytest.raises(RuntimeError, match="does not read as a Parasolid text file"):
        ef.read_parasolid(str(odd))
    with pytest.raises(RuntimeError, match="did not write 'none.x_t'"):
        ef.read_parasolid(str(tmp_path / "none.x_t"))


def test_3mf(tmp_path: Any) -> None:
    good = tmp_path / "box.3mf"
    with zipfile.ZipFile(good, "w") as package:
        package.writestr("3D/3dmodel.model", ef.box_3mf(60, 40, 10))
    inch = ef.box_3mf(1, 2, 3).replace(b'unit="millimeter"', b'unit="inch"')
    no_mesh = (
        b'<model xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02">'
        b"<resources/></model>"
    )
    empty = tmp_path / "empty.3mf"
    with zipfile.ZipFile(empty, "w") as package:
        package.writestr("Metadata/x.txt", "x")
    junk = tmp_path / "junk.3mf"
    junk.write_bytes(b"not a zip")

    found = ef.read_3mf(str(good))
    assert found["unit"] == "millimeter" and found["objects"] == 1
    assert (found["vertices"], found["triangles"]) == (8, 12)
    assert found["bounding_box_mm"] == [60.0, 40.0, 10.0]
    assert ef.mesh_of(inch)["bounding_box_mm"] == [25.4, 50.8, 76.2]
    with pytest.raises(RuntimeError, match="holds no mesh vertices"):
        ef.mesh_of(no_mesh)
    with pytest.raises(RuntimeError, match="holds no 3D model"):
        ef.read_3mf(str(empty))
    with pytest.raises(RuntimeError, match="is not a 3MF package"):
        ef.read_3mf(str(junk))
