"""A 3-point arc in the open sketch (add-3-point-arc).

Measured live on SOLIDWORKS 2025 (``spikes/sketch_edits/probe_3point_arc.py``;
``com-api-pitfalls.md`` #82): ``ISketchManager.Create3PointArc(start, end,
through)`` (sketch metres, z = 0) from (-20, 0) to (20, 0) through (0, 20)
made a half circle, radius 20, 62.832 mm long. With three points on a line it
still returned an object but added nothing, so the points are checked here
and the arc's length read back against the one worked out by hand.
"""

from __future__ import annotations

import math
from typing import Any

#: How far (mm) the arc's read-back length may be from the hand value.
TOLERANCE_MM = 0.01

# ---- pure helpers ------------------------------------------------------------------


def _point(value: Any, label: str) -> list[float]:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 2
        or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in value
        )
    ):
        raise ValueError(f"{label} must be a sketch point [x, y] in mm.")
    return [float(v) for v in value]


def arc_through(start: Any, end: Any, through: Any) -> dict[str, Any]:
    """The circle through the three points and the arc from start to end via ``through``.

    Raises:
        ValueError: For bad points, or points that make no arc (repeated or
            on one line).
    """
    a = _point(start, "start_mm")
    b = _point(end, "end_mm")
    c = _point(through, "through_mm")
    d = 2.0 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    span = max(math.dist(a, b), math.dist(b, c), math.dist(a, c))
    if span < 1e-9 or abs(d) < 1e-9 * span * span:
        raise ValueError(
            "start_mm, end_mm and through_mm must be three different points not on "
            "one line."
        )
    sq = [p[0] ** 2 + p[1] ** 2 for p in (a, b, c)]
    cx = (sq[0] * (b[1] - c[1]) + sq[1] * (c[1] - a[1]) + sq[2] * (a[1] - b[1])) / d
    cy = (sq[0] * (c[0] - b[0]) + sq[1] * (a[0] - c[0]) + sq[2] * (b[0] - a[0])) / d
    radius = math.dist(a, (cx, cy))

    def angle(p: list[float]) -> float:
        return math.atan2(p[1] - cy, p[0] - cx)

    sweep = (angle(b) - angle(a)) % (2 * math.pi)
    to_mid = (angle(c) - angle(a)) % (2 * math.pi)
    if to_mid > sweep:  # the arc runs the other way round
        sweep = 2 * math.pi - sweep
    return {
        "start_mm": a,
        "end_mm": b,
        "through_mm": c,
        "center_mm": [round(cx, 6), round(cy, 6)],
        "radius_mm": round(radius, 6),
        "length_mm": round(radius * sweep, 6),
    }


# ---- COM side ---------------------------------------------------------------------


class SolidWorksSketchArcsMixin:
    """A 3-point arc in the open sketch."""

    currentModel: Any
    currentSketchManager: Any
    _attempt: Any
    _sketch_edit_op: Any
    _register_sketch_entity: Any

    async def add_arc_3_point(
        self, start_mm: list[float], end_mm: list[float], through_mm: list[float]
    ) -> Any:
        """See ``SolidWorksAdapter.add_arc_3_point``."""
        from .simulation import _invalid

        try:
            arc = arc_through(start_mm, end_mm, through_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            from .com_utils import flag
            from .sketch_edits import describe

            manager = self.currentSketchManager
            flag(self, manager, "Create3PointArc")
            (x1, y1), (x2, y2), (x3, y3) = (
                [v / 1000.0 for v in arc[k]]
                for k in ("start_mm", "end_mm", "through_mm")
            )
            made = self._attempt(
                lambda: manager.Create3PointArc(x1, y1, 0.0, x2, y2, 0.0, x3, y3, 0.0),
                default=None,
            )
            if made is None:
                raise RuntimeError("SOLIDWORKS did not add the arc.")
            length = describe(self, made)["length_mm"]
            if length is None or abs(length - arc["length_mm"]) > TOLERANCE_MM:
                raise RuntimeError(
                    f"SOLIDWORKS added an arc {length} mm long, not the "
                    f"{arc['length_mm']} mm the three points give."
                )
            return {"id": self._register_sketch_entity("Arc", made), **arc}

        return self._sketch_edit_op("add_arc_3_point", _add)
