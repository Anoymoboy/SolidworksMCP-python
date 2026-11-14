"""Sheet metal forming tools and their patterns (complete-sheet-metal-topics phase 5).

Call sequences from the sheet metal benchmark (``spikes/sheet_metal/benchmark/
place_louver.py``) and ``spikes/sheet_metal/probe_forming.py`` on SOLIDWORKS
2025 (design.md, phase 5; pitfall #48):

- ``IFeatureManager.InsertFormToolFeature(path, flip, rotation_rad, "", False,
  True, True, True, False)`` places the tool on the selected face, centred
  where the face was picked. The face must be selected with
  ``SelectByID2`` at the point: a face selected with ``Select4`` carries no
  point and the tool lands elsewhere on it. The ``.sldftp`` can be anywhere.
  The feature's type is ``FormToolInstance``.
- ``FeatureLinearPattern5`` patterns the form feature (selected on mark 4)
  along a straight edge (mark 1): a louver x3 at 30 mm added exactly three
  louvers' volume. ``FlipDir1`` False runs from the edge's start vertex to its
  end vertex.
"""

from __future__ import annotations

import glob
import math
import ntpath
import os
from typing import Any, cast

from ..base import AdapterResult
from .features import _BodyEntityPicker, _null_callout
from .sheet_metal import _PICK_TOLERANCE_MM, _error, _flag
from .sheet_metal_folds import SolidWorksSheetMetalFoldMixin, _is_point

FORM_TOOL_TYPE = "FormToolInstance"
FORM_TOOL_SUFFIX = ".sldftp"
#: The installed Design Library's forming tools, newest SOLIDWORKS first.
LIBRARY_GLOB = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS *\design library\forming tools"
#: Selection marks FeatureLinearPattern5 reads.
_PATTERN_FEATURE_MARK = 4
_PATTERN_DIRECTION_MARK = 1
#: Cosine above which an edge counts as running along the direction.
_PARALLEL = 0.9999


def check_forming_tool_inputs(
    tool: str, face_point_mm: list[float], rotation_deg: float = 0.0
) -> str | None:
    """Return a problem with forming tool inputs, or ``None``."""
    if not str(tool or "").strip():
        return "tool needs a forming tool name (e.g. 'louver') or a .sldftp path"
    if not _is_point(face_point_mm):
        return "face_point_mm must be [x, y, z] in mm, on the face to form"
    if not math.isfinite(rotation_deg):
        return "rotation_deg must be a number of degrees"
    return None


def check_pattern_inputs(
    feature_name: str, direction: list[float], spacing_mm: float, count: int
) -> str | None:
    """Return a problem with forming tool pattern inputs, or ``None``."""
    if not str(feature_name or "").strip():
        return "feature_name needs the form tool feature to pattern"
    if not _is_point(direction) or not any(float(v) for v in direction):
        return "direction must be a non-zero [x, y, z] vector"
    if not spacing_mm > 0:
        return "spacing_mm must be more than 0"
    if count < 2:
        return "count must be 2 or more (the original counts as one)"
    return None


def library_tools() -> dict[str, str]:
    """The installed forming tools: lower-case name -> path, newest install first."""
    out: dict[str, str] = {}
    for root in sorted(glob.glob(LIBRARY_GLOB), reverse=True):
        for path in sorted(
            glob.glob(os.path.join(root, "**", "*" + FORM_TOOL_SUFFIX), recursive=True)
        ):
            name = ntpath.splitext(ntpath.basename(path))[0].lower()
            out.setdefault(name, path)
    return out


def resolve_tool(tool: str) -> str:
    """The ``.sldftp`` path for a path or a Design Library tool name."""
    text = str(tool).strip()
    stem, suffix = ntpath.splitext(text)
    if suffix and suffix.lower() != FORM_TOOL_SUFFIX:
        raise LookupError(
            f"{text!r} is not a forming tool; give a {FORM_TOOL_SUFFIX} part"
        )
    if "\\" in text or "/" in text:
        if not os.path.isfile(text):
            raise LookupError(f"No forming tool file at {text!r}")
        return text
    tools = library_tools()
    path = tools.get(stem.lower())
    if path is None:
        names = ", ".join(sorted(tools)) or "none installed"
        raise LookupError(
            f"No forming tool named {text!r} in the Design Library; its tools: {names}"
        )
    return path


