"""Sheet metal: base flange, edge flange, hem, parameters and flat state.

Pure helpers (validation, unit conversion, enum mapping) come first and are
shared with the mock adapter; :class:`SolidWorksSheetMetalMixin` holds the
COM code. Call sequences were found live on SOLIDWORKS 2025
(``spikes/sheet_metal/``):

- base flange: ``IFeatureManager.CreateDefinition(swFmBaseFlange)`` +
  ``IBaseFlangeFeatureData.Initialize`` + ``CreateFeature`` with the sketch
  selected. The obsolete ``InsertSheetMetalBaseFlange2`` builds nothing.
- edge flange: ``IModelDoc2.InsertSketchForEdgeFlange``, draw the profile on
  the edge (``SketchUseEdge`` plus three lines), then
  ``IFeatureManager.InsertSheetMetalEdgeFlange2``; the exact length is set
  afterwards through ``IEdgeFlangeFeatureData.OffsetDistance``. An empty
  profile builds a feature that adds no material.
- hem: ``IFeatureManager.InsertSheetMetalHem2`` with the edge selected.
- miter flange: a reference plane perpendicular to the first edge through its
  end vertex, the profile line sketched on it, then the sketch selected under
  mark 4 and every edge of the chain (bend arcs too) under mark 1 for
  ``IFeatureManager.InsertSheetMetalMiterFlange``. Mitred edge flanges over the
  same chain extend over the bends and weigh more (sheet metal benchmark Q1, 2026-11-11).
- every bend-allowance argument is a real ``ICustomBendAllowance``: Python
  ``None`` is a type mismatch and a VT_DISPATCH null builds nothing.
- flatten/fold: unsuppress/suppress the Flat-Pattern feature (``SetBendState``
  only works on old-style sheet metal parts).
"""

from __future__ import annotations

import math
from typing import Any, cast

from ..base import AdapterResult, AdapterResultStatus
from .features import (
    _BodyEntityPicker,
    _feature_count,
    _is_suppressed,
    _null_callout,
    _select_feature_by_name,
)

# swFeatureNameID_e
_SW_FM_BASE_FLANGE = 34
# swBendAllowanceTypes_e
_SW_BEND_ALLOWANCE_K_FACTOR = 2
# swSheetMetalReliefTypes_e: rectangular
_SW_RELIEF_RECTANGULAR = 1
# swInsertEdgeFlangeOptions_e
_SW_EDGE_FLANGE_USE_DEFAULT_RADIUS = 1
_SW_EDGE_FLANGE_USE_DEFAULT_RELIEF = 128
# swRefPlaneReferenceConstraints_e
_SW_REF_PLANE_PERPENDICULAR = 2
_SW_REF_PLANE_COINCIDENT = 4
# Selection marks InsertSheetMetalMiterFlange reads (found live, SW 2025).
_MITER_SKETCH_MARK = 4
_MITER_EDGE_MARK = 1
#: Rip gap used when the caller gives none.
DEFAULT_MITER_GAP_MM = 0.1
# How far an edge point may lie from the edge it names.
_PICK_TOLERANCE_MM = 0.5

#: swHemTypes_e
HEM_TYPES = {"open": 0, "closed": 1, "tear_drop": 2, "rolled": 3}
#: swHemPositionTypes_e (Inside = 0, Outside = 1; inside keeps the fold within
#: the edge, as "material inside" does for a flange)
HEM_POSITIONS = {"inside": 0, "outside": 1}
#: swFlangePositionTypes_e
FLANGE_POSITIONS = {
    "material_inside": 1,
    "material_outside": 2,
    "bend_outside": 3,
}
#: swFlangeDimTypes_e
FLANGE_LENGTH_REFERENCES = {
    "outer_virtual_sharp": 1,
    "inner_virtual_sharp": 2,
    "tangent_bend": 3,
}
#: swBendAllowanceTypes_e -> the names the tools report
BEND_ALLOWANCE_TYPES = {
    1: "bend_table",
    2: "k_factor",
    3: "bend_allowance",
    4: "bend_deduction",
}

# Feature type names (IFeature.GetTypeName2) seen on SOLIDWORKS 2025.
_SHEET_METAL_TYPE = "SheetMetal"
_FLAT_PATTERN_TYPE = "FlatPattern"
_BEND_TYPES = frozenset({"OneBend", "SketchBend"})


def allowance_type_name(value: Any) -> str:
    """Name a ``swBendAllowanceTypes_e`` value.

    Args:
        value: The raw value SOLIDWORKS returned.

    Returns:
        str: ``k_factor``, ``bend_allowance``, ``bend_deduction``,
        ``bend_table`` or ``other``.
    """
    try:
        return BEND_ALLOWANCE_TYPES.get(int(value), "other")
    except (TypeError, ValueError):
        return "other"


