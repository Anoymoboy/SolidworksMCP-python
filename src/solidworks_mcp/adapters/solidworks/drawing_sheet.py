"""Sheet setup, the title block and the drawing's annotations (add-drawing-details, phase C).

Measured live on SOLIDWORKS 2025 (``spikes/drawings/probe_drawing_details.py``;
``com-api-pitfalls.md`` #60):

* ``IDrawingDoc.SetupSheet5(name, paper, format, s1, s2, first_angle,
  format_file, width_m, height_m, "Default", True)``: a standard paper with the
  format code equal to the paper code loads that standard format; a custom
  paper (12) with format 13 (none) takes the width and height; format 12
  with a ``.slddrt`` file takes the file, whose size wins.
  ``ISheet.GetProperties2()`` reads ``[paper, format, s1, s2, first_angle,
  width_m, height_m, ...]``.
* The standard title blocks read the drawing's ``$PRP:`` ``DrawnBy``,
  ``DrawnDate``, ``CheckedBy``, ``EngineeringApproval``, ``CompanyName`` and
  ``Revision``, and the model's ``$PRPSHEET:"Description"`` (the title); the
  drawing number box shows the file name.
* ``IAnnotation.OwnerType`` is 2 for the sheet format's own items (title
  block labels and fields), 1 for a note on the sheet, 0 in a view.

The module has two halves: pure helpers (validation, naming, messages; no
COM, unit-tested directly) and the COM side (the mixin).
"""

from __future__ import annotations

import ntpath
import os
from typing import Any

from . import drawing_views as _dv

#: ``swDwgPaperSizes_e`` by the names the tools take.
PAPER_SIZES = {
    "a": 0,
    "a-portrait": 1,
    "b": 2,
    "c": 3,
    "d": 4,
    "e": 5,
    "a4": 6,
    "a4-portrait": 7,
    "a3": 8,
    "a2": 9,
    "a1": 10,
    "a0": 11,
    "custom": 12,
}
_PAPER_NAMES = {
    0: "A",
    1: "A portrait",
    2: "B",
    3: "C",
    4: "D",
    5: "E",
    6: "A4",
    7: "A4 portrait",
    8: "A3",
    9: "A2",
    10: "A1",
    11: "A0",
    12: "custom",
}
#: ``swDwgTemplates_e``: a custom format file, and no format.
FORMAT_FILE, NO_FORMAT = 12, 13
PROJECTIONS = ("first", "third")
#: Title block fields -> (whose property, its name).
TITLE_FIELDS = {
    "title": ("model", "Description"),
    "drawing_number": ("drawing", "DrawingNo"),
    "drawn_by": ("drawing", "DrawnBy"),
    "date": ("drawing", "DrawnDate"),
    "checked_by": ("drawing", "CheckedBy"),
    "approved_by": ("drawing", "EngineeringApproval"),
    "revision": ("drawing", "Revision"),
    "company": ("drawing", "CompanyName"),
}
#: ``swAnnotationType_e`` -> the name the tools report.
ANNOTATION_TYPES = {
    1: "cosmetic_thread",
    2: "datum_tag",
    3: "datum_target",
    4: "dimension",
    5: "gtol",
    6: "note",
    7: "surface_finish",
    8: "weld_symbol",
    9: "custom_symbol",
    10: "dowel_pin",
    11: "leader",
    12: "block",
    13: "center_mark",
    14: "table",
    15: "centerline",
    16: "datum_origin",
    17: "weld_bead",
    18: "revision_cloud",
}
#: ``swAnnotationOwner_e`` for the sheet format's own items.
OWNER_SHEET_FORMAT = 2
#: Two sheet sizes closer than this (mm) are the same.
SIZE_TOLERANCE_MM = 0.5

# ---- pure helpers ------------------------------------------------------------------


