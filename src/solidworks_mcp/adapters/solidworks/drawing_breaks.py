"""Break views, cropped views and centerlines (add-drawing-breaks-crops).

Measured live on SOLIDWORKS 2025 (``spikes/drawings/probe_break_crop.py``,
``probe_centerlines.py``; ``com-api-pitfalls.md`` #92), a 200 x 20 x 10 mm
bar and an r 10 mm shaft, views at 1:1:

* ``IView.InsertBreak3(orientation, pos1, pos2, style, intensity, False)``:
  orientation 2 vertical lines (1 horizontal), style 1-5
  (``swBreakLineStyle_e``; 0 is refused). The positions are sheet metres
  from the view's centre (``IView.Position``): absolute sheet coordinates gave
  None; at 1:1 model x 50 and 150 mm were -0.05 and 0.05, and at 1:2 the
  same -0.05 and 0.05 broke out the whole bar (``probe_breaks_module.py``).
  With the view selected,
  ``IDrawingDoc.BreakView`` broke it: ``IsBroken`` True and the outline
  208.6 -> 118.6 mm wide (100 mm out, a 10 mm gap).
* A circle sketched in the active view (the view's own sketch coordinates,
  ``to_view_sketch``, and a model-length radius), selected, then
  ``IView.Crop2(False, False, 0)`` returned 1 and ``IsCropped`` True. The
  view's ``GetOutline`` does not change after a crop.
* The view selected, ``IDrawingDoc.InsertCenterLine2`` added the shaft's
  axis: ``IView.GetCenterLineCount`` 0 -> 1. ``ICenterLine`` has no
  coordinates.
"""

from __future__ import annotations

import math
from typing import Any

#: ``swBreakLineOrientation_e``: lines across x (vertical), across y.
ORIENTATIONS = {"vertical": 2, "horizontal": 1}
#: ``swBreakLineStyle_e``.
BREAK_STYLES = {
    "straight": 1,
    "zigzag": 2,
    "curve": 3,
    "small_zigzag": 4,
    "jagged": 5,
}

# ---- pure helpers ------------------------------------------------------------------


def break_request(
    view: Any, from_mm: Any, to_mm: Any, direction: Any, style: Any
) -> dict[str, Any]:
    """The checked break.

    Raises:
        ValueError: For a bad view, points, direction or style.
    """
    from .drawing_views import choice, point_mm, view_name

    name = view_name(view)
    start = point_mm(from_mm, "from_mm")
    end = point_mm(to_mm, "to_mm")
    way = choice(direction, tuple(ORIENTATIONS), "direction")
    kind = choice(style, tuple(BREAK_STYLES), "style")
    return {"view": name, "from": start, "to": end, "direction": way, "style": kind}


def break_positions(
    sheet_a: list[float],
    sheet_b: list[float],
    centre_mm: list[float],
    direction: str,
) -> tuple[float, float]:
    """The two break positions: sheet metres from the view's centre.

    Raises:
        ValueError: When the points do not span a length along the break.
    """
    axis = 0 if direction == "vertical" else 1
    low, high = sorted((sheet_a[axis], sheet_b[axis]))
    if high - low < 0.01:
        raise ValueError(
            "from_mm and to_mm land on the same "
            f"{'x' if axis == 0 else 'y'} in the view: the break removes the "
            "length between them across the view, so they must be apart along "
            f"the view's {'width' if axis == 0 else 'height'}."
        )
    centre = centre_mm[axis]
    return (low - centre) / 1000.0, (high - centre) / 1000.0


def crop_request(view: Any, center_mm: Any, radius_mm: Any) -> dict[str, Any]:
    """The checked crop.

    Raises:
        ValueError: For a bad view, centre or radius.
    """
    from .drawing_views import point_mm, view_name

    name = view_name(view)
    centre = point_mm(center_mm, "center_mm")
    if (
        isinstance(radius_mm, bool)
        or not isinstance(radius_mm, (int, float))
        or not math.isfinite(radius_mm)
        or radius_mm <= 0
    ):
        raise ValueError("radius_mm must be a positive model length in mm.")
    return {"view": name, "center": centre, "radius_mm": float(radius_mm)}


