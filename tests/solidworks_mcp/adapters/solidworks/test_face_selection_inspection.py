"""Tests for list_faces' face inspection in face_selection (add-list-faces).

Fake COM objects follow what the live probe measured on SOLIDWORKS 2025
(com-api-pitfalls #37): ``EvaluateAtPoint`` returns the *surface* normal
first, and the outward normal is its negation when ``FaceInSurfaceSense()``
is true. The fake part is a 60 x 10 x 40 mm plate (top face at y = 10) with
two 8 mm holes along Y, a 12 mm boss underneath and a countersink cone.
"""

from __future__ import annotations

import base64
import math
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import face_selection as fs

# ---- fakes -----------------------------------------------------------------


class _Surface:
    def __init__(self, kind: str, params: list[float] | None = None) -> None:
        self.kind = kind
        self.params = params
        self.normal_at: Any = None  # callable(point) -> surface normal
        self.fail_eval = False

    def IsPlane(self) -> bool:  # noqa: N802
        return self.kind == "plane"

    def IsCylinder(self) -> bool:  # noqa: N802
        return self.kind == "cylinder"

    def IsCone(self) -> bool:  # noqa: N802
        return self.kind == "cone"

    def IsSphere(self) -> bool:  # noqa: N802
        return self.kind == "sphere"

    def IsTorus(self) -> bool:  # noqa: N802
        return self.kind == "torus"

    def __getattr__(self, name: str) -> Any:
        if name.endswith("Params") and name[:-6].lower() == self.kind:
            return self.params
        raise AttributeError(name)

    def EvaluateAtPoint(self, x: float, y: float, z: float) -> list[float]:  # noqa: N802
        if self.fail_eval or self.normal_at is None:
            raise RuntimeError("EvaluateAtPoint failed")
        return [*self.normal_at((x, y, z)), 0.0, 0.0, 1.0, 1.0, 0.0, 0.0, 0.0, 0.0]


class _Edge:
    def __init__(self) -> None:
        self.faces: list[Any] = []

    def GetTwoAdjacentFaces2(self) -> list[Any]:  # noqa: N802
        return self.faces


class _Face:
    def __init__(
        self,
        surface: _Surface | None,
        box_mm: list[float] | None,
        area_mm2: float | None,
        *,
        sense: bool = True,
        normal: list[float] | None = None,
        tess_mm: list[float] | None = None,
        loops: int = 1,
    ) -> None:
        self.surface = surface
        self.box = None if box_mm is None else [c / 1000 for c in box_mm]
        self.area = None if area_mm2 is None else area_mm2 / 1e6
        self.sense = sense
        self.Normal = normal if normal is not None else [0.0, 0.0, 0.0]
        self.tess = None if tess_mm is None else [c / 1000 for c in tess_mm]
        self.loops = loops
        self.edges: list[_Edge] = []
        self.calls: list[str] = []

    def GetSurface(self) -> _Surface | None:  # noqa: N802
        return self.surface

    def GetArea(self) -> float | None:  # noqa: N802
        return self.area

    def GetBox(self) -> list[float] | None:  # noqa: N802
        return self.box

    def GetLoopCount(self) -> int:  # noqa: N802
        return self.loops

    def GetEdgeCount(self) -> int:  # noqa: N802
        return len(self.edges)

    def GetEdges(self) -> list[_Edge]:  # noqa: N802
        return self.edges

    def FaceInSurfaceSense(self) -> bool:  # noqa: N802
        return self.sense

    def GetTessTriangles(self, no_conversion: bool) -> list[float] | None:  # noqa: N802
        self.calls.append("GetTessTriangles")
        return self.tess

    def GetClosestPointOn(self, x: float, y: float, z: float) -> list[float]:  # noqa: N802
        self.calls.append("GetClosestPointOn")
        if self.surface is not None and self.surface.kind == "cylinder":
            # project onto the cylinder (axis point, axis along Y, radius)
            p = self.surface.params or []
            cx, cz, r = p[0], p[2], p[6]
            dx, dz = x - cx, z - cz
            d = math.hypot(dx, dz) or 1.0
            return [cx + dx / d * r, y, cz + dz / d * r, 0.0, 0.0]
        return [x, y, z, 0.0, 0.0]


def _connect(a: _Face, b: _Face) -> None:
    edge = _Edge()
    edge.faces = [a, b]
    a.edges.append(edge)
    b.edges.append(edge)


