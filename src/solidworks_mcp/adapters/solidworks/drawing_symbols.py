"""Weld symbols, datum targets and drawing layers (add-drawing-symbols-layers).

Measured live on SOLIDWORKS 2025 (``spikes/drawings/probe_weld_datum_layers.py``;
``com-api-pitfalls.md`` #93), a 60 x 40 x 10 mm plate's front view at 1:1:

* An edge picked through the dimension tools' selection, then
  ``IModelDoc2.InsertWeldSymbol3()`` returns an ``IWeldSymbol``;
  ``SetText(top, left, symbol, right, stagger, contour)`` with symbol codes
  from ``gtol.sym`` (``<AWLD-FILL>`` ANSI fillet); ``GetText`` reads them back
  (``swWeldSymbolTextTypes_e``: 1-3 above the reference line, 5-7 below);
  ``SetPeripheral`` (all around) reads back; ``SetFieldWeld`` takes
  ``swWeldSymbolField_e`` (1 none, 2 flag up), not a bool (True stored 1). The view's
  ``GetWeldSymbolCount`` went 0 -> 1.
* ``InsertDatumTargetSymbol("A1", "", "", 0, False, 0, 0, "", "", True, 1, 0,
  False, False, True)`` on a picked edge returned True; the view's
  ``GetDatumTargetSymCount`` went 0 -> 1 (``GetDatumTargetSyms`` items do
  not read back late bound).
* ``GetLayerManager``: ``AddLayer(name, description, colour, style, width)``
  returned 1 and ``GetLayer`` read the name, description, colour and
  visibility back; ``Visible`` and ``SetCurrentLayer`` took. ``AddLayer`` of
  an existing name also returns 1, so duplicates are refused first.
"""

from __future__ import annotations

import math
import re
from typing import Any

#: Weld symbols, with their ANSI ``gtol.sym`` codes.
WELD_SYMBOLS = {
    "fillet": "<AWLD-FILL>",
    "square": "<AWLD-GSQ>",
    "v_groove": "<AWLD-GV>",
    "bevel": "<AWLD-GBVL>",
    "u_groove": "<AWLD-GU>",
    "j_groove": "<AWLD-GJ>",
    "flare_v": "<AWLD-GFLV>",
    "flare_bevel": "<AWLD-GFLB>",
    "plug": "<AWLD-PLUG>",
    "spot": "<AWLD-SPOT>",
    "seam": "<AWLD-SEAM>",
    "stud": "<AWLD-STUD>",
    "surfacing": "<AWLD-SURF>",
}
#: Weld sides: ANSI arrow side is below the reference line, other side above.
WELD_SIDES = ("arrow", "other", "both")
#: ``swWeldSymbolTextTypes_e`` (left, symbol, right) above and below.
_ABOVE, _BELOW = (1, 2, 3), (5, 6, 7)
#: ``swWeldSymbolContourTypes_e`` None.
_NO_CONTOUR = 1
#: ``swWeldSymbolField_e``: none, flag up (``SetFieldWeld`` takes these, not a
#: bool: True stored 1, none).
_FIELD_NONE, _FIELD_UP = 1, 2
_TARGET = re.compile(r"^[A-Z]{1,2}\d{1,3}$")
_LAYER_NAME = re.compile(r"^[^\\/:*?\"<>|]{1,64}$")

# ---- pure helpers ------------------------------------------------------------------