def paper_code(value: Any) -> int:
    """The ``swDwgPaperSizes_e`` code for a paper name.

    Raises:
        ValueError: Naming the sizes.
    """
    word = str(value or "").strip().casefold().replace(" ", "-").replace("_", "-")
    if word in PAPER_SIZES:
        return PAPER_SIZES[word]
    raise ValueError(
        "paper_size must be one of: A4, A4 portrait, A3, A2, A1, A0, A, A portrait, "
        "B, C, D, E or custom (with width_mm and height_mm)."
    )


def sheet_request(
    paper_size: Any,
    width_mm: Any,
    height_mm: Any,
    scale: Any,
    projection: Any,
    format_file: Any,
) -> dict[str, Any]:
    """The checked sheet change: only what was given.

    Raises:
        ValueError: For a bad value, a custom size without both lengths, or
            lengths without a custom size.
    """
    request: dict[str, Any] = {}
    if paper_size is not None:
        request["paper"] = paper_code(paper_size)
    sizes = [v for v in (width_mm, height_mm) if v is not None]
    if request.get("paper") == PAPER_SIZES["custom"]:
        if len(sizes) != 2 or any(
            isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0
            for v in sizes
        ):
            raise ValueError(
                "A custom paper_size needs width_mm and height_mm (positive, mm)."
            )
        request["size_mm"] = [float(width_mm), float(height_mm)]
    elif sizes:
        raise ValueError("width_mm and height_mm go with paper_size 'custom' only.")
    if scale is not None:
        request["scale"] = _dv.parse_scale(scale)
    if projection is not None:
        request["first_angle"] = (
            _dv.choice(projection, PROJECTIONS, "projection") == "first"
        )
    if format_file is not None:
        if not isinstance(format_file, str) or not format_file.lower().endswith(
            ".slddrt"
        ):
            raise ValueError("format_file must be a sheet format file (.slddrt).")
        if request.get("paper") == PAPER_SIZES["custom"]:
            raise ValueError(
                "A format_file sets its own size: leave paper_size 'custom' out."
            )
        request["format_file"] = format_file
    if not request:
        raise ValueError(
            "Give at least one of paper_size, scale, projection or format_file."
        )
    return request


def setup_arguments(
    current: list[float], template_name: str, request: dict[str, Any]
) -> dict[str, Any]:
    """``SetupSheet5``'s arguments: the request over what the sheet has now."""
    paper = request.get("paper", int(current[0]))
    fmt = int(current[1])
    file = template_name if fmt == FORMAT_FILE else ""
    width, height = float(current[5]), float(current[6])
    if "format_file" in request:
        fmt, file = FORMAT_FILE, request["format_file"]
    elif request.get("paper") == PAPER_SIZES["custom"]:
        fmt, file = NO_FORMAT, ""
        if "size_mm" in request:
            width, height = (v / 1000.0 for v in request["size_mm"])
    elif "paper" in request:
        fmt, file = paper, ""  # the standard format for that paper
    s1, s2 = request.get("scale", (float(current[2]), float(current[3])))
    return {
        "paper": paper,
        "format": fmt,
        "s1": s1,
        "s2": s2,
        "first_angle": request.get("first_angle", bool(current[4])),
        "format_file": file,
        "width_m": width,
        "height_m": height,
    }


def sheet_name(value: Any, label: str = "name") -> str:
    """A sheet's name, stripped.

    Raises:
        ValueError: For a blank or non-text name.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            f"{label} must be a sheet's name, e.g. 'Sheet2' (list_sheets)."
        )
    return value.strip()


def new_sheet_request(paper_size: Any, scale: Any, projection: Any) -> dict[str, Any]:
    """What a new sheet differs in from the current one (may be empty).

    Raises:
        ValueError: For a bad value or a custom size.
    """
    request: dict[str, Any] = {}
    if paper_size is not None:
        request["paper"] = paper_code(paper_size)
        if request["paper"] == PAPER_SIZES["custom"]:
            raise ValueError(
                "add_sheet takes a standard paper_size; set a custom size with "
                "update_sheet_format after."
            )
    if scale is not None:
        request["scale"] = _dv.parse_scale(scale)
    if projection is not None:
        request["first_angle"] = (
            _dv.choice(projection, PROJECTIONS, "projection") == "first"
        )
    return request


def new_sheet_arguments(
    current: list[float], request: dict[str, Any]
) -> dict[str, Any]:
    """``NewSheet4``'s arguments: the request over the current sheet."""
    paper = request.get("paper", int(current[0]))
    custom = paper == PAPER_SIZES["custom"]
    s1, s2 = request.get("scale", (float(current[2]), float(current[3])))
    return {
        "paper": paper,
        "format": NO_FORMAT if custom else paper,
        "s1": s1,
        "s2": s2,
        "first_angle": request.get("first_angle", bool(current[4])),
        "width_m": float(current[5]) if custom else 0.0,
        "height_m": float(current[6]) if custom else 0.0,
    }


