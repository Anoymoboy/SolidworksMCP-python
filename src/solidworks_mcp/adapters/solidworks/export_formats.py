"""Reading back Parasolid and 3MF exports (add-export-formats).

Measured on SOLIDWORKS 2025 (``spikes/export/probe_export_formats.py``;
``com-api-pitfalls.md`` #70): ``SaveAs3`` writes ``.x_t``, ``.x_b`` and
``.3mf`` but returns 0 even when it wrote the file, so an export is judged
by the file. A text Parasolid file opens with the ``**PARASOLID`` banner; a
3MF file is a zip whose ``3D/3dmodel.model`` holds the mesh and its unit.
No COM here: these read files.

Measured 2026-12-06 (``spikes/export/probe_more_formats.py``; pitfall #94):
``.sat`` (ACIS text: a version line, then the writer), ``.amf`` (XML with a
``unit`` and a vertex mesh: a 20 x 10 x 30 mm box read exactly), ``.ifc``
(``ISO-10303-21`` with ``FILE_SCHEMA(('IFC2X3'))``) and ``.vda`` (VDA-FS
2.0, a ``HEADER`` line first) are written silently. ``.obj`` and a part's
``.dxf`` are not written (``SaveAs3`` 256); ``.wrl`` (VRML) and ``.eprt``
(eDrawings) open modal dialogs that stall SOLIDWORKS, so they are not
offered.
"""

from __future__ import annotations

import os
import zipfile
from typing import Any

import defusedxml.ElementTree as ET
from defusedxml import DefusedXmlException

#: Extensions by tool format.
EXTENSIONS = {
    "parasolid": (".x_t", ".x_b"),
    "3mf": (".3mf",),
    "sat": (".sat",),
    "amf": (".amf",),
    "ifc": (".ifc",),
    "vda": (".vda",),
}
#: 3MF units in mm.
UNITS_MM = {
    "micron": 0.001,
    "millimeter": 1.0,
    "centimeter": 10.0,
    "inch": 25.4,
    "foot": 304.8,
    "meter": 1000.0,
}
#: A line end, for the mock files.
NL = bytes([10])
_CORE = "{http://schemas.microsoft.com/3dmanufacturing/core/2015/02}"

# ---- pure helpers ------------------------------------------------------------------


def checked_path(file_path: Any, kind: str) -> str:
    """The output path, with an extension that fits ``kind``.

    Raises:
        ValueError: For a blank path or another extension.
    """
    wanted = EXTENSIONS[kind]
    if not isinstance(file_path, str) or not file_path.strip():
        raise ValueError(f"file_path must be a path ending in {' or '.join(wanted)}.")
    path = file_path.strip()
    if os.path.splitext(path)[1].casefold() not in wanted:
        raise ValueError(
            f"file_path must end in {' or '.join(wanted)} for this export "
            f"(got {os.path.basename(path)!r})."
        )
    return path


def written(path: str) -> int:
    """The size of an exported file.

    Raises:
        RuntimeError: When no file (or an empty one) was written.
    """
    size = os.path.getsize(path) if os.path.isfile(path) else 0
    if not size:
        raise RuntimeError(f"SOLIDWORKS did not write {os.path.basename(path)!r}.")
    return size


def read_parasolid(path: str) -> dict[str, Any]:
    """A Parasolid file's size and encoding; a text file's banner checked.

    Raises:
        RuntimeError: For a missing file, or a text file without the banner.
    """
    size = written(path)
    text = os.path.splitext(path)[1].casefold() == ".x_t"
    if text:
        with open(path, "rb") as handle:
            head = handle.read(400)
        if b"PARASOLID" not in head:
            raise RuntimeError(
                f"{os.path.basename(path)!r} does not read as a Parasolid text file."
            )
    return {
        "file_path": path,
        "format": "Parasolid",
        "encoding": "text" if text else "binary",
        "file_size_bytes": size,
    }


