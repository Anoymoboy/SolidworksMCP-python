"""Draft and wall-thickness analysis of the active part (add-analyze-geometry).

Measured live on SOLIDWORKS 2025 (``spikes/geometry/probe_draft.py``;
``com-api-pitfalls.md`` #108): ``IFace2.GetTessNorms`` gives three outward
unit-normal components per tessellation vertex, in the same order as
``GetTessTriangles(True)`` gives the vertices. A planar face yields one
normal, a 5 degree drafted cone 49, all 5 degrees off the pull. Draft is
``asin(normal . pull)``: on a 40 x 30 x 20 mm block drafted 5 degrees about
its base, the four walls read -5 against the +Y pull.

Thickness casts a ray from just inside each face along its inward normal,
from the sample point moved onto the face (``GetClosestPointOn``: a
tessellation centroid sits on a chord, inside a hole's void):
the first hit is the wall the ray leaves through, and its distance plus the
inset is the wall thickness there (20 mm through the block from either the
top or the bottom face).
"""

from __future__ import annotations

import math
from typing import Any

ANALYSIS_TYPES = ("draft", "thickness")
DEFAULT_LIMIT = 200
MAX_LIMIT = 500
DEFAULT_MIN_DRAFT_DEG = 1.0
#: How far inside the face the thickness ray starts, mm.
INSET_MM = 0.001
#: Normals per face kept for the draft range (unique to 4 decimals).
MAX_NORMALS = 500
#: cast_rays takes at most this many rays a call.
RAY_BATCH = 100
_ROUND = 4

# ---- pure helpers ------------------------------------------------------------------


def _unit(value: Any, what: str) -> list[float]:
    try:
        numbers = [float(v) for v in value]
    except (TypeError, ValueError):
        numbers = []
    if len(numbers) != 3 or not all(math.isfinite(v) for v in numbers):
        raise ValueError(f"{what} must be three numbers.")
    length = math.sqrt(sum(v * v for v in numbers))
    if length < 1e-12:
        raise ValueError(f"{what} must not be zero.")
    return [v / length for v in numbers]


def analysis_request(
    analysis_type: Any,
    pull_direction: Any = None,
    min_draft_deg: Any = DEFAULT_MIN_DRAFT_DEG,
    min_thickness_mm: Any = None,
    limit: Any = DEFAULT_LIMIT,
) -> dict[str, Any]:
    """The checked analysis request.

    Raises:
        ValueError: An unknown type, a draft without a pull direction, or a
            bad angle, thickness or limit.
    """
    kind = str(analysis_type or "").strip().lower()
    if kind not in ANALYSIS_TYPES:
        raise ValueError(
            f"analysis_type must be one of {', '.join(ANALYSIS_TYPES)}; "
            f"got {analysis_type!r}."
        )
    try:
        count = int(limit)
    except (TypeError, ValueError):
        count = 0
    if not 1 <= count <= MAX_LIMIT:
        raise ValueError(f"limit must be between 1 and {MAX_LIMIT}.")
    request: dict[str, Any] = {"analysis_type": kind, "limit": count}
    if kind == "draft":
        if pull_direction is None:
            raise ValueError(
                "A draft analysis needs pull_direction: the direction the mold "
                "opens, e.g. [0, 1, 0]."
            )
        request["pull_direction"] = _unit(pull_direction, "pull_direction")
        angle = float(min_draft_deg)
        if not 0.0 < angle < 90.0:
            raise ValueError("min_draft_deg must be between 0 and 90 degrees.")
        request["min_draft_deg"] = angle
    elif min_thickness_mm is not None:
        thickness = float(min_thickness_mm)
        if not thickness > 0.0:
            raise ValueError("min_thickness_mm must be greater than 0.")
        request["min_thickness_mm"] = thickness
    return request