def match_sheet(name: str, names: list[str]) -> str:
    """The sheet ``name`` as the drawing spells it (case ignored).

    Raises:
        LookupError: Naming the drawing's sheets.
    """
    found = next((n for n in names if n.casefold() == name.casefold()), None)
    if found is None:
        raise LookupError(
            f"No sheet named {name!r} in the drawing; it has: "
            f"{', '.join(names) or 'none'}. Use list_sheets."
        )
    return found


def describe_sheet(props: list[float], template_name: Any) -> dict[str, Any]:
    """A sheet as the tools report it, from ``GetProperties2``."""
    return {
        "paper_size": _PAPER_NAMES.get(int(props[0]), f"code {int(props[0])}"),
        "width_mm": round(float(props[5]) * 1000.0, 1),
        "height_mm": round(float(props[6]) * 1000.0, 1),
        "scale": _dv.scale_text(float(props[2]), float(props[3])),
        "projection": "first" if props[4] else "third",
        "format_file": str(template_name) if template_name else None,
    }


def sheet_mismatches(
    request: dict[str, Any], sheet: dict[str, Any], format_file: str = ""
) -> list[str]:
    """What the sheet does not read back as asked (empty when it does).

    ``format_file`` is the format file the sheet was set up with, asked for or
    kept: only its file name is compared, SOLIDWORKS may spell the folder its
    own way.
    """
    wrong = []
    got_file = sheet["format_file"] or ""
    if (
        format_file
        and ntpath.basename(got_file).casefold()
        != ntpath.basename(format_file).casefold()
    ):
        wrong.append(f"format_file reads {got_file or 'none'}")
    if "paper" in request and "format_file" not in request:
        if (
            PAPER_SIZES.get(sheet["paper_size"].casefold().replace(" ", "-"))
            != request["paper"]
        ):
            wrong.append(f"paper_size reads {sheet['paper_size']}")
    if "size_mm" in request:
        got = [sheet["width_mm"], sheet["height_mm"]]
        if any(
            abs(a - b) > SIZE_TOLERANCE_MM
            for a, b in zip(got, request["size_mm"], strict=True)
        ):
            wrong.append(f"the size reads {got[0]:g} x {got[1]:g} mm")
    if "scale" in request and sheet["scale"] != _dv.scale_text(*request["scale"]):
        wrong.append(f"the scale reads {sheet['scale']}")
    if (
        "first_angle" in request
        and (sheet["projection"] == "first") != request["first_angle"]
    ):
        wrong.append(f"the projection reads {sheet['projection']}")
    return wrong


def title_request(fields: dict[str, Any]) -> dict[str, str]:
    """The title block fields given, as text.

    Raises:
        ValueError: For an unknown field, a value that is not text, or none.
    """
    unknown = sorted(set(fields) - set(TITLE_FIELDS))
    if unknown:
        raise ValueError(
            f"Unknown title block field(s): {', '.join(unknown)}; use "
            f"{', '.join(TITLE_FIELDS)}."
        )
    given = {k: v for k, v in fields.items() if v is not None}
    for key, value in given.items():
        if not isinstance(value, str):
            raise ValueError(f"{key} must be text.")
    if not given:
        raise ValueError(
            f"Give at least one title block field: {', '.join(TITLE_FIELDS)}."
        )
    return given