def _plane(normal: list[float], box_mm: list[float], area: float, **kw: Any) -> _Face:
    surface = _Surface("plane")
    # surface normal = -outward when sense is True (live rule)
    sense = kw.pop("sense", True)
    surf_n = [-c for c in normal] if sense else list(normal)
    surface.normal_at = lambda _p: surf_n
    return _Face(surface, box_mm, area, sense=sense, normal=normal, **kw)


def _cylinder(
    centre_mm: tuple[float, float],
    radius_mm: float,
    *,
    internal: bool,
    y_mm=(0.0, 10.0),
) -> _Face:
    cx, cz = centre_mm[0] / 1000, centre_mm[1] / 1000
    params = [cx, y_mm[1] / 1000, cz, 0.0, -1.0, 0.0, radius_mm / 1000]
    surface = _Surface("cylinder", params)
    sense = internal  # live: holes had sense True, the boss False

    def surf_normal(p: tuple[float, float, float]) -> list[float]:
        radial = [p[0] - cx, 0.0, p[2] - cz]
        n = math.hypot(radial[0], radial[2]) or 1.0
        return [radial[0] / n, 0.0, radial[2] / n]

    surface.normal_at = surf_normal
    r = radius_mm
    box = [
        centre_mm[0] - r,
        y_mm[0],
        centre_mm[1] - r,
        centre_mm[0] + r,
        y_mm[1],
        centre_mm[1] + r,
    ]
    # one tall triangle on the far +X side of the cylinder
    tess = [
        centre_mm[0] + r, y_mm[0], centre_mm[1] - 1.0,
        centre_mm[0] + r, y_mm[1], centre_mm[1] - 1.0,
        centre_mm[0] + r, y_mm[1], centre_mm[1] + 1.0,
    ]  # fmt: skip
    area = 2 * math.pi * r * (y_mm[1] - y_mm[0])
    return _Face(surface, box, area, sense=sense, tess_mm=tess, loops=2)


def _plate() -> list[_Face]:
    """Top (ring with two holes), bottom, four sides, two holes, boss, cone."""
    top_tess = [-25, 10, 15, -15, 10, 15, -20, 10, 19]  # away from the holes
    top = _plane(
        [0, 1, 0], [-30, 10, -20, 30, 10, 20], 2271.2, tess_mm=top_tess, loops=3
    )
    bottom = _plane([0, -1, 0], [-30, 0, -20, 30, 0, 20], 2186.4, sense=False,
                    tess_mm=[-25, 0, -15, -15, 0, -15, -20, 0, -19], loops=4)  # fmt: skip
    sides = [
        _plane([1, 0, 0], [30, 0, -20, 30, 10, 20], 400.0, tess_mm=[30, 0, 0, 30, 10, 0, 30, 0, 10]),
        _plane([-1, 0, 0], [-30, 0, -20, -30, 10, 20], 400.0, tess_mm=[-30, 0, 0, -30, 10, 0, -30, 0, 10]),
        _plane([0, 0, 1], [-30, 0, 20, 30, 10, 20], 600.0, tess_mm=[0, 0, 20, 10, 0, 20, 0, 10, 20]),
        _plane([0, 0, -1], [-30, 0, -20, 30, 10, -20], 600.0, tess_mm=[0, 0, -20, 10, 0, -20, 0, 10, -20]),
    ]  # fmt: skip
    hole_a = _cylinder((-20, 0), 4, internal=True)
    hole_b = _cylinder((20, 0), 4, internal=True)
    boss = _cylinder((0, 0), 6, internal=False, y_mm=(-10.0, 0.0))
    cone = _Face(
        _Surface("cone", [0.02, 0.009, 0.0, 0.0, -1.0, 0.0, 0.004, math.radians(45)]),
        [15, 9, -5, 25, 10, 5],
        39.99,
        tess_mm=[24, 9.5, 0, 24.5, 10, 0, 24, 9.5, 1],
        loops=2,
    )
    for hole in (hole_a, hole_b):
        _connect(hole, top)
        _connect(hole, bottom)
    _connect(boss, bottom)
    _connect(cone, top)
    for side in sides:
        _connect(side, top)
        _connect(side, bottom)
    return [top, bottom, *sides, hole_a, hole_b, boss, cone]


class _Body:
    def __init__(self, faces: list[_Face]) -> None:
        self.faces = faces

    def GetFaces(self) -> list[_Face]:  # noqa: N802
        return self.faces