def check_base_flange_inputs(
    thickness_mm: float,
    bend_radius_mm: float,
    k_factor: float,
    depth_mm: float | None,
) -> str | None:
    """Return why base-flange inputs are invalid, or ``None`` when they are fine.

    Args:
        thickness_mm: Sheet thickness.
        bend_radius_mm: Default inside bend radius.
        k_factor: Neutral-axis position, between 0 and 1.
        depth_mm: Extrusion depth for an open profile, or ``None``.

    Returns:
        str | None: The problem, or ``None``.
    """
    if thickness_mm <= 0:
        return "thickness_mm must be greater than 0"
    if bend_radius_mm < 0:
        return "bend_radius_mm must not be negative"
    if not 0 < k_factor < 1:
        return "k_factor must be between 0 and 1"
    if depth_mm is not None and depth_mm <= 0:
        return "depth_mm must be greater than 0"
    return None


def check_edge_points(edge_points_mm: list[list[float]]) -> str | None:
    """Return why a list of edge points is invalid, or ``None``.

    Args:
        edge_points_mm: ``[x, y, z]`` points in mm.

    Returns:
        str | None: The problem, or ``None``.
    """
    if not edge_points_mm:
        return "Give at least one edge point"
    for point in edge_points_mm:
        if len(point) != 3:
            return f"Each edge point needs x, y and z, got {point!r}"
    return None


def check_edge_flange_inputs(
    length_mm: float,
    angle_deg: float,
    length_reference: str,
    position: str,
    bend_radius_mm: float | None,
    gap_mm: float | None = None,
) -> str | None:
    """Return why edge-flange inputs are invalid, or ``None``.

    Args:
        length_mm: Flange length.
        angle_deg: Flange angle, more than 0 and less than 180.
        length_reference: A key of :data:`FLANGE_LENGTH_REFERENCES`.
        position: A key of :data:`FLANGE_POSITIONS`.
        bend_radius_mm: Optional radius override.
        gap_mm: Optional corner gap between flanges of one feature.

    Returns:
        str | None: The problem, or ``None``.
    """
    if gap_mm is not None and gap_mm < 0:
        return "gap_mm must not be negative"
    if length_mm <= 0:
        return "length_mm must be greater than 0"
    if not 0 < angle_deg < 180:
        return "angle_deg must be more than 0 and less than 180"
    if length_reference not in FLANGE_LENGTH_REFERENCES:
        return f"length_reference must be one of {sorted(FLANGE_LENGTH_REFERENCES)}"
    if position not in FLANGE_POSITIONS:
        return f"position must be one of {sorted(FLANGE_POSITIONS)}"
    if bend_radius_mm is not None and bend_radius_mm < 0:
        return "bend_radius_mm must not be negative"
    return None


def tangent_to_outer_sharp(
    length_mm: float, angle_deg: float, radius_mm: float, thickness_mm: float
) -> float:
    """A flange length measured to the bend tangent, as an outer-virtual-sharp one.

    SOLIDWORKS builds nothing for ``swFlangeDimTypeBendTangentArc`` through
    ``InsertSheetMetalEdgeFlange2`` and ignores it in ``ModifyDefinition``
    (probed on SW 2025), so the adapter converts: the bend tangent lies
    ``(r + t) * tan(angle / 2)`` inside the outer virtual sharp.

    Args:
        length_mm: Length from the bend tangent to the flange tip.
        angle_deg: Flange (bend) angle, more than 0 and less than 180.
        radius_mm: Inside bend radius.
        thickness_mm: Sheet thickness.

    Returns:
        float: The same flange's length to the outer virtual sharp.
    """
    setback = (radius_mm + thickness_mm) * math.tan(math.radians(angle_deg) / 2.0)
    return length_mm + setback


def check_hem_inputs(
    hem_type: str,
    position: str,
    length_mm: float,
    gap_mm: float,
    angle_deg: float,
    radius_mm: float,
) -> str | None:
    """Return why hem inputs are invalid, or ``None``.

    Args:
        hem_type: A key of :data:`HEM_TYPES`.
        position: A key of :data:`HEM_POSITIONS`.
        length_mm: Hem length (open and closed hems).
        gap_mm: Gap (open hem).
        angle_deg: Angle (tear drop and rolled hems).
        radius_mm: Radius (tear drop and rolled hems).

    Returns:
        str | None: The problem, or ``None``.
    """
    if hem_type not in HEM_TYPES:
        return f"hem_type must be one of {sorted(HEM_TYPES)}"
    if position not in HEM_POSITIONS:
        return f"position must be one of {sorted(HEM_POSITIONS)}"
    if hem_type in ("open", "closed") and length_mm <= 0:
        return "length_mm must be greater than 0"
    if hem_type == "open" and gap_mm <= 0:
        return "gap_mm must be greater than 0 for an open hem"
    if hem_type in ("tear_drop", "rolled"):
        if radius_mm <= 0:
            return "radius_mm must be greater than 0 for a tear drop or rolled hem"
        if not 0 < angle_deg <= 360:
            return "angle_deg must be more than 0 and at most 360"
    return None


