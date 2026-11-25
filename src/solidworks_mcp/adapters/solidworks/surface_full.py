"""Surfacing tools from the full surfacing benchmark (``surfacing-full-benchmark-gaps``).

``get_sketch_geometry`` and ``measure_cavity_volume`` read;
``create_ruled_surface`` and ``delete_hole`` build. Findings from
``spikes/surfacing/benchmark/`` (design.md D2-D4, D6):

- ``InsertRuledSurfaceFromEdge2`` builds only with the edges on mark 4 and
  the reference plane on mark 1. It ignores its angle, length and flip
  arguments and takes the type 0-based (2 = tapered), while
  ``IRuledSurfaceFeatureData.Type`` is 1-based (``swRuledSurfaceType_e``).
  Angle and distance are set afterwards with ``ModifyDefinition``, which
  works for this feature; ``180 + angle`` puts the surface on the other side.
- ``IModelDoc2.InsertDeleteHole`` closes the holes whose edges are selected,
  even where a hole crosses a seam between two faces (``untrim`` cannot).
  It returns None but builds a ``DeleteHole`` feature.
- ``IModeler.CreateBodyFromBox3``'s first point is the centre of the box's
  base face, not of the box. ``IBody2.Operations2(15901, ...)`` intersects.
"""

from __future__ import annotations

import math
from typing import Any

from ..base import AdapterResult
from .com_utils import as_list, run_clean
from .surface_extras import SolidWorksSurfaceExtrasMixin, _byref, _mm
from .surface_faces import _array
from .surfacing import _error, _flag, check_names, check_points

# ----------------------------------------------------------------------
# Pure helpers (no COM)
# ----------------------------------------------------------------------

#: ``swRuledSurfaceType_e`` (1-based, as the feature definition stores it).
RULED_TYPES = {
    "tangent_to_surface": 1,
    "normal_to_surface": 2,
    "tapered_to_vector": 3,
    "perpendicular_to_vector": 4,
    "sweep": 5,
}

#: Ruled types that need a reference plane.
RULED_NEEDS_PLANE = {"tapered_to_vector", "perpendicular_to_vector"}

#: ``SelectData.Mark`` for the edges and the reference plane.
RULED_EDGE_MARK = 4
RULED_PLANE_MARK = 1

#: ``swBodyOperationType_e.SWBODYINTERSECT``.
BODY_INTERSECT = 15901

#: Axes a cavity level can be measured along.
CAVITY_AXES = {"x": 0, "y": 1, "z": 2}

#: ``swSketchSegments_e`` kinds.
SEGMENT_KINDS = {
    0: "line",
    1: "arc",
    2: "ellipse",
    3: "spline",
    4: "text",
    5: "parabola",
}


def check_ruled(
    edge_points_mm: Any,
    ruled_type: Any,
    distance_mm: Any,
    reference_plane: Any,
    angle_deg: Any,
) -> str | None:
    """A problem with ``create_ruled_surface``'s arguments."""
    problem = check_points(edge_points_mm, 1, "edge_points_mm")
    if problem:
        return problem
    if ruled_type not in RULED_TYPES:
        return f"ruled_type must be one of {sorted(RULED_TYPES)}"
    if not isinstance(distance_mm, (int, float)) or distance_mm <= 0:
        return "distance_mm must be greater than 0"
    if ruled_type in RULED_NEEDS_PLANE and not reference_plane:
        return f"{ruled_type} needs a reference_plane"
    if not isinstance(angle_deg, (int, float)) or not 0 <= angle_deg < 180:
        return "angle_deg must be from 0 up to (not including) 180"
    return None


def ruled_angle(angle_deg: float, flip: bool) -> float:
    """The angle SOLIDWORKS stores: ``180 + angle`` puts it on the other side."""
    return angle_deg + 180.0 if flip else angle_deg