def mesh_of(model_xml: bytes) -> dict[str, Any]:
    """A 3MF model's unit, objects, vertex and triangle counts and box (mm).

    Raises:
        RuntimeError: For a model that is not plain XML, or has no mesh vertices.
    """
    try:
        root = ET.fromstring(model_xml)
    except (ET.ParseError, DefusedXmlException) as exc:
        raise RuntimeError("The 3MF file's model does not read as XML.") from exc
    unit = root.get("unit", "millimeter")
    scale = UNITS_MM.get(unit, 1.0)
    objects = root.findall(f".//{_CORE}object")
    points = [
        [float(v.get(axis, "0")) * scale for axis in ("x", "y", "z")]
        for v in root.iter(f"{_CORE}vertex")
    ]
    if not points:
        raise RuntimeError("The 3MF file holds no mesh vertices.")
    box = [
        round(max(p[i] for p in points) - min(p[i] for p in points), 4) + 0.0
        for i in range(3)
    ]
    return {
        "unit": unit,
        "objects": len(objects),
        "vertices": len(points),
        "triangles": sum(1 for _ in root.iter(f"{_CORE}triangle")),
        "bounding_box_mm": box,
    }


def read_3mf(path: str) -> dict[str, Any]:
    """A 3MF file's size and mesh.

    Raises:
        RuntimeError: For a missing file, one that is not a 3MF package, or
            one without a mesh.
    """
    size = written(path)
    try:
        with zipfile.ZipFile(path) as package:
            name = next(
                (n for n in package.namelist() if n.casefold().endswith(".model")),
                None,
            )
            if name is None:
                raise RuntimeError(f"{os.path.basename(path)!r} holds no 3D model.")
            model = package.read(name)
    except zipfile.BadZipFile as exc:
        raise RuntimeError(f"{os.path.basename(path)!r} is not a 3MF package.") from exc
    return {
        "file_path": path,
        "format": "3MF",
        "file_size_bytes": size,
        **mesh_of(model),
    }


def box_3mf(width: float, depth: float, height: float) -> bytes:
    """A minimal 3MF model of a box (for the mock)."""
    corners = [
        (x, y, z) for z in (0.0, height) for y in (0.0, depth) for x in (0.0, width)
    ]
    faces = [
        (0, 2, 1), (1, 2, 3), (4, 5, 6), (5, 7, 6), (0, 1, 4), (1, 5, 4),
        (2, 6, 3), (3, 6, 7), (0, 4, 2), (2, 4, 6), (1, 3, 5), (3, 7, 5),
    ]  # fmt: skip
    vertices = "".join(f'<vertex x="{x}" y="{y}" z="{z}"/>' for x, y, z in corners)
    triangles = "".join(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in faces)
    return (
        '<?xml version="1.0"?><model xmlns="http://schemas.microsoft.com/'
        '3dmanufacturing/core/2015/02" unit="millimeter"><resources>'
        f'<object id="1" type="model"><mesh><vertices>{vertices}</vertices>'
        f"<triangles>{triangles}</triangles></mesh></object></resources>"
        '<build><item objectid="1"/></build></model>'
    ).encode()


def _head(path: str, size: int = 2000) -> bytes:
    with open(path, "rb") as handle:
        return handle.read(size)


def read_sat(path: str) -> dict[str, Any]:
    """An ACIS (SAT) file's size, ACIS version and writer.

    Raises:
        RuntimeError: For a missing file, or one that is not ACIS text.
    """
    size = written(path)
    lines = _head(path).decode("latin-1").splitlines()
    first = lines[0].split() if lines else []
    if len(lines) < 2 or not first or not first[0].isdigit():
        raise RuntimeError(f"{os.path.basename(path)!r} does not read as ACIS text.")
    writer = lines[1]
    version = None
    if "ACIS" in writer:
        tail = writer.split("ACIS", 1)[1].split()
        version = tail[0] if tail else None
    return {
        "file_path": path,
        "format": "ACIS (SAT)",
        "acis_version": version,
        "file_size_bytes": size,
    }