def check_miter_flange_inputs(
    profile_mm: list[list[float]],
    gap_mm: float,
    position: str,
    bend_radius_mm: float | None,
) -> str | None:
    """Return why miter-flange inputs are invalid, or ``None``.

    Args:
        profile_mm: Start and end of the profile line, ``[x, y, z]`` in mm.
        gap_mm: Rip gap at the corners.
        position: A key of :data:`FLANGE_POSITIONS`.
        bend_radius_mm: Optional radius override.

    Returns:
        str | None: The problem, or ``None``.
    """
    if len(profile_mm) != 2 or any(len(point) != 3 for point in profile_mm):
        return "profile_mm needs two [x, y, z] points: the start and the end"
    if math.dist(profile_mm[0], profile_mm[1]) <= 0:
        return "profile_mm start and end must differ"
    if gap_mm < 0:
        return "gap_mm must not be negative"
    if position not in FLANGE_POSITIONS:
        return f"position must be one of {sorted(FLANGE_POSITIONS)}"
    if bend_radius_mm is not None and bend_radius_mm < 0:
        return "bend_radius_mm must not be negative"
    return None


def _dispatch_array(items: list[Any]) -> Any:
    """Wrap COM objects as the VT_ARRAY | VT_DISPATCH SOLIDWORKS expects.

    Args:
        items: The dispatches.

    Returns:
        Any: A ``VARIANT``, or the plain list when pywin32 is unavailable
        (mock and Linux runs, where no real COM call is made).
    """
    try:
        import pythoncom
        from win32com.client import VARIANT
    except ImportError:
        return list(items)
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, list(items))


def _double_array(values: list[float]) -> Any:
    """Wrap floats as the VT_ARRAY | VT_R8 ``IMathUtility.CreatePoint`` expects.

    Args:
        values: The numbers.

    Returns:
        Any: A ``VARIANT``, or the plain list when pywin32 is unavailable.
    """
    try:
        import pythoncom
        from win32com.client import VARIANT
    except ImportError:
        return list(values)
    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(v) for v in values])


def _error(message: str) -> AdapterResult[Any]:
    return AdapterResult(status=AdapterResultStatus.ERROR, error=message)


def _flag(obj: Any, *names: str) -> Any:
    """Flag the named members as methods (late binding) and return ``obj``."""
    if obj is not None:
        from .. import sw_type_info

        sw_type_info.flag_members(obj, *names)
    return obj


