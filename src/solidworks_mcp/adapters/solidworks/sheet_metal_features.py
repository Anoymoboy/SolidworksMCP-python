"""Sheet metal feature builders added after the first set: closed corner,
sketched bend and jog.

Call sequences come from the sheet metal benchmark run on SOLIDWORKS 2025
(``spikes/sheet_metal/benchmark/``, ``openspec/changes/archive/2026-11-14-complete-sheet-metal-topics/
benchmark-findings.md``):

- closed corner: select the flange *end faces* that get extended
  (``IEntity.Select4``), then ``IModelDoc2.InsertSheetMetalClosedCorner()``.
  It builds a ``CornerFeat`` with SOLIDWORKS' defaults; type, gap, ratio and
  open bend region are set afterwards through ``IClosedCornerFeatureData`` and
  ``ModifyDefinition``. It builds only between separate flange features (not
  on a one-feature mitred edge flange).
- sketched bend: a line sketched on the face, the sketch selected by name
  (``SelectByID2(name, "SKETCH")``) and the fixed face at a point
  (``SelectByID2("", "FACE")``), both mark 0, then
  ``IFeatureManager.InsertSheetMetal3dBend(angle, use_default_radius,
  radius, flip, position, allowance)``. ``flip`` False bends toward the side
  the sketched face looks at. Position values (SW 2025, found 2026-11-12):
  0 bend centreline, 1 material inside, 2 material outside, 3 bend outside;
  4 and 5 build nothing.
- jog: ``InsertSheetMetalJog`` built nothing in ~150 tries (2026-11-11), so a
  jog is two sketched bends with the same position: the far one first,
  flipped, then the near one. The far line sits ``m + BA`` from the near one,
  ``m`` being the straight middle leg the offset needs.
- ``AccessSelections`` is always paired with ``ReleaseSelectionAccess`` when
  the edit is not committed: a raise in between leaves the part rolled back
  with no body.
"""

from __future__ import annotations

import math
from typing import Any, cast

from ..base import AdapterResult
from .features import (
    _BodyEntityPicker,
    _feature_count,
    _null_callout,
    _picked_passes_through,
)
from .sheet_metal import (
    _PICK_TOLERANCE_MM,
    SolidWorksSheetMetalMixin,
    _double_array,
    _error,
    _flag,
    check_edge_points,
)

#: swClosedCornerTypes as IClosedCornerFeatureData.CornerType reads them
CORNER_TYPES = {"butt": 1, "overlap": 2, "underlap": 3}
_CORNER_TYPE_NAMES = {value: name for name, value in CORNER_TYPES.items()}
#: Gap SOLIDWORKS' closed corner uses when the caller gives none.
DEFAULT_CORNER_GAP_MM = 0.1
_CORNER_FEATURE_TYPE = "CornerFeat"
#: InsertSheetMetal3dBend's position argument, by name (measured live)
BEND_POSITIONS = {
    "bend_centerline": 0,
    "material_inside": 1,
    "material_outside": 2,
    "bend_outside": 3,
}
#: What a jog's offset is measured between
JOG_OFFSET_REFERENCES = ("outside", "inside", "overall")


def _check_line(line_mm: list[list[float]]) -> str | None:
    if len(line_mm) != 2 or any(len(point) != 3 for point in line_mm):
        return "line_mm needs two [x, y, z] points"
    if math.dist(line_mm[0], line_mm[1]) < 1e-6:
        return "The two points of line_mm must differ"
    return None


def check_sketched_bend_inputs(
    face_point_mm: list[float],
    line_mm: list[list[float]],
    fixed_point_mm: list[float],
    angle_deg: float,
    position: str,
    bend_radius_mm: float | None,
) -> str | None:
    """Return why sketched-bend inputs are invalid, or ``None``.

    Args:
        face_point_mm: A point on the face to bend.
        line_mm: Start and end of the bend line on that face.
        fixed_point_mm: A point on the side of the face that stays put.
        angle_deg: Bend angle, more than 0 and less than 180.
        position: A key of :data:`BEND_POSITIONS`.
        bend_radius_mm: Radius override, more than 0, or ``None``.
    """
    for name, point in (
        ("face_point_mm", face_point_mm),
        ("fixed_point_mm", fixed_point_mm),
    ):
        if len(point) != 3:
            return f"{name} needs x, y and z"
    problem = _check_line(line_mm)
    if problem:
        return problem
    if not 0 < angle_deg < 180:
        return "angle_deg must be more than 0 and less than 180"
    if position not in BEND_POSITIONS:
        return f"position must be one of {', '.join(BEND_POSITIONS)}"
    if bend_radius_mm is not None and bend_radius_mm <= 0:
        return "bend_radius_mm must be greater than 0"
    return None


