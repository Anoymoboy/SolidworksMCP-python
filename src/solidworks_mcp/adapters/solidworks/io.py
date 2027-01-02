"""Model I/O mixin for PyWin32 SolidWorks operations."""

from __future__ import annotations

import os
from datetime import datetime
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace
from typing import Any, cast

from .. import sw_type_info as _sw_type_info
from ..base import AdapterResult, AdapterResultStatus, MassProperties, SolidWorksModel
from .com_utils import flag, open_name
from .component_mass import pick, within
from .configurations import (
    check_value,
    dimension_units,
    not_set_message,
    read_value,
    same_value,
)
from .dialog_watch import solidworks_dialogs
from .document_identity import (
    CONFLICT,
    UNREADABLE,
    adopt_open_sketch,
    document_conflict,
    is_com,
    read_active,
    same_document,
    same_path,
    track_document,
    unsaved_problem,
)
from .face_selection import mate_entity_label
from .output_files import checked_extension, replacing, save_error, stamp
from .session_tools import clear_model_selection, process_memory

try:
    import pythoncom
    import win32com.client
    import win32com.client.dynamic as _dynamic
except ImportError:
    pythoncom = SimpleNamespace()
    win32com = SimpleNamespace(client=SimpleNamespace())
    _dynamic = SimpleNamespace(Dispatch=lambda *_a, **_kw: None)


_MATE_TYPES: dict[str, int] = {
    "coincident": 0,
    "concentric": 1,
    "perpendicular": 2,
    "parallel": 3,
    "tangent": 4,
    "distance": 5,
    "angle": 6,
    "lock": 16,
}


_MATE_ALIGNMENTS: dict[str, int] = {
    "aligned": 0,
    "anti_aligned": 1,
    "closest": 2,
}


#: ``swDwgTemplates_e`` / ``swDwgPaperSizes_e`` values (read from swconst.tlb).
_SW_DWG_TEMPLATE_NONE = 13
_SW_DWG_PAPER_A_SIZE = 0
_SW_DWG_PAPERS_USER_DEFINED = 12


#: SolidWorks named views. The leading asterisk is part of the name and
#: ``CreateDrawViewFromModelView3`` rejects the name without it.
_NAMED_VIEWS: dict[str, str] = {
    "front": "*Front",
    "back": "*Back",
    "left": "*Left",
    "right": "*Right",
    "top": "*Top",
    "bottom": "*Bottom",
    "isometric": "*Isometric",
    "iso": "*Isometric",
    "trimetric": "*Trimetric",
    "dimetric": "*Dimetric",
    "current": "*Current",
}


def view_orientation(data: dict[str, Any]) -> str:
    """The orientation a placed view asks for.

    ``orientation`` wins; else ``view_type`` when it names an orientation
    (``"isometric"``), not a kind of view (``"orthographic"``,
    ``"section"``); else front. The tool schema once defaulted
    ``orientation`` to front, so ``view_type: isometric`` was ignored
    (benchmark Q22).
    """
    view_type = str(data.get("view_type") or "").strip().lower()
    return str(
        data.get("orientation") or (view_type if view_type in _NAMED_VIEWS else "front")
    )


#: Points to millimetres. Note schemas express text height in points.
_POINTS_TO_MM = 25.4 / 72.0
# How far a text height may read back from the points asked for.
_POINTS_TOLERANCE = 0.25


def _text_format(adapter: Any, annotation: Any) -> Any:
    """An annotation's ``ITextFormat``, or ``None``."""
    raw = adapter._attempt(
        lambda: _sw_type_info.flagged(annotation, "IAnnotation").GetTextFormat(0),
        default=None,
    )
    return None if raw is None else _as_com(adapter, raw, "ITextFormat")


def _text_points(adapter: Any, annotation: Any) -> float | None:
    """An annotation's text height in points, or ``None`` when it can't be read."""
    height = adapter._attempt(
        lambda: float(_text_format(adapter, annotation).CharHeight), default=None
    )
    return None if height is None else round(height * 1000.0 / _POINTS_TO_MM, 2)


def _set_text_points(adapter: Any, annotation: Any, points: float) -> None:
    """Give an annotation its own text height; the caller reads it back.

    ``IAnnotation.SetTextFormat`` takes a whole ``ITextFormat``, not a height,
    so the current one is changed and handed back.
    """
    text_format = _text_format(adapter, annotation)
    if text_format is None:
        return
    adapter._attempt(
        lambda: setattr(text_format, "CharHeight", points * _POINTS_TO_MM / 1000.0)
    )
    adapter._attempt(
        lambda: _sw_type_info.flagged(annotation, "IAnnotation").SetTextFormat(
            0, False, text_format
        )
    )


def _close_other_document_at(adapter: Any, path: str) -> None:
    """Close the open document saved at ``path``, unless it is the active one.

    SaveAs3 cannot write over a file another open document holds. That
    document is found by its full path (``GetOpenDocumentByName``), never by
    file name alone: an unsaved document can carry the same title.

    Raises:
        Exception: That document has unsaved changes, which closing would lose,
            SolidWorks does not say whether it has, or it did not close.
    """
    app = adapter.swApp
    if not app:
        return
    other = adapter._attempt(lambda: app.GetOpenDocumentByName(path))
    if other is None or same_document(adapter, other, adapter.currentModel):
        return
    other_path = adapter._attempt(
        lambda: adapter._get_attr_or_call(other, "GetPathName"), default=""
    )
    if not other_path or os.path.normcase(
        os.path.abspath(str(other_path))
    ) != os.path.normcase(path):
        return
    unsaved = _save_flag(adapter, other)
    if unsaved is not False:
        state = (
            "with unsaved changes"
            if unsaved
            else "and whether it has unsaved changes could not be read"
        )
        raise Exception(
            f"Failed to save as: {path} is open in SolidWorks {state}. "
            "Save or close that document first (activate_document, then save_file "
            "or close_model)."
        )
    adapter._attempt(lambda: app.CloseDoc(str(other_path)))
    _require_closed(adapter, other, str(other_path), "Failed to save as")


#: ``RPC_E_DISCONNECTED``: what every member of a closed document answers.
_RPC_E_DISCONNECTED = -2147417848


def _closed(adapter: Any, model: Any, name: str) -> bool | None:
    """Whether ``CloseDoc`` closed ``model``; ``None`` when nothing can tell.

    ``CloseDoc`` returns nothing, and an add-in's question can keep the
    document open (COM pitfall #147). The active document is asked first, then
    the list of documents, then the document's own handle, which is dead once
    it is closed. A part that an open assembly uses stays loaded without a
    window, which counts as closed.
    """
    app = adapter.swApp

    def is_it(doc: Any) -> bool:
        if same_document(adapter, doc, model):
            return True
        return (open_name(adapter, doc) or "").casefold() == name.casefold()

    def shown(doc: Any) -> bool:
        return adapter._attempt(lambda: doc.Visible) is not False

    active = read_active(adapter)
    if active is UNREADABLE:
        active = None
    if active is not None and is_it(active) and shown(active):
        return False
    if not is_com(app) and not hasattr(app, "GetDocuments"):
        return True  # a plain test double, with nothing to ask
    docs = adapter._attempt(lambda: _session_documents(app))
    if docs is not None:
        if any(is_it(doc) and shown(doc) for doc in docs):
            return False
        # An empty list beside an active document, or an entry without a
        # name, is no proof that this one is gone.
        if (docs or active is None) and all(open_name(adapter, d) for d in docs):
            return True
    try:
        visible = model.Visible
    except Exception as exc:  # noqa: BLE001 - the error is the answer
        return True if _RPC_E_DISCONNECTED in exc.args[:1] else None
    return not visible if isinstance(visible, (bool, int)) else None


def _require_closed(adapter: Any, model: Any, name: str, failed: str) -> None:
    """Raise unless ``model`` is closed.

    Raises:
        Exception: It is still open, or that could not be found out.
    """
    closed = _closed(adapter, model, name)
    if closed:
        return
    state = (
        "could not be confirmed as closed"
        if closed is None
        else "is still open after CloseDoc"
    )
    raise Exception(
        f"{failed}: {name} {state}. SolidWorks or an add-in may be asking whether "
        "to save it: look in the SolidWorks window and answer that, then repeat "
        "the call."
    )


def _close_document(adapter: Any, model: Any) -> None:
    """Close ``model``, unsaved changes and all, and prove that it is closed.

    Raises:
        Exception: It is still open, or that could not be found out.
    """
    name = open_name(adapter, model)
    adapter.swApp.CloseDoc(name)
    if name:
        _require_closed(adapter, model, name, "Failed to close")
    track_document(adapter, None)


def _save_flag(adapter: Any, model: Any) -> bool | None:
    """Whether ``model`` has unsaved changes; ``None`` when that is not known."""
    from .com_utils import flag

    flag(adapter, model, "GetSaveFlag")
    value = adapter._attempt(lambda: adapter._get_attr_or_call(model, "GetSaveFlag"))
    return bool(value) if isinstance(value, (bool, int)) else None


def _save_in_place(adapter: Any, model: Any) -> None:
    """Save ``model`` to its own file, and prove that it was saved.

    Error bits from ``Save3``, or changes left to save afterwards, are a failed
    save whatever else SolidWorks says. Otherwise ``Save3`` true is a save.
    Late binding has given odd values for a good one, so without that answer a
    document with nothing left to save (``GetSaveFlag`` false) is proof too. A
    file whose size or time changed is one only when SolidWorks gave neither
    an answer nor a save flag: a save that broke off changes the file as well.
    That the file exists is no proof: it did before the save.

    Raises:
        Exception: The document was never saved, or was not saved now.
    """
    from .com_utils import flag

    flag(adapter, model, "GetPathName", "Save3", "GetSaveFlag")
    path = adapter._attempt(lambda: adapter._get_attr_or_call(model, "GetPathName"))
    if path == "":
        raise Exception(
            "Failed to save file: this document has never been saved, so it has no "
            "file yet. Give it one first (save_part, save_assembly or save_as with "
            "file_path)."
        )
    before = stamp(path)
    errors = _byref_int()
    saved = adapter._attempt(lambda: model.Save3(1, errors, _byref_int()))
    if saved is None:
        adapter._attempt(lambda: adapter._get_attr_or_call(model, "Save"))
    after = stamp(path)
    if path and after is None:
        raise Exception(f"File not written after save: {path}")
    if after is not None and not after[0]:
        raise Exception(f"Failed to save file: {path} is empty after the save.")
    code = getattr(errors, "value", None) or 0
    unsaved = _save_flag(adapter, model)
    if not code and unsaved is not True:
        if saved or unsaved is False or (saved is None and after != before):
            return
    raise Exception(
        f"Failed to save file: SolidWorks did not write {path or 'the document'} "
        f"(Save3 {save_error(code or saved)}); "
        + (
            "check the file before relying on it."
            if unsaved is False
            else "its changes are still unsaved."
        )
    )


def _payload(data: Any) -> dict[str, Any]:
    """Coerce a tool payload into a plain dict.

    The drawing tools hand the adapter either a ``model_dump()`` result or a
    raw dict, depending on the tool. Accept a Pydantic model too, so a direct
    adapter call from a test or script behaves the same as one through a tool.

    Args:
        data: A dict, a Pydantic model, or an object with attributes.

    Returns:
        dict[str, Any]: The payload as a dict; empty when nothing was given.
    """
    if data is None:
        return {}
    if isinstance(data, dict):
        return data
    dump = getattr(data, "model_dump", None)
    if callable(dump):
        return cast("dict[str, Any]", dump())
    return {key: value for key, value in vars(data).items() if not key.startswith("_")}


def _first(payload: dict[str, Any], *keys: str, default: Any = None) -> Any:
    """Return the first key present and not None.

    The drawing tools disagree on field names for the same thing — a model is
    ``model_path`` on one schema and ``model_file`` on another — so each
    adapter method accepts every spelling its callers use.

    Args:
        payload: The tool payload.
        *keys: Candidate key names, in priority order.
        default: Returned when no key is present.

    Returns:
        Any: The first value found, otherwise ``default``.
    """
    for key in keys:
        value = payload.get(key)
        if value is not None:
            return value
    return default


def _view_names(adapter: Any, drawing: Any) -> list[str]:
    """Return the drawing's view names, excluding sheet formats.

    ``CreateDrawViewFromModelView3`` returns ``None`` for a model SolidWorks
    could not resolve, and ``Create3rdAngleViews2`` returns a bare boolean, so
    the view list is the ground truth for whether views were really added.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        drawing: The drawing document, flagged for ``IDrawingDoc``.

    Returns:
        list[str]: View names in sheet order.
    """
    sheets = adapter._attempt(lambda: drawing.GetViews(), default=None)
    if not isinstance(sheets, (list, tuple)):
        return []

    names: list[str] = []
    for sheet in sheets:
        views = sheet if isinstance(sheet, (list, tuple)) else [sheet]
        for index, view in enumerate(views):
            # GetViews returns (sheet, view, view, ...) per sheet; entry 0 is
            # the sheet itself, not a drawing view.
            if index == 0 and isinstance(sheet, (list, tuple)):
                continue
            wrapped = _as_com(adapter, view, "IView")
            if wrapped is None:
                continue
            name = adapter._attempt(lambda w=wrapped: w.GetName2(), default=None)
            if name:
                names.append(str(name))
    return names


def _component_transforms(adapter: Any, assembly: Any) -> dict[str, tuple[float, ...]]:
    """Snapshot every component's placement, for before/after comparison.

    ``IComponent2.Transform2`` is the component's position relative to the
    assembly root, as a ``MathTransform`` whose ``ArrayData`` is 16 doubles
    (a 3x3 rotation, a translation, and a scale). Comparing the snapshot
    before and after a mate is what distinguishes a mate that actually
    positioned geometry from one that SolidWorks accepted and ignored.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        assembly: The ``IAssemblyDoc`` dispatch to snapshot.

    Returns:
        dict[str, tuple[float, ...]]: Component name to transform matrix.
        Components whose transform cannot be read are omitted rather than
        recorded as unchanged — an unreadable transform is not evidence of
        anything, and treating it as "same" would fake a passing comparison.
    """
    snapshot: dict[str, tuple[float, ...]] = {}
    for name, component in _component_pairs(adapter, assembly):
        if component is None:
            continue
        transform = adapter._attempt(lambda c=component: c.Transform2, default=None)
        if transform is None:
            continue
        data = adapter._attempt(lambda t=transform: t.ArrayData, default=None)
        if not isinstance(data, (list, tuple)):
            continue
        try:
            snapshot[name] = tuple(round(float(value), 9) for value in data)
        except (TypeError, ValueError):
            continue
    return snapshot


def _select_component(adapter: Any, component: Any, name: str, append: bool) -> None:
    """Select a whole component (for a lock mate), appending when asked.

    ``IComponent2.Select4``'s ``SelectData`` is a dispatch: send a null one
    (pitfall #11).

    Raises:
        Exception: When SolidWorks will not select it.
    """
    from .com_utils import flag
    from .component_patterns import _null

    wrapped = _sw_type_info.flagged(component, "IComponent2")
    flag(adapter, wrapped, "Select4")
    if not adapter._attempt(
        lambda: wrapped.Select4(append, _null(), False), default=False
    ):
        raise Exception(f"Failed to select {name} for the lock mate")


def _insert_one(
    adapter: Any,
    path: str,
    x: float,
    y: float,
    z: float,
    wanted: str | None,
    *,
    rebuild: bool,
) -> tuple[Any, list[str], list[str], str, str]:
    """Load the document, insert it and identify the new instance by name."""
    from . import component_configuration as _cc

    assembly = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
    before = _component_names(adapter, assembly)

    # The document has to be loaded before it can be inserted, and the
    # errors/warnings out-parameters must be byref VARIANTs: with
    # pythoncom.Missing OpenDoc6 returns None and the part stays
    # unloaded, after which every AddComponent overload does nothing.
    app = adapter.swApp
    opened = adapter._attempt(
        lambda: app.OpenDoc6(
            path,
            2 if path.lower().endswith(".sldasm") else 1,
            1,
            "",
            _byref_int(),
            _byref_int(),
        ),
        default=None,
    )
    if not opened:
        raise Exception(f"Could not load '{path}' - OpenDoc6 returned nothing.")
    name = open_name(adapter, adapter.currentModel)
    if name:
        adapter._attempt(
            lambda: app.ActivateDoc3(name, False, 0, _byref_int()),
            default=None,
        )

    config = ""
    if wanted is not None:
        config = _cc.pick_configuration(
            _cc.doc_configurations(adapter, opened),
            wanted,
            os.path.basename(path),
        )

    component = adapter._attempt(
        lambda: assembly.AddComponent4(
            path, config, x / 1000.0, y / 1000.0, z / 1000.0
        ),
        default=None,
    )
    if component is None:
        component = adapter._attempt(
            lambda: assembly.AddComponent5(
                path,
                0,
                "",
                bool(config),
                config,
                x / 1000.0,
                y / 1000.0,
                z / 1000.0,
            ),
            default=None,
        )

    if rebuild:
        adapter._attempt(lambda: assembly.EditRebuild3(), default=None)

    after = _component_names(adapter, assembly)
    if len(after) <= len(before):
        raise Exception(
            f"Component was not inserted - the assembly still has "
            f"{len(after)} component(s). The most common cause is a "
            f"part with no solid geometry: SolidWorks refuses those "
            f"silently. Check '{path}' opens with a body."
        )

    added = [n for n in after if n not in before]
    name = added[-1] if added else after[-1]
    return assembly, before, after, name, config


def batch_failure(
    inserted: list[dict[str, Any]], index: int | None, reason: str
) -> AdapterResult[dict[str, Any]]:
    """Keep partial progress available at the tool boundary."""
    names = ", ".join(row["name"] for row in inserted) or "none"
    where = f"item {index}" if index is not None else "final rebuild or readback"
    return AdapterResult(
        status=AdapterResultStatus.ERROR,
        error=f"Component batch stopped at {where}: {reason}. Inserted components were kept: {names}.",
        data={
            "inserted": inserted,
            "count": len(inserted),
            "failed_item": index,
            "reason": reason,
        },
    )


def _place_inserted(
    adapter: Any,
    assembly: Any,
    name: str,
    target_mm: list[float],
    rotation: list[float] | None,
    anchor: str,
) -> dict[str, Any] | None:
    """Turn/move a just-inserted component as asked and read its placement.

    ``AddComponent`` put the bounding-box centre at ``target_mm`` unturned,
    so the centre in the part's own coordinates is ``target - origin``.
    Returns ``None`` when the component cannot be found or read.
    """
    from . import component_transform as _ct

    component = dict(_component_pairs(adapter, assembly)).get(name)
    if component is None:
        return None
    component = _sw_type_info.flagged(component, "IComponent2")
    try:
        _, origin = _ct.read_placement(adapter, component)
    except ValueError:
        return None
    center = [target_mm[k] - origin[k] for k in range(3)]
    if rotation is not None or anchor == "origin":
        matrix = _ct.rotation_matrix(rotation or [0.0, 0.0, 0.0])
        new_origin = _ct.placement(target_mm, matrix, anchor, center)
        _ct.write_placement(adapter, component, matrix, new_origin)
    return _ct.report(adapter, name, component, center)


