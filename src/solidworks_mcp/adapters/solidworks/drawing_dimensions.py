"""Dimensions and hole callouts on drawing views (add-drawing-details, phase B).

Measured live on SOLIDWORKS 2025 (``spikes/drawings/probe_drawing_details.py``;
``com-api-pitfalls.md`` #60):

* View geometry is picked by the model point itself: of the view's visible
  edges (``IView.GetVisibleEntities2(null, 1)``) the one nearest the point
  (``IEdge.GetClosestPointOn``, model coordinates) is selected with
  ``IView.SelectEntity``. A detail view lists no visible entities, and
  ``SelectByID2`` finds nothing in it in either coordinate frame, so
  dimensions go in its parent view.
* ``IModelDoc2.AddDimension2(x, y, 0)`` dimensions what is selected: two
  parallel edges give their distance (``Type2`` 2), a circle its diameter (6).
  ``GetDimension2(0).Value`` is in document units, so the value reported in
  mm or degrees comes from ``SystemValue`` (metres, radians) and ``Value`` is
  only what the text shows.
* ``IDrawingDoc.AutoDimension(entities, h_scheme, h_place, v_scheme, v_place)``
  with the view active adds baseline (or chain, ordinate) dimensions.
* ``AddHoleCallout2(x, y, 0)`` on a selected hole edge works on a plain cut and
  a Hole Wizard hole.

The module has two halves: pure helpers (validation, text, messages; no COM,
unit-tested directly) and the COM side (the mixin).
"""

from __future__ import annotations

import math
from typing import Any

from . import drawing_views as _dv

KINDS = ("horizontal", "vertical", "aligned", "diameter", "radius", "angle")
SCHEMES = {"baseline": 1, "ordinate": 2, "chain": 3}
#: ``swDimensionType_e`` -> the kind the tools report.
DIMENSION_KINDS = {
    1: "ordinate",
    2: "linear",
    3: "angle",
    4: "arc_length",
    5: "radius",
    6: "diameter",
    7: "ordinate",
    8: "ordinate",
    10: "chamfer",
    11: "horizontal",
    12: "vertical",
    14: "radius",
    15: "diameter",
}
#: Which read-back kinds satisfy each requested kind.
_ACCEPTED = {
    "horizontal": {"linear", "horizontal"},
    "vertical": {"linear", "vertical"},
    "aligned": {"linear"},
    "diameter": {"diameter"},
    "radius": {"radius"},
    "angle": {"angle"},
}
#: How close (model mm) a point must be to an edge to pick it.
EDGE_TOLERANCE_MM = 0.5
_TOKENS = {"<MOD-DIAM>": "⌀", "<MOD-DEG>": "°", "<MOD-PM>": "±", "<MOD-RAD>": "R"}
#: ``swSelectType_e`` for what a dimension selects.
_SELECTED = {1: "edge", 2: "face", 3: "vertex", 24: "sketch_segment", 30: "silhouette"}

# ---- pure helpers ------------------------------------------------------------------


# swArcEndCondition_e. Zero denotes a non-arc endpoint.
ARC_CODES = {"center": 1, "min": 2, "max": 3}


def arc_settings(kind: str, requested: Any) -> list[str]:
    """Validate scalar or per-end settings before creating a dimension."""
    if requested is None:
        return ["center", "center"]
    values = [requested] * 2 if isinstance(requested, str) else requested
    if (
        kind not in ("horizontal", "vertical", "aligned")
        or not isinstance(values, list)
        or len(values) != 2
        or any(not isinstance(v, str) or v not in ARC_CODES for v in values)
    ):
        raise ValueError(
            "arc_condition needs center, min or max, or two such settings for a linear distance."
        )
    return values


def arc_targets(
    settings: list[str], arcs: list[bool], requested: Any
) -> list[str | None]:
    """A scalar applies to all arcs. A pair addresses the two endpoints."""
    if (not any(arcs) and requested is not None) or (
        isinstance(requested, list)
        and any(
            not arc and setting != "center"
            for arc, setting in zip(arcs, settings, strict=True)
        )
    ):
        raise ValueError(
            "arc_condition needs an arc endpoint. Use center for the straight end of a pair."
        )
    return [
        setting if arc else None for arc, setting in zip(arcs, settings, strict=True)
    ]