def check_jog_inputs(
    offset_mm: float, offset_reference: str, angle_deg: float
) -> str | None:
    """Return why the jog-only inputs are invalid, or ``None``."""
    if offset_mm <= 0:
        return "offset_mm must be greater than 0"
    if offset_reference not in JOG_OFFSET_REFERENCES:
        return f"offset_reference must be one of {', '.join(JOG_OFFSET_REFERENCES)}"
    if not 0 < angle_deg <= 90:
        return "A jog's angle_deg must be more than 0 and at most 90"
    return None


def bend_allowance_mm(
    params: dict[str, Any], radius_mm: float, angle_deg: float
) -> float:
    """The flat length one bend uses, from the part's bend calculation.

    Args:
        params: The part's parameters (``_sm_parameters``).
        radius_mm: Inside bend radius.
        angle_deg: Bend angle.

    Raises:
        ValueError: The part uses a bend table, which is not read here.
    """
    thickness = params["thickness_mm"]
    angle = math.radians(angle_deg)
    kind = params["bend_allowance_type"]
    if kind == "k_factor" and params.get("k_factor") is not None:
        return angle * (radius_mm + params["k_factor"] * thickness)
    if kind == "bend_allowance" and params.get("bend_allowance_mm") is not None:
        return float(params["bend_allowance_mm"])
    if kind == "bend_deduction" and params.get("bend_deduction_mm") is not None:
        setback = (radius_mm + thickness) * math.tan(angle / 2.0)
        return 2.0 * setback - float(params["bend_deduction_mm"])
    raise ValueError(
        "A jog needs the part's bend calculation to be a K-factor, bend "
        f"allowance or bend deduction; this part uses {kind}"
    )


def jog_line_spacing(
    offset_mm: float,
    offset_reference: str,
    thickness_mm: float,
    radius_mm: float,
    angle_deg: float,
    allowance_mm: float,
) -> float:
    """How far apart (in the flat) a jog's two bend lines go.

    The jog is bend 1 up by ``angle``, a straight leg ``m``, bend 2 back by the
    same angle. The far part's lower face then sits
    ``2R - (2R + T) cos(angle) + m sin(angle)`` above the fixed part's upper
    face (the inside offset); the lines are ``m`` plus one bend's flat length
    apart, whatever the bend position, as long as both bends share it.

    Raises:
        ValueError: The offset is too small for the radius and thickness.
    """
    to_inside = {"inside": 0.0, "outside": thickness_mm, "overall": 2 * thickness_mm}
    inside = offset_mm - to_inside[offset_reference]
    angle = math.radians(angle_deg)
    radii = 2 * radius_mm - (2 * radius_mm + thickness_mm) * math.cos(angle)
    middle = (inside - radii) / math.sin(angle)
    if middle < -1e-9:
        smallest = radii + to_inside[offset_reference]
        raise ValueError(
            f"A {offset_mm:g} mm {offset_reference} offset is too small for "
            f"R{radius_mm:g} and {thickness_mm:g} mm sheet at {angle_deg:g} deg; "
            f"it must be at least {smallest:.3f} mm"
        )
    return max(middle, 0.0) + allowance_mm


def far_line(
    line_mm: list[list[float]], fixed_point_mm: list[float], distance_mm: float
) -> list[list[float]] | None:
    """The jog line moved ``distance_mm`` across itself, away from the fixed point.

    Returns ``None`` when the fixed point lies on the line (no side to move from).
    """
    start, end = ([float(v) for v in p] for p in line_mm)
    length = math.dist(start, end)
    along = [(e - s) / length for s, e in zip(start, end, strict=True)]
    to_line = [s - float(f) for s, f in zip(start, fixed_point_mm, strict=True)]
    dot = sum(a * b for a, b in zip(to_line, along, strict=True))
    across = [v - dot * a for v, a in zip(to_line, along, strict=True)]
    size = math.sqrt(sum(v * v for v in across))
    if size < 1e-6:
        return None
    away = [v / size for v in across]
    return [
        [p + distance_mm * a for p, a in zip(point, away, strict=True)]
        for point in (start, end)
    ]


