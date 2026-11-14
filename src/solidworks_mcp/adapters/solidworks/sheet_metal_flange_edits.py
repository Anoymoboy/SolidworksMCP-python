"""Edge flange profile edits and per-flange bend radius (complete-sheet-metal-topics phase 7).

Measured on SOLIDWORKS 2025 (``spikes/sheet_metal/probe_flange_profile.py``;
pitfall #50):

- An edge flange's profile sketch (its first ``ProfileFeature`` sub-feature)
  holds its bottom line on the edge with one ``USEEDGE`` relation. Its points
  will not move while that relation stands; with the profile's lines deleted
  and redrawn, any outline whose bottom side lies on the edge builds: offsets
  (70 of 100 mm wide), a trapezoid, a five-sided outline (exact volume).
- ``IEdgeFlangeFeatureData.Edges`` still returns the full base edge after an
  offset, so offsets are measured from its ends; ``OffsetDistance`` still sets
  the length afterwards.
- A custom relief: ``UseDefaultBendRelief`` False, ``AutoReliefType``,
  ``UseReliefRatio`` False, ``ReliefWidth``, ``ReliefDepth``.
- One flange's radius: ``UseDefaultBendRadius`` False, ``BendRadius``, and its
  own ``ICustomBendAllowance``; R5 K 0.5 flattened to the hand calculation.
"""

from __future__ import annotations

import math
from typing import Any, cast

from ..base import AdapterResult
from .features import _null_callout
from .io import _byref_bool
from .sheet_metal import (
    SolidWorksSheetMetalMixin,
    _double_array,
    _error,
    _flag,
    bend_calculation_spec,
    check_bend_calculation,
)
from .sheet_metal_hems import ordered_ends

EDGE_FLANGE_TYPE = "EdgeFlange"
#: swSheetMetalReliefTypes_e
RELIEF_TYPES = {"rectangular": 1, "tear": 2, "obround": 3}
_SW_SKETCH_LINE = 0
#: How close (mm) a point must be to a side of the profile to move with it.
_SIDE_MM = 1e-3


def _finite(*values: float | None) -> bool:
    return all(v is None or math.isfinite(v) for v in values)


def check_offsets(
    start_offset_mm: float | None, end_offset_mm: float | None
) -> str | None:
    """Return a problem with flange offsets, or ``None``."""
    for name, value in (
        ("start_offset_mm", start_offset_mm),
        ("end_offset_mm", end_offset_mm),
    ):
        if value is not None and (not math.isfinite(value) or value < 0):
            return f"{name} must be 0 or more"
    return None


def check_profile(profile_mm: list[list[float]]) -> str | None:
    """Return a problem with a flange outline in ``[u, v]`` mm, or ``None``."""
    if len(profile_mm) < 3 or any(len(p) != 2 for p in profile_mm):
        return "profile_mm needs 3 or more [u, v] points"
    if not all(math.isfinite(float(v)) for p in profile_mm for v in p):
        return "profile_mm needs numbers"
    if any(float(p[1]) < 0 for p in profile_mm):
        return "profile_mm's v (distance from the edge) must be 0 or more"
    count = len(profile_mm)
    on_edge = [
        i
        for i in range(count)
        if float(profile_mm[i][1]) == 0 and float(profile_mm[(i + 1) % count][1]) == 0
    ]
    if not on_edge:
        return (
            "profile_mm needs one side on the edge: two neighbouring points with v = 0"
        )
    return None


