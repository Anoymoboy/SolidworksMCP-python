"""Is the drawing complete? (add-drawing-details, phase D).

``validate_drawing_completeness`` reads the drawing back with the same calls
as the analysis tools (views, their dimensions, the sheet, the title block
notes) and the referenced model's own dimensions, and returns findings an
agent can fix, each naming the tool that fixes it:

* ``no_views``: the sheet has no view;
* ``view_without_dimensions``: a model, projected or section view with no
  dimension (pictorial and detail views are left out: they are not
  dimensioned, and a detail view's edges cannot be picked);
* ``view_off_sheet``: a view's geometry (its model box on the sheet; outlines
  grow with section lines and their margin changes with scale) runs past the
  sheet's edge;
* ``empty_title_field``: a title block field the sheet's format shows is
  empty;
* ``model_dimension_not_shown``: a dimension of the model whose size no
  drawing dimension shows, by name or by value in the same units
  (``insert_model_dimensions`` falls back to auto-dimensions on SOLIDWORKS
  2025, which carry their own names). A 30 degree angle does not show a 30 mm
  length, and a value whose units are not known shows nothing.

The rules are a pure function (``findings``) both the real adapter and the
mock feed.
"""

from __future__ import annotations

from typing import Any

from . import drawing_dimensions as _dd
from . import drawing_sheet as _ds
from . import drawing_views as _dv

#: Views that are not dimensioned.
_PICTORIAL = ("*isometric", "*trimetric", "*dimetric")
#: How far (mm) a view may run past the sheet's edge before it counts.
EDGE_TOLERANCE_MM = 0.5
#: Two dimension values closer than this show the same size.
VALUE_TOLERANCE = 0.01

# ---- pure rules --------------------------------------------------------------------


def _wants_dimensions(view: dict[str, Any]) -> bool:
    orientation = str(view.get("orientation") or "").casefold()
    return view["type"] in (
        "model",
        "projected",
        "section",
        "standard",
        "auxiliary",
    ) and (orientation not in _PICTORIAL)


def _off_sheet(box: list[float], width: float, height: float) -> bool:
    t = EDGE_TOLERANCE_MM
    return box[0] < -t or box[1] < -t or box[2] > width + t or box[3] > height + t


def _shown(model_dim: dict[str, Any], dims: list[dict[str, Any]]) -> bool:
    name = str(model_dim["name"]).casefold()
    value, units = model_dim.get("value"), model_dim.get("units")
    for dim in dims:
        if str(dim.get("name") or "").casefold() == name:
            return True
        if value is None or dim.get("value") is None or units is None:
            continue
        if dim.get("units") == units:
            if abs(float(dim["value"]) - float(value)) <= VALUE_TOLERANCE:
                return True
    return False


def _size(dim: dict[str, Any]) -> str:
    units = dim.get("units") or "units unknown"
    return f"{dim.get('value')} {units}"


