"""Move, align and scale drawing views (add-view-layout).

Measured live on SOLIDWORKS 2025 (``spikes/drawings/probe_view_layout.py``;
``com-api-pitfalls.md`` #74):

* ``IView.Position`` (sheet metres) moves a view, but only when written as a
  typed ``VT_ARRAY | VT_R8``; a plain tuple through late binding lands
  shifted. ``ScaleRatio`` is the same.
* Views projected from a parent stay aligned to it (``GetAlignment()`` 2 on
  the child, 1 on the parent): moving the parent carries them, and moving a
  child only moves it along its free axis. ``RemoveAlignment()`` frees it.
* ``AlignWithView(1, base)`` lines a view up horizontally with ``base`` (same
  y), ``AlignWithView(3, base)`` vertically (same x); ``AlignHorizontalTo``
  did nothing.
* ``UseSheetScale = False`` then ``ScaleRatio = (2, 1)`` gives a 2:1 view;
  ``UseSheetScale = True`` returns it to the sheet scale.
"""

from __future__ import annotations

from typing import Any

from . import drawing_views as _dv

#: ``AlignWithView`` type by direction.
ALIGN = {"horizontal": 1, "vertical": 3}
DIRECTIONS = ("horizontal", "vertical", "none")
#: ``GetAlignment`` value by name.
ALIGNMENT = {0: "free", 1: "parent", 2: "aligned"}
#: How far apart (sheet mm) two centres may be and still count as lined up.
TOLERANCE_MM = 0.05

# ---- pure helpers ------------------------------------------------------------------


def scale_request(value: Any) -> tuple[float, float] | None:
    """``None`` for the sheet's scale, else ``(s1, s2)``.

    Raises:
        ValueError: For a bad scale.
    """
    if isinstance(value, str) and value.strip().casefold() == "sheet":
        return None
    return _dv.parse_scale(value)


def centre(info: dict[str, Any]) -> list[float]:
    """A described view's centre (sheet mm).

    Raises:
        RuntimeError: When SOLIDWORKS gave no outline.
    """
    if not info.get("position_mm"):
        raise RuntimeError(f"SOLIDWORKS gave no outline for view {info.get('name')!r}.")
    return list(info["position_mm"])


def lined_up(direction: str, a: list[float], b: list[float]) -> bool:
    """Whether centres ``a`` and ``b`` are lined up in ``direction``."""
    axis = 1 if direction == "horizontal" else 0
    return abs(a[axis] - b[axis]) <= TOLERANCE_MM


def missed(target: list[float], got: list[float]) -> list[str]:
    """The axes (``x``, ``y``) on which ``got`` is not at ``target``."""
    return [
        axis
        for axis, want, have in zip(("x", "y"), target, got, strict=True)
        if abs(want - have) > TOLERANCE_MM
    ]


# ---- COM side ---------------------------------------------------------------------


def put_array(adapter: Any, obj: Any, name: str, values: list[float]) -> None:
    """Write an array property (late binding shifts a plain tuple)."""
    import pythoncom
    import win32com.client as win32

    ole = obj._oleobj_
    arr = win32.VARIANT(
        pythoncom.VT_ARRAY | pythoncom.VT_R8, [float(v) for v in values]
    )
    adapter._attempt(
        lambda: ole.Invoke(
            ole.GetIDsOfNames(name), 0, pythoncom.DISPATCH_PROPERTYPUT, 0, arr
        )
    )


def _found(adapter: Any, name: str) -> Any:
    from .com_utils import flag

    found = _dv.find_view(adapter, name)
    flag(adapter, found, "GetAlignment", "RemoveAlignment", "AlignWithView")
    return found


def state(adapter: Any, found: Any) -> dict[str, Any]:
    """A view read back with its alignment."""
    info = _dv.read(adapter, found)
    code = adapter._attempt(lambda: found.GetAlignment(), default=None)
    return {
        **info,
        "alignment": ALIGNMENT.get(code, None if code is None else str(code)),
    }


def scale_view(
    adapter: Any, name: str, ratio: tuple[float, float] | None
) -> dict[str, Any]:
    """Give the view ``name`` its own scale (``None``: the sheet's), read back.

    Raises:
        LookupError: When the sheet has no such view.
        RuntimeError: When the view does not read back at that scale.
    """
    found = _found(adapter, name)
    if ratio is None:
        adapter._attempt(lambda: setattr(found, "UseSheetScale", True))
    else:
        adapter._attempt(lambda: setattr(found, "UseSheetScale", False))
        put_array(adapter, found, "ScaleRatio", list(ratio))
    after = view_scale(adapter, name)
    if ratio is None and not after["uses_sheet_scale"]:
        raise RuntimeError(
            f"SOLIDWORKS did not put view {name!r} back on the sheet scale."
        )
    if ratio is not None and after["scale"] != _dv.scale_text(*ratio):
        raise RuntimeError(
            f"SOLIDWORKS did not set view {name!r} to "
            f"{_dv.scale_text(*ratio)}; it reads {after['scale']}."
        )
    return after


