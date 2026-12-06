"""Surface finish symbols on drawing edges (add-surface-finish).

Measured live on SOLIDWORKS 2025 (``spikes/drawings/probe_surface_finish.py``;
``com-api-pitfalls.md`` #72): with an edge of the view selected,
``IModelDocExtension.InsertSurfaceFinishSymbol3`` makes a symbol attached to
it. ``ISFSymbol.GetSymbol()`` is the type (0 basic, 1 machining required, 2
machining prohibited) and ``GetText(i)`` the fields: 1 machining allowance,
2 production method, 3 sampling length, 5 maximum roughness, 6 minimum
roughness. With nothing selected the symbol lands unattached at the view's
origin, so an edge is required.
"""

from __future__ import annotations

import math
from typing import Any

from . import drawing_views as _dv

#: ``swSFSymType_e`` by the names the tool takes.
MACHINING = {"any": 0, "required": 1, "prohibited": 2}
#: ``GetText`` index by field.
FIELDS = {
    "allowance": 1,
    "method": 2,
    "sampling_length": 3,
    "roughness": 5,
    "roughness_min": 6,
}
#: ``swAnnotationType_e`` of a surface finish symbol.
SURFACE_FINISH = 7

# ---- pure helpers ------------------------------------------------------------------


def _ra(value: Any, label: str) -> str:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"{label} must be a positive roughness in micrometres (Ra).")
    return f"{float(value):g}"


def finish_request(
    roughness: Any,
    roughness_min: Any = None,
    machining: Any = "required",
    method: Any = None,
    allowance: Any = None,
    sampling_length: Any = None,
) -> dict[str, Any]:
    """The checked symbol: its type code and the texts it shows.

    Raises:
        ValueError: For a bad roughness, machining value or text.
    """
    word = str(machining or "").strip().casefold()
    if word not in MACHINING:
        raise ValueError("machining must be one of: required, prohibited, any.")
    texts = {"roughness": _ra(roughness, "roughness")}
    if roughness_min is not None:
        texts["roughness_min"] = _ra(roughness_min, "roughness_min")
        if float(texts["roughness_min"]) > float(texts["roughness"]):
            raise ValueError("roughness_min must not be above roughness.")
    for key, value in (
        ("method", method),
        ("allowance", allowance),
        ("sampling_length", sampling_length),
    ):
        if value is not None:
            if not isinstance(value, (str, int, float)) or isinstance(value, bool):
                raise ValueError(f"{key} must be text.")
            text = str(value).strip()
            if text:
                texts[key] = text
    return {"machining": word, "code": MACHINING[word], "texts": texts}


def describe(
    view: str, code: Any, texts: dict[int, Any], attached: Any
) -> dict[str, Any]:
    """A symbol as the tool reports it."""
    names = {v: k for k, v in MACHINING.items()}
    out: dict[str, Any] = {
        "view": view,
        "machining": names.get(code, f"type {code}"),
    }
    for key, index in FIELDS.items():
        out[key] = str(texts.get(index) or "").strip() or None
    out["attached"] = bool(attached)
    return out


# ---- COM side ---------------------------------------------------------------------


def count_symbols(adapter: Any, view: Any) -> int:
    """How many surface finish symbols a view has."""
    from .com_utils import flag
    from .io import _sw_type_info

    flag(adapter, view, "GetAnnotations")
    count = 0
    for ann in adapter._attempt(lambda: list(view.GetAnnotations() or []), default=[]):
        ann = _sw_type_info.flagged(ann, "IAnnotation")
        flag(adapter, ann, "GetType")
        if adapter._attempt(lambda a=ann: a.GetType()) == SURFACE_FINISH:
            count += 1
    return count


def read_symbol(adapter: Any, symbol: Any, view: str) -> dict[str, Any]:
    """A symbol read back."""
    from .com_utils import flag
    from .io import _sw_type_info

    sym = _sw_type_info.flagged(symbol, "ISFSymbol")
    flag(adapter, sym, "GetSymbol", "GetText", "GetAnnotation")
    texts = {
        i: adapter._attempt(lambda i=i: sym.GetText(i), default=None)
        for i in sorted(set(FIELDS.values()))
    }
    ann = adapter._attempt(lambda: sym.GetAnnotation(), default=None)
    attached = None
    if ann is not None:
        ann = _sw_type_info.flagged(ann, "IAnnotation")
        flag(adapter, ann, "GetAttachedEntityTypes")
        attached = adapter._attempt(lambda: ann.GetAttachedEntityTypes(), default=None)
    return describe(
        view, adapter._attempt(lambda: sym.GetSymbol(), default=None), texts, attached
    )


class SolidWorksDrawingFinishMixin:
    """Surface finish symbols on drawing edges."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any
    _view_frame: Any
    _select_points: Any

    async def add_surface_finish(
        self,
        view: str,
        edge_point_mm: list[float],
        roughness: float,
        roughness_min: float | None = None,
        machining: str = "required",
        method: str | None = None,
        allowance: str | None = None,
        sampling_length: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_surface_finish``."""
        from .simulation import _invalid

        try:
            name = _dv.view_name(view)
            point = _dv.point_mm(edge_point_mm, "edge_point_mm")
            request = finish_request(
                roughness, roughness_min, machining, method, allowance, sampling_length
            )
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            from .com_utils import flag

            frame = self._view_frame(name)
            sheet, _ = self._select_points(frame, [point])
            model = _dv._model(self)
            ext = model.Extension
            flag(self, ext, "InsertSurfaceFinishSymbol3")
            texts = request["texts"]
            x, y = sheet[0][0] / 1000.0, (sheet[0][1] + 15.0) / 1000.0
            symbol = self._attempt(
                lambda: ext.InsertSurfaceFinishSymbol3(
                    request["code"], 0, x, y, 0.0, 0, 0,
                    texts.get("allowance", ""), "", texts.get("method", ""),
                    texts.get("sampling_length", ""), texts["roughness"],
                    texts.get("roughness_min", ""), "",
                ),
                default=None,
            )  # fmt: skip
            self._attempt(lambda: model.ClearSelection2(True))
            if symbol is None:
                raise RuntimeError("SOLIDWORKS did not add the surface finish symbol.")
            made = read_symbol(self, symbol, frame["info"]["name"])
            if not made["attached"]:
                raise RuntimeError(
                    "SOLIDWORKS added the surface finish symbol but did not attach it "
                    "to the edge."
                )
            return {
                **made,
                "surface_finish_count": count_symbols(self, frame["view"]),
            }

        return _dv.SolidWorksDrawingViewsMixin._drawing_op(
            self, "add_surface_finish", _add
        )
