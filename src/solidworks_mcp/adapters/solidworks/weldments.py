"""Weldments: 3D sketch lines, the weldment profile library, structural members.

Call sequences come from the spike on SOLIDWORKS 2025 (``spikes/weldments/``,
``openspec/changes/archive/2026-11-13-add-weldments/design.md``):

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
  ``CornerTreatmentType`` 1 is end miter, 2 and 3 end butt 1 and 2 (one
  member runs through the corner, the other stops at its face). A group
  whose segments branch builds nothing (the call returns ``None``).
- Profile alignment: ``AlignmentVector`` is a sketch segment and
  ``AlignAxis`` the profile axis that follows it, 1 horizontal, 2 vertical.
- 3D arcs: ``ISketchManager.Create3PointArc(start, end, point on the arc)``
  (metres). The benchmark frame's checks are in
  ``openspec/changes/archive/2026-11-13-weldment-benchmark-gaps/design.md``.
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
CORNER_TREATMENTS = {"none": 0, "miter": 1, "butt1": 2, "butt2": 3}
# IStructuralMemberGroup.AlignAxis: which profile axis follows the
# alignment segment (weldment-benchmark-gaps design D2).
ALIGN_AXES = {"horizontal": 1, "vertical": 2}
ALIGN_AXIS_NAMES = {v: k for k, v in ALIGN_AXES.items()}
# InsertWeldmentTrimFeature2 end conditions (spike, design.md D6).
TRIM_CORNER_TYPES = {"end_trim": 0, "end_miter": 1, "end_butt1": 2, "end_butt2": 3}
# InsertWeldmentTrimFeature2 option bit that applies the gap (a weld gap at
# miter and butt corners; end trim ignores it).
TRIM_APPLY_GAP = 8
# InsertGussetFeature2 LocType and DirType.
GUSSET_LOCATIONS = {"start": 0, "mid": 1, "end": 2}
GUSSET_SIDES = {"side1": 0, "both": 1, "side2": 2}
# A point names the face it lies on within this distance.
PICK_TOLERANCE_MM = 0.5
CORNER_TREATMENT_NAMES = {0: "none", 1: "miter", 2: "butt1", 3: "butt2"}
MEMBER_FEATURE_TYPE = "WeldMemberFeat"
NOT_A_WELDMENT = (
    "The active part is not a weldment; build members with add_structural_member first"
)
# Points closer than this (mm) are the same sketch point.
_POINT_TOLERANCE_MM = 1e-3
# The API's end trim (and trimming to a face) changes no member
# (weldment-benchmark-gaps design D3).
END_TRIM_REFUSED = (
    "end_trim and face boundaries are not supported: SOLIDWORKS' Trim/Extend "
    "end trim changes nothing through the API. Cut the members flat with "
    "trim_members_to_plane (at a member face or a plane; extend: true and "
    "gap_mm for a member butting another at a T), or join a corner with "
    "end_miter, end_butt1, end_butt2 or miter_corner"
)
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


def check_3d_arc(
    start_mm: list[float], through_mm: list[float], end_mm: list[float]
) -> str | None:
    """Return a problem with a 3D arc's three points, or ``None``."""
    points = (("start_mm", start_mm), ("through_mm", through_mm), ("end_mm", end_mm))
    for label, point in points:
        if len(point) != 3:
            return f"{label} must be [x, y, z] in mm"
    for (la, a), (lb, b) in (
        (points[0], points[1]),
        (points[1], points[2]),
        (points[0], points[2]),
    ):
        if math.dist(a, b) < _POINT_TOLERANCE_MM:
            return (
                f"{la} and {lb} are the same point; an arc needs three distinct points"
            )
    u = [b - a for a, b in zip(start_mm, through_mm, strict=True)]
    v = [b - a for a, b in zip(start_mm, end_mm, strict=True)]
    cross = (
        u[1] * v[2] - u[2] * v[1],
        u[2] * v[0] - u[0] * v[2],
        u[0] * v[1] - u[1] * v[0],
    )
    if math.hypot(*cross) <= 1e-9 * math.hypot(*u) * math.hypot(*v):
        return (
            "start_mm, through_mm and end_mm lie on one line; give through_mm "
            "on the arc between the ends (e.g. its midpoint)"
        )
    return None


def _arc_mismatch(geometry: dict[str, Any], length_m: Any, radius_m: Any) -> str | None:
    """How the arc SOLIDWORKS made differs from the three points, or ``None``.

    Unreadable values are not checked. Allowed: 0.01 mm or 0.1 %.
    """
    for label, read, want in (
        ("length", length_m, geometry["length_mm"]),
        ("radius", radius_m, geometry["radius_mm"]),
    ):
        try:
            got = float(read) * 1000.0
        except (TypeError, ValueError):
            continue
        if abs(got - want) > max(0.01, want * 0.001):
            return f"{label} {got:.3f} mm, expected {want:.3f} mm"
    return None


def arc_through(
    start_mm: list[float], through_mm: list[float], end_mm: list[float]
) -> dict[str, Any]:
    """The circle through three points: centre, radius and the arc's length.

    The arc runs from ``start_mm`` through ``through_mm`` to ``end_mm``. The
    points must pass ``check_3d_arc``.
    """
    a, b, c = (list(map(float, p)) for p in (start_mm, through_mm, end_mm))

    def sub_(x: list[float], y: list[float]) -> list[float]:
        return [x[i] - y[i] for i in range(3)]

    def dot(x: list[float], y: list[float]) -> float:
        return sum(x[i] * y[i] for i in range(3))

    def cross(x: list[float], y: list[float]) -> list[float]:
        return [
            x[1] * y[2] - x[2] * y[1],
            x[2] * y[0] - x[0] * y[2],
            x[0] * y[1] - x[1] * y[0],
        ]

    ab, ac = sub_(b, a), sub_(c, a)
    n = cross(ab, ac)
    nn = dot(n, n)
    term = [
        (dot(ac, ac) * cross(n, ab)[i] + dot(ab, ab) * cross(ac, n)[i]) / (2 * nn)
        for i in range(3)
    ]
    centre = [a[i] + term[i] for i in range(3)]
    radius = math.dist(centre, a)

    def angle(p: list[float]) -> float:
        # Angle of p about the centre, counter-clockwise about n, from a.
        x_axis = sub_(a, centre)
        y_axis = cross(n, x_axis)
        v = sub_(p, centre)
        theta = math.atan2(dot(v, y_axis) / math.sqrt(nn), dot(v, x_axis))
        return theta % (2 * math.pi)

    # With n = ab x ac, a -> b -> c runs counter-clockwise about n, so the
    # arc from a through b ends at c's angle.
    sweep = angle(c)
    return {
        "center_mm": [round(v, 6) for v in centre],
        "radius_mm": round(radius, 6),
        "length_mm": round(radius * sweep, 6),
    }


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
        problem = _alignment_problem(f"group {index}", group)
        if problem:
            return problem
    return None


