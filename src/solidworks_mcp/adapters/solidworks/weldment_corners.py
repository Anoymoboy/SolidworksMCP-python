"""Weldment corners and checks: plane trims, many-member miters, body mass, sketch lengths.

Call sequences come from ``spikes/weldments/probe_plane_cut.py`` and
``probe_benchmark_frame.py`` on SOLIDWORKS 2025
(``openspec/changes/archive/2026-11-13-weldment-benchmark-gaps/design.md`` D3-D6):

- A plane through a point, normal to a direction: a helper 3D sketch line
  along the direction, then ``InsertRefPlane(2, 0, 4, 0, 0, 0)`` with the
  line under mark 0 and its start point under mark 1 (perpendicular,
  coincident). The helper sketch and the plane are hidden.
- ``IFeatureManager.InsertCutSurface(flip, 0, True, False, bodies, error)``
  with the plane selected cuts only ``bodies``; ``flip`` false keeps the side
  the helper line points to.
- ``IFeatureManager.InsertMoveFace3(0, False, 0, d, None, None, 0, d)``, the
  face selected under mark 1, offsets a member's end face by ``d`` metres
  (mark 0 builds nothing).
- ``IMassProperty2.SelectedItems`` + ``Recalculate()`` measures chosen bodies.
- The API's Trim/Extend end trim changes no member, hence the plane trim
  (design D3).
"""

from __future__ import annotations

import math
from typing import Any, cast

from ..base import AdapterResult, AdapterResultStatus
from .weldments import PICK_TOLERANCE_MM, _dispatch_array, _flag

# Points closer than this (mm) are the same corner.
CORNER_TOLERANCE_MM = 1e-3
# swSketchSegments_e.
SEGMENT_TYPES = {
    0: "line",
    1: "arc",
    2: "ellipse",
    3: "spline",
    4: "text",
    5: "parabola",
}
# swRefPlaneReferenceConstraints_e: perpendicular, coincident.
_PERPENDICULAR = 2
_COINCIDENT = 4


def _error(message: str) -> AdapterResult[Any]:
    return AdapterResult(status=AdapterResultStatus.ERROR, error=message)


def _out_long() -> Any:
    """A by-reference ``long`` for a COM out parameter."""
    import pythoncom
    import win32com.client as win32com_client

    return win32com_client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)


# ----------------------------------------------------------------------
# Pure helpers (no COM)
# ----------------------------------------------------------------------


def unit(vector: list[float] | tuple[float, ...]) -> list[float]:
    """``vector`` scaled to length 1.

    Raises:
        ValueError: The vector has no length.
    """
    length = math.hypot(*vector)
    if length < 1e-12:
        raise ValueError("A direction needs length; [0, 0, 0] has none")
    return [float(v) / length for v in vector]


def _is_point(value: Any) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 3


def check_plane_trim(
    member_points_mm: list[list[float]],
    face_point_mm: list[float] | None,
    point_mm: list[float] | None,
    normal: list[float] | None,
) -> str | None:
    """Return a problem with a plane trim's inputs, or ``None``."""
    if not member_points_mm:
        return "member_points_mm needs a point on each member to cut"
    if any(not _is_point(p) for p in member_points_mm):
        return "Each point in member_points_mm needs x, y and z (mm)"
    by_face = face_point_mm is not None
    by_point = point_mm is not None or normal is not None
    if by_face == by_point:
        return (
            "Give the plane either as face_point_mm (a point on a flat member "
            "face) or as point_mm and normal, not both"
        )
    if by_face:
        return (
            None
            if _is_point(face_point_mm)
            else "face_point_mm must be [x, y, z] in mm"
        )
    if not _is_point(point_mm) or not _is_point(normal):
        return "point_mm and normal must both be [x, y, z]"
    if math.hypot(*cast(list[float], normal)) < 1e-12:
        return "normal must not be [0, 0, 0]"
    return None


