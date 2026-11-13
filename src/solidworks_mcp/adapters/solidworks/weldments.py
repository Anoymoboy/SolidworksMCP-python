"""Weldments: 3D sketch lines, the weldment profile library, structural members.

Call sequences come from the spike on SOLIDWORKS 2025 (``spikes/weldments/``,
``openspec/changes/add-weldments/design.md``):

- 3D sketch: ``IModelDoc2.Insert3DSketch2(True)`` opens it; with ``AddToDB``
  set, ``ISketchManager.CreateLine(x1, y1, z1, x2, y2, z2)`` (metres) lands
  exactly. ``ISketchManager.InsertSketch(True)`` (what ``exit_sketch`` calls)
  closes it. Segments are named ``Line1``... (``ISketchSegment.GetName``).
- Profile library: ``GetUserPreferenceStringValue(29)`` is the folder, laid
  out ``<standard>\\<type>.sldlfp`` with one configuration per size
  (``ISldWorks.GetConfigurationNames`` reads them without opening the file),
  or ``<standard>\\<type>\\<size>.sldlfp`` in older libraries.
- Structural member: ``InsertWeldmentFeature()`` when the part is not a
  weldment yet, one ``CreateStructuralMemberGroup()`` per group with
  ``Segments`` a ``VARIANT(VT_ARRAY | VT_DISPATCH)``, then
  ``InsertStructuralWeldment5(path, 1, True, groups, configuration)``.
  ``CornerTreatmentType`` 1 is end miter; 2 and 3 (end butt) are stored but
  build nothing different, so only ``none`` and ``miter`` are offered. A group
  whose segments branch builds nothing (the call returns ``None``).
"""

from __future__ import annotations

import math
import os
from collections.abc import Callable
from typing import Any, cast

from ..base import AdapterResult, AdapterResultStatus

# swUserPreferenceStringValue_e index of File Locations > Weldment Profiles
# (not in the type library's enums; found by the spike).
WELDMENT_PROFILE_FOLDER_PREF = 29
PROFILE_EXTENSION = ".sldlfp"
CORNER_TREATMENTS = {"none": 0, "miter": 1}
# Points closer than this (mm) are the same sketch point.
_POINT_TOLERANCE_MM = 1e-3
BRANCH_MESSAGE = (
    "each group must be a chain of connected segments without branches, or a "
    "set of parallel segments; put segments that meet at a T or a cross in "
    "different groups (a later group is trimmed against the earlier ones)"
)


def _error(message: str) -> AdapterResult[Any]:
    return AdapterResult(status=AdapterResultStatus.ERROR, error=message)


def _flag(obj: Any, *names: str) -> Any:
    """Flag the named members as methods (late binding) and return ``obj``."""
    if obj is not None:
        from .. import sw_type_info

        sw_type_info.flag_members(obj, *names)
    return obj


def _dispatch_array(items: list[Any]) -> Any:
    """A ``VARIANT(VT_ARRAY | VT_DISPATCH)`` of COM objects."""
    import pythoncom
    import win32com.client as win32com_client

    return win32com_client.VARIANT(
        pythoncom.VT_ARRAY | pythoncom.VT_DISPATCH, list(items)
    )


# ----------------------------------------------------------------------
# Pure helpers (no COM)
# ----------------------------------------------------------------------


def check_3d_line(start_mm: list[float], end_mm: list[float]) -> str | None:
    """Return a problem with a 3D line's points, or ``None``."""
    for label, point in (("start_mm", start_mm), ("end_mm", end_mm)):
        if len(point) != 3:
            return f"{label} must be [x, y, z] in mm"
    if math.dist(start_mm, end_mm) < _POINT_TOLERANCE_MM:
        return "start_mm and end_mm are the same point; a line needs length"
    return None


