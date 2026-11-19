"""Mock weldments: 3D sketch lines, a canned profile library, structural members.

Mirrors ``adapters/solidworks/weldments.py`` for tests without SolidWorks. The
mock keeps each 3D sketch's named lines and builds one member per segment, as
long as its line: miter and gap trims are not modelled. The cut list groups
members by profile and length. Arcs keep their arc length; plane trims and
corner miters add features without changing lengths. Body mass uses a
nominal 1000 mm² section of steel (7.85e-6 kg/mm³).
"""

from __future__ import annotations

import copy
import math
import ntpath
from typing import Any

from .base import AdapterResult, AdapterResultStatus
from .solidworks.weldment_corners import (
    check_corner_segments,
    check_gap,
    check_plane_trim,
    corner_of,
    length_summary,
    mass_row,
    offset_point,
)
from .solidworks.weldment_cut_lists import (
    NO_CUT_LIST,
    NO_FOLDERS_YET,
    check_cut_list_changes,
    folder_summary,
    match_folder,
)
from .solidworks.weldments import (
    BRANCH_MESSAGE,
    NOT_A_WELDMENT,
    arc_through,
    branching_group,
    check_3d_arc,
    check_3d_line,
    check_end_cap_inputs,
    check_groups,
    check_gusset_inputs,
    check_member_edit,
    check_pierce_point,
    check_profile_names,
    check_trim_inputs,
    member_lengths,
    profile_description,
    resolve_profile,
    walk_profile_library,
)

# The mock's member section and steel density, for body mass.
MOCK_SECTION_MM2 = 1000.0
MOCK_DENSITY_KG_MM3 = 7.85e-6
MOCK_PROFILE_LIBRARY = r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 2025\weldment profiles"
# standard -> type -> sizes (configurations).
MOCK_PROFILES: dict[str, dict[str, list[str]]] = {
    "ansi inch": {
        "square tube": ["2 x 2 x 0.25", "3 x 3 x 0.25", "4 x 4 x 0.25"],
        "rectangular tube": ["2 x 3 x 0.25", "3 x 4 x 0.25"],
        "pipe": ["0.5 sch 40", "1.0 sch 40"],
    },
    "iso": {
        "square tube": ["20 x 20 x 2", "40 x 40 x 4"],
        "angle iron": ["30 x 30 x 3", "50 x 50 x 5"],
    },
}


def _error(message: str) -> AdapterResult[Any]:
    return AdapterResult(status=AdapterResultStatus.ERROR, error=message)


def _mock_pierce(pierce_point: Any) -> dict[str, Any]:
    """The pierce point a mock member records.

    The mock knows no profile dimensions, so a named point is kept by name
    and only ``[u, v]`` has millimetres.
    """
    point = None if pierce_point == "center" else pierce_point
    return {
        "pierce_point": point,
        "pierce_point_mm": [float(v) for v in point]
        if isinstance(point, (list, tuple))
        else None,
    }


def _merged(
    extra: dict[str, dict[str, list[str]]] | None,
) -> dict[str, dict[str, list[str]]]:
    """The canned profiles plus the ones a test saved."""
    merged = {std: dict(types) for std, types in MOCK_PROFILES.items()}
    for std, types in (extra or {}).items():
        for kind, sizes in types.items():
            merged.setdefault(std, {}).setdefault(kind, [])
            merged[std][kind] = sorted(set(merged[std][kind]) | set(sizes))
    return merged


def _mock_listdir(path: str, profiles: dict[str, dict[str, list[str]]]) -> list[str]:
    parts = path[len(MOCK_PROFILE_LIBRARY) :].strip("\\").split("\\")
    if parts == [""]:
        return list(profiles)
    return [f"{name}.sldlfp" for name in profiles.get(parts[0], {})]


def _mock_isdir(path: str) -> bool:
    return not path.lower().endswith(".sldlfp")


def _mock_sizes(path: str, profiles: dict[str, dict[str, list[str]]]) -> list[str]:
    standard, file_name = path[len(MOCK_PROFILE_LIBRARY) :].strip("\\").split("\\")
    return profiles[standard][file_name[: -len(".sldlfp")]]