def apply_arc_settings(
    display: Any, settings: list[str], requested: Any
) -> list[str | None]:
    """Read both IDimension endpoints, change only arcs and verify each setting."""
    from .io import _sw_type_info

    dd = _sw_type_info.flagged(display, "IDisplayDimension")
    dim = _sw_type_info.flagged(dd.GetDimension2(0), "IDimension")
    codes = [int(dim.GetArcEndCondition(i)) for i in (1, 2)]
    targets = arc_targets(settings, [code != 0 for code in codes], requested)
    for index, target in enumerate(targets, 1):
        if target is None or codes[index - 1] == ARC_CODES[target]:
            continue
        status = dim.SetArcEndCondition(index, ARC_CODES[target])
        if status != 0 or dim.GetArcEndCondition(index) != ARC_CODES[target]:
            raise RuntimeError(
                f"Arc condition failed at endpoint {index} (status {status}). The dimension was created."
            )
    return targets


def points_for(kind: str, points: Any) -> list[list[float]]:
    """The model points a ``kind`` of dimension needs (one or two).

    Raises:
        ValueError: For the wrong count or a bad point.
    """
    wanted = 1 if kind in ("diameter", "radius") else 2
    if not isinstance(points, (list, tuple)) or len(points) != wanted:
        what = "one point on the circle or arc" if wanted == 1 else "two points"
        raise ValueError(
            f"A {kind} dimension needs {what} in points_mm (model [x, y, z] in mm "
            "on the edges or vertices to dimension)."
        )
    return [_dv.point_mm(p, "points_mm") for p in points]


def offset_value(value: Any) -> float:
    """The text offset (sheet mm), positive.

    Raises:
        ValueError: Unless it is a positive number.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        raise ValueError("offset_mm must be a positive distance in mm on the sheet.")
    return float(value)


def text_position(
    kind: str, sheet: list[list[float]], box: list[float], offset: float
) -> list[float]:
    """Where the dimension's text goes (sheet mm), outside the geometry."""
    xs = [p[0] for p in sheet]
    ys = [p[1] for p in sheet]
    mid = [sum(xs) / len(xs), sum(ys) / len(ys)]
    if kind == "horizontal":
        return [mid[0], box[3] + offset]
    if kind == "vertical":
        return [box[0] - offset, mid[1]]
    return [mid[0] + offset * 0.7, mid[1] + offset * 0.7]


def readable(text: Any) -> str:
    """A dimension text with SOLIDWORKS' tokens turned into symbols."""
    out = str(text or "")
    for token, symbol in _TOKENS.items():
        out = out.replace(token, symbol)
    return out


def dimension_text(prefix: Any, value: Any, suffix: Any) -> str:
    """The text a dimension shows: its prefix, value and suffix.

    A Hole Wizard callout's prefix already holds the sizes, so the value is
    not added again.
    """
    head = readable(prefix)
    if any(ch.isdigit() for ch in head) or value is None:
        return (head + readable(suffix)).strip()
    return f"{head}{float(value):g}{readable(suffix)}".strip()


def short_name(full: Any) -> str | None:
    """``RD1@Drawing View1`` from ``RD1@Drawing View1@Draw1.Drawing``."""
    if not full:
        return None
    return "@".join(str(full).split("@")[:2])


def in_mm_or_degrees(kind: Any, system_value: Any) -> float | None:
    """A dimension's ``SystemValue`` (metres, radians) in mm, or degrees for an angle.

    Args:
        kind: Its ``swDimensionType_e``.
        system_value: The value, or None when SOLIDWORKS gave none.
    """
    if system_value is None:
        return None
    if DIMENSION_KINDS.get(kind) == "angle":
        return round(math.degrees(system_value), 6)
    return round(system_value * 1000.0, 6)


