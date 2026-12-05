"""Trim, extend, convert, fillet, chamfer and split in the open sketch.

Measured live on SOLIDWORKS 2025 (``spikes/sketch_edits/probe_sketch_edits.py``;
``com-api-pitfalls.md`` #61):

* ``ISketchManager.SketchTrim(option, x, y, 0)`` and ``SketchExtend(x, y, 0)``
  act only on a selected entity, with the pick point in sketch metres.
  ``SketchTrim`` in closest mode returned False although it trimmed, so the
  sketch is read back instead of trusting the return. A piece with no
  intersection to trim back to is deleted outright.
* Corner mode (1) with two entities selected makes them meet.
* ``SketchUseEdge3(False, False)`` with a face selected by a model point adds
  the face's edges; an edge on top of an existing line adds a duplicate that
  breaks the profile, so duplicates are deleted again.
* ``CreateFillet(radius, 1)`` and ``CreateChamfer(type, d1, d2_or_angle)``
  act on the two selected entities (#64). A chamfer cuts the second-selected
  entity by ``d1`` (the angle is measured from it) and the first-selected by
  ``d2``, so ``other`` is selected first. ``SplitOpenSegment(x, y, 0)``
  splits at a sketch point.

Entity IDs (``Line_1``...) come from the adapter's sketch registry. After an
edit the open sketch is rescanned: a segment matching a registered entity's
geometry keeps its ID; an edited entity keeps its ID on the piece left on its
own line; other segments get new IDs; IDs whose entity is gone are removed.

The module has two halves: pure helpers (validation, matching, messages; no
COM, unit-tested directly) and the COM side (the mixin).
"""

from __future__ import annotations

import math
from typing import Any

MODES = ("closest", "corner")
#: ``swSketchTrimChoice_e``.
TRIM_CODES = {"closest": 0, "corner": 1}
#: ``swSketchSegments_e`` -> (kind, registry prefix).
SEGMENT_KINDS = {
    0: ("line", "Line"),
    1: ("arc", "Arc"),
    2: ("ellipse", "Ellipse"),
    3: ("spline", "Spline"),
    4: ("text", "Text"),
    5: ("parabola", "Parabola"),
}
#: Two points closer than this (mm) are the same point.
TOLERANCE_MM = 1e-3

# ---- pure helpers ------------------------------------------------------------------


def entity_id(value: Any, label: str = "entity") -> str:
    """A sketch entity ID, stripped.

    Raises:
        ValueError: When it is not a non-empty string.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{label} must be a sketch entity ID such as 'Line_1' (as add_line "
            "returned it)."
        )
    return value.strip()


def _numbers(value: Any, count: int) -> bool:
    return (
        isinstance(value, (list, tuple))
        and len(value) == count
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
    )


def sketch_point(value: Any, label: str = "point_mm") -> list[float]:
    """A point ``[x, y]`` in the sketch, mm.

    Raises:
        ValueError: Unless it is two numbers.
    """
    if _numbers(value, 2):
        return [float(v) for v in value]
    raise ValueError(
        f"{label} must be a sketch point [x, y] in mm, as add_line takes them."
    )


def model_point(value: Any, label: str) -> list[float]:
    """A model point ``[x, y, z]`` in mm.

    Raises:
        ValueError: Unless it is three numbers.
    """
    if _numbers(value, 3):
        return [float(v) for v in value]
    raise ValueError(
        f"{label} must be a model point [x, y, z] in mm (list_faces and "
        "list_edges report them)."
    )


def trim_mode(value: Any) -> str:
    """``closest`` or ``corner``.

    Raises:
        ValueError: For anything else.
    """
    word = str(value or "").strip().casefold()
    if word in MODES:
        return word
    raise ValueError("mode must be 'closest' or 'corner'.")


def convert_request(face_point_mm: Any, edge_points_mm: Any) -> dict[str, Any]:
    """What to convert: one face, or one or more edges.

    Raises:
        ValueError: For neither, both, or a bad point.
    """
    if (face_point_mm is None) == (edge_points_mm is None):
        raise ValueError(
            "Give face_point_mm (one face) or edge_points_mm (edges), not both."
        )
    if face_point_mm is not None:
        return {"face": model_point(face_point_mm, "face_point_mm")}
    if not isinstance(edge_points_mm, (list, tuple)) or not edge_points_mm:
        raise ValueError("edge_points_mm must be a list of model points [x, y, z].")
    return {"edges": [model_point(p, "edge_points_mm") for p in edge_points_mm]}


def segment(kind_code: Any, length_m: Any, ends_m: Any) -> dict[str, Any]:
    """A segment as read: kind, ends and length in mm (ends None when unknown)."""
    kind = SEGMENT_KINDS.get(kind_code, (f"type {kind_code}", "Segment"))[0]
    ends = None
    if ends_m:
        ends = [[round(c * 1000.0, 4) for c in point] for point in ends_m]
    return {
        "kind": kind,
        "start_mm": None if ends is None else ends[0],
        "end_mm": None if ends is None else ends[1],
        "length_mm": None if length_m is None else round(float(length_m) * 1000.0, 4),
    }


def signature(seg: dict[str, Any]) -> tuple[Any, ...]:
    """A segment's geometry, ends unordered, for matching."""
    ends = sorted(
        (round(p[0], 3), round(p[1], 3)) for p in (seg["start_mm"], seg["end_mm"]) if p
    )
    return (seg["kind"], tuple(ends), round(seg["length_mm"] or 0.0, 3))


