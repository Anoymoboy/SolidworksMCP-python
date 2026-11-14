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
  ``None`` is a type mismatch and a VT_DISPATCH null builds nothing. New
  flanges and hems get a copy of the part's own calculation.
- bend calculation: set on the allowance at creation; changed later through
  every bend sub-feature (the Sheet-Metal feature's edit alone changes no
  bend). Gauge tables: ``UseGaugeTable``/``GaugeTablePath``/
  ``ThicknessTableName`` on the base flange data (pitfall #36).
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
# swSheetMetalReliefTypes_e: rectangular
_SW_RELIEF_RECTANGULAR = 1
# swInsertEdgeFlangeOptions_e
_SW_EDGE_FLANGE_USE_DEFAULT_RADIUS = 1
_SW_EDGE_FLANGE_USE_DEFAULT_RELIEF = 128
# swDeleteSelectionOptions_e: also delete the sketches a feature absorbed
_SW_DELETE_ABSORBED = 2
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
#: The bend calculations a caller can choose, by name.
BEND_CALCULATIONS = {name: value for value, name in BEND_ALLOWANCE_TYPES.items()}
_BEND_TABLE_SUFFIXES = (".btl", ".xls", ".xlsx")
# The parameters key that holds each calculation's value.
_SPEC_KEYS = {
    "k_factor": "k_factor",
    "bend_allowance": "bend_allowance_mm",
    "bend_deduction": "bend_deduction_mm",
    "bend_table": "bend_table_path",
}
#: K-factor used when neither the caller nor a gauge table gives one.
DEFAULT_K_FACTOR = 0.5

# Feature type names (IFeature.GetTypeName2) seen on SOLIDWORKS 2025.
_SHEET_METAL_TYPE = "SheetMetal"
_BASE_FLANGE_TYPE = "SMBaseFlange"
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
    thickness_mm: float | None,
    bend_radius_mm: float | None,
    k_factor: float | None,
    depth_mm: float | None,
    gauge_table_path: str | None = None,
    gauge: str | None = None,
) -> str | None:
    """Return why base-flange inputs are invalid, or ``None`` when they are fine.

    Args:
        thickness_mm: Sheet thickness; ``None`` only with a gauge.
        bend_radius_mm: Default inside bend radius; ``None`` only with a gauge.
        k_factor: Neutral-axis position, between 0 and 1, or ``None``.
        depth_mm: Extrusion depth for an open profile, or ``None``.
        gauge_table_path: Gauge table file, or ``None``.
        gauge: Gauge name in that table, or ``None``.

    Returns:
        str | None: The problem, or ``None``.
    """
    if (gauge_table_path is None) != (gauge is None):
        return "gauge_table_path and gauge go together: give both or neither"
    if gauge is not None:
        if thickness_mm is not None:
            return "Leave thickness_mm out with a gauge; the gauge table sets it"
    elif thickness_mm is None or bend_radius_mm is None:
        return "thickness_mm and bend_radius_mm are required without a gauge"
    if thickness_mm is not None and thickness_mm <= 0:
        return "thickness_mm must be greater than 0"
    if bend_radius_mm is not None and bend_radius_mm < 0:
        return "bend_radius_mm must not be negative"
    if k_factor is not None and not 0 < k_factor < 1:
        return "k_factor must be between 0 and 1"
    if depth_mm is not None and depth_mm <= 0:
        return "depth_mm must be greater than 0"
    return None


