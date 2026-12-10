"""Section, detail and projected views, and every view read back (add-drawing-details, phase A).

Measured live on SOLIDWORKS 2025 (``spikes/drawings/probe_drawing_details.py``;
``com-api-pitfalls.md`` #60):

* ``IView.ModelToViewTransform.ArrayData`` is ``[R (9), t (3), scale, ...]``
  and maps a model point to the sheet as ``t + scale * (p . R)`` (metres,
  row vector). ``IMathPoint.MultiplyTransform`` fails under late binding, so
  the arithmetic is done here. A detail view's transform has its own origin.
* A section line is sketched in the active parent in sheet metres, then
  ``CreateSectionViewAt5(x, y, 0, label, 0, None, 0)`` (view type 2).
* A detail circle's radius is the model radius times the parent's scale;
  ``CreateDetailViewAt4(x, y, 0, 0, s1, s2, label, 0, True, False, False, 0)``
  (type 3).
* ``CreateUnfoldedViewAt3(x, y, 0, False)`` needs the parent active and
  selected before each call (type 4); the side is where the point lies.
* ``GetOutline`` carries a margin of about 4.3 mm on each side.

The module has two halves: pure helpers (validation, geometry, messages; no
COM, unit-tested directly) and the COM side (the mixin).
"""

from __future__ import annotations

from typing import Any

#: ``swDrawingViewTypes_e`` -> the name the tools report.
VIEW_TYPES = {
    1: "sheet",
    2: "section",
    3: "detail",
    4: "projected",
    5: "auxiliary",
    6: "standard",
    7: "model",
    8: "relative",
    9: "detached",
    10: "alternate_position",
}
DIRECTIONS = ("vertical", "horizontal")
SIDES = ("left", "right", "above", "below")
#: The clear space (sheet mm) left between a new view and its neighbours.
SPACING_MM = 15.0
#: The margin (sheet mm) SOLIDWORKS adds to each side of a view's outline.
OUTLINE_MARGIN_MM = 4.3
#: How far (sheet mm) a section line runs past the parent's outline.
LINE_OVERRUN_MM = 5.0
#: Letters drafting practice leaves out of view labels.
_SKIPPED_LETTERS = set("IOQSXZ")

# ---- pure helpers ------------------------------------------------------------------