def plane_crosses(
    corners_mm: list[list[float]], point_mm: list[float], normal: list[float]
) -> bool:
    """True when the points lie on both sides of the plane (by more than 1 µm)."""
    n = unit(normal)
    sides = [sum((c[i] - point_mm[i]) * n[i] for i in range(3)) for c in corners_mm]
    return max(sides) > 1e-3 and min(sides) < -1e-3


def box_corners(box_mm: list[float]) -> list[list[float]]:
    """The eight corners of ``[x0, y0, z0, x1, y1, z1]``."""
    x0, y0, z0, x1, y1, z1 = box_mm
    return [[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]


def corner_of(
    ends: dict[str, tuple[tuple[float, ...], tuple[float, ...]]],
) -> tuple[list[float], dict[str, list[float]]]:
    """The end point every segment shares, and each segment's other end.

    Raises:
        ValueError: The segments do not all share one end point.
    """
    names = list(ends)
    first_start, first_end = ends[names[0]]
    for candidate in (first_start, first_end):
        far: dict[str, list[float]] = {}
        for name in names:
            start, end = ends[name]
            if math.dist(start, candidate) <= CORNER_TOLERANCE_MM:
                far[name] = list(end)
            elif math.dist(end, candidate) <= CORNER_TOLERANCE_MM:
                far[name] = list(start)
            else:
                break
        else:
            return list(candidate), far
    raise ValueError(
        f"{', '.join(names)} do not all share one end point; miter_corner "
        "joins segments that meet at a corner"
    )


def bisector_normal(u_i: list[float], u_j: list[float]) -> list[float]:
    """Normal of the plane bisecting two members, pointing to member ``i``.

    ``u_i`` and ``u_j`` are unit directions from the corner along each member.

    Raises:
        ValueError: The members run the same way from the corner.
    """
    diff = [u_i[k] - u_j[k] for k in range(3)]
    if math.hypot(*diff) < 1e-9:
        raise ValueError(
            "Two members run the same way from the corner; they cannot be mitred"
        )
    return unit(diff)


def extension_mm(face_box_mm: list[float], corner_mm: list[float]) -> float:
    """How far to move a member's end face so it passes every bisector plane.

    The distance from the face to the corner plus twice the face's size.
    The extra length is cut off again by the bisector planes.
    """
    centre = [(face_box_mm[i] + face_box_mm[i + 3]) / 2 for i in range(3)]
    size = math.dist(face_box_mm[:3], face_box_mm[3:])
    return round(math.dist(centre, corner_mm) + 2 * size, 3)


def offset_point(
    point_mm: list[float], normal: list[float], distance_mm: float
) -> list[float]:
    """``point_mm`` moved ``distance_mm`` along ``normal``."""
    n = unit(normal)
    return [point_mm[i] + distance_mm * n[i] for i in range(3)]


def _dot(a: list[float], b: list[float]) -> float:
    return sum(a[i] * b[i] for i in range(3))


def end_cut_depth(
    end_face_boxes_mm: list[list[float]],
    origin_mm: list[float],
    inward: list[float],
    margin_mm: float = 0.01,
) -> float:
    """How far in from ``origin_mm`` a square cut clears a member's angled end.

    ``inward`` points from the end into the member. The cut goes past the
    farthest corner of every end face's box, so the cut face is a full
    square end; Move Face rebuilds the material it removes.
    """
    d = unit(inward)
    deepest = max(
        _dot([c[i] - origin_mm[i] for i in range(3)], d)
        for box in end_face_boxes_mm
        for c in box_corners(box)
    )
    return round(deepest + margin_mm, 6)


def end_faces_at(
    faces: list[tuple[list[float], list[float]]],
    origin_mm: list[float],
    inward: list[float],
) -> list[int]:
    """Which planar faces close the member's end nearest ``origin_mm``.

    ``faces`` holds each planar face's (outward normal, box). A straight
    member's side faces run along its axis; every other planar face closes
    one of its two ends. Those whose centre lies in the nearer half are this
    end's.
    """
    d = unit(inward)
    ends = []
    for index, (normal, box) in enumerate(faces):
        if abs(_dot(unit(normal), d)) < 1e-3:
            continue
        centre = [(box[i] + box[i + 3]) / 2 for i in range(3)]
        ends.append((index, _dot([centre[i] - origin_mm[i] for i in range(3)], d)))
    if not ends:
        return []
    middle = (min(t for _i, t in ends) + max(t for _i, t in ends)) / 2
    if all(t == ends[0][1] for _i, t in ends):
        return [i for i, _t in ends]
    return [i for i, t in ends if t < middle]


def member_axis(
    line_edges_mm: list[tuple[list[float], list[float]]],
    planar_normals: list[list[float]],
) -> list[float]:
    """A member's axis: its longest straight edge, else a planar face normal.

    A tube or bar has straight edges along its length; a round pipe has
    none, but its end faces are planar with the axis as their normal.

    Raises:
        ValueError: Neither is available.
    """
    if line_edges_mm:
        start, end = max(line_edges_mm, key=lambda e: math.dist(e[0], e[1]))
        return unit([end[i] - start[i] for i in range(3)])
    if planar_normals:
        return unit(planar_normals[0])
    raise ValueError(
        "Cannot tell the member's axis: it has no straight edge or flat end"
    )


def extension_to_plane(
    face_box_mm: list[float],
    axis: list[float],
    plane_point_mm: list[float],
    keep_normal: list[float],
    margin_mm: float = 1.0,
) -> float:
    """How far to push an end face along ``axis`` so it clears the cut plane.

    ``keep_normal`` points to the kept side; ``axis`` must point across the
    plane, against it. Every corner of the face's box ends up past the plane.

    Raises:
        ValueError: The axis runs along the plane or away from it.
    """
    a, n = unit(axis), unit(keep_normal)
    toward = -_dot(a, n)
    if toward < 1e-6:
        raise ValueError(
            "The member runs along the plane or away from it, so it cannot be "
            "extended to it"
        )
    farthest = max(
        _dot([c[i] - plane_point_mm[i] for i in range(3)], n) / toward
        for c in box_corners(face_box_mm)
    )
    return round(max(farthest, 0.0) + margin_mm, 6)


def check_gap(gap_mm: float | None) -> str | None:
    """Return a problem with a gap, or ``None``."""
    if gap_mm is not None and (not math.isfinite(gap_mm) or gap_mm < 0):
        return "gap_mm must be zero or more (mm)"
    return None


def check_corner_segments(sketch_name: str, segments: list[str]) -> str | None:
    """Return a problem with a corner's segment list, or ``None``."""
    if not sketch_name:
        return "sketch_name is required: the sketch the members were built on"
    if len(segments) < 2:
        return "segments needs two or more segment names that meet at the corner"
    if len(set(segments)) != len(segments):
        return "segments lists a name more than once"
    return None


def mass_row(
    name: str, mass_kg: float, volume_m3: float, centre_m: list[float]
) -> dict[str, Any]:
    """One body's (or a total's) mass properties in the tool's units."""
    return {
        "name": name,
        "mass_kg": round(float(mass_kg), 9),
        "mass_g": round(float(mass_kg) * 1000.0, 4),
        "volume_mm3": round(float(volume_m3) * 1e9, 4),
        "center_of_mass_mm": [round(float(c) * 1000.0, 4) for c in centre_m],
    }


def length_summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Totals over sketch segments (``length_mm``, ``construction``)."""
    total = sum(r["length_mm"] for r in rows)
    real = sum(r["length_mm"] for r in rows if not r["construction"])
    return {
        "segments": rows,
        "segment_count": len(rows),
        "total_length_mm": round(total, 6),
        "total_without_construction_mm": round(real, 6),
    }


# ----------------------------------------------------------------------
# Adapter mixin
# ----------------------------------------------------------------------


class SolidWorksWeldmentCornerMixin:
    """Plane trims, many-member miters, body mass and sketch lengths."""

    currentModel: Any
    _attempt: Any

    # -- COM helpers ----------------------------------------------------

    def _wc_box(self, entity: Any, getter: str = "GetBodyBox") -> list[float]:
        box = _flag(entity, getter)
        return [float(v) * 1000.0 for v in getattr(box, getter)()]

    def _wc_volume(self, body: Any) -> float:
        props = _flag(body, "GetMassProperties").GetMassProperties(1.0)
        return round(float(props[3]) * 1e9, 4)

    def _wc_pick(self) -> Any:
        from .features import _BodyEntityPicker

        return _BodyEntityPicker(self)

    def _wc_body_at(self, point_mm: list[float]) -> Any:
        """The body a point (mm) lies on, within the pick tolerance."""
        target = tuple(float(v) / 1000.0 for v in point_mm)
        nearest = self._wc_pick().nearest("GetFaces", target)
        if nearest is None or nearest[1] * 1000.0 > PICK_TOLERANCE_MM:
            where = ", ".join(f"{v:g}" for v in point_mm)
            raise LookupError(
                f"No body face passes through ({where}) mm; give a point on a "
                "face of the body (list_faces lists them)"
            )
        return _flag(nearest[0], "GetBody").GetBody()

    def _wc_body_near(self, point_mm: list[float]) -> Any:
        """The body with a face nearest the point (a member's centre line)."""
        target = tuple(float(v) / 1000.0 for v in point_mm)
        nearest = self._wc_pick().nearest("GetFaces", target)
        if nearest is None:
            raise LookupError("The part has no bodies")
        return _flag(nearest[0], "GetBody").GetBody()

    def _wc_plane(self, point_mm: list[float], normal: list[float]) -> Any:
        """A hidden reference plane through ``point_mm`` normal to ``normal``.

        The helper 3D sketch line runs from the point along the normal, so
        the side the normal points to is the side a cut keeps (flip false).
        """
        model = _flag(
            self.currentModel,
            "ClearSelection2",
            "Insert3DSketch2",
            "GetActiveSketch2",
            "BlankRefGeom",
            "BlankSketch",
        )
        if self._attempt(lambda: model.GetActiveSketch2()) is not None:
            raise RuntimeError("A sketch is open; close it with exit_sketch first")
        n = unit(normal)
        far = [point_mm[i] + 100.0 * n[i] for i in range(3)]
        model.ClearSelection2(True)
        model.Insert3DSketch2(True)
        manager = _flag(model.SketchManager, "CreateLine")
        manager.AddToDB = True
        try:
            line = manager.CreateLine(*(v / 1000.0 for v in (*point_mm, *far)))
        finally:
            manager.AddToDB = False
            model.Insert3DSketch2(True)
        if line is None:
            raise RuntimeError("SOLIDWORKS did not draw the plane's helper line")
        helper = self._sm_latest("3DProfileFeature")  # type: ignore[attr-defined]
        picker = self._wc_pick()
        model.ClearSelection2(True)
        picker.select(line, False, 0)
        picker.select(_flag(line, "GetStartPoint2").GetStartPoint2(), True, 1)
        manager = _flag(model.FeatureManager, "InsertRefPlane")
        made = manager.InsertRefPlane(_PERPENDICULAR, 0, _COINCIDENT, 0, 0, 0)
        if made is None:
            raise RuntimeError("SOLIDWORKS could not make the cutting plane")
        plane = self._sm_latest("RefPlane")  # type: ignore[attr-defined]
        for feature, hide in ((plane, model.BlankRefGeom), (helper, model.BlankSketch)):
            model.ClearSelection2(True)
            if self._attempt(lambda f=feature: _flag(f, "Select2").Select2(False, 0)):
                self._attempt(hide)
        model.ClearSelection2(True)
        return plane

    def _wc_cut(self, plane: Any, bodies: list[Any], flip: bool) -> str:
        """Cut ``bodies`` with ``plane``; returns the feature name."""
        model = _flag(self.currentModel, "ClearSelection2")
        model.ClearSelection2(True)
        _flag(plane, "Select2").Select2(False, 0)
        error = _out_long()
        manager = _flag(model.FeatureManager, "InsertCutSurface")
        feature = manager.InsertCutSurface(
            flip, 0, True, False, _dispatch_array(bodies), error
        )
        model.ClearSelection2(True)
        if feature is None:
            raise RuntimeError(
                f"SOLIDWORKS made no cut (error {getattr(error, 'value', error)}); "
                "check the plane crosses the members"
            )
        return str(feature.Name)

    def _wc_end_face(
        self, body: Any, corner_mm: list[float], direction: list[float]
    ) -> Any:
        """The flat face of ``body`` nearest the corner whose normal runs along ``direction``."""
        best: tuple[float, Any] | None = None
        for face in self._attempt(lambda: _flag(body, "GetFaces").GetFaces()) or ():
            face = _flag(face, "GetSurface", "GetBox", "Normal")
            surface = self._attempt(lambda f=face: _flag(f.GetSurface(), "IsPlane"))
            if surface is None or not self._attempt(lambda s=surface: s.IsPlane()):
                continue
            raw = self._attempt(lambda f=face: f.Normal)
            normal = raw() if callable(raw) else raw
            if normal is None:
                continue
            along = sum(float(normal[i]) * direction[i] for i in range(3))
            if abs(abs(along) - 1.0) > 1e-6:
                continue
            box = self._wc_box(face, "GetBox")
            centre = [(box[i] + box[i + 3]) / 2 for i in range(3)]
            distance = math.dist(centre, corner_mm)
            if best is None or distance < best[0]:
                best = (distance, face)
        if best is None:
            raise LookupError(
                "A member has no flat end face square to its segment at the "
                "corner (was its end already cut at an angle?)"
            )
        return best[1]

    def _wc_planar_faces(self, body: Any) -> list[tuple[Any, list[float], list[float]]]:
        """Each planar face of ``body``: (face, outward normal, box in mm)."""
        out = []
        for face in self._attempt(lambda: _flag(body, "GetFaces").GetFaces()) or ():
            face = _flag(face, "GetSurface", "GetBox", "Normal")
            surface = self._attempt(lambda f=face: _flag(f.GetSurface(), "IsPlane"))
            if surface is None or not self._attempt(lambda s=surface: s.IsPlane()):
                continue
            raw = self._attempt(lambda f=face: f.Normal)
            normal = raw() if callable(raw) else raw
            if normal is None:
                continue
            out.append(
                (face, [float(v) for v in normal][:3], self._wc_box(face, "GetBox"))
            )
        return out

    def _wc_line_edges(self, body: Any) -> list[tuple[list[float], list[float]]]:
        """The end points (mm) of every straight edge of ``body``."""
        out = []
        for edge in self._attempt(lambda: _flag(body, "GetEdges").GetEdges()) or ():
            edge = _flag(edge, "GetCurve", "GetStartVertex", "GetEndVertex")
            curve = self._attempt(lambda e=edge: _flag(e.GetCurve(), "IsLine"))
            if curve is None or not self._attempt(lambda c=curve: c.IsLine()):
                continue
            ends = [
                self._attempt(
                    lambda v=getter, e=edge: list(
                        _flag(getattr(e, v)(), "GetPoint").GetPoint()
                    )[:3]
                )
                for getter in ("GetStartVertex", "GetEndVertex")
            ]
            if all(e is not None for e in ends):
                out.append(
                    (
                        [float(v) * 1000.0 for v in ends[0]],
                        [float(v) * 1000.0 for v in ends[1]],
                    )
                )
        return out

    def _wc_square_end(
        self, body: Any, origin_mm: list[float], inward: list[float]
    ) -> str:
        """Cut a member's angled end square, just inside its deepest point.

        The cut keeps the member's far side; the square face it leaves can
        then be extended with Move Face. Returns the cut's feature name.
        """
        faces = self._wc_planar_faces(body)
        ends = end_faces_at([(n, b) for _f, n, b in faces], origin_mm, inward)
        if not ends:
            raise LookupError(
                "A member's end at the corner has no flat face to square off"
            )
        depth = end_cut_depth([faces[i][2] for i in ends], origin_mm, inward)
        plane = self._wc_plane(offset_point(origin_mm, inward, depth), inward)
        return self._wc_cut(plane, [body], False)

    def _wc_extend_to_plane(
        self, point_mm: list[float], plane_mm: list[float], keep: list[float]
    ) -> list[str]:
        """Lengthen the member at ``point_mm`` so its end passes the cut plane.

        The end facing the plane is squared off first if it is cut at an
        angle. Returns the features made (a squaring cut, a Move Face).
        """
        body = self._wc_body_at(point_mm)
        faces = self._wc_planar_faces(body)
        axis = member_axis(self._wc_line_edges(body), [n for _f, n, _b in faces])
        # Point the axis across the plane, from the kept side to the other.
        if _dot(axis, unit(keep)) > 0:
            axis = [-v for v in axis]
        made: list[str] = []
        square = [
            (face, box)
            for face, normal, box in faces
            if _dot(unit(normal), axis) > 1 - 1e-6
        ]
        if not square:
            made.append(self._wc_square_end(body, plane_mm, [-v for v in axis]))
            body = self._wc_body_at(point_mm)
            square = [
                (face, box)
                for face, normal, box in self._wc_planar_faces(body)
                if _dot(unit(normal), axis) > 1 - 1e-6
            ]
        face, box = max(square, key=lambda fb: _dot(fb[1][:3], axis))
        made.append(
            self._wc_extend(face, extension_to_plane(box, axis, plane_mm, keep))
        )
        return made

    def _wc_extend(self, face: Any, distance_mm: float) -> str:
        """Move a member's end face outward by ``distance_mm`` (Move Face)."""
        model = _flag(self.currentModel, "ClearSelection2")
        model.ClearSelection2(True)
        self._wc_pick().select(face, False, 1)
        manager = _flag(model.FeatureManager, "InsertMoveFace3")
        metres = distance_mm / 1000.0
        feature = manager.InsertMoveFace3(0, False, 0.0, metres, None, None, 0, metres)
        model.ClearSelection2(True)
        if feature is None:
            raise RuntimeError("SOLIDWORKS could not extend a member to the corner")
        return str(feature.Name)

    def _wc_shape(self) -> dict[str, Any]:
        return self._wm_shape()  # type: ignore[attr-defined,no-any-return]

    # -- tools ----------------------------------------------------------

    async def trim_members_to_plane(
        self,
        member_points_mm: list[list[float]],
        face_point_mm: list[float] | None = None,
        point_mm: list[float] | None = None,
        normal: list[float] | None = None,
        extend: bool = False,
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Cut members flat at a plane; see base."""
        guard = self._wm_require_part("trim_members_to_plane")  # type: ignore[attr-defined]
        if guard is not None:
            return cast("AdapterResult[dict[str, Any]]", guard)
        problem = check_plane_trim(
            member_points_mm, face_point_mm, point_mm, normal
        ) or check_gap(gap_mm)
        if problem:
            return _error(problem)

        def _trim() -> dict[str, Any]:
            self._wm_require_weldment()  # type: ignore[attr-defined]
            if face_point_mm is not None:
                face = self._wm_face(face_point_mm)  # type: ignore[attr-defined]
                face = _flag(face, "GetSurface", "Normal")
                if not _flag(face.GetSurface(), "IsPlane").IsPlane():
                    raise ValueError(
                        "The face at face_point_mm is curved; trim to a flat face "
                        "or give point_mm and normal"
                    )
                raw = face.Normal
                at, towards = list(face_point_mm), list(raw() if callable(raw) else raw)
            else:
                at, towards = (
                    list(cast(list[float], point_mm)),
                    list(cast(list[float], normal)),
                )
            at = offset_point(at, towards, gap_mm or 0.0)
            volume_before = self._sm_volume()  # type: ignore[attr-defined]
            extended: list[str] = []
            if extend:
                for point in member_points_mm:
                    extended += self._wc_extend_to_plane(point, at, towards)
            for point in member_points_mm:
                box = self._wc_box(self._wc_body_at(point))
                if not plane_crosses(box_corners(box), at, towards):
                    where = ", ".join(f"{v:g}" for v in point)
                    raise ValueError(
                        f"The plane does not cross the member at ({where}) mm, "
                        "so there is nothing to cut"
                        + (
                            ""
                            if extend
                            else "; extend: true reaches a plane past its end"
                        )
                    )
            plane = self._wc_plane(at, towards)
            bodies = [self._wc_body_at(p) for p in member_points_mm]
            feature = self._wc_cut(plane, bodies, False)
            return {
                "feature": feature,
                "plane": str(plane.Name),
                "plane_point_mm": [round(v, 6) for v in at],
                "kept_side_normal": [round(v, 6) for v in unit(towards)],
                "gap_mm": gap_mm or 0.0,
                "extended": extended,
                "members_cut": len(bodies),
                "volume_before_mm3": volume_before,
                **self._wc_shape(),
            }

        return await self._wm_with_members(  # type: ignore[attr-defined,no-any-return]
            self._handle_com_operation("trim_members_to_plane", _trim)  # type: ignore[attr-defined]
        )

    async def miter_corner(
        self, sketch_name: str, segments: list[str], gap_mm: float = 0.0
    ) -> AdapterResult[dict[str, Any]]:
        """Join members meeting at a sketch point in one mitred corner; see base."""
        guard = self._wm_require_part("miter_corner")  # type: ignore[attr-defined]
        if guard is not None:
            return cast("AdapterResult[dict[str, Any]]", guard)
        problem = check_corner_segments(sketch_name, segments) or check_gap(gap_mm)
        if problem:
            return _error(problem)

        def _miter() -> dict[str, Any]:
            self._wm_require_weldment()  # type: ignore[attr-defined]
            found = self._wm_segments(sketch_name)  # type: ignore[attr-defined]
            missing = [n for n in segments if n not in found]
            if missing:
                raise LookupError(
                    f"{', '.join(repr(n) for n in missing)} is not a segment of "
                    f"{sketch_name!r}; it has: {', '.join(found)}"
                )
            ends = {}
            for name in segments:
                kind = self._attempt(
                    lambda n=name: _flag(found[n], "GetType").GetType()
                )
                pair = self._wm_endpoints(found[name])  # type: ignore[attr-defined]
                if pair is None or (kind is not None and int(kind) != 0):
                    raise ValueError(
                        f"{name!r} is not a straight segment; miter_corner joins lines"
                    )
                ends[name] = pair
            corner, far = corner_of(ends)
            directions = {
                n: unit([far[n][i] - corner[i] for i in range(3)]) for n in segments
            }
            middles = {
                n: [(far[n][i] + corner[i]) / 2 for i in range(3)] for n in segments
            }
            volume_before = self._sm_volume()  # type: ignore[attr-defined]
            before = {
                n: self._wc_volume(self._wc_body_near(middles[n])) for n in segments
            }
            features: list[str] = []
            squared: list[str] = []
            for name in segments:
                body = self._wc_body_near(middles[name])
                try:
                    face = self._wc_end_face(body, corner, directions[name])
                except LookupError:
                    # The end was already cut at an angle (a group's miter or
                    # butt): square it off, then extend it like any other.
                    features.append(self._wc_square_end(body, corner, directions[name]))
                    squared.append(name)
                    body = self._wc_body_near(middles[name])
                    face = self._wc_end_face(body, corner, directions[name])
                features.append(
                    self._wc_extend(
                        face, extension_mm(self._wc_box(face, "GetBox"), corner)
                    )
                )
            half_gap = (gap_mm or 0.0) / 2.0
            for i, first in enumerate(segments):
                for second in segments[i + 1 :]:
                    normal = bisector_normal(directions[first], directions[second])
                    first_plane = self._wc_plane(
                        offset_point(corner, normal, half_gap), normal
                    )
                    second_plane = (
                        first_plane
                        if not half_gap
                        else self._wc_plane(
                            offset_point(corner, normal, -half_gap), normal
                        )
                    )
                    features.append(
                        self._wc_cut(
                            first_plane, [self._wc_body_near(middles[first])], False
                        )
                    )
                    features.append(
                        self._wc_cut(
                            second_plane, [self._wc_body_near(middles[second])], True
                        )
                    )
            members = [
                {
                    "segment": n,
                    "volume_before_mm3": before[n],
                    "volume_mm3": self._wc_volume(self._wc_body_near(middles[n])),
                }
                for n in segments
            ]
            return {
                "corner_mm": [round(v, 6) for v in corner],
                "corner_members": members,
                "gap_mm": gap_mm or 0.0,
                "squared_off": squared,
                "features": features,
                "volume_before_mm3": volume_before,
                **self._wc_shape(),
            }

        return await self._wm_with_members(  # type: ignore[attr-defined,no-any-return]
            self._handle_com_operation("miter_corner", _miter)  # type: ignore[attr-defined]
        )

    def _wc_mass(self, bodies: list[Any]) -> Any:
        extension = _flag(self.currentModel.Extension, "CreateMassProperty2")
        props = _flag(extension.CreateMassProperty2(), "Recalculate")
        props.SelectedItems = _dispatch_array(bodies)
        props.Recalculate()
        return props

    async def get_body_mass_properties(
        self, body_points_mm: list[list[float]] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mass, volume and centre of mass of chosen bodies; see base."""
        guard = self._wm_require_part("get_body_mass_properties")  # type: ignore[attr-defined]
        if guard is not None:
            return cast("AdapterResult[dict[str, Any]]", guard)
        if body_points_mm is not None and any(not _is_point(p) for p in body_points_mm):
            return _error("Each point in body_points_mm needs x, y and z (mm)")

        def _measure() -> dict[str, Any]:
            model = _flag(self.currentModel, "GetBodies2", "ForceRebuild3")
            self._attempt(lambda: model.ForceRebuild3(True))
            if body_points_mm:
                bodies = [self._wc_body_at(p) for p in body_points_mm]
            else:
                bodies = list(self._attempt(lambda: model.GetBodies2(0, True)) or ())
            if not bodies:
                raise LookupError("The part has no solid bodies to measure")
            rows = []
            try:
                for body in bodies:
                    props = self._wc_mass([body])
                    rows.append(
                        mass_row(
                            str(self._attempt(lambda b=body: b.Name) or ""),
                            props.Mass,
                            props.Volume,
                            list(props.CenterOfMass),
                        )
                    )
                total = self._wc_mass(bodies)
                return {
                    "bodies": rows,
                    "total": mass_row(
                        "total", total.Mass, total.Volume, list(total.CenterOfMass)
                    ),
                }
            finally:
                # SOLIDWORKS keeps the last SelectedItems for later mass
                # readings (com-api-pitfalls #75): leave it on every body.
                everything = self._attempt(lambda: model.GetBodies2(0, True))
                if everything:
                    self._attempt(lambda: self._wc_mass(list(everything)))

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("get_body_mass_properties", _measure),  # type: ignore[attr-defined]
        )

    async def get_sketch_lengths(
        self, sketch_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Every segment's length in a sketch, and the totals; see base."""
        guard = self._wm_require_part("get_sketch_lengths")  # type: ignore[attr-defined]
        if guard is not None:
            return cast("AdapterResult[dict[str, Any]]", guard)

        def _read() -> dict[str, Any]:
            rows = []
            for name, segment in self._wm_segments(sketch_name).items():  # type: ignore[attr-defined]
                segment = _flag(segment, "GetLength", "GetType")
                kind = self._attempt(lambda s=segment: s.GetType())
                rows.append(
                    {
                        "name": name,
                        "type": SEGMENT_TYPES.get(int(kind), "other")
                        if kind is not None
                        else "other",
                        "length_mm": round(float(segment.GetLength()) * 1000.0, 6),
                        "construction": bool(
                            self._attempt(lambda s=segment: s.ConstructionGeometry)
                        ),
                    }
                )
            return {"sketch": sketch_name, **length_summary(rows)}

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("get_sketch_lengths", _read),  # type: ignore[attr-defined]
        )