def check_edit_inputs(
    start_offset_mm: float | None = None,
    end_offset_mm: float | None = None,
    length_mm: float | None = None,
    profile_mm: list[list[float]] | None = None,
    relief_type: str | None = None,
    relief_width_mm: float | None = None,
    relief_depth_mm: float | None = None,
) -> str | None:
    """Return a problem with ``edit_flange_profile`` inputs, or ``None``."""
    offsets = start_offset_mm is not None or end_offset_mm is not None
    sizes = relief_width_mm is not None or relief_depth_mm is not None
    if not (offsets or length_mm is not None or profile_mm or relief_type or sizes):
        return "Nothing to change: give offsets, length_mm, profile_mm or a relief"
    problem = check_offsets(start_offset_mm, end_offset_mm)
    if problem:
        return problem
    if length_mm is not None and not (math.isfinite(length_mm) and length_mm > 0):
        return "length_mm must be more than 0"
    if profile_mm is not None:
        if offsets or length_mm is not None:
            return "profile_mm sets the whole outline; give it without offsets or length_mm"
        problem = check_profile(profile_mm)
        if problem:
            return problem
    if relief_type is not None and relief_type not in RELIEF_TYPES:
        return f"relief_type must be one of {sorted(RELIEF_TYPES)}"
    if sizes:
        if relief_type not in ("rectangular", "obround"):
            return "relief_width_mm and relief_depth_mm need relief_type rectangular or obround"
        for name, value in (
            ("relief_width_mm", relief_width_mm),
            ("relief_depth_mm", relief_depth_mm),
        ):
            if value is not None and not (math.isfinite(value) and value > 0):
                return f"{name} must be more than 0"
    return None


def check_bend_radius_inputs(radius_mm: float) -> str | None:
    """Return a problem with a flange's bend radius, or ``None``."""
    if not (_finite(radius_mm) and radius_mm > 0):
        return "radius_mm must be more than 0"
    return None


