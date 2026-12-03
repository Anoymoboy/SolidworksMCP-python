"""Resolve a face by point / side / plane and multi-select its edges (#106).

Split into three single-purpose pieces so each can be tested on its own:

* **Pure geometry** (no COM): side-token parsing, picking the furthest
  planar face facing a direction, matching faces to a reference plane, and
  input validation shared by the real and mock adapters.
* **Edge description** (:func:`describe_edge`): one place that turns an
  ``IEdge`` into a JSON-friendly dict - also used by ``get_selected_entities``.
* **COM access** (:class:`FaceEdgeSelector`): reads faces/edges off the
  active part and performs the multi-selection.

Live behaviour this relies on (R2026x, 2026-10-13) is recorded in
``openspec/changes/archive/2026-10-30-wire-unwired-adapter-tools/design.md``: every dispatch must
be method-flagged, ``IFace2.Normal`` is ``[0,0,0]`` for non-planar faces,
``IFace2.GetClosestPointOn`` returns the closest point in its first three
values, a full-circle edge has no vertices, ``IRefPlane.Transform.ArrayData``
holds the plane normal at ``[6:9]`` and origin at ``[9:12]``, and
``IEntity.Select4`` needs a real ``SelectData`` (``None`` is a type mismatch).

``list_faces`` (:class:`FaceInspector`) reads more per face; what those reads
return live (SW 2025, see ``com-api-pitfalls.md`` #37): ``EvaluateAtPoint``'s
first three values are the *surface* normal, and the outward normal is its
negation when ``FaceInSurfaceSense()`` is true; ``GetTessTriangles(True)`` is
nine doubles per triangle; face dispatches go stale after a rebuild; and a
persistent reference resolves with status 0, or ``None`` and status 1 once its
face is gone.
"""

from __future__ import annotations

import base64
import binascii
import math
from dataclasses import dataclass
from typing import Any

from .com_utils import as_list, selection_count
from .com_utils import attempt as _attempt
from .com_utils import flag as _flag

#: Outward direction for each accepted ``side`` token (case-insensitive).
#: Aliases follow SolidWorks' default orientation: Front = XY (+Z),
#: Top = XZ (+Y), Right = YZ (+X).
SIDE_VECTORS: dict[str, tuple[float, float, float]] = {
    "+x": (1.0, 0.0, 0.0),
    "-x": (-1.0, 0.0, 0.0),
    "+y": (0.0, 1.0, 0.0),
    "-y": (0.0, -1.0, 0.0),
    "+z": (0.0, 0.0, 1.0),
    "-z": (0.0, 0.0, -1.0),
    "right": (1.0, 0.0, 0.0),
    "left": (-1.0, 0.0, 0.0),
    "top": (0.0, 1.0, 0.0),
    "bottom": (0.0, -1.0, 0.0),
    "front": (0.0, 0.0, 1.0),
    "back": (0.0, 0.0, -1.0),
}
EDGE_TYPES = ("all", "linear", "circular")

_PARALLEL = 0.999  # |cos| threshold for "same direction"
_ON_PLANE_M = 1e-6  # metres
_ON_FACE_M = 1e-5  # metres (0.01 mm) for point-on-face


# ---- pure helpers ---------------------------------------------------------


