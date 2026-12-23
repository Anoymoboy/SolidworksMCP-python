"""Library appearances (``.p2m``) on a part, body or face (add-library-appearances).

Measured live on SOLIDWORKS 2025 (``spikes/appearance/probe_render_material.py``;
``com-api-pitfalls.md`` #107): ``IModelDocExtension.CreateRenderMaterial(p2m)``
gives an ``IRenderMaterial``; ``AddEntity`` takes the model (the whole
part), a body or a face, and ``AddDisplayStateSpecificRenderMaterial(material,
1, None, id1, id2)`` applies it with the ids in byref ``VT_I4`` variants.
``GetRenderMaterials2(1, None)`` reads them back (``FileName``,
``GetEntities``). The same file on two targets is one render material;
``DeleteDisplayStateSpecificRenderMaterial`` takes ``VT_ARRAY | VT_I4`` ids
and, with the ids from ``GetMaterialIds``, removes one target at a time.
``CreateRenderMaterial`` returns an object even for a missing file.
"""

from __future__ import annotations

import difflib
import math
import os
from typing import Any

SCOPES = ("part", "body", "face")
#: ``swDisplayStateOpts_e.swThisDisplayState``.
THIS_DISPLAY_STATE = 1
#: Rounds of delete-and-read-back before a removal gives up.
MAX_REMOVE_ROUNDS = 50
_AREA_TOLERANCE_M2 = 1e-9
_MAX_LISTED = 200

# ---- pure helpers ------------------------------------------------------------------


def library_folder(executable: str) -> str:
    """The install's appearance library: ``<install>\\data\\graphics\\Materials``."""
    folder = executable
    if folder.lower().endswith(".exe"):
        folder = os.path.dirname(folder)
    return os.path.join(folder, "data", "graphics", "Materials")


def library_index(folder: str) -> list[dict[str, str]]:
    """Every ``.p2m`` under ``folder``: ``name``, ``folder`` (relative, ``/``) and ``file``."""
    found = []
    for root, dirs, files in os.walk(folder):
        dirs.sort()
        for entry in sorted(files):
            if entry.lower().endswith(".p2m"):
                relative = os.path.relpath(root, folder).replace(os.sep, "/")
                found.append(
                    {
                        "name": entry[: -len(".p2m")],
                        "folder": "" if relative == "." else relative,
                        "file": os.path.join(root, entry),
                    }
                )
    return found


def _key(entry: dict[str, str]) -> str:
    return f"{entry['folder']}/{entry['name']}".strip("/")


def search_index(
    index: list[dict[str, str]], search: str | None
) -> list[dict[str, str]]:
    """Entries whose name or folder holds every word of ``search``."""
    words = (search or "").casefold().split()
    return [e for e in index if all(w in _key(e).casefold() for w in words)]


def resolve(index: list[dict[str, str]], appearance: Any) -> str:
    """The ``.p2m`` file an appearance name or path stands for.

    Raises:
        ValueError: Empty, or a name several files share.
        LookupError: No such file or name.
    """
    text = str(appearance or "").strip()
    if not text:
        raise ValueError("appearance is required.")
    if text.lower().endswith(".p2m") and os.path.isabs(text):
        if not os.path.isfile(text):
            raise LookupError(f"There is no appearance file {text}.")
        return text
    wanted = text.replace("\\", "/").casefold()
    if wanted.endswith(".p2m"):
        wanted = wanted[: -len(".p2m")]
    if "/" in wanted:
        matches = [
            e
            for e in index
            if _key(e).casefold() == wanted or _key(e).casefold().endswith("/" + wanted)
        ]
    else:
        matches = [e for e in index if e["name"].casefold() == wanted]
    if len(matches) == 1:
        return matches[0]["file"]
    if matches:
        names = ", ".join(_key(e) for e in matches[:10])
        raise ValueError(
            f"{text!r} names {len(matches)} appearances ({names}); give the folder "
            "too, e.g. 'aluminum/brushed aluminum'."
        )
    close = difflib.get_close_matches(
        wanted.rsplit("/", 1)[-1], sorted({e["name"] for e in index}), n=5, cutoff=0.5
    )
    hint = f" Close: {', '.join(close)}." if close else ""
    raise LookupError(
        f"No appearance {text!r} in the library; use find_appearances.{hint}"
    )


def appearance_request(scope: Any, point_mm: Any) -> dict[str, Any]:
    """The checked scope and point (mm).

    Raises:
        ValueError: An unknown scope, or a point missing for a body or face
            (or given for the part).
    """
    kind = str(scope or "part").strip().lower()
    if kind not in SCOPES:
        raise ValueError(f"scope must be one of: {', '.join(SCOPES)}.")
    if kind == "part":
        if point_mm is not None:
            raise ValueError(
                "point_mm picks a body or face; leave it out for the part."
            )
        return {"scope": kind, "point_mm": None}
    try:
        point = [float(v) for v in point_mm]
    except (TypeError, ValueError):
        point = []
    if len(point) != 3 or not all(math.isfinite(v) for v in point):
        raise ValueError(f"point_mm (three numbers, mm) picks the {kind}.")
    return {"scope": kind, "point_mm": point}


