"""Lids that close a part's openings for internal flow (add-flow-lids).

Flow Simulation's Create Lids has no API. Measured live on SOLIDWORKS 2025
(``spikes/simulation/probe_flow_lids.py``; ``com-api-pitfalls.md`` #88), an
open tube (bore r 5 mm, wall to r 15 mm):

* The annular end face (``IFace2.GetLoops``: an outer loop and an inner one,
  the opening; ``Normal()`` (0, -1, 0)) selected with ``IEntity.Select4``,
  ``ISketchManager.InsertSketch(True)`` opens a sketch on it; the outer
  loop's edges selected and ``SketchUseEdge3(False, False)`` copied them; the
  sketch closed and extruded 3 mm: one body, 2 120.575 mm^3 more (pi 15^2 3),
  reaching y = -3 mm (outward).
* Converting only the opening's loop made a 5 mm disc that touched the tube
  along a circle: a second body. The lid must cover the whole face.
"""

from __future__ import annotations

import math
from typing import Any

#: The lid thickness range accepted (mm).
THICKNESS_MM = (0.1, 1000.0)

# ---- pure helpers ------------------------------------------------------------------


def lids_request(face_points_mm: Any, thickness_mm: Any) -> dict[str, Any]:
    """The checked face points and thickness.

    Raises:
        ValueError: For a bad point list or thickness.
    """
    from .sketch_edits import model_point

    if not isinstance(face_points_mm, (list, tuple)) or not face_points_mm:
        raise ValueError(
            "face_points_mm must be one or more model points [x, y, z] in mm, each on "
            "the flat face around an opening."
        )
    points = [
        model_point(point, f"face_points_mm[{i}]")
        for i, point in enumerate(face_points_mm)
    ]
    low, high = THICKNESS_MM
    if (
        isinstance(thickness_mm, bool)
        or not isinstance(thickness_mm, (int, float))
        or not math.isfinite(thickness_mm)
        or not low <= thickness_mm <= high
    ):
        raise ValueError(f"thickness_mm must be from {low:g} to {high:g} mm.")
    return {"points": points, "thickness_mm": float(thickness_mm)}


def grew_outward(before: list[float], after: list[float], normal: Any) -> bool:
    """True when the part's box grew along the face's outward normal."""
    axis = max(range(3), key=lambda i: abs(normal[i]))
    if normal[axis] > 0:
        return after[axis + 3] > before[axis + 3] + 1e-6
    return after[axis] < before[axis] - 1e-6


# ---- COM side ---------------------------------------------------------------------


def body_summary(adapter: Any) -> tuple[int, float, list[float]]:
    """``(bodies, volume mm^3, box mm)`` of the part's solid bodies."""
    from .com_utils import flag
    from .io import _sw_type_info

    part = _sw_type_info.flagged(adapter.currentModel, "IPartDoc")
    flag(adapter, part, "GetBodies2")
    bodies = adapter._attempt(lambda: part.GetBodies2(0, False)) or ()
    volume, box = 0.0, [math.inf] * 3 + [-math.inf] * 3
    for raw in bodies:
        body = _sw_type_info.flagged(raw, "IBody2")
        flag(adapter, body, "GetBodyBox", "GetMassProperties")
        volume += float(body.GetMassProperties(1.0)[3]) * 1e9
        corners = [float(v) * 1000.0 for v in body.GetBodyBox()]
        box = [min(box[i], corners[i]) for i in range(3)] + [
            max(box[i + 3], corners[i + 3]) for i in range(3)
        ]
    return len(bodies), round(volume, 3), [round(v, 3) for v in box]