class _Status:
    def __init__(self) -> None:
        self.value = -1


class _Ext:
    def __init__(self, faces: list[_Face]) -> None:
        self.faces = faces
        self.ids: dict[int, bytes] = {
            id(f): f"face-{i}".encode() for i, f in enumerate(faces)
        }
        self.resolve_to: Any = "auto"
        self.resolve_status = 0

    def GetPersistReference3(self, face: Any) -> bytes | None:  # noqa: N802
        return self.ids.get(id(face))

    def GetObjectByPersistReference3(self, raw: Any, status: _Status) -> Any:  # noqa: N802
        status.value = self.resolve_status
        if self.resolve_to != "auto":
            return self.resolve_to
        for f in self.faces:
            if self.ids.get(id(f)) == bytes(raw):
                return f
        status.value = 1
        return None


class _Model:
    def __init__(
        self,
        bodies: list[_Body],
        ext: _Ext | None,
        surfaces: list[_Body] | None = None,
    ) -> None:
        self.bodies = bodies
        self.surfaces = surfaces or []
        self.Extension = ext

    def GetBodies2(self, body_type: int, visible_only: bool) -> list[_Body]:  # noqa: N802
        return self.bodies if body_type == 0 else self.surfaces


class _Adapter:
    def __init__(self, model: Any) -> None:
        self.currentModel = model

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:
            return default


def _inspector(
    faces: list[_Face] | None = None, *, ext: bool = True
) -> tuple[fs.FaceInspector, list[_Face], _Ext | None]:
    faces = faces if faces is not None else _plate()
    extension = _Ext(faces) if ext else None
    model = _Model([_Body(faces)], extension)
    return fs.FaceInspector(_Adapter(model)), faces, extension


@pytest.fixture(autouse=True)
def _plain_variants(monkeypatch: pytest.MonkeyPatch) -> None:
    """Replace the pywin32 VARIANT builders with plain stand-ins."""
    monkeypatch.setattr(fs, "byref_int", _Status)
    monkeypatch.setattr(fs, "byte_array", bytes)


# ---- pure helpers ----------------------------------------------------------


def test_normalize_surface_types() -> None:
    assert fs.normalize_surface_types(None) is None
    assert fs.normalize_surface_types(" Cylinder ") == ["cylinder"]
    assert fs.normalize_surface_types(["PLANE", "cone"]) == ["plane", "cone"]


@pytest.mark.parametrize(
    ("surface_type", "min_area", "limit", "fragment"),
    [
        ([], None, 200, "at least one type"),
        (["blob"], None, 200, "Unknown surface_type 'blob'"),
        (None, -1.0, 200, "min_area_mm2 must be 0 or more"),
        (None, None, 0, "limit must be 1 or more"),
    ],
)
def test_validate_face_list_query_errors(
    surface_type: list[str] | None, min_area: float | None, limit: int, fragment: str
) -> None:
    problem = fs.validate_face_list_query(surface_type, min_area, limit)
    assert problem is not None and fragment in problem
    if surface_type == ["blob"]:
        assert all(t in problem for t in fs.SURFACE_TYPES)


def test_validate_face_list_query_ok() -> None:
    assert fs.validate_face_list_query(None, None, 1) is None
    assert fs.validate_face_list_query(["plane", "other"], 0.0, 200) is None


def test_outward_normal_follows_the_live_sense_rule() -> None:
    assert fs.outward_normal([0, -2, 0], True) == (0.0, 1.0, 0.0)
    assert fs.outward_normal([0, -1, 0], False) == (0.0, -1.0, 0.0)
    assert fs.outward_normal([0, 0, 0], True) is None


def test_cylinder_convexity() -> None:
    axis_point, axis = (0, 0, 0), (0, 1, 0)
    assert fs.cylinder_convexity((4, 3, 0), axis_point, axis, (-1, 0, 0)) == "internal"
    assert fs.cylinder_convexity((4, 3, 0), axis_point, axis, (1, 0, 0)) == "external"
    assert fs.cylinder_convexity((0, 3, 0), axis_point, axis, (1, 0, 0)) is None
    assert fs.cylinder_convexity((4, 3, 0), axis_point, (0, 0, 0), (1, 0, 0)) is None
    assert fs.cylinder_convexity((4, 3, 0), axis_point, axis, None) is None
    assert fs.cylinder_convexity((4, 3, 0), axis_point, axis, (0, 0, 1)) is None