class SolidWorksSheetMetalMixin:
    """Sheet metal operations for :class:`PyWin32Adapter`."""

    currentModel: Any
    _attempt: Any

    # ------------------------------------------------------------------
    # helpers (run inside a COM operation)
    # ------------------------------------------------------------------

    def _sm_features(self) -> list[Any]:
        """Every top-level feature and sub-feature of the active model."""
        out: list[Any] = []
        model = self.currentModel
        feature = self._attempt(lambda: _flag(model, "FirstFeature").FirstFeature())
        while feature is not None:
            _flag(
                feature,
                "GetTypeName2",
                "GetNextFeature",
                "GetDefinition",
                "GetFirstSubFeature",
                "GetNextSubFeature",
                "Select2",
            )
            out.append(feature)
            sub = self._attempt(lambda f=feature: f.GetFirstSubFeature())
            while sub is not None:
                _flag(sub, "GetTypeName2", "GetNextSubFeature")
                out.append(sub)
                sub = self._attempt(lambda s=sub: s.GetNextSubFeature())
            feature = self._attempt(lambda f=feature: f.GetNextFeature())
        return out

    def _sm_type(self, feature: Any) -> str:
        return str(self._attempt(lambda: feature.GetTypeName2(), default="") or "")

    def _sm_first(self, type_name: str) -> Any:
        for feature in self._sm_features():
            if self._sm_type(feature) == type_name:
                return feature
        return None

    def _sm_volume(self) -> float | None:
        """The model's volume in mm³, or ``None`` when unreadable."""
        extension = _flag(
            self._attempt(lambda: self.currentModel.Extension), "CreateMassProperty"
        )
        props = self._attempt(lambda: extension.CreateMassProperty())
        volume = self._attempt(lambda: props.Volume)
        if not isinstance(volume, (int, float)):
            return None
        return round(float(volume) * 1e9, 4)

    def _sm_bend_allowance(self, k_factor: float) -> Any:
        manager = _flag(self.currentModel.FeatureManager, "CreateCustomBendAllowance")
        allowance = manager.CreateCustomBendAllowance()
        allowance.Type = _SW_BEND_ALLOWANCE_K_FACTOR
        allowance.KFactor = k_factor
        return allowance

    def _sm_parameters(self) -> dict[str, Any]:
        """Read the Sheet-Metal feature's parameters; LookupError without one."""
        features = self._sm_features()
        sheet_metal = next(
            (f for f in features if self._sm_type(f) == _SHEET_METAL_TYPE), None
        )
        if sheet_metal is None:
            raise LookupError(
                "The active part is not sheet metal (it has no Sheet-Metal "
                "feature); start one with create_base_flange"
            )
        data = _flag(sheet_metal.GetDefinition(), "GetCustomBendAllowance")
        allowance_type = allowance_type_name(
            self._attempt(lambda: data.BendAllowanceType)
        )
        allowance = self._attempt(lambda: data.GetCustomBendAllowance())
        value: float | None = None
        if allowance_type == "k_factor":
            raw = self._attempt(lambda: data.KFactor)
            if raw is None and allowance is not None:
                raw = self._attempt(lambda: allowance.KFactor)
            value = None if raw is None else round(float(raw), 6)
        elif allowance_type in ("bend_allowance", "bend_deduction"):
            raw = self._attempt(lambda: data.BendAllowance)
            value = None if raw is None else round(float(raw) * 1000.0, 6)
        flat = next(
            (f for f in features if self._sm_type(f) == _FLAT_PATTERN_TYPE), None
        )
        suppressed = None if flat is None else _is_suppressed(self, flat)
        return {
            "thickness_mm": round(float(data.Thickness) * 1000.0, 6),
            "bend_radius_mm": round(float(data.BendRadius) * 1000.0, 6),
            "bend_allowance_type": allowance_type,
            "k_factor": value if allowance_type == "k_factor" else None,
            "bend_allowance_mm": value
            if allowance_type in ("bend_allowance", "bend_deduction")
            else None,
            "flattened": None if suppressed is None else not suppressed,
            "bend_count": sum(1 for f in features if self._sm_type(f) in _BEND_TYPES),
        }

    def _sm_require_part(self, operation: str) -> AdapterResult[Any] | None:
        return cast(
            "AdapterResult[Any] | None",
            self._require_doc_type({1}, operation),  # type: ignore[attr-defined]
        )

    def _sm_fold_if_flat(self) -> bool:
        """Fold the part when it is flattened; True when it was."""
        flat = self._sm_first(_FLAT_PATTERN_TYPE)
        if flat is None or _is_suppressed(self, flat) is not False:
            return False
        self._sm_set_flat_pattern(flat, suppress=True)
        return True

    def _sm_set_flat_pattern(self, flat: Any, suppress: bool) -> None:
        model = self.currentModel
        model.ClearSelection2(True)
        if not flat.Select2(False, 0):
            raise RuntimeError("Could not select the Flat-Pattern feature")
        member = "EditSuppress2" if suppress else "EditUnsuppress2"
        self._get_attr_or_call(model, member)  # type: ignore[attr-defined]
        model.ClearSelection2(True)
        self._attempt(lambda: model.EditRebuild3())

    def _sm_edges(self, edge_points_mm: list[list[float]]) -> list[Any]:
        """Resolve each point (mm) to the linear edge it lies on."""
        self._attempt(lambda: self.currentModel.ForceRebuild3(True))
        picker = _BodyEntityPicker(self)
        edges = []
        for point in edge_points_mm:
            x, y, z = (float(v) / 1000.0 for v in point)
            nearest = picker.nearest("GetEdges", (x, y, z))
            if nearest is None or nearest[1] * 1000.0 > _PICK_TOLERANCE_MM:
                raise LookupError(
                    f"No edge passes through ({point[0]:g}, {point[1]:g}, "
                    f"{point[2]:g}) mm; give a point on a straight edge of the "
                    "sheet metal body"
                )
            edge = _flag(nearest[0], "GetCurve", "Select4")
            curve = _flag(self._attempt(lambda e=edge: e.GetCurve()), "IsLine")
            if curve is not None and self._attempt(lambda c=curve: c.IsLine()) is False:
                raise LookupError(
                    f"The edge at ({point[0]:g}, {point[1]:g}, {point[2]:g}) mm is "
                    "curved; sheet metal flanges and hems need a straight edge"
                )
            edges.append(edge)
        return edges

    def _sm_check_built(
        self, feature: Any, count_before: int | None, what: str, hint: str = ""
    ) -> None:
        count_after = _feature_count(self)
        if feature is None or (
            count_before is not None
            and count_after is not None
            and count_after <= count_before
        ):
            raise RuntimeError(
                f"SOLIDWORKS accepted the {what} but built no feature; check that "
                f"the edges are free edges of the sheet metal body{hint}"
            )

    # ------------------------------------------------------------------
    # operations
    # ------------------------------------------------------------------

    async def create_base_flange(
        self,
        sketch_name: str,
        thickness_mm: float,
        bend_radius_mm: float,
        k_factor: float = 0.5,
        depth_mm: float | None = None,
        reverse_thickness: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a base flange from a sketch; see the base adapter."""
        guard = self._sm_require_part("create_base_flange")
        if guard is not None:
            return guard
        problem = check_base_flange_inputs(
            thickness_mm, bend_radius_mm, k_factor, depth_mm
        )
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            if self._sm_first(_SHEET_METAL_TYPE) is not None:
                raise ValueError(
                    "The part already has a base flange; a second base flange "
                    "(a tab) is not supported in this version"
                )
            sketch = _select_feature_by_name(self, sketch_name)
            if sketch is None:
                raise LookupError(f"No sketch named {sketch_name!r}")
            _flag(sketch, "GetSpecificFeature2")
            closed = self._sketch_is_closed(sketch)
            if not closed and depth_mm is None:
                raise ValueError(
                    f"{sketch_name} is an open profile, so depth_mm is required"
                )
            before = _feature_count(self)
            manager = _flag(
                self.currentModel.FeatureManager, "CreateDefinition", "CreateFeature"
            )
            data = _flag(manager.CreateDefinition(_SW_FM_BASE_FLANGE), "Initialize")
            data.Initialize(
                False,
                True,
                self._sm_bend_allowance(k_factor),
                False,
                _SW_RELIEF_RECTANGULAR,
                True,
                0.5,
                0.0,
                0.0,
            )
            data.Thickness = thickness_mm / 1000.0
            data.BendRadius = bend_radius_mm / 1000.0
            if reverse_thickness:
                data.ReverseThickness = True
            if not closed and depth_mm is not None:
                data.D1EndConditionDistance = depth_mm / 1000.0
            feature = manager.CreateFeature(data)
            self._sm_check_built(feature, before, "base flange")
            self._attempt(lambda: self.currentModel.ForceRebuild3(True))
            return {
                "feature": feature.Name,
                "profile": "closed" if closed else "open",
                "volume_mm3": self._sm_volume(),
                "parameters": self._sm_parameters(),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("create_base_flange", _build),  # type: ignore[attr-defined]
        )

    def _sketch_is_closed(self, sketch_feature: Any) -> bool:
        """True when every sketch point is shared by two segments' ends."""
        sketch = _flag(
            self._attempt(lambda: sketch_feature.GetSpecificFeature2()),
            "GetSketchContours",
            "GetSketchSegments",
        )
        contours = self._attempt(lambda: sketch.GetSketchContours()) or ()
        if contours:
            closed = []
            for contour in contours:
                _flag(contour, "IsClosed")
                closed.append(bool(self._attempt(lambda c=contour: c.IsClosed())))
            return all(closed)
        return True

    async def get_sheet_metal_parameters(self) -> AdapterResult[dict[str, Any]]:
        """Read the active part's sheet metal parameters; see the base adapter."""
        guard = self._sm_require_part("get_sheet_metal_parameters")
        if guard is not None:
            return guard
        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation(  # type: ignore[attr-defined]
                "get_sheet_metal_parameters", self._sm_parameters
            ),
        )

    async def set_sheet_metal_flat(self, flat: bool) -> AdapterResult[dict[str, Any]]:
        """Flatten or fold the active part; see the base adapter."""
        guard = self._sm_require_part("set_sheet_metal_flat")
        if guard is not None:
            return guard

        def _toggle() -> dict[str, Any]:
            self._sm_parameters()  # LookupError when not sheet metal
            feature = self._sm_first(_FLAT_PATTERN_TYPE)
            if feature is None:
                raise LookupError("The part has no Flat-Pattern feature to toggle")
            was_flat = _is_suppressed(self, feature) is False
            if was_flat != flat:
                self._sm_set_flat_pattern(feature, suppress=not flat)
            params = self._sm_parameters()
            if params["flattened"] is not None and params["flattened"] != flat:
                raise RuntimeError(
                    "SOLIDWORKS did not "
                    + ("flatten" if flat else "fold")
                    + " the part"
                )
            return {
                "flattened": params["flattened"],
                "changed": was_flat != flat,
                "volume_mm3": self._sm_volume(),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("set_sheet_metal_flat", _toggle),  # type: ignore[attr-defined]
        )

    async def add_edge_flange(
        self,
        edge_points_mm: list[list[float]],
        length_mm: float,
        angle_deg: float = 90.0,
        length_reference: str = "outer_virtual_sharp",
        position: str = "material_inside",
        bend_radius_mm: float | None = None,
        one_feature: bool = False,
        gap_mm: float | None = None,
        trim_side_bends: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add edge flanges, one per edge or one over all; see the base adapter."""
        guard = self._sm_require_part("add_edge_flange")
        if guard is not None:
            return guard
        problem = check_edge_points(edge_points_mm) or check_edge_flange_inputs(
            length_mm, angle_deg, length_reference, position, bend_radius_mm, gap_mm
        )
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            folded = self._sm_fold_if_flat()
            edges = self._sm_edges(edge_points_mm)
            volume_before = self._sm_volume()
            groups = [edges] if one_feature else [[edge] for edge in edges]
            length, reference = length_mm, length_reference
            if reference == "tangent_bend":
                params = self._sm_parameters()
                radius = (
                    bend_radius_mm
                    if bend_radius_mm is not None
                    else float(params["bend_radius_mm"] or 0.0)
                )
                length = tangent_to_outer_sharp(
                    length_mm, angle_deg, radius, float(params["thickness_mm"] or 0.0)
                )
                reference = "outer_virtual_sharp"
            names = [
                self._sm_edge_flange_feature(
                    group,
                    length,
                    angle_deg,
                    reference,
                    position,
                    bend_radius_mm,
                    gap_mm,
                    trim_side_bends,
                )
                for group in groups
            ]
            return self._sm_result(names, volume_before, folded)

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_edge_flange", _build),  # type: ignore[attr-defined]
        )

    def _sm_edge_flange_feature(
        self,
        edges: list[Any],
        length_mm: float,
        angle_deg: float,
        length_reference: str,
        position: str,
        bend_radius_mm: float | None,
        gap_mm: float | None,
        trim_side_bends: bool | None,
    ) -> str:
        """One edge flange feature over ``edges``, one profile sketch per edge.

        SOLIDWORKS mitres the corners where the flanges of one feature meet,
        leaving ``gap_mm`` between them.
        """
        model = _flag(self.currentModel, "ForceRebuild3")
        angle = math.radians(angle_deg)
        length = length_mm / 1000.0
        before = _feature_count(self)
        sketches = [self._sm_flange_profile(edge, angle, length) for edge in edges]

        options = _SW_EDGE_FLANGE_USE_DEFAULT_RELIEF
        if bend_radius_mm is None:
            options += _SW_EDGE_FLANGE_USE_DEFAULT_RADIUS
        manager = _flag(model.FeatureManager, "InsertSheetMetalEdgeFlange2")
        feature = manager.InsertSheetMetalEdgeFlange2(
            _dispatch_array(edges),
            _dispatch_array(sketches),
            options,
            angle,
            (bend_radius_mm or 0.0) / 1000.0,
            FLANGE_POSITIONS[position],
            length,
            0,
            0.0,
            0.0,
            0.0,
            FLANGE_LENGTH_REFERENCES[length_reference],
            self._sm_bend_allowance(self._sm_k_factor()),
        )
        self._sm_check_built(feature, before, "edge flange")
        # The profile only roughs the length in; set it exactly, with the
        # corner gap and side-bend trimming the caller asked for.
        _flag(feature, "GetDefinition", "ModifyDefinition")
        data = feature.GetDefinition()
        data.OffsetDistance = length
        if gap_mm is not None:
            data.GapDistance = gap_mm / 1000.0
        if trim_side_bends is not None:
            data.UsePositionTrimSideBends = bool(trim_side_bends)
        if not feature.ModifyDefinition(data, model, _null_callout()):
            raise RuntimeError(
                "SOLIDWORKS did not accept the flange length, gap or side-bend trim"
            )
        self._attempt(lambda: model.ForceRebuild3(True))
        return str(feature.Name)

    def _sm_flange_profile(self, edge: Any, angle: float, length: float) -> Any:
        """Draw the edge flange profile sketch on ``edge``; return the sketch."""
        model = _flag(
            self.currentModel,
            "InsertSketchForEdgeFlange",
            "EditSketch",
            "GetActiveSketch2",
            "InsertSketch2",
            "SetAddToDB",
            "SetDisplayWhenAdded",
            "ClearSelection2",
        )
        profile = model.InsertSketchForEdgeFlange(edge, angle, False)
        if profile is None:
            raise RuntimeError("SOLIDWORKS could not start the edge flange profile")
        _flag(profile, "Select2")
        profile.Select2(False, 0)
        model.EditSketch()
        sketch = _flag(model.GetActiveSketch2(), "GetSketchSegments")
        edge.Select4(False, _null_callout())
        sketch_manager = _flag(model.SketchManager, "SketchUseEdge", "CreateLine")
        if not sketch_manager.SketchUseEdge(False):
            model.InsertSketch2(True)
            raise RuntimeError("SOLIDWORKS could not use the edge in the profile")
        line = _flag(sketch.GetSketchSegments()[0], "GetStartPoint2", "GetEndPoint2")
        start, end = line.GetStartPoint2(), line.GetEndPoint2()
        model.SetAddToDB(True)
        model.SetDisplayWhenAdded(False)
        try:
            sketch_manager.CreateLine(start.X, start.Y, 0, start.X, start.Y + length, 0)
            sketch_manager.CreateLine(
                start.X, start.Y + length, 0, end.X, end.Y + length, 0
            )
            sketch_manager.CreateLine(end.X, end.Y + length, 0, end.X, end.Y, 0)
        finally:
            model.SetDisplayWhenAdded(True)
            model.SetAddToDB(False)
        model.InsertSketch2(True)
        model.ClearSelection2(True)
        return sketch

    def _sm_k_factor(self) -> float:
        params = self._sm_parameters()
        return float(params["k_factor"] or 0.5)

    def _sm_result(
        self, names: list[str], volume_before: float | None, folded: bool
    ) -> dict[str, Any]:
        params = self._sm_parameters()
        return {
            "features": names,
            "volume_before_mm3": volume_before,
            "volume_after_mm3": self._sm_volume(),
            "bend_count": params["bend_count"],
            "folded_first": folded,
        }

    async def add_hem(
        self,
        edge_points_mm: list[list[float]],
        hem_type: str = "closed",
        position: str = "inside",
        length_mm: float = 0.0,
        gap_mm: float = 0.0,
        angle_deg: float = 0.0,
        radius_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a hem on the edges; see the base adapter."""
        guard = self._sm_require_part("add_hem")
        if guard is not None:
            return guard
        problem = check_edge_points(edge_points_mm) or check_hem_inputs(
            hem_type, position, length_mm, gap_mm, angle_deg, radius_mm
        )
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            params = self._sm_parameters()
            k_factor = float(params["k_factor"] or 0.5)
            # InsertSheetMetalHem2 builds nothing with a zero radius, even for
            # hem types that do not use it (seen live on SW 2025).
            hem_radius_mm = radius_mm or params["bend_radius_mm"] or 0.5
            folded = self._sm_fold_if_flat()
            edges = self._sm_edges(edge_points_mm)
            volume_before = self._sm_volume()
            model = self.currentModel
            model.ClearSelection2(True)
            for index, edge in enumerate(edges):
                if not edge.Select4(index > 0, _null_callout()):
                    raise RuntimeError("Could not select the hem edge")
            before = _feature_count(self)
            manager = _flag(model.FeatureManager, "InsertSheetMetalHem2")
            feature = manager.InsertSheetMetalHem2(
                HEM_TYPES[hem_type],
                HEM_POSITIONS[position],
                False,
                length_mm / 1000.0,
                gap_mm / 1000.0,
                math.radians(angle_deg),
                hem_radius_mm / 1000.0,
                0.0,
                self._sm_bend_allowance(k_factor),
                True,
                _SW_RELIEF_RECTANGULAR,
                0,
                True,
                0.5,
                0.0,
                0.0,
            )
            other = "inside" if position == "outside" else "outside"
            self._sm_check_built(feature, before, "hem", f", or try position {other!r}")
            self._attempt(lambda: model.ForceRebuild3(True))
            return self._sm_result([str(feature.Name)], volume_before, folded)

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_hem", _build),  # type: ignore[attr-defined]
        )

    async def add_miter_flange(
        self,
        edge_points_mm: list[list[float]],
        profile_mm: list[list[float]],
        gap_mm: float = DEFAULT_MITER_GAP_MM,
        trim_side_bends: bool = False,
        position: str = "material_inside",
        bend_radius_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add one miter flange along an edge chain; see the base adapter."""
        guard = self._sm_require_part("add_miter_flange")
        if guard is not None:
            return guard
        problem = check_edge_points(edge_points_mm) or check_miter_flange_inputs(
            profile_mm, gap_mm, position, bend_radius_mm
        )
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            folded = self._sm_fold_if_flat()
            edges = self._sm_chain_edges(edge_points_mm)
            volume_before = self._sm_volume()
            start, end = ([v / 1000.0 for v in point] for point in profile_mm)
            plane = self._sm_profile_plane(edges[0], start)
            sketch = self._sm_profile_sketch(plane, start, end)
            model = _flag(self.currentModel, "ClearSelection2")
            model.ClearSelection2(True)
            _flag(sketch, "Select2").Select2(False, _MITER_SKETCH_MARK)
            picker = _BodyEntityPicker(self)
            for edge in edges:
                picker.select(edge, True, _MITER_EDGE_MARK)
            before = _feature_count(self)
            manager = _flag(model.FeatureManager, "InsertSheetMetalMiterFlange")
            feature = manager.InsertSheetMetalMiterFlange(
                bend_radius_mm is None,
                (bend_radius_mm or 0.0) / 1000.0,
                gap_mm / 1000.0,
                True,
                True,
                0.5,
                0.0,
                0.0,
                _SW_RELIEF_RECTANGULAR,
                bool(trim_side_bends),
                FLANGE_POSITIONS[position],
                0.0,
                0.0,
                self._sm_bend_allowance(self._sm_k_factor()),
            )
            if feature is None:
                self._sm_delete_features([sketch, plane])
            self._sm_check_built(
                feature,
                before,
                "miter flange",
                "; start the profile on an end of the first edge, and give "
                "every edge of the chain, bends included",
            )
            self._attempt(lambda: model.ForceRebuild3(True))
            return self._sm_result([str(feature.Name)], volume_before, folded)

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_miter_flange", _build),  # type: ignore[attr-defined]
        )

    def _sm_chain_edges(self, edge_points_mm: list[list[float]]) -> list[Any]:
        """Resolve each point (mm) to the edge it lies on, straight or curved."""
        self._attempt(lambda: self.currentModel.ForceRebuild3(True))
        picker = _BodyEntityPicker(self)
        edges = []
        for point in edge_points_mm:
            target = tuple(float(v) / 1000.0 for v in point)
            nearest = picker.nearest("GetEdges", target)
            if nearest is None or nearest[1] * 1000.0 > _PICK_TOLERANCE_MM:
                raise LookupError(
                    f"No edge passes through ({point[0]:g}, {point[1]:g}, "
                    f"{point[2]:g}) mm; give a point on each edge of the chain"
                )
            edges.append(nearest[0])
        return edges

    def _sm_profile_plane(self, edge: Any, start: list[float]) -> Any:
        """A plane perpendicular to ``edge`` through its end vertex at ``start``."""
        model = _flag(self.currentModel, "ClearSelection2")
        _flag(edge, "GetStartVertex", "GetEndVertex")
        best = None
        for vertex in (edge.GetStartVertex(), edge.GetEndVertex()):
            if vertex is None:
                continue
            point = list(_flag(vertex, "GetPoint").GetPoint())[:3]
            distance = math.dist(point, start)
            if best is None or distance < best[1]:
                best = (vertex, distance)
        if best is None or best[1] * 1000.0 > _PICK_TOLERANCE_MM:
            raise LookupError(
                "The profile must start at an end of the first edge in edge_points_mm"
            )
        model.ClearSelection2(True)
        picker = _BodyEntityPicker(self)
        picker.select(edge, False, 0)
        picker.select(best[0], True, 1)
        manager = _flag(model.FeatureManager, "InsertRefPlane")
        made = manager.InsertRefPlane(
            _SW_REF_PLANE_PERPENDICULAR, 0, _SW_REF_PLANE_COINCIDENT, 0, 0, 0
        )
        if made is None:
            raise RuntimeError("SOLIDWORKS could not make the profile plane")
        return self._sm_latest("RefPlane")

    def _sm_profile_sketch(
        self, plane: Any, start: list[float], end: list[float]
    ) -> Any:
        """Sketch the profile line from ``start`` to ``end`` (m) on ``plane``."""
        model = _flag(
            self.currentModel, "InsertSketch2", "GetActiveSketch2", "ClearSelection2"
        )
        model.ClearSelection2(True)
        _flag(plane, "Select2").Select2(False, 0)
        model.InsertSketch2(True)
        sketch = model.GetActiveSketch2()
        transform = sketch.ModelToSketchTransform  # a property, not a method
        maths = _flag(self.swApp.GetMathUtility(), "CreatePoint")

        def to_sketch(point: list[float]) -> list[float]:
            created = _flag(
                maths.CreatePoint(_double_array(point)), "MultiplyTransform"
            )
            return list(created.MultiplyTransform(transform).ArrayData)

        a, b = to_sketch(start), to_sketch(end)
        line = _flag(model.SketchManager, "CreateLine").CreateLine(
            a[0], a[1], 0, b[0], b[1], 0
        )
        model.InsertSketch2(True)
        model.ClearSelection2(True)
        if line is None:
            raise RuntimeError("SOLIDWORKS could not draw the miter flange profile")
        return self._sm_latest("ProfileFeature")

    def _sm_latest(self, type_name: str) -> Any:
        """The newest feature of ``type_name`` (Flat-Pattern always stays last)."""
        finder = _flag(self.currentModel, "FeatureByPositionReverse")
        for index in range(12):
            feature = finder.FeatureByPositionReverse(index)
            if feature is None:
                break
            if _flag(feature, "GetTypeName2").GetTypeName2() == type_name:
                return feature
        raise RuntimeError(f"SOLIDWORKS made no {type_name} feature")

    def _sm_delete_features(self, features: list[Any]) -> None:
        """Delete ``features`` (best effort), leaving the part as it was."""
        model = _flag(self.currentModel, "ClearSelection2", "EditDelete")
        model.ClearSelection2(True)
        for index, feature in enumerate(features):
            _flag(feature, "Select2").Select2(index > 0, 0)
        self._attempt(lambda: model.EditDelete())
