"""Import STEP, IGES and Parasolid files (add-model-import).

Measured live on SOLIDWORKS 2025 (``spikes/import/probe_import.py``;
``com-api-pitfalls.md`` #68): ``ISldWorks.LoadFile4(path, "r",
GetImportFileData(path), errors)`` opens a neutral file as a part (or an
assembly) with real geometry. For Parasolid ``GetImportFileData`` returns
None and a null dispatch goes in its place. 3D Interconnect (user preference
toggle 691) is turned off for the import, so the result is a native import
rather than a link, and put back afterwards.
"""

from __future__ import annotations

import os
from typing import Any

from .com_utils import open_name
from .document_identity import active_document, track_document
from .import_diagnostics import compare, diagnostics, keep_indices
from .output_files import replacing
from .stl_mesh import read_stl

#: Extensions the import takes, by kind.
FORMATS = {
    ".step": "STEP",
    ".stp": "STEP",
    ".igs": "IGES",
    ".iges": "IGES",
    ".x_t": "Parasolid",
    ".x_b": "Parasolid",
}
#: ``swUserPreferenceToggle_e.swMultiCAD_Enable3DInterconnect``.
INTERCONNECT_TOGGLE = 691
#: SOLIDWORKS extension by document type.
NATIVE = {1: ".sldprt", 2: ".sldasm"}
KINDS = {1: "part", 2: "assembly"}

# ---- pure helpers ------------------------------------------------------------------


def checked_paths(file_path: Any, save_as: Any) -> dict[str, Any]:
    """The file, its format, and where to save it (no disk access).

    Raises:
        ValueError: For an unsupported extension or ``save_as`` path.
    """
    if not isinstance(file_path, str) or not file_path.strip():
        raise ValueError(
            "file_path must be the path of a STEP, IGES or Parasolid file."
        )
    path = file_path.strip()
    ext = os.path.splitext(path)[1].casefold()
    if ext not in FORMATS:
        raise ValueError(
            f"{os.path.basename(path)!r} is not a file import_model reads: give a "
            ".step, .stp, .igs, .iges, .x_t or .x_b file (open_model opens "
            "SOLIDWORKS files)."
        )
    target = None
    if save_as is not None:
        if not isinstance(save_as, str) or os.path.splitext(save_as.strip())[
            1
        ].casefold() not in (".sldprt", ".sldasm"):
            raise ValueError("save_as must be a .sldprt or .sldasm path.")
        target = save_as.strip()
    return {"path": path, "format": FORMATS[ext], "save_as": target}


def import_request(file_path: Any, save_as: Any) -> dict[str, Any]:
    """``checked_paths``, and the file must exist.

    Raises:
        ValueError: As ``checked_paths``.
        FileNotFoundError: For a file that does not exist.
    """
    request = checked_paths(file_path, save_as)
    if not os.path.isfile(request["path"]):
        raise FileNotFoundError(f"No file to import at {request['path']!r}.")
    return request


def wrong_kind(save_as: str, kind: str) -> str:
    """The message for a ``save_as`` that does not fit what was imported."""
    return (
        f"The file imported as {'an assembly' if kind == 'assembly' else 'a part'}, "
        "so save_as needs "
        f"{NATIVE[2] if kind == 'assembly' else NATIVE[1]}, not "
        f"{os.path.splitext(save_as)[1]!r}; it was not saved."
    )


# ---- COM side ---------------------------------------------------------------------


def _null() -> Any:
    import pythoncom
    import win32com.client as win32

    return win32.VARIANT(pythoncom.VT_DISPATCH, None)


def _objects(adapter: Any, raw: Any, interface: str) -> list[Any]:
    """COM arrays can contain bare PyIDispatch handles."""
    from .io import _as_com, _coerce_dispatch_sequence

    return [
        _as_com(adapter, obj, interface) or obj
        for obj in _coerce_dispatch_sequence(raw)
    ]


def _part_bodies(adapter: Any, doc: Any) -> tuple[list[Any], list[Any]]:
    from .io import _sw_type_info

    part = _sw_type_info.flagged(doc, "IPartDoc")
    return _objects(adapter, part.GetBodies2(0, False), "IBody2"), _objects(
        adapter, part.GetBodies2(1, False), "IBody2"
    )