def sketch_lid(adapter: Any, point: list[float]) -> list[float]:
    """Open a sketch on the face at ``point``, copy its outline and close it.

    Returns:
        list[float]: The face's outward normal.

    Raises:
        LookupError: When the point is on no face.
        ValueError: When the face is not flat or has no opening.
        RuntimeError: When the outline does not copy.
    """
    from .com_utils import flag
    from .io import _sw_type_info
    from .part_features import resolve_faces
    from .sketch_edits import _null

    face = _sw_type_info.flagged(resolve_faces(adapter, [point])[0], "IFace2")
    flag(adapter, face, "GetLoops", "Normal")
    normal = [float(v) for v in (adapter._attempt(lambda: face.Normal()) or (0, 0, 0))]
    if not any(abs(v) > 1e-9 for v in normal):
        raise ValueError(
            f"The face at {point} mm is not flat: a lid goes on the flat face around "
            "an opening."
        )
    outer, openings = [], 0
    for raw in adapter._attempt(lambda: face.GetLoops()) or ():
        loop = _sw_type_info.flagged(raw, "ILoop2")
        flag(adapter, loop, "IsOuter", "GetEdges")
        if loop.IsOuter():
            outer = list(loop.GetEdges() or ())
        else:
            openings += 1
    if not openings:
        raise ValueError(
            f"The face at {point} mm has no opening to close (give a point on the "
            "flat face around a hole)."
        )
    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    flag(adapter, model, "ClearSelection2")
    manager = model.SketchManager
    flag(adapter, manager, "InsertSketch", "SketchUseEdge3")
    model.ClearSelection2(True)
    entity = _sw_type_info.flagged(face, "IEntity")
    flag(adapter, entity, "Select4")
    entity.Select4(False, _null())
    manager.InsertSketch(True)
    model.ClearSelection2(True)
    for i, edge in enumerate(outer):
        handle = _sw_type_info.flagged(edge, "IEntity")
        flag(adapter, handle, "Select4")
        handle.Select4(i > 0, _null())
    copied = adapter._attempt(lambda: manager.SketchUseEdge3(False, False), False)
    model.ClearSelection2(True)
    manager.InsertSketch(True)
    if not copied:
        raise RuntimeError(
            f"SOLIDWORKS did not copy the outline of the face at {point} mm."
        )
    return normal


class SolidWorksFlowLidsMixin:
    """Lids over a part's openings."""

    currentModel: Any
    _handle_com_operation: Any

    async def add_flow_lids(
        self, face_points_mm: list[list[float]], thickness_mm: float = 3.0
    ) -> Any:
        """See ``SolidWorksAdapter.add_flow_lids``."""
        from ..base import AdapterResult, AdapterResultStatus, ExtrusionParameters
        from .com_utils import run_clean
        from .io import _doc_type
        from .simulation import _invalid

        try:
            request = lids_request(face_points_mm, thickness_mm)
        except ValueError as exc:
            return _invalid(str(exc))
        if not self.currentModel:
            return _invalid("No active model")
        if _doc_type(self) not in (None, 1):
            return _invalid("add_flow_lids works on a part.")
        lids = []
        for point in request["points"]:
            measured = run_clean(self, "add_flow_lids", lambda: body_summary(self))
            if not measured.is_success:
                return measured
            bodies, volume, box = measured.data
            sketched = run_clean(
                self, "add_flow_lids", lambda p=point: sketch_lid(self, p)
            )
            if not sketched.is_success:
                return sketched
            made = await self.create_extrusion(  # type: ignore[attr-defined]
                ExtrusionParameters(depth=request["thickness_mm"])
            )
            if not made.is_success:
                return made
            after = run_clean(self, "add_flow_lids", lambda: body_summary(self))
            if not after.is_success:
                return after
            n, new_volume, new_box = after.data
            lid = {
                "face_point_mm": point,
                "feature": getattr(made.data, "name", None),
                "volume_added_mm3": round(new_volume - volume, 3),
            }
            problem = None
            if n > bodies:
                problem = "it made a separate body"
            elif new_volume <= volume or not grew_outward(box, new_box, sketched.data):
                problem = "it did not grow the part outward over the opening"
            if problem:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=f"The lid on the face at {point} mm is wrong: {problem} "
                    "(undo it with undo).",
                    data={"lids": lids + [lid]},
                )
            lids.append(lid)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"thickness_mm": request["thickness_mm"], "lids": lids},
        )
