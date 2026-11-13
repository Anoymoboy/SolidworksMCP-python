"""Weldment cut lists: folders in the part, and the cut list table on a drawing.

Call sequences come from ``spikes/weldments/probe_cut_list.py`` on SOLIDWORKS
2025 (``openspec/changes/archive/2026-11-13-add-weldments/design.md`` D9):

- The Solid Bodies folder's ``IBodyFolder`` sets automatic cut list
  (``SetAutomaticCutList``) and automatic update (``SetAutomaticUpdate``);
  ``UpdateCutList`` re-sorts the bodies.
- A cut list folder is an ``IFeature`` of type ``CutListFolder``: ``Name``
  renames it, ``ExcludeFromCutList`` leaves it out of the drawing's table,
  and its ``CustomPropertyManager.Add3(name, 30, value, 2)`` sets a property
  (30 is text; 2 replaces an existing value). A folder property becomes a
  column when the table has no template.
- ``IView.InsertWeldmentTable(use_anchor, x, y, anchor, configuration,
  template)`` returns ``None`` unless ``configuration`` is empty (the
  view's own); a named configuration, even the view's, refuses. With the
  install's ``cut list.sldwldtbt`` the columns are ITEM NO., QTY.,
  DESCRIPTION and LENGTH; with no template, every cut list property.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from typing import Any, cast

from ..base import AdapterResult, AdapterResultStatus
from . import dimension_layout as _layout
from .documentation import _read_cut_list
from .drawing_standard import _SW_BOM_ANCHOR_BOTTOM_LEFT, _grow
from .io import _resolve_drawing_view, _sw_type_info, _view_names
from .weldments import _flag, member_lengths

CUT_LIST_TEMPLATE = "cut list.sldwldtbt"
# swUserPreferenceStringValue_e slots that hold the install's table template
# folder (lang\english) on SW 2025; the first that has the template wins.
TEMPLATE_FOLDER_PREFS = (33, 34, 35, 22)
# swCustomInfoType_e.swCustomInfoText, swCustomPropertyAddOption_e
# .swCustomPropertyReplaceValue.
_TEXT_PROPERTY = 30
_REPLACE_VALUE = 2
NO_CUT_LIST = (
    "The active part has no cut list; cut lists belong to weldment and sheet "
    "metal parts"
)


def _error(message: str) -> AdapterResult[Any]:
    return AdapterResult(status=AdapterResultStatus.ERROR, error=message)


def check_cut_list_changes(
    folder: str | None,
    rename_to: str | None,
    properties: dict[str, str] | None,
    exclude: bool | None,
) -> str | None:
    """Why the folder edits cannot be made, or ``None`` when they can."""
    edits = rename_to is not None or bool(properties) or exclude is not None
    if edits and not folder:
        return "rename_to, properties and exclude need the folder to change"
    if rename_to is not None and not rename_to.strip():
        return "rename_to must not be empty"
    for name in properties or {}:
        if not str(name).strip():
            return "property names must not be empty"
    return None


def match_folder(names: list[str], folder: str) -> int | str:
    """The index of ``folder`` in ``names`` (exact, then any case), or an error."""
    if folder in names:
        return names.index(folder)
    lowered = [name.lower() for name in names]
    if folder.lower() in lowered:
        return lowered.index(folder.lower())
    return (
        f"No cut list folder named {folder!r}. Folders: "
        f"{', '.join(repr(n) for n in names) or 'none'}"
    )


def find_template(folders: list[str], exists: Callable[[str], bool]) -> str:
    """The first ``cut list.sldwldtbt`` in ``folders``, else ``""``."""
    for folder in folders:
        for candidate in str(folder or "").split(";"):
            if candidate:
                path = os.path.join(candidate, CUT_LIST_TEMPLATE)
                if exists(path):
                    return path
    return ""


def folder_summary(
    cut_list: dict[str, Any], excluded: bool, with_properties: bool = False
) -> dict[str, Any]:
    """One folder as manage_cut_list reports it; ``properties`` on request."""
    member = member_lengths([cut_list])[0]
    summary = {
        "name": cut_list.get("name"),
        "body_count": cut_list.get("body_count"),
        "excluded": excluded,
        "quantity": member["quantity"],
        "length_mm": member["length_mm"],
        "description": member["description"],
    }
    if with_properties:
        summary["properties"] = {
            name: (prop or {}).get("resolved")
            for name, prop in (cut_list.get("properties") or {}).items()
        }
    return summary


def table_cells(table: Any) -> tuple[list[str], list[list[str]]]:
    """A table's header row and body rows, as text."""
    t = _sw_type_info.flagged(table, "ITableAnnotation")
    rows, cols = int(t.RowCount or 0), int(t.ColumnCount or 0)
    cells = [[str(t.Text(r, c) or "") for c in range(cols)] for r in range(rows)]
    return (cells[0] if cells else []), cells[1:]