def check_closed_corner_inputs(
    face_points_mm: list[list[float]],
    corner_type: str,
    gap_mm: float,
    overlap_ratio: float | None,
) -> str | None:
    """Return why closed-corner inputs are invalid, or ``None``.

    Args:
        face_points_mm: ``[x, y, z]`` on each flange end face to extend.
        corner_type: ``butt``, ``overlap`` or ``underlap``.
        gap_mm: Gap between the faces, ``>= 0``.
        overlap_ratio: Overlap/underlap ratio in ``(0, 1]``, or ``None``.
    """
    problem = check_edge_points(face_points_mm)
    if problem:
        return problem.replace("edge point", "face point")
    if corner_type not in CORNER_TYPES:
        return f"corner_type must be one of {', '.join(CORNER_TYPES)}"
    if gap_mm < 0:
        return "gap_mm must be 0 or more"
    if overlap_ratio is not None:
        if corner_type == "butt":
            return "overlap_ratio applies to overlap and underlap corners only"
        if not 0 < overlap_ratio <= 1:
            return "overlap_ratio must be more than 0 and at most 1"
    return None


class SolidWorksSheetMetalFeaturesMixin(SolidWorksSheetMetalMixin):
    """Closed corners for :class:`PyWin32Adapter`."""

    def _sm_end_faces(self, face_points_mm: list[list[float]]) -> list[Any]:
        """Resolve each point (mm) to the planar body face it lies on."""
        self._attempt(lambda: self.currentModel.ForceRebuild3(True))
        picker = _BodyEntityPicker(self)
        faces = []
        for point in face_points_mm:
            target = tuple(float(v) / 1000.0 for v in point)
            nearest = picker.nearest("GetFaces", target)
            where = f"({point[0]:g}, {point[1]:g}, {point[2]:g}) mm"
            if nearest is None or nearest[1] * 1000.0 > _PICK_TOLERANCE_MM:
                raise LookupError(
                    f"No face passes through {where}; give a point on the end "
                    "face of each flange to extend"
                )
            face = _flag(nearest[0], "GetSurface")
            surface = _flag(self._attempt(lambda f=face: f.GetSurface()), "IsPlane")
            if (
                surface is not None
                and self._attempt(lambda s=surface: s.IsPlane()) is False
            ):
                raise LookupError(
                    f"The face at {where} is curved; a closed corner extends "
                    "the flat end face of a flange"
                )
            faces.append(face)
        return faces

    def _sm_corner_settings(self, data: Any) -> dict[str, Any]:
        """Read back a closed corner's type, gap, ratio and open bend region."""
        raw = self._attempt(lambda: data.CornerType)
        gap = self._attempt(lambda: data.GapDistance)
        ratio = self._attempt(lambda: data.OverlapUnderlapRatio)
        return {
            "corner_type": _CORNER_TYPE_NAMES.get(raw, "other")
            if raw is not None
            else None,
            "gap_mm": None if gap is None else round(float(gap) * 1000.0, 6),
            "overlap_ratio": None if ratio is None else round(float(ratio), 6),
            "open_bend_region": self._attempt(lambda: data.OpenBendRegion),
        }

    async def add_closed_corner(
        self,
        face_points_mm: list[list[float]],
        corner_type: str = "overlap",
        gap_mm: float = DEFAULT_CORNER_GAP_MM,
        overlap_ratio: float | None = None,
        open_bend_region: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Close the corners at the flange end faces named by points; see base."""
        guard = self._sm_require_part("add_closed_corner")
        if guard is not None:
            return guard
        problem = check_closed_corner_inputs(
            face_points_mm, corner_type, gap_mm, overlap_ratio
        )
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            folded = self._sm_fold_if_flat()
            faces = self._sm_end_faces(face_points_mm)
            volume_before = self._sm_volume()
            model = _flag(
                self.currentModel, "ClearSelection2", "InsertSheetMetalClosedCorner"
            )
            model.ClearSelection2(True)
            picker = _BodyEntityPicker(self)
            for index, face in enumerate(faces):
                if not picker.select(face, index > 0, 0):
                    raise RuntimeError("Could not select the flange end face")
            before = _feature_count(self)
            model.InsertSheetMetalClosedCorner()
            model.ClearSelection2(True)
            count_after = _feature_count(self)
            if before is not None and count_after is not None and count_after <= before:
                raise RuntimeError(
                    "SOLIDWORKS built no closed corner; give points on the end "
                    "faces of flanges that meet at a corner, and build the "
                    "flanges as separate features (not one mitred edge flange)"
                )
            feature = self._sm_latest(_CORNER_FEATURE_TYPE)
            settings = self._sm_set_corner(
                feature, corner_type, gap_mm, overlap_ratio, open_bend_region
            )
            self._attempt(lambda: model.ForceRebuild3(True))
            return {
                **self._sm_result([str(feature.Name)], volume_before, folded),
                "faces": len(faces),
                **settings,
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_closed_corner", _build),  # type: ignore[attr-defined]
        )

    def _sm_set_corner(
        self,
        feature: Any,
        corner_type: str,
        gap_mm: float,
        overlap_ratio: float | None,
        open_bend_region: bool,
    ) -> dict[str, Any]:
        """Set the new corner's data; delete the corner if SOLIDWORKS refuses."""
        model = self.currentModel
        _flag(feature, "GetDefinition", "ModifyDefinition")
        data = _flag(
            feature.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess"
        )
        data.AccessSelections(model, _null_callout())
        committed = False
        try:
            data.CornerType = CORNER_TYPES[corner_type]
            data.GapDistance = gap_mm / 1000.0
            if overlap_ratio is not None:
                data.OverlapUnderlapRatio = overlap_ratio
            data.OpenBendRegion = bool(open_bend_region)
            committed = bool(feature.ModifyDefinition(data, model, _null_callout()))
        finally:
            if not committed:
                self._attempt(lambda: data.ReleaseSelectionAccess())
        if not committed:
            self._sm_delete_features([feature])
            raise RuntimeError(
                f"SOLIDWORKS did not accept the {corner_type} corner with a "
                f"{gap_mm:g} mm gap; the corner was removed. Try a smaller gap "
                "or another corner type"
            )
        return self._sm_corner_settings(
            self._attempt(lambda: feature.GetDefinition(), data)
        )

    # ------------------------------------------------------------------
    # sketched bend and jog
    # ------------------------------------------------------------------

    def _sm_line_sketch(
        self, face_point_mm: list[float], line_mm: list[list[float]]
    ) -> Any:
        """Sketch a line (mm, model coordinates) on the face through a point."""
        face = self._sm_end_faces([face_point_mm])[0]
        model = _flag(
            self.currentModel, "InsertSketch2", "GetActiveSketch2", "ClearSelection2"
        )
        model.ClearSelection2(True)
        if not _BodyEntityPicker(self).select(face, False, 0):
            raise RuntimeError("Could not select the face to sketch the bend line on")
        model.InsertSketch2(True)
        sketch = model.GetActiveSketch2()
        transform = sketch.ModelToSketchTransform  # a property, not a method
        maths = _flag(self.swApp.GetMathUtility(), "CreatePoint")  # type: ignore[attr-defined]

        def to_sketch(point: list[float]) -> list[float]:
            metres = [float(v) / 1000.0 for v in point]
            created = _flag(
                maths.CreatePoint(_double_array(metres)), "MultiplyTransform"
            )
            return list(created.MultiplyTransform(transform).ArrayData)

        a, b = to_sketch(line_mm[0]), to_sketch(line_mm[1])
        line = _flag(model.SketchManager, "CreateLine").CreateLine(
            a[0], a[1], 0, b[0], b[1], 0
        )
        model.InsertSketch2(True)
        model.ClearSelection2(True)
        sketch_feature = self._sm_latest("ProfileFeature")
        if line is None:
            self._sm_delete_features([sketch_feature])
            raise RuntimeError("SOLIDWORKS could not draw the bend line")
        return sketch_feature

    def _sm_sketched_bend(
        self,
        face_point_mm: list[float],
        line_mm: list[list[float]],
        fixed_point_mm: list[float],
        angle_deg: float,
        position: str,
        bend_radius_mm: float | None,
        flip: bool,
    ) -> Any:
        """Build one sketched bend; delete its sketch and raise if none builds."""
        sketch = self._sm_line_sketch(face_point_mm, line_mm)
        model = _flag(self.currentModel, "ClearSelection2")
        model.ClearSelection2(True)
        fixed = _flag(self._sm_end_faces([fixed_point_mm])[0], "GetClosestPointOn")
        target = [float(v) / 1000.0 for v in fixed_point_mm]
        closest = list(fixed.GetClosestPointOn(*target))[:3]
        extension = _flag(model.Extension, "SelectByID2")
        picked = extension.SelectByID2(
            str(sketch.Name), "SKETCH", 0, 0, 0, False, 0, _null_callout(), 0
        ) and extension.SelectByID2("", "FACE", *closest, True, 0, _null_callout(), 0)
        if picked and not _picked_passes_through(
            self, 2, (closest[0], closest[1], closest[2]), _PICK_TOLERANCE_MM / 1000.0
        ):
            self._sm_delete_features([sketch])
            raise LookupError(
                f"Could not pick the fixed face at {fixed_point_mm} mm; another "
                "face is in front of it in this view. Turn the view with set_view "
                "so that face is seen, or give a point you can see"
            )
        before = _feature_count(self)
        feature = None
        if picked:
            manager = _flag(model.FeatureManager, "InsertSheetMetal3dBend")
            feature = manager.InsertSheetMetal3dBend(
                math.radians(angle_deg),
                bend_radius_mm is None,
                (bend_radius_mm or 0.0) / 1000.0,
                bool(flip),
                BEND_POSITIONS[position],
                self._sm_part_allowance(),
            )
        model.ClearSelection2(True)
        count_after = _feature_count(self)
        if feature is None or (
            before is not None and count_after is not None and count_after <= before
        ):
            self._sm_delete_features([sketch])
            raise RuntimeError(
                "SOLIDWORKS built no sketched bend; the line must lie on the "
                "face and cross it, and the fixed point must be on the same "
                "face, on one side of the line"
            )
        self._attempt(lambda: model.ForceRebuild3(True))
        return feature

    async def add_sketched_bend(
        self,
        face_point_mm: list[float],
        line_mm: list[list[float]],
        fixed_point_mm: list[float],
        angle_deg: float = 90.0,
        position: str = "bend_centerline",
        bend_radius_mm: float | None = None,
        flip_direction: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Bend a face along a line; see the base adapter."""
        guard = self._sm_require_part("add_sketched_bend")
        if guard is not None:
            return guard
        problem = check_sketched_bend_inputs(
            face_point_mm, line_mm, fixed_point_mm, angle_deg, position, bend_radius_mm
        )
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            folded = self._sm_fold_if_flat()
            volume_before = self._sm_volume()
            feature = self._sm_sketched_bend(
                face_point_mm,
                line_mm,
                fixed_point_mm,
                angle_deg,
                position,
                bend_radius_mm,
                flip_direction,
            )
            return self._sm_result([str(feature.Name)], volume_before, folded)

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_sketched_bend", _build),  # type: ignore[attr-defined]
        )

    async def add_jog(
        self,
        face_point_mm: list[float],
        line_mm: list[list[float]],
        fixed_point_mm: list[float],
        offset_mm: float,
        offset_reference: str = "outside",
        position: str = "material_inside",
        angle_deg: float = 90.0,
        bend_radius_mm: float | None = None,
        flip_direction: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Jog a face along a line as two sketched bends; see the base adapter."""
        guard = self._sm_require_part("add_jog")
        if guard is not None:
            return guard
        problem = check_sketched_bend_inputs(
            face_point_mm, line_mm, fixed_point_mm, angle_deg, position, bend_radius_mm
        ) or check_jog_inputs(offset_mm, offset_reference, angle_deg)
        if problem:
            return _error(problem)
        if far_line(line_mm, fixed_point_mm, 1.0) is None:
            return _error("fixed_point_mm must not lie on the jog line")

        def _build() -> dict[str, Any]:
            params = self._sm_parameters()
            radius = bend_radius_mm or params["bend_radius_mm"]
            spacing = jog_line_spacing(
                offset_mm,
                offset_reference,
                params["thickness_mm"],
                radius,
                angle_deg,
                bend_allowance_mm(params, radius, angle_deg),
            )
            second = cast(
                "list[list[float]]", far_line(line_mm, fixed_point_mm, spacing)
            )
            folded = self._sm_fold_if_flat()
            volume_before = self._sm_volume()
            far = self._sm_sketched_bend(
                face_point_mm,
                second,
                fixed_point_mm,
                angle_deg,
                position,
                bend_radius_mm,
                not flip_direction,
            )
            try:
                near = self._sm_sketched_bend(
                    face_point_mm,
                    line_mm,
                    fixed_point_mm,
                    angle_deg,
                    position,
                    bend_radius_mm,
                    flip_direction,
                )
            except Exception:
                self._sm_delete_features([far])
                raise
            return {
                **self._sm_result(
                    [str(far.Name), str(near.Name)], volume_before, folded
                ),
                "route": "two_sketched_bends",
                "line_spacing_mm": round(spacing, 6),
                "second_line_mm": [[round(v, 6) for v in p] for p in second],
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_jog", _build),  # type: ignore[attr-defined]
        )