class _ByrefFallback:
    """Stand-in for a byref VARIANT when pywin32 is unavailable.

    The callers' contract for a byref holder is "an object whose ``.value``
    the COM call fills in". Returning a bare ``0`` or ``""`` broke that: on any
    machine without pywin32 (Linux CI, mock runs) ``_read_material_name`` could
    never read its database out-parameter back, so it silently reported
    ``None``. This keeps the contract on both platforms.
    """

    __slots__ = ("value",)

    def __init__(self, value: Any) -> None:
        self.value = value

    def __eq__(self, other: Any) -> bool:
        """Compare equal to the seeded value, so callers can treat it as one."""
        if isinstance(other, _ByrefFallback):
            return bool(self.value == other.value)
        return bool(self.value == other)

    def __hash__(self) -> int:
        """Hash as the seeded value."""
        return hash(self.value)

    def __bool__(self) -> bool:
        """Truthiness follows the seeded value."""
        return bool(self.value)

    def __repr__(self) -> str:
        """Show the seeded value for readable assertion output."""
        return f"_ByrefFallback({self.value!r})"


def _byref_bstr() -> Any:
    """Return a byref string VARIANT for a SolidWorks ``String`` out-parameter.

    Under forced late binding an omitted out-parameter raises "Parameter not
    optional", and ``pythoncom.Missing`` cannot be converted to a COM VARIANT,
    so pass ``VARIANT(VT_BYREF | VT_BSTR, "")`` and read ``.value`` afterwards
    (e.g. ``IPartDoc::GetMaterialPropertyName2``'s ``Database``; confirmed live
    on R2026x).

    Returns:
        Any: The byref VARIANT, or a ``_ByrefFallback("")`` without pywin32.
    """
    variant_ctor = getattr(getattr(win32com, "client", None), "VARIANT", None)
    if not callable(variant_ctor):
        return _ByrefFallback("")
    return variant_ctor(
        int(getattr(pythoncom, "VT_BYREF", 0)) | int(getattr(pythoncom, "VT_BSTR", 0)),
        "",
    )


def _find_components(adapter: Any, assembly: Any, names: list[str]) -> dict[str, Any]:
    """The named top-level components of ``assembly``, as ``IComponent2``.

    Args:
        adapter: The connected adapter.
        assembly: The ``IAssemblyDoc`` dispatch.
        names: Instance names, e.g. ``["bracket-1", "pin-1"]``.

    Returns:
        dict[str, Any]: Name to wrapped component, one per name.

    Raises:
        Exception: When the components can't be read, or a name isn't there
            (the message lists what the assembly holds).
    """
    components = adapter._attempt(lambda: assembly.GetComponents(True), default=None)
    if not isinstance(components, (list, tuple)):
        raise Exception("Could not read the assembly's components")

    found: dict[str, Any] = {}
    for component in components:
        wrapped = _as_com(adapter, component, "IComponent2")
        if wrapped is None:
            continue
        name = adapter._attempt(lambda w=wrapped: w.Name2, default=None)
        if name and str(name) in names:
            found[str(name)] = wrapped

    missing = [n for n in names if n not in found]
    if missing:
        available = [
            str(
                adapter._attempt(
                    lambda c=c: _as_com(adapter, c, "IComponent2").Name2,
                    default="?",
                )
            )
            for c in components
        ]
        raise Exception(
            f"Component(s) not found: {', '.join(missing)}. "
            f"The assembly holds: {', '.join(available)}."
        )
    return found


def _component_state(adapter: Any, component: Any) -> dict[str, Any]:
    """Read what ``CompConfigProperties5`` sets, plus whether it is fixed."""
    visible = adapter._attempt(lambda: component.Visible, default=None)
    return {
        "fixed": adapter._attempt(lambda: bool(component.IsFixed()), default=None),
        "flexible": adapter._attempt(lambda: component.Solving == 1, default=None),
        "suppression": adapter._attempt(
            lambda: component.GetSuppression2(), default=None
        ),
        "visible": None if visible is None else visible == 1,
        "referenced_configuration": adapter._attempt(
            lambda: component.ReferencedConfiguration, default=None
        ),
        "exclude_from_bom": adapter._attempt(
            lambda: bool(component.ExcludeFromBOM), default=None
        ),
        "envelope": adapter._attempt(
            lambda: bool(component.IsEnvelope()), default=None
        ),
    }


def _select_component_face(
    adapter: Any,
    model: Any,
    component: Any,
    component_name: str,
    point: list[float],
    append: bool,
) -> None:
    """Select the face of ``component`` at ``point`` (its part coordinates, mm).

    Only that component's faces are searched, so coincident surfaces of two
    parts (a pin in its hole) can't be confused.

    Args:
        adapter: The connected adapter.
        model: The active assembly document.
        component: The ``IComponent2`` dispatch.
        component_name: Its instance name, for messages.
        point: ``[x, y, z]`` mm on the face, in the component's part coordinates.
        append: Add to the current selection.

    Raises:
        Exception: When no face of the component lies at the point, or it
            won't select.
    """
    from .face_selection import FaceEdgeSelector

    selector = FaceEdgeSelector(adapter)
    try:
        face = selector.face_at_point(selector.component_faces(component), point)
    except LookupError as exc:
        raise Exception(
            f"Face not found on {component_name} at {list(point)} mm (part "
            f"coordinates): {exc}"
        ) from exc
    sel_mgr = _sw_type_info.flagged(model.SelectionManager, "ISelectionMgr")
    select_data = adapter._attempt(lambda: sel_mgr.CreateSelectData(), default=None)
    handle = _sw_type_info.flagged(face.handle, "IEntity")
    if not adapter._attempt(lambda: handle.Select4(append, select_data), default=False):
        raise Exception(
            f"Failed to select the face of {component_name} at {list(point)} mm"
        )


def _byref_int() -> Any:
    """Return a byref long VARIANT for a SolidWorks out-parameter.

    See :func:`_byref_bstr` for why ``pythoncom.Missing`` does not work.

    Returns:
        Any: A ``VARIANT(VT_BYREF | VT_I4, 0)``, or ``0`` when pywin32 is
        unavailable (test/mock environments).
    """
    variant_ctor = getattr(getattr(win32com, "client", None), "VARIANT", None)
    if not callable(variant_ctor):
        return _ByrefFallback(0)
    return variant_ctor(
        int(getattr(pythoncom, "VT_BYREF", 0)) | int(getattr(pythoncom, "VT_I4", 0)), 0
    )


def _byref_variant() -> Any:
    """Return a byref VARIANT for an array/variant out-parameter.

    ``IModelDocExtension::GetWhatsWrong`` fills three of these (features,
    error codes, warning flags); confirmed live on R2026x that late binding
    accepts ``VARIANT(VT_BYREF | VT_VARIANT, None)`` and exposes the result on
    ``.value``. ``pythoncom.Missing`` is rejected ("can not be converted to a
    COM VARIANT").

    Returns:
        Any: The byref VARIANT, or a ``_ByrefFallback(None)`` without pywin32.
    """
    variant_ctor = getattr(getattr(win32com, "client", None), "VARIANT", None)
    if not callable(variant_ctor):
        return _ByrefFallback(None)
    return variant_ctor(
        int(getattr(pythoncom, "VT_BYREF", 0))
        | int(getattr(pythoncom, "VT_VARIANT", 0)),
        None,
    )


def _byref_bool() -> Any:
    """Return a byref bool VARIANT (e.g. ``IFeature::GetErrorCode2(IsWarning)``).

    Returns:
        Any: The byref VARIANT, or a ``_ByrefFallback(False)`` without pywin32.
    """
    variant_ctor = getattr(getattr(win32com, "client", None), "VARIANT", None)
    if not callable(variant_ctor):
        return _ByrefFallback(False)
    return variant_ctor(
        int(getattr(pythoncom, "VT_BYREF", 0)) | int(getattr(pythoncom, "VT_BOOL", 0)),
        False,
    )


def _byref_double() -> Any:
    """Return a byref double VARIANT for a SolidWorks ``Double`` out-parameter.

    ``IBody2::GetExtremePoint`` reports its point through three of these. See
    :func:`_byref_bstr` for why ``pythoncom.Missing`` does not work.

    Returns:
        Any: A ``VARIANT(VT_BYREF | VT_R8, 0.0)``, or a ``_ByrefFallback(0.0)``
        without pywin32.
    """
    variant_ctor = getattr(getattr(win32com, "client", None), "VARIANT", None)
    if not callable(variant_ctor):
        return _ByrefFallback(0.0)
    return variant_ctor(
        int(getattr(pythoncom, "VT_BYREF", 0)) | int(getattr(pythoncom, "VT_R8", 0)),
        0.0,
    )


def _doc_type(adapter: Any) -> int | None:
    """Return the active document's type: 1 part, 2 assembly, 3 drawing.

    ``GetType`` is one of the members pywin32 late binding may expose as either
    a bound method or a plain value, so calling it directly returns ``None`` on
    some documents.  ``_get_attr_or_call`` handles both shapes.

    Args:
        adapter: A connected ``PyWin32Adapter``.

    Returns:
        int | None: The document type, or ``None`` when it cannot be read.
    """
    value = adapter._attempt(
        lambda: adapter._get_attr_or_call(adapter.currentModel, "GetType"),
        default=None,
    )
    return int(value) if isinstance(value, (int, float)) else None


def _payload_dict(data: Any) -> dict[str, Any]:
    """Coerce a tool payload into a plain dict.

    ``tools/analysis.py`` hands the adapter ``input_data.model_dump()``, but a
    direct call from a test or script may pass the model itself or nothing.

    Args:
        data: A dict, a Pydantic model, or ``None``.

    Returns:
        dict[str, Any]: The payload as a dict; empty when nothing was given.
    """
    if data is None:
        return {}
    if isinstance(data, dict):
        return data
    dump = getattr(data, "model_dump", None)
    if callable(dump):
        return cast("dict[str, Any]", dump())
    return {key: value for key, value in vars(data).items() if not key.startswith("_")}


def _interference_details(adapter: Any, interferences: Any) -> list[dict[str, Any]]:
    """Describe each interference: the components involved and the overlap.

    ``IInterference::Volume`` is in cubic metres and is converted to mm^3 to
    match every other volume this adapter reports.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        interferences: The sequence returned by ``GetInterferences``.

    Returns:
        list[dict[str, Any]]: One entry per interference. Empty when the
        sequence is absent, which is what SolidWorks returns for a clean
        assembly.
    """
    if not isinstance(interferences, (list, tuple)):
        return []

    details: list[dict[str, Any]] = []
    for item in interferences:
        wrapped = _as_com(adapter, item, "IInterference")
        if wrapped is None:
            continue

        volume_m3 = adapter._attempt(lambda w=wrapped: w.Volume, default=None)
        try:
            volume_mm3 = (
                round(float(volume_m3) * 1e9, 6) if volume_m3 is not None else None
            )
        except (TypeError, ValueError):
            volume_mm3 = None

        component_count = adapter._attempt(
            lambda w=wrapped: w.GetComponentCount(), default=None
        )
        # ``Components`` is a property, not a method. ``GetComponents()``
        # does not exist on IInterference and ``IGetComponents(n)`` rejects
        # its own documented argument with "Invalid number of parameters".
        raw_components = adapter._attempt(lambda w=wrapped: w.Components, default=None)

        names: list[str] = []
        if isinstance(raw_components, (list, tuple)):
            for component in raw_components:
                comp = _as_com(adapter, component, "IComponent2")
                if comp is None:
                    continue
                name = adapter._attempt(lambda c=comp: c.Name2, default=None)
                names.append(str(name) if name else "<unnamed>")

        entry: dict[str, Any] = {
            "components": names,
            "component_count": int(component_count) if component_count else len(names),
            "volume_mm3": volume_mm3,
            # Bodies of one multibody part overlapping each other: SOLIDWORKS
            # names the same component twice.
            "within_one_component": len(names) > 1 and len(set(names)) == 1,
            "is_fastener": bool(
                adapter._attempt(lambda w=wrapped: w.IsFastener, default=False)
            ),
        }
        entry.update(_overlap_box(adapter, wrapped))
        details.append(entry)
    return details


def _overlap_box(adapter: Any, interference: Any) -> dict[str, Any]:
    """Where the overlap is: the box of ``GetInterferenceBody()``, in mm.

    Measured live (SOLIDWORKS 2025): the body is the overlap volume in
    assembly space, so two pairs between the same components (one multibody
    part against another) are told apart by where they are.
    """
    _sw_type_info.flag_methods(interference, "IInterference")
    body = adapter._attempt(lambda: interference.GetInterferenceBody(), default=None)
    body = _as_com(adapter, body, "IBody2") if body is not None else None
    box = adapter._attempt(lambda: list(body.GetBodyBox()), default=None)
    if not box or len(box) != 6:
        return {"box_mm": None, "center_mm": None}
    mm = [round(float(v) * 1000, 4) for v in box]
    return {
        "box_mm": mm,
        "center_mm": [round((mm[i] + mm[i + 3]) / 2, 4) for i in range(3)],
    }


def _component_pairs(
    adapter: Any, assembly: Any, top_level: bool = True
) -> list[tuple[str, Any]]:
    """Return an assembly's components as ``(name, dispatch)``.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        assembly: The assembly document, flagged for ``IAssemblyDoc``.
        top_level: Leave out the components inside sub-assemblies.

    Returns:
        list[tuple[str, Any]]: Component name and its ``IComponent2``
        dispatch. A component whose dispatch cannot be wrapped is reported
        as ``("<unnamed>", None)`` so callers still see the correct count.
    """
    components = adapter._attempt(
        lambda: assembly.GetComponents(top_level), default=None
    )
    if not isinstance(components, (list, tuple)):
        return []

    pairs: list[tuple[str, Any]] = []
    for component in components:
        wrapped = _as_com(adapter, component, "IComponent2")
        if wrapped is None:
            pairs.append(("<unnamed>", None))
            continue
        name = adapter._attempt(lambda c=wrapped: c.Name2, default=None)
        if not name:
            name = adapter._attempt(lambda c=wrapped: c.GetPathName(), default=None)
        pairs.append((str(name) if name else "<unnamed>", wrapped))
    return pairs


def is_count(value: Any) -> bool:
    """Whether ``value`` is a number of things: an int, not a bool, not negative."""
    return type(value) is int and value >= 0


def _component_count(adapter: Any, assembly: Any, top_level: bool = True) -> int | None:
    """How many components the assembly has, or ``None`` when that is unknown.

    ``GetComponents`` gives ``None`` for an empty assembly and also when the
    call fails, so an empty one counts only when ``GetComponentCount`` says 0.
    """
    components = adapter._attempt(
        lambda: assembly.GetComponents(top_level), default=None
    )
    if isinstance(components, (list, tuple)):
        return len(components)
    count = adapter._attempt(
        lambda: assembly.GetComponentCount(top_level), default=None
    )
    return 0 if is_count(count) and count == 0 else None


def _known_component_pairs(adapter: Any, assembly: Any) -> list[tuple[str, Any]]:
    """``_component_pairs``, refusing to call an unread assembly empty.

    Raises:
        RuntimeError: When SOLIDWORKS gave neither components nor a count of 0.
    """
    pairs = _component_pairs(adapter, assembly)
    if not pairs and _component_count(adapter, assembly) is None:
        raise RuntimeError(
            "SOLIDWORKS did not give the assembly's components, so how many there "
            "are is unknown."
        )
    return pairs


def _component_names(adapter: Any, assembly: Any) -> list[str]:
    """Return the names of an assembly's top-level components.

    ``AddComponent*`` can return an object having added nothing, so the
    component list is the ground truth for whether an insert worked.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        assembly: The assembly document, flagged for ``IAssemblyDoc``.

    Returns:
        list[str]: Component names, empty when the assembly holds none.
    """
    return [name for name, _ in _component_pairs(adapter, assembly)]


def _components_asked_for(adapter: Any, assembly: Any, wanted: list[str]) -> list[str]:
    """``wanted`` as the assembly names them, at any level (case ignored).

    Raises:
        LookupError: Naming the unknown ones and the top-level components.
    """
    top = _component_names(adapter, assembly)
    names = top + [n for n, _ in _component_pairs(adapter, assembly, top_level=False)]
    folded = {name.casefold() for name in names}
    pick(top, [w for w in wanted if w.casefold() not in folded])
    return pick(names, wanted)


def _incomplete_interferences(
    count: int, details: list[dict[str, Any]], named: bool
) -> str | None:
    """Why the details cannot be filtered without hiding a clash, or ``None``."""
    unnamed = sum(
        not item["components"] or "<unnamed>" in item["components"] for item in details
    )
    if len(details) >= count and not (named and unnamed):
        return None
    return (
        f"SOLIDWORKS found {count} interference(s) but described only "
        f"{len(details) - (unnamed if named else 0)} of them, so they cannot be "
        "filtered. Check again without components and min_volume_mm3."
    )


def _set_interference_options(manager: Any, options: dict[str, bool]) -> None:
    """Set the options that decide what counts as interference, and read them back.

    An option SOLIDWORKS refused was skipped silently, so the check answered a
    different question (touching faces left out, say) and could read as clear.

    Raises:
        RuntimeError: Naming the option that did not take.
    """
    for name, value in options.items():
        read: Any = None
        try:
            setattr(manager, name, value)
            read = getattr(manager, name)
        except Exception as exc:
            raise RuntimeError(
                f"SOLIDWORKS did not take the interference option {name} = {value} "
                f"({exc}), so nothing was checked."
            ) from exc
        if not isinstance(read, (bool, int)) or bool(read) != value:
            raise RuntimeError(
                f"SOLIDWORKS did not take the interference option {name} = {value} "
                f"(it reads {read!r}), so nothing was checked."
            )


def _as_com(adapter: Any, obj: Any, interface: str) -> Any:
    """Wrap a raw dispatch and flag its methods for an interface.

    Objects handed back inside arrays (``GetViews`` and friends) arrive as raw
    ``PyIDispatch``.  Method flagging is a no-op on those, so every call
    against them raises until they are wrapped through ``dynamic.Dispatch``.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        obj: The raw dispatch.
        interface: Interface name, e.g. ``"IView"``.

    Returns:
        Any: The wrapped, flagged object, or ``None``.
    """
    wrapped = adapter._attempt(lambda: _dynamic.Dispatch(obj), default=None)
    if wrapped is None:
        return None
    adapter._attempt(
        lambda: _sw_type_info.flag_methods(wrapped, interface), default=None
    )
    return wrapped


# --- Document unit system -------------------------------------------------
# swUserPreferenceIntegerValue_e - values transcribed from swconst.tlb on a
# live SW 2026 (3DEXPERIENCE R2026x) install; the published API help does not
# print the integers and they are NOT the "obvious" small numbers.
_SW_PREF_UNIT_SYSTEM = 263
_SW_PREF_UNITS_LINEAR = 47
_SW_PREF_UNITS_LINEAR_DECIMALS = 49
# swUserPreferenceOption_e.swDetailingNoOptionSpecified
_SW_PREF_OPTION_NONE = 0
# swUnitSystem_e.swUnitSystem_Custom
_SW_UNIT_SYSTEM_CUSTOM = 4

