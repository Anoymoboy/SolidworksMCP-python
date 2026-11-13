"""Weldment tools: 3D sketch lines, the profile library, structural members.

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

    return 4