def _unit(vector: list[float]) -> list[float]:
    length = math.sqrt(sum(float(v) ** 2 for v in vector))
    return [float(v) / length for v in vector]


class SolidWorksSheetMetalFormingMixin(SolidWorksSheetMetalFoldMixin):
    """Forming tools for the PyWin32 adapter."""

    def _sm_select_face_at(self, point_mm: list[float]) -> None:
        """Select the face through a point with SelectByID2, so the pick point counts."""
        x, y, z = (float(v) / 1000.0 for v in point_mm)
        self._sm_face_at(point_mm, "the face to form")
        model = _flag(self.currentModel, "ClearSelection2")
        model.ClearSelection2(True)
        extension = _flag(model.Extension, "SelectByID2")
        picked = self._attempt(
            lambda: extension.SelectByID2(
                "", "FACE", x, y, z, False, 0, _null_callout(), 0
            )
        )
        manager = _flag(model.SelectionManager, "GetSelectedObject6")
        face = (
            self._attempt(lambda: manager.GetSelectedObject6(1, -1)) if picked else None
        )
        closest = None
        if face is not None:
            closest = self._attempt(
                lambda: list(
                    _flag(face, "GetClosestPointOn").GetClosestPointOn(x, y, z)
                )
            )
        if not closest or math.dist(closest[:3], (x, y, z)) * 1000 > _PICK_TOLERANCE_MM:
            model.ClearSelection2(True)
            raise LookupError(
                f"Could not pick the face at {point_mm} mm; another face is in "
                "front of it in this view. Give a point on a face you can see"
            )

    def _sm_body_count(self) -> int:
        model = _flag(self.currentModel, "GetBodies2")
        return len(self._attempt(lambda: model.GetBodies2(0, True)) or ())

    def _sm_form_features(self) -> dict[str, Any]:
        return {
            str(f.Name): f
            for f in self._sm_top_features()
            if self._sm_type(_flag(f, "GetTypeName2")) == FORM_TOOL_TYPE
        }

    def _sm_edge_along(self, direction: list[float]) -> tuple[Any, bool]:
        """A straight body edge along ``direction``, and whether to flip it."""
        unit = _unit(direction)
        for edge in _BodyEntityPicker(self).entities("GetEdges"):
            _flag(edge, "GetCurve", "GetStartVertex", "GetEndVertex")
            curve = _flag(self._attempt(lambda e=edge: e.GetCurve()), "IsLine")
            if curve is None or not self._attempt(lambda c=curve: c.IsLine()):
                continue
            ends = [
                self._attempt(lambda v=v: _flag(v, "GetPoint").GetPoint())
                for v in (edge.GetStartVertex(), edge.GetEndVertex())
            ]
            if any(e is None for e in ends):
                continue
            along = [
                float(b) - float(a)
                for a, b in zip(ends[0][:3], ends[1][:3], strict=True)
            ]
            if not any(along):
                continue
            cosine = sum(a * b for a, b in zip(_unit(along), unit, strict=True))
            if abs(cosine) >= _PARALLEL:
                return edge, cosine < 0
        raise LookupError(
            f"No straight edge of the part runs along {direction}; the pattern "
            "direction must be parallel to one"
        )

    async def insert_forming_tool(
        self,
        tool: str,
        face_point_mm: list[float],
        rotation_deg: float = 0.0,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Place a forming tool on a face; see the base adapter."""
        guard = self._sm_require_part("insert_forming_tool")
        if guard is not None:
            return guard
        problem = check_forming_tool_inputs(tool, face_point_mm, rotation_deg)
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            path = resolve_tool(tool)
            folded = self._sm_fold_if_flat()
            self._attempt(lambda: self.currentModel.ForceRebuild3(True))
            existing = {str(f.Name) for f in self._sm_top_features()}
            volume_before = self._sm_volume()
            self._sm_select_face_at(face_point_mm)
            manager = _flag(self.currentModel.FeatureManager, "InsertFormToolFeature")
            feature = self._attempt(
                lambda: manager.InsertFormToolFeature(
                    path,
                    bool(flip),
                    math.radians(rotation_deg),
                    "",
                    False,
                    True,
                    True,
                    True,
                    False,
                )
            )
            model = self.currentModel
            model.ClearSelection2(True)
            self._attempt(lambda: model.ForceRebuild3(True))
            if feature is None or str(feature.Name) not in self._sm_form_features():
                self._sm_remove_new_features(existing)
                raise RuntimeError(
                    f"SOLIDWORKS placed no forming tool from {path}; check the "
                    "point is on a flat face with room for the tool"
                )
            return {
                **self._sm_result([str(feature.Name)], volume_before, folded),
                "tool_path": path,
                "rotation_deg": float(rotation_deg),
                "flip": bool(flip),
                "body_count": self._sm_body_count(),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("insert_forming_tool", _build),  # type: ignore[attr-defined]
        )

    async def pattern_forming_tool(
        self,
        feature_name: str,
        direction: list[float],
        spacing_mm: float,
        count: int,
    ) -> AdapterResult[dict[str, Any]]:
        """Pattern a form tool feature in a row; see the base adapter."""
        guard = self._sm_require_part("pattern_forming_tool")
        if guard is not None:
            return guard
        problem = check_pattern_inputs(feature_name, direction, spacing_mm, count)
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            folded = self._sm_fold_if_flat()
            model = _flag(self.currentModel, "ClearSelection2", "ForceRebuild3")
            self._attempt(lambda: model.ForceRebuild3(True))
            forms = self._sm_form_features()
            seed = forms.get(feature_name)
            if seed is None:
                raise LookupError(
                    f"No form tool feature named {feature_name!r}; its form tool "
                    f"features: {', '.join(forms) or 'none'}"
                )
            edge, reverse = self._sm_edge_along(direction)
            existing = {str(f.Name) for f in self._sm_top_features()}
            volume_before = self._sm_volume()
            model.ClearSelection2(True)
            if not _flag(seed, "Select2").Select2(False, _PATTERN_FEATURE_MARK):
                raise RuntimeError(f"Could not select {feature_name}")
            if not _BodyEntityPicker(self).select(edge, True, _PATTERN_DIRECTION_MARK):
                raise RuntimeError("Could not select the direction edge")
            manager = _flag(model.FeatureManager, "FeatureLinearPattern5")
            pattern = self._attempt(
                lambda: manager.FeatureLinearPattern5(
                    int(count),
                    spacing_mm / 1000.0,
                    1,
                    0.01,
                    reverse,
                    False,
                    "",
                    "",
                    False,
                    False,
                    False,
                    False,
                    False,
                    False,
                    False,
                    False,
                    False,
                    False,
                    0.0,
                    0.0,
                    False,
                    False,
                )
            )
            model.ClearSelection2(True)
            self._attempt(lambda: model.ForceRebuild3(True))
            new = [f for f in self._sm_top_features() if str(f.Name) not in existing]
            if pattern is None or not new:
                self._sm_remove_new_features(existing)
                raise RuntimeError(
                    f"SOLIDWORKS built no pattern of {feature_name}; the copies "
                    "must fit on the face (shorten spacing_mm or count)"
                )
            return {
                **self._sm_result([str(pattern.Name)], volume_before, folded),
                "route": "linear_pattern",
                "seed": feature_name,
                "count": int(count),
                "spacing_mm": float(spacing_mm),
                "body_count": self._sm_body_count(),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("pattern_forming_tool", _build),  # type: ignore[attr-defined]
        )
