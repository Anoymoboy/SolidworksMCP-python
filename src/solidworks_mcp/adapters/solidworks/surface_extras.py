"""Surfacing extras from the surfacing sample benchmark (``surfacing-benchmark-gaps``).

``list_edges`` and ``trace_sketch_picture`` read; ``mirror_surface`` builds.
Findings from ``spikes/surfacing/benchmark/`` (design.md D4-D7):

- ``ICurve.Evaluate2`` over ``GetCurveParams3``'s ``UMinValue..UMaxValue``
  returns shifted points on straight edges (a 0-10 mm line read -5..5).
  Edge ends come from ``CurveParamData.StartPoint/EndPoint``, the length from
  ``ICurve.GetLength3`` and points along the edge from ``ICurve.GetTessPts``.
- ``InsertMirrorFeature2(True, False, False, knit, 0)`` mirrors surface
  bodies selected as bodies on mark 256 about a plane on mark 2; ``knit``
  joins the copy to the original.
- ``ISketchPicture.GetPixelmap`` returns 4 ints per pixel, row by row from
  the top; ``GetPointOnSketchFromPixel(col, row).ArrayData`` maps a pixel to
  sketch metres, and the inverse of ``ISketch.ModelToSketchTransform`` maps
  sketch to part.
"""

from __future__ import annotations

import math
from typing import Any

from ..base import AdapterResult
from .com_utils import as_list, run_clean
from .surface_faces import SolidWorksSurfaceFacesMixin, _array
from .surfacing import _error, _flag, check_names

# ----------------------------------------------------------------------
# Pure helpers (no COM)
# ----------------------------------------------------------------------

#: Most points ``list_edges`` returns along one edge.
MAX_EDGE_SAMPLES = 200

#: Sides ``trace_sketch_picture`` can look from.
TRACE_SIDES = ("bottom", "top", "left", "right")

#: ``SelectData.Mark`` for bodies in ``InsertMirrorFeature2``, and the plane.
MIRROR_BODY_MARK = 256
MIRROR_PLANE_MARK = 2


def _int_in(value: Any, low: int, high: int) -> bool:
    return (
        isinstance(value, int) and not isinstance(value, bool) and low <= value <= high
    )


def check_edge_query(samples: Any, limit: Any) -> str | None:
    """A problem with ``list_edges``' ``samples`` or ``limit``."""
    if not _int_in(samples, 0, MAX_EDGE_SAMPLES):
        return f"samples must be a whole number from 0 to {MAX_EDGE_SAMPLES}"
    if not _int_in(limit, 1, 10_000):
        return "limit must be a whole number from 1 to 10000"
    return None


def polyline_length(points: list[list[float]]) -> float:
    """Length of a polyline."""
    return sum(math.dist(a, b) for a, b in zip(points, points[1:], strict=False))


def resample(points: list[list[float]], count: int) -> list[list[float]]:
    """``count`` points spaced evenly by arc length along a polyline.

    The first and last points are the polyline's ends; a single point is
    the midpoint.
    """
    if count <= 0 or not points:
        return []
    total = polyline_length(points)
    if len(points) == 1 or total == 0:
        return [list(points[0]) for _ in range(count)]
    targets = (
        [total / 2] if count == 1 else [total * i / (count - 1) for i in range(count)]
    )
    out: list[list[float]] = []
    walked, seg = 0.0, 0
    for target in targets:
        while (
            seg < len(points) - 2
            and walked + math.dist(points[seg], points[seg + 1]) < target
        ):
            walked += math.dist(points[seg], points[seg + 1])
            seg += 1
        a, b = points[seg], points[seg + 1]
        step = math.dist(a, b)
        f = 0.0 if step == 0 else min(max((target - walked) / step, 0.0), 1.0)
        out.append([a[i] + (b[i] - a[i]) * f for i in range(3)])
    return out