class SolidWorksWeldmentCutListMixin:
    """Cut list operations for :class:`PyWin32Adapter`."""

    currentModel: Any
    swApp: Any
    _attempt: Any

    def _cl_folders(self) -> tuple[Any, list[Any]]:
        """The Solid Bodies ``IBodyFolder`` and its cut list folder features."""
        model = _flag(self.currentModel, "FirstFeature")
        feature = model.FirstFeature()
        body_folder, folders = None, []
        while feature is not None:
            feature = _sw_type_info.flagged(feature, "IFeature")
            if feature.GetTypeName2() == "SolidBodyFolder":
                body_folder = _sw_type_info.flagged(
                    feature.GetSpecificFeature2(), "IBodyFolder"
                )
                sub = feature.GetFirstSubFeature()
                while sub is not None:
                    sub = _sw_type_info.flagged(sub, "IFeature")
                    if sub.GetTypeName2() == "CutListFolder":
                        folders.append(sub)
                    sub = sub.GetNextSubFeature()
            feature = feature.GetNextFeature()
        if body_folder is None or not folders:
            raise LookupError(NO_CUT_LIST)
        return body_folder, folders

    def _cl_edit_folder(
        self,
        folder: Any,
        names: list[str],
        rename_to: str | None,
        properties: dict[str, str] | None,
        exclude: bool | None,
    ) -> list[str]:
        """Apply the edits to one folder; what changed."""
        changes = []
        if rename_to is not None and rename_to != folder.Name:
            if rename_to.lower() in (n.lower() for n in names):
                raise ValueError(
                    f"A cut list folder named {rename_to!r} already exists"
                )
            old = folder.Name
            folder.Name = rename_to
            if folder.Name != rename_to:
                raise RuntimeError(
                    f"SOLIDWORKS kept the name {folder.Name!r}; rename refused"
                )
            changes.append(f"renamed {old!r} to {rename_to!r}")
        if properties:
            manager = _sw_type_info.flagged(
                folder.CustomPropertyManager, "ICustomPropertyManager"
            )
            for name, value in properties.items():
                code = manager.Add3(name, _TEXT_PROPERTY, str(value), _REPLACE_VALUE)
                if code not in (0, None):
                    raise RuntimeError(
                        f"Setting property {name!r} on {folder.Name!r} failed "
                        f"(Add3 returned {code})"
                    )
                changes.append(f"set {name} = {value!r}")
        if exclude is not None:
            folder.ExcludeFromCutList = bool(exclude)
            if bool(folder.ExcludeFromCutList) != bool(exclude):
                raise RuntimeError(
                    f"SOLIDWORKS did not change the exclusion of {folder.Name!r}"
                )
            changes.append(f"{'excluded' if exclude else 'included'} {folder.Name!r}")
        return changes

    async def manage_cut_list(
        self,
        folder: str | None = None,
        rename_to: str | None = None,
        properties: dict[str, str] | None = None,
        exclude: bool | None = None,
        automatic: bool | None = None,
        automatic_update: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Update the cut list and change its settings or one folder.

        Args:
            folder: The folder to change, by name (any case).
            rename_to: Its new name.
            properties: Text properties to set on it, name to value.
            exclude: Leave it out of (``True``) or put it back in the
                drawing's cut list table.
            automatic: Automatic cut list on or off.
            automatic_update: Automatic cut list update on or off.

        Returns:
            AdapterResult[dict[str, Any]]: ``automatic``,
            ``automatic_update``, ``updated``, ``changes``, ``folder`` (the
            changed folder with its ``properties``, or ``None``) and every
            ``folders`` entry after the update.
        """
        guard = self._require_doc_type({1}, "manage_cut_list")  # type: ignore[attr-defined]
        if guard is not None:
            return cast("AdapterResult[dict[str, Any]]", guard)
        problem = check_cut_list_changes(folder, rename_to, properties, exclude)
        if problem:
            return _error(problem)

        def _manage() -> dict[str, Any]:
            body_folder, folders = self._cl_folders()
            changes: list[str] = []
            edited: str | None = None
            if automatic is not None:
                body_folder.SetAutomaticCutList(bool(automatic))
                changes.append(f"automatic cut list {'on' if automatic else 'off'}")
            if automatic_update is not None:
                body_folder.SetAutomaticUpdate(bool(automatic_update))
                changes.append(
                    f"automatic update {'on' if automatic_update else 'off'}"
                )
            if folder:
                names = [str(f.Name) for f in folders]
                index = match_folder(names, folder)
                if isinstance(index, str):
                    raise LookupError(index)
                changes += self._cl_edit_folder(
                    folders[index], names, rename_to, properties, exclude
                )
                edited = str(folders[index].Name)
            updated = bool(
                self._attempt(lambda: body_folder.UpdateCutList(), default=False)
            )
            # Setting ExcludeFromCutList leaves the folder's bodies selected.
            model = _flag(self.currentModel, "ClearSelection2")
            self._attempt(lambda: model.ClearSelection2(True))
            body_folder, folders = self._cl_folders()
            summaries = [
                folder_summary(
                    _read_cut_list(self, f),
                    bool(f.ExcludeFromCutList),
                    with_properties=str(f.Name) == edited,
                )
                for f in folders
            ]
            return {
                "automatic": bool(body_folder.GetAutomaticCutList()),
                "automatic_update": bool(body_folder.GetAutomaticUpdate()),
                "updated": updated,
                "changes": changes,
                "folder": next((s for s in summaries if "properties" in s), None),
                "folders": [
                    {k: v for k, v in s.items() if k != "properties"} for s in summaries
                ],
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("manage_cut_list", _manage),  # type: ignore[attr-defined]
        )

    def _cl_default_template(self) -> str:
        app = _flag(self.swApp, "GetUserPreferenceStringValue")
        folders = [
            str(
                self._attempt(
                    lambda p=pref: app.GetUserPreferenceStringValue(p), default=""
                )
                or ""
            )
            for pref in TEMPLATE_FOLDER_PREFS
        ]
        return find_template(folders, os.path.exists)

    async def insert_weldment_cut_list(
        self,
        view_name: str,
        template_path: str | None = None,
        x_mm: float | None = None,
        y_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Insert the weldment cut list table for a drawing view.

        With no position the table snaps to the sheet format's anchor and is
        slid back onto the sheet if it runs off it, as ``insert_bom_table``.

        Args:
            view_name: A view of a weldment part on the active drawing.
            template_path: A ``.sldwldtbt`` table template; by default the
                install's ``cut list.sldwldtbt``.
            x_mm: Optional table position on the sheet.
            y_mm: Optional table position on the sheet.

        Returns:
            AdapterResult[dict[str, Any]]: ``view``, ``template``,
            ``row_count`` (body rows), ``columns``, ``rows``,
            ``table_box_mm`` and ``moved_onto_sheet``.
        """
        guard = self._require_drawing()  # type: ignore[attr-defined]
        if guard is not None:
            return cast("AdapterResult[dict[str, Any]]", guard)
        if template_path and not template_path.lower().endswith(".sldwldtbt"):
            return _error("template_path must be a .sldwldtbt table template")

        def _insert() -> dict[str, Any]:
            drawing = _sw_type_info.flagged(self.currentModel, "IDrawingDoc")
            view = _resolve_drawing_view(self, drawing, view_name)
            if view is None:
                raise LookupError(
                    f"No view named {view_name!r}. Views: "
                    f"{', '.join(_view_names(self, drawing)) or 'none'}"
                )
            view = _sw_type_info.flagged(view, "IView")
            template = template_path or self._cl_default_template()
            if template_path and not os.path.exists(template_path):
                raise FileNotFoundError(
                    f"The table template {template_path!r} does not exist"
                )
            use_anchor = x_mm is None or y_mm is None
            table = view.InsertWeldmentTable(
                use_anchor,
                (x_mm or 0.0) / 1000.0,
                (y_mm or 0.0) / 1000.0,
                _SW_BOM_ANCHOR_BOTTOM_LEFT,
                "",
                template,
            )
            if table is None:
                raise RuntimeError(
                    f"InsertWeldmentTable returned nothing for view "
                    f"{view_name!r}; the view must show a weldment part"
                )
            columns, rows = table_cells(table)
            box = self._table_box(table)  # type: ignore[attr-defined]
            sheet = self._sheet_bounds(drawing)  # type: ignore[attr-defined]
            moved = False
            if (
                use_anchor
                and box
                and sheet
                and not _layout.inside(box, _grow(sheet, 1e-6))
            ):
                moved = bool(self._slide_onto_sheet(table, box, sheet))  # type: ignore[attr-defined]
                box = self._table_box(table) if moved else box  # type: ignore[attr-defined]
            box_mm = [round(c * 1000, 1) for c in box] if box else None
            if box and sheet and not _layout.inside(box, _grow(sheet, 1e-6)):
                raise RuntimeError(
                    f"The cut list table was inserted but runs off the sheet: "
                    f"table {box_mm} mm, sheet {sheet[2] * 1000:g} x "
                    f"{sheet[3] * 1000:g} mm. Give x_mm and y_mm to place it "
                    "on the sheet."
                )
            return {
                "view": view_name,
                "template": template or None,
                "row_count": len(rows),
                "columns": columns,
                "rows": rows,
                "table_box_mm": box_mm,
                "moved_onto_sheet": moved,
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("insert_weldment_cut_list", _insert),  # type: ignore[attr-defined]
        )