class FlangeProfileEditor:
    """Redraw an edge flange's profile, for the PyWin32 adapter."""

    def __init__(self, adapter: Any) -> None:
        self._adapter = adapter

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        return self._adapter._attempt(fn, default)

    # -- reading ----------------------------------------------------------------

    def base_edge(self, feature: Any) -> tuple[list[float], list[float]]:
        """The flange's base edge (mm), start first, read from its definition."""
        model = self._adapter.currentModel
        data = _flag(
            _flag(feature, "GetDefinition").GetDefinition(),
            "AccessSelections",
            "ReleaseSelectionAccess",
            "GetEdgeCount",
        )
        data.AccessSelections(model, _null_callout())
        try:
            count = int(self._attempt(lambda: data.GetEdgeCount(), 0) or 0)
            edges = self._attempt(lambda: data.Edges)
            edge = (list(edges) if isinstance(edges, (list, tuple)) else [edges])[0]
            ends = []
            if count == 1 and edge is not None:
                _flag(edge, "GetStartVertex", "GetEndVertex")
                for vertex in (edge.GetStartVertex(), edge.GetEndVertex()):
                    point = self._attempt(
                        lambda v=vertex: _flag(v, "GetPoint").GetPoint()
                    )
                    if point:
                        ends.append([float(c) * 1000.0 for c in list(point)[:3]])
        finally:
            self._attempt(lambda: data.ReleaseSelectionAccess())
        if count != 1:
            raise ValueError(
                f"{feature.Name} runs along {count} edges; profile edits need a "
                "flange on one edge (add_edge_flange without one_feature)"
            )
        if len(ends) != 2:
            raise RuntimeError(f"Could not read the edge {feature.Name} is on")
        return ordered_ends(ends[0], ends[1])

    def profile(self, feature: Any) -> tuple[Any, Any]:
        """The flange's profile sketch: (sub-feature, sketch)."""
        sub = _flag(feature, "GetFirstSubFeature").GetFirstSubFeature()
        while sub is not None:
            _flag(
                sub,
                "GetTypeName2",
                "GetNextSubFeature",
                "GetSpecificFeature2",
                "Select2",
            )
            if sub.GetTypeName2() == "ProfileFeature":
                sketch = _flag(sub.GetSpecificFeature2(), "GetSketchSegments")
                return sub, sketch
            sub = sub.GetNextSubFeature()
        raise RuntimeError(f"{feature.Name} has no profile sketch")

    def lines(
        self, sketch: Any
    ) -> list[tuple[tuple[float, float], tuple[float, float]]]:
        """The profile's lines in sketch metres."""
        out = []
        for segment in sketch.GetSketchSegments() or ():
            _flag(segment, "GetType", "GetStartPoint2", "GetEndPoint2")
            if segment.GetType() != _SW_SKETCH_LINE:
                raise ValueError(
                    "The flange's profile has curves; profile edits handle "
                    "straight-sided profiles only"
                )
            a, b = segment.GetStartPoint2(), segment.GetEndPoint2()
            out.append(((float(a.X), float(a.Y)), (float(b.X), float(b.Y))))
        return out

    def to_sketch(self, sketch: Any, point_mm: list[float]) -> tuple[float, float]:
        """A model point (mm) in the sketch's coordinates (metres)."""
        maths = _flag(self._adapter.swApp.GetMathUtility(), "CreatePoint")
        created = _flag(
            maths.CreatePoint(_double_array([v / 1000.0 for v in point_mm])),
            "MultiplyTransform",
        )
        data = list(created.MultiplyTransform(sketch.ModelToSketchTransform).ArrayData)
        return float(data[0]), float(data[1])

    # -- writing ----------------------------------------------------------------

    def redraw(self, feature: Any, lines: list[Any]) -> None:
        """Replace the profile's lines with ``lines`` (sketch metres) and rebuild."""
        sub, sketch = self.profile(feature)
        model = _flag(
            self._adapter.currentModel,
            "ClearSelection2",
            "EditSketch",
            "EditDelete",
            "InsertSketch2",
            "SetAddToDB",
            "ForceRebuild3",
        )
        model.ClearSelection2(True)
        sub.Select2(False, 0)
        model.EditSketch()
        model.ClearSelection2(True)
        for index, segment in enumerate(sketch.GetSketchSegments() or ()):
            _flag(segment, "Select4").Select4(index > 0, _null_callout())
        model.EditDelete()
        manager = _flag(model.SketchManager, "CreateLine")
        model.SetAddToDB(True)
        try:
            drawn = sum(
                manager.CreateLine(a[0], a[1], 0, b[0], b[1], 0) is not None
                for a, b in lines
            )
        finally:
            model.SetAddToDB(False)
        model.InsertSketch2(True)
        model.ClearSelection2(True)
        self._attempt(lambda: model.ForceRebuild3(True))
        if drawn < len(lines):
            raise RuntimeError("SOLIDWORKS could not draw the flange's new profile")

    def failed(self, feature: Any) -> bool:
        """Whether the flange fails to rebuild, or the part lost its body."""
        warning = _byref_bool()
        code = self._attempt(
            lambda: _flag(feature, "GetErrorCode2").GetErrorCode2(warning), 0
        )
        error = (
            isinstance(code, (int, float))
            and int(code) != 0
            and not bool(getattr(warning, "value", False))
        )
        return error or not self._adapter._sm_volume()

    def reshape(
        self,
        feature: Any,
        start_offset_mm: float | None = None,
        end_offset_mm: float | None = None,
        profile_mm: list[list[float]] | None = None,
    ) -> dict[str, Any]:
        """New offsets or a new outline; the flange as it was if it fails."""
        start, end = self.base_edge(feature)
        length = math.dist(start, end)
        _sub, sketch = self.profile(feature)
        old = self.lines(sketch)
        s0, _ = self.to_sketch(sketch, start)
        s1, _ = self.to_sketch(sketch, end)
        sign = 1.0 if s1 >= s0 else -1.0
        if profile_mm is not None:
            us = [float(p[0]) for p in profile_mm]
            if min(us) < 0 or max(us) > length + _SIDE_MM:
                raise ValueError(
                    f"profile_mm's u must lie along the edge, 0 to {length:.3f} mm"
                )
            points = [
                (s0 + sign * float(u) / 1000.0, float(v) / 1000.0)
                for u, v in profile_mm
            ]
            new = [
                (points[i], points[(i + 1) % len(points)]) for i in range(len(points))
            ]
        else:
            new = self._offset_lines(
                old, s0, s1, sign, length, start_offset_mm, end_offset_mm
            )
        self.redraw(feature, new)
        if self.failed(feature):
            self.redraw(feature, old)
            raise RuntimeError(
                f"SOLIDWORKS could not rebuild {feature.Name} with that profile; "
                "the flange is unchanged"
            )
        return {
            "edge_mm": [start, end],
            "edge_length_mm": length,
            "profile_mm": [
                [round((a[0] - s0) * sign * 1000.0, 6), round(a[1] * 1000.0, 6)]
                for a, _b in new
            ],
        }

    @staticmethod
    def _offset_lines(
        old: list[Any],
        s0: float,
        s1: float,
        sign: float,
        length: float,
        start_offset_mm: float | None,
        end_offset_mm: float | None,
    ) -> list[Any]:
        start_off = 0.0 if start_offset_mm is None else start_offset_mm
        end_off = 0.0 if end_offset_mm is None else end_offset_mm
        if start_off + end_off >= length:
            raise ValueError(
                f"start_offset_mm + end_offset_mm ({start_off + end_off:g}) must be "
                f"less than the edge's length ({length:.3f} mm)"
            )
        xs = [x for line in old for x, _y in line]
        low, high = min(xs), max(xs)
        start_side, end_side = (low, high) if sign > 0 else (high, low)
        moves = {}
        if start_offset_mm is not None:
            moves[start_side] = s0 + sign * start_offset_mm / 1000.0
        if end_offset_mm is not None:
            moves[end_side] = s1 - sign * end_offset_mm / 1000.0

        def move(point: tuple[float, float]) -> tuple[float, float]:
            for side, target in moves.items():
                if abs(point[0] - side) * 1000.0 < _SIDE_MM:
                    return (target, point[1])
            return point

        return [(move(a), move(b)) for a, b in old]

    def modify(self, feature: Any, change: Any, what: str) -> None:
        """Apply ``change(data)`` to the flange's definition, or raise."""
        model = self._adapter.currentModel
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
            change(data)
            modified = bool(feature.ModifyDefinition(data, model, _null_callout()))
        finally:
            # A successful ModifyDefinition ends the access; anything else must
            # release it, or SOLIDWORKS leaves the part rolled back (0 bodies).
            if not modified:
                self._attempt(lambda: data.ReleaseSelectionAccess())
        if not modified:
            raise RuntimeError(
                f"SOLIDWORKS did not accept the {what} on {feature.Name}"
            )
        self._attempt(lambda: _flag(model, "ForceRebuild3").ForceRebuild3(True))