def read_amf(path: str) -> dict[str, Any]:
    """An AMF file's size, unit, objects, vertices, triangles and box (mm).

    Raises:
        RuntimeError: For a missing file, one that is not AMF, or one without
            a mesh.
    """
    size = written(path)
    try:
        root = ET.parse(path).getroot()
    except (ET.ParseError, DefusedXmlException) as exc:
        raise RuntimeError(f"{os.path.basename(path)!r} is not an AMF file.") from exc
    if root.tag != "amf":
        raise RuntimeError(f"{os.path.basename(path)!r} is not an AMF file.")
    unit = root.get("unit", "millimeter")
    scale = UNITS_MM.get(unit, 1.0)
    points = [
        [float(c.findtext(axis) or 0.0) * scale for axis in ("x", "y", "z")]
        for c in root.iter("coordinates")
    ]
    if not points:
        raise RuntimeError("The AMF file holds no mesh vertices.")
    box = [
        round(max(p[i] for p in points) - min(p[i] for p in points), 4) + 0.0
        for i in range(3)
    ]
    return {
        "file_path": path,
        "format": "AMF",
        "file_size_bytes": size,
        "unit": unit,
        "objects": len(root.findall("object")),
        "vertices": len(points),
        "triangles": sum(1 for _ in root.iter("triangle")),
        "bounding_box_mm": box,
    }


def read_ifc(path: str) -> dict[str, Any]:
    """An IFC file's size and schema.

    Raises:
        RuntimeError: For a missing file, or one that is not IFC.
    """
    size = written(path)
    text = _head(path, 4000).decode("latin-1")
    if not text.startswith("ISO-10303-21") or "FILE_SCHEMA" not in text:
        raise RuntimeError(f"{os.path.basename(path)!r} does not read as IFC.")
    schema = text.split("FILE_SCHEMA", 1)[1].split("'")
    return {
        "file_path": path,
        "format": "IFC",
        "schema": schema[1] if len(schema) > 1 else None,
        "file_size_bytes": size,
    }


def read_vda(path: str) -> dict[str, Any]:
    """A VDA-FS file's size and version.

    Raises:
        RuntimeError: For a missing file, or one that is not VDA-FS.
    """
    size = written(path)
    text = _head(path).decode("latin-1")
    lines = text.splitlines()
    if not lines or "HEADER" not in lines[0]:
        raise RuntimeError(f"{os.path.basename(path)!r} does not read as VDA-FS.")
    version = None
    for line in lines:
        if "VDAFS VERSION" in line:
            version = line.split(":", 1)[1].split()[0] if ":" in line else None
            break
    return {
        "file_path": path,
        "format": "VDA-FS",
        "vda_version": version,
        "file_size_bytes": size,
    }


def mock_file(kind: str) -> bytes:
    """A minimal file of ``kind`` for the mock (a 60 x 40 x 10 mm block)."""
    if kind == "amf":
        corners = "".join(
            f"<vertex><coordinates><x>{x}</x><y>{y}</y><z>{z}</z></coordinates></vertex>"
            for z in (0, 10)
            for y in (0, 40)
            for x in (0, 60)
        )
        return (
            '<?xml version="1.0"?><amf unit="millimeter"><object id="1"><mesh>'
            f"<vertices>{corners}</vertices><volume>"
            + "<triangle><v1>0</v1><v2>1</v2><v3>2</v3></triangle>" * 12
            + "</volume></mesh></object></amf>"
        ).encode()
    return {
        "parasolid": b"**ABC**" + NL + b"**PARASOLID mock block 60 x 40 x 10**" + NL,
        "sat": b"3300 0 1 0" + NL + b"15 Mock 14 ACIS 33.0.1 NT" + NL,
        "ifc": b"ISO-10303-21;" + NL + b"FILE_SCHEMA(('IFC2X3'));" + NL,
        "vda": b"MOCK = HEADER / 20" + NL + b"VDAFS VERSION     :  2.0" + NL,
    }[kind]


#: Readers by tool format.
READERS = {
    "parasolid": read_parasolid,
    "3mf": read_3mf,
    "sat": read_sat,
    "amf": read_amf,
    "ifc": read_ifc,
    "vda": read_vda,
}
