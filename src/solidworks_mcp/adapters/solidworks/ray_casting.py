"""Cast rays at the active part's solid bodies (add-cast-rays).

Measured live on SOLIDWORKS 2025 (``spikes/geometry/probe_rays.py``;
``com-api-pitfalls.md`` #106): ``IModelDocExtension.RayIntersections``
takes the bodies as ``VT_ARRAY | VT_DISPATCH`` and the origins and
directions as flat ``VT_ARRAY | VT_R8`` metres, and returns the hit count.
``IModelDoc2.GetRayIntersectionsPoints`` then gives ``[body, ray, type, x, y,
z, nx, ny, nz]`` per hit with options 1 (normals) + 2 (faces, read from
``GetRayIntersectionsTopology``) + 4 (16 entering, 32 leaving added to the
type). Every hit along a ray comes back: down through a 40 x 30 x 20 mm
block, z 20 entering (normal +z) then z 0 leaving (normal -z).
"""

from __future__ import annotations

import math
from typing import Any

#: ``swRayPtsOpts_e``: normals + topology + entry/exit.
OPTIONS = 1 | 2 | 4
#: Type bits in each hit (``swRayPtsResults_e``).
ENTERING = 16
LEAVING = 32
_ENTITY_BITS = ((1, "face"), (2, "edge"), (4, "vertex"))
_STRIDE = 9
MAX_RAYS = 100
_ROUND = 6

# ---- pure helpers ------------------------------------------------------------------


def _triple(value: Any, what: str) -> list[float]:
    try:
        numbers = [float(v) for v in value]
    except (TypeError, ValueError):
        numbers = []
    if len(numbers) != 3 or not all(math.isfinite(v) for v in numbers):
        raise ValueError(f"{what} must be three numbers.")
    return numbers


def ray_request(rays: Any) -> list[dict[str, list[float]]]:
    """The checked rays: ``origin_mm`` and a unit ``direction`` each.

    Raises:
        ValueError: No rays, too many, or a bad origin or direction.
    """
    if not isinstance(rays, (list, tuple)) or not rays:
        raise ValueError("rays needs at least one ray.")
    if len(rays) > MAX_RAYS:
        raise ValueError(f"rays takes at most {MAX_RAYS} rays.")
    checked = []
    for i, ray in enumerate(rays, start=1):
        if not isinstance(ray, dict):
            raise ValueError(f"ray {i} needs origin_mm and direction.")
        origin = _triple(ray.get("origin_mm"), f"ray {i} origin_mm")
        direction = _triple(ray.get("direction"), f"ray {i} direction")
        length = math.sqrt(sum(v * v for v in direction))
        if length < 1e-12:
            raise ValueError(f"ray {i} direction must not be zero.")
        checked.append(
            {"origin_mm": origin, "direction": [v / length for v in direction]}
        )
    return checked


def _entity(kind: int) -> str:
    for bit, name in _ENTITY_BITS:
        if kind & bit:
            return name
    return "unknown"