def test_largest_triangle_centroid() -> None:
    small = [0, 0, 0, 1, 0, 0, 0, 1, 0]
    big = [10, 0, 0, 16, 0, 0, 10, 6, 0]
    assert fs.largest_triangle_centroid(small + big) == pytest.approx((12, 2, 0))
    assert fs.largest_triangle_centroid(None) is None
    assert (
        fs.largest_triangle_centroid([0, 0, 0, 1, 1, 1, 2, 2, 2]) is None
    )  # degenerate


def test_ring_face_point_is_on_material_not_the_hole_centre() -> None:
    inspector, faces, _ext = _inspector()
    top = inspector.list_faces()["faces"][0]
    assert top["point_source"] == "tessellation"
    box = top["box_mm"]
    centre = [(a + b) / 2 for a, b in zip(box["min"], box["max"], strict=True)]
    assert top["point_on_face_mm"] != pytest.approx(centre)
    assert top["point_on_face_mm"] == pytest.approx([-20.0, 10.0, 16.3333], abs=1e-3)


def test_canonical_axis() -> None:
    assert fs.canonical_axis((0, -2, 0)) == (0.0, 1.0, 0.0)
    assert fs.canonical_axis((1, 0, 0)) == (1.0, 0.0, 0.0)
    assert fs.canonical_axis((0, 0, 0)) is None


def _cyl(
    index: int, radius: float, convexity: str | None, axis: list[float] | None
) -> dict:
    return {
        "index": index,
        "surface": "cylinder",
        "radius_mm": radius,
        "convexity": convexity,
        "axis": axis,
    }


def test_group_faces_cylinders() -> None:
    faces = [
        _cyl(0, 4.0, "internal", [0, -1, 0]),
        _cyl(1, 4.0004, "internal", [0, 1, 0]),
        _cyl(2, 4.0, "external", [0, 1, 0]),
        _cyl(3, 6.0, "internal", [0, 1, 0]),
        _cyl(4, 4.0, "internal", None),
        {"index": 5, "surface": "other"},
    ]
    groups = fs.group_faces(faces)
    assert groups == [
        {
            "surface": "cylinder",
            "count": 2,
            "faces": [0, 1],
            "description": "2 internal cylinders, radius 4 mm, axis [0, 1, 0]",
        }
    ]


def test_group_faces_unclassified_cylinders() -> None:
    groups = fs.group_faces(
        [_cyl(0, 2.0, None, [0, 0, 1]), _cyl(1, 2.0, None, [0, 0, -1])]
    )
    assert groups[0]["description"].startswith("2 unclassified cylinders")


def test_group_faces_planes_cones_spheres_tori() -> None:
    faces = [
        {"index": 0, "surface": "plane", "normal": [1, 0, 0], "area_mm2": 400.0},
        {"index": 1, "surface": "plane", "normal": [1, 0, 0], "area_mm2": 400.2},
        {"index": 2, "surface": "plane", "normal": [-1, 0, 0], "area_mm2": 400.0},
        {"index": 3, "surface": "plane", "normal": None, "area_mm2": 400.0},
        {"index": 4, "surface": "plane", "normal": [1, 0, 0], "area_mm2": None},
        {"index": 5, "surface": "cone", "half_angle_deg": 45.0, "radius_mm": 4.0},
        {"index": 6, "surface": "cone", "half_angle_deg": 45.0, "radius_mm": 4.0},
        {"index": 7, "surface": "cone", "half_angle_deg": 30.0, "radius_mm": 4.0},
        {"index": 8, "surface": "sphere", "radius_mm": 5.0},
        {"index": 9, "surface": "sphere", "radius_mm": 5.0},
        {
            "index": 10,
            "surface": "torus",
            "major_radius_mm": 10.0,
            "minor_radius_mm": 2.0,
        },
        {
            "index": 11,
            "surface": "torus",
            "major_radius_mm": 10.0,
            "minor_radius_mm": 2.0,
        },
        {
            "index": 12,
            "surface": "torus",
            "major_radius_mm": 10.0,
            "minor_radius_mm": 3.0,
        },
    ]
    by_faces = {tuple(g["faces"]): g["description"] for g in fs.group_faces(faces)}
    assert by_faces == {
        (0, 1): "2 planes facing [1, 0, 0], area 400 mm2",
        (5, 6): "2 cones, half-angle 45 deg, radius 4 mm",
        (8, 9): "2 spheres, radius 5 mm",
        (10, 11): "2 tori, radii 10 / 2 mm",
    }