def check_bend_calculation(
    bend_calculation: str,
    k_factor: float | None = None,
    bend_allowance_mm: float | None = None,
    bend_deduction_mm: float | None = None,
    bend_table_path: str | None = None,
) -> str | None:
    """Return why a bend calculation is incomplete or invalid, or ``None``.

    Args:
        bend_calculation: A key of :data:`BEND_CALCULATIONS`.
        k_factor: K-factor (``k_factor``), between 0 and 1.
        bend_allowance_mm: Bend allowance (``bend_allowance``), above 0.
        bend_deduction_mm: Bend deduction (``bend_deduction``).
        bend_table_path: Bend table file (``bend_table``).

    Returns:
        str | None: The problem, or ``None``.
    """
    if bend_calculation not in BEND_CALCULATIONS:
        return f"bend_calculation must be one of {sorted(BEND_CALCULATIONS)}"
    given = {
        "k_factor": k_factor,
        "bend_allowance_mm": bend_allowance_mm,
        "bend_deduction_mm": bend_deduction_mm,
        "bend_table_path": bend_table_path,
    }
    for name, value in given.items():
        if value is not None and name != _SPEC_KEYS[bend_calculation]:
            return f"{name} does not apply to bend_calculation {bend_calculation!r}"
    if k_factor is not None and not 0 < k_factor < 1:
        return "k_factor must be between 0 and 1"
    if bend_calculation == "bend_allowance":
        if bend_allowance_mm is None or bend_allowance_mm <= 0:
            return "bend_allowance needs bend_allowance_mm greater than 0"
    elif bend_calculation == "bend_deduction":
        if bend_deduction_mm is None:
            return "bend_deduction needs bend_deduction_mm"
    elif bend_calculation == "bend_table":
        if not bend_table_path:
            return "bend_table needs bend_table_path"
        if not bend_table_path.lower().endswith(_BEND_TABLE_SUFFIXES):
            return "bend_table_path must be a .btl, .xls or .xlsx bend table"
    return None


def bend_calculation_spec(
    bend_calculation: str,
    k_factor: float | None = None,
    bend_allowance_mm: float | None = None,
    bend_deduction_mm: float | None = None,
    bend_table_path: str | None = None,
) -> dict[str, Any]:
    """The checked bend calculation as one dict the adapter builds from.

    Args:
        bend_calculation: A key of :data:`BEND_CALCULATIONS`.
        k_factor: K-factor, or ``None`` for :data:`DEFAULT_K_FACTOR`.
        bend_allowance_mm: Bend allowance.
        bend_deduction_mm: Bend deduction.
        bend_table_path: Bend table file.

    Returns:
        dict[str, Any]: ``type`` plus the one value that type uses.
    """
    spec: dict[str, Any] = {"type": bend_calculation}
    if bend_calculation == "k_factor":
        spec["k_factor"] = DEFAULT_K_FACTOR if k_factor is None else k_factor
    elif bend_calculation == "bend_allowance":
        spec["bend_allowance_mm"] = bend_allowance_mm
    elif bend_calculation == "bend_deduction":
        spec["bend_deduction_mm"] = bend_deduction_mm
    else:
        spec["bend_table_path"] = bend_table_path
    return spec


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


def outer_to_inner_sharp(
    length_mm: float, angle_deg: float, thickness_mm: float
) -> float:
    """A flange length measured to the outer virtual sharp, as an inner-sharp one.

    One edge flange feature over several edges measures its length to the
    inner virtual sharp whatever ``OffsetDimType`` says, at creation or
    through ``ModifyDefinition`` (SW 2025, ``probe_flange_faults.py``), so the
    adapter converts: along the flange the outer virtual sharp lies
    ``t * tan(angle / 2)`` beyond the inner one.

    Args:
        length_mm: Length from the outer virtual sharp to the flange tip.
        angle_deg: Flange (bend) angle, more than 0 and less than 180.
        thickness_mm: Sheet thickness.

    Returns:
        float: The same flange's length to the inner virtual sharp.
    """
    return length_mm - thickness_mm * math.tan(math.radians(angle_deg) / 2.0)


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


