"""A flat pattern check: extents and self-overlap (complete-sheet-metal-topics phase 8).

Measured on SOLIDWORKS 2025 (``spikes/sheet_metal/probe_gauge_flat.py``;
pitfall #51): SOLIDWORKS flattens a part whose flanges unfold onto each other
without complaint. The flat body stays one body with the folded volume, and
its top face is one face whose area counts the overlap twice. What shows the
overlap is the outline: on an L-shaped plate with flanges on both inner edges
of its notch, the top face's outer loop crosses itself, and the crossing
edges' side faces belong to the two flanges (``IFace2.GetFeature``).

So the check flattens, takes the largest planar face of the flat body (the
flat's top or bottom), projects its loops' edges (curves tessellated) onto
that plane, and tests every pair of segments that share no end for a proper
crossing. The part is folded again afterwards.
"""

from __future__ import annotations

import math
from typing import Any, cast

from ..base import AdapterResult
from .features import _is_suppressed
from .sheet_metal import _FLAT_PATTERN_TYPE, SolidWorksSheetMetalMixin, _flag

_TESS_TOLERANCE_M = 1e-4
_TOUCH_MM = 1e-6

Segment = tuple[tuple[float, float], tuple[float, float], tuple[str, ...]]


def _cross(
    o: tuple[float, float], a: tuple[float, float], b: tuple[float, float]
) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def crossings(segments: list[Segment]) -> list[tuple[Segment, Segment]]:
    """Pairs of segments that cross properly (sharing no end, not just touching)."""
    hits = []
    for i, (a1, a2, na) in enumerate(segments):
        for b1, b2, nb in segments[i + 1 :]:
            if any(math.dist(p, q) < _TOUCH_MM for p in (a1, a2) for q in (b1, b2)):
                continue
            d1, d2 = _cross(b1, b2, a1), _cross(b1, b2, a2)
            d3, d4 = _cross(a1, a2, b1), _cross(a1, a2, b2)
            if min(abs(d1), abs(d2), abs(d3), abs(d4)) < 1e-9:
                continue
            if (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0):
                hits.append(((a1, a2, na), (b1, b2, nb)))
    return hits


def plane_basis(normal: list[float]) -> tuple[list[float], list[float]]:
    """Two unit vectors spanning the plane with ``normal``."""
    seed = [1.0, 0.0, 0.0] if abs(normal[0]) < 0.9 else [0.0, 1.0, 0.0]
    dot = sum(s * n for s, n in zip(seed, normal, strict=True))
    u = [s - dot * n for s, n in zip(seed, normal, strict=True)]
    size = math.sqrt(sum(c * c for c in u))
    u = [c / size for c in u]
    v = [
        normal[1] * u[2] - normal[2] * u[1],
        normal[2] * u[0] - normal[0] * u[2],
        normal[0] * u[1] - normal[1] * u[0],
    ]
    return u, v