# unit-system token -> (swUnitSystem_e, swLengthUnit_e)
#   swUnitSystem_e: CGS=1 MKS=2 IPS=3 Custom=4 MMGS=5
#   swLengthUnit_e: swMM=0 swCM=1 swMETER=2 swINCHES=3 swFEET=4
_SW_UNIT_SYSTEMS: dict[str, tuple[int, int]] = {
    "mm": (5, 0),
    "cm": (1, 1),
    "m": (2, 2),
    "in": (3, 3),
    "ft": (4, 4),
}
# Accepted aliases normalised to the canonical token above.
_SW_UNIT_ALIASES: dict[str, str] = {
    "mm": "mm",
    "millimeter": "mm",
    "millimeters": "mm",
    "millimetre": "mm",
    "millimetres": "mm",
    "cm": "cm",
    "centimeter": "cm",
    "centimeters": "cm",
    "m": "m",
    "meter": "m",
    "meters": "m",
    "metre": "m",
    "metres": "m",
    "in": "in",
    "inch": "in",
    "inches": "in",
    '"': "in",
    "ft": "ft",
    "foot": "ft",
    "feet": "ft",
    "'": "ft",
}


def _normalise_unit_system(unit_system: str) -> str | None:
    """Map a user-supplied unit token onto a canonical key of ``_SW_UNIT_SYSTEMS``.

    Args:
        unit_system: e.g. ``"mm"``, ``"inch"``, ``"Millimeters"``.

    Returns:
        str | None: ``"mm" | "cm" | "m" | "in" | "ft"``, or ``None`` when
        the token is not recognised.
    """
    return _SW_UNIT_ALIASES.get((unit_system or "").strip().lower())


def _pref_int(adapter: Any, ext: Any, pref: int) -> int | None:
    """Read one ``IModelDocExtension`` integer user preference.

    Args:
        adapter: A connected adapter (for ``_attempt``).
        ext: The document's ``IModelDocExtension`` dispatch.
        pref: A ``swUserPreferenceIntegerValue_e`` value.

    Returns:
        int | None: The preference value, or ``None`` when the COM call
        fails or returns a non-numeric result.
    """
    value = adapter._attempt(
        lambda: ext.GetUserPreferenceInteger(pref, _SW_PREF_OPTION_NONE),
        default=None,
    )
    return int(value) if isinstance(value, (int, float)) else None


def _apply_unit_system(adapter: Any, model: Any, unit_system: str) -> dict[str, Any]:
    """Set a document's linear unit system and confirm it actually took.

    ``IModelDocExtension::SetUserPreferenceInteger`` accepts the
    ``swUnitSystem`` write and returns quietly even on builds where the
    document's unit system does not move (observed on SW 2026 / 3DEXPERIENCE
    against an assembly). The change is therefore verified by reading the
    *unit-system preference itself* (``swUnitSystem`` = slot 263) back after
    a rebuild - not the ``swUnitsLinear`` slot, which echoes whatever was
    written regardless of whether the document honoured it.

    For the ``mm`` / ``cm`` / ``m`` / ``in`` presets only ``swUnitSystem`` is
    set and the preset drives the linear unit. ``ft`` has no preset, so it is
    applied as ``swUnitSystem_Custom`` plus an explicit ``swUnitsLinear``.

    Args:
        adapter: A connected adapter.
        model: The ``IModelDoc2`` to modify.
        unit_system: Already-normalised token (key of ``_SW_UNIT_SYSTEMS``).

    Returns:
        dict[str, Any]: ``unit_system``; ``applied_unit_system`` /
        ``applied_length_unit`` (the swUnitSystem_e / swLengthUnit_e targets);
        ``observed_unit_system`` / ``observed_length_unit`` (what the document
        reports afterwards); ``set_call_ok`` (bool the COM call returned);
        and ``verified`` (``True`` only when the document's own unit-system
        preference now equals the target; ``None`` when it could not be read).

    Raises:
        Exception: When the extension is unavailable, or the readback shows
            the document did not adopt the requested unit system.
    """
    system_value, length_value = _SW_UNIT_SYSTEMS[unit_system]
    is_custom = system_value == _SW_UNIT_SYSTEM_CUSTOM
    ext = adapter._attempt(lambda: model.Extension, default=None)
    if ext is None:
        raise Exception("Document has no Extension; cannot set units")

    before_system = _pref_int(adapter, ext, _SW_PREF_UNIT_SYSTEM)
    before_linear = _pref_int(adapter, ext, _SW_PREF_UNITS_LINEAR)

    set_system_ok = adapter._attempt(
        lambda: ext.SetUserPreferenceInteger(
            _SW_PREF_UNIT_SYSTEM, _SW_PREF_OPTION_NONE, system_value
        ),
        default=None,
    )
    set_linear_ok: Any = None
    if is_custom:
        set_linear_ok = adapter._attempt(
            lambda: ext.SetUserPreferenceInteger(
                _SW_PREF_UNITS_LINEAR, _SW_PREF_OPTION_NONE, length_value
            ),
            default=None,
        )

    # Nudge SolidWorks to apply and to flag the document dirty.
    adapter._attempt(lambda: model.EditRebuild3(), default=None)
    adapter._attempt(lambda: model.GraphicsRedraw2(), default=None)
    adapter._attempt(lambda: model.SetSaveFlag(), default=None)

    after_system = _pref_int(adapter, ext, _SW_PREF_UNIT_SYSTEM)
    after_linear = _pref_int(adapter, ext, _SW_PREF_UNITS_LINEAR)

    if after_system is None:
        verified: bool | None = None
    else:
        verified = after_system == system_value
        if is_custom and verified:
            verified = after_linear == length_value

    result = {
        "unit_system": unit_system,
        "applied_unit_system": system_value,
        "applied_length_unit": length_value,
        "observed_unit_system": after_system,
        "observed_length_unit": after_linear,
        "unit_system_before": before_system,
        "length_unit_before": before_linear,
        "set_call_ok": bool(set_system_ok) if set_system_ok is not None else None,
        "set_linear_call_ok": (
            bool(set_linear_ok) if set_linear_ok is not None else None
        ),
        "verified": verified,
    }

    if verified is False:
        raise Exception(
            f"Unit system '{unit_system}' (swUnitSystem={system_value}) was not "
            f"adopted: SetUserPreferenceInteger returned {result['set_call_ok']!r}, "
            f"and the document still reports swUnitSystem={after_system}, "
            f"swUnitsLinear={after_linear} (was {before_system}/{before_linear})."
        )

    return result


# --- Open-document enumeration ------------------------------------------
_DOC_TYPE_NAMES: dict[int, str] = {1: "Part", 2: "Assembly", 3: "Drawing"}

# --- Multibody / drawing detailing -------------------------------------
# swBodyType_e.swSolidBody
_SW_SOLID_BODY = 0
# swAutoInsertCenterMarkTypes_e - bitmask for IView::AutoInsertCenterMarks2
_SW_CM_TYPE_HOLE = 1
_SW_CM_TYPE_FILLET = 2
_SW_CM_TYPE_SLOT = 4
# swCenterMarkStyle_e.swCenterMark_Single
_SW_CM_STYLE_SINGLE = 2

# swAnnotationType_e.swCenterMarkSym — annotation type value for centre-mark
# annotations auto-inserted by IView::AutoInsertCenterMarks2. There is no
# member literally named "swAnnotationCenterMark" in swAnnotationType_e; that
# name was a guess and 17 is actually swWeldBeadSymbol, which would have
# reproduced the 0/0/0 bug on drawings with no weld beads (and silently
# miscounted weld bead symbols as centre marks on drawings that have any).
# Value confirmed against the published swconst enum (swAnnotationType_e):
# https://help.solidworks.com/2026/english/api/swconst/SolidWorks.Interop.swconst~SolidWorks.Interop.swconst.swAnnotationType_e.html
_SW_ANNOTATION_CENTER_MARK = 13


def _variant_array(element_vt: int, values: Any) -> Any:
    """Wrap a Python sequence as a SAFEARRAY VARIANT for a SolidWorks call.

    pywin32 late binding otherwise unpacks a bare list into positional
    arguments, so SolidWorks array parameters (``CreateSaveBodyFeature``'s
    bodies/paths, sketch entity lists, ...) need a single ``VT_ARRAY``
    VARIANT.

    Args:
        element_vt: The element type flag, e.g. ``pythoncom.VT_DISPATCH`` or
            ``pythoncom.VT_BSTR``.
        values: The sequence of elements.

    Returns:
        Any: ``VARIANT(VT_ARRAY | element_vt, list(values))``, or the plain
        list when pywin32 is unavailable (test/mock environments).
    """
    variant_ctor = getattr(getattr(win32com, "client", None), "VARIANT", None)
    array_flag = getattr(pythoncom, "VT_ARRAY", 0)
    if not callable(variant_ctor) or not array_flag:
        return list(values)
    return variant_ctor(int(array_flag) | int(element_vt), list(values))


def _resolve_drawing_view(adapter: Any, drawing: Any, view_name: str) -> Any:
    """Return the ``IView`` on the active drawing whose name matches.

    Walks ``IDrawingDoc::GetViews`` (a list of sheets, each shaped
    ``(sheet, view, view, ...)``) the same way :func:`_view_names` does. The
    match is case-insensitive.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        drawing: The drawing document, flagged for ``IDrawingDoc``.
        view_name: The drawing-view name to look for.

    Returns:
        Any: The flagged ``IView`` dispatch, or ``None`` when nothing matches.
    """
    target = str(view_name or "").strip().lower()
    if not target:
        return None
    sheets = adapter._attempt(lambda: drawing.GetViews(), default=None)
    if not isinstance(sheets, (list, tuple)):
        return None
    for sheet in sheets:
        views = sheet if isinstance(sheet, (list, tuple)) else [sheet]
        for index, view in enumerate(views):
            if index == 0 and isinstance(sheet, (list, tuple)):
                continue
            wrapped = _as_com(adapter, view, "IView")
            if wrapped is None:
                continue
            name = adapter._attempt(lambda w=wrapped: w.GetName2(), default=None)
            if name and str(name).lower() == target:
                return wrapped
    return None


def _coerce_dispatch_sequence(raw: Any) -> list[Any]:
    """Normalise ``ISldWorks::GetDocuments`` output into a list of dispatches.

    Depending on the SolidWorks build and how many documents are open,
    ``GetDocuments`` returns ``None``, a single ``IModelDoc2``, or a
    tuple/list of them.

    Args:
        raw: Whatever ``GetDocuments()`` returned.

    Returns:
        list[Any]: Zero or more non-``None`` dispatches.
    """
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [d for d in raw if d is not None]
    return [raw]


def _session_documents(app: Any) -> list[Any]:
    """The open documents, wrapped (``_wrapped_documents``)."""
    return _wrapped_documents(app.GetDocuments())


def _wrapped_documents(listed: Any) -> list[Any]:
    """Wrap raw dispatches from GetDocuments and flag zero-argument methods."""
    docs = _coerce_dispatch_sequence(listed)
    raw_dispatch = getattr(_dynamic, "PyIDispatchType", ())
    return [
        _sw_type_info.flagged(
            _dynamic.Dispatch(doc) if isinstance(doc, raw_dispatch) else doc,
            "IModelDoc2",
        )
        for doc in docs
    ]


def _open_document_names(adapter: Any) -> set[str] | None:
    """Paths and titles of the open documents in lower case; None if unreadable."""
    docs = adapter._attempt(lambda: _session_documents(adapter.swApp), default=None)
    if docs is None:
        return None
    names = {
        adapter._attempt(lambda d=doc, m=member: adapter._get_attr_or_call(d, m))
        for doc in docs
        for member in ("GetPathName", "GetTitle")
    }
    return {str(name).lower() for name in names if name}


def _close_save_body_leftovers(
    adapter: Any, part: Any, target: str, before: set[str] | None
) -> None:
    """Close what ``CreateSaveBodyFeature`` left open and go back to ``part``.

    It opens the part it wrote and, whatever assembly name it is given, a new
    assembly that becomes the active document (COM pitfall #145). Only those
    two are closed, and only when ``before`` shows they were not open already.

    Args:
        adapter: A connected adapter.
        part: The part the body was saved from.
        target: Full path of the file that was written.
        before: ``_open_document_names`` from before the call.
    """
    app = adapter.swApp
    stay = open_name(adapter, part)
    if not before or not stay or stay.lower() not in before:
        return
    docs = adapter._attempt(lambda: _session_documents(app), default=None) or []
    assemblies, written = [], []
    for doc in docs:
        name = open_name(adapter, doc)
        if not name or name.lower() in before:
            continue
        if os.path.normcase(name) == os.path.normcase(target):
            written.append(name)
        elif not adapter._get_attr_or_call(doc, "GetPathName") and (
            adapter._get_attr_or_call(doc, "GetType") == 2
        ):
            assemblies.append(name)
    for name in (*assemblies, *written):
        adapter._attempt(lambda n=name: app.CloseDoc(n))
    adapter._attempt(lambda: app.ActivateDoc3(stay, False, 0, _byref_int()))


def _describe_open_document(
    adapter: Any,
    doc: Any,
    active_title: str | None,
    active_path: str | None,
) -> dict[str, Any]:
    """Summarise one open document: title, path, type and whether it is active.

    Args:
        adapter: A connected adapter (for ``_get_attr_or_call``).
        doc: An ``IModelDoc2`` dispatch.
        active_title: Title of ``ISldWorks::ActiveDoc``, if known.
        active_path: Path of ``ISldWorks::ActiveDoc``, if known.

    Returns:
        dict[str, Any]: ``title``, ``path``, ``type`` and ``is_active``.
    """
    title = adapter._attempt(
        lambda: adapter._get_attr_or_call(doc, "GetTitle"), default=None
    )
    path = adapter._attempt(
        lambda: adapter._get_attr_or_call(doc, "GetPathName"), default=None
    )
    type_raw = adapter._attempt(
        lambda: adapter._get_attr_or_call(doc, "GetType"), default=None
    )
    type_name = _DOC_TYPE_NAMES.get(
        int(type_raw) if isinstance(type_raw, (int, float)) else -1, "Unknown"
    )
    if path and active_path:
        is_active = str(path).lower() == str(active_path).lower()
    elif (path and active_path == "") or (active_path and path == ""):
        # One is saved and the other never was, whatever their titles say.
        is_active = False
    else:
        is_active = bool(title) and str(title) == str(active_title)
    return {
        "title": str(title) if title else None,
        "path": str(path) if path else "",
        "type": type_name,
        "is_active": is_active,
    }


# --- Geometry summary ------------------------------------------------------
# Read-only helpers for ``get_model_geometry_summary``. None of them rebuilds
# the model or touches the selection (COM pitfall #23), so the summary can be
# read immediately before a feature call.

_FEATURE_WALK_MEMBERS = (
    "GetTypeName2",
    "GetNextFeature",
    "GetFirstSubFeature",
    "GetNextSubFeature",
    "IsSuppressed",
)

#: The six ``GetExtremePoint`` directions, as (axis, is_max, direction).
_EXTREME_DIRECTIONS = (
    (0, False, (-1.0, 0.0, 0.0)),
    (0, True, (1.0, 0.0, 0.0)),
    (1, False, (0.0, -1.0, 0.0)),
    (1, True, (0.0, 1.0, 0.0)),
    (2, False, (0.0, 0.0, -1.0)),
    (2, True, (0.0, 0.0, 1.0)),
)


def _box_from_metres(raw: Any, method: str) -> dict[str, Any] | None:
    """Turn a SolidWorks ``[x1, y1, z1, x2, y2, z2]`` box in metres into mm.

    Args:
        raw: The six-value box, or anything else.
        method: How the box was measured, reported back to the caller.

    Returns:
        dict[str, Any] | None: ``min``, ``max``, ``size`` (mm) and ``method``,
        or ``None`` when ``raw`` is not a six-number box.
    """
    if not isinstance(raw, (list, tuple)) or len(raw) < 6:
        return None
    if not all(isinstance(v, (int, float)) for v in raw[:6]):
        return None
    values = [float(v) * 1000.0 for v in raw[:6]]
    low = [min(values[i], values[i + 3]) for i in range(3)]
    high = [max(values[i], values[i + 3]) for i in range(3)]
    return {
        "min": [round(v, 4) for v in low],
        "max": [round(v, 4) for v in high],
        "size": [round(high[i] - low[i], 4) for i in range(3)],
        "method": method,
    }


def _solid_bodies(adapter: Any, part: Any) -> list[Any] | None:
    """Return the part's solid bodies as wrapped ``IBody2`` dispatches.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        part: The part document, flagged for ``IPartDoc``.

    Returns:
        list[Any] | None: The bodies (possibly empty), or ``None`` when
        ``GetBodies2`` could not be read at all. A part with no bodies yet
        answers null rather than an empty array, so null without an error
        is an empty list.
    """
    raw, error = adapter._attempt_with_error(
        lambda: part.GetBodies2(_SW_SOLID_BODY, False)
    )
    if error is not None:
        return None
    if raw is None:
        return []
    items = list(raw) if isinstance(raw, (list, tuple)) else [raw]
    return [_as_com(adapter, body, "IBody2") or body for body in items if body]


NO_SOLID_BODY_MESSAGE = (
    "The part has no solid body to weigh: its feature tree is rolled back or a "
    "feature failed"
)


def _require_solid_body(adapter: Any) -> None:
    """Raise when the active part has no solid body.

    A part whose tree was left rolled back (a feature edit interrupted between
    ``AccessSelections`` and ``ModifyDefinition``) has none, so mass
    properties come back empty; say why instead of "failed".

    Args:
        adapter: A connected ``PyWin32Adapter``.

    Raises:
        RuntimeError: The active document is a part with no solid body.
    """
    if _doc_type(adapter) != 1:
        return
    part = _sw_type_info.flagged(adapter.currentModel, "IPartDoc")
    if _solid_bodies(adapter, part) == []:
        raise RuntimeError(NO_SOLID_BODY_MESSAGE)


def _extreme_point_box(adapter: Any, bodies: list[Any]) -> dict[str, Any] | None:
    """Tight bounding box from each body's six extreme points.

    ``GetPartBox`` can be loose on curved faces; ``GetExtremePoint`` returns
    the actual farthest point of the body in a direction.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        bodies: Wrapped ``IBody2`` dispatches.

    Returns:
        dict[str, Any] | None: The box, or ``None`` when there are no bodies
        or any extreme point could not be read.
    """
    if not bodies:
        return None
    low = [float("inf")] * 3
    high = [float("-inf")] * 3
    for body in bodies:
        for axis, is_max, direction in _EXTREME_DIRECTIONS:
            out = (_byref_double(), _byref_double(), _byref_double())
            found = adapter._attempt(
                lambda b=body, d=direction, o=out: b.GetExtremePoint(*d, *o),
                default=None,
            )
            value = out[axis].value
            if not found or not isinstance(value, (int, float)):
                return None
            if is_max:
                high[axis] = max(high[axis], float(value))
            else:
                low[axis] = min(low[axis], float(value))
    return _box_from_metres([*low, *high], "extreme_points")


def _bodies_volume_mm3(adapter: Any, bodies: list[Any] | None) -> float | None:
    """Sum the solid bodies' volumes, independent of the selection.

    ``IModelDocExtension.CreateMassProperty`` computes for the current
    selection and returns no volume while a sketch or plane is selected,
    which is the state a feature call runs in. ``IBody2.GetMassProperties``
    reads each body directly; element 3 of its array is the volume in m³.
    The density argument only affects mass, which is not used here.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        bodies: Wrapped ``IBody2`` dispatches, ``[]`` for an empty part.

    Returns:
        float | None: Volume in mm³ (``0.0`` for no bodies), or ``None`` when
        the bodies or any body's volume could not be read.
    """
    if bodies is None:
        return None
    total = 0.0
    for body in bodies:
        props = adapter._attempt(lambda b=body: b.GetMassProperties(1.0), default=None)
        if not isinstance(props, (list, tuple)) or len(props) < 4:
            return None
        volume = props[3]
        if not isinstance(volume, (int, float)):
            return None
        total += float(volume)
    return round(total * 1e9, 4)