def view_scale(adapter: Any, name: str) -> dict[str, Any]:
    """The view ``name`` read back, with whether it follows the sheet's scale."""
    found = _found(adapter, name)
    return {
        **state(adapter, found),
        "uses_sheet_scale": bool(
            adapter._attempt(lambda: found.UseSheetScale, default=False)
        ),
    }


def sheet_centres(adapter: Any) -> dict[str, list[float] | None]:
    """Every view's centre on the sheet (sheet mm)."""
    return {
        n: _dv.read(adapter, _dv.find_view(adapter, n))["position_mm"]
        for n in _dv.names(adapter)
    }


class SolidWorksDrawingLayoutMixin:
    """Move, align and scale drawing views."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def move_drawing_view(
        self, view: str, position_mm: list[float], break_alignment: bool = False
    ) -> Any:
        """See ``SolidWorksAdapter.move_drawing_view``."""
        from .simulation import _invalid

        try:
            name = _dv.view_name(view)
            target = _dv.sheet_point(position_mm)
            if target is None:
                raise ValueError("position_mm must be a sheet point [x, y] in mm.")
        except ValueError as exc:
            return _invalid(str(exc))

        def _move() -> dict[str, Any]:
            found = _found(self, name)
            if break_alignment:
                self._attempt(lambda: found.RemoveAlignment())
            now = centre(_dv.read(self, found))
            origin = self._attempt(lambda: [float(v) for v in found.Position])
            if not origin:
                raise RuntimeError(f"SOLIDWORKS gave no position for view {name!r}.")
            put_array(
                self,
                found,
                "Position",
                [
                    origin[0] + (target[0] - now[0]) / 1000.0,
                    origin[1] + (target[1] - now[1]) / 1000.0,
                ],
            )
            after = state(self, found)
            off = missed(target, centre(after))
            if off and after["alignment"] != "aligned":
                raise RuntimeError(
                    f"SOLIDWORKS did not move view {name!r} to {target} mm; it is at "
                    f"{after['position_mm']} mm."
                )
            return {
                **after,
                "requested_mm": target,
                "held_by_alignment": off,
                "views": sheet_centres(self),
            }

        return _dv.SolidWorksDrawingViewsMixin._drawing_op(
            self, "move_drawing_view", _move
        )

    async def align_drawing_view(
        self, view: str, to_view: str | None = None, direction: str = "horizontal"
    ) -> Any:
        """See ``SolidWorksAdapter.align_drawing_view``."""
        from .simulation import _invalid

        try:
            name = _dv.view_name(view)
            way = _dv.choice(direction, DIRECTIONS, "direction")
            base = None if way == "none" else _dv.view_name(to_view, "to_view")
            if base is not None and base.casefold() == name.casefold():
                raise ValueError("to_view must be another view.")
        except ValueError as exc:
            return _invalid(str(exc))

        def _align() -> dict[str, Any]:
            found = _found(self, name)
            if base is None:
                self._attempt(lambda: found.RemoveAlignment())
                after = state(self, found)
                if after["alignment"] == "aligned":
                    raise RuntimeError(
                        f"SOLIDWORKS did not remove the alignment of view {name!r}."
                    )
                return {**after, "aligned_to": None, "direction": "none"}
            other = _found(self, base)
            self._attempt(lambda: found.AlignWithView(ALIGN[way], other))
            after = state(self, found)
            target = centre(_dv.read(self, other))
            if not lined_up(way, centre(after), target):
                raise RuntimeError(
                    f"SOLIDWORKS did not align view {name!r} {way}ly with {base!r}: "
                    f"centres {after['position_mm']} and {target} mm."
                )
            return {
                **after,
                "aligned_to": _dv.read(self, other)["name"],
                "direction": way,
                "views": sheet_centres(self),
            }

        return _dv.SolidWorksDrawingViewsMixin._drawing_op(
            self, "align_drawing_view", _align
        )

    async def set_view_scale(self, view: str, scale: Any) -> Any:
        """See ``SolidWorksAdapter.set_view_scale``."""
        from .simulation import _invalid

        try:
            name = _dv.view_name(view)
            ratio = scale_request(scale)
        except ValueError as exc:
            return _invalid(str(exc))

        return _dv.SolidWorksDrawingViewsMixin._drawing_op(
            self, "set_view_scale", lambda: scale_view(self, name, ratio)
        )
