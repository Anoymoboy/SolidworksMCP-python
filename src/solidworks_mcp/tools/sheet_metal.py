"""Sheet metal tools: base, edge and miter flanges, hem, closed corner, sketched bend, jog, parameters, flatten/fold.

Inputs are in millimetres and degrees. Every tool calls a real adapter method
(``adapters/solidworks/sheet_metal.py``) and returns the adapter's own result.
Export the flat pattern with ``export_flat_pattern`` (engineering data).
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

_EDGE_POINTS = (
    "One [x, y, z] point in millimetres on each straight edge, e.g. "
    "[[0, 20, 0]]; a point more than 0.5 mm from every edge is an error. "
    "`list_faces` and `select_face_edges` report points in mm."
)


class _BendCalculationInput(CompatInput):
    """The bend calculation fields shared by two sheet metal tools."""

    bend_calculation: Literal[
        "k_factor", "bend_allowance", "bend_deduction", "bend_table"
    ] = Field(
        default="k_factor",
        description="How the flat length of a bend is worked out. Give the one "
        "value that goes with it: k_factor, bend_allowance_mm, bend_deduction_mm "
        "or bend_table_path; the others must be left out.",
    )
    k_factor: float | None = Field(
        default=None,
        gt=0,
        lt=1,
        description="K-factor between 0 and 1 (bend_calculation k_factor); "
        "default the gauge table's, else 0.5.",
    )
    bend_allowance_mm: float | None = Field(
        default=None,
        gt=0,
        description="Bend allowance in mm: the length of the bend's arc in the "
        "flat (bend_calculation bend_allowance).",
    )
    bend_deduction_mm: float | None = Field(
        default=None,
        description="Bend deduction in mm: the outer legs' total minus the flat "
        "length, per bend (bend_calculation bend_deduction).",
    )
    bend_table_path: str | None = Field(
        default=None,
        description="Path of a .btl (or .xls/.xlsx) bend table on this machine "
        "(bend_calculation bend_table). SOLIDWORKS ships samples in "
        r"'<install>\lang\english\Sheetmetal Bend Tables'.",
    )


class CreateBaseFlangeInput(_BendCalculationInput):
    """Input schema for creating a base flange."""

    sketch_name: str = Field(
        description="The profile sketch, e.g. 'Sketch1'. A closed profile gives "
        "a flat plate; an open profile is bent at its corners."
    )
    thickness_mm: float | None = Field(
        default=None,
        gt=0,
        description="Sheet thickness in mm; required unless a gauge is given, "
        "and left out with one.",
    )
    bend_radius_mm: float | None = Field(
        default=None,
        ge=0,
        description="Default inside bend radius in mm for every bend; required "
        "unless a gauge is given. With a gauge it must be one of the gauge's "
        "radii (default: the table's first).",
    )
    gauge_table_path: str | None = Field(
        default=None,
        description="Path of a sheet metal gauge table (.xlsx) on this machine; "
        "give gauge with it. SOLIDWORKS ships samples in "
        r"'<install>\lang\english\Sheet Metal Gauge Tables'.",
    )
    gauge: str | None = Field(
        default=None,
        description="Gauge in that table, e.g. 'Gauge 14'; it sets the "
        "thickness. A gauge the table does not list is an error naming those it does.",
    )
    depth_mm: float | None = Field(
        default=None,
        gt=0,
        description="Extrusion depth in mm; required for an open profile, "
        "ignored for a closed one.",
    )
    reverse_thickness: bool = Field(
        default=False, description="Add the thickness on the other side."
    )


class SetSheetMetalBendParametersInput(_BendCalculationInput):
    """Input schema for changing the bend calculation."""


class SetSheetMetalFlatInput(CompatInput):
    """Input schema for flattening or folding."""

    flat: bool = Field(description="True to flatten the part, False to fold it.")


class AddEdgeFlangeInput(CompatInput):
    """Input schema for adding edge flanges."""

    edge_points_mm: list[list[float]] = Field(min_length=1, description=_EDGE_POINTS)
    length_mm: float = Field(gt=0, description="Flange length in mm.")
    angle_deg: float = Field(
        default=90.0, gt=0, lt=180, description="Flange angle in degrees."
    )
    length_reference: Literal[
        "outer_virtual_sharp", "inner_virtual_sharp", "tangent_bend"
    ] = Field(
        default="outer_virtual_sharp",
        description="Where the length is measured to.",
    )
    position: Literal["material_inside", "material_outside", "bend_outside"] = Field(
        default="material_inside",
        description="Where the flange sits relative to the edge.",
    )
    bend_radius_mm: float | None = Field(
        default=None,
        ge=0,
        description="Bend radius in mm; the part's default when omitted.",
    )
    one_feature: bool = Field(
        default=False,
        description="Put every edge in one Edge-Flange feature, so flanges that "
        "meet at a corner are mitred instead of overlapping. The mitre extends "
        "the flanges over any bends between the edges; to close the end of a "
        "channel or box use add_miter_flange instead. The default adds one "
        "feature per edge.",
    )
    gap_mm: float | None = Field(
        default=None,
        ge=0,
        description="Gap in mm left between mitred flanges of one feature; "
        "SOLIDWORKS' default when omitted.",
    )
    trim_side_bends: bool | None = Field(
        default=None,
        description="Turn SOLIDWORKS' 'Trim side bends' on or off; its default "
        "when omitted.",
    )
    start_offset_mm: float | None = Field(
        default=None,
        ge=0,
        description="Stop each flange this far (mm) from its edge's start: the "
        "end with the lower coordinate along the edge. Separate flanges only.",
    )
    end_offset_mm: float | None = Field(
        default=None,
        ge=0,
        description="Stop each flange this far (mm) from its edge's other end.",
    )


class EditFlangeProfileInput(CompatInput):
    """Input schema for editing an edge flange's profile."""

    feature_name: str = Field(
        min_length=1, description="The edge flange, e.g. 'Edge-Flange1'."
    )
    start_offset_mm: float | None = Field(
        default=None,
        ge=0,
        description="New distance (mm) from the edge's start (its end with the "
        "lower coordinate along it) to the flange.",
    )
    end_offset_mm: float | None = Field(
        default=None, ge=0, description="New distance (mm) from the edge's other end."
    )
    length_mm: float | None = Field(
        default=None, gt=0, description="New flange length in mm."
    )
    profile_mm: list[list[float]] | None = Field(
        default=None,
        description="A new outline as [u, v] points in mm: u along the edge from "
        "its start, v away from the edge; one side lies on the edge (v = 0), "
        "e.g. a trapezoid [[0, 0], [100, 0], [80, 38], [20, 38]]. Not with "
        "offsets or length_mm.",
    )
    relief_type: Literal["rectangular", "obround", "tear"] | None = Field(
        default=None, description="A custom bend relief at the flange's ends."
    )
    relief_width_mm: float | None = Field(
        default=None, gt=0, description="Relief width in mm (rectangular, obround)."
    )
    relief_depth_mm: float | None = Field(
        default=None, gt=0, description="Relief depth in mm (rectangular, obround)."
    )