def link_for(field: str) -> str:
    """The property link a title block note uses for ``field``."""
    owner, prop = TITLE_FIELDS[field]
    return f'$PRPSHEET:"{prop}"' if owner == "model" else f'$PRP:"{prop}"'


def shown_in(field: str, notes: list[tuple[str, str]]) -> list[str]:
    """The text of each sheet note that shows ``field`` (``(linked, text)`` pairs)."""
    link = link_for(field).casefold()
    return [text for linked, text in notes if link in linked.casefold()]


# ---- COM side ---------------------------------------------------------------------


def _sheet(adapter: Any) -> Any:
    from .com_utils import flag

    drawing = _dv._drawing(adapter)
    flag(adapter, drawing, "GetCurrentSheet", "SetupSheet5", "GetFirstView")
    sheet = adapter._attempt(lambda: drawing.GetCurrentSheet(), default=None)
    if sheet is None:
        raise RuntimeError("SOLIDWORKS gave no current sheet for the drawing.")
    flag(adapter, sheet, "GetProperties2", "GetName", "GetTemplateName")
    return sheet


def read_sheet(adapter: Any) -> dict[str, Any]:
    """The current sheet as the tools report it, with its raw properties."""
    sheet = _sheet(adapter)
    props = adapter._attempt(
        lambda: [float(v) for v in sheet.GetProperties2()], default=None
    )
    if not props or len(props) < 7:
        raise RuntimeError("SOLIDWORKS gave no properties for the sheet.")
    template = adapter._attempt(lambda: sheet.GetTemplateName(), default=None)
    return {
        "name": adapter._attempt(lambda: str(sheet.GetName())),
        "props": props,
        "template": template,
        "sheet": describe_sheet(props, template),
    }


def sheet_notes(adapter: Any) -> list[tuple[str, str]]:
    """Every note on the sheet itself (title block included): (linked, shown) text."""
    from .com_utils import flag
    from .io import _sw_type_info

    drawing = _dv._drawing(adapter)
    flag(adapter, drawing, "GetFirstView")
    sheet_view = adapter._attempt(lambda: drawing.GetFirstView(), default=None)
    if sheet_view is None:
        return []
    flag(adapter, sheet_view, "GetFirstNote")
    found: list[tuple[str, str]] = []
    note = adapter._attempt(lambda: sheet_view.GetFirstNote(), default=None)
    while note is not None:
        note = _sw_type_info.flagged(note, "INote")
        flag(adapter, note, "GetText", "GetNext")
        linked = adapter._attempt(lambda n=note: n.PropertyLinkedText, default="") or ""
        text = adapter._attempt(lambda n=note: n.GetText(), default="") or ""
        found.append((str(linked), str(text)))
        note = adapter._attempt(lambda n=note: n.GetNext(), default=None)
    return found


def _property_manager(adapter: Any, doc: Any) -> Any:
    from .io import _sw_type_info

    return _sw_type_info.flagged(
        doc.Extension.CustomPropertyManager(""), "ICustomPropertyManager"
    )


def _referenced_model(adapter: Any) -> tuple[Any, str]:
    """The model the sheet's first view shows, and its title.

    Raises:
        ValueError: When the sheet has no view of a model.
    """
    from .com_utils import flag
    from .io import _sw_type_info

    for name in _dv.names(adapter):
        found = _dv.view(adapter, name)
        ref = adapter._attempt(lambda f=found: f.ReferencedDocument, default=None)
        if ref is not None:
            ref = _sw_type_info.flagged(ref, "IModelDoc2")
            flag(adapter, ref, "GetTitle")
            return ref, str(adapter._attempt(lambda r=ref: r.GetTitle(), default=""))
    raise ValueError(
        "title is the model's Description, but the sheet has no view of a model: "
        "place a view first (create_drawing_view)."
    )


