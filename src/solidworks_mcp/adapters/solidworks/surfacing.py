"""Surfacing, phase 1: surfaces built from sketches, 3D curves, surface bodies.

Every surface tool snapshots the feature tree first and reports the feature
that appeared, because several of these calls build their feature and still
return ``None`` (``FeatureExtruRefSurface3``, ``InsertLoftRefSurface2``,
``InsertNetBlend``). A call that adds nothing raises with the selection it
used. Selection marks and argument lists come from the probes in
``spikes/surfacing/`` (see the ``add-surfacing`` change's design.md, D1-D9).

Units: inputs in millimetres and degrees, SOLIDWORKS takes metres and radians.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any, cast

from ..base import AdapterResult, AdapterResultStatus
from .com_utils import as_list, run_clean

# ----------------------------------------------------------------------
# Pure helpers (no COM)
# ----------------------------------------------------------------------

#: How close (mm) a point must be to a face or edge to pick it.
PICK_TOLERANCE_MM = 0.01

#: ``swEndConditions_e`` values a surface extrude takes.
EXTRUDE_END_CONDITIONS = {"blind": 0, "mid_plane": 6}

#: ``swHelixDefinedBy_e``: which two of height / pitch / revolutions are given.
HELIX_DEFINED_BY = {
    "pitch_and_revolutions": 0,
    "height_and_revolutions": 1,
    "height_and_pitch": 2,
}


def _error(message: str) -> AdapterResult[Any]:
    return AdapterResult(status=AdapterResultStatus.ERROR, error=message)


def _flag(obj: Any, *names: str) -> Any:
    """Flag the named members as methods (late binding) and return ``obj``."""
    if obj is not None:
        from .. import sw_type_info

        sw_type_info.flag_members(obj, *names)
    return obj


def _number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def check_point(point: Any, label: str) -> str | None:
    """A problem with one ``[x, y, z]`` point (mm), or ``None``."""
    if (
        not isinstance(point, (list, tuple))
        or len(point) != 3
        or not all(_number(v) for v in point)
    ):
        return f"{label} must be [x, y, z] in mm, got {point!r}"
    return None


def check_points(points: Any, minimum: int, what: str) -> str | None:
    """A problem with a list of points, or ``None``.

    Needs at least ``minimum`` points, each ``[x, y, z]``, and no two
    neighbours in the same place.
    """
    if not isinstance(points, (list, tuple)) or len(points) < minimum:
        return f"{what} needs at least {minimum} points"
    for index, point in enumerate(points):
        problem = check_point(point, f"{what} point {index + 1}")
        if problem:
            return problem
    for index in range(1, len(points)):
        if math.dist(points[index - 1], points[index]) < 1e-6:
            return f"{what} points {index} and {index + 1} are the same point"
    return None


def check_positive(value: Any, name: str) -> str | None:
    """A problem unless ``value`` is a finite number above zero."""
    if not _number(value) or value <= 0:
        return f"{name} must be a number above 0, got {value!r}"
    return None


#: End conditions a boundary surface curve can name. Only ``none`` can be
#: built through the API (design.md D1); the rest need the SOLIDWORKS GUI.
BOUNDARY_END_CONDITIONS = (
    "none",
    "direction_vector",
    "normal_to_profile",
    "tangency_to_face",
    "curvature_to_face",
)


def _solid_volume(bodies: list[dict[str, Any]]) -> float:
    if any(body["volume_mm3"] is None for body in bodies):
        raise RuntimeError("Could not measure boundary feature solid volume")
    return math.fsum(body["volume_mm3"] for body in bodies)


def check_boundary(direction1: Any, direction2: Any, end_conditions: Any) -> str | None:
    """A problem with boundary curves or surface end conditions."""
    curves = []
    for what, given in (("direction1", direction1), ("direction2", direction2 or [])):
        if what == "direction1" and not given:
            return "direction1 needs at least one curve"
        for curve in given:
            if isinstance(curve, str):
                if not curve.strip():
                    return f"{what} has an empty curve name"
            elif check_points([curve], 1, what):
                return f"{what} curves are names or [x, y, z] edge points in mm"
            curves.append(curve)
    if len(curves) < 2:
        return "A boundary feature needs at least two curves in all"
    for condition in end_conditions or []:
        if condition not in BOUNDARY_END_CONDITIONS:
            return f"end_conditions must be among {list(BOUNDARY_END_CONDITIONS)}"
        if condition != "none":
            return (
                f"End condition {condition!r} cannot be set through the SOLIDWORKS "
                "API (it is ignored or refused); build the surface with 'none', "
                "then set the condition in SOLIDWORKS (edit the Boundary-Surface "
                "feature)"
            )
    return None


def check_names(names: Any, what: str, minimum: int = 1) -> str | None:
    """A problem unless ``names`` holds at least ``minimum`` non-empty names."""
    if (
        not isinstance(names, (list, tuple))
        or len(names) < minimum
        or not all(isinstance(n, str) and n.strip() for n in names)
    ):
        return f"{what} needs at least {minimum} name(s), got {names!r}"
    return None


def check_extrude(
    depth_mm: Any, end_condition: str, depth2_mm: Any = None
) -> str | None:
    """A problem with a surface extrude's depth and end condition."""
    if end_condition not in EXTRUDE_END_CONDITIONS:
        return (
            f"end_condition must be one of {sorted(EXTRUDE_END_CONDITIONS)}, "
            f"got {end_condition!r}"
        )
    problem = check_positive(depth_mm, "depth_mm")
    if problem:
        return problem
    if depth2_mm is not None:
        if end_condition == "mid_plane":
            return "depth2_mm cannot be used with a mid_plane extrude"
        return check_positive(depth2_mm, "depth2_mm")
    return None