class SetBendRadiusInput(CompatInput):
    """Input schema for one flange's own bend radius."""

    feature_name: str = Field(
        min_length=1, description="The edge flange, e.g. 'Edge-Flange1'."
    )
    radius_mm: float = Field(gt=0, description="The flange's bend radius in mm.")
    bend_calculation: (
        Literal["k_factor", "bend_allowance", "bend_deduction", "bend_table"] | None
    ) = Field(
        default=None,
        description="The flange's own bend calculation, with its one value; "
        "omit to keep the flange's current one.",
    )
    k_factor: float | None = Field(
        default=None, gt=0, lt=1, description="K-factor (bend_calculation k_factor)."
    )
    bend_allowance_mm: float | None = Field(
        default=None, gt=0, description="Bend allowance in mm (bend_allowance)."
    )
    bend_deduction_mm: float | None = Field(
        default=None, description="Bend deduction in mm (bend_deduction)."
    )
    bend_table_path: str | None = Field(
        default=None, description="Bend table file (bend_table)."
    )


class ApplyGaugeTableInput(CompatInput):
    """Input schema for a gauge table on an existing part."""

    gauge_table_path: str = Field(
        min_length=1,
        description="Gauge table file (.xlsx, or .xls). SOLIDWORKS ships samples "
        r"in '<install>\lang\english\Sheet Metal Gauge Tables'.",
    )
    gauge: str = Field(min_length=1, description="A gauge it lists, e.g. 'Gauge 14'.")
    bend_radius_mm: float | None = Field(
        default=None,
        gt=0,
        description="One of the gauge's bend radii in mm; the table's choice "
        "when omitted.",
    )


class AddHemInput(CompatInput):
    """Input schema for adding a hem."""

    edge_points_mm: list[list[float]] = Field(min_length=1, description=_EDGE_POINTS)
    hem_type: Literal["open", "closed", "tear_drop", "rolled"] = Field(
        default="closed", description="Hem shape."
    )
    position: Literal["inside", "outside"] = Field(
        default="inside",
        description="Fold position: inside (default) keeps the fold within the "
        "edge, so the hem's overall depth from the fold is length_mm; outside puts "
        "the fold beyond the edge.",
    )
    length_mm: float = Field(
        default=0.0, ge=0, description="Hem length in mm (open and closed hems)."
    )
    gap_mm: float = Field(default=0.0, ge=0, description="Gap in mm (open hem).")
    angle_deg: float = Field(
        default=0.0, ge=0, description="Angle in degrees (tear drop and rolled)."
    )
    radius_mm: float = Field(
        default=0.0, ge=0, description="Radius in mm (tear drop and rolled)."
    )
    inset_start_mm: float = Field(
        default=0.0,
        ge=0,
        description="Stop the hem this far (mm) from the edge's start: the end "
        "with the lower coordinate along the edge (lower x for an edge along x).",
    )
    inset_end_mm: float = Field(
        default=0.0,
        ge=0,
        description="Stop the hem this far (mm) from the edge's other end.",
    )
    miter_gap_mm: float = Field(
        default=0.0,
        ge=0,
        description="Gap in mm where hems on adjacent edges (one call) meet.",
    )


class AddMiterFlangeInput(CompatInput):
    """Input schema for adding a miter flange."""

    edge_points_mm: list[list[float]] = Field(
        min_length=1,
        description="One [x, y, z] point in mm on each edge of the chain the "
        "flange runs along, in order, bend arcs included, e.g. the five outer "
        "edges at the end of a channel: flange, bend, web, bend, flange. The "
        "profile starts on the first edge.",
    )
    profile_mm: list[list[float]] = Field(
        min_length=2,
        max_length=2,
        description="Start and end of the flange profile line, [x, y, z] in mm. "
        "The start is the end vertex of the first edge; the line points the way "
        "the flange goes and its length is the flange length, e.g. "
        "[[50, 0, 0], [50, 15, 0]] for a 15 mm flange folding into a channel.",
    )
    gap_mm: float = Field(
        default=0.1, ge=0, description="Rip gap in mm left at the corners."
    )
    trim_side_bends: bool = Field(
        default=False, description="Turn SOLIDWORKS' 'Trim side bends' on."
    )
    position: Literal["material_inside", "material_outside", "bend_outside"] = Field(
        default="material_inside",
        description="Where the flange sits relative to the edges.",
    )
    bend_radius_mm: float | None = Field(
        default=None,
        ge=0,
        description="Bend radius in mm; the part's default when omitted.",
    )


