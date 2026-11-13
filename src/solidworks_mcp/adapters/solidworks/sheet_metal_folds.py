"""Sheet metal Unfold and Fold features (complete-sheet-metal-topics phase 3).

Call sequences come from ``spikes/sheet_metal/probe_unfold_fold.py`` and
``probe_fold_marks.py`` on SOLIDWORKS 2025 (design.md, phase 3):

- ``IModelDoc2.InsertSheetMetalUnfold()`` and ``InsertSheetMetalFold()`` read
  the selection: the fixed face under mark 1 and the bends under mark 0. With
  the fixed face under mark 0, SOLIDWORKS ignores it and keeps its own fixed
  face; Fold with bends but no fixed face builds nothing.
- The bends can be the bend features themselves (``IFeature.Select2(True,
  0)``), which works for both: after an unfold the bend's faces are flat, so
  features are the only bend selection that works the same way both ways.
  ``IFace2.GetFeature()`` of a bend's cylindrical face is its bend feature.
- The Unfold feature's ``IFoldsFeatureData.Bends`` lists the bend features it
  flattened, so a Fold can refold exactly those.
- A cut made between them is folded with the part.
"""

from __future__ import annotations

from typing import Any, cast

from ..base import AdapterResult
from .features import _BodyEntityPicker, _feature_count, _null_callout
from .sheet_metal import (
    _BEND_TYPES,
    _PICK_TOLERANCE_MM,
    SolidWorksSheetMetalMixin,
    _error,
    _flag,
)

UNFOLD_TYPE = "UnFold"
FOLD_TYPE = "Fold"
#: Selection marks InsertSheetMetalUnfold / InsertSheetMetalFold read.
_FIXED_FACE_MARK = 1
_BEND_MARK = 0


def _is_point(value: Any) -> bool:
    return isinstance(value, (list, tuple)) and len(value) == 3


def check_fold_inputs(
    fixed_face_point_mm: list[float],
    bend_points_mm: list[list[float]] | None = None,
    bend_names: list[str] | None = None,
) -> str | None:
    """Return a problem with Unfold / Fold inputs, or ``None``."""
    if not _is_point(fixed_face_point_mm):
        return (
            "fixed_face_point_mm must be [x, y, z] in mm, on a flat face that stays put"
        )
    if bend_points_mm is not None and (
        not bend_points_mm or any(not _is_point(p) for p in bend_points_mm)
    ):
        return (
            "bend_points_mm needs [x, y, z] points (mm) on the bends, or leave it out"
        )
    if bend_names is not None and (
        not bend_names or any(not str(n).strip() for n in bend_names)
    ):
        return "bend_names needs bend feature names, or leave it out"
    return None


