"""Edit and delete drawing annotations; show a drawing view exploded.

Measured live on SOLIDWORKS 2025 (``com-api-pitfalls.md`` #119):

- Each view's annotations come from ``IView.GetFirstAnnotation3`` /
  ``IAnnotation.GetNext3``. Notes placed on the sheet are in the sheet's own
  view (its name, e.g. "Sheet1"). ``IAnnotation.GetName`` is the name
  ``analyze_drawing_annotations`` lists ("DetailItem2", "RD1").
- ``INote.SetText(text)`` returns True and ``GetText`` reads it back.
- ``IAnnotation.SetPosition2(x, y, 0)`` moves a note or a dimension to that
  point of the sheet in metres; ``GetPosition`` reads it back.
- ``IDisplayDimension.SetText(which, text)`` sets one part of a dimension's
  text: 2 prefix, 3 suffix, 4 callout above, 5 callout below; ``GetText``
  reads each back. Dimensions added on a drawing, and model dimensions
  ``insert_model_dimensions`` brings in, are reference dimensions
  (``DrivenState`` 1): their value follows the model (``set_dimension``).
- ``IAnnotation.Select2(False, 0)`` then
  ``IModelDocExtension.DeleteSelection2(0)`` deletes a note or a dimension.
- ``IView.ShowExploded(True)`` shows an assembly view exploded and
  ``IsExploded`` reads it: a 100 mm explode step widened a 2:1 view's
  outline by 200 mm; ``ShowExploded(False)`` collapses it again.
"""

from __future__ import annotations

import math
from typing import Any

from . import drawing_views as _dv
from .drawing_sheet import ANNOTATION_TYPES, OWNER_SHEET_FORMAT

#: ``swAnnotationType_e``: a dimension, a note.
DIMENSION, NOTE = 4, 6
#: ``swDimensionTextParts_e`` of the dimension text parts that can be set.
DIMENSION_TEXT = {"prefix": 2, "suffix": 3, "callout_above": 4, "callout_below": 5}

# ---- pure helpers ------------------------------------------------------------------


def _name(value: Any, label: str) -> str:
    text = str(value or "").strip()
    if not text:
        raise ValueError(
            f"{label} must name it, as analyze_drawing_annotations lists it."
        )
    return text