def test_face_id_round_trip_and_errors() -> None:
    raw = bytes(range(40))
    face_id = fs.encode_face_id(memoryview(raw))
    assert face_id.startswith(fs.FACE_ID_PREFIX) and "=" not in face_id
    assert fs.decode_face_id(face_id) == raw
    with pytest.raises(ValueError, match="empty"):
        fs.encode_face_id(b"")
    for bad in (None, "mock:1", "pr1:", "pr1:a"):
        with pytest.raises(ValueError, match="face_id"):
            fs.decode_face_id(bad)


def test_surface_parameters_per_type() -> None:
    cyl = fs.surface_parameters("cylinder", [0.02, 0.01, 0, 0, -1, 0, 0.004])
    assert cyl == {
        "axis_point_mm": [20.0, 10.0, 0.0],
        "axis": [0.0, -1.0, 0.0],
        "radius_mm": 4.0,
    }
    cone = fs.surface_parameters(
        "cone", [0.02, 0.009, 0, 0, -1, 0, 0.004, math.radians(45)]
    )
    assert cone["half_angle_deg"] == pytest.approx(45.0) and cone["radius_mm"] == 4.0
    assert fs.surface_parameters("sphere", [0, 0, 0.01, 0.005]) == {
        "center_mm": [0.0, 0.0, 10.0],
        "radius_mm": 5.0,
    }
    torus = fs.surface_parameters("torus", [0, 0, 0, 0, 0, 1, 0.01, 0.002])
    assert torus["major_radius_mm"] == 10.0 and torus["minor_radius_mm"] == 2.0
    for kind in ("cylinder", "cone", "sphere", "torus"):
        short = fs.surface_parameters(kind, [0.0])
        assert short and all(v is None for v in short.values())
        assert fs.surface_parameters(kind, None) == short
    assert fs.surface_parameters("plane", [1, 2, 3]) == {}


def test_same_com_object() -> None:
    class _Ole:
        def __init__(self, ptr: int) -> None:
            self.ptr = ptr

        def __eq__(self, other: object) -> bool:
            return isinstance(other, _Ole) and other.ptr == self.ptr

        __hash__ = None  # type: ignore[assignment]

    class _Dispatch:
        def __init__(self, ptr: int) -> None:
            self._oleobj_ = _Ole(ptr)

    a, b, c = _Dispatch(1), _Dispatch(1), _Dispatch(2)
    assert fs.same_com_object(a, b) and not fs.same_com_object(a, c)
    plain = object()
    assert fs.same_com_object(plain, plain) and not fs.same_com_object(plain, object())
    assert not fs.same_com_object(None, plain) and not fs.same_com_object(a, plain)


def test_byref_and_byte_array_builders_make_variants() -> None:
    pytest.importorskip("pythoncom")
    import importlib

    real = importlib.reload(fs)
    try:
        status = real.byref_int()
        assert status.value == -1
        assert bytes(real.byte_array(b"\x01\x02").value) == b"\x01\x02"
    finally:
        importlib.reload(fs)


# ---- FaceInspector ---------------------------------------------------------


def test_list_faces_describes_the_plate() -> None:
    inspector, faces, _ext = _inspector()
    data = inspector.list_faces()
    assert data["face_count"] == 10 and data["returned"] == 10 and not data["truncated"]
    by_kind = [f["surface"] for f in data["faces"]]
    assert by_kind == ["plane"] * 6 + ["cylinder"] * 3 + ["cone"]

    top, bottom = data["faces"][0], data["faces"][1]
    assert top["normal"] == [0.0, 1.0, 0.0] and bottom["normal"] == [0.0, -1.0, 0.0]
    assert top["loop_count"] == 3 and bottom["loop_count"] == 4
    assert top["box_mm"] == {"min": [-30.0, 10.0, -20.0], "max": [30.0, 10.0, 20.0]}
    assert top["area_mm2"] == pytest.approx(2271.2)
    assert top["face_id"] == fs.encode_face_id(b"face-0")
    assert top["body_index"] == 0 and top["index"] == 0

    hole_a, hole_b, boss, cone = data["faces"][6:]
    assert hole_a["convexity"] == "internal" and hole_b["convexity"] == "internal"
    assert boss["convexity"] == "external"
    assert hole_a["radius_mm"] == 4.0 and hole_a["axis"] == [0.0, -1.0, 0.0]
    assert hole_a["adjacent_faces"] == [0, 1]
    assert boss["adjacent_faces"] == [1]
    assert cone["half_angle_deg"] == pytest.approx(45.0)
    assert cone["axis_point_mm"] == [20.0, 9.0, 0.0] and "convexity" not in cone
    assert hole_a["point_source"] == "tessellation"
    # centroid projected onto the 4 mm hole wall (x = -20 + 4 cos(small angle))
    assert hole_a["point_on_face_mm"][0] == pytest.approx(-16.0, abs=0.05)
    assert math.hypot(
        hole_a["point_on_face_mm"][0] + 20, hole_a["point_on_face_mm"][2]
    ) == pytest.approx(4.0, abs=1e-3)
    assert top["edge_count"] == len(faces[0].edges)

    groups = {tuple(g["faces"]): g["description"] for g in data["groups"]}
    assert groups[(6, 7)] == "2 internal cylinders, radius 4 mm, axis [0, 1, 0]"
    assert list(groups) == [(6, 7)]  # sides face four ways; the boss is external