def check_trace(
    side: Any, threshold: Any, pixel_box: Any, max_points: Any
) -> str | None:
    """A problem with ``trace_sketch_picture``'s options."""
    if side not in TRACE_SIDES:
        return f"side must be one of {list(TRACE_SIDES)}, got {side!r}"
    if not _int_in(threshold, 1, 765):
        return "threshold must be a whole number from 1 to 765 (R+G+B)"
    if not _int_in(max_points, 2, 2000):
        return "max_points must be a whole number from 2 to 2000"
    if pixel_box is not None:
        if (
            not isinstance(pixel_box, (list, tuple))
            or len(pixel_box) != 4
            or not all(_int_in(v, 0, 1_000_000) for v in pixel_box)
        ):
            return "pixel_box must be [col0, row0, col1, row1] in whole pixels"
        if pixel_box[0] > pixel_box[2] or pixel_box[1] > pixel_box[3]:
            return "pixel_box needs col0 <= col1 and row0 <= row1"
    return None


def trace_outline(
    pixels: list[int],
    width: int,
    height: int,
    side: str,
    threshold: int,
    pixel_box: list[int] | None = None,
) -> list[tuple[int, int]]:
    """The outline of a picture's ink, seen from ``side``, as ``(col, row)``.

    ``pixels`` holds 4 values per pixel (three colours, then alpha), row by
    row from the top. A pixel is ink when its alpha is above 0 and its three
    colours add up to less than ``threshold``. ``bottom`` gives each column's
    lowest ink pixel (largest row), ``top`` its highest; ``left`` and
    ``right`` give each row's first and last ink pixel.
    """
    c0, r0, c1, r1 = pixel_box or (0, 0, width - 1, height - 1)
    c1, r1 = min(c1, width - 1), min(r1, height - 1)

    def ink(col: int, row: int) -> bool:
        i = (row * width + col) * 4
        px = [int(v) & 255 for v in pixels[i : i + 4]]
        return len(px) == 4 and px[3] > 0 and px[0] + px[1] + px[2] < threshold

    out: list[tuple[int, int]] = []
    if side in ("bottom", "top"):
        rows = range(r1, r0 - 1, -1) if side == "bottom" else range(r0, r1 + 1)
        for col in range(c0, c1 + 1):
            hit = next((row for row in rows if ink(col, row)), None)
            if hit is not None:
                out.append((col, hit))
    else:
        cols = range(c0, c1 + 1) if side == "left" else range(c1, c0 - 1, -1)
        for row in range(r0, r1 + 1):
            hit = next((col for col in cols if ink(col, row)), None)
            if hit is not None:
                out.append((hit, row))
    return out


def sample_evenly(items: list[Any], count: int) -> list[Any]:
    """At most ``count`` items, evenly spread, keeping the first and last."""
    if len(items) <= count:
        return list(items)
    return [items[round(i * (len(items) - 1) / (count - 1))] for i in range(count)]


def _mm(values: Any) -> list[float]:
    return [round(float(v) * 1000.0, 4) for v in list(values)[:3]]


# ----------------------------------------------------------------------
# COM side
# ----------------------------------------------------------------------


def _byref(kind: str) -> Any:
    import pythoncom
    import win32com.client as win32com_client

    vt = pythoncom.VT_R8 if kind == "double" else pythoncom.VT_I4
    return win32com_client.VARIANT(pythoncom.VT_BYREF | vt, 0)