def check_revolve(angle_deg: Any) -> str | None:
    """A problem unless the angle is in (0, 360]."""
    if not _number(angle_deg) or not 0 < angle_deg <= 360:
        return f"angle_deg must be above 0 and at most 360, got {angle_deg!r}"
    return None


def helix_values(
    defined_by: str,
    height_mm: Any,
    pitch_mm: Any,
    revolutions: Any,
) -> tuple[dict[str, float] | None, str | None]:
    """Resolve a helix's three sizes from the two its ``defined_by`` names.

    Returns:
        tuple: ``({"height_mm", "pitch_mm", "revolutions"}, None)`` or
        ``(None, problem)``.
    """
    if defined_by not in HELIX_DEFINED_BY:
        return None, (
            f"defined_by must be one of {sorted(HELIX_DEFINED_BY)}, got {defined_by!r}"
        )
    needed = {
        "pitch_and_revolutions": (("pitch_mm", pitch_mm), ("revolutions", revolutions)),
        "height_and_revolutions": (
            ("height_mm", height_mm),
            ("revolutions", revolutions),
        ),
        "height_and_pitch": (("height_mm", height_mm), ("pitch_mm", pitch_mm)),
    }[defined_by]
    for name, value in needed:
        problem = check_positive(value, name)
        if problem:
            return None, f"{problem} (defined_by {defined_by} needs it)"
    if defined_by == "pitch_and_revolutions":
        pitch, revs = float(pitch_mm), float(revolutions)
        height = pitch * revs
    elif defined_by == "height_and_revolutions":
        height, revs = float(height_mm), float(revolutions)
        pitch = height / revs
    else:
        height, pitch = float(height_mm), float(pitch_mm)
        revs = height / pitch
    return {
        "height_mm": round(height, 6),
        "pitch_mm": round(pitch, 6),
        "revolutions": round(revs, 6),
    }, None


def body_summary(
    name: str, face_areas_mm2: list[float], edge_face_counts: list[int]
) -> dict[str, Any]:
    """Describe a surface body from its face areas and each edge's face count.

    An edge with only one adjacent face is an open (boundary) edge; a body
    with none is closed.
    """
    open_edges = sum(1 for count in edge_face_counts if count < 2)
    return {
        "name": name,
        "face_count": len(face_areas_mm2),
        "area_mm2": round(sum(face_areas_mm2), 4),
        "edge_count": len(edge_face_counts),
        "open_edge_count": open_edges,
        "closed": open_edges == 0 and bool(edge_face_counts),
    }