def test_filters_apply_before_the_limit_and_before_expensive_reads() -> None:
    inspector, faces, _ext = _inspector()
    data = inspector.list_faces(surface_type=["cylinder"])
    assert [f["surface"] for f in data["faces"]] == ["cylinder"] * 3
    assert data["face_count"] == 3
    assert faces[0].calls == []  # the top plane was never tessellated or projected
    # adjacency only refers to returned faces
    assert all(f["adjacent_faces"] == [] for f in data["faces"])

    big = inspector.list_faces(min_area_mm2=500.0, limit=2)
    assert big["face_count"] == 4 and big["returned"] == 2 and big["truncated"]
    assert [f["index"] for f in big["faces"]] == [0, 1]
    assert big["faces"][0]["adjacent_faces"] == []


def test_area_filter_skips_faces_with_unknown_area() -> None:
    face = _plane(
        [0, 0, 1], [0, 0, 0, 1, 1, 0], None, tess_mm=[0, 0, 0, 1, 0, 0, 0, 1, 0]
    )
    inspector, _faces, _ext = _inspector([face])
    assert inspector.list_faces(min_area_mm2=0.0)["face_count"] == 0
    assert inspector.list_faces()["faces"][0]["area_mm2"] is None


def test_missing_reads_become_null_and_point_falls_back_to_the_box() -> None:
    odd = _Face(None, [0, 0, 0, 10, 10, 0], 100.0)  # no surface -> other
    no_params = _Face(_Surface("cylinder", None), [0, 0, 0, 8, 10, 8], 50.0)
    no_box = _Face(_Surface("plane"), None, 1.0)
    sphere = _Face(_Surface("sphere", [0, 0, 0, 0.005]), [-5, -5, -5, 5, 5, 5], 314.0)
    torus = _Face(
        _Surface("torus", [0, 0, 0, 0, 0, 1, 0.01, 0.002]),
        [-12, -12, -2, 12, 12, 2],
        789.0,
    )
    bspline = _Face(_Surface("other"), [0, 0, 0, 1, 1, 1], 1.0)
    inspector, _faces, _ext = _inspector(
        [odd, no_params, no_box, sphere, torus, bspline]
    )
    data = inspector.list_faces()["faces"]

    assert data[0]["surface"] == "other" and data[0]["point_source"] == "box_center"
    assert data[0]["point_on_face_mm"] == [5.0, 5.0, 0.0]
    assert data[1]["radius_mm"] is None and data[1]["axis"] is None
    assert data[1]["convexity"] is None
    assert data[2]["box_mm"] is None and data[2]["point_on_face_mm"] is None
    assert data[2]["point_source"] is None and data[2]["normal"] is None
    assert data[3]["surface"] == "sphere" and data[3]["radius_mm"] == 5.0
    assert data[4]["surface"] == "torus" and data[4]["minor_radius_mm"] == 2.0
    assert data[5]["surface"] == "other" and "normal" not in data[5]


