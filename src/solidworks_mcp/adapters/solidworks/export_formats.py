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

import io
import math
import os
import zipfile
import zlib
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
_3MF = "http://schemas.microsoft.com/3dmanufacturing/"
_CORE = f"{{{_3MF}core/2015/02}}"
_MODEL_RELATION = f"{_3MF}2013/01/3dmodel"
#: Extensions a model may require: colours, and parts kept in other files (an
#: object that is in another file is refused where it is placed).
_KNOWN_EXTENSIONS = {f"{_3MF}material/2015/02", f"{_3MF}production/2015/06"}
#: Most mesh copies read: a few lines of nested components can ask for billions.
MAX_INSTANCES = 100_000
MAX_DEPTH = 100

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


def _number(text: str | None, what: str) -> float:
    """``text`` as a finite number.

    Raises:
        RuntimeError: It is missing, not a number, or not finite.
    """
    try:
        value = float(text if text and "_" not in text else "nan")
    except ValueError:
        value = math.nan
    if not math.isfinite(value):
        raise RuntimeError(f"The 3MF file has a {what}={text!r}, not a finite number.")
    return value


def _transform(element: Any) -> tuple[float, ...] | None:
    """An item's or component's 4 x 3 matrix (row vectors), ``None`` for none.

    Raises:
        RuntimeError: It is not 12 finite numbers, flattens the mesh, or the
            geometry is in another part of the package.
    """
    if any(key.endswith("}path") for key in element.keys()):
        raise RuntimeError(
            "The 3MF file takes an object from another model part, which is not read."
        )
    text = element.get("transform")
    if text is None:
        return None
    words = text.split()
    what = f"transform {text!r}, value"
    if len(words) != 12:
        raise RuntimeError(f"The 3MF file has a transform {text!r}, not 12 numbers.")
    a, b, c, d, e, f, g, h, i, *move = (_number(word, what) for word in words)
    if not a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g):
        raise RuntimeError(f"The 3MF transform {text!r} flattens what it places.")
    return (a, b, c, d, e, f, g, h, i, *move)


_Points = list[tuple[float, float, float]]


def _moved(points: _Points, m: tuple[float, ...] | None) -> _Points:
    if m is None:
        return points
    return [
        (
            x * m[0] + y * m[3] + z * m[6] + m[9],
            x * m[1] + y * m[4] + z * m[7] + m[10],
            x * m[2] + y * m[5] + z * m[8] + m[11],
        )
        for x, y, z in points
    ]


def _mesh(mesh: Any) -> tuple[int, int, _Points]:
    """A mesh's vertex count, triangle count and the points its triangles use.

    Raises:
        RuntimeError: A bad coordinate or triangle, no triangles, or geometry
            other than vertices and triangles (a beam lattice).
    """
    if {child.tag for child in mesh} - {f"{_CORE}vertices", f"{_CORE}triangles"}:
        raise RuntimeError("A 3MF mesh holds more than vertices and triangles.")
    points = [
        (
            _number(v.get("x"), "coordinate x"),
            _number(v.get("y"), "coordinate y"),
            _number(v.get("z"), "coordinate z"),
        )
        for v in mesh.iterfind(f"{_CORE}vertices/{_CORE}vertex")
    ]
    if not points:
        raise RuntimeError("A 3MF mesh holds no mesh vertices.")
    used: set[int] = set()
    count = 0
    for triangle in mesh.iterfind(f"{_CORE}triangles/{_CORE}triangle"):
        corners = []
        for name in ("v1", "v2", "v3"):
            text = triangle.get(name)
            if not text or not text.isdecimal() or int(text) >= len(points):
                raise RuntimeError(
                    f"The 3MF file has a triangle {name}={text!r}; its mesh has "
                    f"{len(points)} vertices, counted from 0."
                )
            corners.append(int(text))
        if len(set(corners)) != 3:
            raise RuntimeError("A 3MF triangle uses the same vertex twice.")
        used.update(corners)
        count += 1
    if not count:
        raise RuntimeError("A 3MF mesh holds no mesh triangles.")
    return len(points), count, [points[i] for i in sorted(used)]


class _Build:
    """Adds up what a model's build places, each copy at its own position."""

    def __init__(self, objects: dict[str, Any]) -> None:
        self.objects = objects
        self.meshes: dict[str, tuple[int, int, _Points]] = {}
        self.instances = self.vertices = self.triangles = 0
        self.low, self.high = [math.inf] * 3, [-math.inf] * 3

    def place(
        self, element: Any, outer: tuple[Any, ...], above: tuple[str, ...]
    ) -> None:
        """Place the object ``element`` names, moved by its transform, then ``outer``.

        Raises:
            RuntimeError: A missing object, one inside itself, or too many copies.
        """
        name = element.get("objectid")
        if name not in self.objects:
            raise RuntimeError(
                f"The 3MF file places object {name!r}, which is not there."
            )
        if name in above:
            raise RuntimeError(f"3MF object {name!r} refers to itself.")
        if len(above) >= MAX_DEPTH:
            raise RuntimeError(f"The 3MF file nests more than {MAX_DEPTH} levels deep.")
        moves = (_transform(element), *outer)
        target = self.objects[name]
        mesh = target.find(f"{_CORE}mesh")
        parts = target.findall(f"{_CORE}components/{_CORE}component")
        if (mesh is None) == (not parts):
            raise RuntimeError(
                f"3MF object {name!r} has neither a mesh nor components, or both."
            )
        for part in parts:
            self.place(part, moves, (*above, name))
        if mesh is None:
            return
        self.instances += 1
        if self.instances > MAX_INSTANCES:
            raise RuntimeError(
                f"The 3MF file places more than {MAX_INSTANCES} instances."
            )
        if name not in self.meshes:
            self.meshes[name] = _mesh(mesh)
        vertices, triangles, points = self.meshes[name]
        for move in moves:
            points = _moved(points, move)
        self.vertices += vertices
        self.triangles += triangles
        for i in range(3):
            self.low[i] = min(self.low[i], *(p[i] for p in points))
            self.high[i] = max(self.high[i], *(p[i] for p in points))