def spline_points(
    points: list[dict[str, float]], three_d: bool, closed: bool
) -> list[float]:
    """Flatten spline points to metres; ``z`` only in a 3D sketch.

    A closed spline repeats its first point at the end, which is how
    ``CreateSpline2`` closes a spline.
    """
    xyz = [
        (
            float(p["x"]),
            float(p["y"]),
            float(p.get("z", 0.0) or 0.0) if three_d else 0.0,
        )
        for p in points
    ]
    if closed and math.dist(xyz[0], xyz[-1]) > 1e-9:
        xyz.append(xyz[0])
    return [value / 1000.0 for point in xyz for value in point]


# ----------------------------------------------------------------------
# COM side
# ----------------------------------------------------------------------


#: ``swTwistControlType_e`` values for ``create_swept_surface``'s
#: ``orientation``, and how many guides each one needs.
SWEEP_ORIENTATIONS = {
    "follow_path": 0,
    "keep_normal_constant": 1,
    "follow_path_and_first_guide": 2,
    "follow_first_and_second_guide": 3,
}
SWEEP_GUIDES_NEEDED = {
    "follow_path_and_first_guide": 1,
    "follow_first_and_second_guide": 2,
}


def check_sweep(
    guide_curves: Any, guide_edge_points_mm: Any, orientation: Any
) -> str | None:
    """A problem with a sweep's guides and orientation."""
    if orientation not in SWEEP_ORIENTATIONS:
        return (
            f"orientation must be one of {sorted(SWEEP_ORIENTATIONS)}, "
            f"got {orientation!r}"
        )
    problem = None
    if guide_curves:
        problem = check_names(guide_curves, "guide_curves")
    if not problem and guide_edge_points_mm:
        problem = check_points(guide_edge_points_mm, 1, "guide_edge_points_mm")
    if problem:
        return problem
    count = len(guide_curves or []) + len(guide_edge_points_mm or [])
    needed = SWEEP_GUIDES_NEEDED.get(orientation, 0)
    if count < needed:
        return (
            f"orientation {orientation} needs at least {needed} guide "
            f"curve(s); got {count}"
        )
    return None