class AddClosedCornerInput(CompatInput):
    """Input schema for closing sheet metal corners."""

    face_points_mm: list[list[float]] = Field(
        min_length=1,
        description="One [x, y, z] point in mm on the end face of each flange "
        "to extend across the corner (the thin face at the flange's end, "
        "facing the neighbouring flange), e.g. the front and rear flanges' end "
        "faces of a box. `list_faces` reports face points in mm.",
    )
    corner_type: Literal["butt", "overlap", "underlap"] = Field(
        default="overlap",
        description="How the faces meet: `overlap` puts the extended face "
        "over the neighbouring flange, `underlap` behind it.",
    )
    gap_mm: float = Field(
        default=0.1, ge=0, description="Gap in mm left between the faces."
    )
    overlap_ratio: float | None = Field(
        default=None,
        gt=0,
        le=1,
        description="Overlap/underlap ratio (overlap and underlap only); "
        "SOLIDWORKS' default when omitted.",
    )
    open_bend_region: bool = Field(
        default=False, description="Leave the bend region open."
    )


_POSITION_HELP = (
    "Where the bend sits relative to the line: `bend_centerline` (the line "
    "is the middle of the flat bend region), `material_inside` (the bent "
    "leg's outer face on the line), `material_outside` (its inner face on "
    "the line) or `bend_outside` (the bend starts at the line)."
)


class AddSketchedBendInput(CompatInput):
    """Input schema for bending a face along a line."""

    face_point_mm: list[float] = Field(
        min_length=3,
        max_length=3,
        description="[x, y, z] in mm on the flat face to bend, e.g. its middle.",
    )
    line_mm: list[list[float]] = Field(
        min_length=2,
        max_length=2,
        description="Start and end of the bend line in model mm, on that face "
        "and across it, e.g. [[0, -20, 0], [0, 20, 0]] across a 40 mm wide plate.",
    )
    fixed_point_mm: list[float] = Field(
        min_length=3,
        max_length=3,
        description="[x, y, z] in mm on the same face, on the side of the line "
        "that stays put. The current view must show it (set_view turns the part).",
    )
    angle_deg: float = Field(default=90.0, gt=0, lt=180, description="Bend angle.")
    position: Literal[
        "bend_centerline", "material_inside", "material_outside", "bend_outside"
    ] = Field(default="bend_centerline", description=_POSITION_HELP)
    bend_radius_mm: float | None = Field(
        default=None, gt=0, description="Bend radius in mm; the part's when omitted."
    )
    flip_direction: bool = Field(
        default=False,
        description="False bends towards the side the face looks at (up from "
        "a top face); true bends the other way.",
    )


class AddJogInput(AddSketchedBendInput):
    """Input schema for a jog: two opposite bends along a line."""

    offset_mm: float = Field(gt=0, description="Jog height in mm.")
    offset_reference: Literal["outside", "inside", "overall"] = Field(
        default="outside",
        description="What the offset measures: `outside` from the fixed "
        "part's lower face to the jogged part's lower face, `inside` between "
        "the facing faces, `overall` across both thicknesses.",
    )
    position: Literal[
        "bend_centerline", "material_inside", "material_outside", "bend_outside"
    ] = Field(default="material_inside", description=_POSITION_HELP)
    angle_deg: float = Field(
        default=90.0, gt=0, le=90, description="Jog angle, at most 90."
    )


class ConvertToSheetMetalInput(CompatInput):
    """Input schema for Convert to Sheet Metal."""

    fixed_face_point_mm: list[float] = Field(
        min_length=3,
        max_length=3,
        description="[x, y, z] in mm on the flat face of the solid that stays put.",
    )
    thickness_mm: float = Field(gt=0, description="Sheet thickness in mm.")
    bend_radius_mm: float = Field(gt=0, description="Bend radius in mm.")
    bend_edge_points_mm: list[list[float]] = Field(
        min_length=1,
        description="A point (mm) on each edge of the fixed face to bend "
        "along. Rip edges are not given: SOLIDWORKS finds them.",
    )
    reverse_thickness: bool = Field(
        default=False,
        description="Put the sheet outside the solid's faces instead of inside "
        "them (inside keeps the outside size).",
    )
    rip_gap_mm: float = Field(default=0.1, ge=0, description="Gap at each rip, in mm.")
    corner_type: Literal["open_butt", "overlap", "underlap"] = Field(
        default="open_butt",
        description="How the walls meet at each rip: open butt, overlap (the "
        "fixed face's neighbour walls cover the ends), or underlap.",
    )
    overlap_ratio: float | None = Field(
        default=None,
        gt=0,
        le=1,
        description="Overlap/underlap ratio of the thickness; 0.5 when left out.",
    )