def face_sample(triangles: Any, norms: Any) -> dict[str, Any] | None:
    """A point (mm) and outward normal from a face's tessellation, plus its normals.

    The point is the centroid of the largest triangle, its normal the mean
    of that triangle's three vertex normals; ``normals`` are the face's
    distinct vertex normals. ``None`` when the face has no tessellation.
    """
    points = [float(v) for v in (triangles or [])]
    vectors = [float(v) for v in (norms or [])]
    if len(points) < 9 or len(vectors) < len(points):
        return None
    candidates = []
    for start in range(0, len(points) - 8, 9):
        a, b, c = (points[start + 3 * k : start + 3 * k + 3] for k in range(3))
        ab = [b[i] - a[i] for i in range(3)]
        ac = [c[i] - a[i] for i in range(3)]
        cross = (
            ab[1] * ac[2] - ab[2] * ac[1],
            ab[2] * ac[0] - ab[0] * ac[2],
            ab[0] * ac[1] - ab[1] * ac[0],
        )
        centroid = [(a[i] + b[i] + c[i]) / 3 for i in range(3)]
        mean = [sum(vectors[start + 3 * k + i] for k in range(3)) for i in range(3)]
        candidates.append((math.sqrt(sum(v * v for v in cross)), centroid, mean))
    best = max(candidates, key=lambda c: c[0])
    length = math.sqrt(sum(v * v for v in best[2]))
    if length < 1e-12:
        return None
    normals: list[list[float]] = []
    seen: set[tuple[float, ...]] = set()
    for start in range(0, len(vectors) - 2, 3):
        key = tuple(round(v, _ROUND) + 0.0 for v in vectors[start : start + 3])
        if key not in seen and len(normals) < MAX_NORMALS:
            seen.add(key)
            normals.append(vectors[start : start + 3])
    return {
        "point_mm": [round(v * 1000.0, 6) for v in best[1]],
        "normal": [v / length for v in best[2]],
        "normals": normals,
    }


def _draft_deg(normal: list[float], pull: list[float]) -> float:
    dot = sum(n * p for n, p in zip(normal, pull, strict=True))
    return math.degrees(math.asin(max(-1.0, min(1.0, dot))))


def draft_class(low: float, high: float, minimum: float) -> str:
    """``positive``, ``negative``, ``straddle`` or ``requires_draft``.

    Positive faces release along the pull, negative ones against it (the
    other mold half); a straddle face does both, so it crosses the parting
    line; anything else is steeper than ``minimum`` somewhere.
    """
    if high >= minimum and low <= -minimum:
        return "straddle"
    if low >= minimum:
        return "positive"
    if high <= -minimum:
        return "negative"
    return "requires_draft"


def draft_report(
    faces: list[dict[str, Any]], pull: list[float], minimum: float
) -> dict[str, Any]:
    """Each face's draft range and class, and counts per class."""
    rows = []
    counts = {"positive": 0, "negative": 0, "straddle": 0, "requires_draft": 0}
    for face in faces:
        angles = [_draft_deg(n, pull) for n in face["normals"]] or [
            _draft_deg(face["normal"], pull)
        ]
        low, high = min(angles), max(angles)
        kind = draft_class(low, high, minimum)
        counts[kind] += 1
        rows.append(
            {
                "index": face["index"],
                "surface": face["surface"],
                "area_mm2": face["area_mm2"],
                "point_mm": face["point_mm"],
                "draft_min_deg": round(low, 3) + 0.0,
                "draft_max_deg": round(high, 3) + 0.0,
                "class": kind,
            }
        )
    return {
        "pull_direction": [round(v, 6) + 0.0 for v in pull],
        "min_draft_deg": minimum,
        "faces": rows,
        "counts": counts,
        "faces_requiring_draft": [
            r["index"] for r in rows if r["class"] == "requires_draft"
        ],
    }


def thickness_rays(faces: list[dict[str, Any]]) -> list[dict[str, list[float]]]:
    """One ray per face: from ``INSET_MM`` inside it along the inward normal."""
    return [
        {
            "origin_mm": [
                p - n * INSET_MM
                for p, n in zip(f["point_mm"], f["normal"], strict=True)
            ],
            "direction": [-n for n in f["normal"]],
        }
        for f in faces
    ]


