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
#: How far (sheet mm) a new view's centre sits beyond its parent's outline.
GAP_MM = 40.0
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


def inside(outline: list[float], point: list[float]) -> bool:
    """Whether a sheet point lies within an outline ``[x0, y0, x1, y1]``."""
    return outline[0] <= point[0] <= outline[2] and outline[1] <= point[1] <= outline[3]


def section_line(
    outline: list[float], through: list[float], direction: str, flip: bool
) -> tuple[list[float], list[float]]:
    """The section line's ends (sheet mm): across the outline through ``through``."""
    if direction == "vertical":
        start = [through[0], outline[1] - LINE_OVERRUN_MM]
        end = [through[0], outline[3] + LINE_OVERRUN_MM]
    else:
        start = [outline[0] - LINE_OVERRUN_MM, through[1]]
        end = [outline[2] + LINE_OVERRUN_MM, through[1]]
    return (end, start) if flip else (start, end)


def beside(outline: list[float], side: str) -> list[float]:
    """A sheet position on ``side`` of an outline, clear of it."""
    cx = (outline[0] + outline[2]) / 2
    cy = (outline[1] + outline[3]) / 2
    return {
        "right": [outline[2] + GAP_MM, cy],
        "left": [outline[0] - GAP_MM, cy],
        "above": [cx, outline[3] + GAP_MM],
        "below": [cx, outline[1] - GAP_MM],
    }[side]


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

    def _parent(self, name: str) -> tuple[Any, dict[str, Any]]:
        found = view(self, name)
        described = read(self, found)
        if not described["outline_mm"]:
            raise RuntimeError(f"SOLIDWORKS gave no outline for view {name!r}.")
        return found, described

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
            found, parent = self._parent(parent_name)
            centre = to_sheet(transform(self, found), through)
            if not inside(parent["outline_mm"], centre):
                raise ValueError(outside_message(through, parent["name"], centre))
            start, end = section_line(parent["outline_mm"], centre, way, flip)
            where = position or beside(
                parent["outline_mm"], "right" if way == "vertical" else "below"
            )
            text = label or next_label(before)
            _activate(self, parent["name"])
            manager = _sketch_manager(self)
            line = self._attempt(
                lambda: manager.CreateLine(
                    start[0] / 1000, start[1] / 1000, 0, end[0] / 1000, end[1] / 1000, 0
                )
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
            found, parent = self._parent(parent_name)
            centre = to_sheet(transform(self, found), centre_model)
            if not inside(parent["outline_mm"], centre):
                raise ValueError(outside_message(centre_model, parent["name"], centre))
            parent_scale = parent["scale_decimal"] or 1.0
            s1, s2 = ratio or (2 * parent_scale, 1.0)
            where = position or beside(parent["outline_mm"], "right")
            text = label or next_label(before)
            _activate(self, parent["name"])
            manager = _sketch_manager(self)
            circle = self._attempt(
                lambda: manager.CreateCircleByRadius(
                    centre[0] / 1000,
                    centre[1] / 1000,
                    0,
                    radius_mm * parent_scale / 1000,
                )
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
            _, parent = self._parent(parent_name)
            where = position or beside(parent["outline_mm"], where_to)
            _activate(self, parent["name"])
            model = _model(self)
            ext = model.Extension
            self._attempt(lambda: model.ClearSelection2(True))
            self._attempt(
                lambda: ext.SelectByID2(
                    parent["name"], "DRAWINGVIEW", 0, 0, 0, False, 0, _null(), 0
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

    async def analyze_drawing_views(self) -> Any:
        """See ``SolidWorksAdapter.analyze_drawing_views``."""

        def _analyze() -> dict[str, Any]:
            described = [read(self, view(self, n)) for n in names(self)]
            return {"views": described, "count": len(described)}

        return self._drawing_op("analyze_drawing_views", _analyze)