def _check_extensions(root: Any, spaces: dict[str, str]) -> None:
    """Refuse a model that needs an extension which can change the geometry.

    Raises:
        RuntimeError: Such an extension is required.
    """
    for prefix in root.get("requiredextensions", "").split():
        space = spaces.get(prefix, prefix)
        if space not in _KNOWN_EXTENSIONS:
            raise RuntimeError(
                f"The 3MF file needs the extension {space!r}, which is not read."
            )


def mesh_of(model_xml: bytes) -> dict[str, Any]:
    """What a 3MF model builds: unit, counts and box (mm).

    ``objects`` counts the definitions in the file, ``instances`` the meshes
    placed by the build, component by component. ``vertices``, ``triangles``,
    ``bounding_box_mm``, ``min_mm`` and ``max_mm`` are for the whole build, each
    copy counted and moved to its place.

    Raises:
        RuntimeError: For a model that is not plain XML, builds no mesh, or
            holds something that would make those numbers wrong.
    """
    spaces: dict[str, str] = {}
    try:
        reading = ET.iterparse(io.BytesIO(model_xml), events=("start-ns", "end"))
        for event, found in reading:
            if event == "start-ns":
                spaces[found[0]] = found[1]
        root = reading.root
    except (ET.ParseError, DefusedXmlException) as exc:
        raise RuntimeError("The 3MF file's model does not read as XML.") from exc
    if root.tag != f"{_CORE}model":
        raise RuntimeError("The model in the file is not a 3MF model.")
    unit = root.get("unit", "millimeter")
    if unit not in UNITS_MM:
        raise RuntimeError(
            f"The 3MF file has the unit {unit!r}; known: {', '.join(UNITS_MM)}."
        )
    _check_extensions(root, spaces)
    objects: dict[str, Any] = {}
    for element in root.iterfind(f"{_CORE}resources/{_CORE}object"):
        name = element.get("id")
        if not name:
            raise RuntimeError("The 3MF file has an object without an id.")
        if name in objects:
            raise RuntimeError(f"The 3MF file has the object id {name!r} twice.")
        objects[name] = element
    build = _Build(objects)
    for item in root.iterfind(f"{_CORE}build/{_CORE}item"):
        build.place(item, (), ())
    if not build.instances:
        raise RuntimeError("The 3MF file holds no mesh vertices: it builds nothing.")
    scale = UNITS_MM[unit]
    low, high = ([v * scale for v in side] for side in (build.low, build.high))
    size = [b - a for a, b in zip(low, high, strict=True)]
    if not all(map(math.isfinite, (*low, *high, *size))):
        raise RuntimeError("The 3MF file's coordinates are too large to measure.")
    return {
        "unit": unit,
        "objects": len(objects),
        "instances": build.instances,
        "vertices": build.vertices,
        "triangles": build.triangles,
        "bounding_box_mm": [round(v, 4) + 0.0 for v in size],
        "min_mm": [round(v, 4) + 0.0 for v in low],
        "max_mm": [round(v, 4) + 0.0 for v in high],
    }


def _model_part(package: zipfile.ZipFile, path: str) -> str:
    """The package's main model: the one it names, else its only one.

    Raises:
        RuntimeError: There is none, or nothing says which one it is.
    """
    names = package.namelist()
    models = [n for n in names if n.casefold().endswith(".model")]
    if "_rels/.rels" in names:
        named = [
            relation.get("Target", "").lstrip("/")
            for relation in ET.fromstring(package.read("_rels/.rels"))
            if relation.get("Type") == _MODEL_RELATION
        ]
        if len(named) == 1:
            models = [n for n in models if n == named[0]]
    if not models:
        raise RuntimeError(f"{os.path.basename(path)!r} holds no 3D model.")
    if len(models) > 1:
        raise RuntimeError(
            f"{os.path.basename(path)!r} holds {len(models)} models and does not "
            "say which 3MF model is the one to build."
        )
    return models[0]


def read_3mf(path: str) -> dict[str, Any]:
    """A 3MF file's size and what it builds (:func:`mesh_of`).

    Raises:
        RuntimeError: For a missing file, one that is not a 3MF package, or
            one whose build cannot be measured.
    """
    size = written(path)
    try:
        with zipfile.ZipFile(path) as package:
            model = package.read(_model_part(package, path))
    except (zipfile.BadZipFile, zlib.error, ET.ParseError, DefusedXmlException) as exc:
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