def _text(value: Any, label: str) -> str:
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, (str, int, float)):
        raise ValueError(f"{label} must be text or a number, e.g. '5'.")
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"{label} must be a finite number.")
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def weld_request(
    view: Any,
    edge_point_mm: Any,
    symbol: Any,
    size: Any = None,
    length: Any = None,
    side: Any = "arrow",
    field_weld: Any = False,
    all_around: Any = False,
) -> dict[str, Any]:
    """The checked weld symbol.

    Raises:
        ValueError: For a bad view, point, symbol, text, side or flag.
    """
    from .drawing_views import choice, point_mm, view_name

    name = view_name(view)
    point = point_mm(edge_point_mm, "edge_point_mm")
    kind = choice(symbol, tuple(WELD_SYMBOLS), "symbol")
    where = choice(side, WELD_SIDES, "side")
    for label, flag in (("field_weld", field_weld), ("all_around", all_around)):
        if not isinstance(flag, bool):
            raise ValueError(f"{label} must be true or false.")
    return {
        "view": name,
        "point": point,
        "symbol": kind,
        "size": _text(size, "size"),
        "length": _text(length, "length"),
        "side": where,
        "field_weld": field_weld,
        "all_around": all_around,
    }


def target_request(view: Any, point_mm_: Any, label: Any) -> dict[str, Any]:
    """The checked datum target.

    Raises:
        ValueError: For a bad view, point or label.
    """
    from .drawing_views import point_mm, view_name

    name = view_name(view)
    point = point_mm(point_mm_, "point_mm")
    text = str(label or "").strip().upper()
    if not _TARGET.match(text):
        raise ValueError(
            "label must be a datum letter and target number, e.g. 'A1' or 'B2'."
        )
    return {"view": name, "point": point, "label": text}


def colour_value(color: Any) -> int:
    """An ``[r, g, b]`` colour (0-255 each) as a Windows COLORREF.

    Raises:
        ValueError: Unless it is three whole numbers from 0 to 255.
    """
    if (
        not isinstance(color, (list, tuple))
        or len(color) != 3
        or not all(
            isinstance(c, int) and not isinstance(c, bool) and 0 <= c <= 255
            for c in color
        )
    ):
        raise ValueError("color must be [r, g, b], each a whole number 0 to 255.")
    r, g, b = color
    return r + g * 256 + b * 65536


def colour_rgb(value: Any) -> list[int] | None:
    """A COLORREF as ``[r, g, b]`` (None when unread)."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    v = int(value)
    return [v & 0xFF, (v >> 8) & 0xFF, (v >> 16) & 0xFF]


def layer_request(
    name: Any, description: Any, color: Any, visible: Any, current: Any
) -> dict[str, Any]:
    """The checked layer.

    Raises:
        ValueError: For a bad name, description, colour or flag.
    """
    text = str(name or "").strip()
    if not _LAYER_NAME.match(text):
        raise ValueError(
            'name must be 1 to 64 characters with none of \\ / : * ? " < > |.'
        )
    note = "" if description is None else str(description)
    for label, flag in (("visible", visible), ("current", current)):
        if not isinstance(flag, bool):
            raise ValueError(f"{label} must be true or false.")
    return {
        "name": text,
        "description": note,
        "color": colour_value(color),
        "visible": visible,
        "current": current,
    }


# ---- COM side ---------------------------------------------------------------------


def _layers(adapter: Any) -> Any:
    """The drawing's ``ILayerMgr``.

    Raises:
        RuntimeError: When SOLIDWORKS gives none.
    """
    from .com_utils import flag
    from .drawing_views import _model
    from .io import _sw_type_info

    model = _model(adapter)
    flag(adapter, model, "GetLayerManager")
    mgr = adapter._attempt(lambda: model.GetLayerManager())
    if mgr is None:
        raise RuntimeError("SOLIDWORKS gave no layer manager for the drawing.")
    mgr = _sw_type_info.flagged(mgr, "ILayerMgr")
    flag(
        adapter,
        mgr,
        "AddLayer",
        "GetLayerList",
        "GetLayer",
        "SetCurrentLayer",
        "GetCurrentLayer",
    )
    return mgr


def read_layer(adapter: Any, mgr: Any, name: str) -> dict[str, Any] | None:
    """A layer as the tools report it, or None."""
    from .io import _sw_type_info

    layer = adapter._attempt(lambda: mgr.GetLayer(name))
    if layer is None:
        return None
    layer = _sw_type_info.flagged(layer, "ILayer")
    attempt = adapter._attempt
    return {
        "name": str(attempt(lambda: layer.Name) or name),
        "description": str(attempt(lambda: layer.Description) or ""),
        "color": colour_rgb(attempt(lambda: layer.Color)),
        "visible": bool(attempt(lambda: layer.Visible, True)),
        "printable": bool(attempt(lambda: layer.Printable, True)),
    }


def layer_names(adapter: Any, mgr: Any) -> list[str]:
    """The drawing's layer names."""
    return [str(n) for n in (adapter._attempt(lambda: mgr.GetLayerList()) or ())]