def _alignment_problem(
    label: str, group: dict[str, Any], need_segment: bool = True
) -> str | None:
    """A bad alignment; an edit may change the axis of an existing alignment."""
    axis = group.get("align_axis")
    if axis is not None and axis not in ALIGN_AXES:
        return f"{label}: align_axis {axis!r} is not one of {', '.join(ALIGN_AXES)}"
    if need_segment and axis is not None and not group.get("align_with_segment"):
        return (
            f"{label}: align_axis needs align_with_segment, the sketch segment "
            "the profile axis lines up with"
        )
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


def _point_problem(points: list[list[float]], label: str) -> str | None:
    if not points:
        return f"{label} needs at least one [x, y, z] point in mm"
    if any(len(p) != 3 for p in points):
        return f"Each point in {label} needs x, y and z (mm)"
    return None


def profile_from_path(root: str, path: str) -> tuple[str | None, str | None]:
    """The standard and profile type of a profile file under the library.

    ``<root>/<standard>/<type>.sldlfp`` and ``<root>/<standard>/<type>/
    <size>.sldlfp`` both work; a file outside the library gives
    ``(None, None)``. Separators and case are ignored.
    """
    norm = [p for p in path.replace("/", "\\").split("\\") if p]
    base = [p for p in root.replace("/", "\\").split("\\") if p]
    if [p.lower() for p in norm[: len(base)]] != [p.lower() for p in base]:
        return None, None
    rest = norm[len(base) :]
    if len(rest) == 2 and rest[1].lower().endswith(PROFILE_EXTENSION):
        return rest[0], rest[1][: -len(PROFILE_EXTENSION)]
    if len(rest) == 3 and rest[2].lower().endswith(PROFILE_EXTENSION):
        return rest[0], rest[1]
    return None, None


_BAD_NAME_CHARS = set('\\/:*?"<>|')


def check_profile_names(standard: str, profile_type: str, size: str) -> str | None:
    """Return a problem with the names a new profile is filed under, or ``None``."""
    for label, value in (
        ("standard", standard),
        ("profile_type", profile_type),
        ("size", size),
    ):
        if not value or value != value.strip():
            return f"{label} must be a name without leading or trailing spaces"
        bad = sorted(set(value) & _BAD_NAME_CHARS)
        if bad or value in (".", ".."):
            return (
                f"{label} {value!r} may not contain any of "
                '\\ / : * ? " < > | (it becomes a folder or file name)'
            )
    return None


def profile_description(profile_type: str, size: str, description: str | None) -> str:
    """The cut list DESCRIPTION a new profile carries."""
    return description.strip() if description else f"{profile_type} {size}".upper()


#: Named pierce points: fractions (u, v) of the profile outline's box, from
#: its minimum corner (0, 0) to its maximum (1, 1).
PIERCE_POINTS: dict[str, tuple[float, float]] = {
    "center": (0.5, 0.5),
    "top_mid": (0.5, 1.0),
    "bottom_mid": (0.5, 0.0),
    "left_mid": (0.0, 0.5),
    "right_mid": (1.0, 0.5),
    "top_left": (0.0, 1.0),
    "top_right": (1.0, 1.0),
    "bottom_left": (0.0, 0.0),
    "bottom_right": (1.0, 0.0),
}
_PIERCE_TOLERANCE_MM = 1e-3


def check_pierce_point(pierce_point: Any) -> str | None:
    """Return a problem with a ``pierce_point`` input, or ``None``."""
    if pierce_point is None or (
        isinstance(pierce_point, str) and pierce_point in PIERCE_POINTS
    ):
        return None
    if (
        isinstance(pierce_point, (list, tuple))
        and len(pierce_point) == 2
        and all(isinstance(v, (int, float)) for v in pierce_point)
    ):
        return None
    return (
        f"pierce_point must be one of {', '.join(PIERCE_POINTS)} or [u, v] in mm "
        "in the profile sketch"
    )


def pierce_uv(
    pierce_point: Any, box_mm: tuple[float, float, float, float]
) -> tuple[float, float] | None:
    """The profile-sketch point (mm) a member is pierced at.

    ``box_mm`` is the profile outline's (u0, v0, u1, v1). ``center`` (the
    profile's own origin, SOLIDWORKS' default) gives ``None``.

    Raises:
        ValueError: The point lies outside the profile's outline box.
    """
    if pierce_point is None or pierce_point == "center":
        return None
    u0, v0, u1, v1 = box_mm
    if isinstance(pierce_point, str):
        fu, fv = PIERCE_POINTS[pierce_point]
        return (round(u0 + fu * (u1 - u0), 6), round(v0 + fv * (v1 - v0), 6))
    u, v = (float(c) for c in pierce_point)
    tol = _PIERCE_TOLERANCE_MM
    if not (u0 - tol <= u <= u1 + tol and v0 - tol <= v <= v1 + tol):
        raise ValueError(
            f"pierce_point [{u:g}, {v:g}] is outside the profile, which spans "
            f"u {u0:g}..{u1:g} and v {v0:g}..{v1:g} mm"
        )
    return (u, v)


