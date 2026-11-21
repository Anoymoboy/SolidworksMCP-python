"""Surfacing, phase 3: move face, delete face, fillets on surfaces, cut with surface.

Built on :class:`SurfaceCoreMixin` (``surfacing.py``). Findings from
``spikes/surfacing/probe_phase3.py`` and ``probe_fillet_side.py``
(design.md D7):

- ``InsertMoveFace3`` reads its faces on mark 1. A translate given as
  ``TranslationParams`` (dx, dy, dz) needs no direction reference; a rotate
  given as ``RotationParams`` (origin, then angles about x, y, z) needs no
  axis. A translate by ``Distance`` without a reference builds nothing.
- Face fillets need ``ISimpleFilletFeatureData2`` (``FeatureFillet3``
  refuses them): ``Initialize(2)``, ``SetFaces(1, ...)``, ``SetFaces(2,
  ...)``. Its ``ReverseFaceNormal`` flags are ignored at creation and take
  effect only through ``ModifyDefinition``; which pair gives which side
  depends on the faces, and some pairs fail. With ``side_point_mm`` every
  pair is tried and the one whose fillet face passes nearest the point kept.
- ``InsertCutSurface(flip, 0, True, False, bodies, error)`` cuts solids
  with a selected surface or plane.
"""

from __future__ import annotations

import math
from typing import Any

from ..base import AdapterResult
from .com_utils import as_list
from .features import _null_callout
from .surface_edits import SolidWorksSurfaceEditsMixin, check_choice
from .surfacing import (
    _error,
    _flag,
    check_point,
    check_points,
    check_positive,
)

# ----------------------------------------------------------------------
# Pure helpers (no COM)
# ----------------------------------------------------------------------

#: ``swMoveFaceType_e``.
MOVE_TYPES = {"offset": 0, "translate": 1, "rotate": 2}

#: ``IModelDoc2.InsertDeleteFace2``'s option.
DELETE_MODES = {"delete": 0, "delete_and_patch": 1, "delete_and_fill": 2}

#: ``swFeatureNameID_e.swFmFillet`` and ``swSimpleFilletType_e.swFaceFillet``.
SW_FM_FILLET = 1
SW_FACE_FILLET = 2

#: ``FeatureFillet3`` options for a constant-radius edge fillet:
#: propagate (1) + uniform radius (2) + attach edges (64) + keep features (128).
EDGE_FILLET_OPTIONS = 195

#: ``ISimpleFilletFeatureData2.ReverseFaceNormal``'s DISPID (a property that
#: takes the face set as an index, so late binding cannot set it by name).
REVERSE_FACE_NORMAL_DISPID = 53

#: The reverse-normal pairs tried for a face fillet's side.
FILLET_SIDES = ((True, True), (True, False), (False, True), (False, False))


def _vector(value: Any, size: int) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) == size
        and all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in value
        )
    )


def check_move(
    move_type: Any,
    distance_mm: Any,
    translate_mm: Any,
    origin_mm: Any,
    angles_deg: Any,
) -> str | None:
    """A problem with a move-face's type and the values that type needs."""
    problem = check_choice(move_type, MOVE_TYPES, "move_type")
    if problem:
        return problem
    if move_type == "offset":
        if not _vector([distance_mm], 1) or distance_mm == 0:
            return f"An offset needs distance_mm (not 0), got {distance_mm!r}"
        return None
    if move_type == "translate":
        if not _vector(translate_mm, 3) or not any(translate_mm):
            return f"A translate needs translate_mm [dx, dy, dz] (not all 0), got {translate_mm!r}"
        return None
    if not _vector(origin_mm, 3):
        return f"A rotate needs origin_mm [x, y, z], got {origin_mm!r}"
    if not _vector(angles_deg, 3) or not any(angles_deg):
        return f"A rotate needs angles_deg [about x, about y, about z] (not all 0), got {angles_deg!r}"
    return None


def check_fillet(
    radius_mm: Any,
    edge_points_mm: Any,
    face1_points_mm: Any,
    face2_points_mm: Any,
    side_point_mm: Any,
) -> str | None:
    """A problem with a surface fillet's radius and what it rounds."""
    problem = check_positive(radius_mm, "radius_mm")
    if problem:
        return problem
    faces = bool(face1_points_mm) or bool(face2_points_mm)
    if bool(edge_points_mm) == faces:
        return (
            "Give edge_points_mm (a constant-radius fillet) or face1_points_mm "
            "and face2_points_mm (a face fillet), not both"
        )
    if edge_points_mm:
        if side_point_mm is not None:
            return "side_point_mm is for a face fillet only"
        return check_points(edge_points_mm, 1, "edge_points_mm")
    return (
        check_points(face1_points_mm, 1, "face1_points_mm")
        or check_points(face2_points_mm, 1, "face2_points_mm")
        or (
            None
            if side_point_mm is None
            else check_point(side_point_mm, "side_point_mm")
        )
    )


