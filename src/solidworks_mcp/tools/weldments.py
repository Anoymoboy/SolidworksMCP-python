"""Weldment tools: 3D sketch lines, the profile library (list, add custom
profiles), structural members (build, read, edit), Trim/Extend, end caps,
gussets, cut list folders and the drawing cut list table.

Inputs are in millimetres and degrees. Every tool calls a real adapter method
(``adapters/solidworks/weldments.py``) and returns the adapter's own result.
Read member lengths back with ``get_cut_list_properties`` (engineering data).
"""

from __future__ import annotations

from typing import Any, Literal

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import AdapterResult, SolidWorksAdapter
from .input_compat import CompatInput
from .tool_boundary import (
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

_POINT = "[x, y, z] in millimetres, in the part's coordinates."


class Create3DSketchInput(CompatInput):
    """Input schema for opening a 3D sketch (nothing to give)."""


class Add3DLineInput(CompatInput):
    """Input schema for a line in a 3D sketch."""

    start_mm: list[float] = Field(
        min_length=3, max_length=3, description=f"Start point, {_POINT}"
    )
    end_mm: list[float] = Field(
        min_length=3, max_length=3, description=f"End point, {_POINT}"
    )


class ListWeldmentProfilesInput(CompatInput):
    """Input schema for listing the weldment profile library."""

    standard: str | None = Field(
        default=None,
        description="Keep only this standard, e.g. 'ansi inch' or 'iso'. Sizes "
        "are listed only when a standard is given.",
    )
    profile_type: str | None = Field(
        default=None,
        description="Keep only this profile type, e.g. 'square tube'.",
    )


class StructuralMemberGroup(CompatInput):
    """One group of path segments that share settings."""

    segments: list[str] = Field(
        min_length=1,
        description="Segment names in the sketch, e.g. ['Line1', 'Line2'] "
        "(`add_3d_line` returns them). A group is a chain of connected "
        "segments without branches, or a set of parallel segments.",
    )
    corner_treatment: Literal["miter", "none"] = Field(
        default="miter",
        description="How members meet at the group's corners: 'miter' (end "
        "miter) or 'none' (members stop at the sketch end points and overlap). "
        "Butt joints are not offered here.",
    )
    gap_within_group_mm: float | None = Field(
        default=None,
        ge=0,
        description="Gap in mm between members at this group's corners.",
    )
    gap_other_groups_mm: float | None = Field(
        default=None,
        ge=0,
        description="Gap in mm where this group's members are trimmed "
        "against earlier groups.",
    )
    rotation_deg: float = Field(
        default=0.0, description="Rotate the profile about the path, degrees."
    )


class AddStructuralMemberInput(CompatInput):
    """Input schema for building structural members."""

    sketch_name: str = Field(
        description="The closed 2D or 3D sketch holding the path, e.g. '3DSketch1'."
    )
    standard: str = Field(
        description="Profile standard, e.g. 'ansi inch' or 'iso' "
        "(`list_weldment_profiles` lists them)."
    )
    profile_type: str = Field(description="Profile type, e.g. 'square tube'.")
    size: str | None = Field(
        default=None,
        description="Size, e.g. '2 x 2 x 0.25'; leave out only for a profile "
        "with one size.",
    )
    groups: list[StructuralMemberGroup] = Field(
        min_length=1,
        description="Groups of segments, built in order: a later group is "
        "trimmed against the earlier ones. Segments meeting at a T or a cross "
        "go in different groups.",
    )


_FACE_POINT = (
    "[x, y, z] in millimetres on a face of the member; a point more than "
    "0.5 mm from every face is an error. `list_faces` reports face points."
)


class TrimExtendMembersInput(CompatInput):
    """Input schema for Trim/Extend."""

    corner_type: Literal["end_butt1", "end_butt2", "end_miter", "end_trim"] = Field(
        description="How the members meet. end_butt1: the member to trim stops "
        "at the boundary member's face and the boundary member runs through the "
        "corner. end_butt2: the reverse. end_miter: both meet at a miter. "
        "end_trim: cut the members to trim where they cross the boundary."
    )
    trim_points_mm: list[list[float]] = Field(
        min_length=1,
        description=f"One point per member to trim, {_FACE_POINT} The corner "
        "types take exactly one.",
    )
    boundary_points_mm: list[list[float]] = Field(
        min_length=1,
        description="One point per boundary member (or one on the boundary "
        "face), same form. The corner types take exactly one member.",
    )
    boundary: Literal["bodies", "face"] = Field(
        default="bodies",
        description="Trim against whole members ('bodies') or one flat face "
        "('face', end_trim only).",
    )
    gap_mm: float = Field(
        default=0.0,
        ge=0,
        description="Weld gap in mm at a butt or miter corner; end_trim takes none.",
    )


class AddEndCapInput(CompatInput):
    """Input schema for an end cap."""

    face_point_mm: list[float] = Field(
        min_length=3,
        max_length=3,
        description=f"A point on the open end face of a tube or pipe member, {_POINT}",
    )
    thickness_mm: float = Field(gt=0, description="Cap thickness in mm.")
    direction: Literal["outward", "inward"] = Field(
        default="outward",
        description="'outward' puts the cap beyond the member's end, "
        "'inward' inside it.",
    )
    offset_mm: float | None = Field(
        default=None,
        ge=0,
        description="Inset in mm from the member's outer edges; leave out to "
        "inset by thickness_ratio times the wall.",
    )
    thickness_ratio: float = Field(
        default=0.5,
        gt=0,
        lt=1,
        description="Inset as a fraction of the wall thickness, used when "
        "offset_mm is left out.",
    )
    chamfer_mm: float | None = Field(
        default=None, gt=0, description="Chamfer in mm on the cap's corners."
    )


class AddGussetInput(CompatInput):
    """Input schema for a gusset."""

    face_points_mm: list[list[float]] = Field(
        min_length=2,
        max_length=2,
        description="Two points, one on each flat face the gusset joins, such "
        f"as the inner side faces at a corner; each {_FACE_POINT}",
    )
    leg1_mm: float = Field(gt=0, description="Leg along the first face, mm.")
    leg2_mm: float = Field(gt=0, description="Leg along the second face, mm.")
    thickness_mm: float = Field(gt=0, description="Gusset thickness in mm.")
    profile: Literal["triangular", "polygonal"] = Field(
        default="triangular",
        description="'triangular', or 'polygonal' (the corner opposite the "
        "faces cut off, leaving polygon_edge_mm along each face).",
    )
    polygon_edge_mm: float | None = Field(
        default=None,
        gt=0,
        description="Polygonal profile only: the straight length kept along "
        "each face before the cut, shorter than both legs.",
    )
    thickness_side: Literal["both", "side1", "side2"] = Field(
        default="both",
        description="Where the thickness goes from the location plane: centred "
        "('both') or to one side.",
    )
    location: Literal["mid", "start", "end"] = Field(
        default="mid",
        description="Where along the faces' shared edge the gusset sits.",
    )


class GetStructuralMemberInput(CompatInput):
    """Input schema for reading a structural member."""

    feature_name: str = Field(
        description="The member feature, e.g. 'square tube 2 x 2 x 0.25(1)' "
        "(add_structural_member returns it)."
    )


class MemberGroupChange(CompatInput):
    """A change to one group of a structural member."""

    group: int = Field(ge=1, description="Group number from 1, in build order.")
    corner_treatment: Literal["miter", "none"] | None = Field(
        default=None, description="New corner treatment for the group's corners."
    )
    gap_within_group_mm: float | None = Field(
        default=None, ge=0, description="New gap at the group's corners, mm."
    )
    gap_other_groups_mm: float | None = Field(
        default=None,
        ge=0,
        description="New gap where the group is trimmed against earlier groups, mm.",
    )
    rotation_deg: float | None = Field(
        default=None, description="New profile rotation about the path, degrees."
    )


class EditStructuralMemberInput(CompatInput):
    """Input schema for editing a structural member."""

    feature_name: str = Field(description="The member feature to edit.")
    size: str | None = Field(
        default=None,
        description="New size, e.g. '3 x 3 x 0.25'. Alone it keeps the "
        "profile type; with standard and profile_type it is that profile's size.",
    )
    standard: str | None = Field(
        default=None, description="New profile standard; give profile_type too."
    )
    profile_type: str | None = Field(
        default=None, description="New profile type; give standard too."
    )
    groups: list[MemberGroupChange] = Field(
        default_factory=list,
        description="Changes per group; fields left out stay as they are.",
    )


# A library folder or file name: no path characters, no edge spaces.
_NAME_PATTERN = r'^[^\\/:*?"<>|\s](?:[^\\/:*?"<>|]*[^\\/:*?"<>|\s])?$'


class CreateWeldmentProfileInput(CompatInput):
    """Input schema for saving a custom weldment profile."""

    sketch_name: str = Field(
        description="The closed 2D profile sketch on the active part, e.g. "
        "'Sketch1'. Draw it on a plane through the origin: the origin becomes "
        "the point the member's path runs through."
    )
    standard: str = Field(
        pattern=_NAME_PATTERN,
        description="Library standard folder to file it under, e.g. 'my "
        "profiles' (created if new).",
    )
    profile_type: str = Field(
        pattern=_NAME_PATTERN,
        description="Profile type folder, e.g. 'flat tube' (created if new).",
    )
    size: str = Field(
        pattern=_NAME_PATTERN,
        description="The size, used as the file name and in "
        "add_structural_member, e.g. '40 x 20 x 3'.",
    )
    description: str | None = Field(
        default=None,
        description="Cut list DESCRIPTION; default '<PROFILE TYPE> <SIZE>' in "
        "capitals.",
    )
    overwrite: bool = Field(
        default=False, description="Replace a size that is already saved."
    )


class ManageCutListInput(CompatInput):
    """Input schema for updating the cut list and changing its folders."""

    folder: str | None = Field(
        default=None,
        description="The cut list folder to change, by its name (any case), "
        "e.g. 'TUBE, SQUARE 50.80 X 50.80 X 6.35<1>'. Call with no input "
        "first to list the folders.",
    )
    rename_to: str | None = Field(
        default=None, description="A new name for the folder."
    )
    properties: dict[str, str] | None = Field(
        default=None,
        description="Text properties to set on the folder, name to value, "
        "e.g. {'FINISH': 'PAINT BLACK'}. An existing value is replaced.",
    )
    exclude: bool | None = Field(
        default=None,
        description="true leaves the folder out of the drawing's cut list "
        "table; false puts it back.",
    )
    automatic: bool | None = Field(
        default=None,
        description="Automatic cut list (new bodies sorted into folders) on or off.",
    )
    automatic_update: bool | None = Field(
        default=None, description="Automatic cut list update on or off."
    )


class InsertWeldmentCutListInput(CompatInput):
    """Input schema for the weldment cut list table on a drawing."""

    view_name: str = Field(
        description="A view of the weldment part on the active drawing, e.g. "
        "'Drawing View1'."
    )
    template_path: str | None = Field(
        default=None,
        description="A .sldwldtbt table template; default the install's "
        "'cut list.sldwldtbt' (ITEM NO., QTY., DESCRIPTION, LENGTH). With "
        "no template found, every cut list property is a column.",
    )
    x_mm: float | None = Field(
        default=None,
        description="Table position on the sheet; give both or neither. "
        "Neither: the sheet format's table anchor.",
    )
    y_mm: float | None = Field(
        default=None, description="Table position on the sheet; see x_mm."
    )


def _success(result: AdapterResult[Any], message: str) -> dict[str, Any]:
    """Shape a successful adapter result as the standard tool response."""
    return {
        "status": "success",
        "message": message,
        "data": result.data,
        "execution_time": result.execution_time,
    }


async def register_weldment_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register weldment tools with FastMCP.

    Args:
        mcp (FastMCP): The MCP server.
        adapter (SolidWorksAdapter): Adapter used by every tool.
        config (dict[str, Any]): Server configuration (unused).

    Returns:
        int: Number of tools registered.
    """
    mcp = with_tool_boundary(mcp)

    def _supports(method: str) -> None:
        require_capability(
            adapter,
            method,
            f"The active adapter does not support {method}; nothing was done.",
        )

    @mcp.tool()
    async def create_3d_sketch(
        input_data: Create3DSketchInput | None = None,
    ) -> dict[str, Any]:
        """Open a 3D sketch on the active part, to draw a weldment frame's path in space.

        Draw it with `add_3d_line`, close it with `exit_sketch`, then build
        members on it with `add_structural_member`. For a flat frame a 2D
        sketch (`create_sketch`, `add_line`) works too. Needs: an active part
        with no sketch open. Changes: adds a 3D sketch and leaves it open.
        Returns: `data`, the sketch name (e.g. '3DSketch1').

        Args:
            input_data: nothing to give; the sketch opens on the active part.
        """
        normalize_input(input_data, Create3DSketchInput)
        _supports("create_3d_sketch")
        result = await adapter.create_3d_sketch()
        require_success(result, context="Failed to open a 3D sketch")
        return _success(result, f"Opened {result.data}")

    @mcp.tool()
    async def add_3d_line(input_data: Add3DLineInput) -> dict[str, Any]:
        """Add a straight line between two points in space to the open 3D sketch.

        Lines that share an end point join there. Needs: a 3D sketch open
        (`create_3d_sketch`). Changes: adds one line. Returns: `data` with
        `segment_name` (e.g. 'Line1', what `add_structural_member` takes),
        `entity_id`, `sketch` and `length_mm`.

        Args:
            input_data: `start_mm` and `end_mm` are required.
        """
        input_data = normalize_input(input_data, Add3DLineInput)
        _supports("add_3d_line")
        result = await adapter.add_3d_line(input_data.start_mm, input_data.end_mm)
        require_success(result, context="Failed to add the 3D line")
        return _success(result, f"Added {(result.data or {}).get('segment_name')}")

    @mcp.tool()
    async def list_weldment_profiles(
        input_data: ListWeldmentProfilesInput | None = None,
    ) -> dict[str, Any]:
        """List the weldment profiles installed on this machine: standards, profile types and sizes.

        Use it to pick `standard`, `profile_type` and `size` for
        `add_structural_member`. Without a standard it lists standards and
        types only; give one to see sizes. Needs: SolidWorks running (no
        document). Read-only. Returns: `data` with `library` (the folder) and
        `standards`, each with `name` and `types` (`name`, `path`, `layout`,
        `sizes`).

        Args:
            input_data: optional `standard` and `profile_type` filters.
        """
        input_data = normalize_input(input_data, ListWeldmentProfilesInput)
        _supports("list_weldment_profiles")
        result = await adapter.list_weldment_profiles(
            input_data.standard, input_data.profile_type
        )
        require_success(result, context="Failed to list the weldment profiles")
        standards = (result.data or {}).get("standards") or []
        types = sum(len(s.get("types") or []) for s in standards)
        return _success(
            result, f"{len(standards)} standard(s), {types} profile type(s)"
        )

    @mcp.tool()
    async def add_structural_member(
        input_data: AddStructuralMemberInput,
    ) -> dict[str, Any]:
        """Build weldment structural members (tube, pipe, angle, beam) along sketch segments.

        The first call turns the part into a weldment. Each group's members
        are mitred at its corners unless `corner_treatment` is 'none'; a later
        group is trimmed against earlier ones. Check the member lengths in
        `members` (or `get_cut_list_properties`). Needs: an active part and
        the path sketch closed with `exit_sketch`. Changes: adds the Weldment
        feature (first time) and one Structural Member feature with one body
        per segment. Returns: `data` with `feature`, `weldment_added`,
        `profile_path`, `size`, `body_count`, `volume_mm3` and `members`
        (`folder`, `quantity`, `length_mm`, `description` per cut list folder).

        Args:
            input_data: `sketch_name`, `standard`, `profile_type`, `size` and
                `groups` are required.
        """
        input_data = normalize_input(input_data, AddStructuralMemberInput)
        _supports("add_structural_member")
        result = await adapter.add_structural_member(
            input_data.sketch_name,
            input_data.standard,
            input_data.profile_type,
            input_data.size,
            [g.model_dump() for g in input_data.groups],
        )
        require_success(result, context="Failed to add the structural member")
        data = result.data or {}
        return _success(
            result,
            f"Added {data.get('feature')} ({data.get('body_count')} bodies)",
        )

    @mcp.tool()
    async def trim_extend_members(input_data: TrimExtendMembersInput) -> dict[str, Any]:
        """Trim weldment members against each other: butt or miter corners with a weld gap, or cut a member where it crosses another.

        Build the members with corner_treatment 'none' where you want butt
        joints, then join each corner here. end_trim keeps both pieces of a
        member it cuts through (the offcut is a separate body); it does not
        extend a member that falls short. Needs: an active weldment part
        (`add_structural_member` first). Changes: adds one Trim/Extend feature.
        Returns: `data` with `feature`, `corner_type`, `volume_before_mm3`,
        `volume_mm3`, `body_count` and `members` (cut list lengths).

        Args:
            input_data: `corner_type`, `trim_points_mm` and
                `boundary_points_mm` are required.
        """
        input_data = normalize_input(input_data, TrimExtendMembersInput)
        _supports("trim_extend_members")
        result = await adapter.trim_extend_members(
            input_data.corner_type,
            input_data.trim_points_mm,
            input_data.boundary_points_mm,
            input_data.boundary,
            input_data.gap_mm,
        )
        require_success(result, context="Failed to trim the members")
        return _success(
            result,
            f"Added {(result.data or {}).get('feature')} ({input_data.corner_type})",
        )

    @mcp.tool()
    async def add_end_cap(input_data: AddEndCapInput) -> dict[str, Any]:
        """Close the open end of a weldment tube or pipe member with a plate (end cap).

        The cap is `thickness_mm` thick, inset from the member's outer edges by
        `offset_mm` (or by `thickness_ratio` times the wall), outward beyond the
        end or inward into it, with optional corner chamfers. Needs: an active
        weldment part. Changes: adds one End cap feature and its body.
        Returns: `data` with `feature`, `direction`, `volume_before_mm3`,
        `volume_mm3` and `body_count`.

        Args:
            input_data: `face_point_mm` and `thickness_mm` are required.
        """
        input_data = normalize_input(input_data, AddEndCapInput)
        _supports("add_end_cap")
        result = await adapter.add_end_cap(
            input_data.face_point_mm,
            input_data.thickness_mm,
            input_data.direction,
            input_data.offset_mm,
            input_data.thickness_ratio,
            input_data.chamfer_mm,
        )
        require_success(result, context="Failed to add the end cap")
        return _success(result, f"Added {(result.data or {}).get('feature')}")

    @mcp.tool()
    async def add_gusset(input_data: AddGussetInput) -> dict[str, Any]:
        """Stiffen the corner where two weldment members meet with a triangular or polygonal gusset plate.

        Name the two flat faces it joins by a point on each, e.g. the inner
        side faces of an L corner. `leg1_mm` runs along the first face and
        `leg2_mm` along the second. Needs: an active weldment part. Changes:
        adds one Gusset feature and its body. Returns: `data` with `feature`,
        `profile`, `volume_before_mm3`, `volume_mm3` and `body_count`.

        Args:
            input_data: `face_points_mm`, `leg1_mm`, `leg2_mm` and
                `thickness_mm` are required.
        """
        input_data = normalize_input(input_data, AddGussetInput)
        _supports("add_gusset")
        result = await adapter.add_gusset(
            input_data.face_points_mm,
            input_data.leg1_mm,
            input_data.leg2_mm,
            input_data.thickness_mm,
            input_data.profile,
            input_data.polygon_edge_mm,
            input_data.thickness_side,
            input_data.location,
        )
        require_success(result, context="Failed to add the gusset")
        return _success(result, f"Added {(result.data or {}).get('feature')}")

    @mcp.tool()
    async def get_structural_member(
        input_data: GetStructuralMemberInput,
    ) -> dict[str, Any]:
        """Read a weldment structural member's profile, size and groups, to check it or before editing it.

        Needs: an active weldment part. Read-only. Returns: `data` with
        `feature`, `profile_path`, `standard`, `profile_type`, `size` and
        `groups`, each with `group`, `segments`, `corner_treatment`,
        `gap_within_group_mm`, `gap_other_groups_mm` and `rotation_deg`.

        Args:
            input_data: `feature_name` is required.
        """
        input_data = normalize_input(input_data, GetStructuralMemberInput)
        _supports("get_structural_member")
        result = await adapter.get_structural_member(input_data.feature_name)
        require_success(result, context="Failed to read the structural member")
        data = result.data or {}
        return _success(
            result,
            f"{input_data.feature_name}: {data.get('profile_type')} "
            f"{data.get('size')}, {len(data.get('groups') or [])} group(s)",
        )

    @mcp.tool()
    async def edit_structural_member(
        input_data: EditStructuralMemberInput,
    ) -> dict[str, Any]:
        """Change an existing weldment structural member: a new size or profile, or a group's corner treatment, gaps or rotation.

        The members rebuild in place; trims, end caps and gussets on them
        follow. SOLIDWORKS renames the feature after its new profile, so use
        the returned `feature` from then on. To change one corner only, use
        `trim_extend_members`. Needs: an active weldment part. Changes: the
        member feature. Returns: `data` as `get_structural_member`, plus
        `renamed_from`, `body_count`, `volume_mm3` and `members` (cut list
        lengths).

        Args:
            input_data: `feature_name` and at least one change are required.
        """
        input_data = normalize_input(input_data, EditStructuralMemberInput)
        _supports("edit_structural_member")
        result = await adapter.edit_structural_member(
            input_data.feature_name,
            input_data.size,
            input_data.standard,
            input_data.profile_type,
            [g.model_dump(exclude_none=True) for g in input_data.groups],
        )
        require_success(result, context="Failed to edit the structural member")
        data = result.data or {}
        return _success(
            result,
            f"Edited {data.get('feature')}: {data.get('profile_type')} {data.get('size')}",
        )

    @mcp.tool()
    async def create_weldment_profile(
        input_data: CreateWeldmentProfileInput,
    ) -> dict[str, Any]:
        """Save a 2D sketch as a custom weldment profile in the library, so add_structural_member can build members with it.

        Draw the profile's cross-section on a plane through the origin (the
        origin becomes the member's pierce point), `exit_sketch`, then call
        this. It is filed as `<standard>/<profile_type>/<size>` with a
        DESCRIPTION for the cut list, and the profile document is closed:
        start the weldment with `create_part`. Add more sizes with more calls.
        Needs: an active part holding the closed sketch. Changes: writes a
        .sldlfp file in the SOLIDWORKS weldment profile folder. Returns:
        `data` with `path`, `standard`, `profile_type`, `size`, `description`
        and `profile_document_closed`.

        Args:
            input_data: `sketch_name`, `standard`, `profile_type` and `size`
                are required.
        """
        input_data = normalize_input(input_data, CreateWeldmentProfileInput)
        _supports("create_weldment_profile")
        result = await adapter.create_weldment_profile(
            input_data.sketch_name,
            input_data.standard,
            input_data.profile_type,
            input_data.size,
            input_data.description,
            input_data.overwrite,
        )
        require_success(result, context="Failed to save the weldment profile")
        return _success(
            result,
            f"Saved profile {input_data.standard} / {input_data.profile_type} / "
            f"{input_data.size}",
        )

    @mcp.tool()
    async def manage_cut_list(
        input_data: ManageCutListInput | None = None,
    ) -> dict[str, Any]:
        """Update a weldment's cut list and list its folders, or rename a folder, set its properties, exclude it, or switch automatic cut list.

        With no input it updates the cut list and lists the folders. Changes
        apply in order: the automatic settings, then the one `folder`, then
        an update. Excluded folders stay in the part but are left out of
        `insert_weldment_cut_list`'s table. Needs: an active part with a cut
        list. Changes: the cut list folders and settings. Returns: `data`
        with `automatic`, `automatic_update`, `updated`, `changes`, `folder`
        (the changed folder with its `properties`) and `folders`, each with
        `name`, `body_count`, `excluded`, `quantity`, `length_mm` and
        `description`.

        Args:
            input_data: Every field is optional; `rename_to`, `properties`
                and `exclude` need `folder`.
        """
        input_data = normalize_input(input_data, ManageCutListInput)
        _supports("manage_cut_list")
        result = await adapter.manage_cut_list(
            input_data.folder,
            input_data.rename_to,
            input_data.properties,
            input_data.exclude,
            input_data.automatic,
            input_data.automatic_update,
        )
        require_success(result, context="Failed to manage the cut list")
        data = result.data or {}
        changes = data.get("changes") or []
        return _success(
            result,
            f"Cut list: {len(data.get('folders') or [])} folder(s)"
            + (f"; {'; '.join(changes)}" if changes else ""),
        )

    @mcp.tool()
    async def insert_weldment_cut_list(
        input_data: InsertWeldmentCutListInput,
    ) -> dict[str, Any]:
        """Insert the weldment cut list table (item, quantity, description, length) for a view on a drawing.

        One row per cut list folder that is not excluded (see
        `manage_cut_list`). The table is checked to lie on the sheet; one
        placed by the anchor is slid back onto it. Needs: an active drawing
        with a view of a saved weldment part. Changes: adds a table to the
        sheet. Returns: `data` with `view`, `template`, `row_count`,
        `columns`, `rows` (cell text), `table_box_mm` and
        `moved_onto_sheet`.

        Args:
            input_data: `view_name` is required.
        """
        input_data = normalize_input(input_data, InsertWeldmentCutListInput)
        _supports("insert_weldment_cut_list")
        result = await adapter.insert_weldment_cut_list(
            input_data.view_name,
            input_data.template_path,
            input_data.x_mm,
            input_data.y_mm,
        )
        require_success(result, context="Failed to insert the weldment cut list")
        data = result.data or {}
        return _success(
            result,
            f"Inserted a cut list table with {data.get('row_count')} row(s) "
            f"for {input_data.view_name}",
        )

    return 12
