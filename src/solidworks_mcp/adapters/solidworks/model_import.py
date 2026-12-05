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


def read_back(adapter: Any, doc: Any, kind: int) -> dict[str, Any]:
    """Bodies, volume and box of the imported document."""
    from .io import _box_from_metres, _component_names, _sw_type_info
    from .part_features import snapshot

    if kind == 1:
        snap = snapshot(adapter)
        return {
            "solid_body_count": snap["body_count"],
            "volume_mm3": snap["volume_mm3"],
            "bounding_box_mm": snap["box_size_mm"],
        }
    assembly = _sw_type_info.flagged(doc, "IAssemblyDoc")
    box = _box_from_metres(
        adapter._attempt(lambda: assembly.GetBox(0), default=None), "assembly_box"
    )
    return {
        "solid_body_count": None,
        "volume_mm3": None,
        "bounding_box_mm": None if box is None else box.get("size"),
        "component_count": len(_component_names(adapter, assembly)),
    }


class SolidWorksModelImportMixin:
    """Open neutral CAD files as SOLIDWORKS documents."""

    currentModel: Any
    swApp: Any
    _attempt: Any
    _handle_com_operation: Any

    async def import_model(self, file_path: str, save_as: str | None = None) -> Any:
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
            self._attempt(
                lambda: app.SetUserPreferenceToggle(INTERCONNECT_TOGGLE, False)
            )
            try:
                data = self._attempt(
                    lambda: app.GetImportFileData(request["path"]), default=None
                )
                errors = _byref_int()
                doc = self._attempt(
                    lambda: app.LoadFile4(
                        request["path"],
                        "r",
                        data if data is not None else _null(),
                        errors,
                    ),
                    default=None,
                )
            finally:
                if was is not None:
                    self._attempt(
                        lambda: app.SetUserPreferenceToggle(
                            INTERCONNECT_TOGGLE, bool(was)
                        )
                    )
            if doc is None:
                raise RuntimeError(
                    f"SOLIDWORKS could not import {os.path.basename(request['path'])!r} "
                    f"(error code {getattr(errors, 'value', None)!r})."
                )
            doc = _sw_type_info.flagged(doc, "IModelDoc2")
            flag(self, doc, "GetType", "GetTitle", "SaveAs")
            kind = self._attempt(lambda: int(doc.GetType()), default=None)
            if kind not in KINDS:
                raise RuntimeError(
                    "SOLIDWORKS opened the file but not as a part or assembly "
                    f"(document type {kind!r})."
                )
            self._attempt(lambda: _sw_type_info.flag_doc(doc, kind), default=0)
            self.currentModel = doc
            found = read_back(self, doc, kind)
            if kind == 1 and not found["solid_body_count"]:
                raise RuntimeError(
                    f"{os.path.basename(request['path'])!r} imported with no solid "
                    "bodies (surfaces only, or a translation failure)."
                )
            saved = None
            target = request["save_as"]
            if target:
                if os.path.splitext(target)[1].casefold() != NATIVE[kind]:
                    raise ValueError(wrong_kind(target, KINDS[kind]))
                if not self._attempt(lambda: bool(doc.SaveAs(target)), default=False):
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