def check_cavity(level_mm: Any, axis: Any) -> str | None:
    """A problem with ``measure_cavity_volume``'s arguments."""
    if not isinstance(level_mm, (int, float)) or isinstance(level_mm, bool):
        return "level_mm must be a number"
    if axis not in CAVITY_AXES:
        return f"axis must be one of {sorted(CAVITY_AXES)}"
    return None


def below_box(level_mm: float, axis: str, size_m: float = 10.0) -> list[float]:
    """``CreateBodyFromBox3`` data for the half space below ``level_mm``.

    The first point is the centre of the box's base face; the box rises
    ``size_m`` along the axis from ``level - size_m`` to the level.
    """
    base = [0.0, 0.0, 0.0]
    direction = [0.0, 0.0, 0.0]
    index = CAVITY_AXES[axis]
    base[index] = level_mm / 1000.0 - size_m
    direction[index] = 1.0
    return [*base, *direction, size_m, size_m, size_m]


class SolidWorksSurfaceFullMixin(SolidWorksSurfaceExtrasMixin):
    """Full-benchmark tools: sketch geometry, ruled surface, delete hole, cavity volume."""

    # -- get_sketch_geometry ----------------------------------------------

    async def get_sketch_geometry(
        self, sketch_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Read a sketch's plane and segments; see base."""
        problem = check_names([sketch_name], "sketch_name")
        if problem:
            return _error(problem)
        guard = self._sf_require_part("get_sketch_geometry")
        if guard is not None:
            return guard

        def _run() -> dict[str, Any]:
            model = _flag(self.currentModel, "FeatureByName")  # type: ignore[attr-defined]
            feature = self._attempt(lambda: model.FeatureByName(sketch_name))  # type: ignore[attr-defined]
            if feature is None:
                raise LookupError(f"No sketch named {sketch_name!r} in the part")
            _flag(feature, "GetSpecificFeature2")
            sketch = _flag(
                feature.GetSpecificFeature2(),
                "GetSketchSegments",
                "Is3D",
                "GetConstrainedStatus",
            )
            to_part = self._sf_sketch_to_part(sketch)

            def point(p: Any) -> dict[str, list[float]]:
                x, y = float(p.X), float(p.Y)
                return {
                    "sketch_mm": [round(x * 1000.0, 4), round(y * 1000.0, 4)],
                    "part_mm": _mm(to_part(x, y)),
                }

            segments = []
            for index, segment in enumerate(as_list(sketch.GetSketchSegments())):
                segments.append(self._sf_segment(index, segment, point))
            origin = to_part(0.0, 0.0)
            x_end, y_end = to_part(1.0, 0.0), to_part(0.0, 1.0)
            return {
                "sketch": sketch_name,
                "is_3d": bool(self._attempt(lambda: sketch.Is3D(), default=False)),  # type: ignore[attr-defined]
                "fully_defined": self._attempt(
                    lambda: sketch.GetConstrainedStatus() == 3,
                    default=None,  # type: ignore[attr-defined]
                ),
                "plane": {
                    "origin_mm": _mm(origin),
                    "x_axis": [
                        round(a - b, 6) for a, b in zip(x_end, origin, strict=True)
                    ],
                    "y_axis": [
                        round(a - b, 6) for a, b in zip(y_end, origin, strict=True)
                    ],
                },
                "segments": segments,
                "count": len(segments),
            }

        return run_clean(self, "get_sketch_geometry", _run)  # type: ignore[no-any-return]

    def _sf_segment(self, index: int, segment: Any, point: Any) -> dict[str, Any]:
        """One sketch segment as a dict (kind, construction, length, points)."""
        seg = _flag(segment, "GetType", "GetLength")
        kind = SEGMENT_KINDS.get(int(seg.GetType()), "other")
        entry: dict[str, Any] = {
            "index": index,
            "kind": kind,
            "construction": _construction(seg),
            "length_mm": round(float(seg.GetLength()) * 1000.0, 4),
        }
        if kind == "spline":
            _flag(seg, "GetPoints2")
            fit = as_list(seg.GetPoints2())
            entry["fit_points"] = [point(p) for p in fit]
            if fit:
                entry["start"], entry["end"] = point(fit[0]), point(fit[-1])
            return entry
        _flag(seg, "GetStartPoint2", "GetEndPoint2")
        start = self._attempt(lambda: seg.GetStartPoint2())
        end = self._attempt(lambda: seg.GetEndPoint2())
        if start is not None:
            entry["start"] = point(start)
        if end is not None:
            entry["end"] = point(end)
        if kind == "arc":
            _flag(seg, "GetCenterPoint2", "GetRadius")
            entry["center"] = point(seg.GetCenterPoint2())
            entry["radius_mm"] = round(float(seg.GetRadius()) * 1000.0, 4)
        elif kind == "ellipse":
            _flag(seg, "GetCenterPoint2", "GetMajorPoint2", "GetMinorPoint2")
            entry["center"] = point(seg.GetCenterPoint2())
            entry["major_point"] = point(seg.GetMajorPoint2())
            entry["minor_point"] = point(seg.GetMinorPoint2())
        return entry

    # -- create_ruled_surface ---------------------------------------------

    async def create_ruled_surface(
        self,
        edge_points_mm: list[list[float]],
        ruled_type: str,
        distance_mm: float,
        reference_plane: str | None = None,
        angle_deg: float = 0.0,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a ruled surface from model edges; see base."""
        problem = check_ruled(
            edge_points_mm, ruled_type, distance_mm, reference_plane, angle_deg
        )
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            for point in edge_points_mm:
                edge = self._sf_pick(model, "edge", point)
                self._sf_select_entity(model, edge, RULED_EDGE_MARK)
            if reference_plane:
                self._sf_select_feature(model, reference_plane, RULED_PLANE_MARK)
            manager = _flag(model.FeatureManager, "InsertRuledSurfaceFromEdge2")
            feature = manager.InsertRuledSurfaceFromEdge2(
                RULED_TYPES[ruled_type] - 1,  # the insert call is 0-based
                distance_mm / 1000.0,
                False,
                False,
                False,
                math.radians(angle_deg),
                False,
                0.0,
                0.0,
                0.0,
                False,
            )
            if feature is not None:
                self._sf_set_ruled(
                    model, feature, ruled_type, distance_mm, angle_deg, flip
                )
            return f"{len(edge_points_mm)} edge(s), {ruled_type}"

        return self._sf_build("create_ruled_surface", "ruled surface", _act)

    def _sf_set_ruled(
        self,
        model: Any,
        feature: Any,
        ruled_type: str,
        distance_mm: float,
        angle_deg: float,
        flip: bool,
    ) -> None:
        """Set type, distance and angle through the definition (the insert ignores them)."""
        from .features import _null_callout

        feat = _flag(feature, "GetDefinition", "ModifyDefinition")
        data = _flag(feat.GetDefinition(), "AccessSelections")
        data.AccessSelections(model, _null_callout())
        data.Type = RULED_TYPES[ruled_type]
        data.Distance = distance_mm / 1000.0
        data.Angle = math.radians(ruled_angle(angle_deg, flip))
        if not feat.ModifyDefinition(data, model, _null_callout()):
            raise RuntimeError(
                "SOLIDWORKS refused the ruled surface's angle and distance"
            )

    # -- delete_hole --------------------------------------------------------

    async def delete_hole(
        self, edge_points_mm: list[list[float]]
    ) -> AdapterResult[dict[str, Any]]:
        """Close holes in a surface body; see base."""
        problem = check_points(edge_points_mm, 1, "edge_points_mm")
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            for point in edge_points_mm:
                edge = self._sf_pick(model, "edge", point)
                self._sf_select_entity(model, edge, 0)
            _flag(model, "InsertDeleteHole").InsertDeleteHole()
            return f"{len(edge_points_mm)} hole edge(s)"

        return self._sf_build("delete_hole", "delete hole", _act)

    # -- measure_cavity_volume ----------------------------------------------

    async def measure_cavity_volume(
        self, level_mm: float, axis: str = "y"
    ) -> AdapterResult[dict[str, Any]]:
        """Measure the inside of a shelled part below and above a level; see base."""
        problem = check_cavity(level_mm, axis)
        if problem:
            return _error(problem)
        guard = self._sf_require_part("measure_cavity_volume")
        if guard is not None:
            return guard

        def _run() -> dict[str, Any]:
            model = _flag(
                self.currentModel,  # type: ignore[attr-defined]
                "ForceRebuild3",
                "GetBodies2",
                "ClearSelection2",
                "EditSuppress2",
                "EditUnsuppress2",
                "FeatureByName",
            )
            shell = self._sf_only_shell(model)
            modeler = _flag(self.swApp.GetModeler(), "CreateBodyFromBox3")  # type: ignore[attr-defined]

            def volumes() -> tuple[float, float]:
                body = self._sf_one_solid(model)
                box = modeler.CreateBodyFromBox3(_array(below_box(level_mm, axis)))
                copy = _flag(_flag(body, "Copy").Copy(), "Operations2")
                parts = as_list(copy.Operations2(BODY_INTERSECT, box, _byref("int")))
                below = sum(_volume(p) for p in parts if p is not None)
                return _volume(body), below

            shelled, shelled_below = volumes()
            self._sf_suppress(model, shell, True)
            try:
                full, full_below = volumes()
            finally:
                self._sf_suppress(model, shell, False)
            total = full - shelled
            below = full_below - shelled_below
            return {
                "level_mm": level_mm,
                "axis": axis,
                "shell_feature": shell,
                "below_mm3": round(below, 4),
                "above_mm3": round(total - below, 4),
                "total_mm3": round(total, 4),
            }

        return run_clean(self, "measure_cavity_volume", _run)  # type: ignore[no-any-return]

    def _sf_only_shell(self, model: Any) -> str:
        """The name of the part's one Shell feature."""
        shells = [name for name, kind in self._sf_tree(model) if kind == "Shell"]
        if len(shells) != 1:
            raise LookupError(
                f"measure_cavity_volume needs exactly one Shell feature; found {len(shells)}"
            )
        return shells[0]

    def _sf_one_solid(self, model: Any) -> Any:
        bodies = as_list(model.GetBodies2(0, True))
        if len(bodies) != 1:
            raise LookupError(
                f"measure_cavity_volume needs one solid body; found {len(bodies)}"
            )
        return bodies[0]

    def _sf_suppress(self, model: Any, name: str, suppress: bool) -> None:
        feature = _flag(model.FeatureByName(name), "Select2", "IsSuppressed")
        model.ClearSelection2(True)
        feature.Select2(False, 0)
        done = model.EditSuppress2() if suppress else model.EditUnsuppress2()
        model.ForceRebuild3(True)
        model.ClearSelection2(True)
        if not done or bool(feature.IsSuppressed()) != suppress:
            raise RuntimeError(
                f"Could not {'suppress' if suppress else 'unsuppress'} {name!r} "
                "(close any open feature editor in SOLIDWORKS and retry)"
            )


def _construction(segment: Any) -> bool:
    """``ISketchSegment.ConstructionGeometry``: a property that late binding
    may hand back as a method when the interface's methods are flagged."""
    value = segment.ConstructionGeometry
    return bool(value() if callable(value) else value)


def _volume(body: Any) -> float:
    """A body's volume in mm³ (``GetMassProperties`` index 3 is m³)."""
    props = list(_flag(body, "GetMassProperties").GetMassProperties(1.0))
    return float(props[3]) * 1e9