def walk_annotations(adapter: Any) -> list[dict[str, Any]]:
    """Every annotation on the sheet and in each view, the sheet format's own marked."""
    from .com_utils import flag
    from .io import _sw_type_info

    drawing = _dv._drawing(adapter)
    flag(adapter, drawing, "GetFirstView")
    items: list[dict[str, Any]] = []
    current = adapter._attempt(lambda: drawing.GetFirstView(), default=None)
    while current is not None:
        current = _sw_type_info.flagged(current, "IView")
        flag(adapter, current, "GetName2", "GetFirstAnnotation3", "GetNextView")
        view_name = str(adapter._attempt(lambda c=current: c.GetName2(), default=""))
        ann = adapter._attempt(lambda c=current: c.GetFirstAnnotation3(), default=None)
        while ann is not None:
            ann = _sw_type_info.flagged(ann, "IAnnotation")
            flag(
                adapter,
                ann,
                "GetType",
                "GetName",
                "GetNext3",
                "GetSpecificAnnotation",
                "IsDangling",
            )
            kind = adapter._attempt(lambda a=ann: int(a.GetType()), default=None)
            text = None
            if kind == 6:
                note = _sw_type_info.flagged(
                    adapter._attempt(
                        lambda a=ann: a.GetSpecificAnnotation(), default=None
                    ),
                    "INote",
                )
                flag(adapter, note, "GetText")
                text = adapter._attempt(lambda n=note: str(n.GetText()), default=None)
            items.append(
                {
                    "view": view_name,
                    "type": ANNOTATION_TYPES.get(kind, f"type {kind}"),
                    "name": adapter._attempt(
                        lambda a=ann: str(a.GetName()), default=None
                    ),
                    "text": text,
                    "dangling": bool(
                        adapter._attempt(lambda a=ann: a.IsDangling(), default=False)
                    ),
                    "sheet_format": adapter._attempt(
                        lambda a=ann: int(a.OwnerType), default=None
                    )
                    == OWNER_SHEET_FORMAT,
                }
            )
            ann = adapter._attempt(lambda a=ann: a.GetNext3(), default=None)
        current = adapter._attempt(lambda c=current: c.GetNextView(), default=None)
    return items


def summarize_annotations(items: list[dict[str, Any]]) -> dict[str, Any]:
    """The annotations an agent placed (the sheet format's own counted apart)."""
    placed = [
        {k: v for k, v in i.items() if k != "sheet_format"}
        for i in items
        if not i["sheet_format"]
    ]
    by_type: dict[str, int] = {}
    per_view: dict[str, int] = {}
    for item in placed:
        by_type[item["type"]] = by_type.get(item["type"], 0) + 1
        per_view[item["view"]] = per_view.get(item["view"], 0) + 1
    return {
        "annotations": placed,
        "count": len(placed),
        "by_type": by_type,
        "per_view": per_view,
        "dangling": sum(1 for i in placed if i["dangling"]),
        "sheet_format_items": len(items) - len(placed),
    }


def _strings(values: list[str]) -> Any:
    """A ``VT_ARRAY | VT_BSTR`` VARIANT (a plain list is refused)."""
    import pythoncom
    from win32com.client import VARIANT

    return VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_BSTR, list(values))


def sheet_names(adapter: Any) -> list[str]:
    """The drawing's sheet names, in tree order."""
    from .com_utils import flag

    drawing = _dv._drawing(adapter)
    flag(adapter, drawing, "GetSheetNames")
    return [
        str(n)
        for n in adapter._attempt(lambda: drawing.GetSheetNames(), default=None) or []
    ]


#: Why a scale set on an empty sheet does not last.
EMPTY_SHEET_SCALE = (
    "The sheet has no views yet: SOLIDWORKS rescales a sheet when its first "
    "view is placed, so this scale will not last. Place the views, then set "
    "the scale again."
)


def sheet_has_views(adapter: Any) -> bool:
    """Whether the current sheet shows any drawing view."""
    from .com_utils import flag

    sheet = _sheet(adapter)
    flag(adapter, sheet, "GetViews")
    return bool(adapter._attempt(lambda: sheet.GetViews(), default=None))