class SolidWorksSheetMetalFlatCheckMixin(SolidWorksSheetMetalMixin):
    """The flat pattern check for the PyWin32 adapter."""

    def _sm_flat_face(self) -> Any:
        """The flat body's largest planar face."""
        model = _flag(self.currentModel, "GetBodies2")
        best, best_area = None, 0.0
        for body in self._attempt(lambda: model.GetBodies2(0, True)) or ():
            for face in (
                self._attempt(lambda b=body: _flag(b, "GetFaces").GetFaces()) or ()
            ):
                _flag(face, "GetSurface", "GetArea")
                surface = _flag(self._attempt(lambda f=face: f.GetSurface()), "IsPlane")
                if surface is None or not self._attempt(lambda s=surface: s.IsPlane()):
                    continue
                area = float(self._attempt(lambda f=face: f.GetArea(), 0.0) or 0.0)
                if area > best_area:
                    best, best_area = face, area
        if best is None:
            raise RuntimeError("The flat pattern has no flat face to check")
        return best

    def _sm_face_segments(self, face: Any, flat_name: str) -> list[Segment]:
        """The face's loops as 2D segments (mm) with the features beside each edge."""
        params = self._attempt(
            lambda: _flag(face, "GetSurface").GetSurface().PlaneParams
        )
        params = params() if callable(params) else params
        u, v = plane_basis([float(c) for c in list(params)[:3]])

        def flat(point: list[float]) -> tuple[float, float]:
            return (
                sum(p * c for p, c in zip(point, u, strict=True)) * 1000.0,
                sum(p * c for p, c in zip(point, v, strict=True)) * 1000.0,
            )

        segments: list[Segment] = []
        for loop in _flag(face, "GetLoops").GetLoops() or ():
            for edge in _flag(loop, "GetEdges").GetEdges() or ():
                _flag(edge, "GetCurve", "GetCurveParams3", "GetTwoAdjacentFaces2")
                ends = edge.GetCurveParams3()
                start, end = list(ends.StartPoint)[:3], list(ends.EndPoint)[:3]
                curve = _flag(edge.GetCurve(), "IsLine", "GetTessPts")
                points = [start, end]
                if not curve.IsLine():
                    tess = list(
                        curve.GetTessPts(
                            _TESS_TOLERANCE_M, _TESS_TOLERANCE_M, start, end
                        )
                        or ()
                    )
                    points = [
                        tess[i : i + 3] for i in range(0, len(tess) - 2, 3)
                    ] or points
                names = []
                for side in edge.GetTwoAdjacentFaces2() or ():
                    owner = self._attempt(
                        lambda s=side: _flag(s, "GetFeature").GetFeature()
                    )
                    name = None if owner is None else str(owner.Name)
                    if name and name != flat_name:
                        names.append(name)
                flat_points = [flat(p) for p in points]
                segments += [
                    (flat_points[i], flat_points[i + 1], tuple(names))
                    for i in range(len(flat_points) - 1)
                ]
        return segments

    async def check_flat_pattern(self) -> AdapterResult[dict[str, Any]]:
        """Flatten, report extents and self-overlap, fold back; see the base adapter."""
        guard = self._sm_require_part("check_flat_pattern")
        if guard is not None:
            return guard

        def _check() -> dict[str, Any]:
            self._sm_parameters()
            flat = self._sm_first(_FLAT_PATTERN_TYPE)
            if flat is None:
                raise LookupError("The part has no Flat-Pattern feature to check")
            was_flat = _is_suppressed(self, flat) is False
            if not was_flat:
                self._sm_set_flat_pattern(flat, suppress=False)
            try:
                box = self._sm_body_box_mm()
                hits = crossings(
                    self._sm_face_segments(self._sm_flat_face(), str(flat.Name))
                )
            finally:
                self._sm_set_flat_pattern(flat, suppress=True)
            features = sorted({n for pair in hits for seg in pair for n in seg[2]})
            return {
                "flat_box_mm": box,
                "flat_extents_mm": [round(box[i + 3] - box[i], 4) for i in range(3)],
                "overlaps": bool(hits),
                "crossings": len(hits),
                "overlapping_features": features,
                "was_flat": was_flat,
                "folded": True,
                "volume_mm3": self._sm_volume(),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("check_flat_pattern", _check),  # type: ignore[attr-defined]
        )

    def _sm_body_box_mm(self) -> list[float]:
        model = _flag(self.currentModel, "GetBodies2")
        lo, hi = [math.inf] * 3, [-math.inf] * 3
        for body in self._attempt(lambda: model.GetBodies2(0, True)) or ():
            box = list(
                self._attempt(lambda b=body: _flag(b, "GetBodyBox").GetBodyBox()) or ()
            )
            if len(box) == 6:
                lo = [min(lo[i], box[i] * 1000.0) for i in range(3)]
                hi = [max(hi[i], box[i + 3] * 1000.0) for i in range(3)]
        if not all(math.isfinite(c) for c in lo):
            raise RuntimeError("The flat pattern has no body")
        return [round(c, 4) for c in lo + hi]