def hits_by_ray(
    raw: Any,
    rays: list[dict[str, list[float]]],
    areas: list[float | None],
    bodies: list[str],
) -> list[dict[str, Any]]:
    """Each ray with its hits nearest first, material length and inside flag.

    Args:
        raw: ``GetRayIntersectionsPoints``: nine numbers per hit, metres.
        rays: The checked rays (mm, unit directions).
        areas: The hit face's area (m^2) per hit, ``None`` when unknown.
        bodies: Body names by index.
    """
    values = list(raw or [])
    per_ray: list[list[dict[str, Any]]] = [[] for _ in rays]
    for n in range(len(values) // _STRIDE):
        body, ray, kind, x, y, z, nx, ny, nz = values[n * _STRIDE : (n + 1) * _STRIDE]
        index = int(ray)
        if not 0 <= index < len(rays):
            continue
        point = [x * 1000.0, y * 1000.0, z * 1000.0]
        origin, direction = rays[index]["origin_mm"], rays[index]["direction"]
        distance = sum(
            (p - o) * d for p, o, d in zip(point, origin, direction, strict=True)
        )
        area = areas[n] if n < len(areas) else None
        flags = int(kind)
        per_ray[index].append(
            {
                "point_mm": [round(v, _ROUND) for v in point],
                "distance_mm": round(distance, _ROUND),
                "entering": bool(flags & ENTERING),
                "leaving": bool(flags & LEAVING),
                "entity": _entity(flags),
                "normal": [round(v, _ROUND) + 0.0 for v in (nx, ny, nz)],
                "face_area_mm2": None if area is None else round(area * 1e6, _ROUND),
                "body": bodies[int(body)] if 0 <= int(body) < len(bodies) else None,
            }
        )
    replies = []
    for ray, hits in zip(rays, per_ray, strict=True):
        hits.sort(key=lambda h: h["distance_mm"])
        material = 0.0
        start = 0.0 if hits and hits[0]["leaving"] else None
        for hit in hits:
            if hit["entering"] and start is None:
                start = hit["distance_mm"]
            elif hit["leaving"] and start is not None:
                material += hit["distance_mm"] - start
                start = None
        replies.append(
            {
                "origin_mm": ray["origin_mm"],
                "direction": [round(v, _ROUND) + 0.0 for v in ray["direction"]],
                "hits": hits,
                "starts_inside": bool(hits) and hits[0]["leaving"],
                "material_mm": round(material, _ROUND),
            }
        )
    return replies


def box_hits(
    rays: list[dict[str, list[float]]], low_mm: list[float], high_mm: list[float]
) -> tuple[list[float], list[float]]:
    """Raw hits and face areas for an axis-aligned box, as SOLIDWORKS gives them.

    For the mock adapter: the same nine numbers per hit (metres) and the hit
    face's area (m^2), so :func:`hits_by_ray` reads both alike.
    """
    raw: list[float] = []
    areas: list[float] = []
    size = [h - lo for lo, h in zip(low_mm, high_mm, strict=True)]
    for index, ray in enumerate(rays):
        origin, direction = ray["origin_mm"], ray["direction"]
        for axis in range(3):
            if abs(direction[axis]) < 1e-12:
                continue
            for side, plane in ((-1.0, low_mm[axis]), (1.0, high_mm[axis])):
                t = (plane - origin[axis]) / direction[axis]
                if t < 0:
                    continue
                point = [o + t * d for o, d in zip(origin, direction, strict=True)]
                others = [a for a in range(3) if a != axis]
                if not all(
                    low_mm[a] - 1e-9 <= point[a] <= high_mm[a] + 1e-9 for a in others
                ):
                    continue
                entering = side * direction[axis] < 0
                normal = [0.0, 0.0, 0.0]
                normal[axis] = side
                kind = 1 | (ENTERING if entering else LEAVING)
                raw += [0.0, float(index), float(kind)]
                raw += [v / 1000.0 for v in point] + normal
                areas.append(size[others[0]] * size[others[1]] * 1e-6)
    return raw, areas


def _variants(bodies: list[Any], rays: list[dict[str, list[float]]]) -> tuple:
    import pythoncom
    import win32com.client as win32

    points = [v / 1000.0 for r in rays for v in r["origin_mm"]]
    vectors = [v for r in rays for v in r["direction"]]
    doubles = pythoncom.VT_ARRAY | pythoncom.VT_R8
    return (
        win32.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, bodies),
        win32.VARIANT(doubles, points),
        win32.VARIANT(doubles, vectors),
    )


# ---- mixin -------------------------------------------------------------------------


class SolidWorksRayCastingMixin:
    """Cast rays at the active part and read the hits back."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def cast_rays(self, rays: list[dict[str, Any]]) -> Any:
        """See ``SolidWorksAdapter.cast_rays``."""
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import flag, run_clean
        from .io import _doc_type, _sw_type_info

        try:
            checked = ray_request(rays)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(self) != 1:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="cast_rays needs an active part document: rays go at a "
                "part's solid bodies.",
            )

        def _cast() -> dict[str, Any]:
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            flag(
                self, model, "GetRayIntersectionsPoints", "GetRayIntersectionsTopology"
            )
            part = _sw_type_info.flagged(model, "IPartDoc")
            bodies = list(self._attempt(lambda: part.GetBodies2(0, True)) or [])
            if not bodies:
                raise ValueError("The part has no solid body to cast rays at.")
            names = [
                str(self._attempt(lambda b=b: b.Name, default="") or "") for b in bodies
            ]
            ext = model.Extension
            flag(self, ext, "RayIntersections")
            count = ext.RayIntersections(
                *_variants(bodies, checked), OPTIONS, 0.0, 0.0, True
            )
            raw = (
                self._attempt(lambda: model.GetRayIntersectionsPoints(), default=None)
                if count
                else None
            )
            faces = list(
                (
                    self._attempt(
                        lambda: model.GetRayIntersectionsTopology(), default=None
                    )
                    if count
                    else None
                )
                or []
            )
            areas = [
                self._attempt(
                    lambda f=f: float(_sw_type_info.flagged(f, "IFace2").GetArea()),
                    default=None,
                )
                if f is not None
                else None
                for f in faces
            ]
            replies = hits_by_ray(raw, checked, areas, names)
            return {
                "rays": replies,
                "hit_count": sum(len(r["hits"]) for r in replies),
            }

        return run_clean(self, "cast_rays", _cast)