def _width(outline: list[float] | None, axis: int) -> float | None:
    if not outline:
        return None
    return round(outline[axis + 2] - outline[axis], 3)


# ---- COM side ---------------------------------------------------------------------


def _select_view(adapter: Any, name: str) -> None:
    from .com_utils import flag
    from .drawing_views import _model, _null

    model = _model(adapter)
    ext = model.Extension
    flag(adapter, ext, "SelectByID2")
    adapter._attempt(lambda: model.ClearSelection2(True))
    if not adapter._attempt(
        lambda: ext.SelectByID2(name, "DRAWINGVIEW", 0, 0, 0, False, 0, _null(), 0),
        default=False,
    ):
        raise RuntimeError(f"SOLIDWORKS did not select view {name!r}.")


def _position_mm(adapter: Any, found: Any) -> list[float]:
    """The view's centre on the sheet (mm).

    Raises:
        RuntimeError: When SOLIDWORKS gives no position.
    """
    raw = adapter._attempt(lambda: list(found.Position), default=None)
    if not raw or len(raw) < 2:
        raise RuntimeError("SOLIDWORKS gave no position for the view.")
    return [float(raw[0]) * 1000.0, float(raw[1]) * 1000.0]


class SolidWorksDrawingBreaksMixin:
    """Break views, cropped views and centerlines; each read back."""

    currentModel: Any
    _attempt: Any
    _drawing_op: Any

    async def create_break_view(
        self,
        view: str,
        from_mm: list[float],
        to_mm: list[float],
        direction: str = "vertical",
        style: str = "zigzag",
    ) -> Any:
        """See ``SolidWorksAdapter.create_break_view``."""
        from .com_utils import flag
        from .drawing_views import _drawing, _model, read, to_sheet, transform
        from .drawing_views import view as find_view
        from .simulation import _invalid

        try:
            request = break_request(view, from_mm, to_mm, direction, style)
        except ValueError as exc:
            return _invalid(str(exc))

        def _break() -> dict[str, Any]:
            found = find_view(self, request["view"])
            info = read(self, found)
            if not info["outline_mm"]:
                raise RuntimeError(f"SOLIDWORKS gave no outline for {info['name']!r}.")
            xform = transform(self, found)
            scale = info["scale_decimal"] or 1.0
            low, high = break_positions(
                to_sheet(xform, request["from"]),
                to_sheet(xform, request["to"]),
                _position_mm(self, found),
                request["direction"],
            )
            flag(self, found, "InsertBreak3", "IsBroken")
            _select_view(self, info["name"])
            line = self._attempt(
                lambda: found.InsertBreak3(
                    ORIENTATIONS[request["direction"]],
                    low,
                    high,
                    BREAK_STYLES[request["style"]],
                    2,
                    False,
                )
            )
            if line is None:
                raise RuntimeError(
                    f"SOLIDWORKS did not put break lines in view {info['name']!r} "
                    f"between {request['from']} and {request['to']} mm."
                )
            drawing = _drawing(self)
            flag(self, drawing, "BreakView")
            _select_view(self, info["name"])
            self._attempt(lambda: drawing.BreakView())
            self._attempt(lambda: _model(self).ClearSelection2(True))
            after = read(self, found)
            axis = 0 if request["direction"] == "vertical" else 1
            before_w = _width(info["outline_mm"], axis)
            after_w = _width(after["outline_mm"], axis)
            if not self._attempt(lambda: bool(found.IsBroken()), default=False):
                raise RuntimeError(
                    f"SOLIDWORKS put the break lines in {info['name']!r} but did "
                    "not break the view."
                )
            shortened = None
            if before_w is not None and after_w is not None:
                shortened = round(before_w - after_w, 3)
            return {
                "view": info["name"],
                "broken": True,
                "direction": request["direction"],
                "style": request["style"],
                "removed_mm": round((high - low) * 1000.0 / scale, 3),
                "shortened_mm": shortened,
                "outline_mm": after["outline_mm"],
            }

        return self._drawing_op("create_break_view", _break)

    async def crop_view(
        self, view: str, center_mm: list[float], radius_mm: float
    ) -> Any:
        """See ``SolidWorksAdapter.crop_view``."""
        from .com_utils import flag
        from .drawing_views import (
            _activate,
            _discard,
            _model,
            _null,
            _sketch_manager,
            read,
            to_sheet,
            to_view_sketch,
            transform,
        )
        from .drawing_views import view as find_view
        from .io import _sw_type_info
        from .simulation import _invalid

        try:
            request = crop_request(view, center_mm, radius_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _crop() -> dict[str, Any]:
            found = find_view(self, request["view"])
            info = read(self, found)
            flag(self, found, "Crop2", "IsCropped")
            if self._attempt(lambda: bool(found.IsCropped()), default=False):
                raise ValueError(f"View {info['name']!r} is already cropped.")
            scale = info["scale_decimal"] or 1.0
            centre = to_sheet(transform(self, found), request["center"])
            # As for a detail circle: the view's sketch, a model-length radius.
            x, y = to_view_sketch(_position_mm(self, found), scale, centre)
            radius = request["radius_mm"]
            _activate(self, info["name"])
            circle = self._attempt(
                lambda: _sketch_manager(self).CreateCircleByRadius(
                    x, y, 0, radius / 1000.0
                )
            )
            if circle is None:
                raise RuntimeError("SOLIDWORKS did not sketch the crop circle.")
            segment = _sw_type_info.flagged(circle, "ISketchSegment")
            flag(self, segment, "Select4")
            model = _model(self)
            self._attempt(lambda: model.ClearSelection2(True))
            self._attempt(lambda: segment.Select4(False, _null()))
            code = self._attempt(lambda: found.Crop2(False, False, 0))
            self._attempt(lambda: model.ClearSelection2(True))
            if not self._attempt(lambda: bool(found.IsCropped()), default=False):
                _discard(self, segment)
                raise RuntimeError(
                    f"SOLIDWORKS did not crop view {info['name']!r} (code {code})."
                )
            return {
                "view": info["name"],
                "cropped": True,
                "center_sheet_mm": [round(v, 3) for v in centre],
                "radius_sheet_mm": round(radius * scale, 3),
            }

        return self._drawing_op("crop_view", _crop)

    async def add_centerlines(self, view: str) -> Any:
        """See ``SolidWorksAdapter.add_centerlines``."""
        from .com_utils import flag
        from .drawing_views import _drawing, _model, read, view_name
        from .drawing_views import view as find_view
        from .simulation import _invalid

        try:
            name = view_name(view)
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            found = find_view(self, name)
            info = read(self, found)
            flag(self, found, "GetCenterLineCount")
            before = int(self._attempt(lambda: found.GetCenterLineCount(), 0) or 0)
            drawing = _drawing(self)
            flag(self, drawing, "InsertCenterLine2")
            _select_view(self, info["name"])
            self._attempt(lambda: drawing.InsertCenterLine2())
            self._attempt(lambda: _model(self).ClearSelection2(True))
            after = int(self._attempt(lambda: found.GetCenterLineCount(), 0) or 0)
            if after <= before:
                raise ValueError(
                    f"SOLIDWORKS added no centerline to view {info['name']!r}: it "
                    "has no cylindrical faces seen side-on (holes or shafts "
                    "seen end-on take center marks: auto_center_marks)."
                )
            return {"view": info["name"], "added": after - before, "centerlines": after}

        return self._drawing_op("add_centerlines", _add)