def test_box_centre_fallback_when_the_projection_fails() -> None:
    face = _plane([0, 0, 1], [0, 0, 0, 10, 10, 0], 100.0)

    def no_projection(*_a: float) -> list[float]:
        raise RuntimeError("GetClosestPointOn failed")

    face.GetClosestPointOn = no_projection  # type: ignore[method-assign]
    face.tess = [0.0, 0.0, 0.0, 0.01, 0.0, 0.0, 0.0, 0.01, 0.0]
    inspector, _faces, _ext = _inspector([face])
    entry = inspector.list_faces()["faces"][0]
    assert entry["point_source"] == "box_center"
    assert entry["point_on_face_mm"] == [5.0, 5.0, 0.0]


def test_convexity_is_null_when_the_surface_cannot_be_evaluated() -> None:
    hole = _cylinder((0, 0), 4, internal=True)
    hole.surface.fail_eval = True  # type: ignore[union-attr]
    inspector, _faces, _ext = _inspector([hole])
    assert inspector.list_faces()["faces"][0]["convexity"] is None


def test_convexity_is_null_without_a_point() -> None:
    hole = _cylinder((0, 0), 4, internal=True)
    hole.tess = None
    hole.box = None
    inspector, _faces, _ext = _inspector([hole])
    entry = inspector.list_faces()["faces"][0]
    assert entry["point_on_face_mm"] is None and entry["convexity"] is None


def test_no_body_is_an_error() -> None:
    inspector = fs.FaceInspector(_Adapter(_Model([], None)))
    with pytest.raises(LookupError, match="no solid or surface body"):
        inspector.list_faces()


def test_surface_bodies_come_after_the_solids_with_their_kind() -> None:
    solid, sheet = _plate(), _plate()
    named = _Body(sheet)
    named.Name = "Surface-Plane1"
    inspector = fs.FaceInspector(
        _Adapter(_Model([_Body(solid)], _Ext(solid + sheet), [named]))
    )
    faces = inspector.list_faces()["faces"]
    kinds = [(f["body_index"], f["body_kind"], f["body"]) for f in faces]
    assert kinds[0] == (0, "solid", "")
    assert kinds[-1] == (1, "surface", "Surface-Plane1")
    assert len(faces) == len(solid) + len(sheet)


def test_face_id_is_null_when_no_reference_can_be_read() -> None:
    inspector, faces, ext = _inspector(ext=False)
    assert inspector.list_faces()["faces"][0]["face_id"] is None
    inspector, faces, ext = _inspector()
    assert ext is not None
    ext.ids[id(faces[0])] = b""
    del ext.ids[id(faces[1])]
    data = inspector.list_faces()["faces"]
    assert data[0]["face_id"] is None and data[1]["face_id"] is None


def test_resolve_returns_the_same_face() -> None:
    inspector, faces, _ext = _inspector()
    face_id = inspector.list_faces()["faces"][6]["face_id"]
    assert inspector.resolve(face_id) is faces[6]
    described = inspector.describe_one(face_id)
    assert described["face_id"] == face_id and described["surface"] == "cylinder"
    assert described["convexity"] == "internal" and "index" not in described


def test_summary_of_one_face() -> None:
    inspector, faces, _ext = _inspector()
    assert inspector.summary(faces[6]) == {
        "face_id": fs.encode_face_id(b"face-6"),
        "surface": "cylinder",
        "area_mm2": pytest.approx(2 * 3.14159265 * 4 * 10, rel=1e-6),
    }


def test_resolve_errors_never_return_another_face() -> None:
    inspector, faces, ext = _inspector()
    assert ext is not None
    with pytest.raises(LookupError, match="not a face_id"):
        inspector.resolve("mock:3")
    gone = fs.encode_face_id(b"deleted-face")
    with pytest.raises(LookupError, match="no longer exists"):
        inspector.resolve(gone)
    ext.resolve_to, ext.resolve_status = faces[0], 2  # suppressed
    with pytest.raises(LookupError, match="status 2"):
        inspector.resolve(fs.encode_face_id(b"face-0"))
    ext.resolve_to, ext.resolve_status = object(), 0  # not a face
    with pytest.raises(LookupError, match="does not name a face"):
        inspector.resolve(fs.encode_face_id(b"face-0"))
    inspector_no_ext, _f, _e = _inspector(ext=False)
    with pytest.raises(LookupError, match="No active part"):
        inspector_no_ext.resolve(fs.encode_face_id(b"face-0"))


def test_face_id_encoding_is_url_safe() -> None:
    face_id = fs.encode_face_id(b"\xfb\xff\xfe")
    assert base64.urlsafe_b64decode(face_id[4:] + "=") == b"\xfb\xff\xfe"
    assert "+" not in face_id and "/" not in face_id