def view_name(value: Any, label: str = "view") -> str:
    """A view name, stripped.

    Raises:
        ValueError: When it is not a non-empty string.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{label} must be a drawing view's name, e.g. 'Drawing View1' "
            "(analyze_drawing_views lists them)."
        )
    return value.strip()


def point_mm(value: Any, label: str) -> list[float]:
    """A model point ``[x, y, z]`` in mm.

    Raises:
        ValueError: Unless it is three numbers.
    """
    if (
        isinstance(value, (list, tuple))
        and len(value) == 3
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
    ):
        return [float(v) for v in value]
    raise ValueError(
        f"{label} must be a model point [x, y, z] in mm (list_faces and "
        "list_edges report points in this frame)."
    )


def sheet_point(value: Any) -> list[float] | None:
    """An optional sheet position ``[x, y]`` in mm.

    Raises:
        ValueError: Unless it is None or two numbers.
    """
    if value is None:
        return None
    if (
        isinstance(value, (list, tuple))
        and len(value) == 2
        and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value)
    ):
        return [float(v) for v in value]
    raise ValueError("position_mm must be a sheet position [x, y] in mm.")


def choice(value: Any, options: tuple[str, ...], label: str) -> str:
    """One of ``options``, ignoring case.

    Raises:
        ValueError: Naming the options.
    """
    word = str(value or "").strip().casefold()
    if word in options:
        return word
    raise ValueError(f"{label} must be one of: {', '.join(options)}.")


def parse_scale(value: Any) -> tuple[float, float]:
    """``(s1, s2)`` for a scale given as ``"2:1"`` or a number (2 is 2:1, 0.5 is 1:2).

    Raises:
        ValueError: For anything else, or a scale that is not positive.
    """
    try:
        if isinstance(value, str) and ":" in value:
            left, right = value.split(":", 1)
            s1, s2 = float(left), float(right)
        elif isinstance(value, bool):
            raise ValueError
        else:
            number = float(value)
            s1, s2 = (number, 1.0) if number >= 1 else (1.0, 1.0 / number)
    except (TypeError, ValueError, ZeroDivisionError):
        raise ValueError(
            'scale must be a ratio such as "2:1" or a number such as 2.'
        ) from None
    if s1 <= 0 or s2 <= 0:
        raise ValueError("scale must be positive.")
    return s1, s2


def scale_text(s1: float, s2: float) -> str:
    """``"2:1"`` for (2, 1)."""
    return f"{s1:g}:{s2:g}"


def to_sheet(transform: list[float], point: list[float]) -> list[float]:
    """A model point (mm) on the sheet (mm), through ``ModelToViewTransform``."""
    r, t, k = transform[0:9], transform[9:12], transform[12]
    x, y, z = (c / 1000.0 for c in point)
    sx = t[0] + k * (x * r[0] + y * r[3] + z * r[6])
    sy = t[1] + k * (x * r[1] + y * r[4] + z * r[7])
    return [round(sx * 1000.0, 3), round(sy * 1000.0, 3)]


def to_view_sketch(
    origin: list[float], scale: float, point: list[float]
) -> tuple[float, float]:
    """A sheet point (mm) in an active view's sketch (metres).

    A view's sketch has its origin at the view's ``Position`` and is drawn
    at the view's scale: a sketch point ``p`` shows on the sheet at
    ``Position + scale * p`` (measured live on SW 2025 at 1:1, 1:2 and 2:3).
    Sheet coordinates sent as they were put a section line at
    ``Position + scale * sheet``, off the part at every scale.

    Args:
        origin: The view's ``Position``, sheet mm.
        scale: The view's scale as a decimal.
        point: The sheet point, mm.

    Returns:
        tuple[float, float]: The sketch point, metres.
    """
    return (
        (point[0] - origin[0]) / scale / 1000.0,
        (point[1] - origin[1]) / scale / 1000.0,
    )


def inside(box: list[float], point: list[float], tolerance: float = 0.0) -> bool:
    """Whether a sheet point lies within a box ``[x0, y0, x1, y1]``."""
    return (
        box[0] - tolerance <= point[0] <= box[2] + tolerance
        and box[1] - tolerance <= point[1] <= box[3] + tolerance
    )


def box_on_sheet(transform: list[float], box: list[float]) -> list[float]:
    """A model box ``[x0, y0, z0, x1, y1, z1]`` (mm) as a sheet box (mm)."""
    corners = [
        [x, y, z]
        for x in (box[0], box[3])
        for y in (box[1], box[4])
        for z in (box[2], box[5])
    ]
    points = [to_sheet(transform, c) for c in corners]
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    return [min(xs), min(ys), max(xs), max(ys)]


def shrink(outline: list[float], by: float = OUTLINE_MARGIN_MM) -> list[float]:
    """An outline less its margin: the view's drawn geometry."""
    return [outline[0] + by, outline[1] + by, outline[2] - by, outline[3] - by]


def section_line(
    box: list[float], through: list[float], direction: str, flip: bool
) -> tuple[list[float], list[float]]:
    """The section line's ends (sheet mm): across the box through ``through``."""
    if direction == "vertical":
        start = [through[0], box[1] - LINE_OVERRUN_MM]
        end = [through[0], box[3] + LINE_OVERRUN_MM]
    else:
        start = [box[0] - LINE_OVERRUN_MM, through[1]]
        end = [box[2] + LINE_OVERRUN_MM, through[1]]
    return (end, start) if flip else (start, end)