class SolidWorksSheetMetalFoldMixin(SolidWorksSheetMetalMixin):
    """Unfold and Fold features of the PyWin32 adapter."""

    def _sm_face_at(self, point_mm: list[float], what: str) -> Any:
        """The body face a point (mm) lies on."""
        target = tuple(float(v) / 1000.0 for v in point_mm)
        nearest = _BodyEntityPicker(self).nearest("GetFaces", target)
        where = f"({point_mm[0]:g}, {point_mm[1]:g}, {point_mm[2]:g}) mm"
        if nearest is None or nearest[1] * 1000.0 > _PICK_TOLERANCE_MM:
            raise LookupError(f"No face passes through {where}; give a point on {what}")
        return _flag(nearest[0], "GetSurface", "GetFeature")

    def _sm_surface_is(self, face: Any, test: str) -> bool:
        surface = _flag(self._attempt(lambda: face.GetSurface()), test)
        return bool(
            surface is not None and self._attempt(lambda: getattr(surface, test)())
        )

    def _sm_fixed_face(self, point_mm: list[float]) -> Any:
        face = self._sm_face_at(point_mm, "a flat face that stays put")
        if not self._sm_surface_is(face, "IsPlane"):
            raise LookupError(
                f"The face at {point_mm} mm is curved; the fixed face must be flat"
            )
        return face

    def _sm_bend_features(self) -> dict[str, Any]:
        """The part's bend features by name."""
        return {
            str(f.Name): f
            for f in self._sm_features()
            if self._sm_type(f) in _BEND_TYPES
        }

    def _sm_bend_at(self, point_mm: list[float]) -> str:
        """The name of the bend whose curved face a point lies on."""
        face = self._sm_face_at(point_mm, "a bend (its curved face)")
        if not self._sm_surface_is(face, "IsCylinder"):
            raise LookupError(
                f"The face at {point_mm} mm is not a bend; give a point on a "
                "bend's curved face"
            )
        feature = self._attempt(lambda: face.GetFeature())
        name = str(feature.Name) if feature is not None else ""
        if name not in self._sm_bend_features():
            raise LookupError(f"The curved face at {point_mm} mm belongs to no bend")
        return name

    def _sm_named_bends(self, names: list[str]) -> list[Any]:
        bends = self._sm_bend_features()
        missing = [n for n in names if n not in bends]
        if missing:
            raise LookupError(
                f"{', '.join(repr(n) for n in missing)} is not a bend of the part; "
                f"its bends: {', '.join(bends) or 'none'}"
            )
        return [bends[n] for n in names]

    def _sm_unfolded_bends(self) -> list[str]:
        """The bends the newest Unfold feature flattened."""
        unfolds = [f for f in self._sm_features() if self._sm_type(f) == UNFOLD_TYPE]
        if not unfolds:
            raise LookupError(
                "The part has no Unfold to fold back; call add_unfold first, or "
                "give bend_names"
            )
        data = _flag(
            _flag(unfolds[-1], "GetDefinition").GetDefinition(),
            "AccessSelections",
            "ReleaseSelectionAccess",
        )
        data.AccessSelections(self.currentModel, _null_callout())
        try:
            return [str(b.Name) for b in (self._attempt(lambda: data.Bends) or ())]
        finally:
            self._attempt(lambda: data.ReleaseSelectionAccess())

    def _sm_body_box(self) -> list[float] | None:
        model = self.currentModel
        bodies = self._attempt(lambda: _flag(model, "GetBodies2").GetBodies2(0, True))
        if not bodies:
            return None
        box = self._attempt(lambda: _flag(bodies[0], "GetBodyBox").GetBodyBox())
        return None if box is None else [round(float(v) * 1000.0, 4) for v in box]

    def _sm_fold_feature(
        self, kind: str, fixed_face_point_mm: list[float], names: list[str]
    ) -> Any:
        """Select the fixed face (mark 1) and bends (mark 0), then unfold or fold."""
        face = self._sm_fixed_face(fixed_face_point_mm)
        bends = self._sm_named_bends(names)
        model = _flag(
            self.currentModel,
            "ClearSelection2",
            "InsertSheetMetalUnfold",
            "InsertSheetMetalFold",
            "ForceRebuild3",
        )
        model.ClearSelection2(True)
        if not _BodyEntityPicker(self).select(face, False, _FIXED_FACE_MARK):
            raise RuntimeError("Could not select the fixed face")
        for bend in bends:
            if not _flag(bend, "Select2").Select2(True, _BEND_MARK):
                raise RuntimeError(f"Could not select the bend {bend.Name}")
        before = _feature_count(self)
        if kind == UNFOLD_TYPE:
            model.InsertSheetMetalUnfold()
        else:
            model.InsertSheetMetalFold()
        model.ClearSelection2(True)
        after = _feature_count(self)
        if before is not None and after is not None and after <= before:
            raise RuntimeError(
                f"SOLIDWORKS built no {kind}; give a point on a flat face that "
                "stays put and bends of the part"
                + ("" if kind == UNFOLD_TYPE else " that are unfolded")
            )
        self._attempt(lambda: model.ForceRebuild3(True))
        return self._sm_latest(kind)

    async def add_unfold(
        self,
        fixed_face_point_mm: list[float],
        bend_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Unfold bends about a fixed face; see the base adapter."""
        guard = self._sm_require_part("add_unfold")
        if guard is not None:
            return guard
        problem = check_fold_inputs(fixed_face_point_mm, bend_points_mm)
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            folded = self._sm_fold_if_flat()
            self._attempt(lambda: self.currentModel.ForceRebuild3(True))
            if bend_points_mm:
                names = list(dict.fromkeys(self._sm_bend_at(p) for p in bend_points_mm))
            else:
                names = list(self._sm_bend_features())
            if not names:
                raise LookupError("The part has no bends to unfold")
            volume_before = self._sm_volume()
            feature = self._sm_fold_feature(UNFOLD_TYPE, fixed_face_point_mm, names)
            return {
                **self._sm_result([str(feature.Name)], volume_before, folded),
                "bends": names,
                "body_box_mm": self._sm_body_box(),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_unfold", _build),  # type: ignore[attr-defined]
        )

    async def add_fold(
        self,
        fixed_face_point_mm: list[float],
        bend_names: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Fold unfolded bends back about a fixed face; see the base adapter."""
        guard = self._sm_require_part("add_fold")
        if guard is not None:
            return guard
        problem = check_fold_inputs(fixed_face_point_mm, bend_names=bend_names)
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            self._sm_parameters()
            folded = self._sm_fold_if_flat()
            self._attempt(lambda: self.currentModel.ForceRebuild3(True))
            names = list(bend_names) if bend_names else self._sm_unfolded_bends()
            volume_before = self._sm_volume()
            feature = self._sm_fold_feature(FOLD_TYPE, fixed_face_point_mm, names)
            return {
                **self._sm_result([str(feature.Name)], volume_before, folded),
                "bends": names,
                "body_box_mm": self._sm_body_box(),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_fold", _build),  # type: ignore[attr-defined]
        )