def appearance_name(file: str) -> str:
    """An appearance's name: its file name without ``.p2m``."""
    base = os.path.basename(str(file).replace("\\", "/").replace("/", os.sep))
    return base[: -len(".p2m")] if base.lower().endswith(".p2m") else base


def same_file(a: str, b: str) -> bool:
    """Whether two paths name the same file, ignoring case and separators."""
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(
        os.path.normpath(b)
    )


def matches(entry: dict[str, Any], appearance: str) -> bool:
    """Whether a read-back appearance is the one named (by name or path)."""
    text = appearance.strip()
    if text.lower().endswith(".p2m") and os.path.isabs(text):
        return same_file(entry["file"], text)
    wanted = appearance_name(text).casefold()
    return entry["name"].casefold() == wanted


def has_target(entry: dict[str, Any], target: dict[str, Any]) -> bool:
    """Whether a read-back appearance sits on ``target``."""
    for got in entry["targets"]:
        if got["kind"] != target["kind"]:
            continue
        if target["kind"] == "part":
            return True
        if target["kind"] == "body" and got.get("body") == target.get("body"):
            return True
        if (
            target["kind"] == "face"
            and abs((got.get("face_area_mm2") or 0.0) - target["face_area_mm2"])
            <= _AREA_TOLERANCE_M2 * 1e6
        ):
            return True
    return False


# ---- COM side ----------------------------------------------------------------------


def _byref_long() -> Any:
    import pythoncom
    import win32com.client as win32

    return win32.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)


def _long_array(values: list[int]) -> Any:
    import pythoncom
    import win32com.client as win32

    return win32.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, values)