def _retain(adapter: Any, doc: Any, selectors: list[str | int]) -> None:
    """Delete unselected bodies and verify names even if rebuild reorders them."""
    from .io import _sw_type_info

    solids, sheets = _part_bodies(adapter, doc)
    bodies = solids + sheets
    names = [str(b.Name) for b in bodies]
    keep = keep_indices(names, selectors)
    if len(keep) == len(names):
        return
    doc.ClearSelection2(True)
    try:
        manager = _sw_type_info.flagged(doc.SelectionManager, "ISelectionMgr")
        data = manager.CreateSelectData()
        for i, body in enumerate(bodies):
            if i not in keep and not body.Select2(True, data):
                raise RuntimeError("Import body removal failed during selection.")
        if doc.FeatureManager.InsertDeleteBody2(False) is None:
            raise RuntimeError("Import body removal failed to create the feature.")
        doc.ForceRebuild3(False)
    finally:
        doc.ClearSelection2(True)
    remaining = _part_bodies(adapter, doc)
    expected = sorted((i < len(solids), names[i]) for i in keep)
    actual = sorted(
        (kind == 0, str(b.Name)) for kind, group in enumerate(remaining) for b in group
    )
    if actual != expected:
        raise RuntimeError("Import body removal left unexpected bodies.")


def read_back(adapter: Any, doc: Any, kind: int) -> dict[str, Any]:
    """Measure all solids and count unknit sheets, including hidden bodies."""
    from .io import (
        _bodies_volume_mm3,
        _box_from_metres,
        _component_names,
        _extreme_point_box,
        _sw_type_info,
    )

    extra: dict[str, Any] = {}
    if kind == 1:
        solids, sheets = _part_bodies(adapter, doc)
        box = _extreme_point_box(adapter, solids) if solids else None
        extra["body_names"] = [str(b.Name) for b in solids + sheets]
    elif kind == 2:
        assembly = _sw_type_info.flagged(doc, "IAssemblyDoc")
        box = _box_from_metres(
            adapter._attempt(lambda: assembly.GetBox(0), default=None), "assembly_box"
        )
        extra["component_count"] = len(_component_names(adapter, assembly))
        solids, sheets = [], []
        for component in _objects(
            adapter, assembly.GetComponents(False), "IComponent2"
        ):
            solids.extend(_objects(adapter, component.GetBodies2(0), "IBody2"))
            sheets.extend(_objects(adapter, component.GetBodies2(1), "IBody2"))
    else:
        raise RuntimeError(
            f"SOLIDWORKS opened the file but not as a part or assembly (document type {kind!r})."
        )
    return {
        **extra,
        "solid_body_count": len(solids),
        "solid_bodies": len(solids),
        "surface_bodies": len(sheets),
        "volume_mm3": _bodies_volume_mm3(adapter, solids),
        "bounding_box_mm": box.get("size") if box else None,
    }


def _title(doc: Any) -> str:
    from .io import _sw_type_info

    return str(_sw_type_info.flagged(doc, "IModelDoc2").GetTitle() or "")


def _open_titles(adapter: Any) -> set[str]:
    from .com_utils import flag

    flag(adapter, adapter.swApp, "GetDocuments")
    docs = _objects(adapter, adapter.swApp.GetDocuments(), "IModelDoc2")
    return {_title(d).casefold() for d in docs}