def on_line(old: dict[str, Any], new: dict[str, Any]) -> bool:
    """Whether ``new`` lies on the line through ``old`` (both lines)."""
    if old["kind"] != "line" or new["kind"] != "line":
        return False
    if not (old["start_mm"] and old["end_mm"] and new["start_mm"] and new["end_mm"]):
        return False
    (x1, y1), (x2, y2) = old["start_mm"], old["end_mm"]
    dx, dy = x2 - x1, y2 - y1
    norm = (dx * dx + dy * dy) ** 0.5
    if norm == 0:
        return False
    for px, py in (new["start_mm"], new["end_mm"]):
        if abs((px - x1) * dy - (py - y1) * dx) / norm > TOLERANCE_MM:
            return False
    return True


def match(
    before: dict[str, dict[str, Any]],
    after: list[dict[str, Any]],
    edited: list[str],
) -> tuple[list[str | None], list[str]]:
    """IDs for the segments after an edit, and the IDs that are gone.

    A segment with a registered entity's exact geometry keeps its ID; then an
    ``edited`` entity keeps its ID on the first leftover piece on its line.
    ``None`` marks a segment that needs a new ID.
    """
    ids: list[str | None] = [None] * len(after)
    free = dict(before)
    for i, seg in enumerate(after):
        found = next(
            (k for k, v in free.items() if signature(v) == signature(seg)), None
        )
        if found is not None:
            ids[i] = found
            del free[found]
    for name in edited:
        if name not in free:
            continue
        piece = next(
            (
                i
                for i, seg in enumerate(after)
                if ids[i] is None and on_line(free[name], seg)
            ),
            None,
        )
        if piece is not None:
            ids[piece] = name
            del free[name]
    return ids, sorted(free)


def extra_copies(
    before: list[dict[str, Any]], after: list[dict[str, Any]]
) -> list[int]:
    """Indexes of ``after`` segments that repeat a shape already there before.

    A shape seen ``n`` times before and more often after has its extra copies
    listed (the later ones), so the originals stay.
    """
    left: dict[tuple[Any, ...], int] = {}
    for seg in before:
        left[signature(seg)] = left.get(signature(seg), 0) + 1
    seen: dict[tuple[Any, ...], int] = {}
    extra = []
    for i, seg in enumerate(after):
        key = signature(seg)
        seen[key] = seen.get(key, 0) + 1
        if left.get(key, 0) and seen[key] > left[key]:
            extra.append(i)
    return extra


def unknown_entity(name: str, known: list[str]) -> str:
    """The message for an ID the open sketch does not have."""
    return (
        f"No sketch entity {name!r} in the open sketch; it has: "
        f"{', '.join(known) or 'none'}."
    )