def walk_profile_library(
    root: str,
    sizes_of: Callable[[str], list[str]],
    standard: str | None = None,
    profile_type: str | None = None,
    listdir: Callable[[str], list[str]] = os.listdir,
    isdir: Callable[[str], bool] = os.path.isdir,
    join: Callable[..., str] = os.path.join,
) -> list[dict[str, Any]]:
    """The library's standards, each with its profile types and their sizes.

    Both layouts are read: ``<standard>/<type>.sldlfp`` whose sizes are its
    configurations (``sizes_of``), and ``<standard>/<type>/<size>.sldlfp``.
    Sizes are read only for the standards kept by the ``standard`` filter
    (reading every file's configurations is slow); without a filter each
    type's ``sizes`` is ``None``. Names match regardless of case.

    Raises:
        LookupError: ``standard`` or ``profile_type`` is not in the library.
    """
    standards = sorted(
        (n for n in listdir(root) if isdir(join(root, n))), key=str.lower
    )
    if standard is not None:
        chosen = [n for n in standards if n.lower() == standard.lower()]
        if not chosen:
            raise LookupError(
                f"Standard {standard!r} is not in the weldment profile library "
                f"({root}); it has: {', '.join(standards) or 'nothing'}"
            )
        standards = chosen
    out: list[dict[str, Any]] = []
    for name in standards:
        folder = join(root, name)
        types: list[dict[str, Any]] = []
        for entry in sorted(listdir(folder), key=str.lower):
            path = join(folder, entry)
            if isdir(path):
                files = sorted(
                    f[: -len(PROFILE_EXTENSION)]
                    for f in listdir(path)
                    if f.lower().endswith(PROFILE_EXTENSION)
                )
                if files:
                    types.append(
                        {
                            "name": entry,
                            "path": path,
                            "layout": "file_per_size",
                            "sizes": files,
                        }
                    )
            elif entry.lower().endswith(PROFILE_EXTENSION):
                types.append(
                    {
                        "name": entry[: -len(PROFILE_EXTENSION)],
                        "path": path,
                        "layout": "configurations",
                        "sizes": None,
                    }
                )
        if profile_type is not None:
            kept = [t for t in types if t["name"].lower() == profile_type.lower()]
            if not kept:
                raise LookupError(
                    f"Profile type {profile_type!r} is not in the weldment "
                    f"profile library under {name!r}; it has: "
                    f"{', '.join(t['name'] for t in types) or 'nothing'}"
                )
            types = kept
        if standard is not None:
            for t in types:
                if t["layout"] == "configurations":
                    t["sizes"] = list(sizes_of(t["path"]))
        out.append({"name": name, "types": types})
    return out


def resolve_profile(
    standards: list[dict[str, Any]], profile_type: str, size: str | None
) -> tuple[str, str]:
    """The profile file and configuration for one type and size.

    ``standards`` is :func:`walk_profile_library` filtered to one standard.
    A type with no sizes (a single-profile file) takes ``size`` ``None``.

    Raises:
        LookupError: the type or size is not in the library.
    """
    types = standards[0]["types"]
    match = [t for t in types if t["name"].lower() == profile_type.lower()]
    if not match:
        raise LookupError(
            f"Profile type {profile_type!r} is not in the weldment profile "
            f"library under {standards[0]['name']!r}; it has: "
            f"{', '.join(t['name'] for t in types) or 'nothing'}"
        )
    entry = match[0]
    sizes: list[str] = entry["sizes"] or []
    if not sizes:
        if size:
            raise LookupError(
                f"Size {size!r} is not a size of {entry['name']!r}: that "
                "profile has one size; leave size out"
            )
        return entry["path"], ""
    if size is None:
        raise LookupError(f"Give a size of {entry['name']!r}: {', '.join(sizes)}")
    chosen = [s for s in sizes if s.lower() == size.strip().lower()]
    if not chosen:
        raise LookupError(
            f"Size {size!r} is not a size of {entry['name']!r}; sizes: "
            f"{', '.join(sizes)}"
        )
    if entry["layout"] == "file_per_size":
        return os.path.join(entry["path"], chosen[0] + PROFILE_EXTENSION), ""
    return entry["path"], chosen[0]


def check_groups(groups: list[dict[str, Any]]) -> str | None:
    """Return a problem with the groups' shape, or ``None``."""
    if not groups:
        return "groups needs at least one group of segment names"
    seen: set[str] = set()
    for index, group in enumerate(groups, start=1):
        segments = group.get("segments") or []
        if not segments:
            return f"group {index} has no segments"
        for name in segments:
            if name in seen:
                return f"segment {name!r} is in more than one group"
            seen.add(name)
        corner = group.get("corner_treatment", "miter")
        if corner not in CORNER_TREATMENTS:
            return (
                f"group {index}: corner_treatment {corner!r} is not one of "
                f"{', '.join(CORNER_TREATMENTS)}"
            )
        for key in ("gap_within_group_mm", "gap_other_groups_mm"):
            value = group.get(key)
            if value is not None and value < 0:
                return f"group {index}: {key} must not be negative"
    return None