def list_all(adapter: Any) -> dict[str, Any]:
    """Every sheet described, its views, and the current one."""
    from .com_utils import flag
    from .io import _sw_type_info

    drawing = _dv._drawing(adapter)
    flag(adapter, drawing, "Sheet")
    current = adapter._attempt(lambda: str(_sheet(adapter).GetName()), default=None)
    sheets = []
    for name in sheet_names(adapter):
        sheet = adapter._attempt(lambda n=name: drawing.Sheet(n), default=None)
        entry: dict[str, Any] = {"name": name, "current": name == current}
        if sheet is not None:
            sheet = _sw_type_info.flagged(sheet, "ISheet")
            flag(adapter, sheet, "GetProperties2", "GetTemplateName", "GetViews")
            props = adapter._attempt(
                lambda s=sheet: [float(v) for v in s.GetProperties2()], default=None
            )
            if props and len(props) >= 7:
                template = adapter._attempt(lambda s=sheet: s.GetTemplateName())
                entry.update(describe_sheet(props, template))
            views = []
            for view in (
                adapter._attempt(lambda s=sheet: s.GetViews(), default=None) or []
            ):
                view = _sw_type_info.flagged(view, "IView")
                flag(adapter, view, "GetName2")
                views.append(
                    str(adapter._attempt(lambda v=view: v.GetName2(), default=""))
                )
            entry["views"] = views
        sheets.append(entry)
    return {"sheets": sheets, "current": current, "count": len(sheets)}


