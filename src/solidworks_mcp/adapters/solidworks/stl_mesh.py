"""Stream STL facets and measure closed, consistently wound meshes."""

import math
import struct
from collections.abc import Iterator
from pathlib import Path
from typing import Any, BinaryIO

MM_PER_UNIT = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4}
_FACET = struct.Struct("<12fH")


def _ascii(stream: BinaryIO) -> Iterator[tuple[float, ...]]:
    lines = (line.split() for line in stream if line.strip())
    inside = False
    for row in lines:
        if not inside and row[0] == b"solid":
            inside = True
            continue
        if inside and row[0] == b"endsolid":
            inside = False
            continue
        if not inside or row[:2] != [b"facet", b"normal"] or len(row) != 5:
            raise ValueError("expected facet normal")
        if next(lines, []) != [b"outer", b"loop"]:
            raise ValueError("expected outer loop")
        coords = list(map(float, row[2:]))
        for _ in range(3):
            vertex = next(lines, [])
            if len(vertex) != 4 or vertex[0] != b"vertex":
                raise ValueError("expected three vertex coordinates")
            coords.extend(map(float, vertex[1:]))
        if next(lines, []) != [b"endloop"] or next(lines, []) != [b"endfacet"]:
            raise ValueError("incomplete facet")
        yield tuple(coords)
    if inside:
        raise ValueError("missing endsolid")


def _facets(stream: BinaryIO, size: int) -> Iterator[tuple[float, ...]]:
    # Binary headers can also start with "solid".
    header = stream.read(84)
    if len(header) == 84:
        count = int.from_bytes(header[80:], "little")
        if size == 84 + count * _FACET.size:
            for _ in range(count):
                yield _FACET.unpack(stream.read(_FACET.size))[:-1]
            return
    stream.seek(0)
    yield from _ascii(stream)


def measure(path: Path, units: str, model_volume: float | None) -> dict[str, Any]:
    """Sum signed tetrahedra relative to a nearby origin to reduce cancellation.

    ``min_mm`` and ``max_mm`` are the coordinates in the file: SolidWorks moves
    a mesh into positive space unless its own STL option says not to.
    """
    count = 0
    low, high = [math.inf] * 3, [-math.inf] * 3

    def terms(stream: BinaryIO) -> Iterator[float]:
        nonlocal count
        for facet in _facets(stream, path.stat().st_size):
            if not all(map(math.isfinite, facet)):
                raise ValueError("non-finite coordinates")
            if not count:
                x, y, z = facet[3:6]
            count += 1
            for i in range(3):
                low[i] = min(low[i], *facet[3 + i :: 3])
                high[i] = max(high[i], *facet[3 + i :: 3])
            ax, ay, az, bx, by, bz, cx, cy, cz = (
                v - origin for v, origin in zip(facet[3:], (x, y, z) * 3, strict=True)
            )
            yield (
                ax * (by * cz - bz * cy)
                + ay * (bz * cx - bx * cz)
                + az * (bx * cy - by * cx)
            )

    try:
        with path.open("rb") as stream:
            volume = abs(math.fsum(terms(stream))) * MM_PER_UNIT[units] ** 3 / 6
        if not count or not math.isfinite(volume):
            raise ValueError("empty mesh or invalid volume")
    except (OSError, ValueError, OverflowError, struct.error) as exc:
        raise ValueError(f"STL readback failed for {path}: {exc}") from exc
    scale = MM_PER_UNIT[units]
    result: dict[str, Any] = {
        "triangles": count,
        "stl_volume_mm3": volume,
        "bounding_box_mm": [
            round((b - a) * scale, 4) for a, b in zip(low, high, strict=True)
        ],
        "min_mm": [round(v * scale, 4) + 0.0 for v in low],
        "max_mm": [round(v * scale, 4) + 0.0 for v in high],
    }
    if model_volume and model_volume > 0 and math.isfinite(model_volume):
        result.update(
            model_volume_mm3=model_volume,
            volume_error_pct=100 * abs(volume - model_volume) / model_volume,
        )
    return result


def write_box(path: Path, units: str, binary: bool) -> None:
    """Write the mock's closed 60 by 40 by 10 mm box with outward normals."""
    path.parent.mkdir(parents=True, exist_ok=True)
    x, y, z = (v / MM_PER_UNIT[units] for v in (60, 40, 10))
    vertices = [
        (0, 0, 0),
        (x, 0, 0),
        (x, y, 0),
        (0, y, 0),
        (0, 0, z),
        (x, 0, z),
        (x, y, z),
        (0, y, z),
    ]
    faces = [
        ((0, 0, -1), 0, 3, 2, 1),
        ((0, 0, 1), 4, 5, 6, 7),
        ((0, -1, 0), 0, 1, 5, 4),
        ((0, 1, 0), 3, 7, 6, 2),
        ((-1, 0, 0), 0, 4, 7, 3),
        ((1, 0, 0), 1, 2, 6, 5),
    ]
    with path.open("wb") as out:
        out.write(struct.pack("<80sI", b"mock", 12) if binary else b"solid mock\n")
        for normal, a, b, c, d in faces:
            for indices in ((a, b, c), (a, c, d)):
                points = [vertices[i] for i in indices]
                if binary:
                    out.write(
                        _FACET.pack(*normal, *points[0], *points[1], *points[2], 0)
                    )
                else:
                    out.write(b"facet normal %d %d %d\nouter loop\n" % normal)
                    for point in points:
                        out.write(b"vertex %.17g %.17g %.17g\n" % point)
                    out.write(b"endloop\nendfacet\n")
        if not binary:
            out.write(b"endsolid mock\n")


def read_stl(path: str) -> dict[str, Any]:
    """An STL file's triangle count and volume, coordinates read as mm.

    STL carries no units or bodies: the body counts are ``None``.
    """
    measured = measure(Path(path), "mm", None)
    return {
        "triangle_count": int(measured["triangles"]),
        "volume_mm3": measured["stl_volume_mm3"],
        "solid_bodies": None,
        "surface_bodies": None,
    }