def branching_group(
    groups: list[dict[str, Any]],
    endpoints: dict[str, tuple[tuple[float, ...], tuple[float, ...]]],
) -> int | None:
    """The 1-based index of the first group whose segments branch, or ``None``.

    A group branches when one point is shared by three or more of its
    segments. ``endpoints`` maps a segment name to its two end points (mm);
    segments without known end points (arcs, splines) are skipped.
    """
    for index, group in enumerate(groups, start=1):
        counts: dict[tuple[float, ...], int] = {}
        for name in group["segments"]:
            for point in endpoints.get(name, ()):
                key = tuple(round(v / _POINT_TOLERANCE_MM) for v in point)
                counts[key] = counts.get(key, 0) + 1
        if any(n >= 3 for n in counts.values()):
            return index
    return None


def member_lengths(cut_lists: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each cut list folder's name, quantity and member length (mm)."""

    def _number(props: dict[str, Any], key: str) -> float | None:
        raw = (props.get(key) or {}).get("resolved")
        try:
            return float(str(raw).replace(",", "."))
        except (TypeError, ValueError):
            return None

    out = []
    for folder in cut_lists:
        props = folder.get("properties") or {}
        quantity = _number(props, "QUANTITY")
        out.append(
            {
                "folder": folder.get("name"),
                "quantity": int(quantity)
                if quantity is not None
                else folder.get("body_count"),
                "length_mm": _number(props, "LENGTH"),
                "description": (props.get("DESCRIPTION") or {}).get("resolved"),
            }
        )
    return out


# ----------------------------------------------------------------------
# Real adapter mixin
# ----------------------------------------------------------------------


class SolidWorksWeldmentsMixin:
    """Weldment operations for :class:`PyWin32Adapter`."""

    currentModel: Any
    swApp: Any
    _attempt: Any

    def _wm_require_part(self, operation: str) -> AdapterResult[Any] | None:
        return cast(
            "AdapterResult[Any] | None",
            self._require_doc_type({1}, operation),  # type: ignore[attr-defined]
        )

    def _wm_library_root(self) -> str:
        """The weldment profile folder SOLIDWORKS is set to use."""
        app = _flag(self.swApp, "GetUserPreferenceStringValue", "RevisionNumber")
        root = self._attempt(
            lambda: app.GetUserPreferenceStringValue(WELDMENT_PROFILE_FOLDER_PREF)
        )
        for candidate in str(root or "").split(";"):
            if candidate and os.path.isdir(candidate):
                return candidate
        revision = str(self._attempt(lambda: app.RevisionNumber()) or "")
        year = 1992 + int(revision.split(".")[0]) if revision[:2].isdigit() else None
        fallback = os.path.join(
            os.environ.get("ProgramData", r"C:\ProgramData"),
            "SOLIDWORKS",
            f"SOLIDWORKS {year}" if year else "SOLIDWORKS",
            "weldment profiles",
        )
        if os.path.isdir(fallback):
            return fallback
        raise LookupError(
            "No weldment profile folder found: SOLIDWORKS' File Locations > "
            f"Weldment Profiles is {root!r}, and {fallback} does not exist"
        )

    def _wm_sizes_of(self, path: str) -> list[str]:
        app = _flag(self.swApp, "GetConfigurationNames")
        names = self._attempt(lambda: app.GetConfigurationNames(path)) or ()
        return [str(n) for n in names]

    def _wm_library(
        self, standard: str | None, profile_type: str | None
    ) -> tuple[str, list[dict[str, Any]]]:
        root = self._wm_library_root()
        return root, walk_profile_library(
            root, self._wm_sizes_of, standard, profile_type
        )

    async def create_3d_sketch(self) -> AdapterResult[str]:
        """Open a 3D sketch on the active part; see base."""
        guard = self._wm_require_part("create_3d_sketch")
        if guard is not None:
            return guard

        def _open() -> str:
            model = _flag(
                self.currentModel,
                "Insert3DSketch2",
                "ClearSelection2",
                "GetActiveSketch2",
            )
            if self._attempt(lambda: model.GetActiveSketch2()) is not None:
                raise RuntimeError(
                    "A sketch is already open; close it with exit_sketch first"
                )
            model.ClearSelection2(True)
            model.Insert3DSketch2(True)
            manager = _flag(model.SketchManager, "CreateLine", "InsertSketch")
            sketch = self._attempt(lambda: manager.ActiveSketch)
            if sketch is None:
                raise RuntimeError("SOLIDWORKS opened no 3D sketch")
            adapter = cast(Any, self)
            adapter.currentSketchManager = manager
            adapter.currentSketch = sketch
            adapter._reset_sketch_entity_registry()
            # Exact coordinates, no inference snapping (as create_sketch).
            manager.AddToDB = True
            adapter._sketch_count += 1
            name = str(sketch.Name)
            adapter._last_sketch_name = name
            return name

        return cast(
            "AdapterResult[str]",
            self._handle_com_operation("create_3d_sketch", _open),  # type: ignore[attr-defined]
        )

    async def add_3d_line(
        self, start_mm: list[float], end_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Add a line in space to the open 3D sketch; see base."""
        problem = check_3d_line(start_mm, end_mm)
        if problem:
            return _error(problem)
        adapter = cast(Any, self)
        manager = adapter.currentSketchManager
        if manager is None:
            return _error("No active sketch: call create_3d_sketch first")

        def _line() -> dict[str, Any]:
            sketch = _flag(adapter.currentSketch, "Is3D")
            if self._attempt(lambda: sketch.Is3D()) is False:
                raise ValueError(
                    "The open sketch is 2D; add_3d_line needs a 3D sketch "
                    "(exit_sketch, then create_3d_sketch)"
                )
            metres = [v / 1000.0 for v in (*start_mm, *end_mm)]
            line = manager.CreateLine(*metres)
            if line is None:
                raise RuntimeError("SOLIDWORKS did not create the line")
            entity_id = adapter._register_sketch_entity("Line", line)
            name = self._attempt(lambda: _flag(line, "GetName").GetName())
            return {
                "entity_id": entity_id,
                "segment_name": None if name is None else str(name),
                "sketch": str(sketch.Name),
                "length_mm": round(math.dist(start_mm, end_mm), 6),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_3d_line", _line),  # type: ignore[attr-defined]
        )

    async def list_weldment_profiles(
        self, standard: str | None = None, profile_type: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """List the weldment profile library; see base."""

        def _list() -> dict[str, Any]:
            root, standards = self._wm_library(standard, profile_type)
            return {"library": root, "standards": standards}

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("list_weldment_profiles", _list),  # type: ignore[attr-defined]
        )

    def _wm_segments(self, sketch_name: str) -> dict[str, Any]:
        """The named sketch's segments by SOLIDWORKS name."""
        model = _flag(self.currentModel, "FeatureByName")
        feature = self._attempt(lambda: model.FeatureByName(sketch_name))
        if feature is None:
            raise LookupError(f"Sketch {sketch_name!r} not found")
        sketch = _flag(
            self._attempt(
                lambda: _flag(feature, "GetSpecificFeature2").GetSpecificFeature2()
            ),
            "GetSketchSegments",
        )
        raw = self._attempt(lambda: sketch.GetSketchSegments()) if sketch else None
        segments: dict[str, Any] = {}
        for segment in raw or ():
            name = self._attempt(lambda s=segment: _flag(s, "GetName").GetName())
            if name:
                segments[str(name)] = segment
        if not segments:
            raise LookupError(f"Sketch {sketch_name!r} has no segments")
        return segments

    def _wm_endpoints(
        self, segment: Any
    ) -> tuple[tuple[float, ...], tuple[float, ...]] | None:
        """A line segment's end points in mm; ``None`` for other segments."""
        line = _flag(segment, "GetStartPoint2", "GetEndPoint2")
        start = self._attempt(lambda: line.GetStartPoint2())
        end = self._attempt(lambda: line.GetEndPoint2())
        if start is None or end is None:
            return None
        try:
            return (
                tuple(float(v) * 1000.0 for v in (start.X, start.Y, start.Z)),
                tuple(float(v) * 1000.0 for v in (end.X, end.Y, end.Z)),
            )
        except (AttributeError, TypeError):
            return None

    def _wm_build_member(
        self,
        sketch_name: str,
        path: str,
        configuration: str,
        groups: list[dict[str, Any]],
    ) -> dict[str, Any]:
        model = _flag(self.currentModel, "ClearSelection2", "EditUndo2")
        segments = self._wm_segments(sketch_name)
        missing = [n for g in groups for n in g["segments"] if n not in segments]
        if missing:
            raise LookupError(
                f"{', '.join(repr(n) for n in missing)} is not a segment of "
                f"{sketch_name!r}; it has: {', '.join(segments)}"
            )
        endpoints = {
            name: ends
            for name, segment in segments.items()
            if (ends := self._wm_endpoints(segment)) is not None
        }
        branch = branching_group(groups, endpoints)
        if branch is not None:
            raise ValueError(f"Group {branch} branches: {BRANCH_MESSAGE}")

        part = _flag(model, "IsWeldment")
        manager = _flag(
            model.FeatureManager,
            "InsertWeldmentFeature",
            "CreateStructuralMemberGroup",
            "InsertStructuralWeldment5",
        )
        weldment_added = False
        if not self._attempt(lambda: part.IsWeldment(), default=False):
            if manager.InsertWeldmentFeature() is None:
                raise RuntimeError("SOLIDWORKS did not add the Weldment feature")
            weldment_added = True

        com_groups = []
        for group in groups:
            com = manager.CreateStructuralMemberGroup()
            com.Segments = _dispatch_array([segments[n] for n in group["segments"]])
            corner = CORNER_TREATMENTS[group.get("corner_treatment", "miter")]
            com.ApplyCornerTreatment = corner != 0
            if corner:
                com.CornerTreatmentType = corner
            if group.get("gap_within_group_mm") is not None:
                com.GapWithinGroup = group["gap_within_group_mm"] / 1000.0
            if group.get("gap_other_groups_mm") is not None:
                com.GapForOtherGroups = group["gap_other_groups_mm"] / 1000.0
            if group.get("rotation_deg"):
                com.Angle = math.radians(group["rotation_deg"])
            com_groups.append(com)
        model.ClearSelection2(True)
        feature = manager.InsertStructuralWeldment5(
            path, 1, True, _dispatch_array(com_groups), configuration
        )
        if feature is None:
            if weldment_added:
                self._attempt(lambda: model.EditUndo2(1))
            raise RuntimeError(
                "SOLIDWORKS did not build the structural member: "
                + BRANCH_MESSAGE
                + "; also check the segments are not all in one point"
            )
        bodies = self._attempt(
            lambda: _flag(model, "GetBodies2").GetBodies2(0, True), default=()
        )
        return {
            "feature": str(feature.Name),
            "weldment_added": weldment_added,
            "profile_path": path,
            "size": configuration or None,
            "groups": len(groups),
            "body_count": len(bodies or ()),
            "volume_mm3": self._sm_volume(),  # type: ignore[attr-defined]
        }

    async def add_structural_member(
        self,
        sketch_name: str,
        standard: str,
        profile_type: str,
        size: str | None,
        groups: list[dict[str, Any]],
    ) -> AdapterResult[dict[str, Any]]:
        """Build structural members along sketch segments; see base."""
        guard = self._wm_require_part("add_structural_member")
        if guard is not None:
            return guard
        problem = check_groups(groups)
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            _root, standards = self._wm_library(standard, profile_type)
            path, configuration = resolve_profile(standards, profile_type, size)
            return self._wm_build_member(sketch_name, path, configuration, groups)

        result = cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_structural_member", _build),  # type: ignore[attr-defined]
        )
        if result.is_success and result.data is not None:
            cut = await self.get_cut_list_properties()  # type: ignore[attr-defined]
            result.data["members"] = (
                member_lengths(cut.data.get("cut_lists", []))
                if cut.is_success and cut.data
                else []
            )
        return result
