"""Reading back Parasolid, 3MF, ACIS, AMF, IFC and VDA-FS exports (``export_formats``)."""

from __future__ import annotations

import zipfile
from pathlib import Path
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


# ---- what a 3MF file builds --------------------------------------------------------

NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
PRODUCTION = "http://schemas.microsoft.com/3dmanufacturing/production/2015/06"
REL = "http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"


def _box(number: int, x: float, y: float, z: float) -> str:
    """A box object, corner at the origin."""
    text = ef.box_3mf(x, y, z).decode()
    return text[text.index("<object") : text.index("</resources>")].replace(
        'id="1"', f'id="{number}"'
    )


def _model(resources: str, build: str, head: str = 'unit="millimeter"') -> bytes:
    return (
        f'<model xmlns="{NS}" {head}><resources>{resources}</resources>'
        f"<build>{build}</build></model>"
    ).encode()


P, Q = _box(1, 40, 30, 20), _box(2, 10, 10, 50)


def test_3mf_places_what_the_build_places() -> None:
    """Two P and one Q, as an assembly: it used to read one P and one Q at 0, 0, 0."""
    flat = _model(
        P + Q,
        '<item objectid="1"/><item objectid="1" transform="1 0 0 0 1 0 0 0 1 0 100 0"/>'
        '<item objectid="2" transform="1 0 0 0 1 0 0 0 1 -70 10 5"/>',
    )
    nested = _model(
        P + Q + '<object id="3"><components><component objectid="1"/>'
        '<component objectid="1" transform="1 0 0 0 1 0 0 0 1 0 100 0"/>'
        '<component objectid="2" transform="1 0 0 0 1 0 0 0 1 -70 10 5"/>'
        "</components></object>",
        '<item objectid="3" transform="1 0 0 0 1 0 0 0 1 70 0 0"/>',
    )

    one, two = ef.mesh_of(flat), ef.mesh_of(nested)

    assert (one["objects"], one["instances"]) == (2, 3)
    assert (one["vertices"], one["triangles"]) == (24, 36)
    assert one["bounding_box_mm"] == [110.0, 130.0, 55.0]
    assert (one["min_mm"], one["max_mm"]) == ([-70, 0, 0], [40, 130, 55])
    assert (two["objects"], two["instances"]) == (3, 3)
    assert (two["min_mm"], two["max_mm"]) == ([0, 0, 0], [110, 130, 55])


def test_3mf_transforms_apply_inside_out_in_the_file_unit() -> None:
    """The component turns 90 degrees about Z (x to y), the item then doubles X."""
    found = ef.mesh_of(
        _model(
            _box(1, 4, 3, 2) + '<object id="2"><components><component objectid="1" '
            'transform="0 1 0 -1 0 0 0 0 1 0 0 0"/></components></object>',
            '<item objectid="2" transform="2 0 0 0 1 0 0 0 1 10 0 0"/>',
            'unit="centimeter"',
        )
    )
    assert (found["min_mm"], found["max_mm"]) == ([40, 0, 0], [100, 40, 20])


def test_3mf_leaves_out_what_is_not_built() -> None:
    spare = P.replace('x="40"', 'x="4000"').replace('id="1"', 'id="9"')
    found = ef.mesh_of(_model(spare + Q, '<item objectid="2"/>'))
    assert found["bounding_box_mm"] == [10.0, 10.0, 50.0]
    assert (found["objects"], found["instances"], found["triangles"]) == (2, 1, 12)


ITEM = '<item objectid="1"/>'
LOOP = (
    '<object id="1"><components><component objectid="2"/></components></object>'
    '<object id="2"><components><component objectid="1"/></components></object>'
)


def _placed(transform: str) -> bytes:
    return _model(P, f'<item objectid="1" transform="{transform}"/>')