def mock_profile_library(
    standard: str | None,
    profile_type: str | None,
    extra: dict[str, dict[str, list[str]]] | None = None,
) -> list[dict[str, Any]]:
    """The canned library (plus saved profiles), read through the real walker."""
    profiles = _merged(extra)
    return walk_profile_library(
        MOCK_PROFILE_LIBRARY,
        lambda path: _mock_sizes(path, profiles),
        standard,
        profile_type,
        listdir=lambda path: _mock_listdir(path, profiles),
        isdir=_mock_isdir,
        join=ntpath.join,
    )


class MockWeldmentsMixin:
    """Weldment methods of :class:`MockSolidWorksAdapter`."""

    # Provided by MockSolidWorksAdapter: _current_sketch, _sketches,
    # _operation_count, _drawing_views, _mock_doc_error and _mock_doc_key.
    _current_sketch: str | None
    _drawing_views: list[str]
    _sketches: dict[str, str]
    _operation_count: int
    _mock_doc_error: Any
    _mock_doc_key: Any

    def _wm_mock(self) -> dict[str, Any]:
        """Weldment state: 3D sketch lines and members per document."""
        return self.__dict__.setdefault("_weldment_state", {"lines": {}, "members": {}})

    def _wm_mock_saved(self) -> dict[str, dict[str, list[str]]]:
        """Profiles saved with create_weldment_profile: standard -> type -> sizes."""
        return self._wm_mock().setdefault("saved_profiles", {})

    async def create_weldment_profile(
        self,
        sketch_name: str,
        standard: str,
        profile_type: str,
        size: str,
        description: str | None = None,
        overwrite: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: file the profile in the mock library; closes the document."""
        guard = self._mock_doc_error({"Part"}, "create_weldment_profile")
        if guard is not None:
            return guard
        problem = check_profile_names(standard, profile_type, size)
        if problem:
            return _error(problem)
        if self._current_sketch:
            return _error("A sketch is still open; close it with exit_sketch")
        if self._sketches.get(sketch_name) in (None, "3D"):
            return _error(
                f"Sketch {sketch_name!r} not found as a 2D sketch; draw the "
                "profile in a 2D sketch (create_sketch)"
            )
        if profile_type in MOCK_PROFILES.get(standard, {}):
            return _error(
                f"{standard}\\{profile_type}.sldlfp already holds profile type "
                f"{profile_type!r} with its sizes as configurations; choose "
                "another profile_type"
            )
        sizes = (
            self._wm_mock_saved().setdefault(standard, {}).setdefault(profile_type, [])
        )
        if size in sizes and not overwrite:
            return _error(
                f"Profile {standard}\\{profile_type}\\{size}.sldlfp already "
                "exists; give overwrite true to replace it, or another size"
            )
        if size not in sizes:
            sizes.append(size)
        self._operation_count += 1
        closed = await self.close_model(False)  # type: ignore[attr-defined]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "path": f"{MOCK_PROFILE_LIBRARY}\\{standard}\\{profile_type}\\{size}.sldlfp",
                "standard": standard,
                "profile_type": profile_type,
                "size": size,
                "description": profile_description(profile_type, size, description),
                "profile_document_closed": closed.is_success,
                "mock": True,
            },
        )

    def _wm_mock_members(self) -> list[dict[str, Any]] | None:
        """The active part's members, or ``None`` when it is not a weldment."""
        return self._wm_mock()["members"].get(self._mock_doc_key())

    async def create_3d_sketch(self) -> AdapterResult[str]:
        """Mock: open a 3D sketch on the active part."""
        guard = self._mock_doc_error({"Part"}, "create_3d_sketch")
        if guard is not None:
            return guard
        if self._current_sketch:
            return _error("A sketch is already open; close it with exit_sketch first")
        count = sum(1 for kind in self._sketches.values() if kind == "3D") + 1
        name = f"3DSketch{count}"
        self._sketches[name] = "3D"
        self._current_sketch = name
        self._wm_mock()["lines"][(self._mock_doc_key(), name)] = {}
        self._operation_count += 1
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=name)

    async def add_3d_line(
        self, start_mm: list[float], end_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a named line in the open 3D sketch."""
        problem = check_3d_line(start_mm, end_mm)
        if problem:
            return _error(problem)
        if not self._current_sketch:
            return _error("No active sketch: call create_3d_sketch first")
        lines = self._wm_mock()["lines"].get(
            (self._mock_doc_key(), self._current_sketch)
        )
        if lines is None:
            return _error(
                "The open sketch is 2D; add_3d_line needs a 3D sketch "
                "(exit_sketch, then create_3d_sketch)"
            )
        name = f"Line{sum(1 for n in lines if n.startswith('Line')) + 1}"
        lines[name] = (tuple(start_mm), tuple(end_mm))
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "entity_id": f"Line_{len(lines)}",
                "segment_name": name,
                "sketch": self._current_sketch,
                "length_mm": round(math.dist(start_mm, end_mm), 6),
            },
        )

    def _wm_mock_arcs(self) -> dict[tuple[Any, ...], float]:
        """Arc lengths (mm) by (document, sketch, segment)."""
        return self._wm_mock().setdefault("arc_lengths", {})

    async def add_3d_arc(
        self,
        start_mm: list[float],
        through_mm: list[float],
        end_mm: list[float],
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a named arc in the open 3D sketch."""
        problem = check_3d_arc(start_mm, through_mm, end_mm)
        if problem:
            return _error(problem)
        if not self._current_sketch:
            return _error("No active sketch: call create_3d_sketch first")
        lines = self._wm_mock()["lines"].get(
            (self._mock_doc_key(), self._current_sketch)
        )
        if lines is None:
            return _error(
                "The open sketch is 2D; add_3d_arc needs a 3D sketch "
                "(exit_sketch, then create_3d_sketch); in a 2D sketch use add_arc"
            )
        name = f"Arc{sum(1 for n in lines if n.startswith('Arc')) + 1}"
        lines[name] = (tuple(start_mm), tuple(end_mm))
        geometry = arc_through(start_mm, through_mm, end_mm)
        self._wm_mock_arcs()[(self._mock_doc_key(), self._current_sketch, name)] = (
            geometry["length_mm"]
        )
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "entity_id": f"Arc_{len(lines)}",
                "segment_name": name,
                "sketch": self._current_sketch,
                **geometry,
            },
        )

    def _wm_mock_length(self, sketch_name: str, name: str) -> float:
        """A mock segment's length: the arc length, or the line's."""
        arc = self._wm_mock_arcs().get((self._mock_doc_key(), sketch_name, name))
        if arc is not None:
            return arc
        start, end = self._wm_mock()["lines"][(self._mock_doc_key(), sketch_name)][name]
        return math.dist(start, end)

    async def get_sketch_lengths(
        self, sketch_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: the lengths of a 3D sketch's lines and arcs."""
        guard = self._mock_doc_error({"Part"}, "get_sketch_lengths")
        if guard is not None:
            return guard
        lines = self._wm_mock()["lines"].get((self._mock_doc_key(), sketch_name))
        if lines is None:
            return _error(
                f"Sketch {sketch_name!r} not found (the mock knows the segments "
                "of 3D sketches only)"
            )
        rows = [
            {
                "name": name,
                "type": "arc" if name.startswith("Arc") else "line",
                "length_mm": round(self._wm_mock_length(sketch_name, name), 6),
                "construction": False,
            }
            for name in lines
        ]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"sketch": sketch_name, **length_summary(rows), "mock": True},
        )

    async def list_weldment_profiles(
        self, standard: str | None = None, profile_type: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: the canned profile library."""
        try:
            standards = mock_profile_library(
                standard, profile_type, self._wm_mock_saved()
            )
        except LookupError as exc:
            return _error(str(exc))
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"library": MOCK_PROFILE_LIBRARY, "standards": standards},
        )

    async def add_structural_member(
        self,
        sketch_name: str,
        standard: str,
        profile_type: str,
        size: str | None,
        groups: list[dict[str, Any]],
        pierce_point: Any = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: one member per segment, as long as its line."""
        guard = self._mock_doc_error({"Part"}, "add_structural_member")
        if guard is not None:
            return guard
        problem = check_groups(groups) or check_pierce_point(pierce_point)
        if problem:
            return _error(problem)
        try:
            path, configuration = resolve_profile(
                mock_profile_library(standard, profile_type, self._wm_mock_saved()),
                profile_type,
                size,
            )
        except LookupError as exc:
            return _error(str(exc))
        if sketch_name == self._current_sketch:
            return _error(
                f"Sketch {sketch_name!r} is still open; close it with exit_sketch"
            )
        lines = self._wm_mock()["lines"].get((self._mock_doc_key(), sketch_name))
        if lines is None:
            return _error(
                f"Sketch {sketch_name!r} not found (the mock knows the segments "
                "of 3D sketches only)"
            )
        wanted = [n for g in groups for n in g["segments"]] + [
            g["align_with_segment"] for g in groups if g.get("align_with_segment")
        ]
        missing = [n for n in wanted if n not in lines]
        if missing:
            return _error(
                f"{', '.join(repr(n) for n in missing)} is not a segment of "
                f"{sketch_name!r}; it has: {', '.join(lines) or 'nothing'}"
            )
        branch = branching_group(groups, lines)
        if branch is not None:
            return _error(f"Group {branch} branches: {BRANCH_MESSAGE}")

        members = self._wm_mock()["members"]
        key = self._mock_doc_key()
        self._wm_mock()["last_weldment"] = key
        weldment_added = key not in members
        existing = members.setdefault(key, [])
        description = f"{profile_type.upper()} {size or ''}".strip()
        features = self._wm_mock().setdefault("features", {}).setdefault(key, [])
        feature = f"{profile_type} {size}" if size else profile_type
        feature = f"{feature}({len(features) + 1})"
        features.append(feature)
        for group in groups:
            for name in group["segments"]:
                start, end = lines[name]
                existing.append(
                    {
                        "description": description,
                        "length_mm": self._wm_mock_length(sketch_name, name),
                        "feature": feature,
                        "segment": (sketch_name, name),
                        "ends": (start, end),
                    }
                )
        self._wm_mock_member_records()[feature] = {
            "profile_path": path,
            "standard": standard,
            "profile_type": profile_type,
            "size": configuration or None,
            **_mock_pierce(pierce_point),
            "groups": [
                {
                    "group": number,
                    "segments": list(group["segments"]),
                    "corner_treatment": group.get("corner_treatment", "miter"),
                    "gap_within_group_mm": float(
                        group.get("gap_within_group_mm") or 0.0
                    ),
                    "gap_other_groups_mm": float(
                        group.get("gap_other_groups_mm") or 0.0
                    ),
                    "rotation_deg": float(group.get("rotation_deg") or 0.0),
                    "align_with_segment": group.get("align_with_segment"),
                    "align_axis": (group.get("align_axis") or "horizontal")
                    if group.get("align_with_segment")
                    else None,
                }
                for number, group in enumerate(groups, 1)
            ],
        }
        self._operation_count += 1
        cut_lists = self._wm_mock_cut_lists()
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": feature,
                "weldment_added": weldment_added,
                "profile_path": path,
                "size": configuration or None,
                "pierce_point_mm": _mock_pierce(pierce_point)["pierce_point_mm"],
                "groups": len(groups),
                "body_count": self._wm_mock_body_count(),
                "volume_mm3": None,
                "members": member_lengths(cut_lists),
                "mock": True,
            },
        )

    def _wm_mock_member_records(self) -> dict[str, dict[str, Any]]:
        """The active part's member features: profile and groups by name."""
        records = self._wm_mock().setdefault("member_records", {})
        return records.setdefault(self._mock_doc_key(), {})

    def _wm_mock_member(self, feature_name: str) -> dict[str, Any] | str:
        """A member feature's record, or the error message."""
        record = self._wm_mock_member_records().get(feature_name)
        if record is None:
            return (
                f"No feature named {feature_name!r}; add_structural_member "
                "returns the member's name, and list_features lists them"
            )
        return record

    async def get_structural_member(
        self, feature_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: the member's profile and groups as built or last edited."""
        guard = self._mock_doc_error({"Part"}, "get_structural_member")
        if guard is not None:
            return guard
        record = self._wm_mock_member(feature_name)
        if isinstance(record, str):
            return _error(record)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"feature": feature_name, **copy.deepcopy(record), "mock": True},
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
        """Mock: change the record; renamed after its profile, as SOLIDWORKS does."""
        guard = self._mock_doc_error({"Part"}, "edit_structural_member")
        if guard is not None:
            return guard
        changes = groups or []
        problem = check_member_edit(size, standard, profile_type, changes, pierce_point)
        if problem:
            return _error(problem)
        record = self._wm_mock_member(feature_name)
        if isinstance(record, str):
            return _error(record)
        for change in changes:
            if change["group"] > len(record["groups"]):
                return _error(
                    f"group {change['group']} is out of range; the member has "
                    f"{len(record['groups'])} group(s)"
                )
        new_standard = standard or record["standard"]
        new_type = profile_type or record["profile_type"]
        new_size = (
            size if (size is not None or profile_type is not None) else record["size"]
        )
        try:
            path, configuration = resolve_profile(
                mock_profile_library(new_standard, new_type, self._wm_mock_saved()),
                new_type,
                new_size,
            )
        except LookupError as exc:
            return _error(str(exc))
        record.update(
            {
                "profile_path": path,
                "standard": new_standard,
                "profile_type": new_type,
                "size": configuration or None,
            }
        )
        if pierce_point is not None:
            record.update(_mock_pierce(pierce_point))
        for change in changes:
            group = record["groups"][change["group"] - 1]
            for field in (
                "corner_treatment",
                "gap_within_group_mm",
                "gap_other_groups_mm",
                "rotation_deg",
                "align_with_segment",
                "align_axis",
            ):
                if change.get(field) is not None:
                    group[field] = change[field]
            if change.get("align_with_segment") and not change.get("align_axis"):
                group["align_axis"] = group.get("align_axis") or "horizontal"
        number = feature_name.rsplit("(", 1)[-1]
        label = f"{new_type} {configuration}" if configuration else new_type
        name = f"{label}({number}"
        records = self._wm_mock_member_records()
        records[name] = records.pop(feature_name)
        description = f"{new_type.upper()} {configuration or ''}".strip()
        for member in self._wm_mock_members() or []:
            if member.get("feature") == feature_name:
                member.update({"feature": name, "description": description})
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": name,
                "renamed_from": feature_name if name != feature_name else None,
                "removed_stray_sketches": [],
                **copy.deepcopy(record),
                "body_count": self._wm_mock_body_count(),
                "volume_mm3": None,
                "members": member_lengths(self._wm_mock_cut_lists()),
                "mock": True,
            },
        )

    def _wm_mock_body_count(self) -> int:
        extras = self._wm_mock().get("extra_bodies", {}).get(self._mock_doc_key(), 0)
        return len(self._wm_mock_members() or []) + int(extras)

    def _wm_mock_feature(self, kind: str, extra_body: bool) -> str:
        """Name a new feature of ``kind`` and count its body, if it adds one."""
        key = self._mock_doc_key()
        counts = self._wm_mock().setdefault("counts", {}).setdefault(key, {})
        counts[kind] = counts.get(kind, 0) + 1
        if extra_body:
            extras = self._wm_mock().setdefault("extra_bodies", {})
            extras[key] = extras.get(key, 0) + 1
        self._operation_count += 1
        return f"{kind}{counts[kind]}"

    def _wm_mock_guard(self, operation: str, problem: str | None) -> Any:
        guard = self._mock_doc_error({"Part"}, operation)
        if guard is not None:
            return guard
        if problem:
            return _error(problem)
        if not self._wm_mock_members():
            return _error(NOT_A_WELDMENT)
        return None

    async def trim_extend_members(
        self,
        corner_type: str,
        trim_points_mm: list[list[float]],
        boundary_points_mm: list[list[float]],
        boundary: str = "bodies",
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a Trim/Extend feature; member lengths are not changed."""
        guard = self._wm_mock_guard(
            "trim_extend_members",
            check_trim_inputs(
                corner_type, trim_points_mm, boundary_points_mm, boundary, gap_mm
            ),
        )
        if guard is not None:
            return guard
        feature = self._wm_mock_feature("Trim/Extend", extra_body=False)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": feature,
                "corner_type": corner_type,
                "volume_before_mm3": None,
                "volume_mm3": None,
                "body_count": self._wm_mock_body_count(),
                "members": member_lengths(self._wm_mock_cut_lists()),
                "mock": True,
            },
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
        """Mock: an End cap feature and its body."""
        guard = self._wm_mock_guard(
            "add_end_cap",
            check_end_cap_inputs(
                face_point_mm,
                thickness_mm,
                direction,
                offset_mm,
                thickness_ratio,
                chamfer_mm,
            ),
        )
        if guard is not None:
            return guard
        feature = self._wm_mock_feature("End cap", extra_body=True)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": feature,
                "direction": direction,
                "volume_before_mm3": None,
                "volume_mm3": None,
                "body_count": self._wm_mock_body_count(),
                "mock": True,
            },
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
        """Mock: a Gusset feature and its body."""
        guard = self._wm_mock_guard(
            "add_gusset",
            check_gusset_inputs(
                face_points_mm,
                profile,
                leg1_mm,
                leg2_mm,
                polygon_edge_mm,
                thickness_mm,
                thickness_side,
                location,
            ),
        )
        if guard is not None:
            return guard
        feature = self._wm_mock_feature("Gusset", extra_body=True)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": feature,
                "profile": profile,
                "volume_before_mm3": None,
                "volume_mm3": None,
                "body_count": self._wm_mock_body_count(),
                "mock": True,
            },
        )

    async def trim_members_to_plane(
        self,
        member_points_mm: list[list[float]],
        face_point_mm: list[float] | None = None,
        point_mm: list[float] | None = None,
        normal: list[float] | None = None,
        extend: bool = False,
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a Cut With Surface feature (after a Move Face per member when
        extending); member lengths are not changed."""
        guard = self._wm_mock_guard(
            "trim_members_to_plane",
            check_plane_trim(member_points_mm, face_point_mm, point_mm, normal)
            or check_gap(gap_mm),
        )
        if guard is not None:
            return guard
        extended = (
            [self._wm_mock_feature("Move Face", False) for _ in member_points_mm]
            if extend
            else []
        )
        feature = self._wm_mock_feature("SurfaceCut", extra_body=False)
        plane = self._wm_mock_feature("Plane", extra_body=False)
        at = list(face_point_mm or point_mm or [])
        if normal and gap_mm:
            at = offset_point(at, list(normal), gap_mm)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": feature,
                "plane": plane,
                "plane_point_mm": at,
                "kept_side_normal": list(normal) if normal else None,
                "gap_mm": gap_mm or 0.0,
                "extended": extended,
                "members_cut": len(member_points_mm),
                "volume_before_mm3": None,
                "volume_mm3": None,
                "body_count": self._wm_mock_body_count(),
                "members": member_lengths(self._wm_mock_cut_lists()),
                "mock": True,
            },
        )

    async def miter_corner(
        self, sketch_name: str, segments: list[str], gap_mm: float = 0.0
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: check the segments meet, then name the features it would add."""
        guard = self._wm_mock_guard(
            "miter_corner",
            check_corner_segments(sketch_name, segments) or check_gap(gap_mm),
        )
        if guard is not None:
            return guard
        lines = self._wm_mock()["lines"].get((self._mock_doc_key(), sketch_name))
        if lines is None:
            return _error(f"Sketch {sketch_name!r} not found")
        missing = [n for n in segments if n not in lines]
        if missing:
            return _error(
                f"{', '.join(repr(n) for n in missing)} is not a segment of "
                f"{sketch_name!r}; it has: {', '.join(lines)}"
            )
        arcs = [n for n in segments if n.startswith("Arc")]
        if arcs:
            return _error(
                f"{arcs[0]!r} is not a straight segment; miter_corner joins lines"
            )
        try:
            corner, _far = corner_of({n: lines[n] for n in segments})
        except ValueError as exc:
            return _error(str(exc))
        features = [self._wm_mock_feature("Move Face", False) for _ in segments]
        pairs = len(segments) * (len(segments) - 1) // 2
        features += [
            self._wm_mock_feature("SurfaceCut", False) for _ in range(2 * pairs)
        ]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "corner_mm": corner,
                "corner_members": [
                    {"segment": n, "volume_before_mm3": None, "volume_mm3": None}
                    for n in segments
                ],
                "gap_mm": gap_mm or 0.0,
                "squared_off": [],
                "features": features,
                "volume_before_mm3": None,
                "volume_mm3": None,
                "body_count": self._wm_mock_body_count(),
                "members": member_lengths(self._wm_mock_cut_lists()),
                "mock": True,
            },
        )

    async def get_body_mass_properties(
        self, body_points_mm: list[list[float]] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: each member as a body of nominal section, nearest the point."""
        guard = self._mock_doc_error({"Part"}, "get_body_mass_properties")
        if guard is not None:
            return guard
        members = self._wm_mock_members() or []
        if not members:
            return _error("The part has no solid bodies to measure")

        def _distance(point: list[float], ends: Any) -> float:
            a, b = ends
            ab = [b[i] - a[i] for i in range(3)]
            length2 = sum(v * v for v in ab) or 1.0
            t = max(
                0.0,
                min(1.0, sum((point[i] - a[i]) * ab[i] for i in range(3)) / length2),
            )
            return math.dist(point, [a[i] + t * ab[i] for i in range(3)])

        if body_points_mm:
            if any(len(p) != 3 for p in body_points_mm):
                return _error("Each point in body_points_mm needs x, y and z (mm)")
            chosen = [
                min(
                    range(len(members)),
                    key=lambda i, p=p: _distance(p, members[i]["ends"]),
                )
                for p in body_points_mm
            ]
        else:
            chosen = list(range(len(members)))

        def _row(indices: list[int], name: str) -> dict[str, Any]:
            volume = sum(members[i]["length_mm"] * MOCK_SECTION_MM2 for i in indices)
            centre = [
                sum(
                    (members[i]["ends"][0][k] + members[i]["ends"][1][k])
                    / 2
                    * members[i]["length_mm"]
                    for i in indices
                )
                / max(sum(members[i]["length_mm"] for i in indices), 1e-9)
                for k in range(3)
            ]
            return mass_row(
                name,
                volume * MOCK_DENSITY_KG_MM3,
                volume / 1e9,
                [c / 1000.0 for c in centre],
            )

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "bodies": [
                    _row([i], f"{members[i]['feature']}[{i + 1}]") for i in chosen
                ],
                "total": _row(chosen, "total"),
                "mock": True,
            },
        )

    def _wm_mock_cut_list_state(self, key: str) -> dict[str, Any]:
        """Cut list settings and folder overrides of one document."""
        return (
            self._wm_mock()
            .setdefault("cut_list", {})
            .setdefault(
                key,
                {
                    "automatic": True,
                    "automatic_update": True,
                    "sorted": True,
                    "names": {},
                    "excluded": set(),
                    "properties": {},
                },
            )
        )

    def _wm_mock_cut_lists(self, key: str | None = None) -> list[dict[str, Any]]:
        """Cut list folders: members grouped by profile and length.

        Folder renames and properties set with manage_cut_list are applied;
        each folder keeps its original name as ``mock_id``.
        """
        key = key or self._mock_doc_key()
        state = self._wm_mock_cut_list_state(key)
        if not state["sorted"]:
            # As on SOLIDWORKS: a part saved with automatic cut list off and
            # never sorted has no folders until automatic is turned on.
            # Turning it off again keeps the folders already made.
            return []
        folders: dict[tuple[str, float], int] = {}
        for member in self._wm_mock()["members"].get(key) or []:
            folder_key = (member["description"], round(member["length_mm"], 2))
            folders[folder_key] = folders.get(folder_key, 0) + 1
        out = []
        for index, ((description, length), count) in enumerate(folders.items(), 1):
            original = f"{description}<{index}>"
            properties = {
                "LENGTH": {"value": '"LENGTH@@@..."', "resolved": f"{length:g}"},
                "QUANTITY": {"value": '"QUANTITY@@@..."', "resolved": str(count)},
                "DESCRIPTION": {"value": description, "resolved": description},
            }
            for name, value in state["properties"].get(original, {}).items():
                properties[name] = {"value": value, "resolved": value}
            out.append(
                {
                    "name": state["names"].get(original, original),
                    "body_count": count,
                    "properties": properties,
                    "mock_id": original,
                }
            )
        return out

    async def manage_cut_list(
        self,
        folder: str | None = None,
        rename_to: str | None = None,
        properties: dict[str, str] | None = None,
        exclude: bool | None = None,
        automatic: bool | None = None,
        automatic_update: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock cut list management: renames, properties and exclusions stick."""
        guard = self._mock_doc_error({"Part"}, "manage_cut_list")
        if guard is not None:
            return guard
        problem = check_cut_list_changes(folder, rename_to, properties, exclude)
        if problem:
            return _error(problem)
        if not self._wm_mock_members():
            return _error(NO_CUT_LIST)
        key = self._mock_doc_key()
        self._wm_mock()["last_weldment"] = key
        state = self._wm_mock_cut_list_state(key)
        changes: list[str] = []
        if automatic is not None:
            state["automatic"] = bool(automatic)
            state["sorted"] = state["sorted"] or bool(automatic)
            changes.append(f"automatic cut list {'on' if automatic else 'off'}")
        if automatic_update is not None:
            state["automatic_update"] = bool(automatic_update)
            changes.append(f"automatic update {'on' if automatic_update else 'off'}")
        edited = None
        if folder:
            cut_lists = self._wm_mock_cut_lists()
            names = [c["name"] for c in cut_lists]
            index = match_folder(names, folder)
            if isinstance(index, str):
                return _error(index)
            original = cut_lists[index]["mock_id"]
            edited = original
            if rename_to is not None and rename_to != names[index]:
                if rename_to.lower() in (n.lower() for n in names):
                    return _error(
                        f"A cut list folder named {rename_to!r} already exists"
                    )
                state["names"][original] = rename_to
                changes.append(f"renamed {names[index]!r} to {rename_to!r}")
            for name, value in (properties or {}).items():
                state["properties"].setdefault(original, {})[name] = str(value)
                changes.append(f"set {name} = {value!r}")
            if exclude is not None:
                if exclude:
                    state["excluded"].add(original)
                else:
                    state["excluded"].discard(original)
                current = state["names"].get(original, original)
                changes.append(f"{'excluded' if exclude else 'included'} {current!r}")
        self._operation_count += 1
        summaries = [
            folder_summary(c, c["mock_id"] in state["excluded"], c["mock_id"] == edited)
            for c in self._wm_mock_cut_lists()
        ]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "automatic": state["automatic"],
                "automatic_update": state["automatic_update"],
                "updated": True,
                "changes": changes,
                "note": None if summaries else NO_FOLDERS_YET,
                "folder": next((s for s in summaries if "properties" in s), None),
                "folders": [
                    {k: v for k, v in s.items() if k != "properties"} for s in summaries
                ],
                "mock": True,
            },
        )

    async def insert_weldment_cut_list(
        self,
        view_name: str,
        template_path: str | None = None,
        x_mm: float | None = None,
        y_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock cut list table: one row per folder of the last weldment.

        Excluded folders are left out; the columns are the default
        template's four.
        """
        guard = self._mock_doc_error({"Drawing"}, "insert_weldment_cut_list")
        if guard is not None:
            return guard
        if template_path and not template_path.lower().endswith(".sldwldtbt"):
            return _error("template_path must be a .sldwldtbt table template")
        views = list(self._drawing_views)
        if view_name not in views:
            return _error(
                f"No view named {view_name!r}. Views: {', '.join(views) or 'none'}"
            )
        key = self._wm_mock().get("last_weldment")
        if key is None:
            return _error(
                f"InsertWeldmentTable returned nothing for view {view_name!r}; "
                "the view must show a weldment part"
            )
        excluded = self._wm_mock_cut_list_state(key)["excluded"]
        rows = []
        for folder in self._wm_mock_cut_lists(key):
            if folder["mock_id"] in excluded:
                continue
            summary = folder_summary(folder, False)
            rows.append(
                [
                    str(len(rows) + 1),
                    str(summary["quantity"]),
                    str(summary["description"]),
                    f"{summary['length_mm']:g}",
                ]
            )
        self._operation_count += 1
        x, y = (x_mm or 0.0), (y_mm or 0.0)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "view": view_name,
                "template": template_path or "cut list.sldwldtbt",
                "row_count": len(rows),
                "columns": ["ITEM NO.", "QTY.", "DESCRIPTION", "LENGTH"],
                "rows": rows,
                "table_box_mm": [x, y, x + 199.3, y + 7.1 * (len(rows) + 1)],
                "moved_onto_sheet": False,
                "mock": True,
            },
        )