def units_of(kind: Any) -> str | None:
    """The units of a ``swDimensionType_e``'s value: ``deg``, ``mm`` or None.

    None for a type that could not be read or is not a known size: it may be an
    angle, so its value is not to be compared with a length.
    """
    if kind not in DIMENSION_KINDS:
        return None
    return "deg" if DIMENSION_KINDS[kind] == "angle" else "mm"


def describe(view: str, raw: dict[str, Any]) -> dict[str, Any]:
    """A dimension as the tools report it: ``value`` in mm or degrees.

    ``units`` is None when the dimension's type is not known.

    ``raw["shown"]`` is the number the text shows, in document units; the value
    when it is left out.
    """
    kind = DIMENSION_KINDS.get(raw.get("type"), "other")
    value = raw.get("value")
    return {
        "view": view,
        "name": short_name(raw.get("full_name")),
        "kind": kind,
        "value": None if value is None else round(float(value), 6),
        "units": units_of(raw.get("type")),
        "text": dimension_text(
            raw.get("prefix"), raw.get("shown", value), raw.get("suffix")
        ),
        "driven": raw.get("driven") == 1,
    }


def kind_note(asked: str, got: str) -> str | None:
    """A note when SOLIDWORKS made another kind of dimension than asked."""
    if got in _ACCEPTED[asked]:
        return None
    return (
        f"SOLIDWORKS made a {got} dimension where {asked} was asked: it dimensions "
        "what the points select (two parallel edges give their distance, a circle "
        "its diameter, an arc its radius)."
    )


def nothing_selected(point: list[float], view: str, nearest: float | None) -> str:
    """The message for a point on no edge the view shows."""
    how_far = (
        "the view shows no edges"
        if nearest is None
        else f"the nearest edge the view shows is {nearest:g} mm away"
    )
    return (
        f"The point {point} mm is on no edge in view {view!r} ({how_far}): give a "
        "point on an edge or vertex the view shows (list_edges)."
    )


def detail_refused(view: str, parent: str | None) -> str:
    """The message for a dimension asked for in a detail view."""
    return (
        f"Dimensions can't be added in a detail view ({view!r}) yet: SOLIDWORKS "
        f"lists no edges in it. Dimension the feature in its parent view "
        f"({parent!r}); the detail shows the same model."
    )


# ---- COM side ---------------------------------------------------------------------


def geometry_box(
    adapter: Any, found: Any, info: dict[str, Any], xform: list[float]
) -> list[float]:
    """The view's geometry on the sheet: its model box, else its outline less margin."""
    box = _dv.model_box(adapter, found)
    if box:
        return _dv.box_on_sheet(xform, box)
    return _dv.shrink(info["outline_mm"])


def _selection(adapter: Any) -> list[str]:
    from .com_utils import flag

    manager = adapter.currentModel.SelectionManager
    flag(adapter, manager, "GetSelectedObjectCount2", "GetSelectedObjectType3")
    count = adapter._attempt(
        lambda: int(manager.GetSelectedObjectCount2(-1)), default=0
    )
    kinds = []
    for i in range(1, (count or 0) + 1):
        code = adapter._attempt(lambda i=i: int(manager.GetSelectedObjectType3(i, -1)))
        if code != 12:  # the drawing view itself
            kinds.append(_SELECTED.get(code, f"type {code}"))
    return kinds


def nearest_edge(
    adapter: Any, found: Any, point: list[float]
) -> tuple[Any, float | None]:
    """The view's visible edge nearest a model point, and its distance (mm)."""
    from .com_utils import flag
    from .io import _sw_type_info

    flag(adapter, found, "GetVisibleEntities2", "SelectEntity")
    raw = adapter._attempt(
        lambda: found.GetVisibleEntities2(_dv._null(), 1), default=None
    )
    best: tuple[Any, float | None] = (None, None)
    for item in list(raw or []):
        edge = _sw_type_info.flagged(item, "IEdge")
        flag(adapter, edge, "GetClosestPointOn")
        closest = adapter._attempt(
            lambda e=edge: list(e.GetClosestPointOn(*[c / 1000.0 for c in point])),
            default=None,
        )
        if not closest or len(closest) < 3:
            continue
        distance = round(math.dist([c * 1000.0 for c in closest[:3]], point), 3)
        if best[1] is None or distance < best[1]:
            best = (edge, distance)
    return best