class SolidWorksModelImportMixin:
    """Open neutral CAD files as SOLIDWORKS documents."""

    currentModel: Any
    swApp: Any
    _attempt: Any
    _handle_com_operation: Any

    def _load_neutral(self, path: str) -> tuple[Any, int]:
        from .com_utils import flag
        from .io import _byref_int, _sw_type_info

        app = self.swApp
        flag(
            self,
            app,
            "LoadFile4",
            "GetImportFileData",
            "GetUserPreferenceToggle",
            "SetUserPreferenceToggle",
        )
        was = self._attempt(
            lambda: app.GetUserPreferenceToggle(INTERCONNECT_TOGGLE), default=None
        )
        if was is not None:
            self._attempt(
                lambda: app.SetUserPreferenceToggle(INTERCONNECT_TOGGLE, False)
            )
        try:
            data = self._attempt(lambda: app.GetImportFileData(path), default=None)
            errors = _byref_int()
            doc = self._attempt(
                lambda: app.LoadFile4(
                    path,
                    "r",
                    data if data is not None else _null(),
                    errors,
                ),
                default=None,
            )
        finally:
            if was is not None:
                self._attempt(
                    lambda: app.SetUserPreferenceToggle(INTERCONNECT_TOGGLE, bool(was))
                )
        code = int(errors.value or 0)
        if doc is None:
            details = " ".join(diagnostics(code, 0)["problems"])
            raise RuntimeError(
                f"SOLIDWORKS could not import {os.path.basename(path)!r} (error code {code}). {details}"
            )
        return _sw_type_info.flagged(doc, "IModelDoc2"), code

    async def validate_export(
        self,
        file_path: str,
        expected: dict[str, Any] | None = None,
        volume_tolerance_pct: float = 0.5,
    ) -> Any:
        """Compare a temporary import or STL mesh against the original."""

        def _validate() -> dict[str, Any]:
            from .io import _byref_int, _sw_type_info

            app = self.swApp
            original = active_document(self)
            reference = expected
            if reference is None:
                if original is None:
                    raise ValueError("No active model. Supply expected measurements.")
                original = _sw_type_info.flagged(original, "IModelDoc2")
                reference = read_back(self, original, original.GetType())
            if file_path.lower().endswith(".stl"):
                return compare(
                    file_path, read_stl(file_path), reference, volume_tolerance_pct
                )
            path = import_request(file_path, None)["path"]
            title = _title(original) if original is not None else None
            # By path: a part and an assembly can share a title (COM pitfall #140).
            source = open_name(self, original) if original is not None else None
            before = _open_titles(self)
            if title:
                before.add(title.casefold())
            temporary = None
            try:
                doc, code = self._load_neutral(path)
                name = _title(doc)
                if not name or name.casefold() in before or code & (512 | 65536):
                    raise RuntimeError(
                        "Export check requires a new document. Close the existing import first."
                    )
                temporary = name
                found = read_back(self, doc, doc.GetType())
                found.update(diagnostics(code, found["surface_bodies"]))
                return compare(path, found, reference, volume_tolerance_pct)
            finally:
                try:
                    if temporary:
                        app.CloseDoc(temporary)
                        if temporary.casefold() in _open_titles(self):
                            raise RuntimeError(
                                "Export check could not close the temporary document."
                            )
                finally:
                    self.currentModel = (
                        app.ActivateDoc3(source, False, 0, _byref_int())
                        if title
                        else None
                    )
                    if title and (
                        self.currentModel is None
                        or _title(self.currentModel) != title
                        or app.ActiveDoc is None
                        or _title(app.ActiveDoc) != title
                    ):
                        raise RuntimeError(
                            "Export check could not restore the original document."
                        )

        return self._handle_com_operation("validate_export", _validate)

    async def import_model(
        self,
        file_path: str,
        save_as: str | None = None,
        bodies: list[str | int] | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.import_model``."""
        from ..base import AdapterResult, AdapterResultStatus
        from .simulation import _invalid

        try:
            request = import_request(file_path, save_as)
        except FileNotFoundError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        except ValueError as exc:
            return _invalid(str(exc))

        def _import() -> dict[str, Any]:
            from .io import _sw_type_info

            before = _open_titles(self) if bodies is not None else set()
            doc, code = self._load_neutral(request["path"])
            kind = doc.GetType()
            self._attempt(lambda: _sw_type_info.flag_doc(doc, kind), default=0)
            track_document(self, doc)
            if bodies is not None:
                if (
                    kind != 1
                    or _title(doc).casefold() in before
                    or code & (512 | 65536)
                ):
                    raise ValueError(
                        "Invalid import body selection. A newly imported part is required."
                    )
                _retain(self, doc, bodies)
            found = read_back(self, doc, kind)
            found.update(diagnostics(code, found["surface_bodies"]))
            if kind == 1 and not found["solid_bodies"] and not found["surface_bodies"]:
                raise RuntimeError(
                    f"{os.path.basename(request['path'])!r} imported with no solid bodies or surfaces. "
                    + " ".join(found["problems"])
                )
            saved = None
            target = request["save_as"]
            if target:
                if os.path.splitext(target)[1].casefold() != NATIVE[kind]:
                    raise ValueError(wrong_kind(target, KINDS[kind]))
                with replacing(target):
                    if not self._attempt(
                        lambda: bool(doc.SaveAs(target)), default=False
                    ):
                        raise RuntimeError(
                            f"SOLIDWORKS did not save the import as {target!r}."
                        )
                saved = target
            return {
                "document_type": KINDS[kind],
                "format": request["format"],
                "title": self._attempt(lambda: str(doc.GetTitle()), default=None),
                **found,
                "saved_as": saved,
                "route": "LoadFile4",
            }

        return self._handle_com_operation("import_model", _import)
