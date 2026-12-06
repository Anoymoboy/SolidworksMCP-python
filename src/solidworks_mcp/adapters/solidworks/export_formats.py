"""Reading back Parasolid and 3MF exports (add-export-formats).

Measured on SOLIDWORKS 2025 (``spikes/export/probe_export_formats.py``;
``com-api-pitfalls.md`` #70): ``SaveAs3`` writes ``.x_t``, ``.x_b`` and
``.3mf`` but returns 0 even when it wrote the file, so an export is judged
by the file. A text Parasolid file opens with the ``**PARASOLID`` banner; a
3MF file is a zip whose ``3D/3dmodel.model`` holds the mesh and its unit.
No COM here: these read files.
"""

from __future__ import annotations

import os
import xml.etree.ElementTree as ET
import zipfile
from typing import Any

#: Extensions by tool format.
EXTENSIONS = {"parasolid": (".x_t", ".x_b"), "3mf": (".3mf",)}
#: 3MF units in mm.
UNITS_MM = {
    "micron": 0.001,
    "millimeter": 1.0,
    "centimeter": 10.0,
    "inch": 25.4,
    "foot": 304.8,
    "meter": 1000.0,
}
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
        RuntimeError: For a model with no mesh vertices.
    """
    root = ET.fromstring(model_xml)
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