def _unread_calculation(kind: str = "other") -> dict[str, Any]:
    """A calculation payload of ``kind`` with every value still unknown."""
    return {"bend_allowance_type": kind, **dict.fromkeys(_SPEC_KEYS.values())}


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

    def _sm_top_features(self) -> list[Any]:
        """The active model's top-level features, in tree order."""
        out: list[Any] = []
        model = self.currentModel
        feature = self._attempt(lambda: _flag(model, "FirstFeature").FirstFeature())
        while feature is not None:
            _flag(feature, "GetNextFeature", "Select2")
            out.append(feature)
            feature = self._attempt(lambda f=feature: f.GetNextFeature())
        return out

    def _sm_remove_new_features(self, existing: set[str]) -> None:
        """Delete every top-level feature not named in ``existing`` (best effort).

        Uses ``DeleteSelection2(swDelete_Absorbed)`` so a flange goes with the
        profile sketches it absorbed; ``EditDelete`` if that is refused.
        """
        new = [f for f in self._sm_top_features() if str(f.Name) not in existing]
        if not new:
            return
        model = _flag(self.currentModel, "ClearSelection2", "EditDelete")
        model.ClearSelection2(True)
        for index, feature in enumerate(new):
            self._attempt(lambda f=feature, i=index: f.Select2(i > 0, 0))
        extension = _flag(model.Extension, "DeleteSelection2")
        if not self._attempt(lambda: extension.DeleteSelection2(_SW_DELETE_ABSORBED)):
            self._attempt(lambda: model.EditDelete())
        model.ClearSelection2(True)
        self._attempt(lambda: model.ForceRebuild3(True))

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

    def _sm_bend_allowance(self, spec: dict[str, Any]) -> Any:
        """A new ``ICustomBendAllowance`` from a :func:`bend_calculation_spec`."""
        manager = _flag(self.currentModel.FeatureManager, "CreateCustomBendAllowance")
        allowance = manager.CreateCustomBendAllowance()
        kind = spec["type"]
        allowance.Type = BEND_CALCULATIONS[kind]
        if kind == "k_factor":
            allowance.KFactor = spec["k_factor"]
        elif kind == "bend_allowance":
            allowance.BendAllowance = spec["bend_allowance_mm"] / 1000.0
        elif kind == "bend_deduction":
            allowance.BendDeduction = spec["bend_deduction_mm"] / 1000.0
        else:
            allowance.BendTableFile = spec["bend_table_path"]
        return allowance

    def _sm_part_allowance(self) -> Any:
        """An allowance matching the part's own calculation, for a new bend.

        Flange and hem calls take an explicit allowance; giving them the
        part's keeps a bend-deduction part's new bends on bend deduction
        (a K 0.5 allowance here added 0.21 mm to a flat length, SW 2025).
        """
        params = self._sm_parameters()
        kind = params["bend_allowance_type"]
        key = _SPEC_KEYS.get(kind)
        if key is None or params[key] is None:
            return self._sm_bend_allowance(bend_calculation_spec("k_factor"))
        return self._sm_bend_allowance({"type": kind, key: params[key]})

    def _sm_parameters(self) -> dict[str, Any]:
        """Read the part's sheet metal parameters; LookupError without any.

        Thickness and radius come from the Sheet-Metal feature. The bend
        calculation comes from the Base-Flange's own allowance, which is the
        one SOLIDWORKS updates when the calculation is changed (the
        Sheet-Metal feature's copy keeps its first value, SW 2025); the
        Sheet-Metal feature is the fallback for parts without one.
        """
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
        base = next(
            (f for f in features if self._sm_type(f) == _BASE_FLANGE_TYPE), None
        )
        base_data = None
        if base is not None:
            base_data = _flag(
                self._attempt(lambda: base.GetDefinition()), "GetCustomBendAllowance"
            )
        calculation = (
            self._sm_read_allowance(base_data)
            or self._sm_read_allowance(data, legacy=True)
            or _unread_calculation()
        )
        flat = next(
            (f for f in features if self._sm_type(f) == _FLAT_PATTERN_TYPE), None
        )
        suppressed = None if flat is None else _is_suppressed(self, flat)
        gauge = self._sm_read_gauge(base_data)
        return {
            "thickness_mm": round(float(data.Thickness) * 1000.0, 6),
            "bend_radius_mm": round(float(data.BendRadius) * 1000.0, 6),
            **calculation,
            **gauge,
            "flattened": None if suppressed is None else not suppressed,
            "bend_count": sum(1 for f in features if self._sm_type(f) in _BEND_TYPES),
        }

    def _sm_read_allowance(
        self, data: Any, legacy: bool = False
    ) -> dict[str, Any] | None:
        """The bend calculation ``data`` holds, or ``None`` when unreadable.

        Args:
            data: A feature definition with ``GetCustomBendAllowance``.
            legacy: Also read the Sheet-Metal feature's own properties
                (``BendAllowanceType``, ``KFactor``, ``BendAllowance``).
        """
        if data is None:
            return None
        allowance = self._attempt(lambda: data.GetCustomBendAllowance())
        raw_type = self._attempt(lambda: allowance.Type)
        if legacy:
            raw_type = self._attempt(lambda: data.BendAllowanceType, raw_type)
        if raw_type is None:
            return None
        kind = allowance_type_name(raw_type)

        def number(*sources: Any, scale: float = 1.0) -> float | None:
            for source in sources:
                if source is not None:
                    return round(float(source) * scale, 6)
            return None

        def read(obj: Any, name: str) -> Any:
            return self._attempt(lambda: getattr(obj, name))

        out = _unread_calculation(kind)
        if kind == "k_factor":
            legacy_k = read(data, "KFactor") if legacy else None
            out["k_factor"] = number(legacy_k, read(allowance, "KFactor"))
        elif kind == "bend_allowance":
            legacy_ba = read(data, "BendAllowance") if legacy else None
            out["bend_allowance_mm"] = number(
                legacy_ba, read(allowance, "BendAllowance"), scale=1000.0
            )
        elif kind == "bend_deduction":
            legacy_bd = read(data, "BendAllowance") if legacy else None
            out["bend_deduction_mm"] = number(
                legacy_bd, read(allowance, "BendDeduction"), scale=1000.0
            )
        elif kind == "bend_table":
            path = read(allowance, "BendTableFile") or (
                read(data, "BendTableFile") if legacy else None
            )
            out["bend_table_path"] = str(path) if path else None
        return out

    def _sm_read_gauge(self, base_data: Any) -> dict[str, Any]:
        """The gauge table and gauge the Base-Flange uses, if any."""
        used = (
            base_data is not None
            and self._attempt(lambda: base_data.UseGaugeTable) is True
        )
        if not used:
            return {"gauge_table_path": None, "gauge": None}
        return {
            "gauge_table_path": self._attempt(lambda: base_data.GaugeTablePath),
            "gauge": self._attempt(lambda: base_data.ThicknessTableName),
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
                    "curved; edge flanges and hems need a straight edge (through "
                    "its API, SOLIDWORKS builds no edge, miter or swept flange "
                    "along a curved edge)"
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
        thickness_mm: float | None = None,
        bend_radius_mm: float | None = None,
        k_factor: float | None = None,
        depth_mm: float | None = None,
        reverse_thickness: bool = False,
        bend_calculation: str = "k_factor",
        bend_allowance_mm: float | None = None,
        bend_deduction_mm: float | None = None,
        bend_table_path: str | None = None,
        gauge_table_path: str | None = None,
        gauge: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a base flange from a sketch; see the base adapter."""
        guard = self._sm_require_part("create_base_flange")
        if guard is not None:
            return guard
        problem = check_base_flange_inputs(
            thickness_mm, bend_radius_mm, k_factor, depth_mm, gauge_table_path, gauge
        ) or check_bend_calculation(
            bend_calculation,
            k_factor,
            bend_allowance_mm,
            bend_deduction_mm,
            bend_table_path,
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
            table_k = None
            if gauge_table_path is not None and gauge is not None:
                table_k = self._sm_check_gauge(
                    manager, gauge_table_path, gauge, bend_radius_mm
                )
            spec = bend_calculation_spec(
                bend_calculation,
                table_k if k_factor is None else k_factor,
                bend_allowance_mm,
                bend_deduction_mm,
                bend_table_path,
            )
            data = _flag(manager.CreateDefinition(_SW_FM_BASE_FLANGE), "Initialize")
            # Override = True: the part keeps this calculation. Leaving it to a
            # gauge table's own bend data made the part unflattenable (SW 2025).
            data.Initialize(
                False,
                True,
                self._sm_bend_allowance(spec),
                False,
                _SW_RELIEF_RECTANGULAR,
                True,
                0.5,
                0.0,
                0.0,
            )
            if gauge is not None:
                data.UseGaugeTable = True
                data.GaugeTablePath = gauge_table_path
                data.ThicknessTableName = gauge
                if bend_radius_mm is not None:
                    data.TableRadius = bend_radius_mm / 1000.0
            else:
                data.Thickness = cast(float, thickness_mm) / 1000.0
                data.BendRadius = cast(float, bend_radius_mm) / 1000.0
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
                "parameters": self._sm_check_calculation(spec["type"]),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("create_base_flange", _build),  # type: ignore[attr-defined]
        )

    def _sm_check_gauge(
        self, manager: Any, path: str, gauge: str, bend_radius_mm: float | None
    ) -> float | None:
        """Check ``gauge`` (and a radius) against the table; return its K-factor.

        Reads the table through a scratch definition that is never built, so
        a bad gauge fails before anything is made. SOLIDWORKS silently falls
        back to the table's first gauge for a name it does not list (SW 2025).

        Returns:
            float | None: The table's K-factor, or ``None`` when it gives none
            (``TableKFactor`` is -1 for bend-table gauge tables).
        """
        data = _flag(
            manager.CreateDefinition(_SW_FM_BASE_FLANGE),
            "GetTableThicknesses",
            "GetTableRadii",
        )
        data.UseGaugeTable = True
        data.GaugeTablePath = path
        gauges = [str(g) for g in (self._attempt(data.GetTableThicknesses) or ())]
        if not gauges:
            raise ValueError(
                f"SOLIDWORKS read no gauges from {path!r}; give a sheet metal "
                "gauge table (.xlsx) that exists on this machine"
            )
        if gauge not in gauges:
            raise ValueError(
                f"{gauge!r} is not in the gauge table; it lists {', '.join(gauges)}"
            )
        data.ThicknessTableName = gauge
        radii = [
            round(float(r) * 1000.0, 6)
            # GetTableRadii needs the gauge; bare it raises "Parameter not optional".
            for r in (self._attempt(lambda: data.GetTableRadii(gauge)) or ())
        ]
        if (
            bend_radius_mm is not None
            and radii
            and not any(math.isclose(r, bend_radius_mm, abs_tol=1e-6) for r in radii)
        ):
            listed = ", ".join(f"{r:g}" for r in radii)
            raise ValueError(
                f"{gauge} has no {bend_radius_mm:g} mm bend radius; the table "
                f"lists {listed} mm"
            )
        table_k = self._attempt(lambda: data.TableKFactor)
        if isinstance(table_k, (int, float)) and 0 < table_k < 1:
            return float(table_k)
        return None

    def _sm_check_calculation(self, wanted: str) -> dict[str, Any]:
        """Read the parameters back; RuntimeError when the calculation differs."""
        params = self._sm_parameters()
        if params["bend_allowance_type"] != wanted:
            raise RuntimeError(
                f"SOLIDWORKS kept the bend calculation "
                f"{params['bend_allowance_type']!r} instead of {wanted!r}"
            )
        return params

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

    async def set_sheet_metal_bend_parameters(
        self,
        bend_calculation: str,
        k_factor: float | None = None,
        bend_allowance_mm: float | None = None,
        bend_deduction_mm: float | None = None,
        bend_table_path: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Change the part's bend calculation; see the base adapter.

        SOLIDWORKS 2025 ignores a changed allowance on the Sheet-Metal feature
        for bends that exist (it returns True and the flat length stays):
        each bend sub-feature takes the new allowance itself. The Sheet-Metal
        edit is still made, since it is what updates the Base-Flange's record
        that later flanges and :meth:`get_sheet_metal_parameters` read.
        """
        guard = self._sm_require_part("set_sheet_metal_bend_parameters")
        if guard is not None:
            return guard
        problem = check_bend_calculation(
            bend_calculation,
            k_factor,
            bend_allowance_mm,
            bend_deduction_mm,
            bend_table_path,
        )
        if problem:
            return _error(problem)
        spec = bend_calculation_spec(
            bend_calculation,
            k_factor,
            bend_allowance_mm,
            bend_deduction_mm,
            bend_table_path,
        )

        def _change() -> dict[str, Any]:
            self._sm_parameters()  # LookupError when not sheet metal
            folded = self._sm_fold_if_flat()
            changed = 0
            for feature in self._sm_features():
                kind = self._sm_type(feature)
                if kind == _SHEET_METAL_TYPE or kind in _BEND_TYPES:
                    self._sm_set_allowance(feature, spec)
                    changed += kind in _BEND_TYPES
            self._attempt(lambda: self.currentModel.ForceRebuild3(True))
            return {
                "bends_changed": changed,
                "folded_first": folded,
                "parameters": self._sm_check_calculation(bend_calculation),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("set_sheet_metal_bend_parameters", _change),  # type: ignore[attr-defined]
        )

    def _sm_set_allowance(self, feature: Any, spec: dict[str, Any]) -> None:
        """Give one feature (Sheet-Metal or a bend) a new allowance."""
        model = self.currentModel
        _flag(feature, "GetDefinition", "ModifyDefinition")
        data = _flag(
            feature.GetDefinition(),
            "AccessSelections",
            "ReleaseSelectionAccess",
            "SetCustomBendAllowance",
        )
        data.AccessSelections(model, _null_callout())
        modified = False
        try:
            data.SetCustomBendAllowance(self._sm_bend_allowance(spec))
            modified = bool(feature.ModifyDefinition(data, model, _null_callout()))
        finally:
            # A successful ModifyDefinition ends the access; anything else must
            # release it, or SOLIDWORKS leaves the part rolled back (0 bodies).
            if not modified:
                self._attempt(lambda: data.ReleaseSelectionAccess())
        if not modified:
            raise RuntimeError(
                f"SOLIDWORKS did not accept the new bend calculation on {feature.Name}"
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
        start_offset_mm: float | None = None,
        end_offset_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add edge flanges, one per edge or one over all; see the base adapter."""
        from .sheet_metal_flange_edits import FlangeProfileEditor, check_offsets

        guard = self._sm_require_part("add_edge_flange")
        if guard is not None:
            return guard
        offsets = start_offset_mm is not None or end_offset_mm is not None
        problem = (
            check_edge_points(edge_points_mm)
            or check_edge_flange_inputs(
                length_mm, angle_deg, length_reference, position, bend_radius_mm, gap_mm
            )
            or check_offsets(start_offset_mm, end_offset_mm)
        )
        if not problem and offsets and one_feature and len(edge_points_mm) > 1:
            problem = (
                "start_offset_mm and end_offset_mm apply to separate flanges; "
                "give them without one_feature"
            )
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            folded = self._sm_fold_if_flat()
            edges = self._sm_edges(edge_points_mm)
            volume_before = self._sm_volume()
            # Every flange rebuilds the body, which invalidates edges looked up
            # before it, so separate flanges look their edge up just in time.
            groups: list[Any] = (
                [edges] if one_feature else [[point] for point in edge_points_mm]
            )
            length, reference = length_mm, length_reference
            params = self._sm_parameters()
            thickness = float(params["thickness_mm"] or 0.0)
            if reference == "tangent_bend":
                radius = (
                    bend_radius_mm
                    if bend_radius_mm is not None
                    else float(params["bend_radius_mm"] or 0.0)
                )
                length = tangent_to_outer_sharp(length_mm, angle_deg, radius, thickness)
                reference = "outer_virtual_sharp"
            if one_feature and reference == "outer_virtual_sharp":
                length = outer_to_inner_sharp(length, angle_deg, thickness)
                reference = "inner_virtual_sharp"
                if length <= 0:
                    raise ValueError(
                        f"A {length_mm:g} mm flange is too short for one feature at "
                        f"{angle_deg:g} degrees: it must be longer than "
                        f"{length_mm - length:.3f} mm"
                    )
            existing = {str(f.Name) for f in self._sm_top_features()}
            try:
                names = [
                    self._sm_edge_flange_feature(
                        group if one_feature else self._sm_edges(group),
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
                profiles = []
                if offsets:
                    editor = FlangeProfileEditor(self)
                    finder = _flag(self.currentModel, "FeatureByName")
                    for name in names:
                        profiles.append(
                            editor.reshape(
                                finder.FeatureByName(name),
                                start_offset_mm,
                                end_offset_mm,
                            )
                        )
            except Exception:
                # All or nothing: remove the flanges (and leftover profile
                # sketches) this call made before the failure.
                self._sm_remove_new_features(existing)
                raise
            result = self._sm_result(names, volume_before, folded)
            if offsets:
                result["start_offset_mm"] = start_offset_mm or 0.0
                result["end_offset_mm"] = end_offset_mm or 0.0
                result["profiles"] = profiles
            return result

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
            self._sm_part_allowance(),
        )
        self._sm_check_built(feature, before, "edge flange")
        # The profile only roughs the length in; set it exactly, with the
        # corner gap and side-bend trimming the caller asked for.
        _flag(feature, "GetDefinition", "ModifyDefinition")
        data = feature.GetDefinition()
        # Write the reference with the length, so the definition states it.
        data.OffsetDimType = FLANGE_LENGTH_REFERENCES[length_reference]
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
        inset_start_mm: float = 0.0,
        inset_end_mm: float = 0.0,
        miter_gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a hem on the edges; see the base adapter."""
        from .sheet_metal_hems import HemWidthSplitter, check_hem_width_inputs

        guard = self._sm_require_part("add_hem")
        if guard is not None:
            return guard
        problem = (
            check_edge_points(edge_points_mm)
            or check_hem_inputs(
                hem_type, position, length_mm, gap_mm, angle_deg, radius_mm
            )
            or check_hem_width_inputs(inset_start_mm, inset_end_mm, miter_gap_mm)
        )
        if problem:
            return _error(problem)
        inset = bool(inset_start_mm or inset_end_mm)

        def _build() -> dict[str, Any]:
            params = self._sm_parameters()
            # InsertSheetMetalHem2 builds nothing with a zero radius, even for
            # hem types that do not use it (seen live on SW 2025).
            hem_radius_mm = radius_mm or params["bend_radius_mm"] or 0.5
            folded = self._sm_fold_if_flat()
            edges = self._sm_edges(edge_points_mm)
            volume_before = self._sm_volume()
            existing = {str(f.Name) for f in self._sm_top_features()}
            splits: list[dict[str, Any]] = []
            try:
                if inset:
                    splitter = HemWidthSplitter(self)
                    splits = [
                        splitter.split(edge, inset_start_mm, inset_end_mm)
                        for edge in edges
                    ]
                    edges = self._sm_edges([s["middle_mm"] for s in splits])
                feature = self._sm_insert_hem(
                    edges,
                    hem_type,
                    position,
                    length_mm,
                    gap_mm,
                    angle_deg,
                    hem_radius_mm,
                    miter_gap_mm,
                )
            except Exception:
                self._sm_remove_new_features(existing)
                raise
            self._attempt(lambda: self.currentModel.ForceRebuild3(True))
            result = self._sm_result([str(feature.Name)], volume_before, folded)
            result["width_route"] = "split_line" if inset else "full_edge"
            result["miter_gap_mm"] = float(miter_gap_mm)
            if inset:
                result["inset_start_mm"] = float(inset_start_mm)
                result["inset_end_mm"] = float(inset_end_mm)
                result["hem_edges_mm"] = [s["hem_edge_mm"] for s in splits]
            return result

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_hem", _build),  # type: ignore[attr-defined]
        )

    def _sm_insert_hem(
        self,
        edges: list[Any],
        hem_type: str,
        position: str,
        length_mm: float,
        gap_mm: float,
        angle_deg: float,
        hem_radius_mm: float,
        miter_gap_mm: float,
    ) -> Any:
        """Select ``edges`` and insert the hem; the feature, or raise."""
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
            miter_gap_mm / 1000.0,
            self._sm_part_allowance(),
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
        return feature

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
                self._sm_part_allowance(),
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