class SolidWorksDrawingSymbolsMixin:
    """Weld symbols, datum targets and layers on drawings; each read back."""

    currentModel: Any
    _attempt: Any
    _drawing_op: Any
    _view_frame: Any
    _select_points: Any

    async def add_weld_symbol(
        self,
        view: str,
        edge_point_mm: list[float],
        symbol: str,
        size: Any = None,
        length: Any = None,
        side: str = "arrow",
        field_weld: bool = False,
        all_around: bool = False,
    ) -> Any:
        """See ``SolidWorksAdapter.add_weld_symbol``."""
        from .com_utils import flag
        from .drawing_views import _model
        from .io import _sw_type_info
        from .simulation import _invalid

        try:
            request = weld_request(
                view, edge_point_mm, symbol, size, length, side, field_weld, all_around
            )
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            frame = self._view_frame(request["view"])
            found = frame["view"]
            flag(self, found, "GetWeldSymbolCount")
            before = int(self._attempt(lambda: found.GetWeldSymbolCount(), 0) or 0)
            self._select_points(frame, [request["point"]])
            model = _model(self)
            flag(self, model, "InsertWeldSymbol3")
            weld = self._attempt(lambda: model.InsertWeldSymbol3())
            self._attempt(lambda: model.ClearSelection2(True))
            if weld is None:
                raise RuntimeError(
                    f"SOLIDWORKS did not add a weld symbol at {request['point']} mm."
                )
            weld = _sw_type_info.flagged(weld, "IWeldSymbol")
            flag(
                self,
                weld,
                "SetText",
                "GetText",
                "SetFieldWeld",
                "GetFieldWeld",
                "SetPeripheral",
                "GetPeripheral",
            )
            code = WELD_SYMBOLS[request["symbol"]]
            sides = {"arrow": (False,), "other": (True,), "both": (True, False)}
            for top in sides[request["side"]]:
                weld.SetText(
                    top, request["size"], code, request["length"], "", _NO_CONTOUR
                )
            field = _FIELD_UP if request["field_weld"] else _FIELD_NONE
            self._attempt(lambda: weld.SetFieldWeld(field))
            self._attempt(lambda: weld.SetPeripheral(request["all_around"]))
            read: dict[str, Any] = {}
            for top in sides[request["side"]]:
                left, mid, right = _ABOVE if top else _BELOW
                texts = [
                    str(self._attempt(lambda i=i: weld.GetText(i)) or "")
                    for i in (left, mid, right)
                ]
                if texts != [request["size"], code, request["length"]]:
                    raise RuntimeError(
                        f"The weld symbol reads {texts}, not "
                        f"{[request['size'], code, request['length']]}."
                    )
                read["other" if top else "arrow"] = {
                    "size": texts[0],
                    "symbol": request["symbol"],
                    "length": texts[2],
                }
            field_read = self._attempt(lambda: int(weld.GetFieldWeld()))
            around_read = self._attempt(lambda: bool(weld.GetPeripheral()))
            flags = (field_read in (2, 3), around_read)
            if flags != (request["field_weld"], request["all_around"]):
                raise RuntimeError(
                    f"The weld symbol reads field weld {flags[0]}, all around "
                    f"{flags[1]}, not {request['field_weld']}, "
                    f"{request['all_around']}."
                )
            after = int(self._attempt(lambda: found.GetWeldSymbolCount(), 0) or 0)
            return {
                "view": frame["info"]["name"],
                "sides": read,
                "field_weld": flags[0],
                "all_around": flags[1],
                "weld_symbols": after,
                "added": after - before,
            }

        return self._drawing_op("add_weld_symbol", _add)

    async def add_datum_target(
        self, view: str, point_mm: list[float], label: str
    ) -> Any:
        """See ``SolidWorksAdapter.add_datum_target``."""
        from .com_utils import flag
        from .drawing_views import _model
        from .simulation import _invalid

        try:
            request = target_request(view, point_mm, label)
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            frame = self._view_frame(request["view"])
            found = frame["view"]
            flag(self, found, "GetDatumTargetSymCount")
            before = int(self._attempt(lambda: found.GetDatumTargetSymCount(), 0) or 0)
            self._select_points(frame, [request["point"]])
            model = _model(self)
            flag(self, model, "InsertDatumTargetSymbol")
            ok = self._attempt(
                lambda: model.InsertDatumTargetSymbol(
                    request["label"],
                    "",
                    "",
                    0,
                    False,
                    0.0,
                    0.0,
                    "",
                    "",
                    True,
                    1,
                    0,
                    False,
                    False,
                    True,
                )
            )
            self._attempt(lambda: model.ClearSelection2(True))
            after = int(self._attempt(lambda: found.GetDatumTargetSymCount(), 0) or 0)
            if not ok or after <= before:
                raise RuntimeError(
                    f"SOLIDWORKS did not add datum target {request['label']} at "
                    f"{request['point']} mm."
                )
            return {
                "view": frame["info"]["name"],
                "label": request["label"],
                "datum_targets": after,
            }

        return self._drawing_op("add_datum_target", _add)

    async def add_drawing_layer(
        self,
        name: str,
        description: str | None = None,
        color: list[int] | None = None,
        visible: bool = True,
        current: bool = False,
    ) -> Any:
        """See ``SolidWorksAdapter.add_drawing_layer``."""
        from .simulation import _invalid

        try:
            request = layer_request(
                name, description, color or [0, 0, 0], visible, current
            )
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            mgr = _layers(self)
            if request["name"] in layer_names(self, mgr):
                raise ValueError(
                    f"The drawing already has a layer {request['name']!r}."
                )
            code = self._attempt(
                lambda: mgr.AddLayer(
                    request["name"], request["description"], request["color"], 0, 0
                )
            )
            layer = self._attempt(lambda: mgr.GetLayer(request["name"]))
            if code in (0, None) or layer is None:
                raise RuntimeError(
                    f"SOLIDWORKS did not add layer {request['name']!r} (code {code})."
                )
            if not request["visible"]:
                self._attempt(lambda: setattr(layer, "Visible", False))
            if request["current"]:
                self._attempt(lambda: mgr.SetCurrentLayer(request["name"]))
            read = read_layer(self, mgr, request["name"])
            assert read is not None
            if read["visible"] != request["visible"]:
                raise RuntimeError(
                    f"SOLIDWORKS left layer {request['name']!r} "
                    f"{'shown' if read['visible'] else 'hidden'}."
                )
            current_name = str(self._attempt(lambda: mgr.GetCurrentLayer()) or "")
            if request["current"] and current_name != request["name"]:
                raise RuntimeError(
                    f"SOLIDWORKS did not make {request['name']!r} the current layer."
                )
            return {**read, "current": current_name == request["name"]}

        return self._drawing_op("add_drawing_layer", _add)

    async def list_drawing_layers(self) -> Any:
        """See ``SolidWorksAdapter.list_drawing_layers``."""

        def _list() -> dict[str, Any]:
            mgr = _layers(self)
            current = str(self._attempt(lambda: mgr.GetCurrentLayer()) or "")
            layers = []
            for name in layer_names(self, mgr):
                read = read_layer(self, mgr, name)
                if read is not None:
                    layers.append({**read, "current": name == current})
            return {"layers": layers, "count": len(layers)}

        return self._drawing_op("list_drawing_layers", _list)