def beside(box: list[float], side: str, half: float) -> list[float]:
    """The centre of a view ``2 * half`` across on ``side`` of a box, clear of it."""
    cx = (box[0] + box[2]) / 2
    cy = (box[1] + box[3]) / 2
    step = SPACING_MM + half
    return {
        "right": [box[2] + step, cy],
        "left": [box[0] - step, cy],
        "above": [cx, box[3] + step],
        "below": [cx, box[1] - step],
    }[side]


def _overlap(a: list[float], b: list[float]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def place(
    box: list[float], side: str, half: float, others: list[list[float]]
) -> list[float]:
    """A centre on ``side`` of ``box`` whose view clears every outline in ``others``.

    The view is taken as a square ``2 * half`` across; while it (with the
    spacing around it) overlaps a view already on the sheet it steps past that
    view, staying in line with the box.
    """
    point = beside(box, side, half)
    step = SPACING_MM + half
    for _ in range(len(others) + 1):
        reach = half + SPACING_MM  # the view and the clear space around it
        mine = [point[0] - reach, point[1] - reach, point[0] + reach, point[1] + reach]
        hit = next((o for o in others if _overlap(mine, o)), None)
        if hit is None:
            break
        point = {
            "right": [hit[2] + step, point[1]],
            "left": [hit[0] - step, point[1]],
            "above": [point[0], hit[3] + step],
            "below": [point[0], hit[1] - step],
        }[side]
    return [round(point[0], 3), round(point[1], 3)]


def along_normal(
    box: list[float], a: list[float], b: list[float], half: float
) -> list[float]:
    """A centre on the normal to the edge ``a``-``b`` (sheet mm), away from ``box``.

    An aligned auxiliary view sits on that normal; this puts it clear of the
    parent's box by the spacing and ``half`` its own size.

    Raises:
        ValueError: For an edge of no length on the sheet (seen end on).
    """
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = (dx * dx + dy * dy) ** 0.5
    if length < 1e-6:
        raise ValueError(
            "The edge is seen end on in this view: pick an edge that shows as a line."
        )
    nx, ny = -dy / length, dx / length
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
    if (mx - cx) * nx + (my - cy) * ny < 0:
        nx, ny = -nx, -ny
    reach = max(box[2] - box[0], box[3] - box[1]) / 2 + SPACING_MM + half
    return [round(cx + nx * reach, 3), round(cy + ny * reach, 3)]


def used_labels(names: list[str]) -> set[str]:
    """The labels section and detail views already use (from their names)."""
    labels = set()
    for name in names:
        for prefix in ("Section View ", "Detail View "):
            if name.startswith(prefix) and len(name) > len(prefix):
                labels.add(name[len(prefix)].upper())
    return labels


def next_label(names: list[str]) -> str:
    """The first free label letter (I, O, Q, S, X and Z left out)."""
    taken = used_labels(names)
    letters = (chr(c) for c in range(ord("A"), ord("Z") + 1))
    return next(
        (c for c in letters if c not in taken and c not in _SKIPPED_LETTERS), "AA"
    )


def unknown_view(name: str, names: list[str]) -> str:
    """The message for a view the sheet does not have."""
    return (
        f"No view named {name!r} on the sheet; it has: {', '.join(names) or 'none'}. "
        "Use analyze_drawing_views."
    )


def outside_message(point: list[float], view: str, sheet: list[float]) -> str:
    """The message for a model point that falls outside its view."""
    return (
        f"The point {point} mm maps to ({sheet[0]:g}, {sheet[1]:g}) mm on the sheet, "
        f"outside view {view!r}: give a point on the model shown in that view."
    )


def describe(raw: dict[str, Any]) -> dict[str, Any]:
    """A view as the tools report it, from what SOLIDWORKS read back."""
    outline = raw.get("outline_mm")
    ratio = raw.get("scale_ratio") or [None, None]
    return {
        "name": raw.get("name"),
        "type": VIEW_TYPES.get(raw.get("type"), f"type {raw.get('type')}"),
        "orientation": raw.get("orientation") or None,
        "scale": scale_text(*ratio) if None not in ratio else None,
        "scale_decimal": raw.get("scale_decimal"),
        "parent": raw.get("parent"),
        "model": raw.get("model"),
        "position_mm": None
        if not outline
        else [
            round((outline[0] + outline[2]) / 2, 3),
            round((outline[1] + outline[3]) / 2, 3),
        ],
        "outline_mm": outline,
    }


# ---- COM side ---------------------------------------------------------------------


def _mm(values: Any) -> list[float] | None:
    return None if values is None else [round(float(v) * 1000.0, 3) for v in values]


def _null() -> Any:
    import pythoncom
    import win32com.client as win32

    return win32.VARIANT(pythoncom.VT_DISPATCH, None)


def _drawing(adapter: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    drawing = _sw_type_info.flagged(adapter.currentModel, "IDrawingDoc")
    flag(
        adapter,
        drawing,
        "ActivateView",
        "CreateSectionViewAt5",
        "CreateDetailViewAt4",
        "CreateUnfoldedViewAt3",
    )
    return drawing


def _model(adapter: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    flag(adapter, model, "ClearSelection2", "EditDelete")
    return model


def names(adapter: Any) -> list[str]:
    """The sheet's view names, in sheet order."""
    from .io import _view_names

    return list(_view_names(adapter, _drawing(adapter)))


def view(adapter: Any, name: str) -> Any:
    """The view ``name`` (case ignored).

    Raises:
        LookupError: Listing the sheet's views.
    """
    from .com_utils import flag
    from .io import _resolve_drawing_view

    found = _resolve_drawing_view(adapter, _drawing(adapter), name)
    if found is None:
        raise LookupError(unknown_view(name, names(adapter)))
    flag(
        adapter,
        found,
        "GetOutline",
        "GetName2",
        "GetOrientationName",
        "GetReferencedModelName",
        "GetBaseView",
    )
    return found


#: ``view`` under a name a method's ``view`` argument does not hide.
find_view = view


def read(adapter: Any, found: Any) -> dict[str, Any]:
    """A view described as the tools report it."""
    attempt = adapter._attempt
    parent = attempt(lambda: found.GetBaseView(), default=None)
    ratio = attempt(lambda: [float(v) for v in found.ScaleRatio], default=None)
    return describe(
        {
            "name": attempt(lambda: str(found.GetName2())),
            "type": attempt(lambda: int(found.Type)),
            "orientation": attempt(lambda: found.GetOrientationName()),
            "scale_ratio": ratio,
            "scale_decimal": attempt(lambda: float(found.ScaleDecimal)),
            "parent": None if parent is None else attempt(lambda: str(parent.Name)),
            "model": attempt(lambda: found.GetReferencedModelName()),
            "outline_mm": _mm(attempt(lambda: found.GetOutline(), default=None)),
        }
    )


def transform(adapter: Any, found: Any) -> list[float]:
    """The view's ``ModelToViewTransform`` as numbers.

    Raises:
        RuntimeError: When SOLIDWORKS gives none.
    """
    data = adapter._attempt(
        lambda: [float(v) for v in found.ModelToViewTransform.ArrayData], default=None
    )
    if not data or len(data) < 13:
        raise RuntimeError("SOLIDWORKS gave no model transform for the view.")
    return data


def model_box(adapter: Any, found: Any) -> list[float] | None:
    """The view's model bounding box ``[x0, y0, z0, x1, y1, z1]`` in mm, or None."""
    from .com_utils import flag

    ref = adapter._attempt(lambda: found.ReferencedDocument, default=None)
    if ref is None:
        return None
    flag(adapter, ref, "GetPartBox", "GetBox")
    raw = adapter._attempt(lambda: ref.GetPartBox(True), default=None) or (
        adapter._attempt(lambda: ref.GetBox(0), default=None)
    )
    values = list(raw or [])
    if len(values) < 6:
        return None
    return [round(float(v) * 1000.0, 3) for v in values[:6]]


def detail_refused(view: str, parent: str | None) -> str:
    """The message for an auxiliary view asked of a detail view."""
    return (
        f"An auxiliary view can't be taken from a detail view ({view!r}): "
        f"SOLIDWORKS lists no edges in it. Use its parent view ({parent!r})."
    )


def edge_ends(adapter: Any, edge: Any) -> list[list[float]] | None:
    """A straight edge's two end points in model mm, or None (a closed edge)."""
    from .com_utils import flag

    flag(adapter, edge, "GetStartVertex", "GetEndVertex")
    ends = []
    for getter in ("GetStartVertex", "GetEndVertex"):
        vertex = adapter._attempt(lambda g=getter: getattr(edge, g)(), default=None)
        if vertex is None:
            return None
        flag(adapter, vertex, "GetPoint")
        point = adapter._attempt(lambda v=vertex: list(v.GetPoint()), default=None)
        if not point or len(point) < 3:
            return None
        ends.append([round(float(c) * 1000.0, 4) for c in point[:3]])
    return ends


def _new_view(adapter: Any, before: list[str], what: str) -> dict[str, Any]:
    added = [n for n in names(adapter) if n not in before]
    if not added:
        raise RuntimeError(
            f"SOLIDWORKS did not add the {what}; the sheet has: "
            f"{', '.join(before) or 'none'}."
        )
    return {**read(adapter, view(adapter, added[-1])), "views": names(adapter)}


def _activate(adapter: Any, name: str) -> None:
    drawing = _drawing(adapter)
    if not adapter._attempt(lambda: drawing.ActivateView(name), default=False):
        raise RuntimeError(f"SOLIDWORKS did not activate view {name!r}.")


def _sketch_manager(adapter: Any) -> Any:
    from .com_utils import flag

    manager = adapter.currentModel.SketchManager
    flag(adapter, manager, "CreateLine", "CreateCircleByRadius")
    return manager


def _discard(adapter: Any, segment: Any) -> None:
    """Delete a sketch segment left behind in the parent view."""
    model = _model(adapter)
    adapter._attempt(lambda: model.ClearSelection2(True))
    if adapter._attempt(lambda: segment.Select4(False, _null()), default=False):
        adapter._attempt(lambda: model.EditDelete())


class SolidWorksDrawingViewsMixin:
    """Section, detail and projected views; every view read back."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _drawing_op(self, operation: str, fn: Any) -> Any:
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import run_clean
        from .io import _doc_type

        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(self) not in (None, 3):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} requires an active drawing document; open or "
                "create a drawing first (create_drawing).",
            )
        return run_clean(self, operation, fn)

    def _parent(self, name: str) -> dict[str, Any]:
        """The parent view: its description, transform, model box on the sheet,
        the half-size of a view of its model, and the other views' outlines."""
        found = view(self, name)
        info = read(self, found)
        if not info["outline_mm"]:
            raise RuntimeError(f"SOLIDWORKS gave no outline for view {name!r}.")
        xform = transform(self, found)
        box = model_box(self, found)
        scale = info["scale_decimal"] or 1.0
        if box and info["type"] != "detail":
            sheet_box = box_on_sheet(xform, box)
            half = max(box[3] - box[0], box[4] - box[1], box[5] - box[2]) * scale / 2
        else:  # a detail view's transform has its own origin
            sheet_box = shrink(info["outline_mm"])
            half = max(sheet_box[2] - sheet_box[0], sheet_box[3] - sheet_box[1]) / 2
        others = []
        for other in names(self):
            if other.casefold() != str(info["name"]).casefold():
                outline = read(self, view(self, other))["outline_mm"]
                if outline:
                    others.append(outline)
        position = self._attempt(
            lambda: [float(v) * 1000.0 for v in found.Position], default=None
        )
        if not position or len(position) < 2:
            raise RuntimeError(f"SOLIDWORKS gave no position for view {name!r}.")
        return {
            "info": info,
            "xform": xform,
            "origin": position[:2],
            "scale": scale,
            "box": sheet_box,
            "half": half,
            "others": others,
        }

    async def create_section_view(
        self,
        view: str,
        through_mm: list[float],
        direction: str = "vertical",
        label: str | None = None,
        flip: bool = False,
        position_mm: list[float] | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.create_section_view``."""
        from .simulation import _invalid

        try:
            parent_name = view_name(view)
            through = point_mm(through_mm, "through_mm")
            way = choice(direction, DIRECTIONS, "direction")
            position = sheet_point(position_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _section() -> dict[str, Any]:
            before = names(self)
            parent = self._parent(parent_name)
            info = parent["info"]
            centre = to_sheet(parent["xform"], through)
            if not inside(parent["box"], centre, 0.5):
                raise ValueError(outside_message(through, info["name"], centre))
            start, end = section_line(parent["box"], centre, way, flip)
            where = position or place(
                parent["box"],
                "right" if way == "vertical" else "below",
                parent["half"],
                parent["others"],
            )
            text = label or next_label(before)
            a = to_view_sketch(parent["origin"], parent["scale"], start)
            b = to_view_sketch(parent["origin"], parent["scale"], end)
            _activate(self, info["name"])
            manager = _sketch_manager(self)
            line = self._attempt(
                lambda: manager.CreateLine(a[0], a[1], 0, b[0], b[1], 0)
            )
            if line is None:
                raise RuntimeError("SOLIDWORKS did not sketch the section line.")
            drawing = _drawing(self)
            self._attempt(
                lambda: drawing.CreateSectionViewAt5(
                    where[0] / 1000, where[1] / 1000, 0, text, 0, None, 0
                )
            )
            if len(names(self)) == len(before):
                _discard(self, line)
            return _new_view(self, before, "section view")

        return self._drawing_op("create_section_view", _section)

    async def create_detail_view(
        self,
        view: str,
        center_mm: list[float],
        radius_mm: float,
        scale: Any = None,
        label: str | None = None,
        position_mm: list[float] | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.create_detail_view``."""
        from .simulation import _invalid

        try:
            parent_name = view_name(view)
            centre_model = point_mm(center_mm, "center_mm")
            if (
                isinstance(radius_mm, bool)
                or not isinstance(radius_mm, (int, float))
                or radius_mm <= 0
            ):
                raise ValueError("radius_mm must be a positive model length in mm.")
            ratio = None if scale is None else parse_scale(scale)
            position = sheet_point(position_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _detail() -> dict[str, Any]:
            before = names(self)
            parent = self._parent(parent_name)
            info = parent["info"]
            centre = to_sheet(parent["xform"], centre_model)
            if not inside(parent["box"], centre, 0.5):
                raise ValueError(outside_message(centre_model, info["name"], centre))
            parent_scale = info["scale_decimal"] or 1.0
            s1, s2 = ratio or (2 * parent_scale, 1.0)
            where = position or place(
                parent["box"], "right", radius_mm * s1 / s2 + 5.0, parent["others"]
            )
            text = label or next_label(before)
            # In the view's sketch a length is a model length (see
            # to_view_sketch), so the radius goes in unscaled.
            c = to_view_sketch(parent["origin"], parent["scale"], centre)
            _activate(self, info["name"])
            manager = _sketch_manager(self)
            circle = self._attempt(
                lambda: manager.CreateCircleByRadius(c[0], c[1], 0, radius_mm / 1000)
            )
            if circle is None:
                raise RuntimeError("SOLIDWORKS did not sketch the detail circle.")
            drawing = _drawing(self)
            self._attempt(
                lambda: drawing.CreateDetailViewAt4(
                    where[0] / 1000,
                    where[1] / 1000,
                    0,
                    0,
                    s1,
                    s2,
                    text,
                    0,
                    True,
                    False,
                    False,
                    0,
                )
            )
            if len(names(self)) == len(before):
                _discard(self, circle)
            return _new_view(self, before, "detail view")

        return self._drawing_op("create_detail_view", _detail)

    async def create_projected_view(
        self, view: str, side: str, position_mm: list[float] | None = None
    ) -> Any:
        """See ``SolidWorksAdapter.create_projected_view``."""
        from .simulation import _invalid

        try:
            parent_name = view_name(view)
            where_to = choice(side, SIDES, "side")
            position = sheet_point(position_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _projected() -> dict[str, Any]:
            before = names(self)
            parent = self._parent(parent_name)
            info = parent["info"]
            where = position or place(
                parent["box"], where_to, parent["half"], parent["others"]
            )
            _activate(self, info["name"])
            model = _model(self)
            ext = model.Extension
            self._attempt(lambda: model.ClearSelection2(True))
            self._attempt(
                lambda: ext.SelectByID2(
                    info["name"], "DRAWINGVIEW", 0, 0, 0, False, 0, _null(), 0
                )
            )
            drawing = _drawing(self)
            self._attempt(
                lambda: drawing.CreateUnfoldedViewAt3(
                    where[0] / 1000, where[1] / 1000, 0, False
                )
            )
            self._attempt(lambda: model.ClearSelection2(True))
            return _new_view(self, before, "projected view")

        return self._drawing_op("create_projected_view", _projected)

    async def create_auxiliary_view(
        self,
        view: str,
        edge_point_mm: list[float],
        label: str | None = None,
        flip: bool = False,
        position_mm: list[float] | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.create_auxiliary_view``."""
        from .simulation import _invalid

        try:
            parent_name = view_name(view)
            point = point_mm(edge_point_mm, "edge_point_mm")
            position = sheet_point(position_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _auxiliary() -> dict[str, Any]:
            from . import drawing_dimensions as dd

            before = names(self)
            parent = self._parent(parent_name)
            info = parent["info"]
            if info["type"] == "detail":
                raise ValueError(detail_refused(info["name"], info["parent"]))
            found = find_view(self, info["name"])
            edge, distance = dd.nearest_edge(self, found, point)
            if edge is None or distance is None or distance > dd.EDGE_TOLERANCE_MM:
                raise LookupError(dd.nothing_selected(point, info["name"], distance))
            ends = edge_ends(self, edge)
            if ends is None:
                raise ValueError(
                    f"The edge at {point} mm is not straight: an auxiliary view needs "
                    "a straight edge."
                )
            a, b = (to_sheet(parent["xform"], e) for e in ends)
            where = position or along_normal(parent["box"], a, b, parent["half"])
            text = label or next_label(before)
            _activate(self, info["name"])
            model = _model(self)
            self._attempt(lambda: model.ClearSelection2(True))
            if not self._attempt(
                lambda: found.SelectEntity(edge, False), default=False
            ):
                raise RuntimeError(
                    "SOLIDWORKS did not select the edge for the auxiliary view."
                )
            drawing = _drawing(self)
            from .com_utils import flag

            flag(self, drawing, "CreateAuxiliaryViewAt2")
            self._attempt(
                lambda: drawing.CreateAuxiliaryViewAt2(
                    where[0] / 1000, where[1] / 1000, 0, False, text, True, bool(flip)
                )
            )
            self._attempt(lambda: model.ClearSelection2(True))
            return _new_view(self, before, "auxiliary view")

        return self._drawing_op("create_auxiliary_view", _auxiliary)

    async def analyze_drawing_views(self) -> Any:
        """See ``SolidWorksAdapter.analyze_drawing_views``."""

        def _analyze() -> dict[str, Any]:
            described = [read(self, view(self, n)) for n in names(self)]
            return {"views": described, "count": len(described)}

        return self._drawing_op("analyze_drawing_views", _analyze)
