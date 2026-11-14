"""Convert a solid part to sheet metal (complete-sheet-metal-topics phase 4).

The call sequence comes from the sheet metal benchmark run (``spikes/sheet_metal/
benchmark/convert_sm.py``) and ``spikes/sheet_metal/probe_convert.py`` on
SOLIDWORKS 2025 (design.md, phase 4):

- ``IFeatureManager.InsertConvertToSheetMetal2(thickness, reverse, find_bends,
  radius, gap, relief_type, relief_ratio, overlap_type, overlap_ratio,
  keep_body)`` reads the selection: the fixed face under mark 0 and the bend
  edges under mark 1. Rip edges are not selected: SOLIDWORKS finds them from
  the bends, and selecting any makes the call fail.
- It returns False even when it builds, so success is judged by the part
  gaining a ``SolidToSheetMetal`` feature and keeping its body.
- ``overlap_type`` 0 is an open butt rip, 1 overlap, 2 underlap. On a 100 x
  60 x 40 mm box the end wall reached 29.25 mm with overlap (ratio 0.5 of the
  1.5 mm side wall) and stopped at 28.0 mm with underlap (the 0.5 mm gap).
- With ``reverse`` False the sheet lies inside the selected faces (the box
  keeps its outside size); True puts it outside.
- Edges that are not on the fixed face build nothing and change nothing.
- The bends are ``OneBend`` sub-features (``SharpBend1``...).
"""

from __future__ import annotations

from typing import Any, cast

from ..base import AdapterResult
from .features import _BodyEntityPicker
from .sheet_metal import (
    _BEND_TYPES,
    _PICK_TOLERANCE_MM,
    _SHEET_METAL_TYPE,
    _error,
    _flag,
)
from .sheet_metal_folds import SolidWorksSheetMetalFoldMixin, _is_point

CONVERT_TYPE = "SolidToSheetMetal"
#: Rip corner treatments, as InsertConvertToSheetMetal2's OverlapType.
CORNER_TYPES = {"open_butt": 0, "overlap": 1, "underlap": 2}
DEFAULT_RIP_GAP_MM = 0.1
DEFAULT_OVERLAP_RATIO = 0.5
#: Selection marks InsertConvertToSheetMetal2 reads.
_FIXED_FACE_MARK = 0
_BEND_EDGE_MARK = 1
#: Auto relief: rectangular, ratio 0.5 (the SOLIDWORKS defaults).
_RELIEF_RECTANGULAR = 1
_RELIEF_RATIO = 0.5


def check_convert_inputs(
    fixed_face_point_mm: list[float],
    thickness_mm: float,
    bend_radius_mm: float,
    bend_edge_points_mm: list[list[float]],
    rip_gap_mm: float = DEFAULT_RIP_GAP_MM,
    corner_type: str = "open_butt",
    overlap_ratio: float | None = None,
) -> str | None:
    """Return a problem with Convert to Sheet Metal inputs, or ``None``."""
    if not _is_point(fixed_face_point_mm):
        return (
            "fixed_face_point_mm must be [x, y, z] in mm, on a flat face that stays put"
        )
    if not thickness_mm > 0:
        return "thickness_mm must be more than 0"
    if not bend_radius_mm > 0:
        return "bend_radius_mm must be more than 0"
    if not bend_edge_points_mm or any(not _is_point(p) for p in bend_edge_points_mm):
        return (
            "bend_edge_points_mm needs [x, y, z] points (mm), one on each edge of "
            "the fixed face to bend along"
        )
    if rip_gap_mm < 0:
        return "rip_gap_mm must be 0 or more"
    if corner_type not in CORNER_TYPES:
        return f"corner_type must be one of {', '.join(CORNER_TYPES)}"
    if overlap_ratio is not None:
        if corner_type == "open_butt":
            return "overlap_ratio applies to overlap and underlap corners only"
        if not 0 < overlap_ratio <= 1:
            return "overlap_ratio must be more than 0 and at most 1"
    return None