def _mass_property(adapter: Any, model: Any) -> Any:
    """A fresh ``IMassProperty`` for ``model``, or ``None``.

    Under late binding an unflagged ``CreateMassProperty`` answers "Member not
    found" (COM pitfall #99), and so would ``GetMomentOfInertia``.

    ``Mass`` is read here first, on purpose: when ``Volume`` is the first value
    read, SOLIDWORKS works the mass and inertia out with a density of 1
    (measured on 2025 SP5: 0.00002 kg for a 0.156 kg block; COM pitfall #141).
    """
    extension = adapter._attempt(lambda: model.Extension, default=None)
    flag(adapter, extension, "CreateMassProperty")
    mass_props = adapter._attempt(lambda: extension.CreateMassProperty(), default=None)
    if mass_props:
        flag(adapter, mass_props, "GetMomentOfInertia")
        adapter._attempt(lambda: mass_props.Mass, default=None)
    return mass_props


def _mass_array(adapter: Any, model: Any) -> list[float] | None:
    """``GetMassProperties``: a tuple attribute or, on some versions, a call.

    ``[CX, CY, CZ, volume, area, mass, MomXX, MomYY, MomZZ, MomXY, MomZX,
    MomYZ]`` in SI units, or ``None``.
    """
    raw = adapter._attempt(lambda: model.GetMassProperties, default=None)
    if callable(raw):
        raw = adapter._attempt(raw, default=None)
    return list(raw) if isinstance(raw, (list, tuple)) else None


def _inertia(tensor: Any, array: list[float] | None) -> dict[str, float]:
    """The moments of inertia in kg·m², or ``{}`` when neither source has them.

    Args:
        tensor: ``GetMomentOfInertia``: ``[Lxx, Lxy, Lxz, Lyx, ..., Lzz]``.
        array: The ``_mass_array`` values.
    """
    names = ("Ixx", "Iyy", "Izz", "Ixy", "Ixz", "Iyz")
    if isinstance(tensor, (list, tuple)) and len(tensor) >= 9:
        return dict(zip(names, (tensor[i] for i in (0, 4, 8, 1, 2, 5)), strict=True))
    if array is not None and len(array) >= 12:
        return dict(zip(names, array[6:12], strict=True))
    return {}


def _model_volume_mm3(adapter: Any, model: Any) -> float | None:
    """Read the model's volume without forcing a rebuild.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        model: The active ``IModelDoc2``.

    Returns:
        float | None: Volume in mm³, or ``None`` when it cannot be read.
    """
    mass_props = _mass_property(adapter, model)
    if mass_props is None:
        return None
    volume = adapter._attempt(lambda: mass_props.Volume, default=None)
    if not isinstance(volume, (int, float)):
        return None
    return round(float(volume) * 1e9, 4)


#: ``_attempt``'s answer to a call that failed (``None`` is an answer).
_FAILED = object()


def _answer(adapter: Any, call: Any) -> Any:
    """What a tree-walk call returns.

    Raises:
        LookupError: When the call fails: the walk would stop early and its
            count would be too low.
    """
    value = adapter._attempt(call, default=_FAILED)
    if value is _FAILED:
        raise LookupError("The feature tree could not be read to its end.")
    return value


def _sub_features(adapter: Any, parent: Any) -> list[Any]:
    """Return a feature's sub-features, each flagged for the tree walk.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        parent: The parent ``IFeature``.

    Returns:
        list[Any]: The sub-features in tree order.

    Raises:
        LookupError: When a call fails.
    """
    children: list[Any] = []
    child = _answer(adapter, lambda: parent.GetFirstSubFeature())
    while child is not None:
        if len(children) >= 10000:
            raise LookupError("The feature tree does not end.")
        adapter._attempt(
            lambda c=child: _sw_type_info.flag_members(c, *_FEATURE_WALK_MEMBERS),
            default=0,
        )
        children.append(child)
        child = _answer(adapter, lambda c=child: c.GetNextSubFeature())
    return children


def _count_mates(adapter: Any, mate_group: Any) -> int:
    """Count the unsuppressed mates under the assembly's mate group.

    Mates are sub-features whose type name starts with ``Mate``; a mate
    folder (any ``...Folder`` type) is entered one level deep.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        mate_group: The ``MateGroup`` feature.

    Returns:
        int: The number of unsuppressed mates.

    Raises:
        LookupError: When a call fails.
    """
    count = 0
    for child in _sub_features(adapter, mate_group):
        kind = str(_answer(adapter, lambda c=child: c.GetTypeName2()) or "")
        members = _sub_features(adapter, child) if kind.endswith("Folder") else [child]
        for mate in members:
            mate_kind = str(_answer(adapter, lambda m=mate: m.GetTypeName2()) or "")
            if mate_kind.startswith("Mate") and not _answer(
                adapter, lambda m=mate: m.IsSuppressed()
            ):
                count += 1
    return count


def _assembly_mate_count(adapter: Any, model: Any) -> int | None:
    """Find the ``MateGroup`` feature and count its mates.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        model: The active assembly ``IModelDoc2``.

    Returns:
        int | None: The mate count (``0`` when there is no mate group), or
        ``None`` when the feature tree could not be read to its end.
    """
    feature = adapter._attempt(lambda: model.FirstFeature(), default=None)
    if feature is None:
        return None
    guard = 0
    try:
        while feature is not None:
            guard += 1
            if guard > 10000:
                return None
            adapter._attempt(
                lambda f=feature: _sw_type_info.flag_members(f, *_FEATURE_WALK_MEMBERS),
                default=0,
            )
            if _answer(adapter, lambda f=feature: f.GetTypeName2()) == "MateGroup":
                return _count_mates(adapter, feature)
            feature = _answer(adapter, lambda f=feature: f.GetNextFeature())
    except LookupError:
        return None
    return 0