class SolidWorksLibraryAppearancesMixin:
    """Library appearances on the active part: find, apply, list, remove."""

    swApp: Any
    currentModel: Any
    is_connected: Any
    _attempt: Any
    _handle_com_operation: Any

    def _appearance_index(self) -> list[dict[str, str]]:
        exe = str(
            self._attempt(lambda: self.swApp.GetExecutablePath(), default="") or ""
        )
        return library_index(library_folder(exe))

    def _part_problem(self, operation: str) -> Any:
        from ..base import AdapterResult, AdapterResultStatus
        from .io import _doc_type

        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(self) != 1:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} needs an active part document: appearances "
                "here go on a part, its bodies or faces.",
            )
        return None

    def _extension(self) -> Any:
        from .com_utils import flag
        from .io import _sw_type_info

        model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
        ext = model.Extension
        flag(
            self,
            ext,
            "CreateRenderMaterial",
            "AddDisplayStateSpecificRenderMaterial",
            "GetRenderMaterials2",
            "DeleteDisplayStateSpecificRenderMaterial",
        )
        return model, ext

    def _describe_target(self, entity: Any) -> dict[str, Any]:
        from .com_utils import flag
        from .io import _sw_type_info

        face = _sw_type_info.flagged(entity, "IFace2")
        flag(self, face, "GetArea")
        area = self._attempt(lambda: float(face.GetArea()), default=None)
        if area is not None:
            return {"kind": "face", "face_area_mm2": round(area * 1e6, 6)}
        name = self._attempt(
            lambda: _sw_type_info.flagged(entity, "IBody2").Name, default=None
        )
        if isinstance(name, str) and name:
            return {"kind": "body", "body": name}
        return {"kind": "part"}

    def _read_appearances(self, ext: Any) -> list[tuple[Any, dict[str, Any]]]:
        from .com_utils import flag
        from .io import _sw_type_info

        read = []
        raw = self._attempt(lambda: ext.GetRenderMaterials2(THIS_DISPLAY_STATE, None))
        for material in list(raw or []):
            material = _sw_type_info.flagged(material, "IRenderMaterial")
            flag(self, material, "GetEntities", "GetMaterialIds")
            file = str(self._attempt(lambda m=material: m.FileName, default="") or "")
            entities = self._attempt(lambda m=material: m.GetEntities(), default=None)
            read.append(
                (
                    material,
                    {
                        "name": appearance_name(file),
                        "file": file,
                        "targets": [
                            self._describe_target(e) for e in list(entities or [])
                        ],
                    },
                )
            )
        return read

    async def find_appearances(self, search: str | None = None) -> Any:
        """See ``SolidWorksAdapter.find_appearances``."""
        from ..base import AdapterResult, AdapterResultStatus

        if not self.is_connected():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        def _find() -> dict[str, Any]:
            index = self._appearance_index()
            if not index:
                raise LookupError(
                    "SOLIDWORKS's appearance library has no .p2m files: "
                    "data\\graphics\\Materials is missing from the install."
                )
            found = search_index(index, search)
            return {
                "appearances": [
                    {"name": e["name"], "folder": e["folder"], "file": e["file"]}
                    for e in found[:_MAX_LISTED]
                ],
                "count": len(found),
                "total": len(index),
                "truncated": len(found) > _MAX_LISTED,
            }

        return self._handle_com_operation("find_appearances", _find)

    async def apply_appearance(
        self, appearance: str, scope: str = "part", point_mm: list[float] | None = None
    ) -> Any:
        """See ``SolidWorksAdapter.apply_appearance``."""
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import flag, run_clean
        from .io import _sw_type_info
        from .part_features import resolve_faces

        try:
            request = appearance_request(scope, point_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        problem = self._part_problem("apply_appearance")
        if problem is not None:
            return problem

        def _apply() -> dict[str, Any]:
            file = resolve(self._appearance_index(), appearance)
            model, ext = self._extension()
            if request["scope"] == "part":
                target, wanted = model, {"kind": "part"}
            else:
                face = _sw_type_info.flagged(
                    resolve_faces(self, [request["point_mm"]])[0], "IFace2"
                )
                if request["scope"] == "face":
                    target, wanted = face, self._describe_target(face)
                else:
                    flag(self, face, "GetBody")
                    target = _sw_type_info.flagged(face.GetBody(), "IBody2")
                    wanted = self._describe_target(target)
            material = _sw_type_info.flagged(
                ext.CreateRenderMaterial(file), "IRenderMaterial"
            )
            flag(self, material, "AddEntity")
            if not material.AddEntity(target):
                raise RuntimeError(
                    f"SOLIDWORKS would not take the {request['scope']} for the "
                    "appearance."
                )
            first, second = _byref_long(), _byref_long()
            added = ext.AddDisplayStateSpecificRenderMaterial(
                material, THIS_DISPLAY_STATE, None, first, second
            )
            self._attempt(lambda: model.GraphicsRedraw2(), default=None)
            listed = [entry for _m, entry in self._read_appearances(ext)]
            applied = [e for e in listed if same_file(e["file"], file)]
            if not added or not any(has_target(e, wanted) for e in applied):
                raise RuntimeError(
                    f"SOLIDWORKS did not apply {appearance_name(file)} to the "
                    f"{request['scope']}."
                )
            return {
                "appearance": appearance_name(file),
                "file": file,
                "scope": request["scope"],
                "point_mm": request["point_mm"],
                "target": wanted,
                "appearances": listed,
            }

        return run_clean(self, "apply_appearance", _apply)

    async def list_appearances(self) -> Any:
        """See ``SolidWorksAdapter.list_appearances``."""
        from .com_utils import run_clean

        problem = self._part_problem("list_appearances")
        if problem is not None:
            return problem

        def _list() -> dict[str, Any]:
            _model, ext = self._extension()
            listed = [entry for _m, entry in self._read_appearances(ext)]
            return {"appearances": listed, "count": len(listed)}

        return run_clean(self, "list_appearances", _list)

    async def remove_appearance(self, appearance: str | None = None) -> Any:
        """See ``SolidWorksAdapter.remove_appearance``."""
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import run_clean

        if appearance is not None and not str(appearance).strip():
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="appearance is a name; leave it out to remove all.",
            )
        problem = self._part_problem("remove_appearance")
        if problem is not None:
            return problem

        def picked(entry: dict[str, Any]) -> bool:
            return appearance is None or matches(entry, str(appearance))

        def _remove() -> dict[str, Any]:
            model, ext = self._extension()
            read = self._read_appearances(ext)
            chosen = [entry for _m, entry in read if picked(entry)]
            if appearance is not None and not chosen:
                names = sorted({entry["name"] for _m, entry in read})
                raise LookupError(
                    f"The part carries no appearance {appearance!r}; it carries "
                    f"{names}."
                )
            for _round in range(MAX_REMOVE_ROUNDS):
                left = [(m, entry) for m, entry in read if picked(entry)]
                if not left:
                    break
                for material, _entry in left:
                    first, second = _byref_long(), _byref_long()
                    self._attempt(
                        lambda m=material, a=first, b=second: m.GetMaterialIds(a, b)
                    )
                    ext.DeleteDisplayStateSpecificRenderMaterial(
                        _long_array([int(first.value)]),
                        _long_array([int(second.value)]),
                    )
                read = self._read_appearances(ext)
            self._attempt(lambda: model.GraphicsRedraw2(), default=None)
            remaining = [entry for _m, entry in read]
            stuck = [entry["name"] for entry in remaining if picked(entry)]
            if stuck:
                raise RuntimeError(
                    f"SOLIDWORKS did not remove the appearance {', '.join(sorted(set(stuck)))}."
                )
            return {
                "removed": sorted({entry["name"] for entry in chosen}),
                "appearances": remaining,
            }

        return run_clean(self, "remove_appearance", _remove)