@pytest.mark.parametrize(
    ("model", "why"),
    [
        (_model(P, ITEM, 'unit="furlong"'), "unit 'furlong'"),
        (_model(P.replace('x="0.0"', 'x="nan"', 1), ITEM), "coordinate x='nan'"),
        (_model(P.replace('x="0.0"', 'x="inf"', 1), ITEM), "coordinate x='inf'"),
        (_model(P.replace('x="0.0"', 'x="1_0"', 1), ITEM), "coordinate x='1_0'"),
        (_model(P.replace('x="0.0"', 'x="a"', 1), ITEM), "coordinate x='a'"),
        (_model(P.replace('x="0.0" ', "", 1), ITEM), "coordinate x=None"),
        (_model(P.replace('v1="0"', 'v1="8"', 1), ITEM), "triangle v1='8'"),
        (_model(P.replace('v1="0"', 'v1="-1"', 1), ITEM), "triangle v1='-1'"),
        (_model(P.replace('v1="0" ', "", 1), ITEM), "triangle v1=None"),
        (_model(P.replace('v1="0"', 'v1="1"', 1), ITEM), "same vertex twice"),
        (_model('<object id="1"><mesh/></object>', ITEM), "no mesh vertices"),
        (_model(P.replace("triangle ", "other "), ITEM), "no mesh triangles"),
        (_model(P, ""), "builds nothing"),
        (_model(P, '<item objectid="7"/>'), "object '7', which is not there"),
        (_model(P + P, ITEM), "object id '1' twice"),
        (_model(P.replace('id="1" ', ""), ITEM), "without an id"),
        (_model('<object id="1"/>', ITEM), "neither a mesh nor components"),
        (_model(LOOP, ITEM), "refers to itself"),
        (_placed("1 0 0"), "transform '1 0 0'"),
        (_placed("1 0 0 0 1 0 0 0 1 0 nan 0"), "1 0 nan 0'"),
        (_placed("1 0 0 0 1 0 0 0 0 0 0 0"), "flattens"),
        (_placed("1e308 0 0 0 1 0 0 0 1 0 0 0"), "too large"),
        (
            _model(P, f'<item objectid="1" xmlns:p="{PRODUCTION}" p:path="/3D/b"/>'),
            "another model part",
        ),
        (
            _model(P, ITEM, 'xmlns:b="http://example.com/b" requiredextensions="b"'),
            "needs the extension 'http://example.com/b'",
        ),
        (_model(P, ITEM, 'requiredextensions="zz"'), "needs the extension 'zz'"),
        (
            _model(P.replace("</mesh>", '<x:lattice xmlns:x="u"/></mesh>'), ITEM),
            "more than vertices and triangles",
        ),
        (b'<model unit="millimeter"/>', "is not a 3MF model"),
    ],
)
def test_3mf_refuses_what_it_cannot_measure(model: bytes, why: str) -> None:
    with pytest.raises(RuntimeError, match="3MF") as caught:
        ef.mesh_of(model)
    assert why in str(caught.value)


def test_3mf_limits_repeats(monkeypatch: pytest.MonkeyPatch) -> None:
    """A few lines can nest to billions of copies."""
    monkeypatch.setattr(ef, "MAX_INSTANCES", 2)
    assert ef.mesh_of(_model(P, ITEM * 2))["instances"] == 2
    with pytest.raises(RuntimeError, match="more than 2 instances"):
        ef.mesh_of(_model(P, ITEM * 3))
    monkeypatch.setattr(ef, "MAX_DEPTH", 1)
    nested = (
        '<object id="5"><components><component objectid="1"/></components></object>'
    )
    with pytest.raises(RuntimeError, match="more than 1 levels deep"):
        ef.mesh_of(_model(P + nested, '<item objectid="5"/>'))


def test_3mf_accepts_materials_and_a_plain_production_file() -> None:
    head = (
        'xmlns:m="http://schemas.microsoft.com/3dmanufacturing/material/2015/02" '
        f'xmlns:p="{PRODUCTION}" requiredextensions="m p"'
    )
    assert ef.mesh_of(_model(P, ITEM, head))["unit"] == "millimeter"


def _package(path: Path, parts: dict[str, bytes], *targets: str) -> str:
    with zipfile.ZipFile(path, "w") as package:
        for name, data in parts.items():
            package.writestr(name, data)
        if targets:
            rels = "".join(
                f'<Relationship Id="r{i}" Type="{REL}" Target="{t}"/>'
                for i, t in enumerate(targets)
            )
            package.writestr(
                "_rels/.rels",
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/'
                f'2006/relationships">{rels}</Relationships>',
            )
    return str(path)


def test_3mf_reads_the_model_the_package_names(tmp_path: Path) -> None:
    both = {"3D/a.model": _model(P, ITEM), "3D/b.model": _model(_box(1, 1, 2, 3), ITEM)}

    named = ef.read_3mf(_package(tmp_path / "n.3mf", both, "/3D/b.model"))
    assert named["bounding_box_mm"] == [1.0, 2.0, 3.0]
    for name, targets, why in (
        ("none", (), "holds 2 models"),
        ("two", ("/3D/a.model", "/3D/b.model"), "holds 2 models"),
        ("gone", ("/3D/c.model",), "holds no 3D model"),
    ):
        with pytest.raises(RuntimeError, match=why):
            ef.read_3mf(_package(tmp_path / f"{name}.3mf", both, *targets))
    broken = _package(
        tmp_path / "rels.3mf", {"3D/a.model": _model(P, ITEM), "_rels/.rels": b"<"}
    )
    with pytest.raises(RuntimeError, match="is not a 3MF package"):
        ef.read_3mf(broken)
