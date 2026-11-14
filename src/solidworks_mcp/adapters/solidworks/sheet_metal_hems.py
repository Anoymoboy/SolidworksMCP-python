"""Hem width: a hem stopping short of its edge's ends (complete-sheet-metal-topics phase 6).

``IHemFeatureData`` has no offsets, and the hem's own width sketch cannot be
edited (pitfall #49). What works on SOLIDWORKS 2025
(``spikes/sheet_metal/probe_hem_width.py``): split the edge's thin end face
with a split line at each inset (a sketch on that face, selected on mark 4,
the face on mark 1, ``IModelDoc2.InsertSplitLineProject(False, False)``), so
the edge becomes three edges, then hem the middle one. sheet metal benchmark Q6 then weighs
138.129 g against the key's 138.13 g, and the part still flattens.
"""

from __future__ import annotations

import math
from typing import Any

from .features import _BodyEntityPicker
from .sheet_metal import _PICK_TOLERANCE_MM, _double_array, _flag

#: Selection marks InsertSplitLineProject reads.
_SPLIT_SKETCH_MARK = 4
_SPLIT_FACE_MARK = 1
#: How far (mm) a split line may miss its inset point.
_SPLIT_TOLERANCE_MM = 0.01


def check_hem_width_inputs(
    inset_start_mm: float, inset_end_mm: float, miter_gap_mm: float
) -> str | None:
    """Return a problem with hem width inputs, or ``None``."""
    for name, value in (
        ("inset_start_mm", inset_start_mm),
        ("inset_end_mm", inset_end_mm),
        ("miter_gap_mm", miter_gap_mm),
    ):
        if not math.isfinite(value) or value < 0:
            return f"{name} must be 0 or more"
    return None


def ordered_ends(a: list[float], b: list[float]) -> tuple[list[float], list[float]]:
    """An edge's ends, start first: the lower end along the axis it runs most along."""
    along = [q - p for p, q in zip(a, b, strict=True)]
    axis = max(range(3), key=lambda i: abs(along[i]))
    return (a, b) if along[axis] >= 0 else (b, a)


def inset_points(
    start: list[float], end: list[float], inset_start: float, inset_end: float
) -> tuple[list[float], list[float]]:
    """The points ``inset_start`` / ``inset_end`` mm in from each end of an edge."""
    length = math.dist(start, end)
    if inset_start + inset_end >= length:
        raise ValueError(
            f"inset_start_mm + inset_end_mm ({inset_start + inset_end:g}) must be "
            f"less than the edge's length ({length:.3f} mm)"
        )
    unit = [(q - p) / length for p, q in zip(start, end, strict=True)]
    return (
        [p + u * inset_start for p, u in zip(start, unit, strict=True)],
        [q - u * inset_end for q, u in zip(end, unit, strict=True)],
    )


def _cross(a: list[float], b: list[float]) -> list[float]:
    return [
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    ]