def check_member_edit(
    size: str | None,
    standard: str | None,
    profile_type: str | None,
    groups: list[dict[str, Any]],
    pierce_point: Any = None,
) -> str | None:
    """Return a problem with an edit's shape, or ``None``."""
    if (
        size is None
        and profile_type is None
        and standard is None
        and not groups
        and pierce_point is None
    ):
        return (
            "Nothing to change: give a size, a profile, a pierce point or group changes"
        )
    problem = check_pierce_point(pierce_point)
    if problem:
        return problem
    if (standard is None) != (profile_type is None):
        return "A new profile needs both standard and profile_type"
    seen: set[int] = set()
    for change in groups:
        number = change.get("group")
        if not isinstance(number, int) or number < 1:
            return "Each group change needs group, a number from 1"
        if number in seen:
            return f"group {number} is changed more than once"
        seen.add(number)
        corner = change.get("corner_treatment")
        if corner is not None and corner not in CORNER_TREATMENTS:
            return (
                f"group {number}: corner_treatment {corner!r} is not one of "
                f"{', '.join(CORNER_TREATMENTS)}"
            )
        for key in ("gap_within_group_mm", "gap_other_groups_mm"):
            value = change.get(key)
            if value is not None and value < 0:
                return f"group {number}: {key} must not be negative"
        problem = _alignment_problem(f"group {number}", change, need_segment=False)
        if problem:
            return problem
    return None


def check_trim_inputs(
    corner_type: str,
    trim_points_mm: list[list[float]],
    boundary_points_mm: list[list[float]],
    boundary: str,
    gap_mm: float,
) -> str | None:
    """Return a problem with Trim/Extend inputs, or ``None``."""
    if corner_type not in TRIM_CORNER_TYPES:
        return f"corner_type must be one of {', '.join(TRIM_CORNER_TYPES)}"
    if boundary not in ("bodies", "face"):
        return "boundary must be 'bodies' or 'face'"
    problem = _point_problem(trim_points_mm, "trim_points_mm") or _point_problem(
        boundary_points_mm, "boundary_points_mm"
    )
    if problem:
        return problem
    if gap_mm < 0:
        return "gap_mm must not be negative"
    if corner_type == "end_trim" or boundary != "bodies":
        return END_TRIM_REFUSED
    if len(trim_points_mm) != 1 or len(boundary_points_mm) != 1:
        return (
            f"{corner_type} joins two members: give one point in "
            "trim_points_mm and one in boundary_points_mm"
        )
    return None


def check_end_cap_inputs(
    face_point_mm: list[float],
    thickness_mm: float,
    direction: str,
    offset_mm: float | None,
    thickness_ratio: float,
    chamfer_mm: float | None,
) -> str | None:
    """Return a problem with end cap inputs, or ``None``."""
    if len(face_point_mm) != 3:
        return "face_point_mm needs x, y and z (mm)"
    if thickness_mm <= 0:
        return "thickness_mm must be more than 0"
    if direction not in ("outward", "inward"):
        return "direction must be 'outward' or 'inward'"
    if offset_mm is not None and offset_mm < 0:
        return "offset_mm must not be negative"
    if not 0 < thickness_ratio < 1:
        return "thickness_ratio must be between 0 and 1"
    if chamfer_mm is not None and chamfer_mm <= 0:
        return "chamfer_mm must be more than 0 (leave it out for square corners)"
    return None


