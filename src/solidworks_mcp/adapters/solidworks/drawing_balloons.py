"""Balloons on a drawing view (add-balloons-auxiliary-views).

Measured live on SOLIDWORKS 2025 (``spikes/drawings/probe_balloons_auxiliary.py``;
``com-api-pitfalls.md`` #62): ``IDrawingDoc.CreateAutoBalloonOptions`` gives
the options (``Layout`` 1 square, 2 circle, 3 top, 4 bottom, 5 right, 6 left;
``IgnoreMultiple``); with the view active and selected, ``AutoBalloon5``
balloons its components. The balloons read back as the view's notes with
``INote.IsBomBalloon()`` true, their text the item number. No BOM table is
needed.
"""

from __future__ import annotations

from typing import Any

from . import drawing_views as _dv

#: ``swBalloonLayoutType_e`` by the names the tool takes.
LAYOUTS = {"square": 1, "circular": 2, "top": 3, "bottom": 4, "right": 5, "left": 6}

# ---- pure helpers ------------------------------------------------------------------


def layout_code(value: Any) -> int:
    """The layout's code.

    Raises:
        ValueError: Naming the layouts.
    """
    word = str(value or "").strip().casefold()
    if word in LAYOUTS:
        return LAYOUTS[word]
    raise ValueError(f"layout must be one of: {', '.join(LAYOUTS)}.")


def new_items(before: list[str], after: list[str]) -> list[str]:
    """The balloon texts in ``after`` beyond those in ``before`` (a multiset)."""
    left = list(before)
    added = []
    for item in after:
        if item in left:
            left.remove(item)
        else:
            added.append(item)
    return added


def none_added(view: str) -> str:
    """The message for a call that ballooned nothing."""
    return (
        f"SOLIDWORKS added no balloons to view {view!r}: balloon a model view of "
        "an assembly or part whose components are not ballooned yet "
        "(analyze_drawing_annotations lists the balloons there)."
    )


# ---- COM side ---------------------------------------------------------------------


def balloons(adapter: Any, found: Any) -> list[str]:
    """The item numbers of a view's balloons, in order."""
    from .com_utils import flag
    from .io import _sw_type_info

    flag(adapter, found, "GetFirstNote")
    items: list[str] = []
    note = adapter._attempt(lambda: found.GetFirstNote(), default=None)
    while note is not None:
        note = _sw_type_info.flagged(note, "INote")
        flag(adapter, note, "GetText", "IsBomBalloon", "GetNext")
        if adapter._attempt(lambda n=note: bool(n.IsBomBalloon()), default=False):
            items.append(str(adapter._attempt(lambda n=note: n.GetText(), default="")))
        note = adapter._attempt(lambda n=note: n.GetNext(), default=None)
    return items


class SolidWorksDrawingBalloonsMixin:
    """Auto balloons on a drawing view."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def add_balloons(
        self, view: str, layout: str = "square", ignore_multiple: bool = True
    ) -> Any:
        """See ``SolidWorksAdapter.add_balloons``."""
        from .simulation import _invalid

        try:
            name = _dv.view_name(view)
            code = layout_code(layout)
        except ValueError as exc:
            return _invalid(str(exc))

        def _balloon() -> dict[str, Any]:
            from .com_utils import flag

            found = _dv.view(self, name)
            real = str(_dv.read(self, found)["name"])
            before = balloons(self, found)
            _dv._activate(self, real)
            model = _dv._model(self)
            self._attempt(lambda: model.ClearSelection2(True))
            self._attempt(
                lambda: model.Extension.SelectByID2(
                    real, "DRAWINGVIEW", 0, 0, 0, False, 0, _dv._null(), 0
                )
            )
            drawing = _dv._drawing(self)
            flag(self, drawing, "CreateAutoBalloonOptions", "AutoBalloon5")
            options = self._attempt(
                lambda: drawing.CreateAutoBalloonOptions(), default=None
            )
            if options is None:
                raise RuntimeError("SOLIDWORKS gave no balloon options.")
            self._attempt(lambda: setattr(options, "Layout", code))
            self._attempt(
                lambda: setattr(options, "IgnoreMultiple", bool(ignore_multiple))
            )
            self._attempt(lambda: drawing.AutoBalloon5(options))
            self._attempt(lambda: model.ClearSelection2(True))
            after = balloons(self, _dv.view(self, real))
            added = new_items(before, after)
            if not added:
                raise RuntimeError(none_added(real))
            return {
                "view": real,
                "layout": layout.strip().casefold(),
                "balloons": [{"item": item} for item in added],
                "count": len(added),
                "balloons_in_view": len(after),
            }

        return _dv.SolidWorksDrawingViewsMixin._drawing_op(
            self, "add_balloons", _balloon
        )