def read_dimension(adapter: Any, display: Any) -> dict[str, Any]:
    """A display dimension, raw: ``value`` in mm or degrees, ``shown`` as drawn."""
    from .com_utils import flag
    from .io import _sw_type_info

    dd = _sw_type_info.flagged(display, "IDisplayDimension")
    flag(adapter, dd, "GetDimension2", "GetText")
    attempt = adapter._attempt
    dim = attempt(lambda: _sw_type_info.flagged(dd.GetDimension2(0), "IDimension"))
    kind = attempt(lambda: int(dd.Type2))
    return {
        "type": kind,
        "value": in_mm_or_degrees(kind, attempt(lambda: float(dim.SystemValue))),
        "shown": attempt(lambda: float(dim.Value)),
        "full_name": attempt(lambda: str(dim.FullName)),
        "driven": attempt(lambda: int(dim.DrivenState)),
        "prefix": attempt(lambda: dd.GetText(1)),
        "suffix": attempt(lambda: dd.GetText(2)),
    }


def view_dimensions(adapter: Any, found: Any, name: str) -> list[dict[str, Any]]:
    """Every dimension a view shows, described."""
    from .com_utils import flag

    flag(adapter, found, "GetDisplayDimensions")
    raw = adapter._attempt(lambda: found.GetDisplayDimensions(), default=None)
    return [describe(name, read_dimension(adapter, d)) for d in list(raw or [])]


