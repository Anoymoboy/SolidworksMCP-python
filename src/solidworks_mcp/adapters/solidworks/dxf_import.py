"""DXF and DWG files imported into a new part sketch (add-dxf-import).

Measured live on SOLIDWORKS 2025 (``spikes/import/probe_dxf.py``;
``com-api-pitfalls.md`` #95), a DXF R12 of a 60 x 40 mm rectangle and an
r 5 mm circle:

* ``ISldWorks.GetImportFileData(path)`` gives an ``IImportDxfDwgData``.
  Its ``ImportMethod`` and ``LengthUnit`` are properties that take the sheet
  name (``""``): plain assignment raises "can not be set", so they are put
  through ``Invoke`` with their DISPIDs (1 and 2). The defaults are 1
  (into a drawing) and -1.
* ``ImportMethod`` 2 (``swImportDxfDwg_ImportToPartSketch``),
  ``LengthUnit`` 0 (mm), ``DocumentTemplate`` a part template, then
  ``LoadFile4(path, "", data, err)``: a part with a sketch "Model" of 4
  lines and 1 circle, no dialog.
* ``create_extrusion`` builds from the selected (or last made) sketch, so the
  imported sketch is selected and recorded as the last sketch: a 10 mm
  extrusion of it then follows directly.
"""

from __future__ import annotations

import os
from typing import Any

from .document_identity import document_conflict, track_document
from .output_files import replacing

#: The files read.
FORMATS = {".dxf": "DXF", ".dwg": "DWG"}
#: ``swLengthUnit_e`` of the units a drawing file may be in.
UNITS = {"mm": 0, "cm": 1, "m": 2, "in": 3, "ft": 4}
#: ``IImportDxfDwgData`` DISPIDs of the sheet-keyed properties.
_IMPORT_METHOD, _LENGTH_UNIT = 1, 2
#: ``swImportDxfDwg_ImportToPartSketch``.
_TO_PART_SKETCH = 2
#: ``ISketchSegment.GetType`` kinds counted.
_KINDS = {0: "lines", 1: "arcs", 2: "ellipses", 3: "splines", 4: "text"}

# ---- pure helpers ------------------------------------------------------------------


def dxf_request(file_path: Any, unit: Any, save_as: Any) -> dict[str, Any]:
    """The checked file, unit and save path (no disk access).

    Raises:
        ValueError: For a bad path, unit or ``save_as``.
    """
    if not isinstance(file_path, str) or not file_path.strip():
        raise ValueError("file_path must be the path of a .dxf or .dwg file.")
    path = file_path.strip()
    ext = os.path.splitext(path)[1].casefold()
    if ext not in FORMATS:
        raise ValueError(
            f"{os.path.basename(path)!r} is not a DXF or DWG file (import_model "
            "reads STEP, IGES and Parasolid)."
        )
    key = str(unit or "").strip().casefold()
    if key not in UNITS:
        raise ValueError("unit must be one of: mm, cm, m, in, ft.")
    target = None
    if save_as is not None:
        if (
            not isinstance(save_as, str)
            or os.path.splitext(save_as.strip())[1].casefold() != ".sldprt"
        ):
            raise ValueError("save_as must be a .sldprt path.")
        target = save_as.strip()
    return {"path": path, "format": FORMATS[ext], "unit": key, "save_as": target}


def box_of(segments: list[dict[str, Any]]) -> list[float] | None:
    """The sketch's width and height (mm) from its segments' points."""
    xs: list[float] = []
    ys: list[float] = []
    for seg in segments:
        for key in ("start", "end"):
            if key in seg:
                xs.append(seg[key]["sketch_mm"][0])
                ys.append(seg[key]["sketch_mm"][1])
        if seg.get("kind") == "arc" and "center" in seg:
            cx, cy = seg["center"]["sketch_mm"]
            r = seg.get("radius_mm") or 0.0
            if "start" in seg and seg["start"] == seg.get("end"):  # a full circle
                xs += [cx - r, cx + r]
                ys += [cy - r, cy + r]
    if not xs:
        return None
    return [round(max(xs) - min(xs), 4) + 0.0, round(max(ys) - min(ys), 4) + 0.0]