#: What to check when an edit changed nothing, by edit.
_ADVICE = {
    "fillet": "check the two entities meet at a corner and the radius fits on both",
    "chamfer": "check the two entities meet at a corner and the distances fit on both",
    "split": "give a point (sketch mm) on the entity, away from its ends; "
    "closed entities can't be split",
}


def unchanged(what: str) -> str:
    """The message for an edit that changed nothing."""
    advice = _ADVICE.get(
        what,
        "give a point on the entity (sketch mm) near where it should be cut or "
        "extended, and check the entities cross or can meet",
    )
    return f"The {what} changed nothing in the sketch: {advice}."


def chamfer_request(
    distance_mm: Any, angle_deg: Any, distance2_mm: Any
) -> tuple[int, float, float]:
    """The chamfer type (0 distance-angle, 1 two distances) and its two values (m, rad).

    Raises:
        ValueError: For bad sizes, or an angle and a second distance together.
    """
    from .part_features import positive

    first = positive(distance_mm, "distance_mm")
    if angle_deg is not None and distance2_mm is not None:
        raise ValueError("Give angle_deg or distance2_mm, not both.")
    if distance2_mm is not None:
        return 1, first / 1000.0, positive(distance2_mm, "distance2_mm") / 1000.0
    angle = 45.0 if angle_deg is None else angle_deg
    if (
        isinstance(angle, bool)
        or not isinstance(angle, (int, float))
        or not (0 < angle < 90)
    ):
        raise ValueError("angle_deg must be between 0 and 90 degrees.")
    return 0, first / 1000.0, math.radians(angle)


# ---- COM side ---------------------------------------------------------------------


def _null() -> Any:
    import pythoncom
    import win32com.client as win32

    return win32.VARIANT(pythoncom.VT_DISPATCH, None)