class InsertFormingToolInput(CompatInput):
    """Input schema for placing a forming tool."""

    tool: str = Field(
        min_length=1,
        description="A Design Library forming tool name, e.g. 'louver', "
        "'dimple', 'single rib', or a full path to a .sldftp part.",
    )
    face_point_mm: list[float] = Field(
        min_length=3,
        max_length=3,
        description="[x, y, z] in mm on the face to form: the tool's centre. "
        "The face must be visible in the current view at that point.",
    )
    rotation_deg: float = Field(
        default=0.0, description="Rotation about the face normal, degrees."
    )
    flip: bool = Field(default=False, description="Form to the other side.")


class PatternFormingToolInput(CompatInput):
    """Input schema for a row of a forming tool."""

    feature_name: str = Field(
        min_length=1,
        description="The form tool feature to repeat, as insert_forming_tool "
        "returned it (e.g. 'louver1').",
    )
    direction: list[float] = Field(
        min_length=3,
        max_length=3,
        description="[x, y, z] direction of the row; a straight edge of the "
        "part must run along it.",
    )
    spacing_mm: float = Field(gt=0, description="Distance between copies, mm.")
    count: int = Field(ge=2, description="Copies in the row, the original included.")


class AddUnfoldInput(CompatInput):
    """Input schema for an Unfold feature."""

    fixed_face_point_mm: list[float] = Field(
        min_length=3,
        max_length=3,
        description="[x, y, z] in mm on the flat face that stays put.",
    )
    bend_points_mm: list[list[float]] | None = Field(
        default=None,
        description="A point (mm) on each bend's curved face to unfold; every "
        "bend when left out.",
    )


class AddFoldInput(CompatInput):
    """Input schema for a Fold feature."""

    fixed_face_point_mm: list[float] = Field(
        min_length=3,
        max_length=3,
        description="[x, y, z] in mm on the flat face that stays put (the same "
        "face as the unfold's, usually).",
    )
    bend_names: list[str] | None = Field(
        default=None,
        description="Bend feature names to fold, as add_unfold returned them; "
        "the bends of the newest Unfold when left out.",
    )


def _success(result: AdapterResult[Any], message: str) -> dict[str, Any]:
    """Shape a successful adapter result as the standard tool response.

    Args:
        result: The adapter's successful result.
        message: What was done.

    Returns:
        dict[str, Any]: ``status``, ``message``, ``data`` and ``execution_time``.
    """
    return {
        "status": "success",
        "message": message,
        "data": result.data,
        "execution_time": result.execution_time,
    }