def counts(segments: list[dict[str, Any]]) -> dict[str, int]:
    """Segment counts by kind."""
    out: dict[str, int] = {}
    for seg in segments:
        kind = str(seg.get("kind", "other"))
        out[kind] = out.get(kind, 0) + 1
    return out


# ---- COM side ---------------------------------------------------------------------


def _put(adapter: Any, data: Any, dispid: int, value: Any) -> Any:
    """Set a sheet-keyed ``IImportDxfDwgData`` property for every sheet."""
    import pythoncom

    ole = data._oleobj_
    return adapter._attempt(
        lambda: ole.Invoke(dispid, 0, pythoncom.DISPATCH_PROPERTYPUT, 0, "", value)
    )


def _get(adapter: Any, data: Any, dispid: int) -> Any:
    import pythoncom

    ole = data._oleobj_
    return adapter._attempt(
        lambda: ole.Invoke(dispid, 0, pythoncom.DISPATCH_PROPERTYGET, 1, "")
    )


def sketch_names(adapter: Any, doc: Any) -> list[str]:
    """The part's sketches, in tree order."""
    from .com_utils import flag
    from .io import _sw_type_info

    flag(adapter, doc, "FirstFeature")
    names = []
    feature = adapter._attempt(lambda: doc.FirstFeature())
    while feature is not None:
        feature = _sw_type_info.flagged(feature, "IFeature")
        flag(adapter, feature, "GetTypeName2", "GetNextFeature")
        if adapter._attempt(lambda f=feature: f.GetTypeName2()) == "ProfileFeature":
            names.append(str(adapter._attempt(lambda f=feature: f.Name) or ""))
        feature = adapter._attempt(lambda f=feature: f.GetNextFeature())
    return [n for n in names if n]


_UNREAD = object()


def empty_new_part(adapter: Any, doc: Any) -> str | None:
    """The title of ``doc`` when it is a new, never-saved part with nothing in it.

    SolidWorks can only import a DXF into a new document, so the empty part
    a caller made just before (``create_part``) is replaced. Anything else
    (an assembly, a saved file, a sketch, a body, a read that failed) is
    left alone.
    """
    from .com_utils import flag

    if doc is None:
        return None
    flag(adapter, doc, "GetType", "GetPathName", "GetTitle", "GetBodies2")
    if adapter._attempt(lambda: int(doc.GetType())) != 1:
        return None
    if adapter._attempt(lambda: str(doc.GetPathName() or "")) != "":
        return None
    bodies = adapter._attempt(lambda: doc.GetBodies2(-1, False), default=_UNREAD)
    if bodies is _UNREAD or bodies or sketch_names(adapter, doc):
        return None
    return adapter._attempt(lambda: str(doc.GetTitle())) or None