def findings(
    views: list[dict[str, Any]],
    dims: list[dict[str, Any]],
    sheet: dict[str, Any],
    notes: list[tuple[str, str]],
    model_dims: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """What the drawing lacks, each finding naming the tool that fixes it.

    Args:
        views: Each view's ``name``, ``type``, ``orientation`` and ``box``
            (its geometry on the sheet, mm).
        dims: The drawing's dimensions as ``analyze_drawing_dimensions``
            describes them.
        sheet: The sheet as ``update_sheet_format`` describes it.
        notes: The sheet's notes as (linked text, shown text).
        model_dims: The model's dimensions: ``name``, ``value`` and ``units``
            (``mm``, ``deg``, or None when not known).
    """
    found: list[dict[str, Any]] = []
    if not views:
        found.append(
            {
                "code": "no_views",
                "message": "The sheet has no views: place one with create_drawing_view.",
            }
        )
    per_view: dict[str, int] = {}
    for dim in dims:
        per_view[dim["view"]] = per_view.get(dim["view"], 0) + 1
    for view in views:
        if _wants_dimensions(view) and not per_view.get(view["name"]):
            found.append(
                {
                    "code": "view_without_dimensions",
                    "view": view["name"],
                    "message": f"View {view['name']!r} ({view['type']}) has no "
                    "dimensions: add_dimension or auto_dimension_view.",
                }
            )
        box = view.get("box")
        if box and _off_sheet(box, sheet["width_mm"], sheet["height_mm"]):
            found.append(
                {
                    "code": "view_off_sheet",
                    "view": view["name"],
                    "message": f"View {view['name']!r} runs off the "
                    f"{sheet['width_mm']:g} x {sheet['height_mm']:g} mm sheet "
                    f"(its geometry spans {[round(v, 1) for v in box]} mm): place it "
                    "with position_mm, or use a smaller scale or bigger paper "
                    "(update_sheet_format).",
                }
            )
    for field in _ds.TITLE_FIELDS:
        texts = _ds.shown_in(field, notes)
        if texts and not any(t.strip() for t in texts):
            found.append(
                {
                    "code": "empty_title_field",
                    "field": field,
                    "message": f"The title block's {field} is empty: update_title_block.",
                }
            )
    for model_dim in model_dims:
        if not _shown(model_dim, dims):
            found.append(
                {
                    "code": "model_dimension_not_shown",
                    "dimension": model_dim["name"],
                    "message": f"The model's {model_dim['name']} "
                    f"({_size(model_dim)}) appears in no view: dimension it "
                    "where a view shows it (add_dimension, auto_dimension_view) or "
                    "add a view that shows it (create_projected_view).",
                }
            )
    return found


def report(found: list[dict[str, Any]], checked: dict[str, int]) -> dict[str, Any]:
    """The completeness reply."""
    codes: dict[str, int] = {}
    for item in found:
        codes[item["code"]] = codes.get(item["code"], 0) + 1
    return {
        "complete": not found,
        "findings": found,
        "by_code": codes,
        "checked": checked,
    }


# ---- COM side ---------------------------------------------------------------------


def model_dimensions(adapter: Any, doc: Any) -> list[dict[str, Any]]:
    """A model's dimensions: ``name`` without the document, ``value`` and its ``units``."""
    from .com_utils import flag
    from .documentation import _strip_document_suffix
    from .io import _sw_type_info

    flag(adapter, doc, "FirstFeature")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    feature = adapter._attempt(lambda: doc.FirstFeature(), default=None)
    while feature is not None:
        feat = _sw_type_info.flagged(feature, "IFeature")
        flag(
            adapter,
            feat,
            "GetFirstDisplayDimension",
            "GetNextDisplayDimension",
            "GetNextFeature",
        )
        display = adapter._attempt(
            lambda f=feat: f.GetFirstDisplayDimension(), default=None
        )
        while display is not None:
            raw = _dd.read_dimension(adapter, display)
            name = _strip_document_suffix(raw["full_name"])
            if name and name not in seen:
                seen.add(name)
                out.append(
                    {
                        "name": name,
                        "value": raw["value"],
                        "units": _dd.units_of(raw["type"]),
                    }
                )
            display = adapter._attempt(
                lambda f=feat, d=display: f.GetNextDisplayDimension(d), default=None
            )
        feature = adapter._attempt(lambda f=feat: f.GetNextFeature(), default=None)
    return out


class SolidWorksDrawingInspectMixin:
    """The completeness check over the drawing's views, dimensions and title block."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def validate_drawing_completeness(self) -> Any:
        """See ``SolidWorksAdapter.validate_drawing_completeness``."""

        def _validate() -> dict[str, Any]:
            views: list[dict[str, Any]] = []
            dims: list[dict[str, Any]] = []
            model_dims: list[dict[str, Any]] = []
            models_seen: set[str] = set()
            for name in _dv.names(self):
                found = _dv.view(self, name)
                info = _dv.read(self, found)
                box = None
                if info["type"] != "detail" and info["outline_mm"]:
                    xform = self._attempt(
                        lambda f=found: _dv.transform(self, f), default=None
                    )
                    if xform is not None:
                        box = _dd.geometry_box(self, found, info, xform)
                views.append({**info, "box": box})
                dims.extend(_dd.view_dimensions(self, found, name))
                ref = self._attempt(lambda f=found: f.ReferencedDocument, default=None)
                model = str(info.get("model") or "")
                if ref is not None and model not in models_seen:
                    models_seen.add(model)
                    model_dims.extend(model_dimensions(self, ref))
            sheet = _ds.read_sheet(self)["sheet"]
            notes = _ds.sheet_notes(self)
            found_items = findings(views, dims, sheet, notes, model_dims)
            return report(
                found_items,
                {
                    "views": len(views),
                    "dimensions": len(dims),
                    "title_fields": sum(
                        1 for f in _ds.TITLE_FIELDS if _ds.shown_in(f, notes)
                    ),
                    "model_dimensions": len(model_dims),
                },
            )

        return _dv.SolidWorksDrawingViewsMixin._drawing_op(
            self, "validate_drawing_completeness", _validate
        )