class SolidWorksSurfaceExtrasMixin(SolidWorksSurfaceFacesMixin):
    """Benchmark-gap tools: list edges, mirror surfaces, trace a sketch picture."""

    # -- list_edges ---------------------------------------------------------

    async def list_edges(
        self,
        body: str | None = None,
        open_only: bool = False,
        samples: int = 0,
        limit: int = 200,
    ) -> AdapterResult[dict[str, Any]]:
        """Every edge of the part's bodies with its geometry; see base."""
        problem = check_edge_query(samples, limit)
        if problem:
            return _error(problem)
        guard = self._sf_require_part("list_edges")
        if guard is not None:
            return guard

        def _run() -> dict[str, Any]:
            model = self.currentModel
            edges: list[dict[str, Any]] = []
            names: list[str] = []
            total = 0
            for code, kind in ((0, "solid"), (1, "surface")):
                for found in self._sf_bodies(model, code):
                    name = str(self._attempt(lambda b=found: b.Name) or "")  # type: ignore[attr-defined]
                    names.append(name)
                    if body is not None and name != body:
                        continue
                    _flag(found, "GetEdges")
                    for edge in as_list(self._attempt(lambda b=found: b.GetEdges())):  # type: ignore[attr-defined]
                        entry = self._sf_edge(edge, samples)
                        if open_only and not entry["open"]:
                            continue
                        total += 1
                        if len(edges) < limit:
                            edges.append(
                                {"index": len(edges), "body": name, "body_kind": kind}
                                | entry
                            )
            if body is not None and body not in names:
                raise LookupError(f"No body named {body!r}; bodies: {names or 'none'}")
            return {
                "edges": edges,
                "edge_count": total,
                "returned": len(edges),
                "truncated": total > len(edges),
            }

        return run_clean(self, "list_edges", _run)  # type: ignore[no-any-return]

    def _sf_edge(self, edge: Any, samples: int) -> dict[str, Any]:
        """One edge: kind, ends, midpoint, true length, open, samples."""
        _flag(edge, "GetCurve", "GetCurveParams3", "GetTwoAdjacentFaces2")
        faces = as_list(self._attempt(lambda: edge.GetTwoAdjacentFaces2()))  # type: ignore[attr-defined]
        params = edge.GetCurveParams3()
        start = [float(v) for v in list(params.StartPoint)[:3]]
        end = [float(v) for v in list(params.EndPoint)[:3]]
        curve = _flag(edge.GetCurve(), "IsLine", "IsCircle", "GetLength3", "GetTessPts")
        kind = "other"
        if self._attempt(lambda: curve.IsLine(), False):  # type: ignore[attr-defined]
            kind = "line"
        elif self._attempt(lambda: curve.IsCircle(), False):  # type: ignore[attr-defined]
            kind = "circle"
        length = self._attempt(
            lambda: curve.GetLength3(params.UMinValue, params.UMaxValue)  # type: ignore[attr-defined]
        )
        if kind == "line":
            points = [start, end]
        else:
            flat = as_list(
                self._attempt(
                    lambda: curve.GetTessPts(1e-5, 1e-4, _array(start), _array(end))  # type: ignore[attr-defined]
                )
            )
            points = [
                [float(v) for v in flat[i : i + 3]] for i in range(0, len(flat) - 2, 3)
            ] or [start, end]
        entry: dict[str, Any] = {
            "curve": kind,
            "start_mm": _mm(start),
            "mid_mm": _mm(resample(points, 1)[0]),
            "end_mm": _mm(end),
            "length_mm": (
                round(float(length) * 1000.0, 4)
                if length is not None
                else round(polyline_length(points) * 1000.0, 4)
            ),
            "open": len([f for f in faces if f is not None]) < 2,
        }
        if samples:
            entry["samples_mm"] = [_mm(p) for p in resample(points, samples)]
        return entry

    # -- mirror_surface -------------------------------------------------------

    async def mirror_surface(
        self,
        surface_names: list[str],
        mirror_plane: str,
        knit: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mirror surface bodies about a plane; see base."""
        problem = check_names(surface_names, "surface_names") or check_names(
            [mirror_plane], "mirror_plane"
        )
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            for name in surface_names:
                body = self._sf_sheet_body(model, name)
                self._sf_select_body(model, body, MIRROR_BODY_MARK)
            self._sf_select_feature(model, mirror_plane, MIRROR_PLANE_MARK)
            _flag(model.FeatureManager, "InsertMirrorFeature2").InsertMirrorFeature2(
                True,  # BMirrorBody
                False,  # BGeometryPattern
                False,  # BMerge (solids only)
                bool(knit),  # BKnit
                0,  # ScopeOptions
            )
            return f"surfaces {surface_names} about {mirror_plane!r}"

        return self._sf_build("mirror_surface", "mirror", _act)

    # -- trace_sketch_picture ---------------------------------------------

    async def trace_sketch_picture(
        self,
        sketch_name: str,
        side: str = "bottom",
        threshold: int = 600,
        pixel_box: list[int] | None = None,
        max_points: int = 60,
        picture_index: int = 0,
    ) -> AdapterResult[dict[str, Any]]:
        """Trace a sketch picture's ink outline into points; see base."""
        problem = check_names([sketch_name], "sketch_name") or check_trace(
            side, threshold, pixel_box, max_points
        )
        if not problem and not _int_in(picture_index, 0, 100):
            problem = "picture_index must be a whole number from 0"
        if problem:
            return _error(problem)
        guard = self._sf_require_part("trace_sketch_picture")
        if guard is not None:
            return guard

        def _run() -> dict[str, Any]:
            model = _flag(self.currentModel, "FeatureByName")  # type: ignore[attr-defined]
            feature = self._attempt(lambda: model.FeatureByName(sketch_name))  # type: ignore[attr-defined]
            if feature is None:
                raise LookupError(f"No sketch named {sketch_name!r} in the part")
            _flag(feature, "GetSpecificFeature2")
            sketch = _flag(feature.GetSpecificFeature2(), "GetSketchPictures")
            pictures = as_list(self._attempt(lambda: sketch.GetSketchPictures()))  # type: ignore[attr-defined]
            if len(pictures) <= picture_index:
                raise LookupError(
                    f"Sketch {sketch_name!r} holds {len(pictures)} picture(s); "
                    f"no picture_index {picture_index}"
                )
            picture = _flag(
                pictures[picture_index],
                "GetPixelmapSize",
                "GetPixelmap",
                "GetSize",
                "GetPointOnSketchFromPixel",
            )
            cols, rows = _byref("int"), _byref("int")
            picture.GetPixelmapSize(cols, rows)
            width_px, height_px = int(cols.value), int(rows.value)
            size_w, size_h = _byref("double"), _byref("double")
            picture.GetSize(size_w, size_h)
            pixels = list(picture.GetPixelmap())
            outline = sample_evenly(
                trace_outline(pixels, width_px, height_px, side, threshold, pixel_box),
                max_points,
            )
            to_part = self._sf_sketch_to_part(sketch)
            sketch_mm, part_mm = [], []
            for col, row in outline:
                local = list(picture.GetPointOnSketchFromPixel(col, row).ArrayData)
                sketch_mm.append(
                    [round(local[0] * 1000.0, 4), round(local[1] * 1000.0, 4)]
                )
                part_mm.append(_mm(to_part(local[0], local[1])))
            width_mm = float(size_w.value) * 1000.0
            return {
                "sketch": sketch_name,
                "side": side,
                "pixels": [width_px, height_px],
                "size_mm": [round(width_mm, 4), round(float(size_h.value) * 1000.0, 4)],
                "mm_per_pixel": round(width_mm / width_px, 6) if width_px else None,
                "pixel_points": [list(p) for p in outline],
                "points_sketch_mm": sketch_mm,
                "points_mm": part_mm,
                "count": len(outline),
            }

        return run_clean(self, "trace_sketch_picture", _run)  # type: ignore[no-any-return]

    def _sf_sketch_to_part(self, sketch: Any) -> Any:
        """A function mapping sketch metres ``(x, y)`` to part metres."""
        transform = _flag(sketch.ModelToSketchTransform, "Inverse")
        inverse = transform.Inverse()
        app = _flag(self.swApp, "GetMathUtility")  # type: ignore[attr-defined]
        utility = _flag(app.GetMathUtility(), "CreatePoint")

        def to_part(x: float, y: float) -> list[float]:
            point = _flag(utility.CreatePoint(_array([x, y, 0.0])), "MultiplyTransform")
            return list(point.MultiplyTransform(inverse).ArrayData)

        return to_part