async def register_sheet_metal_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register sheet metal tools with FastMCP.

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
    async def create_base_flange(input_data: CreateBaseFlangeInput) -> dict[str, Any]:
        """Turn a sketch into a sheet metal part: the first feature of every sheet metal part.

        A closed profile gives a flat plate of the thickness; an open profile (an L
        or U) is bent at its corners and extruded to `depth_mm`. Do not extrude a
        solid first. The bend calculation (K-factor by default, or a bend allowance,
        bend deduction or bend table) sets every bend's flat length, and flanges
        added later follow it. A gauge from a gauge table sets the thickness.
        Needs: an active part with no sheet metal yet, and the sketch closed with
        `exit_sketch`. Changes: adds Base-Flange, Sheet-Metal and Flat-Pattern
        features. Returns: `data` with `feature`, `profile`, `volume_mm3` and
        `parameters` (as `get_sheet_metal_parameters`).

        Args:
            input_data: `sketch_name`, plus `thickness_mm` and `bend_radius_mm`
                or a `gauge_table_path` and `gauge`; `depth_mm` is required for
                an open profile.

        Returns:
            dict[str, Any]: The base flange.
        """
        input_data = normalize_input(input_data, CreateBaseFlangeInput)
        _supports("create_base_flange")
        result = await adapter.create_base_flange(
            input_data.sketch_name,
            input_data.thickness_mm,
            input_data.bend_radius_mm,
            input_data.k_factor,
            input_data.depth_mm,
            input_data.reverse_thickness,
            bend_calculation=input_data.bend_calculation,
            bend_allowance_mm=input_data.bend_allowance_mm,
            bend_deduction_mm=input_data.bend_deduction_mm,
            bend_table_path=input_data.bend_table_path,
            gauge_table_path=input_data.gauge_table_path,
            gauge=input_data.gauge,
        )
        require_success(result, context="Failed to create the base flange")
        feature = (result.data or {}).get("feature")
        return _success(result, f"Created base flange {feature}")

    @mcp.tool()
    async def get_sheet_metal_parameters() -> dict[str, Any]:
        """Report the active sheet metal part's thickness, bend radius and bend calculation.

        Use it to check a base flange or before quoting a flat blank. A part with no
        sheet metal is an error. Needs: an open, active part. Read-only. Returns:
        `data` with `thickness_mm`, `bend_radius_mm`, `bend_allowance_type`
        (`k_factor`, `bend_allowance`, `bend_deduction`, `bend_table`, `other`),
        the value that type uses (`k_factor`, `bend_allowance_mm`,
        `bend_deduction_mm` or `bend_table_path`; the others null),
        `gauge_table_path` and `gauge`, `flattened` and `bend_count`.
        """
        _supports("get_sheet_metal_parameters")
        result = await adapter.get_sheet_metal_parameters()
        require_success(result, context="Failed to read the sheet metal parameters")
        data = result.data or {}
        return _success(
            result,
            f"Sheet metal {data.get('thickness_mm')} mm thick, bend radius "
            f"{data.get('bend_radius_mm')} mm",
        )

    @mcp.tool()
    async def set_sheet_metal_bend_parameters(
        input_data: SetSheetMetalBendParametersInput,
    ) -> dict[str, Any]:
        """Change how a sheet metal part's bends unfold: K-factor, bend allowance, bend deduction or bend table.

        Every bend already in the part and every flange added later takes the new
        calculation, so the flat length changes. The thickness, radius and gauge
        stay as they are. Needs: an active sheet metal part (a flattened one is
        folded first). Changes: every bend's calculation. Returns: `data` with
        `bends_changed`, `folded_first` and `parameters` (as
        `get_sheet_metal_parameters`).

        Args:
            input_data: `bend_calculation` and the one value that goes with it.

        Returns:
            dict[str, Any]: The new calculation.
        """
        input_data = normalize_input(input_data, SetSheetMetalBendParametersInput)
        _supports("set_sheet_metal_bend_parameters")
        result = await adapter.set_sheet_metal_bend_parameters(
            input_data.bend_calculation,
            input_data.k_factor,
            input_data.bend_allowance_mm,
            input_data.bend_deduction_mm,
            input_data.bend_table_path,
        )
        require_success(result, context="Failed to change the bend calculation")
        count = (result.data or {}).get("bends_changed")
        bends = "1 bend" if count == 1 else f"{count} bends"
        return _success(
            result,
            f"Bend calculation is now {input_data.bend_calculation} ({bends})",
        )

    @mcp.tool()
    async def set_sheet_metal_flat(
        input_data: SetSheetMetalFlatInput,
    ) -> dict[str, Any]:
        """Flatten the active sheet metal part to see its blank, or fold it back.

        It toggles the Flat-Pattern feature; asking for the state the part is
        already in changes nothing. Fold the part again before adding features
        (the flange and hem tools fold it themselves). Needs: an active sheet metal
        part. Changes: the flat/folded state. Returns: `data` with `flattened`,
        `changed` and `volume_mm3`.

        Args:
            input_data: `flat` (true to flatten, false to fold) is required.

        Returns:
            dict[str, Any]: The new state.
        """
        input_data = normalize_input(input_data, SetSheetMetalFlatInput)
        _supports("set_sheet_metal_flat")
        result = await adapter.set_sheet_metal_flat(input_data.flat)
        require_success(result, context="Failed to change the flat state")
        return _success(result, "Flattened" if input_data.flat else "Folded")

    @mcp.tool()
    async def add_edge_flange(input_data: AddEdgeFlangeInput) -> dict[str, Any]:
        """Bend a flange up from straight edges of a sheet metal part, e.g. the leg of an L-bracket.

        One flange is added per edge point, using the part's thickness. The length
        is measured to `length_reference`. Flanges that meet at a corner need
        `one_feature: true` so SOLIDWORKS mitres them, with `gap_mm` between; to
        close the end of a channel or box, round its bends, use `add_miter_flange`.
        Needs: an active sheet metal part (start with `create_base_flange`).
        `start_offset_mm` / `end_offset_mm` make each flange narrower than its
        edge. Changes: adds one Edge-Flange feature per edge, or one in all; on
        an error it removes the flanges it had already added.
        Returns: `data` with `features`, `volume_before_mm3`, `volume_after_mm3`,
        `bend_count` and `folded_first`; with offsets also `profiles` (each
        flange's edge and outline).

        Args:
            input_data: `edge_points_mm` and `length_mm` are required;
                `angle_deg` defaults to 90.

        Returns:
            dict[str, Any]: The flanges.
        """
        input_data = normalize_input(input_data, AddEdgeFlangeInput)
        _supports("add_edge_flange")
        result = await adapter.add_edge_flange(
            input_data.edge_points_mm,
            input_data.length_mm,
            input_data.angle_deg,
            input_data.length_reference,
            input_data.position,
            input_data.bend_radius_mm,
            one_feature=input_data.one_feature,
            gap_mm=input_data.gap_mm,
            trim_side_bends=input_data.trim_side_bends,
            start_offset_mm=input_data.start_offset_mm,
            end_offset_mm=input_data.end_offset_mm,
        )
        require_success(result, context="Failed to add the edge flange")
        features = (result.data or {}).get("features") or []
        return _success(result, f"Added {', '.join(features)}")

    @mcp.tool()
    async def add_hem(input_data: AddHemInput) -> dict[str, Any]:
        """Fold a hem over straight edges of a sheet metal part to stiffen them or remove a sharp edge.

        `closed` and `open` hems need `length_mm` (an open hem also `gap_mm`);
        `tear_drop` and `rolled` need `radius_mm` and `angle_deg`.
        `inset_start_mm` / `inset_end_mm` stop the hem short of the edge's ends
        ("Edit hem width"): the edge's end face is split there with a split
        line and the hem built on the middle edge. Needs: an active sheet metal
        part. Changes: adds one Hem feature, plus a sketch and Split Line per
        edge when inset. Returns: `data` with `features`, `width_route`
        (`full_edge` or `split_line`), `hem_edges_mm` when inset,
        `miter_gap_mm`, `volume_before_mm3`, `volume_after_mm3`, `bend_count`
        and `folded_first`.

        Args:
            input_data: `edge_points_mm` is required, plus the sizes the hem
                type needs.

        Returns:
            dict[str, Any]: The hem.
        """
        input_data = normalize_input(input_data, AddHemInput)
        _supports("add_hem")
        result = await adapter.add_hem(
            input_data.edge_points_mm,
            input_data.hem_type,
            input_data.position,
            input_data.length_mm,
            input_data.gap_mm,
            input_data.angle_deg,
            input_data.radius_mm,
            input_data.inset_start_mm,
            input_data.inset_end_mm,
            input_data.miter_gap_mm,
        )
        require_success(result, context="Failed to add the hem")
        features = (result.data or {}).get("features") or []
        return _success(result, f"Added {', '.join(features)}")

    @mcp.tool()
    async def add_miter_flange(input_data: AddMiterFlangeInput) -> dict[str, Any]:
        """Run one flange along a chain of edges, bends included, e.g. to close the end of a channel or box.

        The profile line is sketched on a plane perpendicular to the first edge
        and swept along every edge given, mitred at the corners with `gap_mm`
        between. Use it where the flanges must wrap round bends; mitred
        `add_edge_flange` calls extend over the bends and add more material.
        Needs: an active sheet metal part. Changes: adds one Miter Flange feature
        plus its profile plane and sketch. Returns: `data` with `features`,
        `volume_before_mm3`, `volume_after_mm3`, `bend_count` and `folded_first`.

        Args:
            input_data: `edge_points_mm` and `profile_mm` are required.

        Returns:
            dict[str, Any]: The flange.
        """
        input_data = normalize_input(input_data, AddMiterFlangeInput)
        _supports("add_miter_flange")
        result = await adapter.add_miter_flange(
            input_data.edge_points_mm,
            input_data.profile_mm,
            input_data.gap_mm,
            input_data.trim_side_bends,
            input_data.position,
            input_data.bend_radius_mm,
        )
        require_success(result, context="Failed to add the miter flange")
        features = (result.data or {}).get("features") or []
        return _success(result, f"Added {', '.join(features)}")

    @mcp.tool()
    async def add_closed_corner(input_data: AddClosedCornerInput) -> dict[str, Any]:
        """Close the open corners of a sheet metal box or tray by extending flange end faces.

        Name the end face of each flange to extend; the flanges must be separate
        features (edge flanges added one per edge, not `one_feature`). Needs: an
        active sheet metal part. Changes: adds one Closed Corner feature.
        Returns: `data` with `features`, `faces`, `corner_type`, `gap_mm`,
        `overlap_ratio`, `open_bend_region` (read back from SOLIDWORKS),
        `volume_before_mm3`, `volume_after_mm3`, `bend_count` and
        `folded_first`.

        Args:
            input_data: `face_points_mm` is required.

        Returns:
            dict[str, Any]: The corner.
        """
        input_data = normalize_input(input_data, AddClosedCornerInput)
        _supports("add_closed_corner")
        result = await adapter.add_closed_corner(
            input_data.face_points_mm,
            input_data.corner_type,
            input_data.gap_mm,
            input_data.overlap_ratio,
            input_data.open_bend_region,
        )
        require_success(result, context="Failed to add the closed corner")
        features = (result.data or {}).get("features") or []
        return _success(result, f"Added {', '.join(features)}")

    @mcp.tool()
    async def add_sketched_bend(input_data: AddSketchedBendInput) -> dict[str, Any]:
        """Bend a flat face of a sheet metal part along a line, e.g. fold a plate in two.

        The line is sketched on the face for you; the side with `fixed_point_mm`
        stays put and the other side bends by `angle_deg`. Needs: an active sheet
        metal part. Changes: adds one Sketched Bend feature and its sketch.
        Returns: `data` with `features`, `volume_before_mm3`, `volume_after_mm3`,
        `bend_count` and `folded_first`.

        Args:
            input_data: `face_point_mm`, `line_mm` and `fixed_point_mm` are
                required.

        Returns:
            dict[str, Any]: The bend.
        """
        input_data = normalize_input(input_data, AddSketchedBendInput)
        _supports("add_sketched_bend")
        result = await adapter.add_sketched_bend(
            input_data.face_point_mm,
            input_data.line_mm,
            input_data.fixed_point_mm,
            input_data.angle_deg,
            input_data.position,
            input_data.bend_radius_mm,
            input_data.flip_direction,
        )
        require_success(result, context="Failed to add the sketched bend")
        features = (result.data or {}).get("features") or []
        return _success(result, f"Added {', '.join(features)}")

    @mcp.tool()
    async def add_jog(input_data: AddJogInput) -> dict[str, Any]:
        """Jog a flat face of a sheet metal part: a Z-shaped step of `offset_mm` along a line.

        Built as two Sketched Bend features (SOLIDWORKS' Jog feature cannot be
        made through its API): the first bend on `line_mm`, the second placed
        so the step is exactly `offset_mm`. The part must use a K-factor, bend
        allowance or bend deduction. Needs: an active sheet metal part.
        Changes: adds two Sketched Bend features and their sketches. Returns:
        `data` with `features`, `route`, `line_spacing_mm`, `second_line_mm`,
        `volume_before_mm3`, `volume_after_mm3`, `bend_count` and
        `folded_first`.

        Args:
            input_data: `face_point_mm`, `line_mm`, `fixed_point_mm` and
                `offset_mm` are required.

        Returns:
            dict[str, Any]: The two bends.
        """
        input_data = normalize_input(input_data, AddJogInput)
        _supports("add_jog")
        result = await adapter.add_jog(
            input_data.face_point_mm,
            input_data.line_mm,
            input_data.fixed_point_mm,
            input_data.offset_mm,
            input_data.offset_reference,
            input_data.position,
            input_data.angle_deg,
            input_data.bend_radius_mm,
            input_data.flip_direction,
        )
        require_success(result, context="Failed to add the jog")
        features = (result.data or {}).get("features") or []
        return _success(result, f"Added a jog ({', '.join(features)})")

    @mcp.tool()
    async def add_unfold(input_data: AddUnfoldInput) -> dict[str, Any]:
        """Unfold some or all bends of a sheet metal part as an Unfold feature, e.g. to cut across a bend while it is flat.

        Features added after it are built on the flat state; `add_fold` folds
        the bends back with them. For the whole flat pattern use
        `set_sheet_metal_flat` instead. Needs: an active sheet metal part.
        Changes: adds an Unfold feature. Returns: `data` with `features`,
        `bends` (the bend feature names, which `add_fold` takes),
        `body_box_mm`, `volume_before_mm3`, `volume_after_mm3`, `bend_count`
        and `folded_first`.

        Args:
            input_data: `fixed_face_point_mm` is required; `bend_points_mm`
                picks bends.

        Returns:
            dict[str, Any]: The Unfold feature.
        """
        input_data = normalize_input(input_data, AddUnfoldInput)
        _supports("add_unfold")
        result = await adapter.add_unfold(
            input_data.fixed_face_point_mm, input_data.bend_points_mm
        )
        require_success(result, context="Failed to unfold")
        data = result.data or {}
        return _success(
            result,
            f"Unfolded {', '.join(data.get('bends') or [])} "
            f"({', '.join(data.get('features') or [])})",
        )

    @mcp.tool()
    async def add_fold(input_data: AddFoldInput) -> dict[str, Any]:
        """Fold bends unfolded by `add_unfold` back as a Fold feature; cuts made while flat follow the bend.

        Needs: an active sheet metal part with an Unfold (or bend names to
        fold). Changes: adds a Fold feature. Returns: `data` as `add_unfold`.

        Args:
            input_data: `fixed_face_point_mm` is required; `bend_names`
                defaults to the newest Unfold's bends.

        Returns:
            dict[str, Any]: The Fold feature.
        """
        input_data = normalize_input(input_data, AddFoldInput)
        _supports("add_fold")
        result = await adapter.add_fold(
            input_data.fixed_face_point_mm, input_data.bend_names
        )
        require_success(result, context="Failed to fold")
        data = result.data or {}
        return _success(
            result,
            f"Folded {', '.join(data.get('bends') or [])} "
            f"({', '.join(data.get('features') or [])})",
        )

    @mcp.tool()
    async def convert_to_sheet_metal(
        input_data: ConvertToSheetMetalInput,
    ) -> dict[str, Any]:
        """Convert the active part's solid body (e.g. a shelled box) to sheet metal, bending along edges of a fixed face.

        Give a point on the flat face that stays put and a point on each of
        its edges to bend along; SOLIDWORKS finds the rips. The part must not
        be sheet metal yet. Needs: an active part with a solid body.
        Changes: adds Sheet-Metal and Convert-Solid features with one bend per
        edge. Returns: `data` with `features`, `bends`, `bend_count`,
        `thickness_mm`, `bend_radius_mm`, `corner_type`, `body_box_mm`,
        `volume_before_mm3` and `volume_after_mm3`.

        Args:
            input_data: `fixed_face_point_mm`, `thickness_mm`,
                `bend_radius_mm` and `bend_edge_points_mm` are required.

        Returns:
            dict[str, Any]: The converted part.
        """
        input_data = normalize_input(input_data, ConvertToSheetMetalInput)
        _supports("convert_to_sheet_metal")
        result = await adapter.convert_to_sheet_metal(
            input_data.fixed_face_point_mm,
            input_data.thickness_mm,
            input_data.bend_radius_mm,
            input_data.bend_edge_points_mm,
            input_data.reverse_thickness,
            input_data.rip_gap_mm,
            input_data.corner_type,
            input_data.overlap_ratio,
        )
        require_success(result, context="Failed to convert to sheet metal")
        data = result.data or {}
        return _success(
            result,
            f"Converted to sheet metal with {data.get('bend_count')} bends "
            f"({', '.join(data.get('features') or [])})",
        )

    @mcp.tool()
    async def insert_forming_tool(input_data: InsertFormingToolInput) -> dict[str, Any]:
        """Place a forming tool (louver, dimple, rib, lance, emboss...) on a face of a sheet metal part, centred at a point.

        `tool` is a Design Library forming tool name or a .sldftp path. Needs:
        an active sheet metal part. Changes: adds a form tool feature.
        Returns: `data` with `features`, `tool_path`, `rotation_deg`, `flip`,
        `body_count`, `volume_before_mm3`, `volume_after_mm3`, `bend_count`
        and `folded_first`.

        Args:
            input_data: `tool` and `face_point_mm` are required.

        Returns:
            dict[str, Any]: The form tool feature.
        """
        input_data = normalize_input(input_data, InsertFormingToolInput)
        _supports("insert_forming_tool")
        result = await adapter.insert_forming_tool(
            input_data.tool,
            input_data.face_point_mm,
            input_data.rotation_deg,
            input_data.flip,
        )
        require_success(result, context="Failed to place the forming tool")
        data = result.data or {}
        return _success(result, f"Placed {', '.join(data.get('features') or [])}")

    @mcp.tool()
    async def pattern_forming_tool(
        input_data: PatternFormingToolInput,
    ) -> dict[str, Any]:
        """Repeat a form tool feature in a row (a linear pattern) along a direction at a spacing.

        Needs: an active sheet metal part with the form tool feature and a
        straight edge along the direction. Changes: adds a linear pattern
        feature. Returns: `data` with `features`, `route`, `seed`, `count`,
        `spacing_mm`, `body_count`, `volume_before_mm3` and
        `volume_after_mm3`.

        Args:
            input_data: Every field is required.

        Returns:
            dict[str, Any]: The pattern feature.
        """
        input_data = normalize_input(input_data, PatternFormingToolInput)
        _supports("pattern_forming_tool")
        result = await adapter.pattern_forming_tool(
            input_data.feature_name,
            input_data.direction,
            input_data.spacing_mm,
            input_data.count,
        )
        require_success(result, context="Failed to pattern the forming tool")
        data = result.data or {}
        return _success(
            result,
            f"Patterned {data.get('seed')} x{data.get('count')} "
            f"({', '.join(data.get('features') or [])})",
        )

    @mcp.tool()
    async def edit_flange_profile(
        input_data: EditFlangeProfileInput,
    ) -> dict[str, Any]:
        """Reshape an existing edge flange: offsets from its edge's ends, length, a new outline (e.g. a trapezoid) or a custom relief.

        The flange's profile is redrawn, so it no longer follows later changes
        to its edge's length. Needs: an active sheet metal part with the edge
        flange (on one edge). Changes: that flange; a change that does not
        rebuild leaves it as it was. Returns: `data` with the flange's
        `length_mm`, `relief_type`, `relief_width_mm`, `relief_depth_mm`,
        after an outline change `edge_mm`, `edge_length_mm` and `profile_mm`,
        plus `volume_before_mm3` and `volume_after_mm3`.

        Args:
            input_data: `feature_name` and at least one change.

        Returns:
            dict[str, Any]: The edited flange.
        """
        input_data = normalize_input(input_data, EditFlangeProfileInput)
        _supports("edit_flange_profile")
        result = await adapter.edit_flange_profile(
            input_data.feature_name,
            input_data.start_offset_mm,
            input_data.end_offset_mm,
            input_data.length_mm,
            input_data.profile_mm,
            input_data.relief_type,
            input_data.relief_width_mm,
            input_data.relief_depth_mm,
        )
        require_success(result, context="Failed to edit the flange profile")
        return _success(result, f"Edited {input_data.feature_name}")

    @mcp.tool()
    async def set_bend_radius(input_data: SetBendRadiusInput) -> dict[str, Any]:
        """Give one edge flange its own bend radius and, optionally, its own bend calculation (K-factor, allowance, deduction or table).

        The part's default radius and the other bends stay as they are. Needs:
        an active sheet metal part with the edge flange. Changes: that flange's
        bend. Returns: `data` with `bend_radius_mm`, `bend_calculation`,
        `part_bend_radius_mm`, `volume_before_mm3` and `volume_after_mm3`.

        Args:
            input_data: `feature_name` and `radius_mm`; a `bend_calculation`
                needs its one value.

        Returns:
            dict[str, Any]: The flange's bend.
        """
        input_data = normalize_input(input_data, SetBendRadiusInput)
        _supports("set_bend_radius")
        result = await adapter.set_bend_radius(
            input_data.feature_name,
            input_data.radius_mm,
            input_data.bend_calculation,
            input_data.k_factor,
            input_data.bend_allowance_mm,
            input_data.bend_deduction_mm,
            input_data.bend_table_path,
        )
        require_success(result, context="Failed to set the bend radius")
        return _success(
            result, f"{input_data.feature_name} now bends at R{input_data.radius_mm:g}"
        )

    @mcp.tool()
    async def apply_gauge_table(input_data: ApplyGaugeTableInput) -> dict[str, Any]:
        """Apply a sheet metal gauge table and gauge to an existing part: its thickness, bend radius and K-factor.

        Use it when the part already exists; `create_base_flange` takes a gauge
        when the part is made. When SOLIDWORKS lists an .xls table's gauges but
        cannot read their values (no working Excel), the table is read directly
        and `route` says `read_without_excel`. Needs: an active sheet metal part
        with a Base-Flange. Changes: the Base-Flange and every bend's
        K-factor. Returns: `data` with `gauge`, `route`, `thickness_mm`,
        `bend_radius_mm`, `k_factor`, `body_count` and the volumes.

        Args:
            input_data: `gauge_table_path` and `gauge`; `bend_radius_mm` picks
                one of the gauge's radii.

        Returns:
            dict[str, Any]: The part's new gauge.
        """
        input_data = normalize_input(input_data, ApplyGaugeTableInput)
        _supports("apply_gauge_table")
        result = await adapter.apply_gauge_table(
            input_data.gauge_table_path, input_data.gauge, input_data.bend_radius_mm
        )
        require_success(result, context="Failed to apply the gauge table")
        data = result.data or {}
        return _success(
            result,
            f"Applied {input_data.gauge}: {data.get('thickness_mm')} mm thick, "
            f"R{data.get('bend_radius_mm')}",
        )

    @mcp.tool()
    async def check_flat_pattern() -> dict[str, Any]:
        """Flatten a sheet metal part to check its blank: flat size along each axis and whether the flat outline overlaps itself.

        SOLIDWORKS flattens a part whose flanges unfold onto each other without
        a warning; this reports it and names the features that overlap. Needs:
        an active sheet metal part. Changes: nothing in the end; the part is
        flattened to check it and left folded. Returns: `data` with
        `flat_extents_mm`, `flat_box_mm`, `overlaps`, `crossings` and
        `overlapping_features`.
        """
        _supports("check_flat_pattern")
        result = await adapter.check_flat_pattern()
        require_success(result, context="Failed to check the flat pattern")
        data = result.data or {}
        if data.get("overlaps"):
            names = ", ".join(data.get("overlapping_features") or []) or "its features"
            return _success(result, f"The flat pattern overlaps itself ({names})")
        return _success(result, "The flat pattern does not overlap itself")

    return 19