class SurfaceCoreMixin:
    """Shared plumbing for the surfacing mixins: guards, picks, measuring."""

    # -- guards ---------------------------------------------------------

    def _sf_require_part(self, operation: str) -> AdapterResult[Any] | None:
        return cast(
            "AdapterResult[Any] | None",
            self._require_doc_type({1}, operation),  # type: ignore[attr-defined]
        )

    def _sf_no_open_sketch(self, model: Any) -> None:
        _flag(model, "GetActiveSketch2")
        if self._attempt(lambda: model.GetActiveSketch2()) is not None:  # type: ignore[attr-defined]
            raise RuntimeError("A sketch is open; close it with exit_sketch first")

    # -- tree and bodies -----------------------------------------------

    def _sf_tree(self, model: Any) -> list[tuple[str, str]]:
        """``(name, type)`` of every feature in the tree, top to bottom."""
        out: list[tuple[str, str]] = []
        _flag(model, "FirstFeature")
        feature = self._attempt(lambda: model.FirstFeature())  # type: ignore[attr-defined]
        for _ in range(10000):
            if feature is None:
                break
            _flag(feature, "GetTypeName2", "GetNextFeature")
            name = str(self._attempt(lambda f=feature: f.Name) or "")  # type: ignore[attr-defined]
            kind = str(self._attempt(lambda f=feature: f.GetTypeName2()) or "")  # type: ignore[attr-defined]
            out.append((name, kind))
            feature = self._attempt(lambda f=feature: f.GetNextFeature())  # type: ignore[attr-defined]
        return out

    def _sf_bodies(self, model: Any, kind: int) -> list[Any]:
        """Visible bodies of ``kind`` (0 solid, 1 sheet)."""
        _flag(model, "GetBodies2")
        return as_list(self._attempt(lambda: model.GetBodies2(kind, False)))  # type: ignore[attr-defined]

    def _sf_summary(self, body: Any) -> dict[str, Any]:
        """``body_summary`` for one sheet body."""
        _flag(body, "GetFaces", "GetEdges")
        areas = []
        for face in as_list(self._attempt(lambda: body.GetFaces())):  # type: ignore[attr-defined]
            _flag(face, "GetArea")
            area = self._attempt(lambda f=face: f.GetArea())  # type: ignore[attr-defined]
            areas.append(float(area or 0.0) * 1e6)
        counts = []
        for edge in as_list(self._attempt(lambda: body.GetEdges())):  # type: ignore[attr-defined]
            _flag(edge, "GetTwoAdjacentFaces2")
            pair = as_list(self._attempt(lambda e=edge: e.GetTwoAdjacentFaces2()))  # type: ignore[attr-defined]
            counts.append(sum(1 for face in pair if face is not None))
        name = str(self._attempt(lambda: body.Name) or "")  # type: ignore[attr-defined]
        return body_summary(name, areas, counts)

    def _sf_surface_bodies(self, model: Any) -> list[dict[str, Any]]:
        return [self._sf_summary(body) for body in self._sf_bodies(model, 1)]

    def _sf_solid_bodies(self, model: Any) -> list[dict[str, Any]]:
        """Name and volume (mm³) of each solid body."""
        out = []
        for body in self._sf_bodies(model, 0):
            _flag(body, "GetMassProperties")
            props = as_list(self._attempt(lambda b=body: b.GetMassProperties(1.0)))  # type: ignore[attr-defined]
            volume = float(props[3]) * 1e9 if len(props) > 3 else None
            out.append(
                {
                    "name": str(self._attempt(lambda b=body: b.Name) or ""),  # type: ignore[attr-defined]
                    "volume_mm3": None if volume is None else round(volume, 4),
                }
            )
        return out

    # -- selection ------------------------------------------------------

    def _sf_select_data(self, model: Any, mark: int) -> Any:
        manager = _flag(model.SelectionManager, "CreateSelectData")
        data = manager.CreateSelectData()
        data.Mark = mark
        return data

    def _sf_select_feature(
        self, model: Any, name: str, mark: int, append: bool = True
    ) -> None:
        """Select a feature (a sketch, curve or surface) by name."""
        _flag(model, "FeatureByName")
        bare = name.split("@", 1)[0]
        feature = self._attempt(lambda: model.FeatureByName(bare))  # type: ignore[attr-defined]
        if feature is None:
            raise LookupError(f"No feature named {name!r} in the part")
        _flag(feature, "Select2")
        if not self._attempt(lambda: feature.Select2(append, mark), False):  # type: ignore[attr-defined]
            raise RuntimeError(f"Could not select {name!r}")

    def _sf_entities(self, model: Any, kind: str) -> list[Any]:
        """Every face (``kind="face"``) or edge of every solid and sheet body."""
        getter = "GetFaces" if kind == "face" else "GetEdges"
        out: list[Any] = []
        for body_kind in (0, 1):
            for body in self._sf_bodies(model, body_kind):
                _flag(body, getter)
                out.extend(as_list(self._attempt(lambda b=body: getattr(b, getter)())))  # type: ignore[attr-defined]
        return out

    def _sf_pick(self, model: Any, kind: str, point_mm: list[float]) -> Any:
        """The face or edge through ``point_mm`` (within 0.01 mm)."""
        target = [v / 1000.0 for v in point_mm]
        best, best_gap = None, None
        for entity in self._sf_entities(model, kind):
            _flag(entity, "GetClosestPointOn")
            near = as_list(
                self._attempt(lambda e=entity: e.GetClosestPointOn(*target))  # type: ignore[attr-defined]
            )
            if len(near) < 3:
                continue
            gap = math.dist(target, [float(v) for v in near[:3]]) * 1000.0
            if best_gap is None or gap < best_gap:
                best, best_gap = entity, gap
        if best is None or best_gap is None or best_gap > PICK_TOLERANCE_MM:
            where = "" if best_gap is None else f" (nearest is {best_gap:.3f} mm away)"
            shown = ", ".join(f"{float(v):g}" for v in point_mm)
            raise ValueError(f"No {kind} passes through [{shown}] mm{where}")
        return best

    def _sf_select_entity(self, model: Any, entity: Any, mark: int) -> None:
        _flag(entity, "Select4")
        data = self._sf_select_data(model, mark)
        if not self._attempt(lambda: entity.Select4(True, data), False):  # type: ignore[attr-defined]
            raise RuntimeError("Could not select the picked entity")

    # -- run and report -------------------------------------------------

    def _sf_build(
        self,
        operation: str,
        kind: str,
        act: Callable[[Any], str],
        *,
        volume_change: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Run ``act`` (select, then call SOLIDWORKS) and report what appeared.

        ``act`` returns a short description of what it selected, used in the
        error when nothing was built. For a solid boundary feature,
        measure the total volume before selection and after the build.
        """
        guard = self._sf_require_part(operation)
        if guard is not None:
            return guard

        def _run() -> dict[str, Any]:
            model = _flag(self.currentModel, "ClearSelection2", "EditRebuild3")  # type: ignore[attr-defined]
            self._sf_no_open_sketch(model)
            if volume_change:
                solids = self._sf_solid_bodies(model)
                if not solids and kind == "boundary cut":
                    raise ValueError("A boundary cut needs an existing solid body")
                initial = _solid_volume(solids)
            before = {name for name, _ in self._sf_tree(model)}
            sheets_before = {b["name"] for b in self._sf_surface_bodies(model)}
            model.ClearSelection2(True)
            try:
                used = act(model)
            finally:
                self._attempt(lambda: model.ClearSelection2(True))  # type: ignore[attr-defined]
            new = [(n, t) for n, t in self._sf_tree(model) if n not in before]
            if not new:
                raise RuntimeError(f"SOLIDWORKS built no {kind} from {used}")
            name, feature_type = new[-1]
            sheets = self._sf_surface_bodies(model)
            made = [b for b in sheets if b["name"] not in sheets_before]
            data: dict[str, Any] = {
                "feature": name,
                "feature_type": feature_type,
                "new_surface_bodies": made,
                "surface_bodies": sheets,
                "solid_bodies": self._sf_solid_bodies(model),
            }

            if volume_change:
                delta = round(_solid_volume(data["solid_bodies"]) - initial, 4)
                if delta == 0:
                    raise RuntimeError(
                        f"SOLIDWORKS built no {kind}: solid volume unchanged"
                    )
                data["volume_change_mm3"] = delta
            return data

        return cast("AdapterResult[dict[str, Any]]", run_clean(self, operation, _run))


class SolidWorksSurfacingMixin(SurfaceCoreMixin):
    """Phase 1 tools: surfaces from sketches, 3D curves, surface listing."""

    # -- surfaces from sketches ----------------------------------------

    async def create_extruded_surface(
        self,
        sketch_name: str,
        depth_mm: float,
        end_condition: str = "blind",
        reverse: bool = False,
        depth2_mm: float | None = None,
        cap_ends: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Extrude a sketch as a surface; see base."""
        problem = check_names([sketch_name], "sketch_name") or check_extrude(
            depth_mm, end_condition, depth2_mm
        )
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            self._sf_select_feature(model, sketch_name, 0, append=False)
            manager = _flag(model.FeatureManager, "FeatureExtruRefSurface3")
            both = depth2_mm is not None
            manager.FeatureExtruRefSurface3(
                not both,  # Sd: True one direction, False both
                bool(reverse),  # Dir: flip direction 1
                0,  # StartCond: from the sketch plane
                0.0,  # OffsetVal
                EXTRUDE_END_CONDITIONS[end_condition],  # T1
                0,  # T2: blind
                depth_mm / 1000.0,  # D1
                (depth2_mm or 0.0) / 1000.0,  # D2
                False,  # Dchk1: no draft
                False,  # Dchk2
                False,  # Ddir1
                False,  # Ddir2
                0.0,  # Dang1
                0.0,  # Dang2
                False,  # OffsetReverse1
                False,  # OffsetReverse2
                False,  # TranslateSurface1
                False,  # TranslateSurface2
                bool(cap_ends),  # CapEnd1
                bool(cap_ends and both),  # CapEnd2
                False,  # DeleteOriginalFace
                False,  # KnitResult
            )
            return f"sketch {sketch_name!r}"

        return self._sf_build("create_extruded_surface", "extruded surface", _act)

    async def create_revolved_surface(
        self,
        sketch_name: str,
        angle_deg: float = 360.0,
        reverse: bool = False,
        mid_plane: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Revolve a sketch about its centerline as a surface; see base."""
        problem = check_names([sketch_name], "sketch_name") or check_revolve(angle_deg)
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            self._sf_select_feature(model, sketch_name, 0, append=False)
            manager = _flag(model.FeatureManager, "InsertRevolvedRefSurface")
            angle = math.radians(angle_deg)
            # RevType swRevolveType_e: 0 one direction, 2 mid plane.
            manager.InsertRevolvedRefSurface(
                angle, bool(reverse), 0.0, 2 if mid_plane else 0
            )
            return f"sketch {sketch_name!r} (it needs a centerline as its axis)"

        return self._sf_build("create_revolved_surface", "revolved surface", _act)

    async def create_planar_surface(
        self,
        sketch_name: str | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Fill a closed sketch, or a closed loop of edges, with a flat surface; see base."""
        if bool(sketch_name) == bool(edge_points_mm):
            return _error("Give either sketch_name or edge_points_mm, not both")
        if edge_points_mm:
            problem = check_points(edge_points_mm, 1, "edge_points_mm")
            if problem:
                return _error(problem)

        def _act(model: Any) -> str:
            if sketch_name:
                self._sf_select_feature(model, sketch_name, 0, append=False)
                used = f"sketch {sketch_name!r} (the sketch must be closed)"
            else:
                for point in edge_points_mm or []:
                    edge = self._sf_pick(model, "edge", point)
                    self._sf_select_entity(model, edge, 0)
                used = f"edges at {edge_points_mm} (they must close a flat loop)"
            _flag(model, "InsertPlanarRefSurface").InsertPlanarRefSurface()
            return used

        return self._sf_build("create_planar_surface", "planar surface", _act)

    async def create_swept_surface(
        self,
        profile: str,
        path: str,
        guide_curves: list[str] | None = None,
        guide_edge_points_mm: list[list[float]] | None = None,
        orientation: str = "follow_path",
    ) -> AdapterResult[dict[str, Any]]:
        """Sweep a profile sketch along a path as a surface; see base."""
        problem = check_names([profile, path], "profile and path", 2) or check_sweep(
            guide_curves, guide_edge_points_mm, orientation
        )
        if problem:
            return _error(problem)
        if profile == path:
            return _error("The profile and path must be different sketches")

        def _act(model: Any) -> str:
            self._sf_select_feature(model, profile, 1, append=False)
            self._sf_select_feature(model, path, 4)
            for name in guide_curves or []:
                self._sf_select_feature(model, name, 2)
            for point in guide_edge_points_mm or []:
                self._sf_select_entity(model, self._sf_pick(model, "edge", point), 2)
            manager = _flag(model.FeatureManager, "InsertSweepSurface3")
            manager.InsertSweepSurface3(
                False,  # Propagate
                SWEEP_ORIENTATIONS[orientation],  # TwistCtrlOption
                False,  # KeepTangency
                False,  # BAdvancedSmoothing
                0,  # StartMatchingType
                0,  # EndMatchingType
                0,  # PathAlign
                True,  # UseFeatScope
                True,  # UseAutoSelect
                0.0,  # TwistAngle
                True,  # BMergeSmoothFaces
                False,  # CircularProfile
                0.0,  # CircularProfileDiameter
                0,  # Direction
            )
            guides = [*(guide_curves or []), *(guide_edge_points_mm or [])]
            return f"profile {profile!r} along path {path!r}" + (
                f" with guides {guides} ({orientation})" if guides else ""
            )

        return self._sf_build("create_swept_surface", "swept surface", _act)

    async def create_lofted_surface(
        self,
        profiles: list[str],
        guide_curves: list[str] | None = None,
        closed: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Loft a surface through profiles in order; see base."""
        problem = check_names(profiles, "profiles", 2)
        if not problem and guide_curves:
            problem = check_names(guide_curves, "guide_curves")
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            for index, name in enumerate(profiles):
                self._sf_select_feature(model, name, 1, append=index > 0)
            for name in guide_curves or []:
                self._sf_select_feature(model, name, 2)
            _flag(model, "InsertLoftRefSurface2").InsertLoftRefSurface2(
                bool(closed), True, False, 1.0, 0, 0
            )
            return f"profiles {profiles}" + (
                f" with guides {guide_curves}" if guide_curves else ""
            )

        return self._sf_build("create_lofted_surface", "lofted surface", _act)

    async def create_boundary_boss(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a boundary boss between curves."""
        return self._sf_boundary("boss", direction1, direction2)

    async def create_boundary_cut(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a boundary cut between curves."""
        return self._sf_boundary("cut", direction1, direction2)

    async def create_boundary_surface(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
        end_conditions: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a boundary surface between curves in one or two directions; see base."""
        return self._sf_boundary("surface", direction1, direction2, end_conditions)

    def _sf_boundary(
        self,
        kind: str,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None,
        end_conditions: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        problem = check_boundary(direction1, direction2, end_conditions)
        if problem:
            return _error(problem)

        def _select(
            model: Any, curve: str | list[float], mark: int, append: bool
        ) -> None:
            if isinstance(curve, str):
                self._sf_select_feature(model, curve, mark, append=append)
            else:
                self._sf_select_entity(model, self._sf_pick(model, "edge", curve), mark)

        def _act(model: Any) -> str:
            for index, curve in enumerate(direction1):
                _select(model, curve, 1, index > 0)
            for curve in direction2 or []:
                _select(model, curve, 2, True)
            manager = _flag(
                model.FeatureManager,
                "SetNetBlendCurveData",
                "SetNetBlendDirectionData",
                "InsertNetBlend",
            )
            for direction, curves in ((0, direction1), (1, direction2 or [])):
                for index in range(len(curves)):
                    manager.SetNetBlendCurveData(direction, index, 0, 0.0, 1.0, True)
                manager.SetNetBlendDirectionData(direction, 32, 0, False, False)
            # InsertNetBlend returns null even when the feature is built, so
            # _sf_build judges success from the new feature and volume change.
            manager.InsertNetBlend(
                {"boss": 1, "surface": 2, "cut": 3}[kind],
                len(direction1),
                len(direction2 or []),
                False,  # HasCenterline
                0.0001,  # TessTolFactor
                kind != "surface",  # WantsSolid
                True,  # MergeBody
                True,  # FeatureScope
                True,  # AutoSelect
                False,  # Thin
                -1,
                -1,
                False,
                -1,
                False,
                False,
                -1,
                False,
                -1,
                True,  # ForceNonRational
            )
            return f"direction 1 {direction1}" + (
                f", direction 2 {direction2}" if direction2 else ""
            )

        return self._sf_build(
            f"create_boundary_{kind}",
            f"boundary {kind}",
            _act,
            volume_change=kind != "surface",
        )

    # -- 3D curves ------------------------------------------------------

    async def create_curve_through_points(
        self,
        points_mm: list[list[float]],
        closed: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a Curve Through XYZ Points; see base."""
        problem = check_points(points_mm, 2, "The curve")
        if problem:
            return _error(problem)
        points = [list(p) for p in points_mm]
        if closed:
            if len(points) < 3:
                return _error("A closed curve needs at least 3 points")
            if math.dist(points[0], points[-1]) > 1e-6:
                points.append(points[0])

        def _act(model: Any) -> str:
            _flag(
                model,
                "InsertCurveFileBegin",
                "InsertCurveFilePoint",
                "InsertCurveFileEnd",
            )
            model.InsertCurveFileBegin()
            for x, y, z in points:
                model.InsertCurveFilePoint(x / 1000.0, y / 1000.0, z / 1000.0)
            model.InsertCurveFileEnd()
            return f"{len(points)} points"

        return self._sf_build("create_curve_through_points", "curve", _act)

    async def create_projected_curve(
        self,
        sketch_name: str,
        onto_sketch: str | None = None,
        face_points_mm: list[list[float]] | None = None,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Project a sketch onto another sketch or onto faces; see base."""
        problem = check_names([sketch_name], "sketch_name")
        if not problem and bool(onto_sketch) == bool(face_points_mm):
            problem = "Give either onto_sketch or face_points_mm, not both"
        if not problem and face_points_mm:
            problem = check_points(face_points_mm, 1, "face_points_mm")
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            if onto_sketch:
                self._sf_select_feature(model, sketch_name, 0, append=False)
                self._sf_select_feature(model, onto_sketch, 0)
                _flag(model, "InsertProjectedSketch2").InsertProjectedSketch2(False)
                return f"sketch {sketch_name!r} onto sketch {onto_sketch!r}"
            self._sf_select_feature(model, sketch_name, 0, append=False)
            for point in face_points_mm or []:
                self._sf_select_entity(model, self._sf_pick(model, "face", point), 0)
            # The selection decides sketch-on-sketch or sketch-on-faces.
            _flag(model, "InsertProjectedSketch2").InsertProjectedSketch2(bool(reverse))
            return f"sketch {sketch_name!r} onto faces at {face_points_mm}"

        return self._sf_build("create_projected_curve", "projected curve", _act)

    async def create_composite_curve(
        self,
        sketch_names: list[str] | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Join connected sketch segments and edges into one curve; see base."""
        if not sketch_names and not edge_points_mm:
            return _error("Give sketch_names, edge_points_mm or both")
        problem = (
            check_names(sketch_names, "sketch_names") if sketch_names else None
        ) or (
            check_points(edge_points_mm, 1, "edge_points_mm")
            if edge_points_mm
            else None
        )
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            # Sketch segments and edges, each on mark 1 (mark 0 builds nothing).
            for name in sketch_names or []:
                _flag(model, "FeatureByName")
                feature = self._attempt(lambda n=name: model.FeatureByName(n))  # type: ignore[attr-defined]
                if feature is None:
                    raise LookupError(f"No feature named {name!r} in the part")
                _flag(feature, "GetSpecificFeature2")
                sketch = _flag(feature.GetSpecificFeature2(), "GetSketchSegments")
                segments = as_list(
                    self._attempt(lambda s=sketch: s.GetSketchSegments())
                )  # type: ignore[attr-defined]
                if not segments:
                    raise ValueError(f"{name!r} has no sketch segments")
                for segment in segments:
                    self._sf_select_entity(model, segment, 1)
            for point in edge_points_mm or []:
                self._sf_select_entity(model, self._sf_pick(model, "edge", point), 1)
            _flag(model, "InsertCompositeCurve").InsertCompositeCurve()
            return "the given segments and edges (they must join end to end)"

        return self._sf_build("create_composite_curve", "composite curve", _act)

    async def create_helix(
        self,
        sketch_name: str,
        defined_by: str = "pitch_and_revolutions",
        height_mm: float | None = None,
        pitch_mm: float | None = None,
        revolutions: float | None = None,
        clockwise: bool = False,
        reverse: bool = False,
        start_angle_deg: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a helix on a sketch holding one circle; see base."""
        problem = check_names([sketch_name], "sketch_name")
        if problem:
            return _error(problem)
        values, problem = helix_values(defined_by, height_mm, pitch_mm, revolutions)
        if problem or values is None:
            return _error(problem or "Bad helix sizes")

        def _act(model: Any) -> str:
            self._sf_select_feature(model, sketch_name, 0, append=False)
            _flag(model, "InsertHelix").InsertHelix(
                bool(reverse),
                bool(clockwise),
                False,  # Tapered
                False,  # Outward
                HELIX_DEFINED_BY[defined_by],
                values["height_mm"] / 1000.0,
                values["pitch_mm"] / 1000.0,
                values["revolutions"],
                0.0,  # TaperAngle
                math.radians(start_angle_deg),
            )
            return f"sketch {sketch_name!r} (it must hold one circle)"

        result = self._sf_build("create_helix", "helix", _act)
        if result.is_success and isinstance(result.data, dict):
            result.data.update(values)
        return result

    # -- reading --------------------------------------------------------

    async def list_surface_bodies(self) -> AdapterResult[dict[str, Any]]:
        """List the active part's surface bodies; see base."""
        guard = self._sf_require_part("list_surface_bodies")
        if guard is not None:
            return guard

        def _read() -> dict[str, Any]:
            model = self.currentModel  # type: ignore[attr-defined]
            bodies = self._sf_surface_bodies(model)
            return {
                "surface_bodies": bodies,
                "count": len(bodies),
                "total_area_mm2": round(sum(b["area_mm2"] for b in bodies), 4),
                "solid_bodies": self._sf_solid_bodies(model),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            run_clean(self, "list_surface_bodies", _read),
        )