class SolidWorksSheetMetalFlangeEditMixin(SolidWorksSheetMetalMixin):
    """Edge flange profile edits and per-flange bend radius for the PyWin32 adapter."""

    def _sm_edge_flange_named(self, name: str) -> Any:
        flanges = {
            str(f.Name): f
            for f in self._sm_top_features()
            if str(
                self._attempt(lambda f=f: _flag(f, "GetTypeName2").GetTypeName2(), "")
            )
            == EDGE_FLANGE_TYPE
        }
        feature = flanges.get(name)
        if feature is None:
            raise LookupError(
                f"No edge flange named {name!r}; the part's edge flanges: "
                f"{', '.join(flanges) or 'none'}"
            )
        return feature

    @staticmethod
    def _sm_flange_state(data: Any) -> dict[str, Any]:
        def mm(value: Any) -> float | None:
            return None if value is None else round(float(value) * 1000.0, 6)

        relief = {v: k for k, v in RELIEF_TYPES.items()}
        return {
            "length_mm": mm(getattr(data, "OffsetDistance", None)),
            "relief_type": "default"
            if getattr(data, "UseDefaultBendRelief", True)
            else relief.get(int(getattr(data, "AutoReliefType", 0) or 0), "other"),
            "relief_width_mm": mm(getattr(data, "ReliefWidth", None)),
            "relief_depth_mm": mm(getattr(data, "ReliefDepth", None)),
            "bend_radius_mm": None
            if getattr(data, "UseDefaultBendRadius", True)
            else mm(getattr(data, "BendRadius", None)),
        }

    async def edit_flange_profile(
        self,
        feature_name: str,
        start_offset_mm: float | None = None,
        end_offset_mm: float | None = None,
        length_mm: float | None = None,
        profile_mm: list[list[float]] | None = None,
        relief_type: str | None = None,
        relief_width_mm: float | None = None,
        relief_depth_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Change one edge flange's profile, length or relief; see the base adapter."""
        guard = self._sm_require_part("edit_flange_profile")
        if guard is not None:
            return guard
        problem = check_edit_inputs(
            start_offset_mm,
            end_offset_mm,
            length_mm,
            profile_mm,
            relief_type,
            relief_width_mm,
            relief_depth_mm,
        )
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            folded = self._sm_fold_if_flat()
            feature = self._sm_edge_flange_named(feature_name)
            volume_before = self._sm_volume()
            editor = FlangeProfileEditor(self)
            shape: dict[str, Any] = {}
            reshaped = (
                start_offset_mm is not None
                or end_offset_mm is not None
                or profile_mm is not None
            )
            old_lines = editor.lines(editor.profile(feature)[1]) if reshaped else []
            if reshaped:
                shape = editor.reshape(
                    feature, start_offset_mm, end_offset_mm, profile_mm
                )

            def change(data: Any) -> None:
                if length_mm is not None:
                    data.OffsetDistance = length_mm / 1000.0
                if relief_type is not None:
                    data.UseDefaultBendRelief = False
                    data.AutoReliefType = RELIEF_TYPES[relief_type]
                    if relief_type != "tear":
                        data.UseReliefRatio = False
                    if relief_width_mm is not None:
                        data.ReliefWidth = relief_width_mm / 1000.0
                    if relief_depth_mm is not None:
                        data.ReliefDepth = relief_depth_mm / 1000.0

            if length_mm is not None or relief_type is not None:
                try:
                    editor.modify(feature, change, "length or relief")
                    if editor.failed(feature):
                        raise RuntimeError(
                            f"SOLIDWORKS could not rebuild {feature_name} with that "
                            "length or relief"
                        )
                except Exception:
                    if reshaped:
                        editor.redraw(feature, old_lines)
                    raise
            state = self._sm_flange_state(
                _flag(feature, "GetDefinition").GetDefinition()
            )
            return {
                **self._sm_result([feature_name], volume_before, folded),
                **shape,
                **state,
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("edit_flange_profile", _build),  # type: ignore[attr-defined]
        )

    async def set_bend_radius(
        self,
        feature_name: str,
        radius_mm: float,
        bend_calculation: str | None = None,
        k_factor: float | None = None,
        bend_allowance_mm: float | None = None,
        bend_deduction_mm: float | None = None,
        bend_table_path: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Give one edge flange its own bend radius; see the base adapter."""
        guard = self._sm_require_part("set_bend_radius")
        if guard is not None:
            return guard
        problem = check_bend_radius_inputs(radius_mm) or (
            check_bend_calculation(
                bend_calculation,
                k_factor,
                bend_allowance_mm,
                bend_deduction_mm,
                bend_table_path,
            )
            if bend_calculation is not None
            else None
        )
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            folded = self._sm_fold_if_flat()
            feature = self._sm_edge_flange_named(feature_name)
            volume_before = self._sm_volume()
            spec = (
                bend_calculation_spec(
                    bend_calculation,
                    k_factor,
                    bend_allowance_mm,
                    bend_deduction_mm,
                    bend_table_path,
                )
                if bend_calculation is not None
                else None
            )

            def change(data: Any) -> None:
                data.UseDefaultBendRadius = False
                data.BendRadius = radius_mm / 1000.0
                if spec is not None:
                    data.UseDefaultBendAllowance = False
                    data.SetCustomBendAllowance(self._sm_bend_allowance(spec))

            before = _flag(feature, "GetDefinition").GetDefinition()
            _flag(before, "GetCustomBendAllowance")
            old = (
                bool(before.UseDefaultBendRadius),
                float(before.BendRadius),
                bool(before.UseDefaultBendAllowance),
                self._attempt(lambda: before.GetCustomBendAllowance()),
            )

            def restore(data: Any) -> None:
                data.UseDefaultBendRadius, data.BendRadius = old[0], old[1]
                data.UseDefaultBendAllowance = old[2]
                if old[3] is not None:
                    data.SetCustomBendAllowance(old[3])

            editor = FlangeProfileEditor(self)
            editor.modify(feature, change, "bend radius")
            if editor.failed(feature):
                editor.modify(feature, restore, "old bend radius")
                raise RuntimeError(
                    f"SOLIDWORKS could not rebuild {feature_name} at R{radius_mm:g}; "
                    "the flange is unchanged"
                )
            state = self._sm_flange_state(
                _flag(feature, "GetDefinition").GetDefinition()
            )
            params = self._sm_parameters()
            return {
                **self._sm_result([feature_name], volume_before, folded),
                "bend_radius_mm": state["bend_radius_mm"],
                "bend_calculation": spec,
                "part_bend_radius_mm": params["bend_radius_mm"],
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("set_bend_radius", _build),  # type: ignore[attr-defined]
        )