class SolidWorksSheetMetalConvertMixin(SolidWorksSheetMetalFoldMixin):
    """Convert to Sheet Metal for the PyWin32 adapter."""

    def _sm_edge_at(self, point_mm: list[float]) -> Any:
        """The body edge a point (mm) lies on."""
        target = tuple(float(v) / 1000.0 for v in point_mm)
        nearest = _BodyEntityPicker(self).nearest("GetEdges", target)
        if nearest is None or nearest[1] * 1000.0 > _PICK_TOLERANCE_MM:
            raise LookupError(
                f"No edge passes through ({point_mm[0]:g}, {point_mm[1]:g}, "
                f"{point_mm[2]:g}) mm; give a point on an edge of the fixed face"
            )
        return nearest[0]

    def _sm_convert_count(self) -> int:
        return sum(1 for f in self._sm_features() if self._sm_type(f) == CONVERT_TYPE)

    async def convert_to_sheet_metal(
        self,
        fixed_face_point_mm: list[float],
        thickness_mm: float,
        bend_radius_mm: float,
        bend_edge_points_mm: list[list[float]],
        reverse_thickness: bool = False,
        rip_gap_mm: float = DEFAULT_RIP_GAP_MM,
        corner_type: str = "open_butt",
        overlap_ratio: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Convert the part's solid body to sheet metal; see the base adapter."""
        guard = self._sm_require_part("convert_to_sheet_metal")
        if guard is not None:
            return guard
        problem = check_convert_inputs(
            fixed_face_point_mm,
            thickness_mm,
            bend_radius_mm,
            bend_edge_points_mm,
            rip_gap_mm,
            corner_type,
            overlap_ratio,
        )
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            model = _flag(self.currentModel, "ClearSelection2", "ForceRebuild3")
            if any(self._sm_type(f) == _SHEET_METAL_TYPE for f in self._sm_features()):
                raise LookupError(
                    "The active part is already sheet metal; convert_to_sheet_metal "
                    "needs a solid part"
                )
            self._attempt(lambda: model.ForceRebuild3(True))
            if self._sm_body_box() is None:
                raise LookupError("The active part has no solid body to convert")
            face = self._sm_fixed_face(fixed_face_point_mm)
            edges = [self._sm_edge_at(p) for p in bend_edge_points_mm]
            existing = {str(f.Name) for f in self._sm_top_features()}
            volume_before = self._sm_volume()
            before = self._sm_convert_count()
            picker = _BodyEntityPicker(self)
            model.ClearSelection2(True)
            if not picker.select(face, False, _FIXED_FACE_MARK):
                raise RuntimeError("Could not select the fixed face")
            for point, edge in zip(bend_edge_points_mm, edges, strict=True):
                if not picker.select(edge, True, _BEND_EDGE_MARK):
                    raise RuntimeError(f"Could not select the edge at {point} mm")
            manager = _flag(model.FeatureManager, "InsertConvertToSheetMetal2")
            ratio = DEFAULT_OVERLAP_RATIO if overlap_ratio is None else overlap_ratio
            # The return value is False even when it builds (pitfall #47).
            self._attempt(
                lambda: manager.InsertConvertToSheetMetal2(
                    thickness_mm / 1000.0,
                    bool(reverse_thickness),
                    False,
                    bend_radius_mm / 1000.0,
                    rip_gap_mm / 1000.0,
                    _RELIEF_RECTANGULAR,
                    _RELIEF_RATIO,
                    CORNER_TYPES[corner_type],
                    ratio,
                    False,
                )
            )
            model.ClearSelection2(True)
            self._attempt(lambda: model.ForceRebuild3(True))
            box = self._sm_body_box()
            if self._sm_convert_count() <= before or box is None:
                self._sm_remove_new_features(existing)
                raise RuntimeError(
                    "SOLIDWORKS built no sheet metal from the selection; give a "
                    "point on a flat face of the body and points on edges of that "
                    "face to bend along (SOLIDWORKS finds the rip edges itself)"
                )
            features = self._sm_features()
            sheet = next(f for f in features if self._sm_type(f) == _SHEET_METAL_TYPE)
            convert = next(f for f in features if self._sm_type(f) == CONVERT_TYPE)
            params = self._sm_parameters()
            return {
                "features": [str(sheet.Name), str(convert.Name)],
                "bends": [
                    str(f.Name) for f in features if self._sm_type(f) in _BEND_TYPES
                ],
                "bend_count": params["bend_count"],
                "thickness_mm": params["thickness_mm"],
                "bend_radius_mm": params["bend_radius_mm"],
                "corner_type": corner_type,
                "body_box_mm": box,
                "volume_before_mm3": volume_before,
                "volume_after_mm3": self._sm_volume(),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("convert_to_sheet_metal", _build),  # type: ignore[attr-defined]
        )