# ----------------------------------------------------------------------
# COM side
# ----------------------------------------------------------------------


def _array(values: list[float]) -> Any:
    """A ``VARIANT(VT_ARRAY | VT_R8)``; late binding would unpack a bare list."""
    import pythoncom
    import win32com.client as win32com_client

    return win32com_client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8, values)


def _faces_array(faces: list[Any]) -> Any:
    import pythoncom
    import win32com.client as win32com_client

    return win32com_client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, faces)


def _out_long() -> Any:
    import pythoncom
    import win32com.client as win32com_client

    return win32com_client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)


class SolidWorksSurfaceFacesMixin(SolidWorksSurfaceEditsMixin):
    """Phase 3 tools: move face, delete face, surface fillets, cut with surface."""

    # -- move, delete ---------------------------------------------------

    async def move_face(
        self,
        face_points_mm: list[list[float]],
        move_type: str = "offset",
        distance_mm: float | None = None,
        translate_mm: list[float] | None = None,
        origin_mm: list[float] | None = None,
        angles_deg: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Offset, translate or rotate faces of a solid or surface; see base."""
        problem = check_points(face_points_mm, 1, "face_points_mm") or check_move(
            move_type, distance_mm, translate_mm, origin_mm, angles_deg
        )
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            self._sf_select_faces(model, face_points_mm, 1)
            manager = _flag(model.FeatureManager, "InsertMoveFace3")
            if move_type == "offset":
                distance = float(distance_mm or 0.0)
                manager.InsertMoveFace3(
                    0, distance < 0, 0.0, abs(distance) / 1000.0, None, None, 0, 0.0
                )
                how = f"offset {distance} mm"
            elif move_type == "translate":
                delta = [v / 1000.0 for v in translate_mm or []]
                manager.InsertMoveFace3(1, False, 0.0, 0.0, _array(delta), None, 0, 0.0)
                how = f"moved by {translate_mm} mm"
            else:
                params = [v / 1000.0 for v in origin_mm or []] + [
                    math.radians(v) for v in angles_deg or []
                ]
                manager.InsertMoveFace3(
                    2, False, 0.0, 0.0, None, _array(params), 0, 0.0
                )
                how = f"turned {angles_deg}° about {origin_mm} mm"
            return f"faces at {face_points_mm}, {how}"

        return self._sf_build("move_face", "move face", _act)

    async def delete_face(
        self,
        face_points_mm: list[list[float]],
        mode: str = "delete",
    ) -> AdapterResult[dict[str, Any]]:
        """Delete faces, patch or fill the hole; see base."""
        problem = check_points(face_points_mm, 1, "face_points_mm") or check_choice(
            mode, DELETE_MODES, "mode"
        )
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            self._sf_select_faces(model, face_points_mm, 0)
            _flag(model, "InsertDeleteFace2").InsertDeleteFace2(DELETE_MODES[mode])
            return f"faces at {face_points_mm} ({mode})"

        return self._sf_build("delete_face", "delete face", _act)

    # -- fillet ------------------------------------------------------------

    async def add_surface_fillet(
        self,
        radius_mm: float,
        edge_points_mm: list[list[float]] | None = None,
        face1_points_mm: list[list[float]] | None = None,
        face2_points_mm: list[list[float]] | None = None,
        side_point_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Fillet edges of a surface body, or between two face sets; see base."""
        problem = check_fillet(
            radius_mm, edge_points_mm, face1_points_mm, face2_points_mm, side_point_mm
        )
        if problem:
            return _error(problem)

        def _edges(model: Any) -> str:
            self._sf_select_edges(model, edge_points_mm or [], 1)
            _flag(model.FeatureManager, "FeatureFillet3").FeatureFillet3(
                EDGE_FILLET_OPTIONS,
                radius_mm / 1000.0,
                0.0,  # R2
                0.0,  # Rho
                0,  # Ftyp: constant radius
                0,  # OverflowType
                0,  # ConicRhoType
                None,
                None,
                None,
                None,
                None,
                None,
                None,  # fmt: skip
            )
            return f"edges at {edge_points_mm} (r {radius_mm} mm)"

        def _faces(model: Any) -> str:
            manager = _flag(model.FeatureManager, "CreateDefinition", "CreateFeature")
            data = _flag(
                manager.CreateDefinition(SW_FM_FILLET), "Initialize", "SetFaces"
            )
            data.Initialize(SW_FACE_FILLET)
            for which, points in ((1, face1_points_mm), (2, face2_points_mm)):
                faces = [self._sf_pick(model, "face", p) for p in points or []]
                data.SetFaces(which, _faces_array(faces))
            data.ConicTypeForCrossSectionProfile = 0
            data.DefaultRadius = radius_mm / 1000.0
            data.TrimAndAttachSurfaces = True
            feature = manager.CreateFeature(data)
            used = (
                f"faces at {face1_points_mm} and {face2_points_mm} (r {radius_mm} mm)"
            )
            if feature is not None and side_point_mm is not None:
                self._sf_fillet_side(model, feature, side_point_mm)
            return used

        return self._sf_build(
            "add_surface_fillet", "fillet", _edges if edge_points_mm else _faces
        )

    def _sf_fillet_side(self, model: Any, feature: Any, point_mm: list[float]) -> None:
        """Keep the reverse-normal pair whose fillet passes nearest ``point_mm``."""
        best: tuple[float, tuple[bool, bool]] | None = None
        for pair in FILLET_SIDES:
            if not self._sf_set_fillet_sides(model, feature, pair):
                continue
            gap = self._sf_curved_gap(model, point_mm)
            if gap is not None and (best is None or gap < best[0]):
                best = (gap, pair)
        if best is None:
            raise RuntimeError(
                "No side of the face fillet builds; check the faces meet or cross"
            )
        self._sf_set_fillet_sides(model, feature, best[1])

    def _sf_set_fillet_sides(
        self, model: Any, feature: Any, pair: tuple[bool, bool]
    ) -> bool:
        _flag(feature, "GetDefinition", "ModifyDefinition")
        data = _flag(feature.GetDefinition(), "AccessSelections")
        data.AccessSelections(model, _null_callout())
        for which, value in zip((1, 2), pair, strict=True):
            # Property put with an index (INVOKE_PROPERTYPUT = 4).
            data._oleobj_.InvokeTypes(
                REVERSE_FACE_NORMAL_DISPID, 0, 4, (24, 0), ((3, 1), (11, 1)),
                which, value,
            )  # fmt: skip
        return bool(feature.ModifyDefinition(data, model, _null_callout()))

    def _sf_curved_gap(self, model: Any, point_mm: list[float]) -> float | None:
        """Distance (mm) from ``point_mm`` to the nearest non-planar sheet face."""
        target = [v / 1000.0 for v in point_mm]
        best = None
        for body in self._sf_bodies(model, 1):
            _flag(body, "GetFaces")
            for face in as_list(self._attempt(lambda b=body: b.GetFaces())):  # type: ignore[attr-defined]
                _flag(face, "GetSurface", "GetClosestPointOn")
                surface = _flag(self._attempt(lambda f=face: f.GetSurface()), "IsPlane")  # type: ignore[attr-defined]
                if self._attempt(lambda s=surface: s.IsPlane(), True):  # type: ignore[attr-defined]
                    continue
                near = as_list(
                    self._attempt(lambda f=face: f.GetClosestPointOn(*target))  # type: ignore[attr-defined]
                )
                if len(near) >= 3:
                    gap = math.dist(target, [float(v) for v in near[:3]]) * 1000.0
                    best = gap if best is None else min(best, gap)
        return best

    # -- cut ---------------------------------------------------------------

    async def cut_with_surface(
        self,
        surface_name: str,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Cut every solid body with a surface body or plane; see base."""
        if not isinstance(surface_name, str) or not surface_name.strip():
            return _error("surface_name needs a surface body or plane name")

        def _act(model: Any) -> str:
            solids = self._sf_bodies(model, 0)
            if not solids:
                raise ValueError("The part has no solid body to cut")
            self._sf_select_tool(model, surface_name)
            error = _out_long()
            _flag(model.FeatureManager, "InsertCutSurface").InsertCutSurface(
                bool(flip), 0, True, False, _faces_array(solids), error
            )
            code = getattr(error, "value", error)
            return f"surface {surface_name!r} (SOLIDWORKS error {code}; it must cross the solid)"

        return self._sf_build("cut_with_surface", "cut", _act)