def _dot(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


def side_vector(side: str) -> tuple[float, float, float]:
    """Return the unit vector for a side token.

    Raises:
        ValueError: When the token is not one of :data:`SIDE_VECTORS`.
    """
    try:
        return SIDE_VECTORS[side.strip().lower()]
    except KeyError:
        raise ValueError(
            f"Unknown side {side!r}; use one of: " + ", ".join(SIDE_VECTORS)
        ) from None


def mate_entity_label(entity: str, face: list[float] | None) -> str:
    """How a mate's reply names one side: the entity, or the face point.

    Shared by the live and mock adapters.

    Args:
        entity: The named entity (used when no face is given).
        face: A point on a face, in part coordinates (mm).

    Returns:
        str: e.g. ``"Front Plane"`` or ``"face at [0.0, 5.0, 0.0] mm"``.
    """
    if face is None:
        return entity
    return f"face at {[float(c) for c in face]} mm"


def validate_face_query(
    point: list[float] | None,
    side: str | None,
    plane: str | None,
    edge_type: str,
) -> str | None:
    """Check a select_face_edges request; return an error message or None."""
    given = [
        name
        for name, value in (("point", point), ("side", side), ("plane", plane))
        if value not in (None, "")
    ]
    if len(given) != 1:
        return (
            "Give exactly one of point, side or plane to identify the face "
            f"(got {', '.join(given) or 'none'})."
        )
    if point is not None and len(point) != 3:
        return "point must be [x, y, z] in millimetres."
    if side is not None:
        try:
            side_vector(side)
        except ValueError as e:
            return str(e)
    if edge_type not in EDGE_TYPES:
        return f"edge_type must be one of {', '.join(EDGE_TYPES)} (got {edge_type!r})."
    return None


@dataclass(frozen=True)
class FaceInfo:
    """Geometry of one body face, in metres.

    Attributes:
        index: Position in the body's face list (stable within one call).
        normal: Outward unit normal; ``(0, 0, 0)`` for non-planar faces.
        box: ``(xmin, ymin, zmin, xmax, ymax, zmax)``.
        area: Face area in m^2.
        handle: The ``IFace2`` dispatch (``None`` in pure tests).
    """

    index: int
    normal: tuple[float, float, float]
    box: tuple[float, float, float, float, float, float]
    area: float
    handle: Any = None

    @property
    def is_planar(self) -> bool:
        """True when SolidWorks reported a non-zero normal."""
        return any(abs(c) > 1e-9 for c in self.normal)

    @property
    def center(self) -> tuple[float, float, float]:
        """Bounding-box centre (lies in the face's plane for planar faces)."""
        b = self.box
        return ((b[0] + b[3]) / 2, (b[1] + b[4]) / 2, (b[2] + b[5]) / 2)

    def describe(self) -> dict[str, Any]:
        """JSON-friendly summary in millimetres."""
        return {
            "index": self.index,
            "center_mm": [round(c * 1000, 6) for c in self.center],
            "normal": [round(c, 6) + 0.0 for c in self.normal],
            "area_mm2": round(self.area * 1e6, 6),
            "planar": self.is_planar,
        }


def pick_side_face(
    faces: list[FaceInfo], direction: tuple[float, float, float]
) -> FaceInfo | None:
    """Return the planar face facing ``direction`` that lies furthest along it.

    Ties (same offset within 0.1 µm) go to the larger face.
    """
    facing = [
        f for f in faces if f.is_planar and _dot(f.normal, direction) >= _PARALLEL
    ]
    if not facing:
        return None
    return max(facing, key=lambda f: (round(_dot(f.center, direction), 7), f.area))


def plane_from_transform(
    array_data: list[float],
) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Return ``(origin, normal)`` from ``IRefPlane.Transform.ArrayData``."""
    normal = (float(array_data[6]), float(array_data[7]), float(array_data[8]))
    origin = (float(array_data[9]), float(array_data[10]), float(array_data[11]))
    return origin, normal


def faces_on_plane(
    faces: list[FaceInfo],
    origin: tuple[float, float, float],
    normal: tuple[float, float, float],
) -> list[FaceInfo]:
    """Return the planar faces that lie in the given plane."""
    out = []
    for f in faces:
        if not f.is_planar or abs(_dot(f.normal, normal)) < _PARALLEL:
            continue
        offset = tuple(c - o for c, o in zip(f.center, origin, strict=True))
        if abs(_dot(offset, normal)) <= _ON_PLANE_M:
            out.append(f)
    return out


def edge_matches(kind: str, edge_type: str) -> bool:
    """Whether an edge of ``kind`` passes the ``edge_type`` filter."""
    return edge_type == "all" or kind == edge_type


# ---- COM: edge description -----------------------------------------------


#: Exactly the members read below. Flagging a whole interface costs ~27 ms
#: per fresh dispatch (see ``_WALK_MEMBERS`` in pywin32_adapter); a face can
#: hand back dozens of edges/curves/vertices, so flag just what is used.
_EDGE_MEMBERS = ("GetCurve", "GetStartVertex", "GetEndVertex", "Select4")
_FACE_MEMBERS = ("GetBox", "GetArea", "GetEdges", "GetClosestPointOn")


def describe_edge(adapter: Any, edge: Any) -> dict[str, Any]:
    """Describe an ``IEdge`` in millimetres; unresolvable fields are omitted.

    Returns:
        dict[str, Any]: ``curve`` (``linear``/``circular``/``other``), plus
        ``start_mm``/``end_mm``/``length_mm`` when the edge has vertices
        (straight-line length - a curved edge is longer), and
        ``center_mm``/``axis``/``radius_mm`` for circular edges.
    """
    _flag(adapter, edge, *_EDGE_MEMBERS)
    entry: dict[str, Any] = {"curve": "other"}

    curve = _attempt(adapter, lambda: edge.GetCurve())
    if curve is not None:
        _flag(adapter, curve, "IsCircle", "IsLine")
        if _attempt(adapter, lambda: curve.IsCircle(), False):
            entry["curve"] = "circular"
            params = _attempt(adapter, lambda: list(curve.CircleParams))
            if params and len(params) >= 7:
                entry["center_mm"] = [c * 1000 for c in params[0:3]]
                entry["axis"] = [round(float(c), 6) + 0.0 for c in params[3:6]]
                entry["radius_mm"] = params[6] * 1000
        elif _attempt(adapter, lambda: curve.IsLine(), False):
            entry["curve"] = "linear"

    points = []
    for getter in ("GetStartVertex", "GetEndVertex"):
        vertex = _attempt(adapter, lambda g=getter: getattr(edge, g)())
        if vertex is None:
            points.append(None)
            continue
        _flag(adapter, vertex, "GetPoint")
        points.append(_attempt(adapter, lambda v=vertex: v.GetPoint()))
    start, end = points
    if start:
        entry["start_mm"] = [c * 1000 for c in start]
    if end:
        entry["end_mm"] = [c * 1000 for c in end]
    if start and end:
        entry["length_mm"] = (
            sum((a - b) ** 2 for a, b in zip(start, end, strict=True)) ** 0.5 * 1000
        )
    return entry


# ---- COM: face resolution + selection -----------------------------------


class FaceEdgeSelector:
    """Resolve a face on the active part and multi-select its edges.

    Args:
        adapter: A connected ``PyWin32Adapter`` (needs ``currentModel`` and
            ``_attempt``).
    """

    def __init__(self, adapter: Any) -> None:
        self._adapter = adapter

    @property
    def _model(self) -> Any:
        return self._adapter.currentModel

    def faces(self) -> list[FaceInfo]:
        """Return every face of every solid body on the active part."""
        part = self._model
        _flag(self._adapter, part, "GetBodies2")
        bodies = as_list(_attempt(self._adapter, lambda: part.GetBodies2(0, False)))
        return self._body_faces(bodies)

    def component_faces(self, component: Any) -> list[FaceInfo]:
        """Return every face of a component's solid bodies.

        Measured on SW 2026: these faces report their geometry in the
        component's own part coordinates, wherever it sits in the assembly,
        and ``IEntity::GetComponent`` on them returns the component.
        """
        _flag(self._adapter, component, "GetBodies2")
        bodies = as_list(_attempt(self._adapter, lambda: component.GetBodies2(0)))
        return self._body_faces(bodies)

    def _body_faces(self, bodies: list[Any]) -> list[FaceInfo]:
        """Describe every face of ``bodies``."""
        out: list[FaceInfo] = []
        for body in bodies:
            _flag(self._adapter, body, "GetFaces")
            for face in _attempt(self._adapter, lambda b=body: b.GetFaces()) or []:
                _flag(self._adapter, face, *_FACE_MEMBERS)
                normal = _attempt(self._adapter, lambda f=face: list(f.Normal)) or [
                    0,
                    0,
                    0,
                ]
                box = (
                    _attempt(self._adapter, lambda f=face: list(f.GetBox())) or [0] * 6
                )
                area = _attempt(self._adapter, lambda f=face: f.GetArea()) or 0.0
                out.append(
                    FaceInfo(
                        index=len(out),
                        normal=tuple(float(c) for c in normal[:3]),  # type: ignore[arg-type]
                        box=tuple(float(c) for c in box[:6]),  # type: ignore[arg-type]
                        area=float(area),
                        handle=face,
                    )
                )
        return out

    def face_at_point(self, faces: list[FaceInfo], point_mm: list[float]) -> FaceInfo:
        """Return the face containing ``point_mm`` (closest within 0.01 mm)."""
        q = tuple(c / 1000.0 for c in point_mm)
        best: tuple[float, FaceInfo] | None = None
        for f in faces:
            closest = _attempt(
                self._adapter, lambda f=f: list(f.handle.GetClosestPointOn(*q))
            )
            if not closest or len(closest) < 3:
                continue
            d = sum((a - b) ** 2 for a, b in zip(closest[:3], q, strict=True)) ** 0.5
            if best is None or d < best[0]:
                best = (d, f)
        if best is None or best[0] > _ON_FACE_M:
            raise LookupError(f"No face found at point {list(point_mm)} mm.")
        return best[1]

    def plane_geometry(
        self, plane: str
    ) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
        """Return ``(origin, normal)`` of a named reference plane."""
        feature = _attempt(self._adapter, lambda: self._model.FeatureByName(plane))
        if feature is None:
            raise LookupError(f"No reference plane named {plane!r}.")
        _flag(self._adapter, feature, "GetSpecificFeature2")
        ref = _attempt(self._adapter, lambda: feature.GetSpecificFeature2())
        if ref is None:
            raise LookupError(f"{plane!r} is not a reference plane.")
        data = _attempt(self._adapter, lambda: list(ref.Transform.ArrayData))
        if not data or len(data) < 12:
            raise LookupError(f"Could not read the geometry of plane {plane!r}.")
        return plane_from_transform(data)

    def resolve(
        self, point: list[float] | None, side: str | None, plane: str | None
    ) -> list[FaceInfo]:
        """Resolve the request to one face (or several for ``plane``)."""
        faces = self.faces()
        if not faces:
            raise LookupError("The active part has no solid body faces.")
        if point is not None:
            return [self.face_at_point(faces, point)]
        if side is not None:
            face = pick_side_face(faces, side_vector(side))
            if face is None:
                raise LookupError(f"No planar face faces {side!r}.")
            return [face]
        origin, normal = self.plane_geometry(str(plane))
        on_plane = faces_on_plane(faces, origin, normal)
        if not on_plane:
            raise LookupError(f"No body face lies on {plane!r}.")
        return on_plane

    def edges(
        self, faces: list[FaceInfo], edge_type: str
    ) -> list[tuple[Any, dict[str, Any]]]:
        """Return ``(edge, description)`` for the faces' edges passing the filter."""
        out = []
        for f in faces:
            for edge in _attempt(self._adapter, lambda f=f: f.handle.GetEdges()) or []:
                info = describe_edge(self._adapter, edge)
                if edge_matches(info["curve"], edge_type):
                    info["face_index"] = f.index
                    out.append((edge, info))
        return out

    def select(
        self, edges: list[tuple[Any, dict[str, Any]]], append: bool
    ) -> int | None:
        """Select every edge; return the selection count afterwards.

        All or nothing: if any edge refuses to select, the selection is
        cleared before raising, so a following ``add_chamfer`` /
        ``add_fillet`` with empty ``edge_names`` cannot silently act on a
        partial set.

        Raises:
            RuntimeError: When any edge refuses to select.
        """
        model = self._model
        sel_mgr = model.SelectionManager
        _flag(self._adapter, sel_mgr, "CreateSelectData")
        if not append:
            _attempt(self._adapter, lambda: model.ClearSelection2(True))
        select_data = _attempt(self._adapter, lambda: sel_mgr.CreateSelectData())
        failed = []
        for i, (edge, _info) in enumerate(edges):
            _flag(self._adapter, edge, "Select4")
            if not _attempt(
                self._adapter, lambda e=edge: e.Select4(True, select_data), False
            ):
                failed.append(i)
        if failed:
            _attempt(self._adapter, lambda: model.ClearSelection2(True))
            raise RuntimeError(
                f"{len(failed)} of {len(edges)} edge(s) could not be selected "
                f"(indices {failed}); the selection was cleared so nothing acts "
                "on a partial set."
            )
        return selection_count(self._adapter, model)


# ---- list_faces: pure helpers ---------------------------------------------

#: Surface types ``list_faces`` reports, in the order its filter lists them.
SURFACE_TYPES = ("plane", "cylinder", "cone", "sphere", "torus", "other")
#: Default for ``list_faces``' ``limit``.
DEFAULT_FACE_LIMIT = 200
#: Prefix that versions the ``face_id`` format (persistent reference, base64url).
FACE_ID_PREFIX = "pr1:"

_GROUP_LENGTH_MM = 1e-3  # radii equal within 0.001 mm
_GROUP_AREA_REL = 1e-3  # plane areas equal within 0.1 %
_GROUP_ANGLE_DEG = 0.01


def normalize_surface_types(value: Any) -> list[str] | None:
    """Turn a ``surface_type`` input into a lower-case list (or None)."""
    if value is None:
        return None
    items = [value] if isinstance(value, str) else list(value)
    return [str(item).strip().lower() for item in items]


def validate_face_list_query(
    surface_type: list[str] | None, min_area_mm2: float | None, limit: int
) -> str | None:
    """Check a list_faces request; return an error message or None.

    ``surface_type`` is expected already normalised
    (:func:`normalize_surface_types`).
    """
    if surface_type is not None:
        if not surface_type:
            return "surface_type must name at least one type, or be omitted."
        unknown = [t for t in surface_type if t not in SURFACE_TYPES]
        if unknown:
            return (
                f"Unknown surface_type {', '.join(map(repr, unknown))}; use one or "
                f"more of: {', '.join(SURFACE_TYPES)}."
            )
    if min_area_mm2 is not None and min_area_mm2 < 0:
        return f"min_area_mm2 must be 0 or more (got {min_area_mm2})."
    if limit < 1:
        return f"limit must be 1 or more (got {limit})."
    return None


def _unit(v: Any) -> tuple[float, float, float] | None:
    n = math.sqrt(sum(float(c) * float(c) for c in v))
    if n < 1e-12:
        return None
    return (float(v[0]) / n, float(v[1]) / n, float(v[2]) / n)


def _sub(a: Any, b: Any) -> tuple[float, float, float]:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def outward_normal(
    surface_normal: Any, face_in_surface_sense: bool
) -> tuple[float, float, float] | None:
    """Outward (away from material) unit normal of a face at a point.

    Measured live: the outward normal is the surface normal *negated* when
    ``IFace2.FaceInSurfaceSense()`` is true (com-api-pitfalls #37).
    """
    n = _unit(list(surface_normal)[:3])
    if n is None:
        return None
    return (-n[0], -n[1], -n[2]) if face_in_surface_sense else n


def cylinder_convexity(
    point: Any, axis_point: Any, axis: Any, outward: Any
) -> str | None:
    """``internal`` (hole/bore) or ``external`` (shaft/boss), or None.

    The outward normal of a hole points towards the axis; of a shaft, away.
    Any consistent length unit works; None when the point is on the axis.
    """
    ax = _unit(list(axis))
    if ax is None or outward is None:
        return None
    rel = _sub(point, axis_point)
    along = _dot(rel, ax)
    radial = _unit([rel[i] - along * ax[i] for i in range(3)])
    if radial is None:
        return None
    side = _dot(radial, tuple(outward))
    if abs(side) < 1e-6:
        return None
    return "external" if side > 0 else "internal"


def largest_triangle_centroid(triangles: Any) -> tuple[float, float, float] | None:
    """Centroid of the largest triangle in a flat ``GetTessTriangles`` array.

    Nine values per triangle (three xyz vertices). The largest triangle keeps
    the point on material and away from edges - unlike a box centre, which
    for a ring-shaped face is the middle of the hole.
    """
    values = [float(v) for v in (triangles or [])]
    best: tuple[float, tuple[float, float, float]] | None = None
    for start in range(0, len(values) - 8, 9):
        a = values[start : start + 3]
        b = values[start + 3 : start + 6]
        c = values[start + 6 : start + 9]
        ab, ac = _sub(b, a), _sub(c, a)
        cross = (
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        )
        area = math.sqrt(_dot(cross, cross))
        if best is None or area > best[0]:
            centroid = (
                (a[0] + b[0] + c[0]) / 3,
                (a[1] + b[1] + c[1]) / 3,
                (a[2] + b[2] + c[2]) / 3,
            )
            best = (area, centroid)
    if best is None or best[0] <= 0:
        return None
    return best[1]


def canonical_axis(axis: Any) -> tuple[float, float, float] | None:
    """Unit axis with its first non-zero component positive (direction-free)."""
    u = _unit(list(axis))
    if u is None:
        return None
    # A unit vector always has a component above 1e-9 in magnitude.
    lead = next(c for c in u if abs(c) > 1e-9)
    return u if lead > 0 else (-u[0], -u[1], -u[2])


def _parallel(a: Any, b: Any) -> bool:
    ua, ub = _unit(list(a)), _unit(list(b))
    return ua is not None and ub is not None and abs(_dot(ua, ub)) >= _PARALLEL


def _same_direction(a: Any, b: Any) -> bool:
    ua, ub = _unit(list(a)), _unit(list(b))
    return ua is not None and ub is not None and _dot(ua, ub) >= _PARALLEL


def _close(a: Any, b: Any, tol: float) -> bool:
    return a is not None and b is not None and abs(a - b) <= tol


def _fmt(value: float) -> str:
    return f"{round(value, 3):g}"


def _fmt_vec(v: Any) -> str:
    return "[" + ", ".join(_fmt(c + 0.0) for c in v) + "]"


def _group_matches(face: dict[str, Any], first: dict[str, Any]) -> bool:
    kind = face["surface"]
    if kind != first["surface"]:
        return False
    if kind == "cylinder":
        return (
            _close(face.get("radius_mm"), first.get("radius_mm"), _GROUP_LENGTH_MM)
            and face.get("convexity") == first.get("convexity")
            and face.get("axis") is not None
            and first.get("axis") is not None
            and _parallel(face["axis"], first["axis"])
        )
    if kind == "plane":
        a, b = face.get("area_mm2"), first.get("area_mm2")
        return (
            face.get("normal") is not None
            and first.get("normal") is not None
            and _same_direction(face["normal"], first["normal"])
            and a is not None
            and b is not None
            and abs(a - b) <= _GROUP_AREA_REL * max(a, b)
        )
    if kind == "cone":
        return _close(
            face.get("half_angle_deg"), first.get("half_angle_deg"), _GROUP_ANGLE_DEG
        ) and _close(face.get("radius_mm"), first.get("radius_mm"), _GROUP_LENGTH_MM)
    if kind == "sphere":
        return _close(face.get("radius_mm"), first.get("radius_mm"), _GROUP_LENGTH_MM)
    return _close(
        face.get("major_radius_mm"), first.get("major_radius_mm"), _GROUP_LENGTH_MM
    ) and _close(
        face.get("minor_radius_mm"), first.get("minor_radius_mm"), _GROUP_LENGTH_MM
    )


def _group_description(members: list[dict[str, Any]]) -> str:
    first, n = members[0], len(members)
    kind = first["surface"]
    if kind == "cylinder":
        axis = canonical_axis(first["axis"])
        return (
            f"{n} {first.get('convexity') or 'unclassified'} cylinders, radius "
            f"{_fmt(first['radius_mm'])} mm, axis {_fmt_vec(axis)}"
        )
    if kind == "plane":
        return (
            f"{n} planes facing {_fmt_vec(first['normal'])}, area "
            f"{_fmt(first['area_mm2'])} mm2"
        )
    if kind == "cone":
        return (
            f"{n} cones, half-angle {_fmt(first['half_angle_deg'])} deg, radius "
            f"{_fmt(first['radius_mm'])} mm"
        )
    if kind == "sphere":
        return f"{n} spheres, radius {_fmt(first['radius_mm'])} mm"
    return (
        f"{n} tori, radii {_fmt(first['major_radius_mm'])} / "
        f"{_fmt(first['minor_radius_mm'])} mm"
    )


def group_faces(faces: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collect faces of the same surface type and size (two or more each).

    Cylinders: same radius, convexity and axis direction; planes: same
    outward normal and area; cones: same radius and half-angle; spheres and
    tori: same radii. ``other`` faces and faces missing a parameter never
    group with anything.
    """
    groups: list[list[dict[str, Any]]] = []
    for face in faces:
        if face.get("surface") == "other":
            continue
        for members in groups:
            if _group_matches(face, members[0]):
                members.append(face)
                break
        else:
            groups.append([face])
    return [
        {
            "surface": members[0]["surface"],
            "count": len(members),
            "faces": [m["index"] for m in members],
            "description": _group_description(members),
        }
        for members in groups
        if len(members) >= 2
    ]


def encode_face_id(persist_reference: Any) -> str:
    """``face_id`` for a persistent-reference byte array (opaque to callers)."""
    raw = bytes(persist_reference)
    if not raw:
        raise ValueError("empty persistent reference")
    return FACE_ID_PREFIX + base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_face_id(face_id: Any) -> bytes:
    """Persistent-reference bytes of a ``face_id``.

    Raises:
        ValueError: When the id is not one ``list_faces`` produced.
    """
    if not isinstance(face_id, str) or not face_id.startswith(FACE_ID_PREFIX):
        raise ValueError(
            f"{face_id!r} is not a face_id from list_faces (they start with "
            f"{FACE_ID_PREFIX!r})."
        )
    body = face_id[len(FACE_ID_PREFIX) :]
    try:
        raw = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4))
    except (binascii.Error, ValueError):
        raise ValueError(f"{face_id!r} is not a valid face_id.") from None
    if not raw:
        raise ValueError(f"{face_id!r} is not a valid face_id.")
    return raw


def _mm(values: Any, scale: float = 1000.0) -> list[float]:
    return [round(float(c) * scale, 4) + 0.0 for c in values]


def _dir(values: Any) -> list[float] | None:
    u = _unit(list(values))
    return None if u is None else [round(c, 6) + 0.0 for c in u]


def surface_parameters(kind: str, params: Any) -> dict[str, Any]:
    """Per-type parameters in mm / unit vectors / degrees from ``*Params``.

    ``params`` is the matching ``ISurface`` property (metres, radians):
    cylinder ``[axis point, axis, radius]``, cone ``[axis point, axis,
    radius, half-angle]`` (both live-verified), sphere ``[centre, radius]``,
    torus ``[centre, axis, major, minor]``. A missing or short array gives
    ``None`` values - never a guess.
    """
    p = [float(v) for v in params] if params is not None else []
    if kind == "cylinder":
        ok = len(p) >= 7
        return {
            "axis_point_mm": _mm(p[0:3]) if ok else None,
            "axis": _dir(p[3:6]) if ok else None,
            "radius_mm": round(p[6] * 1000, 4) if ok else None,
        }
    if kind == "cone":
        ok = len(p) >= 8
        return {
            "axis_point_mm": _mm(p[0:3]) if ok else None,
            "axis": _dir(p[3:6]) if ok else None,
            "radius_mm": round(p[6] * 1000, 4) if ok else None,
            "half_angle_deg": round(math.degrees(p[7]), 4) if ok else None,
        }
    if kind == "sphere":
        ok = len(p) >= 4
        return {
            "center_mm": _mm(p[0:3]) if ok else None,
            "radius_mm": round(p[3] * 1000, 4) if ok else None,
        }
    if kind == "torus":
        ok = len(p) >= 8
        return {
            "center_mm": _mm(p[0:3]) if ok else None,
            "axis": _dir(p[3:6]) if ok else None,
            "major_radius_mm": round(p[6] * 1000, 4) if ok else None,
            "minor_radius_mm": round(p[7] * 1000, 4) if ok else None,
        }
    return {}


def same_com_object(a: Any, b: Any) -> bool:
    """COM identity for two dispatches; plain identity for anything else.

    pywin32 compares ``_oleobj_`` by IUnknown pointer (live-verified for
    faces from ``GetFaces`` vs ``GetTwoAdjacentFaces2``); they are not
    hashable, so callers compare pairwise.
    """
    if a is None or b is None:
        return False
    ka, kb = getattr(a, "_oleobj_", None), getattr(b, "_oleobj_", None)
    if ka is None or kb is None:
        return a is b
    return bool(ka == kb)


# ---- list_faces: COM ------------------------------------------------------

_SURFACE_TESTS = (
    ("IsPlane", "plane"),
    ("IsCylinder", "cylinder"),
    ("IsCone", "cone"),
    ("IsSphere", "sphere"),
    ("IsTorus", "torus"),
)
_PARAM_PROPERTY = {
    "cylinder": "CylinderParams",
    "cone": "ConeParams",
    "sphere": "SphereParams",
    "torus": "TorusParams",
}
#: Exactly the face members ``FaceInspector`` calls (see ``_EDGE_MEMBERS``).
_INSPECT_FACE_MEMBERS = (
    "GetSurface",
    "GetArea",
    "GetBox",
    "GetLoopCount",
    "GetEdgeCount",
    "GetEdges",
    "FaceInSurfaceSense",
    "GetTessTriangles",
    "GetClosestPointOn",
)
_SURFACE_MEMBERS = (*(name for name, _ in _SURFACE_TESTS), "EvaluateAtPoint")


class FaceInspector:
    """Describe the faces of the active part for ``list_faces``.

    Cheap reads (surface type, area) run for every face; the filters and the
    limit apply; only then do the expensive reads (tessellation, surface
    evaluation, edges, adjacency, persistent reference) run, for the faces
    returned. Faces are fetched inside the same call that reads them because
    face dispatches go stale after a rebuild.

    Args:
        adapter: A connected ``PyWin32Adapter`` (needs ``currentModel`` and
            ``_attempt``).
        component: An assembly's ``IComponent2`` and its instance name, to
            describe that component's faces instead (positions in its own
            part coordinates; ``face_id`` is None, as part ids do not
            resolve on an assembly).
    """

    def __init__(self, adapter: Any, component: tuple[Any, str] | None = None) -> None:
        self._adapter = adapter
        self._component = component

    def _try(self, fn: Any, default: Any = None) -> Any:
        return _attempt(self._adapter, fn, default)

    def _bodies_of(self, code: int) -> list[Any]:
        """The solid (0) or surface (1) bodies of the part or the component."""
        if self._component is not None:
            owner = self._component[0]
            _flag(self._adapter, owner, "GetBodies2")
            return as_list(self._try(lambda: owner.GetBodies2(code)))
        model = self._adapter.currentModel
        _flag(self._adapter, model, "GetBodies2")
        return as_list(self._try(lambda: model.GetBodies2(code, False)))

    def _faces(self) -> list[tuple[int, Any]]:
        """Every face of the solid bodies, then of the surface bodies.

        Fills ``self._bodies`` (``body_index`` -> ``(name, kind)``).
        """
        self._bodies: dict[int, tuple[str, str]] = {}
        out: list[tuple[int, Any]] = []
        body_index = 0
        for code, kind in ((0, "solid"), (1, "surface")):
            bodies = self._bodies_of(code)
            for body in bodies:
                name = str(self._try(lambda b=body: b.Name) or "")
                self._bodies[body_index] = (name, kind)
                _flag(self._adapter, body, "GetFaces")
                for face in as_list(self._try(lambda b=body: b.GetFaces())):
                    _flag(self._adapter, face, *_INSPECT_FACE_MEMBERS)
                    out.append((body_index, face))
                body_index += 1
        if not out:
            raise LookupError("The active part has no solid or surface body.")
        return out

    def _surface(self, face: Any) -> tuple[Any, str]:
        surface = self._try(lambda: face.GetSurface())
        if surface is None:
            return None, "other"
        _flag(self._adapter, surface, *_SURFACE_MEMBERS)
        for test, kind in _SURFACE_TESTS:
            if self._try(lambda t=test: getattr(surface, t)(), False):
                return surface, kind
        return surface, "other"

    def _area_mm2(self, face: Any) -> float | None:
        area = self._try(lambda: face.GetArea())
        return None if area is None else round(float(area) * 1e6, 4)

    def list_faces(
        self,
        surface_type: list[str] | None = None,
        min_area_mm2: float | None = None,
        limit: int = DEFAULT_FACE_LIMIT,
    ) -> dict[str, Any]:
        """Return the ``list_faces`` payload (see ``SolidWorksAdapter.list_faces``)."""
        candidates = []
        for body_index, face in self._faces():
            surface, kind = self._surface(face)
            if surface_type is not None and kind not in surface_type:
                continue
            area_mm2 = self._area_mm2(face)
            if min_area_mm2 is not None and (
                area_mm2 is None or area_mm2 < min_area_mm2
            ):
                continue
            candidates.append((body_index, face, surface, kind, area_mm2))

        returned = candidates[:limit]
        handles = [face for _b, face, _s, _k, _a in returned]
        faces = []
        for index, (body_index, face, surface, kind, area_mm2) in enumerate(returned):
            entry = self._describe(face, surface, kind, area_mm2)
            body, body_kind = self._bodies.get(body_index, ("", "solid"))
            entry = {
                "index": index,
                "body_index": body_index,
                "body": body,
                "body_kind": body_kind,
                **entry,
            }
            if self._component is not None:
                entry = {"component": self._component[1], **entry, "face_id": None}
            entry["adjacent_faces"] = self._adjacent(face, index, handles)
            faces.append(entry)
        return {
            "faces": faces,
            "groups": group_faces(faces),
            "face_count": len(candidates),
            "returned": len(faces),
            "truncated": len(candidates) > len(faces),
        }

    def _describe(
        self, face: Any, surface: Any, kind: str, area_mm2: float | None
    ) -> dict[str, Any]:
        box = as_list(self._try(lambda: face.GetBox()))
        point, source = self._point(face, box)
        entry: dict[str, Any] = {
            "face_id": self._face_id(face),
            "surface": kind,
            "area_mm2": area_mm2,
            "box_mm": (
                {"min": _mm(box[0:3]), "max": _mm(box[3:6])} if len(box) >= 6 else None
            ),
            "point_on_face_mm": None if point is None else _mm(point),
            "point_source": source,
            "loop_count": self._try(lambda: int(face.GetLoopCount())),
            "edge_count": self._try(lambda: int(face.GetEdgeCount())),
        }
        if kind == "plane":
            normal = as_list(self._try(lambda: face.Normal))
            entry["normal"] = _dir(normal[:3]) if len(normal) >= 3 else None
        elif kind in _PARAM_PROPERTY:
            params = self._try(lambda: getattr(surface, _PARAM_PROPERTY[kind]))
            entry.update(surface_parameters(kind, params))
        if kind == "cylinder":
            entry["convexity"] = self._convexity(face, surface, point, entry)
        return entry

    def _point(
        self, face: Any, box: list[Any]
    ) -> tuple[tuple[float, float, float] | None, str | None]:
        centroid = largest_triangle_centroid(
            as_list(self._try(lambda: face.GetTessTriangles(True)))
        )
        if centroid is not None:
            projected = self._project(face, centroid)
            if projected is not None:
                return projected, "tessellation"
        if len(box) >= 6:
            centre = (
                (box[0] + box[3]) / 2,
                (box[1] + box[4]) / 2,
                (box[2] + box[5]) / 2,
            )
            return self._project(face, centre) or centre, "box_center"
        return None, None

    def _project(self, face: Any, point: Any) -> tuple[float, float, float] | None:
        closest = as_list(self._try(lambda: face.GetClosestPointOn(*point)))
        if len(closest) < 3:
            return None
        return (float(closest[0]), float(closest[1]), float(closest[2]))

    def _convexity(
        self, face: Any, surface: Any, point: Any, entry: dict[str, Any]
    ) -> str | None:
        if point is None or entry["axis"] is None:
            return None
        evaluated = as_list(self._try(lambda: surface.EvaluateAtPoint(*point)))
        sense = self._try(lambda: face.FaceInSurfaceSense())
        if len(evaluated) < 3 or sense is None:
            return None
        outward = outward_normal(evaluated[:3], bool(sense))
        axis_point_m = [c / 1000 for c in entry["axis_point_mm"]]
        return cylinder_convexity(point, axis_point_m, entry["axis"], outward)

    def _adjacent(self, face: Any, own_index: int, handles: list[Any]) -> list[int]:
        found: set[int] = set()
        for edge in as_list(self._try(lambda: face.GetEdges())):
            _flag(self._adapter, edge, "GetTwoAdjacentFaces2")
            for other in as_list(self._try(lambda e=edge: e.GetTwoAdjacentFaces2())):
                for i, candidate in enumerate(handles):
                    if i != own_index and same_com_object(other, candidate):
                        found.add(i)
                        break
        return sorted(found)

    def _extension(self) -> Any:
        ext = self._try(lambda: self._adapter.currentModel.Extension)
        if ext is not None:
            _flag(
                self._adapter,
                ext,
                "GetPersistReference3",
                "GetObjectByPersistReference3",
            )
        return ext

    def _face_id(self, face: Any) -> str | None:
        ext = self._extension()
        if ext is None:
            return None
        raw = self._try(lambda: ext.GetPersistReference3(face))
        if raw is None:
            return None
        try:
            return encode_face_id(raw)
        except (TypeError, ValueError):
            return None

    def resolve(self, face_id: Any) -> Any:
        """Return the face a ``face_id`` names, or raise ``LookupError``.

        Never returns a different face: live, SolidWorks answers status 1
        (``Invalid``) and ``None`` for a deleted face and for garbage, and
        status 0 with the same face (also after a rebuild) otherwise.
        """
        try:
            raw = decode_face_id(face_id)
        except ValueError as exc:
            raise LookupError(str(exc)) from None
        ext = self._extension()
        if ext is None:
            raise LookupError("No active part to resolve the face_id in.")
        status = byref_int()
        obj = self._try(
            lambda: ext.GetObjectByPersistReference3(byte_array(raw), status)
        )
        code = getattr(status, "value", None)
        if obj is None or code != 0:
            raise LookupError(
                "That face no longer exists in the active part, or the face_id is "
                f"from another part (SolidWorks status {code}). Call list_faces "
                "again for current ids."
            )
        _flag(self._adapter, obj, *_INSPECT_FACE_MEMBERS)
        surface, _kind = self._surface(obj)
        if surface is None or self._area_mm2(obj) is None:
            raise LookupError("The face_id does not name a face of the active part.")
        return obj

    def summary(self, face: Any) -> dict[str, Any]:
        """``face_id``, ``surface`` and ``area_mm2`` of one face (for replies)."""
        _flag(self._adapter, face, *_INSPECT_FACE_MEMBERS)
        _surface, kind = self._surface(face)
        return {
            "face_id": self._face_id(face),
            "surface": kind,
            "area_mm2": self._area_mm2(face),
        }

    def describe_one(self, face_id: str) -> dict[str, Any]:
        """Resolve a ``face_id`` and describe that face (no index/adjacency)."""
        face = self.resolve(face_id)
        surface, kind = self._surface(face)
        entry = self._describe(face, surface, kind, self._area_mm2(face))
        entry["face_id"] = face_id
        return entry


def byref_int() -> Any:
    """A ByRef ``VT_I4`` out-parameter (phase 0: ``pythoncom.Missing`` fails)."""
    import pythoncom
    from win32com.client import VARIANT

    return VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, -1)


def byte_array(raw: bytes) -> Any:
    """A ``VT_ARRAY | VT_UI1`` VARIANT for a byte-array input."""
    import pythoncom
    from win32com.client import VARIANT

    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_UI1, raw)
