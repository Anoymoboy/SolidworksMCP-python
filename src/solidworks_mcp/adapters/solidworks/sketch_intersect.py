"""Intersection curves into the open sketch (add-intersection-curve).

Measured live on SOLIDWORKS 2025
(``spikes/sketch_edits/probe_intersection.py``; ``com-api-pitfalls.md`` #80):
with the faces selected as entities (``IEntity.Select4`` with a null
``VT_DISPATCH``; ``SelectByID2`` by point did not pick them while the sketch
was open), ``IModelDoc2.Sketch3DIntersections()`` adds the curves where the
sketch plane cuts them. A Right Plane sketch through a 60 x 40 x 10 mm plate
centred on the origin got four lines, 40, 40, 10 and 10 mm.
"""

from __future__ import annotations

from typing import Any

from . import sketch_edits as _se

# ---- pure helpers ------------------------------------------------------------------


def faces_request(face_points_mm: Any) -> list[list[float]]:
    """The checked face points.

    Raises:
        ValueError: Unless one or more model points.
    """
    if not isinstance(face_points_mm, (list, tuple)) or not face_points_mm:
        raise ValueError(
            "face_points_mm must be one or more model points [x, y, z] in mm, one "
            "on each face to intersect."
        )
    return [
        _se.model_point(point, f"face_points_mm[{i}]")
        for i, point in enumerate(face_points_mm)
    ]


# ---- COM side ---------------------------------------------------------------------


class SolidWorksSketchIntersectMixin:
    """Intersection curves into the open sketch."""

    currentModel: Any
    _attempt: Any
    _sketch_edit_op: Any

    async def sketch_intersection_curve(self, face_points_mm: list[list[float]]) -> Any:
        """See ``SolidWorksAdapter.sketch_intersection_curve``."""
        from .simulation import _invalid

        try:
            points = faces_request(face_points_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _intersect() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info
            from .part_features import resolve_faces

            faces = resolve_faces(self, points)
            before = _se.registered(self)
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            flag(self, model, "Sketch3DIntersections", "ClearSelection2")
            self._attempt(lambda: model.ClearSelection2(True))
            for i, face in enumerate(faces):
                entity = _sw_type_info.flagged(face, "IEntity")
                flag(self, entity, "Select4")
                if not self._attempt(
                    lambda e=entity, i=i: e.Select4(i > 0, _se._null()), default=False
                ):
                    self._attempt(lambda: model.ClearSelection2(True))
                    raise RuntimeError(
                        f"SOLIDWORKS did not select the face at {points[i]} mm."
                    )
            self._attempt(lambda: model.Sketch3DIntersections())
            self._attempt(lambda: model.ClearSelection2(True))
            result = _se.rekey(self, before, [])
            if not result["added"]:
                raise RuntimeError(
                    "The sketch plane does not cut those faces: no intersection "
                    "curve was added."
                )
            return {"faces": len(faces), **result}

        return self._sketch_edit_op("sketch_intersection_curve", _intersect)
