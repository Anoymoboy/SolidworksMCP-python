"""Reading back Parasolid, 3MF, ACIS, AMF, IFC and VDA-FS exports (``export_formats``)."""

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


def test_sat_amf_ifc_vda(tmp_path: Any) -> None:
    paths = {}
    for kind, ext in (
        ("sat", "a.sat"),
        ("amf", "a.amf"),
        ("ifc", "a.ifc"),
        ("vda", "a.vda"),
    ):
        path = tmp_path / ext
        path.write_bytes(ef.mock_file(kind))
        paths[kind] = str(path)

    assert ef.READERS["sat"](paths["sat"])["acis_version"] == "33.0.1"
    amf = ef.READERS["amf"](paths["amf"])
    assert amf["bounding_box_mm"] == [60.0, 40.0, 10.0]
    assert amf["vertices"] == 8 and amf["triangles"] == 12 and amf["objects"] == 1
    assert ef.READERS["ifc"](paths["ifc"])["schema"] == "IFC2X3"
    assert ef.READERS["vda"](paths["vda"])["vda_version"] == "2.0"
    assert ef.checked_path("b.AMF", "amf") == "b.AMF"


def test_read_back_refusals(tmp_path: Any) -> None:
    def write(name: str, data: bytes) -> str:
        path = tmp_path / name
        path.write_bytes(data)
        return str(path)

    cases = (
        (ef.read_sat, write("x.sat", b"not acis"), "does not read as ACIS text"),
        (ef.read_amf, write("x.amf", b"<amf"), "is not an AMF file"),
        (ef.read_amf, write("y.amf", b"<model/>"), "is not an AMF file"),
        (ef.read_amf, write("z.amf", b"<amf unit='inch'/>"), "holds no mesh"),
        (ef.read_ifc, write("x.ifc", b"nope"), "does not read as IFC"),
        (ef.read_vda, write("x.vda", b"nope\n"), "does not read as VDA-FS"),
        (ef.read_sat, str(tmp_path / "missing.sat"), "did not write"),
    )
    for reader, path, message in cases:
        with pytest.raises(RuntimeError, match=message):
            reader(path)
    bare = ef.read_sat(write("w.sat", b"700 0 1 0\nwriter without version\n"))
    assert bare["acis_version"] is None
    plain = ef.read_ifc(write("w.ifc", b"ISO-10303-21;\nFILE_SCHEMA\n"))
    assert plain["schema"] is None
    old = ef.read_vda(write("w.vda", b"X = HEADER / 1\nVDAFS VERSION 1\n"))
    assert old["vda_version"] is None
    inch = ef.read_amf(
        write(
            "i.amf",
            b"<amf unit='inch'><object><mesh><vertices><vertex><coordinates><x>1</x>"
            b"<y>0</y><z>0</z></coordinates></vertex><vertex><coordinates><x>0</x>"
            b"<y>0</y><z>0</z></coordinates></vertex></vertices></mesh></object></amf>",
        )
    )
    assert inch["bounding_box_mm"] == [25.4, 0.0, 0.0]


def test_xml_entities_are_refused(tmp_path: Any) -> None:
    """A file with entity declarations is reported, never expanded."""
    entity = b'<!DOCTYPE amf [<!ENTITY a "1">]>'
    amf = tmp_path / "e.amf"
    amf.write_bytes(entity + b"<amf unit='&a;'/>")

    with pytest.raises(RuntimeError, match="is not an AMF file"):
        ef.read_amf(str(amf))
    for model in (entity + b"<model/>", b"<model"):
        with pytest.raises(RuntimeError, match="does not read as XML"):
            ef.mesh_of(model)