def check_gusset_inputs(
    face_points_mm: list[list[float]],
    profile: str,
    leg1_mm: float,
    leg2_mm: float,
    polygon_edge_mm: float | None,
    thickness_mm: float,
    thickness_side: str,
    location: str,
) -> str | None:
    """Return a problem with gusset inputs, or ``None``."""
    if len(face_points_mm) != 2 or any(len(p) != 3 for p in face_points_mm):
        return "face_points_mm needs two [x, y, z] points (mm), one on each face"
    if profile not in ("triangular", "polygonal"):
        return "profile must be 'triangular' or 'polygonal'"
    if leg1_mm <= 0 or leg2_mm <= 0 or thickness_mm <= 0:
        return "leg1_mm, leg2_mm and thickness_mm must be more than 0"
    if profile == "polygonal":
        if polygon_edge_mm is None or polygon_edge_mm <= 0:
            return "A polygonal gusset needs polygon_edge_mm more than 0"
        if polygon_edge_mm >= min(leg1_mm, leg2_mm):
            return "polygon_edge_mm must be shorter than both legs"
    elif polygon_edge_mm is not None:
        return "polygon_edge_mm is for a polygonal profile only"
    if thickness_side not in GUSSET_SIDES:
        return f"thickness_side must be one of {', '.join(GUSSET_SIDES)}"
    if location not in GUSSET_LOCATIONS:
        return f"location must be one of {', '.join(GUSSET_LOCATIONS)}"
    return None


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

    async def add_3d_arc(
        self,
        start_mm: list[float],
        through_mm: list[float],
        end_mm: list[float],
    ) -> AdapterResult[dict[str, Any]]:
        """Add an arc through three points to the open 3D sketch; see base."""
        problem = check_3d_arc(start_mm, through_mm, end_mm)
        if problem:
            return _error(problem)
        adapter = cast(Any, self)
        manager = adapter.currentSketchManager
        if manager is None:
            return _error("No active sketch: call create_3d_sketch first")

        def _arc() -> dict[str, Any]:
            sketch = _flag(adapter.currentSketch, "Is3D")
            if self._attempt(lambda: sketch.Is3D()) is False:
                raise ValueError(
                    "The open sketch is 2D; add_3d_arc needs a 3D sketch "
                    "(exit_sketch, then create_3d_sketch); in a 2D sketch use add_arc"
                )
            metres = [v / 1000.0 for v in (*start_mm, *end_mm, *through_mm)]
            arc = _flag(manager, "Create3PointArc").Create3PointArc(*metres)
            if arc is None:
                raise RuntimeError("SOLIDWORKS did not create the arc")
            arc = _flag(arc, "GetName", "GetLength", "GetCenterPoint2", "GetRadius")
            entity_id = adapter._register_sketch_entity("Arc", arc)
            centre = self._attempt(lambda: arc.GetCenterPoint2())
            geometry = arc_through(start_mm, through_mm, end_mm)
            length = self._attempt(lambda: arc.GetLength())
            radius = self._attempt(lambda: arc.GetRadius())
            made = _arc_mismatch(geometry, length, radius)
            if made:
                # A robot-arm run reported 3D arcs "much longer than
                # requested"; not reproduced, so check every arc against
                # its three points and take a wrong one back out.
                model = _flag(adapter.currentModel, "EditUndo2")
                self._attempt(lambda: model.EditUndo2(1))
                raise RuntimeError(
                    f"SOLIDWORKS made a different arc ({made}) from the three "
                    "points given, so it was undone. Check that through_mm lies "
                    "on the arc between the ends"
                )
            return {
                "entity_id": entity_id,
                "segment_name": str(arc.GetName()),
                "sketch": str(sketch.Name),
                "length_mm": geometry["length_mm"]
                if length is None
                else round(float(length) * 1000.0, 6),
                "radius_mm": geometry["radius_mm"]
                if radius is None
                else round(float(radius) * 1000.0, 6),
                "center_mm": geometry["center_mm"]
                if centre is None
                else [
                    round(float(v) * 1000.0, 6) for v in (centre.X, centre.Y, centre.Z)
                ],
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_3d_arc", _arc),  # type: ignore[attr-defined]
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
        wanted = [n for g in groups for n in g["segments"]] + [
            g["align_with_segment"] for g in groups if g.get("align_with_segment")
        ]
        missing = [n for n in wanted if n not in segments]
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
            if group.get("align_with_segment"):
                com.AlignmentVector = segments[group["align_with_segment"]]
                com.AlignAxis = ALIGN_AXES[group.get("align_axis") or "horizontal"]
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
        pierce_point: Any = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build structural members along sketch segments; see base."""
        guard = self._wm_require_part("add_structural_member")
        if guard is not None:
            return guard
        problem = check_groups(groups) or check_pierce_point(pierce_point)
        if problem:
            return _error(problem)

        def _build() -> dict[str, Any]:
            _root, standards = self._wm_library(standard, profile_type)
            path, configuration = resolve_profile(standards, profile_type, size)
            built = self._wm_build_member(sketch_name, path, configuration, groups)
            built["pierce_point_mm"] = None
            if pierce_point not in (None, "center"):
                built["pierce_point_mm"] = self._wm_pierce_new_member(
                    built["feature"], pierce_point
                )
                built["volume_mm3"] = self._sm_volume()  # type: ignore[attr-defined]
            return built

        return await self._wm_with_members(
            cast(
                "AdapterResult[dict[str, Any]]",
                self._handle_com_operation("add_structural_member", _build),  # type: ignore[attr-defined]
            )
        )

    async def _wm_with_members(
        self, result: AdapterResult[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """Add the cut list's member lengths to a successful result."""
        if result.is_success and result.data is not None:
            cut = await self.get_cut_list_properties()  # type: ignore[attr-defined]
            result.data["members"] = (
                member_lengths(cut.data.get("cut_lists", []))
                if cut.is_success and cut.data
                else []
            )
        return result

    # ------------------------------------------------------------------
    # Custom profiles (design.md D8)
    # ------------------------------------------------------------------

    async def create_weldment_profile(
        self,
        sketch_name: str,
        standard: str,
        profile_type: str,
        size: str,
        description: str | None = None,
        overwrite: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Save a 2D sketch as a weldment profile in the library; see base."""
        guard = self._wm_require_part("create_weldment_profile")
        if guard is not None:
            return guard
        problem = check_profile_names(standard, profile_type, size)
        if problem:
            return _error(problem)
        text = profile_description(profile_type, size, description)

        def _target() -> dict[str, Any]:
            root = self._wm_library_root()
            folder = os.path.join(root, standard, profile_type)
            target = os.path.join(folder, size + PROFILE_EXTENSION)
            configured = os.path.join(root, standard, profile_type + PROFILE_EXTENSION)
            if os.path.exists(configured):
                raise FileExistsError(
                    f"{configured} already holds profile type {profile_type!r} "
                    "with its sizes as configurations; choose another "
                    "profile_type"
                )
            if os.path.exists(target) and not overwrite:
                raise FileExistsError(
                    f"Profile {target} already exists; give overwrite true to "
                    "replace it, or another size"
                )
            model = _flag(self.currentModel, "GetActiveSketch2", "FeatureByName")
            if self._attempt(lambda: model.GetActiveSketch2()) is not None:
                raise ValueError("A sketch is still open; close it with exit_sketch")
            feature = self._attempt(lambda: model.FeatureByName(sketch_name))
            if feature is None:
                raise LookupError(f"Sketch {sketch_name!r} not found")
            kind = self._attempt(lambda: _flag(feature, "GetTypeName2").GetTypeName2())
            if kind != "ProfileFeature":
                raise ValueError(
                    f"{sketch_name!r} is not a 2D sketch (it is {kind}); draw the "
                    "profile in a 2D sketch on a plane through the origin"
                )
            return {"folder": folder, "path": target}

        checked = cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("create_weldment_profile", _target),  # type: ignore[attr-defined]
        )
        if not checked.is_success or checked.data is None:
            return checked
        described = await self.set_custom_property("DESCRIPTION", text)  # type: ignore[attr-defined]
        if not described.is_success:
            return described
        path = str(checked.data["path"])

        def _save() -> dict[str, Any]:
            from .features import _null_callout

            model = _flag(self.currentModel, "ClearSelection2", "SaveAs3")
            model.ClearSelection2(True)
            self._attempt(
                lambda: model.Extension.SelectByID2(
                    sketch_name, "SKETCH", 0, 0, 0, False, 0, _null_callout(), 0
                )
            )
            os.makedirs(checked.data["folder"], exist_ok=True)
            code = model.SaveAs3(path, 0, 2)
            model.ClearSelection2(True)
            if code not in (0, None) or not os.path.exists(path):
                raise RuntimeError(
                    f"SOLIDWORKS did not save the profile to {path} (SaveAs3 "
                    f"returned {code}); check the folder can be written"
                )
            return {
                "path": path,
                "standard": standard,
                "profile_type": profile_type,
                "size": size,
                "description": text,
            }

        saved = cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("create_weldment_profile", _save),  # type: ignore[attr-defined]
        )
        if saved.is_success and saved.data is not None:
            closed = await self.close_model(False)  # type: ignore[attr-defined]
            saved.data["profile_document_closed"] = closed.is_success
        return saved

    # ------------------------------------------------------------------
    # Reading and editing a member (design.md D7)
    # ------------------------------------------------------------------

    def _wm_member_feature(self, feature_name: str) -> Any:
        model = _flag(self.currentModel, "FeatureByName")
        feature = self._attempt(lambda: model.FeatureByName(feature_name))
        if feature is None:
            raise LookupError(
                f"No feature named {feature_name!r}; add_structural_member "
                "returns the member's name, and list_features lists them"
            )
        feature = _flag(feature, "GetTypeName2", "GetDefinition", "ModifyDefinition")
        kind = self._attempt(lambda: feature.GetTypeName2())
        if kind != MEMBER_FEATURE_TYPE:
            raise LookupError(
                f"{feature_name!r} is not a structural member (it is {kind}); "
                "give the name add_structural_member returned"
            )
        return feature

    def _wm_describe(self, data: Any) -> dict[str, Any]:
        """A member's profile and groups, from its open feature data."""
        path = str(self._attempt(lambda: data.WeldmentProfilePath) or "")
        root = self._attempt(self._wm_library_root, default="") or ""
        standard, profile_type = profile_from_path(root, path) if root else (None, None)
        groups = []
        for number, group in enumerate(self._attempt(lambda: data.Groups) or (), 1):
            names = [
                str(self._attempt(lambda s=seg: _flag(s, "GetName").GetName()))
                for seg in (self._attempt(lambda g=group: g.Segments) or ())
            ]
            applied = bool(self._attempt(lambda g=group: g.ApplyCornerTreatment))
            kind = int(self._attempt(lambda g=group: g.CornerTreatmentType) or 0)
            gap_in = self._attempt(lambda g=group: g.GapWithinGroup) or 0.0
            gap_out = self._attempt(lambda g=group: g.GapForOtherGroups) or 0.0
            angle = self._attempt(lambda g=group: g.Angle) or 0.0
            vector = self._attempt(lambda g=group: g.AlignmentVector)
            vector_name = (
                self._attempt(lambda v=vector: _flag(v, "GetName").GetName())
                if vector is not None
                else None
            )
            axis = self._attempt(lambda g=group: g.AlignAxis)
            groups.append(
                {
                    "group": number,
                    "segments": names,
                    "corner_treatment": CORNER_TREATMENT_NAMES.get(kind, "other")
                    if applied
                    else "none",
                    "gap_within_group_mm": round(float(gap_in) * 1000.0, 6),
                    "gap_other_groups_mm": round(float(gap_out) * 1000.0, 6),
                    "rotation_deg": round(math.degrees(float(angle)), 6),
                    "align_with_segment": str(vector_name) if vector_name else None,
                    "align_axis": ALIGN_AXIS_NAMES.get(int(axis or 0))
                    if vector_name
                    else None,
                }
            )
        size = self._attempt(lambda: data.ConfigurationName)
        return {
            "profile_path": path,
            "standard": standard,
            "profile_type": profile_type,
            "size": str(size) if size else None,
            "pierce_point_mm": self._wm_pierce_read(data),
            "groups": groups,
        }

    def _wm_top_sketches(self) -> dict[str, Any]:
        """Top-level 2D sketches (``ProfileFeature``) by name."""
        model = _flag(self.currentModel, "FirstFeature")
        out: dict[str, Any] = {}
        feature = self._attempt(lambda: model.FirstFeature())
        while feature is not None:
            feature = _flag(feature, "GetTypeName2", "GetNextFeature")
            if self._attempt(lambda f=feature: f.GetTypeName2()) == "ProfileFeature":
                out[str(feature.Name)] = feature
            feature = self._attempt(lambda f=feature: f.GetNextFeature())
        return out

    def _wm_remove_stray_sketches(self, before: set[str]) -> list[str]:
        """Delete top-level sketches a profile edit left behind.

        A size or profile change gives the member a new profile sketch of its
        own and leaves a copy at the top of the tree (design.md D7); the
        member does not use the copy.
        """
        model = _flag(self.currentModel, "ClearSelection2", "EditDelete")
        removed = []
        for name, feature in self._wm_top_sketches().items():
            if name in before:
                continue
            model.ClearSelection2(True)
            if _flag(feature, "Select2").Select2(False, 0):
                model.EditDelete()
                removed.append(name)
        model.ClearSelection2(True)
        return removed

    def _wm_hide_profile_sketch(self, member: Any) -> bool:
        """Hide the member's own profile sketch, which an edit leaves shown.

        A freshly built member keeps it hidden; after a size or profile edit
        SOLIDWORKS draws the new one in the graphics (design.md D7).
        """
        model = _flag(self.currentModel, "ClearSelection2", "BlankSketch")
        sub = self._attempt(
            lambda: _flag(member, "GetFirstSubFeature").GetFirstSubFeature()
        )
        hidden = False
        while sub is not None:
            sub = _flag(sub, "GetTypeName2", "GetNextSubFeature", "Select2")
            if self._attempt(lambda s=sub: s.GetTypeName2()) == "ProfileFeature":
                model.ClearSelection2(True)
                if self._attempt(lambda s=sub: s.Select2(False, 0), default=False):
                    model.BlankSketch()
                    hidden = True
            sub = self._attempt(lambda s=sub: s.GetNextSubFeature())
        model.ClearSelection2(True)
        return hidden

    # -- pierce point (weldment-full-benchmark-gaps design D5) ----------------

    def _wm_profile_sketch(self, member: Any) -> tuple[Any, Any]:
        """The member's own profile sketch: its sub-feature and its sketch."""
        sub = self._attempt(
            lambda: _flag(member, "GetFirstSubFeature").GetFirstSubFeature()
        )
        while sub is not None:
            sub = _flag(sub, "GetTypeName2", "GetNextSubFeature", "GetSpecificFeature2")
            if self._attempt(lambda s=sub: s.GetTypeName2()) == "ProfileFeature":
                sketch = _flag(
                    sub.GetSpecificFeature2(), "GetSketchPoints2", "GetSketchSegments"
                )
                return sub, sketch
            sub = self._attempt(lambda s=sub: s.GetNextSubFeature())
        raise LookupError("The member has no profile sketch to pierce")

    def _wm_profile_points(self, sketch: Any) -> list[tuple[Any, tuple[float, float]]]:
        """Each point of a profile sketch with its (u, v) in mm."""
        out = []
        for point in self._attempt(lambda: sketch.GetSketchPoints2()) or ():
            uv = self._attempt(
                lambda p=point: (float(p.X) * 1000.0, float(p.Y) * 1000.0)
            )
            if uv is not None:
                out.append((point, uv))
        return out

    def _wm_profile_box(
        self, sketch: Any, points: list[tuple[Any, tuple[float, float]]]
    ) -> tuple[float, float, float, float]:
        """The profile outline's (u0, v0, u1, v1) in mm: its points and arcs."""
        us = [uv[0] for _p, uv in points]
        vs = [uv[1] for _p, uv in points]
        for segment in self._attempt(lambda: sketch.GetSketchSegments()) or ():
            arc = _flag(segment, "GetRadius", "GetCenterPoint2")
            radius = self._attempt(lambda a=arc: a.GetRadius())
            centre = self._attempt(lambda a=arc: a.GetCenterPoint2())
            if radius is None or centre is None:
                continue
            r = float(radius) * 1000.0
            cu, cv = float(centre.X) * 1000.0, float(centre.Y) * 1000.0
            us += [cu - r, cu + r]
            vs += [cv - r, cv + r]
        if not us:
            raise LookupError("The member's profile sketch has no points")
        return (min(us), min(vs), max(us), max(vs))

    def _wm_profile_point_at(self, member: Any, uv: tuple[float, float]) -> Any:
        """The profile sketch's point at ``uv`` (mm), added if it is not there."""
        sub, sketch = self._wm_profile_sketch(member)
        for point, at in self._wm_profile_points(sketch):
            if math.dist(at, uv) <= _PIERCE_TOLERANCE_MM:
                return point
        model = _flag(
            self.currentModel, "ClearSelection2", "EditSketch", "ForceRebuild3"
        )
        model.ClearSelection2(True)
        if not _flag(sub, "Select2").Select2(False, 0):
            raise RuntimeError(
                "SOLIDWORKS would not select the member's profile sketch"
            )
        model.EditSketch()
        manager = _flag(model.SketchManager, "CreatePoint", "InsertSketch")
        # Without AddToDB the point snaps to the nearest edge (probed: a
        # point asked at (0, -36) landed at (0, -33)).
        manager.AddToDB = True
        try:
            made = manager.CreatePoint(uv[0] / 1000.0, uv[1] / 1000.0, 0.0)
        finally:
            manager.AddToDB = False
            manager.InsertSketch(True)
            model.ClearSelection2(True)
        if made is None:
            raise RuntimeError("SOLIDWORKS did not add the pierce point to the profile")
        model.ForceRebuild3(True)
        _sub, sketch = self._wm_profile_sketch(member)
        for point, at in self._wm_profile_points(sketch):
            if math.dist(at, uv) <= _PIERCE_TOLERANCE_MM:
                return point
        raise RuntimeError(
            f"The pierce point at ({uv[0]:g}, {uv[1]:g}) mm is not in the profile "
            "sketch after it was added"
        )

    def _wm_set_pierce(self, member: Any, pierce_point: Any) -> list[float]:
        """Pierce the member at ``pierce_point``; returns the point's (u, v) mm."""
        from .features import _null_callout

        _sub, sketch = self._wm_profile_sketch(member)
        points = self._wm_profile_points(sketch)
        uv = pierce_uv(pierce_point, self._wm_profile_box(sketch, points)) or (0.0, 0.0)
        target = self._wm_profile_point_at(member, uv)
        data = self._wm_open(member)
        committed = False
        try:
            data.LocateProfilePoint = target
            committed = bool(
                member.ModifyDefinition(data, self.currentModel, _null_callout())
            )
        finally:
            if not committed:
                self._attempt(lambda: data.ReleaseSelectionAccess())
        if not committed:
            raise RuntimeError("SOLIDWORKS refused the member's new pierce point")
        self._attempt(
            lambda: _flag(self.currentModel, "ForceRebuild3").ForceRebuild3(True)
        )
        return [round(uv[0], 6), round(uv[1], 6)]

    def _wm_pierce_new_member(self, name: str, pierce_point: Any) -> list[float]:
        """Pierce a member that was just built, or take the member out again.

        Left in the tree, it would be doubled by the next try.
        """
        from .part_features import delete_feature

        try:
            return self._wm_set_pierce(self._wm_member_feature(name), pierce_point)
        except Exception as exc:
            find = _flag(self.currentModel, "FeatureByName").FeatureByName
            member = self._attempt(lambda: find(name))
            if member is not None:
                self._attempt(lambda: delete_feature(self, member))
                member = self._attempt(lambda: find(name))
            raise RuntimeError(
                f"{exc}. "
                + (
                    "The new member was removed"
                    if member is None
                    else f"The new member {name!r} is still in the tree at its "
                    "default pierce point; delete it before trying again"
                )
            ) from exc

    def _wm_pierce_read(self, data: Any) -> list[float] | None:
        """The member's pierce point (u, v) mm, read from its feature data."""
        point = self._attempt(lambda: data.LocateProfilePoint)
        if point is None:
            return None
        uv = self._attempt(
            lambda: [
                round(float(point.X) * 1000.0, 6),
                round(float(point.Y) * 1000.0, 6),
            ]
        )
        return uv

    def _wm_open(self, feature: Any) -> Any:
        from .features import _null_callout

        data = _flag(
            feature.GetDefinition(), "AccessSelections", "ReleaseSelectionAccess"
        )
        data.AccessSelections(self.currentModel, _null_callout())
        return data

    async def get_structural_member(
        self, feature_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Read a structural member's profile and groups; see base."""
        guard = self._wm_require_part("get_structural_member")
        if guard is not None:
            return guard

        def _read() -> dict[str, Any]:
            data = self._wm_open(self._wm_member_feature(feature_name))
            try:
                return {"feature": feature_name, **self._wm_describe(data)}
            finally:
                self._attempt(lambda: data.ReleaseSelectionAccess())

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("get_structural_member", _read),  # type: ignore[attr-defined]
        )

    def _wm_new_profile(
        self,
        current_path: str,
        size: str | None,
        standard: str | None,
        profile_type: str | None,
    ) -> tuple[str, str] | None:
        """The profile file and size to switch to, or ``None`` to keep them."""
        if standard is not None and profile_type is not None:
            _root, standards = self._wm_library(standard, profile_type)
            return resolve_profile(standards, profile_type, size)
        if size is None:
            return None
        root = self._wm_library_root()
        std, kind = profile_from_path(root, current_path)
        if std is not None and kind is not None:
            _root, standards = self._wm_library(std, kind)
            return resolve_profile(standards, kind, size)
        sizes = self._wm_sizes_of(current_path)
        match = [s for s in sizes if s.lower() == size.strip().lower()]
        if not match:
            raise LookupError(
                f"Size {size!r} is not a size of {current_path}; sizes: "
                f"{', '.join(sizes) or 'none'}"
            )
        return current_path, match[0]

    def _wm_path_segment(self, com_groups: list[Any], name: str) -> Any:
        """A segment of the member's path sketch, by name."""
        for group in com_groups:
            for segment in self._attempt(lambda g=group: g.Segments) or ():
                sketch = self._attempt(
                    lambda s=segment: _flag(s, "GetSketch").GetSketch()
                )
                if sketch is None:
                    continue
                for other in (
                    self._attempt(
                        lambda k=sketch: _flag(
                            k, "GetSketchSegments"
                        ).GetSketchSegments()
                    )
                    or ()
                ):
                    if (
                        self._attempt(lambda o=other: _flag(o, "GetName").GetName())
                        == name
                    ):
                        return other
        raise LookupError(
            f"align_with_segment {name!r} is not a segment of the member's path sketch"
        )

    async def edit_structural_member(
        self,
        feature_name: str,
        size: str | None = None,
        standard: str | None = None,
        profile_type: str | None = None,
        groups: list[dict[str, Any]] | None = None,
        pierce_point: Any = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Change a structural member's profile, size and groups; see base."""
        guard = self._wm_require_part("edit_structural_member")
        if guard is not None:
            return guard
        changes = groups or []
        problem = check_member_edit(size, standard, profile_type, changes, pierce_point)
        if problem:
            return _error(problem)

        def _edit() -> dict[str, Any]:
            feature = self._wm_member_feature(feature_name)
            sketches_before = set(self._wm_top_sketches())
            profile = None
            if size is not None or standard is not None or changes:
                profile = _commit(feature)
            if pierce_point is not None:
                self._wm_set_pierce(feature, pierce_point)
            removed = self._wm_remove_stray_sketches(sketches_before)
            if profile is not None:
                self._wm_hide_profile_sketch(feature)
            self._attempt(
                lambda: _flag(self.currentModel, "ForceRebuild3").ForceRebuild3(True)
            )
            # SOLIDWORKS renames the feature after its profile (a size change
            # turns "square tube 2 x 2 x 0.25(1)" into "... 3 x 3 x 0.25(1)"),
            # so read it back through the same feature object.
            after = self._wm_open(feature)
            try:
                described = self._wm_describe(after)
            finally:
                self._attempt(lambda: after.ReleaseSelectionAccess())
            name = str(self._attempt(lambda: feature.Name) or feature_name)
            return {
                "feature": name,
                "renamed_from": feature_name if name != feature_name else None,
                "removed_stray_sketches": removed,
                **described,
                **self._wm_shape(),
            }

        def _commit(feature: Any) -> tuple[str, str] | None:
            """Apply the profile and group changes; the new profile, if any."""
            from .features import _null_callout

            data = self._wm_open(feature)
            committed = False
            try:
                current_path = str(data.WeldmentProfilePath or "")
                profile = self._wm_new_profile(
                    current_path, size, standard, profile_type
                )
                com_groups = list(data.Groups or ())
                for change in changes:
                    if change["group"] > len(com_groups):
                        raise LookupError(
                            f"group {change['group']} is out of range; the member "
                            f"has {len(com_groups)} group(s)"
                        )
                if profile is not None:
                    data.WeldmentProfilePath = profile[0]
                    data.ConfigurationName = profile[1]
                for change in changes:
                    group = com_groups[change["group"] - 1]
                    corner = change.get("corner_treatment")
                    if corner is not None:
                        group.ApplyCornerTreatment = CORNER_TREATMENTS[corner] != 0
                        if CORNER_TREATMENTS[corner]:
                            group.CornerTreatmentType = CORNER_TREATMENTS[corner]
                    if change.get("gap_within_group_mm") is not None:
                        group.GapWithinGroup = change["gap_within_group_mm"] / 1000.0
                    if change.get("gap_other_groups_mm") is not None:
                        group.GapForOtherGroups = change["gap_other_groups_mm"] / 1000.0
                    if change.get("rotation_deg") is not None:
                        group.Angle = math.radians(change["rotation_deg"])
                    if change.get("align_with_segment"):
                        group.AlignmentVector = self._wm_path_segment(
                            com_groups, change["align_with_segment"]
                        )
                        group.AlignAxis = ALIGN_AXES[
                            change.get("align_axis") or "horizontal"
                        ]
                    elif change.get("align_axis") is not None:
                        group.AlignAxis = ALIGN_AXES[change["align_axis"]]
                # The group objects are live: ModifyDefinition commits the
                # edits made to them above. Writing data.Groups back is not
                # needed and on some parts is refused ("can not be set",
                # benchmark Q17) or drops groups (design D6).
                committed = bool(
                    feature.ModifyDefinition(data, self.currentModel, _null_callout())
                )
            finally:
                if not committed:
                    self._attempt(lambda: data.ReleaseSelectionAccess())
            if not committed:
                raise RuntimeError(
                    f"SOLIDWORKS refused the edit of {feature_name!r}; the part "
                    "is unchanged"
                )
            return profile

        return await self._wm_with_members(
            cast(
                "AdapterResult[dict[str, Any]]",
                self._handle_com_operation("edit_structural_member", _edit),  # type: ignore[attr-defined]
            )
        )

    # ------------------------------------------------------------------
    # Trim/Extend, end cap, gusset (design.md D6)
    # ------------------------------------------------------------------

    def _wm_require_weldment(self) -> None:
        """Refuse a part that is not a weldment, then rebuild it once.

        The rebuild comes before any face or body is picked: a rebuild after
        a pick leaves the picked entity dead, and SOLIDWORKS then throws
        (RPC_E_SERVERFAULT) when it is passed to a feature call.
        """
        part = _flag(self.currentModel, "IsWeldment", "ForceRebuild3")
        if not self._attempt(lambda: part.IsWeldment(), default=False):
            raise ValueError(NOT_A_WELDMENT)
        self._attempt(lambda: part.ForceRebuild3(True))

    def _wm_face(self, point_mm: list[float]) -> Any:
        """The body face a point (mm) lies on."""
        from .features import _BodyEntityPicker

        target = tuple(float(v) / 1000.0 for v in point_mm)
        nearest = _BodyEntityPicker(self).nearest("GetFaces", target)
        if nearest is None or nearest[1] * 1000.0 > PICK_TOLERANCE_MM:
            where = ", ".join(f"{v:g}" for v in point_mm)
            raise LookupError(
                f"No member face passes through ({where}) mm; give a point on "
                "a face of the member (list_faces lists them)"
            )
        return nearest[0]

    def _wm_body(self, point_mm: list[float]) -> Any:
        return _flag(self._wm_face(point_mm), "GetBody").GetBody()

    def _wm_shape(self) -> dict[str, Any]:
        bodies = self._attempt(
            lambda: _flag(self.currentModel, "GetBodies2").GetBodies2(0, True),
            default=(),
        )
        return {
            "body_count": len(bodies or ()),
            "volume_mm3": self._sm_volume(),  # type: ignore[attr-defined]
        }

    async def trim_extend_members(
        self,
        corner_type: str,
        trim_points_mm: list[list[float]],
        boundary_points_mm: list[list[float]],
        boundary: str = "bodies",
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Trim members against members or a face; see base."""
        guard = self._wm_require_part("trim_extend_members")
        if guard is not None:
            return guard
        problem = check_trim_inputs(
            corner_type, trim_points_mm, boundary_points_mm, boundary, gap_mm
        )
        if problem:
            return _error(problem)

        def _trim() -> dict[str, Any]:
            self._wm_require_weldment()
            to_trim = [self._wm_body(p) for p in trim_points_mm]
            limits = [self._wm_body(p) for p in boundary_points_mm]
            volume_before = self._sm_volume()  # type: ignore[attr-defined]
            manager = _flag(
                self.currentModel.FeatureManager, "InsertWeldmentTrimFeature2"
            )
            _flag(self.currentModel, "ClearSelection2").ClearSelection2(True)
            feature = manager.InsertWeldmentTrimFeature2(
                TRIM_CORNER_TYPES[corner_type],
                TRIM_APPLY_GAP if gap_mm > 0 else 0,
                gap_mm / 1000.0,
                _dispatch_array(to_trim),
                _dispatch_array(limits),
            )
            if feature is None:
                raise RuntimeError(
                    "SOLIDWORKS built no Trim/Extend: the members to trim must "
                    "meet or cross the boundary (it does not extend a member "
                    "that falls short)"
                )
            return {
                "feature": str(feature.Name),
                "corner_type": corner_type,
                "volume_before_mm3": volume_before,
                **self._wm_shape(),
            }

        return await self._wm_with_members(
            cast(
                "AdapterResult[dict[str, Any]]",
                self._handle_com_operation("trim_extend_members", _trim),  # type: ignore[attr-defined]
            )
        )

    async def add_end_cap(
        self,
        face_point_mm: list[float],
        thickness_mm: float,
        direction: str = "outward",
        offset_mm: float | None = None,
        thickness_ratio: float = 0.5,
        chamfer_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Cap a member's open end; see base."""
        guard = self._wm_require_part("add_end_cap")
        if guard is not None:
            return guard
        problem = check_end_cap_inputs(
            face_point_mm,
            thickness_mm,
            direction,
            offset_mm,
            thickness_ratio,
            chamfer_mm,
        )
        if problem:
            return _error(problem)

        def _cap() -> dict[str, Any]:
            from .features import _BodyEntityPicker

            self._wm_require_weldment()
            face = self._wm_face(face_point_mm)
            volume_before = self._sm_volume()  # type: ignore[attr-defined]
            model = _flag(self.currentModel, "ClearSelection2")
            model.ClearSelection2(True)
            if not _BodyEntityPicker(self).select(face, False, 0):
                raise RuntimeError("Could not select the member's end face")
            chamfer = chamfer_mm is not None
            manager = _flag(self.currentModel.FeatureManager, "InsertEndCapFeature3")
            feature = manager.InsertEndCapFeature3(
                thickness_mm / 1000.0,
                offset_mm is not None,
                chamfer,
                (offset_mm or 0.0) / 1000.0,
                thickness_ratio,
                (chamfer_mm or 0.0) / 1000.0,
                chamfer,
                0.0,
                False,
                1 if direction == "inward" else 0,
            )
            model.ClearSelection2(True)
            if feature is None:
                raise RuntimeError(
                    "SOLIDWORKS built no end cap: give a point on the flat end "
                    "face of an open member (a tube or pipe end)"
                )
            return {
                "feature": str(feature.Name),
                "direction": direction,
                "volume_before_mm3": volume_before,
                **self._wm_shape(),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_end_cap", _cap),  # type: ignore[attr-defined]
        )

    async def add_gusset(
        self,
        face_points_mm: list[list[float]],
        leg1_mm: float,
        leg2_mm: float,
        thickness_mm: float,
        profile: str = "triangular",
        polygon_edge_mm: float | None = None,
        thickness_side: str = "both",
        location: str = "mid",
    ) -> AdapterResult[dict[str, Any]]:
        """Add a gusset between two member faces; see base."""
        guard = self._wm_require_part("add_gusset")
        if guard is not None:
            return guard
        problem = check_gusset_inputs(
            face_points_mm,
            profile,
            leg1_mm,
            leg2_mm,
            polygon_edge_mm,
            thickness_mm,
            thickness_side,
            location,
        )
        if problem:
            return _error(problem)

        def _gusset() -> dict[str, Any]:
            self._wm_require_weldment()
            faces = [self._wm_face(p) for p in face_points_mm]
            volume_before = self._sm_volume()  # type: ignore[attr-defined]
            manager = _flag(self.currentModel.FeatureManager, "InsertGussetFeature2")
            feature = manager.InsertGussetFeature2(
                thickness_mm / 1000.0,
                GUSSET_SIDES[thickness_side],
                GUSSET_LOCATIONS[location],
                profile == "polygonal",
                leg1_mm / 1000.0,
                leg2_mm / 1000.0,
                (polygon_edge_mm or 0.0) / 1000.0,
                math.radians(45.0),
                0.0,
                False,
                0.0,
                0,
                False,
                False,
                False,
                _dispatch_array(faces),
            )
            if feature is None:
                raise RuntimeError(
                    "SOLIDWORKS built no gusset: give points on two flat faces "
                    "that meet at a corner, such as the inner side faces of two "
                    "members joined at an angle"
                )
            return {
                "feature": str(feature.Name),
                "profile": profile,
                "volume_before_mm3": volume_before,
                **self._wm_shape(),
            }

        return cast(
            "AdapterResult[dict[str, Any]]",
            self._handle_com_operation("add_gusset", _gusset),  # type: ignore[attr-defined]
        )