class SolidWorksIOMixin:
    """Expose model open/save/create/configuration methods through a mixin."""

    @staticmethod
    def _adapter(obj: Any) -> Any:
        """Return the runtime adapter object for dynamic attribute access."""
        return cast(Any, obj)

    @staticmethod
    def _is_success(value: Any) -> bool:
        """Interpret SolidWorks save API return values consistently.

        Args:
            value: Return value from ``Save*`` COM calls.

        Returns:
            bool: ``True`` when return value indicates success.
        """
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value == 0
        return bool(value)

    def _resolve_template_path(
        self, preferred_indices: list[int], extension: str
    ) -> str | None:
        """Resolve a template path from SolidWorks user preference slots.

        Args:
            preferred_indices: Preference indices to probe in order.
            extension: Expected template extension such as ``.prtdot``.

        Returns:
            str | None: First existing template match, otherwise first non-empty
            path candidate, or ``None`` if nothing is configured.
        """
        adapter = self._adapter(self)
        existing_match: str | None = None
        first_non_empty: str | None = None
        app = adapter.swApp
        if app is None:
            return None

        for index in preferred_indices:
            template = adapter._attempt(
                lambda idx=index: app.GetUserPreferenceStringValue(idx)
            )
            if not template or not isinstance(template, str):
                continue
            if first_non_empty is None:
                first_non_empty = template
            if template.lower().endswith(extension.lower()) and os.path.exists(
                template
            ):
                existing_match = template
                break

        return existing_match or first_non_empty

    def _explicit_template_path(
        self, template: str | None, extension: str
    ) -> str | None:
        """Validate a template path the caller passed explicitly.

        A bad explicit template is an error rather than a silent fall back to
        the configured default, so the caller learns their template was not
        used.

        Args:
            template: Caller-supplied template path, or ``None``/blank.
            extension: Required template extension such as ``.prtdot``.

        Returns:
            str | None: The stripped path, or ``None`` when no template was
            given.

        Raises:
            Exception: When the path has the wrong extension or is not an
                existing file.
        """
        if template is None or not str(template).strip():
            return None
        path = str(template).strip()
        if not path.lower().endswith(extension):
            raise Exception(f"Template {path!r} is not a {extension} file")
        if not os.path.isfile(path):
            raise Exception(f"Template not found: {path}")
        return path

    def _set_title(self, model: Any, name: str | None) -> None:
        """Give a new, unsaved document ``name`` as its title, if one is given.

        A title SolidWorks refuses (one already open, say) leaves its own;
        the reply reads the title back either way.
        """
        if name is None or not str(name).strip():
            return
        adapter = self._adapter(self)
        adapter._attempt(
            lambda: _sw_type_info.flagged(model, "IModelDoc2").SetTitle2(
                str(name).strip()
            )
        )

    def _read_model_title(self, model: Any) -> str:
        """Read a model title regardless of COM exposing method or property.

        Args:
            model: SolidWorks model COM object.

        Returns:
            str: Best-effort model title, defaulting to ``"Untitled"``.
        """
        adapter = self._adapter(self)
        title = adapter._attempt(lambda: adapter._get_attr_or_call(model, "GetTitle"))
        if isinstance(title, str) and title:
            return title

        title_value = getattr(model, "Title", None)
        if isinstance(title_value, str) and title_value:
            return title_value

        return "Untitled"

    def _sync_current_model_from_active(self) -> Any:
        """Take ``ISldWorks::ActiveDoc`` when the session has no document yet.

        The adapter only tracks ``currentModel`` for documents opened or
        activated *through* a tool this session. A document opened in the
        SolidWorks UI leaves it ``None``, and a tool that reads it first would
        find no model (issue #91). A document already tracked is kept: after a
        switch in the UI the operation is refused instead, so that a tool never
        changes which document the next save writes (``document_identity``).

        ``ActiveDoc`` is a fresh, unflagged dispatch; it is flagged for its
        document type here so downstream zero-arg accessors (``GetTitle`` and
        friends) resolve as methods rather than property values that then
        raise when called (COM pitfall #5).

        Returns:
            Any: The tracked document, or ``None`` when nothing is open.
        """
        adapter = self._adapter(self)
        if adapter.currentModel is not None:
            return adapter.currentModel
        active_model = (
            getattr(adapter.swApp, "ActiveDoc", None)
            if adapter.is_connected()
            else None
        )
        if active_model is not None:
            doc_type = adapter._get_attr_or_call(active_model, "GetType")
            adapter._attempt(
                lambda: _sw_type_info.flag_doc(
                    active_model,
                    int(doc_type) if isinstance(doc_type, (int, float)) else 1,
                ),
                default=0,
            )
            track_document(adapter, active_model)
        return adapter.currentModel

    async def open_model(self, file_path: str) -> AdapterResult[SolidWorksModel]:
        """Open a SolidWorks model file and set it as active on the adapter.

        Args:
            file_path: Path to a ``.sldprt``, ``.sldasm``, or ``.slddrw`` file.

        Returns:
            AdapterResult[SolidWorksModel]: Model metadata for the opened document.
        """
        adapter = self._adapter(self)
        if not adapter.is_connected():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        def _open() -> SolidWorksModel:
            """Open the model document."""
            resolved_path = os.path.abspath(file_path)
            file_path_lower = resolved_path.lower()
            if file_path_lower.endswith(".sldprt"):
                doc_type = adapter.constants["swDocPART"]
                model_type = "Part"
            elif file_path_lower.endswith(".sldasm"):
                doc_type = adapter.constants["swDocASSEMBLY"]
                model_type = "Assembly"
            elif file_path_lower.endswith(".slddrw"):
                doc_type = adapter.constants["swDocDRAWING"]
                model_type = "Drawing"
            else:
                raise ValueError(f"Unsupported file type: {resolved_path}")

            app = adapter.swApp
            variant_ctor = getattr(getattr(win32com, "client", None), "VARIANT", None)
            vt_byref = int(getattr(pythoncom, "VT_BYREF", 0))
            vt_i4 = int(getattr(pythoncom, "VT_I4", 0))
            if callable(variant_ctor):
                errors = variant_ctor(vt_byref | vt_i4, 0)
                warnings = variant_ctor(vt_byref | vt_i4, 0)
            else:
                errors = 0
                warnings = 0
            try:
                already_open = app.GetOpenDocumentByName(resolved_path) is not None
            except Exception:  # noqa: BLE001 - unknown is an answer too
                already_open = None
            model = app.OpenDoc6(resolved_path, doc_type, 1, "", errors, warnings)
            if not model:
                raise Exception(f"Failed to open model: {resolved_path}")

            adapter._attempt(
                lambda: _sw_type_info.flag_doc(model, int(doc_type)), default=0
            )

            track_document(adapter, model)
            title = self._read_model_title(model)

            # OpenDoc6 with swOpenDocOptions_Silent opens the file but does not
            # make it the active document - SolidWorks keeps the previously
            # focused window active. Without this, get_model_info and every
            # later tool call (exports especially) target the wrong document
            # (issue #91).
            name = open_name(adapter, model)
            if name:
                activated = adapter._attempt(
                    lambda: app.ActivateDoc3(name, False, 0, _byref_int())
                )
                if activated is not None:
                    adapter._attempt(
                        lambda: _sw_type_info.flag_doc(activated, int(doc_type)),
                        default=0,
                    )
                    track_document(adapter, activated)
                    adopt_open_sketch(adapter)
            active_config = adapter._attempt(lambda: model.GetActiveConfiguration())
            config = (
                adapter._attempt(lambda: active_config.GetName(), default="Default")
                if active_config
                else "Default"
            )

            return SolidWorksModel(
                path=resolved_path,
                name=title,
                type=model_type,
                is_active=True,
                configuration=config,
                properties={
                    "last_modified": (
                        model.GetSaveTime()
                        if callable(getattr(model, "GetSaveTime", None))
                        else None
                    ),
                    "already_open": already_open,
                },
            )

        return cast(
            AdapterResult[SolidWorksModel],
            adapter._handle_com_operation("open_model", _open),
        )

    async def close_model(self, save: bool = False) -> AdapterResult[None]:
        """Close the current SolidWorks model and optionally save first.

        Args:
            save: When ``True``, save first; a document that could not be
                saved is left open.

        Returns:
            AdapterResult[None]: Result of the close operation.
        """
        adapter = self._adapter(self)
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.WARNING, error="No active model to close"
            )
        model = adapter.currentModel
        app = adapter.swApp
        if model is None or app is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="SolidWorks application is not connected",
            )

        def _close() -> None:
            """Close the model document.

            ``currentModel`` may be a raw ``swApp.ActiveDoc`` dispatch that was
            never run through ``flag_doc`` (``get_model_info`` assigns it
            straight from ``ActiveDoc``). On such a dispatch, late binding
            returns zero-arg accessors property-style, so ``model.GetTitle()``
            tries to *call* the returned string and raises
            ``'str' object is not callable`` (issue #91, COM pitfall #5).
            Read them through ``_get_attr_or_call`` which works either way.
            """
            if save:
                _save_in_place(adapter, model)
            _close_document(adapter, model)

        return cast(
            AdapterResult[None],
            adapter._handle_com_operation("close_model", _close),
        )

    async def _close_unchanged(self, source: str, opened: Any) -> AdapterResult[None]:
        """Close the file a conversion opened, if nobody changed it since.

        Which document it is and whether it has unsaved changes are read in the
        operation that closes it: between two operations another client can
        switch documents, edit this one, or close it and open it again.

        Args:
            source: The file's full path.
            opened: The session's handle from when it was opened.
        """
        adapter = self._adapter(self)

        def is_source(doc: Any) -> bool:
            path = adapter._attempt(
                lambda: adapter._get_attr_or_call(doc, "GetPathName")
            )
            return isinstance(path, str) and bool(path) and same_path(path, source)

        def _close() -> None:
            model = read_active(adapter)
            if model is None or model is UNREADABLE or not is_source(model):
                raise Exception("another document is active")
            if not is_source(opened):
                raise Exception(
                    "the one this conversion opened was closed or saved under "
                    "another name, so this one is somebody else's"
                )
            if problem := unsaved_problem(_save_flag(adapter, model)):
                raise Exception(problem)
            _close_document(adapter, model)

        return cast(
            AdapterResult[None],
            adapter._handle_com_operation("close_converted_source", _close),
        )

    async def create_part(
        self,
        name: str | None = None,
        units: str | None = None,
        template: str | None = None,
    ) -> AdapterResult[SolidWorksModel]:
        """Create a new part document and set it as active.

        Args:
            name: Title for the new, unsaved document (``SetTitle2``); it
                becomes the file name on the first save. SolidWorks' own
                title (``Part12``) when empty or refused.
            units: Optional linear unit system for the new part - ``mm``,
                ``cm``, ``m``, ``in`` or ``ft`` (aliases such as ``inch``
                accepted). Applied after creation; the outcome is recorded
                under ``properties["units"]`` (or ``properties["units_error"]``
                if it could not be applied). An unrecognised token is an error.
            template: Optional ``.prtdot`` path. When given the part is made
                from it with ``NewDocument``; otherwise ``NewPart`` and then
                the user-preference default templates are tried.

        Returns:
            AdapterResult[SolidWorksModel]: Metadata for the new part document.
        """
        adapter = self._adapter(self)
        if not adapter.is_connected():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        unit_token: str | None = None
        if units is not None and str(units).strip():
            unit_token = _normalise_unit_system(str(units))
            if unit_token is None:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=(
                        f"Unrecognised units {units!r}. "
                        "Expected one of: mm, cm, m, in, ft."
                    ),
                )

        def _create() -> SolidWorksModel:
            """Create a new part."""
            model = None
            app = adapter.swApp
            if app is None:
                raise Exception("SolidWorks application is not connected")

            explicit = self._explicit_template_path(template, ".prtdot")
            if explicit:
                model = app.NewDocument(explicit, 0, 0, 0)
            else:
                new_part = getattr(app, "NewPart", None)
                if callable(new_part):
                    model = adapter._attempt(new_part)

                if not model:
                    part_template = self._resolve_template_path(
                        [8, 0, 1, 2, 3], ".prtdot"
                    )
                    if not part_template:
                        raise Exception(
                            "No part template configured in SolidWorks; "
                            "pass template with the path of a .prtdot file"
                        )
                    model = app.NewDocument(part_template, 0, 0, 0)

            if not model:
                if explicit:
                    raise Exception(f"Failed to create new part from {explicit!r}")
                raise Exception("Failed to create new part")

            adapter._attempt(lambda: _sw_type_info.flag_doc(model, 1), default=0)
            track_document(adapter, model)
            self._set_title(model, name)
            title = self._read_model_title(model)
            properties: dict[str, Any] = {"created": datetime.now().isoformat()}
            if unit_token is not None:
                # A units failure must not lose the part that was just made;
                # record it and carry on.
                try:
                    properties["units"] = _apply_unit_system(adapter, model, unit_token)
                except Exception as exc:  # noqa: BLE001 - surfaced, not raised
                    properties["units_error"] = str(exc)
            return SolidWorksModel(
                path="",
                name=title,
                type="Part",
                is_active=True,
                configuration="Default",
                properties=properties,
            )

        return cast(
            AdapterResult[SolidWorksModel],
            adapter._handle_com_operation("create_part", _create),
        )

    async def create_assembly(
        self, name: str | None = None, template: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Create a new assembly document and set it as active.

        Args:
            name: Title for the new, unsaved document, as for a part.
            template: Optional ``.asmdot`` path. When given the assembly is
                made from it with ``NewDocument``; otherwise ``NewAssembly``
                and then the user-preference default templates are tried.

        Returns:
            AdapterResult[SolidWorksModel]: Metadata for the new assembly document.
        """
        adapter = self._adapter(self)
        if not adapter.is_connected():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        def _create() -> SolidWorksModel:
            """Create a new assembly."""
            model = None
            app = adapter.swApp
            if app is None:
                raise Exception("SolidWorks application is not connected")

            explicit = self._explicit_template_path(template, ".asmdot")
            if explicit:
                model = app.NewDocument(explicit, 0, 0, 0)
            else:
                new_assembly = getattr(app, "NewAssembly", None)
                if callable(new_assembly):
                    model = adapter._attempt(new_assembly)

                if not model:
                    asm_template = self._resolve_template_path(
                        [9, 2, 3, 1, 0], ".asmdot"
                    )
                    if not asm_template:
                        raise Exception(
                            "No assembly template configured in SolidWorks; "
                            "pass template with the path of a .asmdot file"
                        )
                    model = app.NewDocument(asm_template, 0, 0, 0)

            if not model:
                if explicit:
                    raise Exception(f"Failed to create new assembly from {explicit!r}")
                raise Exception("Failed to create new assembly")

            adapter._attempt(lambda: _sw_type_info.flag_doc(model, 2), default=0)
            track_document(adapter, model)
            self._set_title(model, name)
            title = self._read_model_title(model)
            return SolidWorksModel(
                path="",
                name=title,
                type="Assembly",
                is_active=True,
                configuration="Default",
                properties={"created": datetime.now().isoformat()},
            )

        return cast(
            AdapterResult[SolidWorksModel],
            adapter._handle_com_operation("create_assembly", _create),
        )

    async def create_drawing(
        self, name: str | None = None, template: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Create a new drawing document and set it as active.

        Args:
            name: Reserved for future naming policy.
            template: Optional ``.drwdot`` path, used in place of the
                user-preference default. An explicit template that fails is
                an error; it does not fall back to a blank drawing.

        Returns:
            AdapterResult[SolidWorksModel]: Metadata for the new drawing document.
        """
        adapter = self._adapter(self)
        if not adapter.is_connected():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        def _create() -> SolidWorksModel:
            """Create a new drawing."""
            _ = name
            app = adapter.swApp
            if app is None:
                raise Exception("SolidWorks application is not connected")

            # Slot 10 is swDefaultTemplateDrawing. Slot 1 was read here
            # before and comes back empty on SW 2025, after which the
            # fallback did GetUserPreferenceStringValue(0).replace("Part",
            # "Drawing") on another empty string - so NewDocument got "" and
            # every drawing operation was unreachable. Measured live on
            # SW 2025: 8=Part.prtdot, 9=Assembly.asmdot, 10=Drawing.drwdot,
            # 0-3 all empty.
            explicit = self._explicit_template_path(template, ".drwdot")
            drw_template = explicit or self._resolve_template_path(
                [10, 1, 0, 2, 3], ".drwdot"
            )
            model = None
            if drw_template:
                model = app.NewDocument(
                    drw_template, _SW_DWG_PAPERS_USER_DEFINED, 0.2794, 0.2159
                )
            if not model and explicit:
                raise Exception(f"Failed to create a drawing from {explicit!r}")
            if not model:
                # No usable template (a settings reset blanks the slot, or it
                # names a deleted file). Like create_part's NewPart fallback,
                # let SolidWorks make a blank A-size drawing with no sheet
                # format; views can still be placed on it.
                model = adapter._attempt(
                    lambda: app.NewDrawing2(
                        _SW_DWG_TEMPLATE_NONE, "", _SW_DWG_PAPER_A_SIZE, 0.2794, 0.2159
                    )
                )
            if not model:
                if drw_template:
                    tried = f"template {drw_template!r}"
                else:
                    tried = "no drawing template is configured"
                raise Exception(
                    f"Failed to create a drawing: {tried}, and a blank drawing "
                    "without a template (NewDrawing2) also failed"
                )

            adapter._attempt(lambda: _sw_type_info.flag_doc(model, 3), default=0)
            track_document(adapter, model)
            title = self._read_model_title(model)
            return SolidWorksModel(
                path="",
                name=title,
                type="Drawing",
                is_active=True,
                configuration="Default",
                properties={"created": datetime.now().isoformat()},
            )

        return cast(
            AdapterResult[SolidWorksModel],
            adapter._handle_com_operation("create_drawing", _create),
        )

    async def get_dimension(self, name: str) -> AdapterResult[float]:
        """Read a named model dimension: mm, degrees for an angle, or a count.

        Args:
            name: Fully-qualified dimension name.

        Returns:
            AdapterResult[float]: The value; ``metadata["units"]`` is its unit
            (``mm``, ``deg`` or ``count``).
        """
        adapter = self._adapter(self)
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        units: dict[str, str] = {}

        def _get() -> float:
            """Get the dimension value."""
            dimension = adapter.currentModel.Parameter(name)
            if not dimension:
                raise Exception(f"Dimension '{name}' not found")
            # SystemValue is reliable on SW 2025 (metres, or radians for an angle)
            value = adapter._attempt(lambda: dimension.SystemValue, default=None)
            if value is None:
                # Fall back to GetValue3 for older SW versions
                value = adapter._attempt(
                    lambda: dimension.GetValue3(0, 0), default=None
                )
            if value is None:
                raise Exception(f"Failed to read dimension '{name}'")
            units["units"], factor = dimension_units(adapter, dimension)
            return round(float(value) * factor, 9)

        result = adapter._handle_com_operation("get_dimension", _get)
        if result.is_success:
            result.metadata = {**(result.metadata or {}), **units}
        return cast(AdapterResult[float], result)

    async def set_dimension(
        self, name: str, value: float
    ) -> AdapterResult[dict[str, Any]]:
        """Set a named model dimension, rebuild and read it back.

        Args:
            name: Fully-qualified dimension name.
            value: New value: mm for a length, degrees for an angle, a whole
                number for a count.

        Returns:
            AdapterResult[dict[str, Any]]: ``old_value``, ``new_value`` (read
            back) and ``units``. A value that did not take is an error.
        """
        adapter = self._adapter(self)
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        def _set() -> dict[str, Any]:
            """Set the dimension value."""
            dimension = adapter.currentModel.Parameter(name)
            if not dimension:
                raise Exception(f"Dimension '{name}' not found")
            unit, factor = dimension_units(adapter, dimension)
            check_value(name, value, unit)
            old = adapter._attempt(lambda: dimension.SystemValue, default=None)

            # SetValue3 has gen_py parameter mapping issues on SW 2025.
            # SystemValue (metres, or radians for an angle) is reliable. A
            # refused value may raise or be ignored: the read-back decides.
            _, refusal = adapter._attempt_with_error(
                lambda: setattr(dimension, "SystemValue", value / factor)
            )

            # Rebuild: try EditRebuild3 first, fall back to ForceRebuild3
            rebuilt = adapter._attempt(
                lambda: adapter.currentModel.EditRebuild3(), default=None
            )
            if rebuilt is None:
                rebuilt = adapter._attempt(
                    lambda: adapter.currentModel.ForceRebuild3(True), default=None
                )
            if rebuilt is None:
                raise Exception("Failed to set dimension")

            new = read_value(adapter, name)
            if not same_value(new, value):
                shown = "nothing" if new is None else f"{new} {unit}"
                if refusal is not None:
                    shown += f", SOLIDWORKS answering {refusal}"
                raise RuntimeError(not_set_message(adapter, name, value, unit, shown))
            return {
                "old_value": None if old is None else round(float(old) * factor, 9),
                "new_value": new,
                "units": unit,
            }

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("set_dimension", _set),
        )

    async def set_units(self, unit_system: str) -> AdapterResult[dict[str, Any]]:
        """Set the active document's linear unit system.

        Accepts ``mm``, ``cm``, ``m``, ``in`` or ``ft`` (plus common aliases
        such as ``inch`` / ``millimeters``). The choice is applied by setting
        both ``swUnitSystem`` and the exact ``swUnitsLinear`` preference, then
        reading the linear unit back - a mismatch is reported as an error.

        Args:
            unit_system: The target unit token.

        Returns:
            AdapterResult[dict[str, Any]]: What was applied and whether the
            readback confirmed it. ``ERROR`` when there is no active model or
            the token is not recognised.
        """
        adapter = self._adapter(self)
        # The user may have opened the document in the UI.
        self._sync_current_model_from_active()
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        token = _normalise_unit_system(unit_system)
        if token is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Unrecognised unit system {unit_system!r}. "
                    "Expected one of: mm, cm, m, in, ft."
                ),
            )

        def _apply() -> dict[str, Any]:
            return _apply_unit_system(adapter, adapter.currentModel, token)

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("set_units", _apply),
        )

    async def save_file(self, file_path: str | None = None) -> AdapterResult[None]:
        """Save the active model to its current path or to a new file path.

        Args:
            file_path: Optional target path for Save As.

        Returns:
            AdapterResult[None]: Result of the save operation.
        """
        adapter = self._adapter(self)
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        def _save() -> None:
            """Save the model."""
            if file_path:
                resolved_path = os.path.abspath(file_path)
                directory = os.path.dirname(resolved_path)
                if directory:
                    os.makedirs(directory, exist_ok=True)

                current_path = adapter._attempt(
                    lambda: adapter._get_attr_or_call(
                        adapter.currentModel, "GetPathName"
                    ),
                    default="",
                )
                same_file = bool(current_path) and os.path.normcase(
                    os.path.abspath(str(current_path))
                ) == os.path.normcase(resolved_path)

                if same_file:
                    # Saving a document over its own path is a plain Save.
                    # It used to fall through to the Save-As branch below, which
                    # closed the document and deleted the file before calling
                    # SaveAs3 on the now-closed doc. That wrote an empty part and
                    # lost the geometry.
                    _save_in_place(adapter, adapter.currentModel)
                    return

                # A *different* document may be holding the target path open.
                # Close that one only - never the document being saved. It is
                # found by its path: closing by file name also matched an
                # unsaved document titled the same (create_part's `name`),
                # which closed the document being saved.
                _close_other_document_at(adapter, resolved_path)

                # Deliberately no os.remove here: SaveAs3 overwrites, and
                # deleting first meant a failed save destroyed the old file too.
                before = stamp(resolved_path)
                save_as3_result = adapter.currentModel.SaveAs3(resolved_path, 0, 0)
                reported = self._is_success(save_as3_result)
                if not reported:
                    save_as = getattr(adapter.currentModel, "SaveAs", None)
                    if callable(save_as):
                        reported = self._is_success(save_as(resolved_path))

                # Two proofs beside SolidWorks' answer: the file changed, and
                # the document now lives there. An old file at the target is
                # neither.
                after = stamp(resolved_path)
                now_at = adapter._attempt(
                    lambda: adapter._get_attr_or_call(
                        adapter.currentModel, "GetPathName"
                    ),
                    default="",
                )
                moved = bool(now_at) and os.path.normcase(
                    os.path.abspath(str(now_at))
                ) == os.path.normcase(resolved_path)
                written = after is not None and after != before
                if not reported and not (written and moved):
                    raise Exception(
                        f"Failed to save as: {resolved_path} "
                        f"(SaveAs3 {save_error(save_as3_result)})"
                    )
                if after is None:
                    raise Exception(f"File not written after save: {resolved_path}")
                if not after[0]:
                    raise Exception(
                        f"Failed to save as: {resolved_path} is empty after the save."
                    )
                if not written and not moved:
                    raise Exception(
                        f"Failed to save as: {resolved_path} still holds the earlier "
                        "file, although SolidWorks reported a save."
                    )
                return

            _save_in_place(adapter, adapter.currentModel)

        return cast(
            AdapterResult[None],
            adapter._handle_com_operation("save_file", _save),
        )

    async def rebuild_model(
        self, top_level_only: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Force a rebuild and report exactly which features fail and why.

        Args:
            top_level_only: Rebuild only the top level of an assembly.
                Defaults to False (full rebuild).

        Returns:
            AdapterResult[dict[str, Any]]: ``rebuilt``, ``top_level_only``,
            ``errors`` (see ``rebuild_diagnostics.explain``), ``error_count``,
            ``warning_count`` and a one-line ``summary``. ERROR - still
            carrying that ``data`` - when any error-severity entry remains or
            SolidWorks reports the rebuild itself failed.
        """
        from .com_utils import strip_op_prefix
        from .rebuild_diagnostics import explain, summarize
        from .rebuild_inspector import collect_rebuild_issues

        adapter = self._adapter(self)
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        def _rebuild() -> dict[str, Any]:
            model = adapter.currentModel
            # ForceRebuild3 returns False whenever a feature fails to rebuild
            # (confirmed live 2026-10-13), so False is not "the rebuild call
            # broke" - collect the per-feature issues either way and only fall
            # back to a generic failure when SolidWorks names none.
            rebuilt = bool(model.ForceRebuild3(top_level_only))
            entries = [explain(i) for i in collect_rebuild_issues(adapter, model)]
            _name_broken_equations(adapter, entries)
            error_count, warning_count, summary = summarize(entries)
            if not rebuilt and not error_count:
                # Keep any warnings in data; only the cause is unnamed.
                summary = (
                    "SolidWorks reported that the rebuild failed (ForceRebuild3 "
                    "returned False) but listed no failing feature."
                    + (f" Warnings: {summary}" if warning_count else "")
                )
            return {
                "rebuilt": rebuilt,
                "top_level_only": top_level_only,
                "errors": entries,
                "error_count": error_count,
                "warning_count": warning_count,
                "summary": summary,
            }

        result = cast(
            "AdapterResult[dict[str, Any]]",
            adapter._handle_com_operation("rebuild_model", _rebuild),
        )
        if not result.is_success:
            result.error = strip_op_prefix(result.error, "rebuild_model")
        elif result.data and (result.data["error_count"] or not result.data["rebuilt"]):
            result.status = AdapterResultStatus.ERROR
            result.error = result.data["summary"]
        return result

    async def get_model_info(self) -> AdapterResult[dict[str, Any]]:
        """Collect summary metadata about the active model.

        Describes ``ActiveDoc``, also when the session works on another
        document; ``document_conflict`` then names both and says how to go on.
        Reading never changes which document the session works on.

        Returns:
            AdapterResult[dict[str, Any]]: Model information payload.
        """
        adapter = self._adapter(self)
        # The user may have opened the document in the SolidWorks UI (#91).
        self._sync_current_model_from_active()
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        def _get_info() -> dict[str, Any]:
            """Get model information."""
            active = read_active(adapter)
            conflict = document_conflict(adapter, active)
            if active is UNREADABLE:
                active = None
            if conflict is not None and active is None:
                raise conflict
            model = active if active is not None else adapter.currentModel
            adapter._attempt(
                lambda: _sw_type_info.flag_doc(
                    model, int(adapter._get_attr_or_call(model, "GetType"))
                )
            )
            if conflict is None:
                adapter.currentModel = model  # the same document, a fresh handle
            # With late-bound SolidWorks COM, GetActiveConfiguration is
            # exposed as an object-valued property even though the API names
            # it like a method. Calling that COM object raises "member not
            # found", so read it directly.
            active_config = getattr(model, "GetActiveConfiguration", None)
            # 'Name' on Configuration is a property, not a method.
            config_name = (
                getattr(active_config, "Name", "Default")
                if active_config
                else "Default"
            )
            # Try GetSaveFlag (method) first, fallback to property
            is_dirty_raw = adapter._attempt(
                lambda: adapter._get_attr_or_call(model, "GetSaveFlag"),
                default=None,
            )
            is_dirty = bool(is_dirty_raw) if is_dirty_raw is not None else None
            feature_count = adapter._attempt(
                lambda: int(model.FeatureManager.GetFeatureCount(True) or 0),
                default=0,
            )
            # IModelDocExtension.NeedsRebuild2 (a property; IModelDoc2 has no
            # GetRebuildStatus): swModelRebuildStatus_e 0 = fully rebuilt,
            # 1 = a feature needs a rebuild, 2 = a frozen feature does.
            rebuild_status = adapter._attempt(
                lambda: int(model.Extension.NeedsRebuild2),
                default=None,
            )
            return {
                "title": adapter._get_attr_or_call(model, "GetTitle"),
                "path": adapter._get_attr_or_call(model, "GetPathName"),
                "type": adapter._get_document_type(model),
                "configuration": config_name,
                "is_dirty": is_dirty,
                "feature_count": feature_count,
                "rebuild_status": rebuild_status,
                "needs_rebuild": (
                    None if rebuild_status is None else rebuild_status != 0
                ),
                **({CONFLICT: conflict.details} if conflict is not None else {}),
            }

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("get_model_info", _get_info),
        )

    async def clear_selection(self) -> AdapterResult[dict[str, Any]]:
        """Clear all selection marks on the actual active document."""
        adapter = self._adapter(self)
        if not adapter.is_connected():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        def clear() -> dict[str, Any]:
            active = read_active(adapter)
            if conflict := document_conflict(adapter, active):
                raise conflict
            if active is None or active is UNREADABLE:
                raise RuntimeError("No active document")
            model = _sw_type_info.flagged(active, "IModelDoc2")
            clear_model_selection(model)
            return {"selection_count": 0}

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("clear_selection", clear),
        )

    async def list_unsaved_documents(self) -> AdapterResult[dict[str, Any]]:
        """Read save flags without activating or changing any document."""
        adapter = self._adapter(self)
        if not adapter.is_connected():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        def unsaved() -> dict[str, Any]:
            app = _sw_type_info.flagged(adapter.swApp, "ISldWorks")
            docs = _session_documents(app)
            pending = []
            for doc in docs:
                path = doc.GetPathName() or ""
                modified = bool(doc.GetSaveFlag())
                if modified or not path:
                    pending.append(
                        {
                            "title": doc.GetTitle(),
                            "path": path,
                            "type": _DOC_TYPE_NAMES.get(doc.GetType(), "Unknown"),
                            "modified": modified,
                            "never_saved": not path,
                        }
                    )
            return {
                "documents": pending,
                "count": len(pending),
                "open_count": len(docs),
            }

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("list_unsaved_documents", unsaved),
        )

    async def get_solidworks_health(self) -> AdapterResult[dict[str, Any]]:
        """Time one COM round trip separately from document and memory reads."""
        adapter = self._adapter(self)
        if not adapter.is_connected():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        # Preserve the ping result if the probe or a later document read fails.
        probe: dict[str, Any] = {}

        def health() -> dict[str, Any]:
            app = _sw_type_info.flagged(adapter.swApp, "ISldWorks")
            start = perf_counter()
            probe["responding"] = False
            try:
                revision = app.RevisionNumber()
                probe["responding"] = True
            finally:
                probe["response_ms"] = (perf_counter() - start) * 1000
            pid, working, private = process_memory(
                adapter._attempt(lambda: app.GetProcessID(), default=None)
            )
            dialog = any(d.pid == pid for d in solidworks_dialogs()) if pid else None
            docs = _session_documents(app)
            active = _sw_type_info.flagged(app.ActiveDoc, "IModelDoc2")
            warnings = []
            if working is None or private is None:
                warnings.append(
                    "Cannot read SolidWorks memory. Check the process in Task Manager."
                )
            elif max(working, private) >= 8192:
                warnings.append(
                    "SolidWorks uses at least 8 GB. Save work and close unused documents."
                )
            if probe["response_ms"] >= 1000:
                warnings.append(
                    "SolidWorks took at least a second to answer. Wait before starting more work."
                )
            if dialog:
                warnings.append(
                    "A modal dialog is open. Review it in SolidWorks before continuing."
                )
            return {
                "pid": pid,
                "working_set_mb": working,
                "private_mb": private,
                "revision": revision,
                **probe,
                "open_count": len(docs),
                "modified_count": sum(bool(doc.GetSaveFlag()) for doc in docs),
                "active_document": active.GetTitle() if active is not None else None,
                "dialog_open": dialog,
                "warnings": warnings,
            }

        result = cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("get_solidworks_health", health),
        )
        if result.status == AdapterResultStatus.ERROR and probe:
            result.data = probe
        return result

    async def list_open_documents(self) -> AdapterResult[list[dict[str, Any]]]:
        """Enumerate every document currently open in SolidWorks.

        Read-only: uses ``ISldWorks::GetDocuments`` and does not touch the
        active-document selection. Each entry carries ``title``, ``path``,
        ``type`` (``Part`` / ``Assembly`` / ``Drawing`` / ``Unknown``) and
        ``is_active``.

        Returns:
            AdapterResult[list[dict[str, Any]]]: One entry per open document
            (possibly empty). ``ERROR`` only when not connected.
        """
        adapter = self._adapter(self)
        if not adapter.is_connected():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        def _list() -> list[dict[str, Any]]:
            app = adapter.swApp

            # Not through _attempt: a stale handle (SolidWorks restarted since
            # connect) raises RPC_E_SERVER_UNAVAILABLE here, which must surface
            # as an error, not as "no documents open".
            docs = _coerce_dispatch_sequence(app.GetDocuments())
            active = adapter._attempt(
                lambda: getattr(app, "ActiveDoc", None), default=None
            )
            active_title = (
                adapter._attempt(
                    lambda: adapter._get_attr_or_call(active, "GetTitle"), default=None
                )
                if active is not None
                else None
            )
            active_path = (
                adapter._attempt(
                    lambda: adapter._get_attr_or_call(active, "GetPathName"),
                    default=None,
                )
                if active is not None
                else None
            )
            return [
                _describe_open_document(adapter, d, active_title, active_path)
                for d in docs
            ]

        return cast(
            AdapterResult[list[dict[str, Any]]],
            adapter._handle_com_operation("list_open_documents", _list),
        )

    async def activate_document(
        self, title_or_path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Make an already-open document the active one.

        Matches ``title_or_path`` against the open documents by exact title,
        by full path, or by file name (all case-insensitive), then calls
        ``ISldWorks::ActivateDoc3`` and updates the adapter's tracked
        ``currentModel``. The resulting ``ActiveDoc`` is read back and a
        mismatch is reported as an error.

        Args:
            title_or_path: A window title (``"bracket.SLDPRT"``), a full path,
                or a bare file name of a document that is already open.

        Returns:
            AdapterResult[dict[str, Any]]: ``activated`` (the title switched
            to) and ``verified`` (bool, or ``None`` when the readback could
            not be performed). ``ERROR`` when not connected, the argument is
            blank, or nothing open matches.
        """
        adapter = self._adapter(self)
        if not adapter.is_connected():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )
        target = (title_or_path or "").strip()
        if not target:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="title_or_path is required"
            )

        def _activate() -> dict[str, Any]:
            app = adapter.swApp

            # Not through _attempt: a stale handle (SolidWorks restarted since
            # connect) raises RPC_E_SERVER_UNAVAILABLE here, which must surface
            # as an error, not as "no documents open".
            docs = _coerce_dispatch_sequence(app.GetDocuments())
            needle = target.lower()
            matches: list[tuple[Any, str | None, str | None]] = []
            open_titles: list[str] = []
            for doc in docs:
                title = adapter._attempt(
                    lambda d=doc: adapter._get_attr_or_call(d, "GetTitle"),
                    default=None,
                )
                path = adapter._attempt(
                    lambda d=doc: adapter._get_attr_or_call(d, "GetPathName"),
                    default=None,
                )
                if title:
                    open_titles.append(str(title))
                candidates = {
                    str(title).lower() if title else "",
                    str(path).lower() if path else "",
                    Path(str(path)).name.lower() if path else "",
                }
                candidates.discard("")
                if needle in candidates:
                    matches.append(
                        (
                            doc,
                            str(title) if title else None,
                            str(path) if path else None,
                        )
                    )

            if len(matches) > 1:
                raise Exception(
                    f"{target!r} matches {len(matches)} open documents; give the "
                    "file name or the full path: "
                    + ", ".join(
                        path or f"{title} (never saved)" for _, title, path in matches
                    )
                )
            match, match_title, match_path = (
                matches[0] if matches else (None, None, None)
            )
            if match is None:
                raise Exception(
                    f"No open document matches {target!r}. Open: "
                    + (", ".join(open_titles) or "none")
                )
            if not match_title:
                match_title = adapter._attempt(
                    lambda: adapter._get_attr_or_call(match, "GetTitle"), default=None
                )
            if not match_title:
                raise Exception(
                    "Matched an open document but could not read its title to "
                    "activate it"
                )

            activated = adapter._attempt(
                lambda: app.ActivateDoc3(
                    match_path or match_title, False, 0, _byref_int()
                ),
                default=None,
            )
            model = activated or adapter._attempt(
                lambda: getattr(app, "ActiveDoc", None), default=None
            )
            if model is not None:
                type_raw = adapter._attempt(
                    lambda: adapter._get_attr_or_call(model, "GetType"), default=1
                )
                adapter._attempt(
                    lambda: _sw_type_info.flag_doc(
                        model,
                        int(type_raw) if isinstance(type_raw, (int, float)) else 1,
                    ),
                    default=0,
                )

            active_after = adapter._attempt(
                lambda: getattr(app, "ActiveDoc", None), default=None
            )
            now = open_name(adapter, active_after) if active_after is not None else None
            if now is None:
                verified: bool | None = None
            else:
                wanted = match_path or match_title
                verified = now.casefold() == str(wanted).casefold()
                if not verified:
                    raise Exception(
                        f"Requested {wanted!r} but ActiveDoc is "
                        f"{now!r} after ActivateDoc3; activation did not take."
                    )
            # Only now: a failed activation must not change the target.
            if model is not None:
                track_document(adapter, model)
                adopt_open_sketch(adapter)
            return {"activated": str(match_title), "verified": verified}

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("activate_document", _activate),
        )

    async def list_configurations(self) -> AdapterResult[list[str]]:
        """List all configuration names on the active model.

        Returns:
            AdapterResult[list[str]]: Configuration names, or empty list when unavailable.
        """
        adapter = self._adapter(self)
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active model",
            )

        def _list() -> list[str]:
            """List configurations."""
            raw_names = getattr(adapter.currentModel, "GetConfigurationNames", None)
            names = raw_names() if callable(raw_names) else raw_names
            if names is None:
                names = []
            if isinstance(names, str):
                return [names]

            normalized_names = [str(name) for name in names]
            if normalized_names:
                return normalized_names

            active_config = adapter._attempt(
                lambda: adapter.currentModel.GetActiveConfiguration(), default=None
            )
            active_name = adapter._attempt(
                lambda: active_config.GetName(), default=None
            )
            if active_name:
                return [str(active_name)]
            return []

        return cast(
            AdapterResult[list[str]],
            adapter._handle_com_operation("list_configurations", _list),
        )

    async def get_mass_properties(self) -> AdapterResult[MassProperties]:
        """Get mass properties for the active model.

        Returns:
            AdapterResult[MassProperties]: Computed mass, volume, area, COM, and inertia.
        """
        adapter = self._adapter(self)
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        def _get() -> MassProperties:
            """Get mass properties."""
            adapter._attempt(
                lambda: adapter.currentModel.ForceRebuild3(False), default=None
            )

            # The array first: it was right in every live reading, with a
            # material, without one and with the mass overridden. The object
            # was not (COM pitfall #141).
            raw = _mass_array(adapter, adapter.currentModel)
            if raw is not None and len(raw) >= 12 and raw[3]:
                return MassProperties(
                    volume=raw[3] * 1e9,
                    surface_area=raw[4] * 1e6,
                    mass=raw[5],
                    center_of_mass=[value * 1000.0 for value in raw[:3]],
                    moments_of_inertia=_inertia(None, raw),
                )
            mass_props = _mass_property(adapter, adapter.currentModel)

            if not mass_props or not mass_props.Volume:
                _require_solid_body(adapter)
            if mass_props:
                volume = mass_props.Volume * 1e9
                surface_area = mass_props.SurfaceArea * 1e6
                mass = mass_props.Mass

                center_of_mass = [0.0, 0.0, 0.0]
                com = adapter._attempt(lambda: mass_props.CenterOfMass, default=None)
                if isinstance(com, (list, tuple)) and len(com) >= 3:
                    center_of_mass = [com[0] * 1000, com[1] * 1000, com[2] * 1000]

                moi = adapter._attempt(
                    lambda: mass_props.GetMomentOfInertia(0), default=None
                )
                inertia = _inertia(moi, None) or _inertia(
                    None, _mass_array(adapter, adapter.currentModel)
                )
            else:
                if raw is None or len(raw) < 6:
                    raise Exception("Failed to get mass properties")

                center_of_mass = [
                    raw[0] * 1000.0,
                    raw[1] * 1000.0,
                    raw[2] * 1000.0,
                ]
                volume = raw[3] * 1e9
                surface_area = raw[4] * 1e6
                mass = raw[5]
                inertia = _inertia(None, raw)

            return MassProperties(
                volume=volume,
                surface_area=surface_area,
                mass=mass,
                center_of_mass=center_of_mass,
                moments_of_inertia=inertia,
            )

        return cast(
            AdapterResult[MassProperties],
            adapter._handle_com_operation("get_mass_properties", _get),
        )

    async def get_model_geometry_summary(self) -> AdapterResult[dict[str, Any]]:
        """Summarise the active part or assembly without rebuilding it.

        Unlike ``get_mass_properties`` this never calls ``ForceRebuild3``, so
        it leaves the live selection intact (COM pitfall #23) and can be read
        right before a feature call. A value that cannot be read is ``None``.

        Returns:
            AdapterResult[dict[str, Any]]: See
            ``SolidWorksAdapter.get_model_geometry_summary``.
        """
        adapter = self._adapter(self)
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        doc_type = _doc_type(adapter)
        if doc_type not in (1, 2):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "get_model_geometry_summary needs an active part or assembly "
                    f"(active document type is {doc_type!r})"
                ),
            )

        def _summarise() -> dict[str, Any]:
            model = adapter.currentModel
            summary: dict[str, Any] = {}
            if doc_type == 1:
                part = _sw_type_info.flagged(model, "IPartDoc")
                bodies = _solid_bodies(adapter, part)
                volume = _bodies_volume_mm3(adapter, bodies)
                summary["volume_mm3"] = (
                    volume if volume is not None else _model_volume_mm3(adapter, model)
                )
                box = _extreme_point_box(adapter, bodies or [])
                if box is None:
                    box = _box_from_metres(
                        adapter._attempt(lambda: part.GetPartBox(True), default=None),
                        "part_box",
                    )
                summary["document_type"] = "part"
                summary["solid_body_count"] = None if bodies is None else len(bodies)
            else:
                assembly = _sw_type_info.flagged(model, "IAssemblyDoc")
                summary["volume_mm3"] = _model_volume_mm3(adapter, model)
                box = _box_from_metres(
                    adapter._attempt(lambda: assembly.GetBox(0), default=None),
                    "assembly_box",
                )
                summary["document_type"] = "assembly"
                summary["solid_body_count"] = None
                summary["component_count"] = _component_count(adapter, assembly)
                summary["mate_count"] = _assembly_mate_count(adapter, model)
            summary["bounding_box_method"] = box.pop("method") if box else None
            summary["bounding_box_mm"] = box
            return summary

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("get_model_geometry_summary", _summarise),
        )

    async def pack_and_go_assembly(
        self,
        source_path: str,
        target_dir: str,
    ) -> AdapterResult[dict[str, Any]]:
        """Copy an assembly and every file it uses into one folder, repointed.

        See :mod:`.pack_and_go` for why this does not use SOLIDWORKS' own
        Pack and Go object (pitfall #124).

        Args:
            source_path: The saved assembly.
            target_dir: The folder to copy into (created when missing).

        Returns:
            AdapterResult[dict[str, Any]]: ``source_assembly``, ``target_dir``,
            ``source_files``, ``copied_files``, ``renamed``, ``relinked`` and
            ``references_checked``.
        """
        from .pack_and_go import pack

        adapter = self._adapter(self)
        source = os.path.normpath(source_path)
        out_dir = os.path.normpath(target_dir)
        result = adapter._handle_com_operation(
            "pack_and_go_assembly", lambda: pack(adapter, source, out_dir)
        )
        if not result.is_success:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Pack and Go failed: {result.error}",
            )
        return result

    async def insert_components(
        self, items: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """Insert by origin. Rebuild once, including after a partial insertion."""
        from . import component_configuration as cc
        from . import component_transform as ct
        from .com_utils import flag
        from .component_patterns import _null

        adapter = self._adapter(self)
        if not 1 <= len(items) <= 100:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="Expected 1 to 100 component items.",
            )
        rows: list[dict[str, Any]] = []
        index: int | None = None

        def _batch() -> dict[str, Any]:
            nonlocal index
            if _doc_type(adapter) != 2:
                raise ValueError("insert_components needs an active assembly.")
            assembly = _sw_type_info.flagged(
                adapter.currentModel, "IAssemblyDoc", "IModelDoc2"
            )
            ok = False
            try:
                for number, item in enumerate(items, 1):
                    index = number
                    path = os.path.abspath(item["file_path"])
                    if not os.path.isfile(path):
                        raise FileNotFoundError(f"Component file not found: {path}")
                    point = [item[k] for k in ("x_mm", "y_mm", "z_mm")]
                    wanted = cc.configuration_request(item.get("configuration"))
                    _, _, _, name, config = _insert_one(
                        adapter, path, *point, wanted, rebuild=False
                    )
                    rows.append({"name": name, "file_path": path, "position_mm": None})
                    comp = _find_components(adapter, assembly, [name])[name]
                    if config and cc.shown(adapter, comp) != config:
                        raise ValueError(
                            f"{name} did not show configuration {config!r}"
                        )
                    ct.write_placement(
                        adapter,
                        comp,
                        ct.rotation_matrix([0, 0, 0]),
                        point,
                        rebuild=False,
                    )
                    fixed = item.get("fixed")
                    if fixed is not None and ct.is_fixed(adapter, comp) != fixed:
                        assembly.ClearSelection2(True)
                        if not comp.Select4(False, _null(), False):
                            raise RuntimeError(f"Failed to select {name}")
                        flag(adapter, assembly, "FixComponent", "UnfixComponent")
                        if fixed:
                            assembly.FixComponent()
                        else:
                            assembly.UnfixComponent()
                        assembly.ClearSelection2(True)
                        if ct.is_fixed(adapter, comp) != fixed:
                            raise RuntimeError(
                                f"Could not set fixed={fixed} for {name}"
                            )
                index = None
            finally:
                if rows:
                    ok = adapter._attempt(
                        lambda: assembly.EditRebuild3(), default=False
                    )
                    components = dict(_component_pairs(adapter, assembly))
                    for row in rows:
                        row["position_mm"] = adapter._attempt(
                            lambda r=row: ct.read_placement(
                                adapter, components[r["name"]]
                            )[1],
                            default=None,
                        )
            if not ok:
                raise RuntimeError("Assembly rebuild failed")
            for number, row in enumerate(rows, 1):
                if row["position_mm"] is None:
                    index = number
                    raise RuntimeError(f"Cannot read placement of {row['name']}")
            return {"inserted": rows, "count": len(rows)}

        result = adapter._handle_com_operation("insert_components", _batch)
        if not result.is_success:
            failure = batch_failure(rows, index, str(result.error))
            failure.execution_time = result.execution_time
            return failure
        return result

    async def insert_component(
        self,
        file_path: str,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0,
        rotation: list[float] | None = None,
        anchor: str = "center",
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Insert a part or sub-assembly into the active assembly.

        ``configuration`` names the file's configuration to show (checked
        against its ``GetConfigurationNames``: SOLIDWORKS takes an unknown
        name without complaint); the reply's ``configuration`` reads it back.

        ``AddComponent`` puts the part's bounding-box centre at ``(x, y, z)``.
        With ``anchor="origin"`` or a ``rotation`` ([rx, ry, rz] degrees
        about the assembly X, Y, Z axes) the component is then moved through
        ``Transform2`` so that point (its centre or its origin) lands there,
        turned as asked. The reply's ``transform`` reads the placement back.

        Wraps ``IAssemblyDoc::AddComponent4(CompName, ConfigName, X, Y, Z)``,
        falling back to ``AddComponent5``.  Position is in **millimetres**.

        **The component file must contain solid geometry.**  SolidWorks
        silently refuses to insert an empty part — every overload returns
        ``None`` and the component count stays put.  That behaviour is what
        made this look unimplementable until the ``save_file`` bug that was
        writing empty parts got fixed.

        Success is confirmed by the assembly's component count going up, since
        ``AddComponent*`` gives no usable failure signal.

        Args:
            file_path (str): Absolute path to the ``.sldprt`` or ``.sldasm``.
            x (float): X position in millimetres.
            y (float): Y position in millimetres.
            z (float): Z position in millimetres.
            rotation (list[float] | None): Degrees about X, Y, Z.
            anchor (str): ``center`` (bounding-box centre) or ``origin``.
            configuration (str | None): The file's configuration to show.

        Returns:
            AdapterResult[dict[str, Any]]: Component name and before/after
            counts.  ``ERROR`` when the active document is not an assembly, the
            file is missing, or nothing was inserted.

        Raises:
            Exception: Propagated through ``_handle_com_operation``.

        Example::

            await adapter.insert_component(r"C:\\parts\\bracket.sldprt", 0, 0, 0)
        """
        from . import component_configuration as _cc
        from . import component_transform as _ct

        adapter = self._adapter(self)
        try:
            turn = _ct.rotation_request(rotation)
            anchor = _ct.anchor_request(anchor)
            wanted = _cc.configuration_request(configuration)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        path = os.path.abspath(file_path)
        if not os.path.exists(path):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Component file not found: {file_path}",
            )

        doc_type = _doc_type(adapter)
        if doc_type != 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "insert_component requires an assembly document "
                    f"(active document type is {doc_type!r}, expected 2). "
                    "Call create_assembly first."
                ),
            )

        def _insert() -> dict[str, Any]:
            assembly, before, after, name, config = _insert_one(
                adapter, path, x, y, z, wanted, rebuild=True
            )
            placed = _place_inserted(adapter, assembly, name, [x, y, z], turn, anchor)
            inserted = dict(_component_pairs(adapter, assembly)).get(name)
            showing = (
                _cc.shown(adapter, _sw_type_info.flagged(inserted, "IComponent2"))
                if inserted is not None
                else None
            )
            if config and showing is not None and showing != config:
                raise Exception(
                    f"{name} was inserted showing {showing!r}, not {config!r}; "
                    "set_component_configuration switches it."
                )
            return {
                "component": name,
                "file_path": path,
                "configuration": showing,
                "position": {"x": x, "y": y, "z": z},
                "anchor": anchor,
                "rotation": turn,
                "transform": placed,
                "components_before": len(before),
                "components_after": len(after),
            }

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("insert_component", _insert),
        )

    async def add_mate(
        self,
        component_a: str,
        component_b: str,
        entity_a: str = "Front Plane",
        entity_b: str = "Front Plane",
        mate_type: str = "coincident",
        alignment: str = "aligned",
        distance: float = 0.0,
        angle: float = 0.0,
        face_a: list[float] | None = None,
        face_b: list[float] | None = None,
        limits: list[float] | None = None,
        subassembly: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mate two components together.

        ``limits`` ([min, max] in mm or degrees) makes a distance or angle
        mate a limit mate (``AddMate5``'s upper and lower bounds; SOLIDWORKS
        names it ``LimitDistanceN`` / ``LimitAngleN``). A ``lock`` mate
        (``swMateLOCK``, 16) takes the two components themselves, selected
        with ``IComponent2.Select4``; entities and faces do not apply.

        Wraps ``IAssemblyDoc::AddMate5``. A named entity (a reference plane or
        axis) is selected via ``IComponent2::FeatureByName`` +
        ``IFeature::Select2``. A face is given as a point on it in the
        component's own part coordinates: the face is found among *that
        component's* faces only (``IComponent2::GetBodies2``, which report
        part coordinates; measured on SW 2026) and selected with
        ``IEntity::Select4``. Searching one component means a pin and the
        hole it sits in, whose surfaces share points, can't be confused.

        Args:
            component_a (str): First component instance name, as reported by
                :meth:`list_components`.
            component_b (str): Second component instance name.
            entity_a (str): Named feature on the first component.
            entity_b (str): Named feature on the second component.
            mate_type (str): ``coincident``, ``concentric``, ``perpendicular``,
                ``parallel``, ``tangent``, ``distance`` or ``angle``.
            alignment (str): ``aligned``, ``anti_aligned`` or ``closest``.
            distance (float): Distance in millimetres, for a distance mate.
            angle (float): Angle in degrees, for an angle mate.
            face_a (list[float] | None): ``[x, y, z]`` mm on a face of the
                first component, in its part coordinates; used instead of
                ``entity_a``.
            face_b (list[float] | None): The same for the second component.
            limits (list[float] | None): ``[min, max]`` for a limit mate.

        Returns:
            AdapterResult[dict[str, Any]]: The mate created, plus the bounding
            box before and after so the caller can see what moved.  ``ERROR``
            when the entities cannot be selected or SolidWorks rejects the
            mate.

        Raises:
            Exception: Propagated through ``_handle_com_operation``.

        Example::

            await adapter.add_mate("plate-1", "plate-2")
        """
        adapter = self._adapter(self)
        if _doc_type(adapter) != 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="add_mate requires an assembly document",
            )

        mate_key = str(mate_type).strip().lower()
        if mate_key not in _MATE_TYPES:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Unknown mate type '{mate_type}'. "
                    f"Use one of: {', '.join(sorted(_MATE_TYPES))}."
                ),
            )
        from .mates import limit_request, limits_of, newest_mate_name, scoped_mate

        try:
            bounds = limit_request(mate_key, distance, angle, limits)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if mate_key == "lock" and (face_a is not None or face_b is not None):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "A lock mate holds the two components themselves: leave "
                    "out face_a and face_b."
                ),
            )
        align_key = str(alignment).strip().lower()
        if align_key not in _MATE_ALIGNMENTS:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Unknown alignment '{alignment}'. "
                    f"Use one of: {', '.join(sorted(_MATE_ALIGNMENTS))}."
                ),
            )

        def _mate() -> dict[str, Any]:
            import math

            model = adapter.currentModel
            assembly = _sw_type_info.flagged(model, "IAssemblyDoc")

            wanted = {component_a: entity_a, component_b: entity_b}
            faces = {component_a: face_a, component_b: face_b}
            found = _find_components(adapter, assembly, [component_a, component_b])

            adapter._attempt(lambda: model.ClearSelection2(True), default=None)
            for index, component_name in enumerate((component_a, component_b)):
                wrapped = found[component_name]
                if mate_key == "lock":
                    _select_component(adapter, wrapped, component_name, index > 0)
                    continue
                entity_name = wanted[component_name]
                point = faces[component_name]
                if point is not None:
                    _select_component_face(
                        adapter, model, wrapped, component_name, point, index > 0
                    )
                    continue
                feature = adapter._attempt(
                    lambda w=wrapped, e=entity_name: w.FeatureByName(e), default=None
                )
                if feature is None:
                    raise Exception(
                        f"'{entity_name}' not found on {component_name}. "
                        "Only named tree features (reference planes and axes) "
                        "can be selected here."
                    )
                flagged = _as_com(adapter, feature, "IFeature")
                if flagged is None or not adapter._attempt(
                    lambda f=flagged, a=index > 0: f.Select2(a, 0), default=False
                ):
                    raise Exception(
                        f"Failed to select '{entity_name}' on {component_name}"
                    )

            selected = adapter._attempt(
                lambda: model.SelectionManager.GetSelectedObjectCount2(-1), default=0
            )
            if selected != 2:
                raise Exception(
                    f"Expected 2 selected entities for the mate, got {selected}"
                )

            transforms_before = _component_transforms(adapter, assembly)
            status = _byref_int()
            value_m = distance / 1000.0
            value_rad = math.radians(float(angle))
            low_m, high_m = (
                bounds
                if mate_key == "distance" and bounds
                else (
                    value_m,
                    value_m,
                )
            )
            low_rad, high_rad = (
                bounds
                if mate_key == "angle" and bounds
                else (
                    value_rad,
                    value_rad,
                )
            )
            mate = adapter._attempt(
                lambda: assembly.AddMate5(
                    _MATE_TYPES[mate_key],
                    _MATE_ALIGNMENTS[align_key],
                    False,  # Flip
                    value_m,  # Distance (m)
                    high_m,  # upper limit
                    low_m,  # lower limit
                    0.0,  # gear ratio numerator
                    0.0,  # gear ratio denominator
                    value_rad,
                    high_rad,
                    low_rad,
                    False,  # ForPositioningOnly
                    False,  # LockRotation
                    0,  # WidthMateOption
                    status,
                ),
                default=None,
            )
            adapter._attempt(lambda: model.EditRebuild3(), default=None)

            error_status = getattr(status, "value", None)
            # swAddMateError_e reports 1 for success on this build (measured:
            # a mate that demonstrably moved a component returned 1).
            if mate is None or (error_status not in (None, 1)):
                raise Exception(
                    f"SolidWorks rejected the {mate_key} mate "
                    f"(error status {error_status!r}). Check the two entities "
                    "can actually satisfy this mate type."
                )

            transforms_after = _component_transforms(adapter, assembly)
            moved = sorted(
                name
                for name, matrix in transforms_after.items()
                if name in transforms_before and transforms_before[name] != matrix
            )
            # An empty snapshot means no transform could be read, which is
            # not the same as "nothing moved" - report it as unknown rather
            # than as a negative result the caller would read as fact.
            comparable = bool(transforms_before and transforms_after)
            limits_read = None
            if bounds:
                read_mate = _sw_type_info.flagged(mate, "IMate2")
                limits_read = limits_of(
                    mate_key,
                    value_m if mate_key == "distance" else value_rad,
                    adapter._attempt(lambda: read_mate.MinimumVariation, default=None),
                    adapter._attempt(lambda: read_mate.MaximumVariation, default=None),
                )
            return {
                "name": newest_mate_name(adapter),
                "mate_type": mate_key,
                "alignment": align_key,
                "components": [component_a, component_b],
                "entities": ["component", "component"]
                if mate_key == "lock"
                else [
                    mate_entity_label(entity_a, face_a),
                    mate_entity_label(entity_b, face_b),
                ],
                "distance": distance or None,
                "angle": angle or None,
                "limits": limits_read,
                "moved_components": moved,
                "geometry_moved": bool(moved) if comparable else None,
            }

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation(
                "add_mate", lambda: scoped_mate(adapter, "add_mate", subassembly, _mate)
            ),
        )

    async def set_component_state(
        self,
        component: str,
        fixed: bool | None = None,
        flexible: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Fix or float a component, and make a sub-assembly rigid or flexible.

        Fixing selects the component and calls ``IAssemblyDoc::FixComponent``
        or ``UnfixComponent``. Solving goes through
        ``IAssemblyDoc::CompConfigProperties5``, which also sets suppression,
        visibility, configuration, BOM and envelope for the selected
        component: each is read from the component first and passed back, so
        only solving changes.

        Args:
            component (str): Instance name, as ``list_components`` reports it.
            fixed (bool | None): True fixes it, False floats it.
            flexible (bool | None): True flexible, False rigid (sub-assemblies).

        Returns:
            AdapterResult[dict[str, Any]]: The state before and after.
        """
        adapter = self._adapter(self)
        if _doc_type(adapter) != 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="set_component_state requires an assembly document",
            )
        if fixed is None and flexible is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="Nothing to change: give fixed, flexible or both.",
            )

        def _state() -> dict[str, Any]:
            model = adapter.currentModel
            assembly = _sw_type_info.flagged(model, "IAssemblyDoc")
            target = _find_components(adapter, assembly, [component])[component]
            before = _component_state(adapter, target)
            sel_mgr = _sw_type_info.flagged(model.SelectionManager, "ISelectionMgr")

            def select() -> None:
                adapter._attempt(lambda: model.ClearSelection2(True), default=None)
                data = adapter._attempt(
                    lambda: sel_mgr.CreateSelectData(), default=None
                )
                if not adapter._attempt(
                    lambda: target.Select4(False, data, False), default=False
                ):
                    raise Exception(f"Failed to select {component}")

            if fixed is not None:
                select()
                call = assembly.FixComponent if fixed else assembly.UnfixComponent
                adapter._attempt(call, default=None)
            if flexible is not None:
                select()
                config = before["referenced_configuration"] or ""
                applied = adapter._attempt(
                    lambda: assembly.CompConfigProperties5(
                        before["suppression"],
                        1 if flexible else 0,  # swComponentSolvingOption_e
                        bool(before["visible"]),
                        bool(config),
                        config,
                        bool(before["exclude_from_bom"]),
                        bool(before["envelope"]),
                    ),
                    default=False,
                )
                if not applied:
                    raise Exception(
                        f"SolidWorks refused to make {component} "
                        f"{'flexible' if flexible else 'rigid'}; only a "
                        "sub-assembly can be flexible."
                    )
            adapter._attempt(lambda: model.ClearSelection2(True), default=None)
            adapter._attempt(lambda: model.EditRebuild3(), default=None)
            after = _component_state(adapter, target)
            if fixed is not None and after["fixed"] is not fixed:
                raise Exception(
                    f"{component} is still {'floating' if fixed else 'fixed'} "
                    "after the change."
                )
            return {"component": component, "before": before, "after": after}

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("set_component_state", _state),
        )

    async def list_components(self) -> AdapterResult[list[str]]:
        """List the top-level components of the active assembly.

        Returns:
            AdapterResult[list[str]]: Component names, or an error when the
            active document is not an assembly.
        """
        adapter = self._adapter(self)
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        doc_type = _doc_type(adapter)
        if doc_type != 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "list_components requires an assembly document "
                    f"(active document type is {doc_type!r}, expected 2)"
                ),
            )

        def _list() -> list[str]:
            assembly = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
            return [name for name, _ in _known_component_pairs(adapter, assembly)]

        return cast(
            AdapterResult[list[str]],
            adapter._handle_com_operation("list_components", _list),
        )

    def _require_drawing(self) -> AdapterResult[Any] | None:
        """Return an error result unless the active document is a drawing.

        Returns:
            AdapterResult[Any] | None: ``None`` when the active document is a
            drawing, otherwise the error to hand back.
        """
        adapter = self._adapter(self)
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        doc_type = _doc_type(adapter)
        if doc_type != 3:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "This operation requires a drawing document "
                    f"(active document type is {doc_type!r}, expected 3). "
                    "Call create_drawing first."
                ),
            )
        return None

    def _place_view(self, payload: Any) -> AdapterResult[dict[str, Any]]:
        """Place one named view of a model on the active drawing sheet.

        Shared by ``create_drawing_view`` and ``add_drawing_view``, which are
        two registered tools reaching the same operation through different
        input schemas.

        Wraps ``IDrawingDoc::CreateDrawViewFromModelView3(ModelName, ViewName,
        LocX, LocY, LocZ)``. Position is accepted in millimetres and converted
        to metres. Success is confirmed by the sheet's view count going up:
        the call returns ``None`` for a model SolidWorks could not resolve, so
        its return value proves nothing on its own.

        Args:
            payload: Tool payload. Reads ``model_path``/``model_file``,
                ``orientation``/``view_type``, ``position_x``/``position_y``
                (or a two-element ``position``), and ``scale``: a ratio
                (``"1:2"``) or a number (0.5) for the view's own scale, the
                sheet's when it is left out or ``"sheet"``.

        Returns:
            AdapterResult[dict[str, Any]]: The new view's name, position and
            the scale read back from it. ERROR when the scale did not take;
            the view is then on the sheet and the message says so.
        """
        from . import drawing_layout as _layout

        adapter = self._adapter(self)
        guard = self._require_drawing()
        if guard is not None:
            return cast("AdapterResult[dict[str, Any]]", guard)

        data = _payload(payload)
        model_path = _first(data, "model_path", "model_file", "path")
        if not model_path:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="A model path is required (model_path or model_file)",
            )

        path = os.path.abspath(str(model_path))
        if not os.path.exists(path):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Model file not found: {model_path}",
            )

        position = data.get("position")
        if isinstance(position, (list, tuple)) and len(position) >= 2:
            x, y = float(position[0]), float(position[1])
        else:
            x = float(_first(data, "position_x", "x", default=100.0))
            y = float(_first(data, "position_y", "y", default=150.0))

        requested = view_orientation(data)
        view_name = _NAMED_VIEWS.get(requested.strip().lower())
        if view_name is None and requested.startswith("*"):
            view_name = requested
        if view_name is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Unknown orientation '{requested}'. Use one of: "
                    f"{', '.join(sorted(_NAMED_VIEWS))}, or a raw '*Name'."
                ),
            )

        scale = _first(data, "scale")
        try:
            ratio = None if scale is None else _layout.scale_request(scale)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))

        def _add() -> dict[str, Any]:
            drawing = _sw_type_info.flagged(adapter.currentModel, "IDrawingDoc")
            before = _view_names(adapter, drawing)

            # The model has to be loaded before a view of it can be placed,
            # and OpenDoc6's errors/warnings out-params must be byref VARIANTs
            # - with pythoncom.Missing it returns None, the model stays
            # unloaded, and CreateDrawViewFromModelView3 then silently makes
            # no view.
            app = adapter.swApp
            doc_type = 2 if path.lower().endswith(".sldasm") else 1
            opened = adapter._attempt(
                lambda: app.OpenDoc6(path, doc_type, 1, "", _byref_int(), _byref_int()),
                default=None,
            )
            if not opened:
                raise Exception(
                    f"Could not load '{model_path}' - OpenDoc6 returned nothing."
                )

            # Opening the model made it active; the drawing has to be active
            # again before a view can be added to it.
            drawing_name = open_name(adapter, adapter.currentModel)
            if drawing_name:
                adapter._attempt(
                    lambda: app.ActivateDoc3(drawing_name, False, 0, _byref_int()),
                    default=None,
                )

            adapter._attempt(
                lambda: drawing.CreateDrawViewFromModelView3(
                    path, view_name, x / 1000.0, y / 1000.0, 0.0
                ),
                default=None,
            )

            after = _view_names(adapter, drawing)
            if len(after) <= len(before):
                raise Exception(
                    f"View was not created - the sheet still has {len(after)} "
                    f"view(s). Check that '{model_path}' opens on its own and "
                    f"that '{view_name}' is a valid named view for it."
                )

            added = [n for n in after if n not in before]
            new_view = added[-1] if added else after[-1]

            if scale is None:
                placed = (
                    adapter._attempt(lambda: _layout.view_scale(adapter, new_view))
                    or {}
                )
            else:
                try:
                    placed = _layout.scale_view(adapter, new_view, ratio)
                except (LookupError, RuntimeError) as exc:
                    raise RuntimeError(
                        f"{exc} The view is on the sheet: give {new_view!r} its "
                        "scale with set_view_scale instead of placing it again."
                    ) from exc

            return {
                "name": new_view,
                "model_path": path,
                "orientation": view_name,
                "position": {"x": x, "y": y},
                "scale": placed.get("scale_decimal"),
                "scale_ratio": placed.get("scale"),
                "uses_sheet_scale": placed.get("uses_sheet_scale"),
                "scale_applied": None if scale is None else True,
                "views_before": len(before),
                "views_after": len(after),
            }

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("create_drawing_view", _add),
        )

    async def create_drawing_view(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Place a view of a model on the active drawing sheet.

        Args:
            payload: Tool payload; see ``_place_view``.

        Returns:
            AdapterResult[dict[str, Any]]: The new view's name and position.

        Example::

            await adapter.create_drawing_view(
                {"model_path": r"C:\\parts\\bracket.sldprt", "orientation": "front"}
            )
        """
        return self._place_view(payload)

    async def add_drawing_view(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Add a view of a model to the active drawing sheet.

        The same operation as ``create_drawing_view``; both tool entry points
        exist upstream and reach this one implementation.

        Args:
            payload: Tool payload; see ``_place_view``.

        Returns:
            AdapterResult[dict[str, Any]]: The new view's name and position.
        """
        return self._place_view(payload)

    async def create_technical_drawing(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Lay out the three standard views of a model on the active sheet.

        Wraps ``IDrawingDoc::Create3rdAngleViews2`` (or
        ``Create1stAngleViews2``), which places front, top and side in one
        call. Both return a bare boolean, so the view list before and after is
        what actually confirms the views exist.

        Args:
            payload: Tool payload. Reads ``model_path``/``model_file`` and
                ``third_angle`` (default ``True``; ``projection`` set to
                ``"first_angle"`` selects the other).

        Returns:
            AdapterResult[dict[str, Any]]: The view names that appeared.

        Example::

            await adapter.create_technical_drawing(
                {"model_file": r"C:\\parts\\bracket.sldprt"}
            )
        """
        adapter = self._adapter(self)
        guard = self._require_drawing()
        if guard is not None:
            return cast("AdapterResult[dict[str, Any]]", guard)

        data = _payload(payload)
        model_path = _first(data, "model_path", "model_file", "path")
        if not model_path:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="A model path is required (model_path or model_file)",
            )

        path = os.path.abspath(str(model_path))
        if not os.path.exists(path):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Model file not found: {model_path}",
            )

        third_angle = bool(data.get("third_angle", True))
        if str(data.get("projection", "")).lower() in {"first", "first_angle"}:
            third_angle = False

        def _standard() -> dict[str, Any]:
            drawing = _sw_type_info.flagged(adapter.currentModel, "IDrawingDoc")
            before = _view_names(adapter, drawing)

            created = adapter._attempt(
                lambda: (
                    drawing.Create3rdAngleViews2(path)
                    if third_angle
                    else drawing.Create1stAngleViews2(path)
                ),
                default=False,
            )

            after = _view_names(adapter, drawing)
            added = [n for n in after if n not in before]
            if not added:
                raise Exception(
                    f"No views were created from '{model_path}' (the call "
                    f"returned {created!r}). Check the model has solid "
                    "geometry and opens on its own."
                )

            return {
                "views": added,
                "model_path": path,
                "projection": "third_angle" if third_angle else "first_angle",
                "views_before": len(before),
                "views_after": len(after),
            }

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("create_technical_drawing", _standard),
        )

    async def add_note(self, payload: Any = None) -> AdapterResult[dict[str, Any]]:
        """Place a text note on the active drawing sheet.

        Wraps ``IModelDoc2::InsertNote(Text)`` and then positions the returned
        annotation: ``InsertNote`` places the note wherever SolidWorks likes,
        so the position is applied afterwards via ``IAnnotation::SetPosition``.

        Args:
            payload: Tool payload. Reads ``text``, ``position_x``/``position_y``
                (or a two-element ``position``) in millimetres, and
                ``font_size`` in **points**, matching the tool schema. Without
                a size the note keeps the document's own.

        Returns:
            AdapterResult[dict[str, Any]]: The note text, where it landed and
            ``font_size_points`` as read back. ERROR when the size did not
            take; the note is then on the sheet and the message says so.

        Example::

            await adapter.add_note(
                {"text": "MATERIAL: AISI 1018", "position_x": 200.0,
                 "position_y": 50.0}
            )
        """
        adapter = self._adapter(self)
        guard = self._require_drawing()
        if guard is not None:
            return cast("AdapterResult[dict[str, Any]]", guard)

        data = _payload(payload)
        text = _first(data, "text", "note", default="")
        if not text:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="add_note requires text",
            )

        position = data.get("position")
        if isinstance(position, (list, tuple)) and len(position) >= 2:
            x, y = float(position[0]), float(position[1])
        else:
            x = float(_first(data, "position_x", "x", default=100.0))
            y = float(_first(data, "position_y", "y", default=50.0))

        # The schema expresses font size in points, not millimetres.
        font_points = float(_first(data, "font_size", default=0.0) or 0.0)

        def _add_note() -> dict[str, Any]:
            model = adapter.currentModel
            adapter._attempt(lambda: model.ClearSelection2(True), default=None)

            note = adapter._attempt(lambda: model.InsertNote(str(text)), default=None)
            if note is None:
                raise Exception(
                    "InsertNote returned nothing - the note was not created."
                )

            positioned = False
            annotation = adapter._attempt(
                lambda: _sw_type_info.flagged(note, "INote").GetAnnotation(),
                default=None,
            )
            if annotation is not None:
                positioned = bool(
                    adapter._attempt(
                        lambda: _sw_type_info.flagged(
                            annotation, "IAnnotation"
                        ).SetPosition(x / 1000.0, y / 1000.0, 0.0),
                        default=False,
                    )
                )

            if font_points:
                _set_text_points(adapter, annotation, font_points)
            shown_points = _text_points(adapter, annotation)

            adapter._attempt(lambda: model.EditRebuild3(), default=None)
            if font_points and (
                shown_points is None
                or abs(shown_points - font_points) > _POINTS_TOLERANCE
            ):
                raise RuntimeError(
                    "The note was added but its font size reads "
                    f"{'nothing' if shown_points is None else f'{shown_points:g} pt'}"
                    f", not {font_points:g} pt. It is on the sheet: remove it with "
                    "delete_drawing_annotation before adding it again."
                )
            return {
                "text": text,
                "position": {"x": x, "y": y},
                "positioned": positioned,
                "font_size_points": shown_points,
            }

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("add_note", _add_note),
        )

    async def list_drawing_views(self) -> AdapterResult[list[str]]:
        """List the views on the active drawing.

        Returns:
            AdapterResult[list[str]]: View names, sheet formats excluded.
        """
        adapter = self._adapter(self)
        guard = self._require_drawing()
        if guard is not None:
            return cast("AdapterResult[list[str]]", guard)

        def _list_views() -> list[str]:
            drawing = _sw_type_info.flagged(adapter.currentModel, "IDrawingDoc")
            return _view_names(adapter, drawing)

        return cast(
            AdapterResult[list[str]],
            adapter._handle_com_operation("list_drawing_views", _list_views),
        )

    async def auto_center_marks(
        self,
        view_name: str,
        mark_holes: bool = True,
        mark_fillets: bool = False,
        mark_slots: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Auto-insert centre marks on circular features in a drawing view.

        Wraps ``IView::AutoInsertCenterMarks2`` (falling back to
        ``AutoInsertCenterMarks`` on older builds) using the document's
        default size/gap/font. ``IView::GetCenterMarkCount()`` returns 0
        regardless of marks actually present on SW 3DEXPERIENCE R2026x, so
        the count is derived instead from ``IView::GetAnnotations()``: the
        view's annotations are enumerated and those flagged as
        ``swCenterMarkSym`` (``swAnnotationType_e``) are counted.
        ``center_marks_before == center_marks_after == 0`` is reported when
        the annotation enumeration cannot be performed (COM unavailable or
        older builds).

        Adding nothing is still a success - the view may simply have no
        un-marked circular features.

        Args:
            view_name: Name of a view on the active drawing.
            mark_holes: Mark holes / bores. Defaults to ``True``.
            mark_fillets: Mark fillets. Defaults to ``False``.
            mark_slots: Mark slots. Defaults to ``True``.

        Returns:
            AdapterResult[dict[str, Any]]: The view, the feature types acted
            on, and ``center_marks_before`` / ``center_marks_after`` /
            ``center_marks_added``. ``ERROR`` when the active document is not
            a drawing, no feature type is selected, or the view is not found.
        """
        adapter = self._adapter(self)
        guard = self._require_drawing()
        if guard is not None:
            return cast("AdapterResult[dict[str, Any]]", guard)

        insert_type = (
            (_SW_CM_TYPE_HOLE if mark_holes else 0)
            | (_SW_CM_TYPE_FILLET if mark_fillets else 0)
            | (_SW_CM_TYPE_SLOT if mark_slots else 0)
        )
        if insert_type == 0:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "Select at least one feature type: mark_holes, "
                    "mark_fillets or mark_slots."
                ),
            )

        def _auto_marks() -> dict[str, Any]:
            drawing = _sw_type_info.flagged(adapter.currentModel, "IDrawingDoc")
            view = _resolve_drawing_view(adapter, drawing, view_name)
            if view is None:
                raise Exception(
                    f"No view named {view_name!r} on the active drawing. "
                    f"Views: {', '.join(_view_names(adapter, drawing)) or 'none'}"
                )

            def _center_mark_count() -> int:
                """Count annotations on the view flagged as swCenterMarkSym.

                Enumerates ``IView::GetAnnotations()`` and inspects each
                annotation's type via ``IAnnotation::GetType()``. Returns 0 when
                the enumeration cannot be performed (COM unavailable, older
                builds, or the annotation type is unknown). This is the count
                source for both ``center_marks_before`` and ``center_marks_after``.
                """
                raw_annos = adapter._attempt(
                    lambda: view.GetAnnotations(), default=None
                )
                if not isinstance(raw_annos, (list, tuple)):
                    return 0
                count = 0
                for raw in raw_annos:
                    anno = _as_com(adapter, raw, "IAnnotation")
                    if anno is None:
                        continue
                    anno_type = adapter._attempt(
                        lambda anno=anno: anno.GetType(), default=None
                    )
                    if (
                        isinstance(anno_type, (int, float))
                        and anno_type == _SW_ANNOTATION_CENTER_MARK
                    ):
                        count += 1
                return count

            before = _center_mark_count()

            ran = adapter._attempt(
                lambda: view.AutoInsertCenterMarks2(
                    insert_type,
                    _SW_CM_STYLE_SINGLE,
                    True,  # LinearSlotCenter
                    True,  # ArcSlotCenter
                    True,  # UseDocumentDefaults
                    0.0,  # Size (ignored when UseDocumentDefaults)
                    0.0,  # Gap
                    True,  # ExtendedLines
                    False,  # CenterLineFont
                    0.0,  # Angle
                ),
                default=None,
            )
            if ran is None:
                ran = adapter._attempt(
                    lambda: view.AutoInsertCenterMarks(
                        insert_type,
                        _SW_CM_STYLE_SINGLE,
                        True,
                        True,
                        True,
                        0.0,
                        True,
                        False,
                        0.0,
                    ),
                    default=None,
                )

            adapter._attempt(lambda: adapter.currentModel.EditRebuild3(), default=None)

            after = _center_mark_count()

            return {
                "view": view_name,
                "feature_types": [
                    label
                    for label, on in (
                        ("holes", mark_holes),
                        ("fillets", mark_fillets),
                        ("slots", mark_slots),
                    )
                    if on
                ],
                "center_marks_before": before,
                "center_marks_after": after,
                "center_marks_added": after - before,
            }

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("auto_center_marks", _auto_marks),
        )

    async def save_body_as_part(
        self, body_name: str, file_path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Extract one solid body from the active multibody part to a new file.

        Wraps ``IFeatureManager::CreateSaveBodyFeature`` - the API behind
        Insert > Features > Save Bodies. ``body_name`` is matched against
        ``IPartDoc::GetBodies2(swSolidBody)`` by ``IBody2::Name``; a Save
        Bodies feature is added and the standalone part is written to
        ``file_path``. ``CreateSaveBodyFeature`` returns the feature (or
        ``None``) but no write status, so success is confirmed by the file
        existing afterwards. The part stays the active document.

        Args:
            body_name: Name of a solid body in the active part.
            file_path: Absolute path for the new ``.sldprt``; its parent
                directory must already exist. An earlier part there is
                replaced, and kept when nothing is written.

        Returns:
            AdapterResult[dict[str, Any]]: The body, the written path, the new
            feature's name, every solid-body name found, and
            ``replaced_existing`` when a file was replaced. ``ERROR`` when
            the active document is not a part, the body is absent, the parent
            directory is missing, or no file was written.
        """
        adapter = self._adapter(self)
        self._sync_current_model_from_active()
        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(adapter) != 1:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="save_body_as_part requires an active part document",
            )
        if not str(body_name or "").strip():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="body_name is required"
            )
        target = str(file_path or "").strip()
        if not target:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="file_path is required"
            )
        target = os.path.abspath(target)
        parent = os.path.dirname(target)
        if not os.path.isdir(parent):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Parent directory does not exist: {parent}",
            )

        def _save_body() -> dict[str, Any]:
            checked_extension(target, (".sldprt",))
            model = adapter.currentModel
            own = adapter._attempt(
                lambda: adapter._get_attr_or_call(model, "GetPathName")
            )
            if own and os.path.normcase(os.path.abspath(str(own))) == os.path.normcase(
                target
            ):
                raise ValueError(
                    f"file_path must differ from the active part's own file, {target}."
                )
            part = _sw_type_info.flagged(model, "IPartDoc")
            raw_bodies = adapter._attempt(
                lambda: part.GetBodies2(_SW_SOLID_BODY, False), default=None
            )
            bodies = (
                list(raw_bodies)
                if isinstance(raw_bodies, (list, tuple))
                else ([raw_bodies] if raw_bodies else [])
            )
            if not bodies:
                raise Exception("The active part has no solid bodies")

            names: list[str] = []
            match = None
            for body in bodies:
                flagged = _sw_type_info.flagged(body, "IBody2")
                name = adapter._attempt(
                    lambda f=flagged: adapter._get_attr_or_call(f, "Name"),
                    default=None,
                )
                if name is not None:
                    names.append(str(name))
                    if str(name) == body_name:
                        match = flagged
            if match is None:
                raise Exception(
                    f"Body {body_name!r} not found. Solid bodies: "
                    + (", ".join(names) or "none")
                )

            manager = adapter._attempt(lambda: model.FeatureManager, default=None)
            if manager is None:
                raise Exception("Part has no FeatureManager")
            manager = _sw_type_info.flagged(manager, "IFeatureManager")
            open_before = _open_document_names(adapter)

            with replacing(target) as replaced:
                try:
                    feature = manager.CreateSaveBodyFeature(
                        _variant_array(pythoncom.VT_DISPATCH, [match]),
                        _variant_array(pythoncom.VT_BSTR, [target]),
                        "",
                        False,
                        True,
                    )
                except Exception as exc:
                    # A file there now is not a whole part. SolidWorks lets go
                    # of it first, or the earlier one could not go back.
                    adapter._attempt(
                        lambda: _close_save_body_leftovers(
                            adapter, model, target, open_before
                        )
                    )
                    left = os.path.exists(target) and not replaced
                    raise Exception(
                        f"CreateSaveBodyFeature failed for {target}: {exc}"
                        + (f" An incomplete file may be at {target}." if left else "")
                    ) from exc
                adapter._attempt(lambda: model.EditRebuild3(), default=None)
                _close_save_body_leftovers(adapter, model, target, open_before)

                if not os.path.exists(target):
                    raise Exception(
                        f"CreateSaveBodyFeature did not write a file to {target}; "
                        "the Save Bodies feature was rejected."
                    )

            feat_name = (
                adapter._attempt(
                    lambda: adapter._get_attr_or_call(feature, "Name"),
                    default=None,
                )
                if feature is not None
                else None
            )
            return {
                "body": body_name,
                "file_path": target,
                "feature": str(feat_name) if feat_name else None,
                "solid_bodies": names,
                **({"replaced_existing": True} if replaced else {}),
            }

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("save_body_as_part", _save_body),
        )

    async def check_interference(
        self, params: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Run SolidWorks' interference detection on the active assembly.

        Uses ``IAssemblyDoc::InterferenceDetectionManager``
        (``IInterferenceDetectionMgr``), **not** the older
        ``ToolsCheckInterference2``. That call is declared ``Sub`` with two
        ``ByRef`` out-parameters, and on SW 2025 through pywin32 late binding
        it could not be made to report anything: ``pythoncom.Missing`` raises
        ``PyOleMissing can not be converted to a COM VARIANT``, a plain
        ``None`` or a typed array VARIANT raises ``Type mismatch``, passing a
        component array throws server-side, and a byref ``VT_VARIANT`` pair is
        accepted but leaves both out-parameters ``None`` for an assembly that
        demonstrably interferes. An inspection tool that always answers "no
        interference" is worse than one that refuses.

        ``GetInterferenceCount`` is an ordinary return value, so ``0`` is a
        real measurement rather than a swallowed failure, and each
        ``IInterference`` carries the overlap ``Volume``. Anything but a whole
        number from 0 up, and an option that does not read back as set, is an
        error: neither says that nothing overlaps.

        Args:
            params (Any): Optional settings. ``coincident`` (bool, default
                ``False``) treats touching faces as interference;
                ``include_multibody`` (bool, default ``True``);
                ``ignore_hidden`` (bool, default ``False``). A ``components``
                list filters which interferences are reported. ``tolerance``
                is accepted and ignored - SolidWorks' interference detection
                has no tolerance setting - and the payload says so.

        Returns:
            AdapterResult[dict[str, Any]]: ``interference_found``,
            ``interference_count``, and per-interference component pairs with
            overlap volumes in mm^3. ``ERROR`` when there is no active model
            or the active document is not an assembly.

        Raises:
            Exception: Propagated through ``_handle_com_operation``.

        Example::

            await adapter.check_interference({"coincident": False})
        """
        adapter = self._adapter(self)
        options = _payload_dict(params)

        if not adapter.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        doc_type = _doc_type(adapter)
        if doc_type != 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "Interference detection requires an assembly document "
                    f"(active document type is {doc_type!r}, expected 2)"
                ),
            )

        coincident = bool(options.get("coincident", False))
        include_multibody = bool(options.get("include_multibody", True))
        ignore_hidden = bool(options.get("ignore_hidden", False))
        wanted = [str(name).strip() for name in options.get("components") or []]
        min_volume = float(options.get("min_volume_mm3") or 0.0)

        def _check() -> dict[str, Any]:
            assembly = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
            wanted_names = (
                _components_asked_for(adapter, assembly, wanted) if wanted else []
            )
            manager = adapter._attempt(
                lambda: assembly.InterferenceDetectionManager, default=None
            )
            if manager is None:
                raise Exception(
                    "InterferenceDetectionManager is unavailable on this "
                    "assembly, so no interference check was performed."
                )
            manager = _sw_type_info.flagged(manager, "IInterferenceDetectionMgr")

            # Only how the clashes are drawn; it decides nothing.
            adapter._attempt(
                lambda: setattr(manager, "MakeInterferingPartsTransparent", False),
                default=None,
            )

            try:
                _set_interference_options(
                    manager,
                    {
                        "TreatCoincidenceAsInterference": coincident,
                        "IncludeMultibodyPartInterferences": include_multibody,
                        "IgnoreHiddenBodies": ignore_hidden,
                    },
                )
                # A real return value: 0 means SolidWorks found nothing, and a
                # COM failure raises instead of flattening into a false clean
                # result. On a large assembly SOLIDWORKS has answered
                # "Internal application error" once and then worked: retry once.
                try:
                    count = manager.GetInterferenceCount()
                except Exception:
                    count = manager.GetInterferenceCount()
                if not is_count(count):
                    raise RuntimeError(
                        "SOLIDWORKS gave no valid interference count "
                        f"({count!r}), so whether anything overlaps is unknown."
                    )
                interferences = (
                    adapter._attempt(lambda: manager.GetInterferences(), default=None)
                    if count
                    else None
                )
                details = _interference_details(adapter, interferences)
                not_described = max(count - len(details), 0)
            finally:
                # Leaves the assembly out of interference-display mode even
                # when the read above fails.
                adapter._attempt(lambda: manager.Done(), default=None)

            filtered = bool(wanted_names) or min_volume > 0
            if filtered:
                problem = _incomplete_interferences(count, details, bool(wanted_names))
                if problem:
                    raise RuntimeError(problem)
            if wanted_names:
                # A clash in a sub-assembly names the part inside it.
                details = [
                    item
                    for item in details
                    if any(within(n, wanted_names) for n in item["components"])
                ]
            below = [
                item
                for item in details
                if item["volume_mm3"] is not None and item["volume_mm3"] < min_volume
            ]
            details = [item for item in details if item not in below]

            return {
                "interference_found": bool(details) if filtered else count > 0,
                "interference_count": len(details) if filtered else count,
                "interferences": details,
                "between_components": sum(
                    not item["within_one_component"] for item in details
                ),
                "within_one_component": sum(
                    item["within_one_component"] for item in details
                ),
                "below_min_volume": len(below),
                "not_described": not_described,
                "coincident_treated_as_interference": coincident,
                "scope": sorted(wanted_names) if wanted_names else "whole assembly",
                # Said plainly rather than silently dropped: a caller passing a
                # tolerance would otherwise assume it was applied.
                "tolerance_applied": None,
            }

        return cast(
            AdapterResult[dict[str, Any]],
            adapter._handle_com_operation("check_interference", _check),
        )


def _name_broken_equations(adapter: Any, entries: list[dict[str, Any]]) -> None:
    """Give a failing Equations folder the rows that broke it.

    SolidWorks reports the folder alone (``swFeatureErrorUnknown``); each
    equation naming a deleted dimension or an undefined variable is listed
    under ``broken_equations`` and named in the hint.
    """
    from .equations import broken_hint, broken_rows

    for entry in entries:
        if entry["type"] != "EqnFolder":
            continue
        broken = adapter._attempt(lambda: broken_rows(adapter), default=None)
        if broken:
            entry["broken_equations"] = broken
            entry["hint"] = broken_hint(broken)