class SolidWorksDxfImportMixin:
    """DXF and DWG files as part sketches."""

    currentModel: Any
    swApp: Any
    _attempt: Any
    _handle_com_operation: Any
    _last_sketch_name: Any

    async def import_dxf(
        self, file_path: str, unit: str = "mm", save_as: str | None = None
    ) -> Any:
        """See ``SolidWorksAdapter.import_dxf``."""
        from ..base import AdapterResult, AdapterResultStatus
        from .simulation import _invalid

        try:
            request = dxf_request(file_path, unit, save_as)
        except ValueError as exc:
            return _invalid(str(exc))
        if not os.path.isfile(request["path"]):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"No file to import at {request['path']!r}.",
            )

        def _import() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _byref_int, _sw_type_info

            app = self.swApp
            flag(self, app, "GetImportFileData", "LoadFile4")
            data = self._attempt(lambda: app.GetImportFileData(request["path"]))
            if data is None:
                raise RuntimeError(
                    f"SOLIDWORKS gave no import settings for "
                    f"{os.path.basename(request['path'])!r}."
                )
            data = _sw_type_info.flagged(data, "IImportDxfDwgData")
            _put(self, data, _IMPORT_METHOD, _TO_PART_SKETCH)
            _put(self, data, _LENGTH_UNIT, UNITS[request["unit"]])
            if (_get(self, data, _IMPORT_METHOD), _get(self, data, _LENGTH_UNIT)) != (
                _TO_PART_SKETCH,
                UNITS[request["unit"]],
            ):
                raise RuntimeError(
                    "SOLIDWORKS did not take the import settings (part sketch, "
                    f"{request['unit']})."
                )
            # Never close a part while another document is active.
            mine = None if document_conflict(self) else self.currentModel
            empty = empty_new_part(self, mine)
            template = self._resolve_template_path([8, 0, 1, 2, 3], ".prtdot")
            if template:
                self._attempt(lambda: setattr(data, "DocumentTemplate", template))
            errors = _byref_int()
            doc = self._attempt(
                lambda: app.LoadFile4(request["path"], "", data, errors)
            )
            if doc is None:
                raise RuntimeError(
                    f"SOLIDWORKS could not import {os.path.basename(request['path'])!r} "
                    f"(error code {getattr(errors, 'value', None)!r})."
                )
            doc = _sw_type_info.flagged(doc, "IModelDoc2")
            flag(self, doc, "GetType", "GetTitle", "SaveAs")
            if self._attempt(lambda: int(doc.GetType())) != 1:
                raise RuntimeError("SOLIDWORKS did not import the file into a part.")
            self._attempt(lambda: _sw_type_info.flag_doc(doc, 1), default=0)
            track_document(self, doc)
            sketches = sketch_names(self, doc)
            if not sketches:
                raise RuntimeError(
                    f"{os.path.basename(request['path'])!r} imported with no sketch "
                    "(nothing the importer could read)."
                )
            if empty:
                flag(self, app, "CloseDoc")
                flag(self, doc, "SetTitle2")
                self._attempt(lambda: app.CloseDoc(empty))
                self._attempt(lambda: doc.SetTitle2(empty))
                # Closing activates whatever was open before, not the import.
                # It was never saved, so its title is its only name.
                self._attempt(
                    lambda: app.ActivateDoc3(
                        str(doc.GetTitle()), False, 0, _byref_int()
                    )
                )
            return {
                "replaced_part": empty,
                "title": self._attempt(lambda: str(doc.GetTitle())),
                "format": request["format"],
                "unit": request["unit"],
                "sketch": sketches[-1],
                "saved_as": None,
            }

        imported = self._handle_com_operation("import_dxf", _import)
        if not imported.is_success:
            return imported
        geometry = await self.get_sketch_geometry(imported.data["sketch"])  # type: ignore[attr-defined]
        if not geometry.is_success:
            return geometry
        segments = geometry.data.get("segments") or []
        reply = {
            **imported.data,
            "segments": counts(segments),
            "segment_count": len(segments),
            "size_mm": box_of(segments),
        }
        self._last_sketch_name = reply["sketch"]

        def _select() -> bool:
            from .com_utils import flag
            from .features import _null_callout

            model = self.currentModel
            ext = model.Extension
            flag(self, ext, "SelectByID2")
            self._attempt(lambda: model.ClearSelection2(True))
            return bool(
                self._attempt(
                    lambda: ext.SelectByID2(
                        reply["sketch"], "SKETCH", 0, 0, 0, False, 0, _null_callout(), 0
                    ),
                    default=False,
                )
            )

        reply["selected"] = bool(self._handle_com_operation("import_dxf", _select).data)
        target = request["save_as"]
        if target:

            def _save() -> str:
                doc = self.currentModel
                with replacing(target):
                    if not self._attempt(
                        lambda: bool(doc.SaveAs(target)), default=False
                    ):
                        raise RuntimeError(
                            f"SOLIDWORKS did not save the import as {target!r}."
                        )
                return target

            saved = self._handle_com_operation("import_dxf", _save)
            if not saved.is_success:
                return saved
            reply["saved_as"] = saved.data
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=reply)