class SolidWorksDrawingDimensionsMixin:
    """Dimensions, auto-dimensions and hole callouts on drawing views."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _dimension_op(self, operation: str, fn: Any) -> Any:
        return _dv.SolidWorksDrawingViewsMixin._drawing_op(self, operation, fn)

    def _view_frame(self, name: str) -> dict[str, Any]:
        found = _dv.view(self, name)
        info = _dv.read(self, found)
        if info["type"] == "detail":
            raise ValueError(detail_refused(info["name"], info["parent"]))
        if not info["outline_mm"]:
            raise RuntimeError(f"SOLIDWORKS gave no outline for view {name!r}.")
        xform = _dv.transform(self, found)
        return {
            "view": found,
            "info": info,
            "xform": xform,
            "box": geometry_box(self, found, info, xform),
        }

    def _select_points(
        self, frame: dict[str, Any], points: list[list[float]]
    ) -> tuple[list[list[float]], list[str]]:
        info = frame["info"]
        found = frame["view"]
        _dv._activate(self, info["name"])
        model = _dv._model(self)
        self._attempt(lambda: model.ClearSelection2(True))
        for index, point in enumerate(points):
            edge, distance = nearest_edge(self, found, point)
            picked = (
                edge is not None
                and distance is not None
                and distance <= EDGE_TOLERANCE_MM
                and self._attempt(
                    lambda e=edge, i=index: found.SelectEntity(e, i > 0), default=False
                )
            )
            if not picked:
                self._attempt(lambda: model.ClearSelection2(True))
                raise LookupError(nothing_selected(point, info["name"], distance))
        sheet = [_dv.to_sheet(frame["xform"], p) for p in points]
        return sheet, _selection(self)

    async def add_dimension(
        self,
        view: str,
        kind: str,
        points_mm: list[list[float]],
        offset_mm: float = 10.0,
        arc_condition: str | list[str] | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_dimension``."""
        from .simulation import _invalid

        try:
            name = _dv.view_name(view)
            asked = _dv.choice(kind, KINDS, "kind")
            points = points_for(asked, points_mm)
            offset = offset_value(offset_mm)
            settings = arc_settings(asked, arc_condition)
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            frame = self._view_frame(name)
            sheet, selected = self._select_points(frame, points)
            where = text_position(asked, sheet, frame["box"], offset)
            model = _dv._model(self)
            from .com_utils import flag

            flag(self, model, "AddDimension2")
            display = self._attempt(
                lambda: model.AddDimension2(where[0] / 1000, where[1] / 1000, 0)
            )
            self._attempt(lambda: model.ClearSelection2(True))
            if display is None:
                raise RuntimeError(
                    f"SOLIDWORKS made no dimension from what the points selected "
                    f"({', '.join(selected) or 'nothing'})."
                )
            ends = None
            if asked in ("horizontal", "vertical", "aligned"):
                ends = apply_arc_settings(display, settings, arc_condition)
            made = describe(frame["info"]["name"], read_dimension(self, display))
            if ends and any(ends):
                made["arc_condition"] = ends
            return {
                **made,
                "selected": selected,
                "note": kind_note(asked, made["kind"]),
            }

        return self._dimension_op("add_dimension", _add)

    async def auto_dimension_view(self, view: str, scheme: str = "baseline") -> Any:
        """See ``SolidWorksAdapter.auto_dimension_view``."""
        from .simulation import _invalid

        try:
            name = _dv.view_name(view)
            code = SCHEMES[_dv.choice(scheme, tuple(SCHEMES), "scheme")]
        except ValueError as exc:
            return _invalid(str(exc))

        def _auto() -> dict[str, Any]:
            from .com_utils import flag

            frame = self._view_frame(name)
            info = frame["info"]
            before = view_dimensions(self, frame["view"], info["name"])
            _dv._activate(self, info["name"])
            model = _dv._model(self)
            self._attempt(
                lambda: model.Extension.SelectByID2(
                    info["name"], "DRAWINGVIEW", 0, 0, 0, False, 0, _dv._null(), 0
                )
            )
            drawing = _dv._drawing(self)
            flag(self, drawing, "AutoDimension")
            status = self._attempt(lambda: drawing.AutoDimension(1, code, 1, code, 1))
            self._attempt(lambda: model.ClearSelection2(True))
            after = view_dimensions(self, _dv.view(self, info["name"]), info["name"])
            known = {d["name"] for d in before}
            added = [d for d in after if d["name"] not in known]
            if not added:
                raise RuntimeError(
                    f"SOLIDWORKS added no dimensions to view {info['name']!r} "
                    f"(AutoDimension status {status})."
                )
            return {
                "view": info["name"],
                "scheme": scheme.strip().casefold(),
                "added": added,
                "count": len(added),
                "dimensions_in_view": len(after),
            }

        return self._dimension_op("auto_dimension_view", _auto)

    async def add_hole_callout(
        self, view: str, point_mm: list[float], offset_mm: float = 10.0
    ) -> Any:
        """See ``SolidWorksAdapter.add_hole_callout``."""
        from .simulation import _invalid

        try:
            name = _dv.view_name(view)
            point = _dv.point_mm(point_mm, "point_mm")
            offset = offset_value(offset_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _callout() -> dict[str, Any]:
            from .com_utils import flag

            frame = self._view_frame(name)
            sheet, selected = self._select_points(frame, [point])
            drawing = _dv._drawing(self)
            flag(self, drawing, "AddHoleCallout2")
            x, y = sheet[0][0] + offset, sheet[0][1] + offset
            callout = self._attempt(
                lambda: drawing.AddHoleCallout2(x / 1000, y / 1000, 0)
            )
            self._attempt(lambda: _dv._model(self).ClearSelection2(True))
            if callout is None:
                raise RuntimeError(
                    "SOLIDWORKS made no hole callout: the point must be on a hole's "
                    f"edge (it selected {', '.join(selected) or 'nothing'})."
                )
            made = describe(frame["info"]["name"], read_dimension(self, callout))
            return {**made, "selected": selected}

        return self._dimension_op("add_hole_callout", _callout)

    async def analyze_drawing_dimensions(self) -> Any:
        """See ``SolidWorksAdapter.analyze_drawing_dimensions``."""

        def _analyze() -> dict[str, Any]:
            dimensions: list[dict[str, Any]] = []
            per_view: dict[str, int] = {}
            for name in _dv.names(self):
                found = view_dimensions(self, _dv.view(self, name), name)
                per_view[name] = len(found)
                dimensions.extend(found)
            return {
                "dimensions": dimensions,
                "count": len(dimensions),
                "per_view": per_view,
            }

        return self._dimension_op("analyze_drawing_dimensions", _analyze)