class HemWidthSplitter:
    """Split a hem edge at its insets, for the PyWin32 adapter."""

    def __init__(self, adapter: Any) -> None:
        self._adapter = adapter

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        return self._adapter._attempt(fn, default)

    def _point_mm(self, vertex: Any) -> list[float]:
        point = self._attempt(lambda: _flag(vertex, "GetPoint").GetPoint())
        if not point:
            raise RuntimeError("Could not read the hem edge's ends")
        return [float(v) * 1000.0 for v in list(point)[:3]]

    def ends(self, edge: Any) -> tuple[list[float], list[float]]:
        """The edge's ends in mm, start first (see :func:`ordered_ends`)."""
        _flag(edge, "GetStartVertex", "GetEndVertex")
        return ordered_ends(
            self._point_mm(edge.GetStartVertex()), self._point_mm(edge.GetEndVertex())
        )

    def end_face(self, edge: Any) -> Any:
        """The edge's thin end face: the smaller of its two faces."""
        faces = list(
            self._attempt(
                lambda: _flag(edge, "GetTwoAdjacentFaces2").GetTwoAdjacentFaces2()
            )
            or ()
        )
        faces = [f for f in faces if f is not None]
        if not faces:
            raise RuntimeError("Could not read the faces beside the hem edge")
        return min(
            faces,
            key=lambda f: float(
                self._attempt(lambda: _flag(f, "GetArea").GetArea(), 0.0) or 0.0
            ),
        )

    def _sketch_lines(self, face: Any, lines: list[list[list[float]]]) -> Any:
        """Sketch ``lines`` (mm, model coordinates) on ``face``; the sketch feature."""
        adapter = self._adapter
        model = _flag(
            adapter.currentModel, "InsertSketch2", "GetActiveSketch2", "ClearSelection2"
        )
        model.ClearSelection2(True)
        if not _BodyEntityPicker(adapter).select(face, False, 0):
            raise RuntimeError("Could not select the hem edge's end face")
        model.InsertSketch2(True)
        sketch = model.GetActiveSketch2()
        transform = sketch.ModelToSketchTransform  # a property, not a method
        maths = _flag(adapter.swApp.GetMathUtility(), "CreatePoint")
        manager = _flag(model.SketchManager, "CreateLine")

        def to_sketch(point: list[float]) -> list[float]:
            created = _flag(
                maths.CreatePoint(_double_array([v / 1000.0 for v in point])),
                "MultiplyTransform",
            )
            return list(created.MultiplyTransform(transform).ArrayData)

        drawn = 0
        for a_mm, b_mm in lines:
            a, b = to_sketch(a_mm), to_sketch(b_mm)
            drawn += manager.CreateLine(a[0], a[1], 0, b[0], b[1], 0) is not None
        model.InsertSketch2(True)
        model.ClearSelection2(True)
        sketch_feature = adapter._sm_latest("ProfileFeature")
        if drawn < len(lines):
            raise RuntimeError("SOLIDWORKS could not draw the hem's split lines")
        return sketch_feature

    def split(self, edge: Any, inset_start: float, inset_end: float) -> dict[str, Any]:
        """Split ``edge`` at its insets; the middle edge's ends and midpoint (mm)."""
        start, end = self.ends(edge)
        first, last = inset_points(start, end, inset_start, inset_end)
        face = self.end_face(edge)
        normal = list(self._attempt(lambda: face.Normal) or ())
        along = [q - p for p, q in zip(start, end, strict=True)]
        across = (
            _cross([float(v) for v in normal[:3]], along) if len(normal) >= 3 else []
        )
        size = math.sqrt(sum(v * v for v in across)) if across else 0.0
        if not size:
            raise RuntimeError("The hem edge's end face is not flat")
        box = list(self._attempt(lambda: _flag(face, "GetBox").GetBox()) or ())
        centre = [(box[i] + box[i + 3]) * 500.0 for i in range(3)] if box else start
        reach = math.dist(box[:3], box[3:6]) * 1000.0 + 1.0 if box else 10.0
        unit = [v / size for v in across]
        cuts = [
            point
            for point, inset in ((first, inset_start), (last, inset_end))
            if inset > 0
        ]
        lines = [
            [
                [p + u * reach for p, u in zip(point, unit, strict=True)],
                [p - u * reach for p, u in zip(point, unit, strict=True)],
            ]
            for point in cuts
        ]
        sketch = self._sketch_lines(face, lines)
        picker = _BodyEntityPicker(self._adapter)
        at = (centre[0] / 1000.0, centre[1] / 1000.0, centre[2] / 1000.0)
        nearest = picker.nearest("GetFaces", at)
        if nearest is None or nearest[1] * 1000.0 > _PICK_TOLERANCE_MM:
            raise RuntimeError("Could not find the hem edge's end face again")
        model = _flag(
            self._adapter.currentModel, "ClearSelection2", "InsertSplitLineProject"
        )
        model.ClearSelection2(True)
        if not _flag(sketch, "Select2").Select2(False, _SPLIT_SKETCH_MARK):
            raise RuntimeError("Could not select the split line sketch")
        if not picker.select(nearest[0], True, _SPLIT_FACE_MARK):
            raise RuntimeError("Could not select the hem edge's end face")
        self._attempt(lambda: model.InsertSplitLineProject(False, False))
        model.ClearSelection2(True)
        middle = [(p + q) / 2.0 for p, q in zip(first, last, strict=True)]
        split_edges = self._adapter._sm_edges([middle])
        got = self.ends(split_edges[0])
        if any(
            math.dist(a, b) > _SPLIT_TOLERANCE_MM
            for a, b in zip(got, (first, last), strict=True)
        ):
            raise RuntimeError(
                "SOLIDWORKS did not split the hem edge at its insets; check the "
                "edge's end face is flat and free"
            )
        return {
            "edge_mm": [start, end],
            "hem_edge_mm": [first, last],
            "middle_mm": middle,
        }