def thickness_report(
    faces: list[dict[str, Any]],
    replies: list[dict[str, Any]],
    minimum: float | None,
) -> dict[str, Any]:
    """Each face's wall thickness from its ray, the extremes and the thin faces."""
    rows = []
    for face, reply in zip(faces, replies, strict=True):
        hits = reply.get("hits") or []
        first = hits[0] if hits else None
        thickness = (
            round(first["distance_mm"] + INSET_MM, 4)
            if first is not None and first.get("leaving")
            else None
        )
        rows.append(
            {
                "index": face["index"],
                "surface": face["surface"],
                "area_mm2": face["area_mm2"],
                "point_mm": face["point_mm"],
                "thickness_mm": thickness,
            }
        )
    measured = [r["thickness_mm"] for r in rows if r["thickness_mm"] is not None]
    report: dict[str, Any] = {
        "faces": rows,
        "min_thickness_mm": min(measured) if measured else None,
        "max_thickness_mm": max(measured) if measured else None,
        "unmeasured": [r["index"] for r in rows if r["thickness_mm"] is None],
    }
    if minimum is not None:
        report["thin_limit_mm"] = minimum
        report["thin_faces"] = [
            r["index"]
            for r in rows
            if r["thickness_mm"] is not None and r["thickness_mm"] < minimum
        ]
    return report


# ---- mixin -------------------------------------------------------------------------


class SolidWorksGeometryAnalysisMixin:
    """``analyze_geometry`` over the face sampler and ``cast_rays``."""

    cast_rays: Any

    async def _face_samples(self, limit: int) -> Any:
        """The active part's faces with a point, normal and normals each.

        Returns:
            AdapterResult: ``faces`` (``index``, ``surface``, ``area_mm2``,
            ``point_mm``, ``normal``, ``normals``) and ``face_count``.
        """
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import flag, run_clean
        from .face_selection import FaceInspector
        from .io import _doc_type

        if not getattr(self, "currentModel", None):
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(self) != 1:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="analyze_geometry needs an active part document.",
            )

        def _sample() -> dict[str, Any]:
            inspector = FaceInspector(self)
            faces = inspector._faces()
            out = []
            for _body, face in faces[:limit]:
                flag(self, face, "GetTessNorms")
                sample = face_sample(
                    inspector._try(lambda f=face: f.GetTessTriangles(True)),
                    inspector._try(lambda f=face: f.GetTessNorms()),
                )
                if sample is None:
                    continue
                # A triangle's centroid lies on its chord, off a curved face
                # (inside a hole): move it onto the face.
                on_face = inspector._project(
                    face, [v / 1000.0 for v in sample["point_mm"]]
                )
                if on_face is not None:
                    sample["point_mm"] = [round(v * 1000.0, 6) for v in on_face]
                out.append(
                    {
                        "index": len(out),
                        "surface": inspector._surface(face)[1],
                        "area_mm2": inspector._area_mm2(face),
                        **sample,
                    }
                )
            return {"faces": out, "face_count": len(faces)}

        return run_clean(self, "analyze_geometry", _sample)

    async def analyze_geometry(
        self,
        analysis_type: str,
        pull_direction: list[float] | None = None,
        min_draft_deg: float = DEFAULT_MIN_DRAFT_DEG,
        min_thickness_mm: float | None = None,
        limit: int = DEFAULT_LIMIT,
    ) -> Any:
        """See ``SolidWorksAdapter.analyze_geometry``."""
        from ..base import AdapterResult, AdapterResultStatus

        try:
            request = analysis_request(
                analysis_type, pull_direction, min_draft_deg, min_thickness_mm, limit
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        sampled = await self._face_samples(request["limit"])
        if not sampled.is_success:
            return sampled
        faces = sampled.data["faces"]
        if not faces:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="The part has no faces to analyze.",
            )
        if request["analysis_type"] == "draft":
            report = draft_report(
                faces, request["pull_direction"], request["min_draft_deg"]
            )
        else:
            rays = thickness_rays(faces)
            replies: list[dict[str, Any]] = []
            for start in range(0, len(rays), RAY_BATCH):
                cast = await self.cast_rays(rays[start : start + RAY_BATCH])
                if not cast.is_success:
                    return cast
                replies.extend(cast.data["rays"])
            report = thickness_report(faces, replies, request.get("min_thickness_mm"))
        face_count = sampled.data["face_count"]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "analysis_type": request["analysis_type"],
                **report,
                "face_count": face_count,
                "analyzed": len(faces),
                "truncated": face_count > request["limit"],
            },
        )