class SolidWorksDrawingSheetMixin:
    """Sheet size, scale, projection and format; the title block; the annotations."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _sheet_op(self, operation: str, fn: Any) -> Any:
        return _dv.SolidWorksDrawingViewsMixin._drawing_op(self, operation, fn)

    async def update_sheet_format(
        self,
        paper_size: str | None = None,
        width_mm: float | None = None,
        height_mm: float | None = None,
        scale: Any = None,
        projection: str | None = None,
        format_file: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.update_sheet_format``."""
        from .simulation import _invalid

        try:
            request = sheet_request(
                paper_size, width_mm, height_mm, scale, projection, format_file
            )
        except ValueError as exc:
            return _invalid(str(exc))

        def _update() -> dict[str, Any]:
            if "format_file" in request and not os.path.isfile(request["format_file"]):
                raise ValueError(
                    f"Sheet format file not found: {request['format_file']}"
                )
            before = read_sheet(self)
            args = setup_arguments(before["props"], before["template"] or "", request)
            drawing = _dv._drawing(self)
            from .com_utils import flag

            flag(self, drawing, "SetupSheet5")
            done = self._attempt(
                lambda: drawing.SetupSheet5(
                    before["name"],
                    args["paper"],
                    args["format"],
                    args["s1"],
                    args["s2"],
                    args["first_angle"],
                    args["format_file"],
                    args["width_m"],
                    args["height_m"],
                    "Default",
                    True,
                ),
                default=False,
            )
            after = read_sheet(self)["sheet"]
            wrong = sheet_mismatches(request, after, args["format_file"])
            if not done or wrong:
                raise RuntimeError(
                    "SOLIDWORKS did not set the sheet as asked"
                    + (f": {'; '.join(wrong)}" if wrong else " (SetupSheet5 refused)")
                    + "."
                )
            result = {**after, "previous": before["sheet"]}
            if "scale" in request and not sheet_has_views(self):
                result["warning"] = EMPTY_SHEET_SCALE
            return result

        return self._sheet_op("update_sheet_format", _update)

    async def list_sheets(self) -> Any:
        """See ``SolidWorksAdapter.list_sheets``."""
        return self._sheet_op("list_sheets", lambda: list_all(self))

    async def add_sheet(
        self,
        name: str | None = None,
        paper_size: str | None = None,
        scale: Any = None,
        projection: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_sheet``."""
        from .simulation import _invalid

        try:
            wanted = None if name is None else sheet_name(name)
            request = new_sheet_request(paper_size, scale, projection)
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            from .com_utils import flag

            before = sheet_names(self)
            if wanted and any(n.casefold() == wanted.casefold() for n in before):
                raise ValueError(
                    f"The drawing already has a sheet named {wanted!r}: pick another "
                    "name."
                )
            args = new_sheet_arguments(read_sheet(self)["props"], request)
            drawing = _dv._drawing(self)
            flag(self, drawing, "NewSheet4", "ActivateSheet")
            done = self._attempt(
                lambda: drawing.NewSheet4(
                    wanted or "",
                    args["paper"],
                    args["format"],
                    args["s1"],
                    args["s2"],
                    args["first_angle"],
                    "",
                    args["width_m"],
                    args["height_m"],
                    "Default",
                    0.0,
                    0.0,
                    0.0,
                    0.0,
                    0,
                    0,
                ),  # fmt: skip
                default=False,
            )
            added = [n for n in sheet_names(self) if n not in before]
            if not done or len(added) != 1:
                raise RuntimeError(
                    "SOLIDWORKS did not add the sheet (NewSheet4 refused)."
                )
            self._attempt(lambda: drawing.ActivateSheet(added[0]))
            listed = list_all(self)
            sheet = next(s for s in listed["sheets"] if s["name"] == added[0])
            return {"sheet": sheet, **listed}

        return self._sheet_op("add_sheet", _add)

    async def activate_sheet(self, name: str) -> Any:
        """See ``SolidWorksAdapter.activate_sheet``."""
        from .simulation import _invalid

        try:
            wanted = sheet_name(name)
        except ValueError as exc:
            return _invalid(str(exc))

        def _activate() -> dict[str, Any]:
            from .com_utils import flag

            found = match_sheet(wanted, sheet_names(self))
            drawing = _dv._drawing(self)
            flag(self, drawing, "ActivateSheet")
            if not self._attempt(lambda: drawing.ActivateSheet(found), default=False):
                raise RuntimeError(f"SOLIDWORKS did not activate sheet {found!r}.")
            listed = list_all(self)
            if listed["current"] != found:
                raise RuntimeError(f"SOLIDWORKS did not activate sheet {found!r}.")
            return listed

        return self._sheet_op("activate_sheet", _activate)

    async def rename_sheet(self, name: str, new_name: str) -> Any:
        """See ``SolidWorksAdapter.rename_sheet``."""
        from .simulation import _invalid

        try:
            wanted = sheet_name(name)
            target = sheet_name(new_name, "new_name")
        except ValueError as exc:
            return _invalid(str(exc))

        def _rename() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info

            names = sheet_names(self)
            found = match_sheet(wanted, names)
            if any(n.casefold() == target.casefold() for n in names if n != found):
                raise ValueError(
                    f"The drawing already has a sheet named {target!r}: pick another "
                    "name."
                )
            drawing = _dv._drawing(self)
            flag(self, drawing, "Sheet")
            sheet = self._attempt(lambda: drawing.Sheet(found))
            if sheet is None:
                raise RuntimeError(f"SOLIDWORKS gave no sheet {found!r}.")
            sheet = _sw_type_info.flagged(sheet, "ISheet")
            flag(self, sheet, "SetName")
            self._attempt(lambda: sheet.SetName(target))
            listed = list_all(self)
            if target not in [s["name"] for s in listed["sheets"]]:
                raise RuntimeError(
                    f"SOLIDWORKS did not rename sheet {found!r} to {target!r}."
                )
            return {"renamed": found, "name": target, **listed}

        return self._sheet_op("rename_sheet", _rename)

    async def reorder_sheets(self, order: list[str]) -> Any:
        """See ``SolidWorksAdapter.reorder_sheets``."""
        from .simulation import _invalid

        if not isinstance(order, (list, tuple)) or not order:
            return _invalid("order must list the drawing's sheet names, first first.")
        try:
            wanted = [sheet_name(n, "order") for n in order]
        except ValueError as exc:
            return _invalid(str(exc))

        def _reorder() -> dict[str, Any]:
            from .com_utils import flag

            names = sheet_names(self)
            matched = [match_sheet(n, names) for n in wanted]
            if sorted(matched) != sorted(names) or len(set(matched)) != len(matched):
                raise ValueError(
                    "order must name every sheet once; the drawing has: "
                    f"{', '.join(names)}."
                )
            drawing = _dv._drawing(self)
            flag(self, drawing, "ReorderSheets")
            done = self._attempt(lambda: drawing.ReorderSheets(_strings(matched)))
            got = sheet_names(self)
            if got != matched:
                raise RuntimeError(
                    f"SOLIDWORKS did not reorder the sheets (ReorderSheets {done}): "
                    f"they are {', '.join(got)}."
                )
            return list_all(self)

        return self._sheet_op("reorder_sheets", _reorder)

    async def delete_sheet(self, name: str) -> Any:
        """See ``SolidWorksAdapter.delete_sheet``."""
        from .simulation import _invalid

        try:
            wanted = sheet_name(name)
        except ValueError as exc:
            return _invalid(str(exc))

        def _delete() -> dict[str, Any]:
            from .com_utils import flag

            names = sheet_names(self)
            found = match_sheet(wanted, names)
            if len(names) < 2:
                raise ValueError(
                    "A drawing keeps at least one sheet: add another before deleting "
                    f"{found!r}."
                )
            before = list_all(self)
            views = next(s for s in before["sheets"] if s["name"] == found).get("views")
            model = _dv._model(self)
            flag(self, model.Extension, "SelectByID2", "DeleteSelection2")
            self._attempt(lambda: model.ClearSelection2(True))
            if not self._attempt(
                lambda: model.Extension.SelectByID2(
                    found, "SHEET", 0, 0, 0, False, 0, _dv._null(), 0
                ),
                default=False,
            ):
                raise RuntimeError(f"SOLIDWORKS did not select sheet {found!r}.")
            self._attempt(lambda: model.Extension.DeleteSelection2(0))
            self._attempt(lambda: model.ClearSelection2(True))
            listed = list_all(self)
            if any(s["name"] == found for s in listed["sheets"]):
                raise RuntimeError(f"SOLIDWORKS did not delete sheet {found!r}.")
            return {"deleted": found, "views_removed": views or [], **listed}

        return self._sheet_op("delete_sheet", _delete)

    async def update_title_block(self, fields: dict[str, Any]) -> Any:
        """See ``SolidWorksAdapter.update_title_block``."""
        from .documentation import _read_custom_property
        from .simulation import _invalid

        try:
            given = title_request(fields)
        except ValueError as exc:
            return _invalid(str(exc))

        def _update() -> dict[str, Any]:
            model_doc, model_title = (None, None)
            if "title" in given:
                model_doc, model_title = _referenced_model(self)
            drawing_cpm = _property_manager(self, _dv._model(self))
            model_cpm = (
                None if model_doc is None else _property_manager(self, model_doc)
            )
            written: dict[str, Any] = {}
            for field, value in given.items():
                owner, prop = TITLE_FIELDS[field]
                manager = model_cpm if owner == "model" else drawing_cpm
                self._attempt(lambda m=manager, p=prop, v=value: m.Add3(p, 30, v, 2))
                stored, _ = _read_custom_property(self, manager, prop)
                if stored != value:
                    raise RuntimeError(
                        f"{field} reads back {stored!r}, not {value!r} (property {prop!r})."
                    )
                written[field] = {"property": prop, "on": owner, "value": stored}
            model = _dv._model(self)
            from .com_utils import flag

            flag(self, model, "EditRebuild3")
            self._attempt(lambda: model.EditRebuild3())
            notes = sheet_notes(self)
            for field, entry in written.items():
                entry["shown"] = shown_in(field, notes)
            return {
                "fields": written,
                "model_changed": model_title,
                "not_shown": [f for f, e in written.items() if not e["shown"]],
            }

        return self._sheet_op("update_title_block", _update)

    async def analyze_drawing_annotations(self) -> Any:
        """See ``SolidWorksAdapter.analyze_drawing_annotations``."""

        def _analyze() -> dict[str, Any]:
            return summarize_annotations(walk_annotations(self))

        return self._sheet_op("analyze_drawing_annotations", _analyze)