def _active_sketch(adapter: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    sketch = adapter._attempt(
        lambda: adapter.currentSketchManager.ActiveSketch, default=None
    ) or getattr(adapter, "currentSketch", None)
    if sketch is None:
        raise RuntimeError(
            "SOLIDWORKS has no active sketch: open one with create_sketch."
        )
    sketch = _sw_type_info.flagged(sketch, "ISketch")
    flag(adapter, sketch, "GetSketchSegments")
    return sketch


def describe(adapter: Any, raw: Any) -> dict[str, Any]:
    """One sketch segment, read."""
    from .com_utils import flag
    from .io import _sw_type_info

    seg = _sw_type_info.flagged(raw, "ISketchSegment")
    flag(adapter, seg, "GetType", "GetLength")
    kind = adapter._attempt(lambda: int(seg.GetType()), default=None)
    length = adapter._attempt(lambda: float(seg.GetLength()), default=None)
    ends = None
    if kind in (0, 1):
        curve = _sw_type_info.flagged(raw, "ISketchLine" if kind == 0 else "ISketchArc")
        flag(adapter, curve, "GetStartPoint2", "GetEndPoint2")
        start = adapter._attempt(lambda: curve.GetStartPoint2(), default=None)
        end = adapter._attempt(lambda: curve.GetEndPoint2(), default=None)
        if start is not None and end is not None:
            ends = [[float(start.X), float(start.Y)], [float(end.X), float(end.Y)]]
    return segment(kind, length, ends)


def scan(adapter: Any) -> list[tuple[Any, dict[str, Any]]]:
    """Every segment of the open sketch with its description."""
    sketch = _active_sketch(adapter)
    raw = adapter._attempt(lambda: sketch.GetSketchSegments(), default=None)
    return [(s, describe(adapter, s)) for s in list(raw or [])]


def registered(adapter: Any) -> dict[str, dict[str, Any]]:
    """The registry's single-segment entities, described."""
    out = {}
    for name, entity in list(adapter._sketch_entities.items()):
        if entity is not None and not isinstance(entity, (list, tuple)):
            out[name] = describe(adapter, entity)
    return out


def rekey(
    adapter: Any,
    before: dict[str, dict[str, Any]],
    edited: list[str],
) -> dict[str, Any]:
    """Rescan the open sketch, keep or assign IDs, and describe it."""
    after = scan(adapter)
    ids, removed = match(before, [d for _, d in after], edited)
    for name in removed:
        adapter._sketch_entities.pop(name, None)
    segments: list[dict[str, Any]] = []
    added: list[str] = []
    for (raw, desc), name in zip(after, ids, strict=True):
        if name is None:
            prefix = next(
                (p for k, p in SEGMENT_KINDS.values() if k == desc["kind"]), "Segment"
            )
            name = adapter._register_sketch_entity(prefix, raw)
            added.append(name)
        else:
            adapter._sketch_entities[name] = raw
        segments.append({"id": name, **desc})
    return {"segments": segments, "added": added, "removed": removed}


def _select(adapter: Any, names: list[str]) -> None:
    from .sketch import _select_sketch_entities

    adapter._attempt(lambda: adapter.currentModel.ClearSelection2(True))
    _select_sketch_entities(adapter, names, mark=0)


def _check_known(adapter: Any, names: list[str]) -> None:
    known = sorted(adapter._sketch_entities)
    for name in names:
        if name not in adapter._sketch_entities:
            raise LookupError(unknown_entity(name, known))


class SolidWorksSketchEditsMixin:
    """Trim, extend and convert entities in the open sketch."""

    currentModel: Any
    currentSketchManager: Any
    _sketch_entities: dict[str, Any]
    _attempt: Any
    _handle_com_operation: Any
    _register_sketch_entity: Any

    def _sketch_edit_op(self, operation: str, fn: Any) -> Any:
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import run_clean

        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if not getattr(self, "currentSketchManager", None):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active sketch: open one with create_sketch.",
            )
        return run_clean(self, operation, fn)

    def _edit(self, names: list[str], what: str, call: Any) -> dict[str, Any]:
        _check_known(self, names)
        before = registered(self)
        shapes = sorted(signature(d) for _, d in scan(self))
        _select(self, names)
        manager = self.currentSketchManager
        from .com_utils import flag

        flag(
            self,
            manager,
            "SketchTrim",
            "SketchExtend",
            "CreateFillet",
            "CreateChamfer",
            "SplitOpenSegment",
        )
        self._attempt(lambda: call(manager))
        self._attempt(lambda: self.currentModel.ClearSelection2(True))
        result = rekey(self, before, names)  # both lines of a corner keep their IDs
        if sorted(signature(s) for s in result["segments"]) == shapes:
            raise RuntimeError(unchanged(what))
        return result

    async def sketch_trim(
        self,
        entity: str,
        point_mm: list[float],
        mode: str = "closest",
        other: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.sketch_trim``."""
        from .simulation import _invalid

        try:
            target = entity_id(entity)
            point = sketch_point(point_mm)
            how = trim_mode(mode)
            names = [target]
            if how == "corner":
                names.append(entity_id(other, "other"))
            elif other is not None:
                raise ValueError("other goes with mode 'corner' only.")
        except ValueError as exc:
            return _invalid(str(exc))
        code = TRIM_CODES[how]
        x, y = point[0] / 1000.0, point[1] / 1000.0

        def _trim() -> dict[str, Any]:
            done = self._edit(names, "trim", lambda m: m.SketchTrim(code, x, y, 0))
            return {"entity": target, "mode": how, **done}

        return self._sketch_edit_op("sketch_trim", _trim)

    async def sketch_extend(self, entity: str, point_mm: list[float]) -> Any:
        """See ``SolidWorksAdapter.sketch_extend``."""
        from .simulation import _invalid

        try:
            target = entity_id(entity)
            point = sketch_point(point_mm)
        except ValueError as exc:
            return _invalid(str(exc))
        x, y = point[0] / 1000.0, point[1] / 1000.0

        def _extend() -> dict[str, Any]:
            done = self._edit([target], "extend", lambda m: m.SketchExtend(x, y, 0))
            return {"entity": target, **done}

        return self._sketch_edit_op("sketch_extend", _extend)

    async def sketch_fillet(self, entity: str, other: str, radius_mm: float) -> Any:
        """See ``SolidWorksAdapter.sketch_fillet``."""
        from .part_features import positive
        from .simulation import _invalid

        try:
            target, second = entity_id(entity), entity_id(other, "other")
            radius = positive(radius_mm, "radius_mm")
        except ValueError as exc:
            return _invalid(str(exc))

        def _fillet() -> dict[str, Any]:
            done = self._edit(
                [target, second], "fillet", lambda m: m.CreateFillet(radius / 1000.0, 1)
            )
            return {"entity": target, "other": second, "radius_mm": radius, **done}

        return self._sketch_edit_op("sketch_fillet", _fillet)

    async def sketch_chamfer(
        self,
        entity: str,
        other: str,
        distance_mm: float,
        angle_deg: float | None = None,
        distance2_mm: float | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.sketch_chamfer``."""
        from .simulation import _invalid

        try:
            target, second = entity_id(entity), entity_id(other, "other")
            kind, first, rest = chamfer_request(distance_mm, angle_deg, distance2_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _chamfer() -> dict[str, Any]:
            # other first: the first distance and the angle go to the second pick
            done = self._edit(
                [second, target],
                "chamfer",
                lambda m: m.CreateChamfer(kind, first, rest),
            )
            return {
                "entity": target,
                "other": second,
                "distance_mm": round(first * 1000.0, 6),
                "angle_deg": None if kind else round(math.degrees(rest), 6),
                "distance2_mm": round(rest * 1000.0, 6) if kind else None,
                **done,
            }

        return self._sketch_edit_op("sketch_chamfer", _chamfer)

    async def sketch_split(self, entity: str, point_mm: list[float]) -> Any:
        """See ``SolidWorksAdapter.sketch_split``."""
        from .simulation import _invalid

        try:
            target = entity_id(entity)
            point = sketch_point(point_mm)
        except ValueError as exc:
            return _invalid(str(exc))
        x, y = point[0] / 1000.0, point[1] / 1000.0

        def _split() -> dict[str, Any]:
            done = self._edit([target], "split", lambda m: m.SplitOpenSegment(x, y, 0))
            return {"entity": target, "point_mm": point, **done}

        return self._sketch_edit_op("sketch_split", _split)

    async def sketch_convert_entities(
        self,
        face_point_mm: list[float] | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.sketch_convert_entities``."""
        from .simulation import _invalid

        try:
            request = convert_request(face_point_mm, edge_points_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _convert() -> dict[str, Any]:
            from .com_utils import flag

            before = registered(self)
            existing = scan(self)
            model = self.currentModel
            ext = model.Extension
            self._attempt(lambda: model.ClearSelection2(True))
            kind = "FACE" if "face" in request else "EDGE"
            points = [request["face"]] if "face" in request else request["edges"]
            for index, point in enumerate(points):
                x, y, z = (c / 1000.0 for c in point)
                if not self._attempt(
                    lambda x=x, y=y, z=z, i=index: ext.SelectByID2(
                        "", kind, x, y, z, i > 0, 0, _null(), 0
                    ),
                    default=False,
                ):
                    self._attempt(lambda: model.ClearSelection2(True))
                    raise LookupError(
                        f"The point {point} mm selects no {kind.lower()}: give a "
                        f"model point on one (list_faces, list_edges)."
                    )
            manager = self.currentSketchManager
            flag(self, manager, "SketchUseEdge3")
            self._attempt(lambda: manager.SketchUseEdge3(False, False))
            self._attempt(lambda: model.ClearSelection2(True))
            after = scan(self)
            repeated = extra_copies([d for _, d in existing], [d for _, d in after])
            for i in repeated:
                raw = after[i][0]
                self._attempt(lambda r=raw: r.Select4(False, _null()))
                self._attempt(lambda: model.EditDelete())
            self._attempt(lambda: model.ClearSelection2(True))
            result = rekey(self, before, [])
            if not result["added"]:
                raise RuntimeError(
                    "Convert entities added nothing new to the sketch"
                    + (" (every edge is already there)." if repeated else ".")
                )
            return {
                "converted": kind.lower(),
                "skipped_duplicates": len(repeated),
                **result,
            }

        return self._sketch_edit_op("sketch_convert_entities", _convert)
