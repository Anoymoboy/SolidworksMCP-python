"""Text in the open sketch (add-sketch-text).

Measured live on SOLIDWORKS 2025 (``spikes/sketch_text/probe_sketch_text.py``;
``com-api-pitfalls.md`` #73): ``IModelDoc2.InsertSketchText(x, y, 0, text, 0,
0, 0, 100, 100)`` in an open sketch returns an ``ISketchText``. Its
``GetTextFormat()`` gives the height and font (3.175 mm Century Gothic by
default); setting them on that format and calling ``SetTextFormat(False,
format)`` once changes the text. An unknown font name is accepted as given
and Windows draws a substitute. Extruding the sketch raises or engraves the
outline.
"""

from __future__ import annotations

import math
from typing import Any

#: Longest text the tool places.
MAX_CHARS = 200
#: Largest character height, in mm.
MAX_HEIGHT_MM = 1000.0

# ---- pure helpers ------------------------------------------------------------------


def _number(value: Any, label: str) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
    ):
        raise ValueError(f"{label} must be a number in mm.")
    return float(value)


def text_request(
    text: Any,
    x: Any,
    y: Any,
    height: Any = None,
    font: Any = None,
    bold: Any = None,
    italic: Any = None,
) -> dict[str, Any]:
    """The checked text: string, sketch point (mm) and the format to set.

    Raises:
        ValueError: For empty or overlong text, a bad point, height, font or
            flag.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must be some characters to write.")
    if len(text) > MAX_CHARS or "\n" in text or "\r" in text:
        raise ValueError(f"text must be one line of at most {MAX_CHARS} characters.")
    point = [_number(x, "x"), _number(y, "y")]
    fmt: dict[str, Any] = {}
    if height is not None:
        size = _number(height, "height")
        if not 0 < size <= MAX_HEIGHT_MM:
            raise ValueError(
                f"height must be above 0 and at most {MAX_HEIGHT_MM:g} mm."
            )
        fmt["height_mm"] = size
    if font is not None:
        if not isinstance(font, str) or not font.strip():
            raise ValueError("font must be a font name, e.g. 'Arial'.")
        fmt["font"] = font.strip()
    for key, value in (("bold", bold), ("italic", italic)):
        if value is not None:
            if not isinstance(value, bool):
                raise ValueError(f"{key} must be true or false.")
            fmt[key] = value
    return {"text": text, "point_mm": point, "format": fmt}


def describe(text: Any, coords: Any, fmt: dict[str, Any], edges: Any) -> dict[str, Any]:
    """Sketch text as the tool reports it."""
    position = None
    if coords:
        position = [round(float(c) * 1000.0, 4) for c in list(coords)[:2]]
    height = fmt.get("height")
    return {
        "text": None if text is None else str(text),
        "position_mm": position,
        "height_mm": None if height is None else round(float(height) * 1000.0, 4),
        "font": fmt.get("font"),
        "bold": fmt.get("bold"),
        "italic": fmt.get("italic"),
        "edge_count": len(list(edges or [])),
    }


# ---- COM side ---------------------------------------------------------------------

#: ``ITextFormat`` property by request key, with the value it is written as.
_FORMAT = {
    "height_mm": ("CharHeight", lambda v: v / 1000.0),
    "font": ("TypeFaceName", lambda v: v),
    "bold": ("Bold", lambda v: v),
    "italic": ("Italic", lambda v: v),
}


def read_format(adapter: Any, tf: Any) -> dict[str, Any]:
    """Height (m), font, bold and italic of a text format."""
    return {
        "height": adapter._attempt(lambda: tf.CharHeight, default=None),
        "font": adapter._attempt(lambda: tf.TypeFaceName, default=None),
        "bold": adapter._attempt(lambda: bool(tf.Bold), default=None),
        "italic": adapter._attempt(lambda: bool(tf.Italic), default=None),
    }


def read_text(adapter: Any, st: Any) -> dict[str, Any]:
    """Sketch text read back."""
    from .io import _sw_type_info

    tf = adapter._attempt(lambda: st.GetTextFormat(), default=None)
    fmt = {}
    if tf is not None:
        fmt = read_format(adapter, _sw_type_info.flagged(tf, "ITextFormat"))
    return describe(
        adapter._attempt(lambda: st.Text, default=None),
        adapter._attempt(lambda: st.GetCoordinates(), default=None),
        fmt,
        adapter._attempt(lambda: st.GetEdges(), default=None),
    )


class SolidWorksSketchTextMixin:
    """Text in the open sketch."""

    currentModel: Any
    _attempt: Any
    _sketch_edit_op: Any

    async def add_sketch_text(
        self,
        text: str,
        x: float,
        y: float,
        height: float | None = None,
        font: str | None = None,
        bold: bool | None = None,
        italic: bool | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_sketch_text``."""
        from .simulation import _invalid

        try:
            request = text_request(text, x, y, height, font, bold, italic)
        except ValueError as exc:
            return _invalid(str(exc))
        px, py = (v / 1000.0 for v in request["point_mm"])

        def _add() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info

            model = self.currentModel
            flag(self, model, "InsertSketchText")
            made = self._attempt(
                lambda: model.InsertSketchText(
                    px, py, 0.0, request["text"], 0, 0, 0, 100, 100
                ),
                default=None,
            )
            if made is None:
                raise RuntimeError("SOLIDWORKS did not add the sketch text.")
            st = _sw_type_info.flagged(made, "ISketchText")
            flag(
                self, st, "GetTextFormat", "SetTextFormat", "GetCoordinates", "GetEdges"
            )
            if request["format"]:
                tf = self._attempt(lambda: st.GetTextFormat(), default=None)
                if tf is None:
                    raise RuntimeError(
                        "SOLIDWORKS added the sketch text but did not give its "
                        "format, so its height and font were not set."
                    )
                tf = _sw_type_info.flagged(tf, "ITextFormat")
                for key, value in request["format"].items():
                    name, conv = _FORMAT[key]
                    setattr(tf, name, conv(value))
                self._attempt(lambda: st.SetTextFormat(False, tf))
            out = read_text(self, st)
            if not out["edge_count"]:
                raise RuntimeError(
                    "SOLIDWORKS added the sketch text but it has no outline "
                    "edges to extrude."
                )
            return out

        return self._sketch_edit_op("add_sketch_text", _add)