def edit_request(
    name: Any,
    view: Any = None,
    text: Any = None,
    position_mm: Any = None,
    dimension_text: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The checked edit.

    Raises:
        ValueError: For a missing name, no change, empty text or a bad point.
    """
    request: dict[str, Any] = {
        "name": _name(name, "name"),
        "view": str(view).strip() if view is not None and str(view).strip() else None,
        "text": None,
        "position_mm": None,
        "dimension_text": {},
    }
    if text is not None:
        if not isinstance(text, str) or not text.strip():
            raise ValueError("text must be the note's new words.")
        request["text"] = text
    if position_mm is not None:
        if (
            not isinstance(position_mm, (list, tuple))
            or len(position_mm) != 2
            or not all(
                isinstance(v, (int, float))
                and not isinstance(v, bool)
                and math.isfinite(v)
                and 0 <= v <= 5000
                for v in position_mm
            )
        ):
            raise ValueError(
                "position_mm must be [x, y] in mm from the sheet's lower-left corner."
            )
        request["position_mm"] = [float(v) for v in position_mm]
    for part, value in (dimension_text or {}).items():
        if value is None:
            continue
        if part not in DIMENSION_TEXT:
            raise ValueError(
                f"{part} is not a dimension text part: use {', '.join(DIMENSION_TEXT)}."
            )
        if not isinstance(value, str):
            raise ValueError(f"{part} must be text ('' clears it).")
        request["dimension_text"][part] = value
    if (
        request["text"] is None
        and request["position_mm"] is None
        and not request["dimension_text"]
    ):
        raise ValueError(
            "Nothing to change: give text (a note), position_mm, or a dimension's "
            "prefix, suffix, callout_above or callout_below."
        )
    return request


def find(rows: list[dict[str, Any]], name: str, view: str | None) -> dict[str, Any]:
    """The one annotation called ``name`` (in ``view`` when given).

    Raises:
        LookupError: When none matches, listing what there is.
        ValueError: When views share the name and none was given.
    """
    key = name.casefold()
    found = [
        r
        for r in rows
        if str(r["name"]).casefold() == key
        and (view is None or str(r["view"]).casefold() == view.casefold())
    ]
    if not found:
        listed = ", ".join(f"{r['name']} ({r['view']})" for r in rows) or "none"
        where = f" in view {view!r}" if view else ""
        raise LookupError(
            f"No annotation named {name!r}{where}; the drawing has: {listed}. "
            "The sheet format's own items are left to update_title_block."
        )
    if len(found) > 1:
        views = ", ".join(str(r["view"]) for r in found)
        raise ValueError(
            f"Several views have an annotation named {name!r} ({views}): give view."
        )
    return found[0]


def describe(row: dict[str, Any]) -> dict[str, Any]:
    """An annotation as the reply lists it: view, name and type."""
    return {"view": row["view"], "name": row["name"], "type": row["type"]}


# ---- COM helpers -------------------------------------------------------------------


def rows(adapter: Any) -> list[dict[str, Any]]:
    """The drawing's annotations, the sheet format's own left out, with handles."""
    from .com_utils import flag
    from .io import _sw_type_info

    drawing = _dv._drawing(adapter)
    flag(adapter, drawing, "GetFirstView")
    found: list[dict[str, Any]] = []
    current = adapter._attempt(lambda: drawing.GetFirstView(), default=None)
    while current is not None:
        current = _sw_type_info.flagged(current, "IView")
        flag(adapter, current, "GetName2", "GetFirstAnnotation3", "GetNextView")
        view_name = str(adapter._attempt(lambda c=current: c.GetName2(), default=""))
        ann = adapter._attempt(lambda c=current: c.GetFirstAnnotation3(), default=None)
        while ann is not None:
            ann = _sw_type_info.flagged(ann, "IAnnotation")
            flag(adapter, ann, "GetType", "GetName", "GetNext3", "GetPosition")
            owner = adapter._attempt(lambda a=ann: int(a.OwnerType), default=None)
            if owner != OWNER_SHEET_FORMAT:
                kind = adapter._attempt(lambda a=ann: int(a.GetType()), default=None)
                found.append(
                    {
                        "view": view_name,
                        "name": str(adapter._attempt(lambda a=ann: a.GetName(), "")),
                        "type": ANNOTATION_TYPES.get(kind, f"type {kind}"),
                        "kind": kind,
                        "handle": ann,
                    }
                )
            ann = adapter._attempt(lambda a=ann: a.GetNext3(), default=None)
        current = adapter._attempt(lambda c=current: c.GetNextView(), default=None)
    return found


def read_position_mm(adapter: Any, ann: Any) -> list[float] | None:
    """Where an annotation sits on the sheet, mm."""
    point = adapter._attempt(lambda: list(ann.GetPosition()), default=None)
    if not point or len(point) < 2:
        return None
    return [round(float(v) * 1000.0, 3) for v in point[:2]]


def _specific(adapter: Any, ann: Any, interface: str) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    flag(adapter, ann, "GetSpecificAnnotation")
    return _sw_type_info.flagged(ann.GetSpecificAnnotation(), interface)


def read_back(adapter: Any, row: dict[str, Any]) -> dict[str, Any]:
    """The annotation's text (a note), text parts (a dimension) and position."""
    from .com_utils import flag

    ann = row["handle"]
    reply = {
        "view": row["view"],
        "name": row["name"],
        "type": row["type"],
        "position_mm": read_position_mm(adapter, ann),
    }
    if row["kind"] == NOTE:
        note = _specific(adapter, ann, "INote")
        flag(adapter, note, "GetText")
        reply["text"] = adapter._attempt(lambda: str(note.GetText()), default=None)
    elif row["kind"] == DIMENSION:
        dim = _specific(adapter, ann, "IDisplayDimension")
        flag(adapter, dim, "GetText")
        reply["dimension_text"] = {
            part: str(adapter._attempt(lambda w=which: dim.GetText(w), "") or "")
            for part, which in DIMENSION_TEXT.items()
        }
    return reply


class SolidWorksDrawingAnnotationsMixin:
    """Edit or delete notes and dimensions; show a view exploded."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _annotation_op(self, operation: str, fn: Any) -> Any:
        return _dv.SolidWorksDrawingViewsMixin._drawing_op(self, operation, fn)

    async def edit_drawing_annotation(
        self,
        name: str,
        view: str | None = None,
        text: str | None = None,
        position_mm: list[float] | None = None,
        dimension_text: dict[str, Any] | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.edit_drawing_annotation``."""
        from .com_utils import flag
        from .simulation import _invalid

        try:
            request = edit_request(name, view, text, position_mm, dimension_text)
        except ValueError as exc:
            return _invalid(str(exc))

        def _edit() -> dict[str, Any]:
            row = find(rows(self), request["name"], request["view"])
            ann = row["handle"]
            old = (
                read_position_mm(self, ann)
                if request["position_mm"] is not None
                else None
            )
            if request["text"] is not None:
                if row["kind"] != NOTE:
                    raise ValueError(
                        f"{row['name']} is a {row['type']}: text edits a note; a "
                        "dimension takes prefix, suffix, callout_above or "
                        "callout_below (its value follows the model)."
                    )
                note = _specific(self, ann, "INote")
                flag(self, note, "SetText")
                if not self._attempt(lambda: note.SetText(request["text"]), False):
                    raise RuntimeError(f"SOLIDWORKS did not set {row['name']}'s text.")
            if request["dimension_text"]:
                if row["kind"] != DIMENSION:
                    raise ValueError(
                        f"{row['name']} is a {row['type']}: prefix, suffix and "
                        "callouts are a dimension's; edit a note's text with text."
                    )
                dim = _specific(self, ann, "IDisplayDimension")
                flag(self, dim, "SetText")
                for part, value in request["dimension_text"].items():
                    dim.SetText(DIMENSION_TEXT[part], value)
            if request["position_mm"] is not None:
                flag(self, ann, "SetPosition2")
                x, y = (v / 1000.0 for v in request["position_mm"])
                if not self._attempt(lambda: ann.SetPosition2(x, y, 0.0), False):
                    raise RuntimeError(f"SOLIDWORKS did not move {row['name']}.")
            reply = read_back(self, row)
            if request["position_mm"] is not None:
                reply.update(old_position_mm=old, new_position_mm=reply["position_mm"])
            mismatched = [
                part
                for part, value in request["dimension_text"].items()
                if reply.get("dimension_text", {}).get(part) != value
            ]
            if request["text"] is not None and reply.get("text") != request["text"]:
                mismatched.append("text")
            if mismatched:
                raise RuntimeError(
                    f"SOLIDWORKS did not keep {', '.join(mismatched)} of {row['name']}."
                )
            return reply

        return self._annotation_op("edit_drawing_annotation", _edit)

    async def delete_drawing_annotation(
        self, name: str, view: str | None = None
    ) -> Any:
        """See ``SolidWorksAdapter.delete_drawing_annotation``."""
        from .com_utils import flag
        from .simulation import _invalid

        try:
            key = _name(name, "name")
        except ValueError as exc:
            return _invalid(str(exc))
        where = str(view).strip() if view is not None and str(view).strip() else None

        def _delete() -> dict[str, Any]:
            before = rows(self)
            row = find(before, key, where)
            doc = self.currentModel
            ext = doc.Extension
            flag(self, doc, "ClearSelection2")
            flag(self, ext, "DeleteSelection2")
            flag(self, row["handle"], "Select2")
            self._attempt(lambda: doc.ClearSelection2(True))
            if not self._attempt(lambda: row["handle"].Select2(False, 0), False):
                raise RuntimeError(f"SOLIDWORKS did not select {row['name']}.")
            self._attempt(lambda: ext.DeleteSelection2(0))
            after = rows(self)
            if len(after) != len(before) - 1:
                raise RuntimeError(f"SOLIDWORKS did not delete {row['name']}.")
            return {
                "deleted": describe(row),
                "count": len(after),
                "annotations": [describe(r) for r in after],
            }

        return self._annotation_op("delete_drawing_annotation", _delete)

    async def set_drawing_view_exploded(self, view: str, exploded: bool) -> Any:
        """See ``SolidWorksAdapter.set_drawing_view_exploded``."""
        from .com_utils import flag
        from .simulation import _invalid

        try:
            name = _name(view, "view")
        except ValueError as exc:
            return _invalid(str(exc))
        if not isinstance(exploded, bool):
            return _invalid("exploded must be true (explode) or false (collapse).")

        def _set() -> dict[str, Any]:
            found = _dv.find_view(self, name)
            flag(self, found, "ShowExploded", "IsExploded")
            before = _dv.read(self, found)
            self._attempt(lambda: found.ShowExploded(exploded))
            state = bool(self._attempt(lambda: found.IsExploded(), default=False))
            if state != exploded:
                if exploded:
                    raise ValueError(
                        f"View {before['name']!r} did not explode: its model has no "
                        "exploded view in the configuration it shows. Add one on "
                        "the assembly first (add_explode_step), save it, then retry."
                    )
                raise RuntimeError(f"SOLIDWORKS did not collapse view {name!r}.")
            after = _dv.read(self, found)
            return {
                "view": after["name"],
                "exploded": state,
                "scale": after.get("scale_decimal"),
                "outline_mm": after["outline_mm"],
                "outline_before_mm": before["outline_mm"],
            }

        return self._annotation_op("set_drawing_view_exploded", _set)
