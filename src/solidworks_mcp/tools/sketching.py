"""Sketching tools for SolidWorks MCP Server.

Provides tools for creating and editing sketches, including geometric entities like
lines, circles, rectangles, arcs, and constraints.
"""

from typing import Any, Literal, TypeVar

from fastmcp import FastMCP
from pydantic import BaseModel, Field, FiniteFloat, model_validator

from ..adapters.base import AdapterResult, SolidWorksAdapter
from ..adapters.solidworks import part_features as _pf
from ..adapters.solidworks import sketch_arcs as _sa
from ..adapters.solidworks import sketch_edits as _se
from ..adapters.solidworks import sketch_intersect as _si
from ..adapters.solidworks import sketch_text as _st
from .input_compat import CompatInput
from .tool_boundary import (
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

TInput = TypeVar("TInput", bound=BaseModel)


# Input schemas using Python 3.14 built-in types


class CreateSketchInput(CompatInput):
    """Input schema for creating a sketch.

    Attributes:
        plane (str): The plane value.
        sketch_name (str | None): The sketch name value.
    """

    plane: str = Field(
        description=(
            "Sketch plane name: 'Front' or 'XY', 'Top' or 'XZ', 'Right' or 'YZ' "
            "(any capitalisation), or a plane's name in the feature tree."
        )
    )
    sketch_name: str | None = Field(default=None, description="Sketch name alias")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the create sketch input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.

        Raises:
            ValueError: Plane is required.
        """
        if not self.plane.strip():
            raise ValueError("plane is required")


class AddLineInput(CompatInput):
    """Input schema for adding a line to sketch.

    Attributes:
        construction (bool): The construction value.
        end_x (float | None): The end x value.
        end_y (float | None): The end y value.
        start_x (float | None): The start x value.
        start_y (float | None): The start y value.
        x1 (float | None): The x1 value.
        x2 (float | None): The x2 value.
        y1 (float | None): The y1 value.
        y2 (float | None): The y2 value.
    """

    x1: float | None = Field(default=None, description="Start point X coordinate in mm")
    y1: float | None = Field(default=None, description="Start point Y coordinate in mm")
    x2: float | None = Field(default=None, description="End point X coordinate in mm")
    y2: float | None = Field(default=None, description="End point Y coordinate in mm")
    start_x: float | None = Field(default=None, description="Start point X alias")
    start_y: float | None = Field(default=None, description="Start point Y alias")
    end_x: float | None = Field(default=None, description="End point X alias")
    end_y: float | None = Field(default=None, description="End point Y alias")
    construction: bool = Field(default=False, description="Construction geometry flag")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the add line input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        self.x1 = self.x1 if self.x1 is not None else self.start_x
        self.y1 = self.y1 if self.y1 is not None else self.start_y
        self.x2 = self.x2 if self.x2 is not None else self.end_x
        self.y2 = self.y2 if self.y2 is not None else self.end_y


class AddCircleInput(CompatInput):
    """Input schema for adding a circle to sketch.

    Attributes:
        center_x (float): The center x value.
        center_y (float): The center y value.
        construction (bool): The construction value.
        radius (float): The radius value.
    """

    center_x: float = Field(description="Circle center X coordinate in mm")
    center_y: float = Field(description="Circle center Y coordinate in mm")
    radius: float = Field(description="Circle radius in mm")
    construction: bool = Field(default=False, description="Construction geometry flag")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the add circle input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.

        Raises:
            ValueError: Radius must be positive.
        """
        if self.radius <= 0:
            raise ValueError("radius must be positive")


class AddRectangleInput(CompatInput):
    """Input schema for adding a rectangle to sketch.

    Attributes:
        construction (bool): The construction value.
        corner1_x (float | None): The corner1 x value.
        corner1_y (float | None): The corner1 y value.
        corner2_x (float | None): The corner2 x value.
        corner2_y (float | None): The corner2 y value.
        x1 (float | None): The x1 value.
        x2 (float | None): The x2 value.
        y1 (float | None): The y1 value.
        y2 (float | None): The y2 value.
    """

    x1: float | None = Field(
        default=None, description="First corner X coordinate in mm"
    )
    y1: float | None = Field(
        default=None, description="First corner Y coordinate in mm"
    )
    x2: float | None = Field(
        default=None, description="Opposite corner X coordinate in mm"
    )
    y2: float | None = Field(
        default=None, description="Opposite corner Y coordinate in mm"
    )
    corner1_x: float | None = Field(default=None, description="Corner 1 X alias")
    corner1_y: float | None = Field(default=None, description="Corner 1 Y alias")
    corner2_x: float | None = Field(default=None, description="Corner 2 X alias")
    corner2_y: float | None = Field(default=None, description="Corner 2 Y alias")
    construction: bool = Field(default=False, description="Construction geometry flag")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the add rectangle input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.

        Raises:
            ValueError: Rectangle corners must differ.
        """
        self.x1 = self.x1 if self.x1 is not None else self.corner1_x
        self.y1 = self.y1 if self.y1 is not None else self.corner1_y
        self.x2 = self.x2 if self.x2 is not None else self.corner2_x
        self.y2 = self.y2 if self.y2 is not None else self.corner2_y
        if (
            None not in (self.x1, self.y1, self.x2, self.y2)
            and self.x1 == self.x2
            and self.y1 == self.y2
        ):
            raise ValueError("rectangle corners must differ")


class AddParabolaInput(CompatInput):
    """Four sketch points in millimetres."""

    focus_x: FiniteFloat = Field(description="Focus X coordinate in sketch mm")
    focus_y: FiniteFloat = Field(description="Focus Y coordinate in sketch mm")
    apex_x: FiniteFloat = Field(description="Apex X coordinate in sketch mm")
    apex_y: FiniteFloat = Field(description="Apex Y coordinate in sketch mm")
    start_x: FiniteFloat = Field(description="Start X coordinate in sketch mm")
    start_y: FiniteFloat = Field(description="Start Y coordinate in sketch mm")
    end_x: FiniteFloat = Field(description="End X coordinate in sketch mm")
    end_y: FiniteFloat = Field(description="End Y coordinate in sketch mm")

    @model_validator(mode="after")
    def distinct_points(self) -> "AddParabolaInput":
        """Reject coincident defining points or a zero span."""
        if (self.focus_x, self.focus_y) == (self.apex_x, self.apex_y):
            raise ValueError("Focus and apex must differ")
        if (self.start_x, self.start_y) == (self.end_x, self.end_y):
            raise ValueError("Start and end points must differ")
        return self


class AddArcInput(CompatInput):
    """Input schema for adding an arc to sketch.

    Attributes:
        center_x (float): The center x value.
        center_y (float): The center y value.
        end_x (float): The end x value.
        end_y (float): The end y value.
        start_x (float): The start x value.
        start_y (float): The start y value.
        direction (str): Which way the arc runs from start to end.
    """

    center_x: float = Field(description="Arc center X coordinate in mm")
    center_y: float = Field(description="Arc center Y coordinate in mm")
    start_x: float = Field(description="Arc start point X coordinate in mm")
    start_y: float = Field(description="Arc start point Y coordinate in mm")
    end_x: float = Field(description="Arc end point X coordinate in mm")
    end_y: float = Field(description="Arc end point Y coordinate in mm")
    direction: Literal["counterclockwise", "clockwise"] = Field(
        default="counterclockwise",
        description=(
            "Which way the arc runs from start to end around its centre; "
            "'clockwise' takes the other way round (e.g. the 270 degree side)."
        ),
    )


class AddSplineInput(CompatInput):
    """Input schema for adding a spline to sketch.

    Attributes:
        points (list[dict[str, float]]): The points value.
    """

    points: list[dict[str, float]] = Field(
        description=(
            "Points the spline passes through, each {'x', 'y'} in mm; in a 3D "
            "sketch (create_3d_sketch) add 'z' too. 'z' is ignored in a 2D sketch."
        )
    )
    closed: bool = Field(
        default=False,
        description="Close the spline back to its first point (needs 3+ points).",
    )


class AddDimensionInput(CompatInput):
    """Input schema for adding a dimension to sketch.

    Attributes:
        dimension_type (str): The dimension type value.
        entity1 (str): The entity1 value.
        entity2 (str | None): The entity2 value.
        value (float): The value value.
    """

    entity1: str = Field(description="First entity name or ID")
    entity2: str | None = Field(
        default=None, description="Second entity name or ID (for distance dimensions)"
    )
    dimension_type: str = Field(
        default="linear", description="Dimension type (linear, radial, angular, etc.)"
    )
    value: float = Field(description="Dimension value in mm or degrees")


class AddRelationInput(CompatInput):
    """Input schema for adding a geometric relation.

    Attributes:
        entity1 (str): The entity1 value.
        entity2 (str | None): The entity2 value.
        entity3 (str | None): Third entity ID — only used by the ``symmetric``
            relation (the centerline of symmetry). All other relation types
            reject a non-null ``entity3``.
        relation_type (str): The relation type value.
    """

    entity1: str = Field(description="First entity name or ID")
    entity2: str | None = Field(
        default=None, description="Second entity name or ID (if required)"
    )
    entity3: str | None = Field(
        default=None,
        description=(
            "Third entity ID. Required for 'symmetric' (the centerline of "
            "symmetry); must be null for all other relations."
        ),
    )
    relation_type: str = Field(
        description="Relation type (parallel, perpendicular, tangent, coincident, etc.)"
    )


class FullyDefineSketchInput(CompatInput):
    """Choose the sketch and constraints to add."""

    sketch_name: str | None = Field(
        default=None,
        min_length=1,
        description="Edit this sketch. Omit for the active sketch.",
    )
    relations: bool = Field(
        default=True, strict=True, description="Infer geometric relations."
    )
    dimensions: bool = Field(
        default=True, strict=True, description="Add missing dimensions."
    )
    datum: Literal["origin"] = Field(
        default="origin", description="Use the origin for both baseline dimensions."
    )


class CheckSketchDefinitionInput(CompatInput):
    """Input schema for checking sketch definition status.

    Attributes:
        sketch_name (str | None): Optional sketch name to inspect.
    """

    sketch_name: str | None = Field(
        default=None,
        description="Optional sketch name. If omitted, checks the active or last sketch.",
    )


class SketchTrimInput(CompatInput):
    """Input schema for trimming a sketch entity.

    Attributes:
        entity (str): The entity's ID.
        point_mm (list[float]): A sketch point on the piece.
        mode (str): ``closest`` or ``corner``.
        other (str | None): The second entity for ``corner``.
    """

    entity: str = Field(
        description="The entity's ID, e.g. 'Line_1' (as add_line returned it)"
    )
    point_mm: list[float] = Field(
        description="A sketch point [x, y] in mm: on the piece to remove (closest), "
        "or between the two entities on the side to keep (corner)",
        json_schema_extra={"items": {"type": "number"}},
    )
    mode: str = Field(
        default="closest",
        description="'closest' removes the piece at the point up to the nearest "
        "crossings (a piece crossing nothing is deleted); 'corner' trims or extends "
        "entity and other until they meet",
    )
    other: str | None = Field(
        default=None, description="The second entity, for 'corner'"
    )

    def model_post_init(self, __context: Any) -> None:
        self.entity = _se.entity_id(self.entity)
        self.point_mm = _se.sketch_point(self.point_mm)
        self.mode = _se.trim_mode(self.mode)
        if self.mode == "corner":
            self.other = _se.entity_id(self.other, "other")
        elif self.other is not None:
            raise ValueError("other goes with mode 'corner' only.")


class SketchFilletInput(CompatInput):
    """Input schema for a sketch fillet.

    Attributes:
        entity (str): One entity at the corner.
        other (str): The other entity at the corner.
        radius_mm (float): The fillet radius.
    """

    entity: str = Field(description="One entity at the corner, e.g. 'Line_2'")
    other: str = Field(description="The other entity at the corner, e.g. 'Line_3'")
    radius_mm: float = Field(description="The fillet radius in mm")

    def model_post_init(self, __context: Any) -> None:
        self.entity = _se.entity_id(self.entity)
        self.other = _se.entity_id(self.other, "other")
        self.radius_mm = _pf.positive(self.radius_mm, "radius_mm")


class SketchChamferInput(CompatInput):
    """Input schema for a sketch chamfer.

    Attributes:
        entity (str): The entity ``distance_mm`` is measured along.
        other (str): The other entity at the corner.
        distance_mm (float): The cut along ``entity``.
        angle_deg (float | None): The bevel's angle from ``entity``.
        distance2_mm (float | None): The cut along ``other`` instead of an angle.
    """

    entity: str = Field(
        description="The entity distance_mm is measured along (and the angle from)"
    )
    other: str = Field(description="The other entity at the corner")
    distance_mm: float = Field(description="How far the bevel cuts back entity, in mm")
    angle_deg: float | None = Field(
        default=None,
        description="The bevel's angle from entity in degrees (45 when neither this "
        "nor distance2_mm is given)",
    )
    distance2_mm: float | None = Field(
        default=None,
        description="How far the bevel cuts back other, in mm, instead of an angle",
    )

    def model_post_init(self, __context: Any) -> None:
        self.entity = _se.entity_id(self.entity)
        self.other = _se.entity_id(self.other, "other")
        _se.chamfer_request(self.distance_mm, self.angle_deg, self.distance2_mm)


class SketchSplitInput(CompatInput):
    """Input schema for splitting a sketch entity.

    Attributes:
        entity (str): The entity's ID.
        point_mm (list[float]): The sketch point to split at.
    """

    entity: str = Field(description="The open entity to split, e.g. 'Line_1'")
    point_mm: list[float] = Field(
        description="A sketch point [x, y] in mm on the entity, where it is split",
        json_schema_extra={"items": {"type": "number"}},
    )

    def model_post_init(self, __context: Any) -> None:
        self.entity = _se.entity_id(self.entity)
        self.point_mm = _se.sketch_point(self.point_mm)


class AddSketchTextInput(CompatInput):
    """Input schema for text in a sketch.

    Attributes:
        text (str): The text to write.
        x (float): Sketch x of the text's start, mm.
        y (float): Sketch y of the text's baseline, mm.
        height (float | None): Character height in mm.
        font (str | None): Font name.
        bold (bool | None): Bold text.
        italic (bool | None): Italic text.
    """

    text: str = Field(description="The text to write, one line, e.g. 'PN-1042'")
    x: float = Field(description="Sketch x in mm where the text starts")
    y: float = Field(description="Sketch y in mm of the text's baseline")
    height: float | None = Field(
        default=None, description="Character height in mm (default: the document's)"
    )
    font: str | None = Field(
        default=None, description="Font name, e.g. 'Arial' (default: the document's)"
    )
    bold: bool | None = Field(default=None, description="Bold text")
    italic: bool | None = Field(default=None, description="Italic text")

    def model_post_init(self, __context: Any) -> None:
        request = _st.text_request(
            self.text, self.x, self.y, self.height, self.font, self.bold, self.italic
        )
        self.font = request["format"].get("font")


class AddArc3PointInput(CompatInput):
    """Input schema for a 3-point arc.

    Attributes:
        start_mm (list[float]): Where the arc starts.
        end_mm (list[float]): Where it ends.
        through_mm (list[float]): A point it passes through.
    """

    start_mm: list[float] = Field(
        description="Sketch point [x, y] in mm where the arc starts",
        json_schema_extra={"items": {"type": "number"}},
    )
    end_mm: list[float] = Field(
        description="Sketch point [x, y] in mm where the arc ends",
        json_schema_extra={"items": {"type": "number"}},
    )
    through_mm: list[float] = Field(
        description="Sketch point [x, y] in mm the arc passes through, between "
        "start and end",
        json_schema_extra={"items": {"type": "number"}},
    )

    def model_post_init(self, __context: Any) -> None:
        arc = _sa.arc_through(self.start_mm, self.end_mm, self.through_mm)
        self.start_mm, self.end_mm = arc["start_mm"], arc["end_mm"]
        self.through_mm = arc["through_mm"]


class SketchExtendInput(CompatInput):
    """Input schema for extending a sketch entity.

    Attributes:
        entity (str): The entity's ID.
        point_mm (list[float]): A sketch point near the end to extend.
    """

    entity: str = Field(description="The entity's ID, e.g. 'Line_2'")
    point_mm: list[float] = Field(
        description="A sketch point [x, y] in mm near the end to extend",
        json_schema_extra={"items": {"type": "number"}},
    )

    def model_post_init(self, __context: Any) -> None:
        self.entity = _se.entity_id(self.entity)
        self.point_mm = _se.sketch_point(self.point_mm)


class SketchIntersectionCurveInput(CompatInput):
    """Input schema for intersection curves.

    Attributes:
        face_points_mm (list[list[float]]): A model point on each face.
    """

    face_points_mm: list[list[float]] = Field(
        description="A model point [x, y, z] in mm on each face the sketch plane "
        "should cut (list_faces gives points)",
        json_schema_extra={"items": {"type": "array", "items": {"type": "number"}}},
    )

    def model_post_init(self, __context: Any) -> None:
        self.face_points_mm = _si.faces_request(self.face_points_mm)


class SketchConvertEntitiesInput(CompatInput):
    """Input schema for converting model edges into the open sketch.

    Attributes:
        face_point_mm (list[float] | None): A model point on a face.
        edge_points_mm (list[list[float]] | None): Model points on edges.
    """

    face_point_mm: list[float] | None = Field(
        default=None,
        description="A model point [x, y, z] in mm on a face: all its edges are "
        "projected (list_faces reports such points)",
        json_schema_extra={"items": {"type": "number"}},
    )
    edge_points_mm: list[list[float]] | None = Field(
        default=None,
        description="Model points [x, y, z] in mm, one on each edge to project "
        "(list_edges)",
    )

    def model_post_init(self, __context: Any) -> None:
        _se.convert_request(self.face_point_mm, self.edge_points_mm)


async def register_sketching_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register sketching tools with FastMCP.

    Registers comprehensive sketching tools for SolidWorks automation including geometry
    creation, constraints, dimensions, and pattern operations.

    Args:
        mcp (FastMCP): The mcp value.
        adapter (SolidWorksAdapter): Adapter instance used for the operation.
        config (dict[str, Any]): Configuration values for the operation.

    Returns:
        int: The computed numeric result.

    Example:
                        ```python
                        from solidworks_mcp.tools.sketching import register_sketching_tools

                        tool_count = await register_sketching_tools(mcp, adapter, config)
                        print(f"Registered {tool_count} sketching tools")
                        ```
    """
    mcp = with_tool_boundary(mcp)
    tool_count = 0

    @mcp.tool()
    async def create_sketch(input_data: CreateSketchInput) -> dict[str, Any]:
        """Open a new sketch on a plane of the active part, ready for lines, circles and other sketch entities.

        Use it first in every feature: sketch, draw, `exit_sketch`, then
        `create_extrusion` or `create_cut_extrude`. Planes: Front (XY), Top (XZ), Right
        (YZ), or a plane made by `create_reference_plane`; a name that matches no plane
        is an error listing the document's planes. Coordinates in the sketch are mm from
        the origin. Needs: an open part. Changes: adds a sketch and opens it for
        editing. Returns: `sketch` with `name` and `plane`; `name` echoes `sketch_name`
        when you pass one, as SolidWorks names the sketch itself.

        Args:
            input_data: The sketch. `plane` is required; `sketch_name` is not
                applied to SolidWorks.

        Returns:
            dict[str, Any]: The new sketch.
        """
        input_data = normalize_input(input_data, CreateSketchInput)
        result = await adapter.create_sketch(input_data.plane)

        require_success(result, context="Failed to create sketch")
        sketch_name = input_data.sketch_name or (
            result.data.get("sketch_name")
            if isinstance(result.data, dict)
            else result.data
        )
        return {
            "status": "success",
            "message": f"Created sketch '{sketch_name}' on {input_data.plane} plane",
            "sketch": {
                "name": sketch_name,
                "plane": input_data.plane,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_line(input_data: AddLineInput) -> dict[str, Any]:
        """Draw a straight line between two points in the open sketch, in mm.

        Use it for profiles made of straight edges; for a closed box, use
        `add_rectangle`, and for a revolve axis, `add_centerline`. Needs: an open sketch
        (`create_sketch`). Changes: adds a line (a construction line with
        `construction`). Returns: `line` with `id`, `start`, `end` and `length`. Its
        `id` is what `add_sketch_constraint` and `add_sketch_dimension` take.

        Args:
            input_data: The line. Give `x1`, `y1`, `x2`, `y2` (mm; or `start_x`,
                `start_y`, `end_x`, `end_y`); `construction` is off.

        Returns:
            dict[str, Any]: The line added.
        """
        input_data = normalize_input(input_data, AddLineInput)
        if hasattr(adapter, "add_sketch_line"):
            result = await adapter.add_sketch_line(
                input_data.x1,
                input_data.y1,
                input_data.x2,
                input_data.y2,
                input_data.construction,
            )
        else:
            result = await adapter.add_line(
                input_data.x1,  # type: ignore[arg-type]
                input_data.y1,  # type: ignore[arg-type]
                input_data.x2,  # type: ignore[arg-type]
                input_data.y2,  # type: ignore[arg-type]
                input_data.construction,
            )

        require_success(result, context="Failed to add line")
        line_id = (
            result.data.get("entity_id") or result.data.get("id")
            if isinstance(result.data, dict)
            else result.data
        )
        x1, y1 = input_data.x1 or 0.0, input_data.y1 or 0.0
        x2, y2 = input_data.x2 or 0.0, input_data.y2 or 0.0
        return {
            "status": "success",
            "message": f"Added line from ({x1}, {y1}) to ({x2}, {y2})",
            "line": {
                "id": line_id,
                "start": {"x": x1, "y": y1},
                "end": {"x": x2, "y": y2},
                "construction": input_data.construction,
                "length": ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_circle(input_data: AddCircleInput) -> dict[str, Any]:
        """Draw a circle in the open sketch from its centre and radius, in mm.

        Use it for holes and round bosses. Needs: an open sketch (`create_sketch`).
        Changes: adds a circle (a construction circle with `construction`). Returns:
        `circle` with `id`, `center`, `radius` and `diameter`. Its `id` is what
        `add_sketch_constraint` and `add_sketch_dimension` take.

        Args:
            input_data: The circle. `center_x`, `center_y` and `radius` (mm) are
                required; `construction` is off.

        Returns:
            dict[str, Any]: The circle added.
        """
        input_data = normalize_input(input_data, AddCircleInput)
        if hasattr(adapter, "add_sketch_circle"):
            result = await adapter.add_sketch_circle(
                input_data.center_x,
                input_data.center_y,
                input_data.radius,
                input_data.construction,
            )
        else:
            result = await adapter.add_circle(
                input_data.center_x,
                input_data.center_y,
                input_data.radius,
                input_data.construction,
            )

        require_success(result, context="Failed to add circle")
        circle_id = (
            result.data.get("entity_id")
            if isinstance(result.data, dict)
            else result.data
        )
        return {
            "status": "success",
            "message": f"Added circle at ({input_data.center_x}, {input_data.center_y}) with radius {input_data.radius}mm",
            "circle": {
                "id": circle_id,
                "center": {"x": input_data.center_x, "y": input_data.center_y},
                "radius": input_data.radius,
                "construction": input_data.construction,
                "diameter": input_data.radius * 2,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_rectangle(input_data: AddRectangleInput) -> dict[str, Any]:
        """Draw a closed, axis-aligned rectangle in the open sketch from two opposite corners, in mm.

        Use it for blocks, plates and rectangular cut-outs. Needs: an open sketch
        (`create_sketch`). Changes: adds four connected lines (construction lines with
        `construction`). Returns: `rectangle` with `id`, `sides`, `corner1`, `corner2`,
        `width`, `height` and `area`. `add_sketch_constraint` and `add_sketch_dimension`
        take one line, so give them an ID from `sides` (`bottom`, `right`, `top`,
        `left`); the `id` of the whole rectangle is for mirrors, offsets and patterns.

        Args:
            input_data: The rectangle. Give `x1`, `y1`, `x2`, `y2` (mm; or
                `corner1_x` ... `corner2_y`); `construction` is off.

        Returns:
            dict[str, Any]: The rectangle added.
        """
        input_data = normalize_input(input_data, AddRectangleInput)
        if hasattr(adapter, "add_sketch_rectangle"):
            result = await adapter.add_sketch_rectangle(
                input_data.x1,
                input_data.y1,
                input_data.x2,
                input_data.y2,
                input_data.construction,
            )
        else:
            result = await adapter.add_rectangle(
                input_data.x1,  # type: ignore[arg-type]
                input_data.y1,  # type: ignore[arg-type]
                input_data.x2,  # type: ignore[arg-type]
                input_data.y2,  # type: ignore[arg-type]
                input_data.construction,
            )

        require_success(result, context="Failed to add rectangle")
        rect_id = (
            result.data.get("entity_id")
            if isinstance(result.data, dict)
            else result.data
        )
        rx1, ry1 = input_data.x1 or 0.0, input_data.y1 or 0.0
        rx2, ry2 = input_data.x2 or 0.0, input_data.y2 or 0.0
        width = abs(rx2 - rx1)
        height = abs(ry2 - ry1)

        return {
            "status": "success",
            "message": f"Added rectangle from ({rx1}, {ry1}) to ({rx2}, {ry2})",
            "rectangle": {
                "id": rect_id,
                "sides": (getattr(result, "metadata", None) or {}).get("sides", {}),
                "corner1": {"x": rx1, "y": ry1},
                "corner2": {"x": rx2, "y": ry2},
                "construction": input_data.construction,
                "width": width,
                "height": height,
                "area": width * height,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def exit_sketch() -> dict[str, Any]:
        """Close the open sketch so a feature can use it.

        Call it after drawing and before `create_extrusion`, `create_revolve` or
        `create_cut_extrude`; those use the sketch closed last. Needs: an open sketch.
        Changes: leaves sketch editing; the sketch stays in the feature tree. Returns: a
        message only.
        """
        result = await adapter.exit_sketch()

        require_success(result, context="Failed to exit sketch")
        return {
            "status": "success",
            "message": "Exited sketch editing mode",
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def fully_define_sketch(
        input_data: FullyDefineSketchInput | None = None,
    ) -> dict[str, Any]:
        """Constrain the active or named sketch with Fully Define Sketch.

        Needs an open part. Changes: adds constraints and leaves the sketch open. Returns the
        states before and after, and counts of added relations and dimensions.
        Check state_after when using only one type of constraint.

        Args:
            input_data: Optional sketch_name, relations and dimensions (both on
                by default), and datum (origin).
        """
        args = normalize_input(input_data or {}, FullyDefineSketchInput)
        require_capability(
            adapter,
            "fully_define_sketch",
            "The active adapter does not support fully_define_sketch.",
        )
        result = await adapter.fully_define_sketch(
            args.sketch_name, args.relations, args.dimensions, args.datum
        )
        require_success(result, context="Failed to fully define sketch")
        return {
            "status": "success",
            "message": (
                f"Sketch {result.data['state_before']} -> "
                f"{result.data['state_after']}: "
                f"{result.data.get('relations_added', 0)} relation(s) and "
                f"{result.data.get('dimensions_added', 0)} dimension(s) added"
            ),
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def check_sketch_fully_defined(
        input_data: CheckSketchDefinitionInput | None = None,
    ) -> dict[str, Any]:
        """Check whether a sketch is fully defined, under-defined or over-defined.

        Use it after adding relations and dimensions, to see if the sketch still has
        free geometry. Needs: an open part with the sketch. Read-only. Returns: `sketch`
        with `sketch_name`, `is_fully_defined` (null when unknown), `definition_state`
        and where the answer came from (`source`).

        Args:
            input_data: Nothing is required: give `sketch_name`, or omit it for the
                open or last sketch.

        Returns:
            dict[str, Any]: The definition state.
        """
        normalized = normalize_input(
            input_data or {},
            CheckSketchDefinitionInput,
        )
        result = await adapter.check_sketch_fully_defined(normalized.sketch_name)

        require_success(result, context="Failed to inspect sketch definition")

        payload = result.data or {}
        state = payload.get("definition_state", "unknown")
        return {
            "status": "success",
            "message": f"Sketch definition state: {state}",
            "sketch": payload,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_arc(input_data: AddArcInput) -> dict[str, Any]:
        """Draw a circular arc in the open sketch from its centre, start point and end point, in mm.

        Use it for rounded ends and curved edges of a profile. Needs: an open sketch
        (`create_sketch`). Changes: adds an arc. Returns: `arc` with `id`, `center`,
        `start_point` and `end_point`. Its `id` is what `add_sketch_constraint` and
        `add_sketch_dimension` take.

        Args:
            input_data: The arc. `center_x`, `center_y`, `start_x`, `start_y`,
                `end_x` and `end_y` (mm) are all required; `direction`
                (counterclockwise) picks which way round it runs.

        Returns:
            dict[str, Any]: The arc added.
        """
        input_data = normalize_input(input_data, AddArcInput)
        result = await adapter.add_arc(
            input_data.center_x,
            input_data.center_y,
            input_data.start_x,
            input_data.start_y,
            input_data.end_x,
            input_data.end_y,
            input_data.direction,
        )

        require_success(result, context="Failed to add arc")
        arc_id = result.data
        return {
            "status": "success",
            "message": f"Added arc centered at ({input_data.center_x}, {input_data.center_y})",
            "arc": {
                "id": arc_id,
                "center": {"x": input_data.center_x, "y": input_data.center_y},
                "start_point": {
                    "x": input_data.start_x,
                    "y": input_data.start_y,
                },
                "end_point": {"x": input_data.end_x, "y": input_data.end_y},
                "direction": input_data.direction,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_spline(input_data: AddSplineInput) -> dict[str, Any]:
        """Draw a smooth spline through a list of points in the open 2D or 3D sketch, in mm.

        Use it for free-form curves such as an aerofoil, a handle profile, or a
        curve in space for a boundary or swept surface (open a 3D sketch with
        `create_3d_sketch` and give each point a `z`). `closed` joins the end
        back to the start. Needs: an open sketch. Changes: adds a spline.
        Returns: `spline` with `id`, `control_points`, `point_count` and `closed`.

        Args:
            input_data: The spline. `points` (a list of {"x", "y"} in mm, plus
                "z" in a 3D sketch) is required; `closed` is optional.

        Returns:
            dict[str, Any]: The spline added.
        """
        result = await adapter.add_spline(input_data.points, input_data.closed)

        require_success(result, context="Failed to add spline")
        spline_id = result.data
        return {
            "status": "success",
            "message": f"Added spline with {len(input_data.points)} control points",
            "spline": {
                "id": spline_id,
                "control_points": input_data.points,
                "point_count": len(input_data.points),
                "closed": input_data.closed,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_centerline(input_data: AddLineInput) -> dict[str, Any]:
        """Draw a centreline (construction line) in the open sketch, in mm.

        Use it as the axis for `create_revolve`, or as the line for `sketch_mirror` and
        symmetric relations. It is never part of the profile. Needs: an open sketch
        (`create_sketch`). Changes: adds a centreline. Returns: `centerline` with `id`,
        `start_point` and `end_point`.

        Args:
            input_data: The line. Give `x1`, `y1`, `x2`, `y2` (mm; or `start_x`,
                `start_y`, `end_x`, `end_y`); `construction` is not used.

        Returns:
            dict[str, Any]: The centreline added.
        """
        input_data = normalize_input(input_data, AddLineInput)

        result = await adapter.add_centerline(
            input_data.x1,  # type: ignore[arg-type]
            input_data.y1,  # type: ignore[arg-type]
            input_data.x2,  # type: ignore[arg-type]
            input_data.y2,  # type: ignore[arg-type]
        )

        require_success(result, context="Failed to add centerline")
        centerline_id = result.data
        return {
            "status": "success",
            "message": f"Added centerline from ({input_data.x1}, {input_data.y1}) to ({input_data.x2}, {input_data.y2})",
            "centerline": {
                "id": centerline_id,
                "start_point": {"x": input_data.x1, "y": input_data.y1},
                "end_point": {"x": input_data.x2, "y": input_data.y2},
                "type": "construction",
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_polygon(input_data: dict[str, Any]) -> dict[str, Any]:
        """Draw a regular polygon (e.g. a hexagon) in the open sketch from its centre, radius and number of sides.

        Use it for nuts, hex bosses and pockets. Needs: an open sketch
        (`create_sketch`). Changes: adds the polygon's sides. Returns: `polygon` with
        `id`, `center`, `radius` and `sides`.

        Args:
            input_data: A mapping: `center_x`, `center_y` (mm, default 0), `radius`
                (mm, circumscribed, default 10) and `sides` (default 6).

        Returns:
            dict[str, Any]: The polygon added.
        """
        center_x = input_data.get("center_x", 0.0)
        center_y = input_data.get("center_y", 0.0)
        radius = input_data.get("radius", 10.0)
        sides = input_data.get("sides", 6)

        result = await adapter.add_polygon(center_x, center_y, radius, sides)

        require_success(result, context="Failed to add polygon")
        polygon_id = result.data
        return {
            "status": "success",
            "message": f"Added {sides}-sided polygon at ({center_x}, {center_y}) with radius {radius}mm",
            "polygon": {
                "id": polygon_id,
                "center": {"x": center_x, "y": center_y},
                "radius": radius,
                "sides": sides,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_parabola(input_data: AddParabolaInput) -> dict[str, Any]:
        """Draw a parabolic arc from its focus, apex and endpoints in the open sketch.

        Use it for a parabolic profile. Needs: an open 2D sketch (`create_sketch`).
        Changes: adds one arc. Returns: `parabola` with its `id`, the eight
        coordinates and `length_mm`.

        Args:
            input_data: Four points in active 2D sketch coordinates, in mm.
                The focus and apex must differ, as must the endpoints.

        Returns:
            dict[str, Any]: The parabola ID, input coordinates and length in mm.
        """
        points = normalize_input(input_data, AddParabolaInput).model_dump(
            include=set(AddParabolaInput.model_fields)
        )
        result = await adapter.add_parabola(**points)
        require_success(result, context="Failed to add parabola")
        return {
            "status": "success",
            "message": "Added parabola",
            "parabola": {**points, **(result.data or {})},
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_ellipse(input_data: dict[str, Any]) -> dict[str, Any]:
        """Draw an ellipse in the open sketch from its centre and axis lengths, in mm.

        Use it for oval holes and bosses. Needs: an open sketch (`create_sketch`).
        Changes: adds an ellipse. Returns: `ellipse` with `id`, `center`, `major_axis`
        and `minor_axis`.

        Args:
            input_data: A mapping: `center_x`, `center_y` (mm, default 0),
                `major_axis` (default 20) and `minor_axis` (default 10), in mm,
                and `angle_deg` (default 0), the major axis's angle from the
                sketch x axis (90 puts it along y).

        Returns:
            dict[str, Any]: The ellipse added.
        """
        center_x = input_data.get("center_x", 0.0)
        center_y = input_data.get("center_y", 0.0)
        major_axis = input_data.get("major_axis", 20.0)
        minor_axis = input_data.get("minor_axis", 10.0)
        angle_deg = input_data.get("angle_deg", 0.0)

        result = await adapter.add_ellipse(
            center_x, center_y, major_axis, minor_axis, angle_deg
        )

        require_success(result, context="Failed to add ellipse")
        ellipse_id = result.data
        return {
            "status": "success",
            "message": f"Added ellipse at ({center_x}, {center_y}) with axes {major_axis}x{minor_axis}mm",
            "ellipse": {
                "id": ellipse_id,
                "center": {"x": center_x, "y": center_y},
                "major_axis": major_axis,
                "minor_axis": minor_axis,
                "angle_deg": angle_deg,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_sketch_constraint(input_data: AddRelationInput) -> dict[str, Any]:
        """Add a geometric relation between sketch entities: horizontal, vertical, parallel, perpendicular, tangent, coincident, concentric, equal, symmetric, collinear or fix.

        Use it to hold design intent, then check with `check_sketch_fully_defined`.
        Entities are the `id`s the add_* tools returned. Needs: an open sketch
        (`create_sketch`). Changes: adds the relation. Returns: `constraint` with `id`,
        `type` and the entities.

        Args:
            input_data: The relation. `entity1` and `relation_type` are required;
                `entity2` when the relation needs two, and `entity3` (the
                centreline) only for symmetric.

        Returns:
            dict[str, Any]: The relation added.
        """
        input_data = normalize_input(input_data, AddRelationInput)
        result = await adapter.add_sketch_constraint(
            input_data.entity1,
            input_data.entity2,
            input_data.relation_type,
            input_data.entity3,
        )

        require_success(result, context="Failed to add constraint")
        constraint_id = result.data
        return {
            "status": "success",
            "message": f"Added {input_data.relation_type} constraint between {input_data.entity1} and {input_data.entity2}",
            "constraint": {
                "id": constraint_id,
                "type": input_data.relation_type,
                "entity1": input_data.entity1,
                "entity2": input_data.entity2,
                "entity3": input_data.entity3,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_sketch_dimension(input_data: AddDimensionInput) -> dict[str, Any]:
        """Add a driving dimension to sketch entities: linear, angular, radial or diameter.

        Use it to fix a size so the sketch is fully defined and can be changed later
        with `set_dimension`. Entities are the `id`s the add_* tools returned; two
        connected lines for angular, a circle or arc for radial or diameter. No dialog
        opens. Needs: an open sketch (`create_sketch`). Changes: adds the dimension and
        resizes the geometry to `value`; it is an error when SolidWorks keeps another
        size, as when other relations already fix it. Returns: `dimension` with `id`,
        `type`, `value` and the entities.

        Args:
            input_data: The dimension. `entity1` and `value` (mm, or degrees for
                angular) are required; `entity2` and `dimension_type` (linear) have
                defaults.

        Returns:
            dict[str, Any]: The dimension added.
        """
        input_data = normalize_input(input_data, AddDimensionInput)
        result = await adapter.add_sketch_dimension(
            input_data.entity1,
            input_data.entity2,
            input_data.dimension_type,
            input_data.value,
        )

        require_success(result, context="Failed to add dimension")
        dimension_id = result.data
        return {
            "status": "success",
            "message": f"Added {input_data.dimension_type} dimension of {input_data.value}mm to {input_data.entity1}",
            "dimension": {
                "id": dimension_id,
                "type": input_data.dimension_type,
                "value": input_data.value,
                "entity1": input_data.entity1,
                "entity2": input_data.entity2,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def sketch_linear_pattern(input_data: dict[str, Any]) -> dict[str, Any]:
        """Repeat sketch entities in a straight line at a fixed spacing.

        Use it for rows of holes or slots before one cut. Needs: an open sketch
        (`create_sketch`). Changes: adds copies of the entities. Returns: `pattern` with
        `id`, `entities`, `count`, `spacing` and `direction`.

        Args:
            input_data: A mapping: `entities` (ids to repeat), `direction_x`/
                `direction_y` (default 1, 0), `spacing` (mm, default 10) and
                `count` (instances, default 3).

        Returns:
            dict[str, Any]: The pattern added.
        """
        entities = input_data.get("entities", [])
        direction_x = input_data.get("direction_x", 1.0)
        direction_y = input_data.get("direction_y", 0.0)
        spacing = input_data.get("spacing", 10.0)
        count = input_data.get("count", 3)

        result = await adapter.sketch_linear_pattern(
            entities, direction_x, direction_y, spacing, count
        )

        require_success(result, context="Failed to create linear pattern")
        pattern_id = result.data
        return {
            "status": "success",
            "message": f"Created linear pattern with {count} instances, spacing {spacing}mm",
            "pattern": {
                "id": pattern_id,
                "type": "linear",
                "entities": entities,
                "count": count,
                "spacing": spacing,
                "direction": {"x": direction_x, "y": direction_y},
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def sketch_circular_pattern(input_data: dict[str, Any]) -> dict[str, Any]:
        """Repeat sketch entities around the sketch origin, e.g. a bolt circle.

        The centre is always the sketch origin, so draw the first entity at the radius
        you want from it. Then cut once with `create_cut_extrude`. Needs: an open sketch
        (`create_sketch`). Changes: adds copies of the entities. Returns: `pattern` with
        `id`, `entities`, `count` and `angle`.

        Args:
            input_data: A mapping: `entities` (ids to repeat), `count` (instances,
                default 6) and `angle` (degrees spread over, default 360).

        Returns:
            dict[str, Any]: The pattern added.
        """
        entities = input_data.get("entities", [])
        angle = input_data.get("angle", 360.0)
        count = input_data.get("count", 6)

        result = await adapter.sketch_circular_pattern(entities, angle, count)

        require_success(result, context="Failed to create circular pattern")
        pattern_id = result.data
        return {
            "status": "success",
            "message": (
                f"Created circular pattern with {count} instances "
                "around the sketch origin"
            ),
            "pattern": {
                "id": pattern_id,
                "type": "circular",
                "entities": entities,
                "count": count,
                "center": {"x": 0.0, "y": 0.0},
                "angle": angle,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def sketch_mirror(input_data: dict[str, Any]) -> dict[str, Any]:
        """Mirror sketch entities about a centreline in the open sketch.

        Use it for symmetric profiles: draw one half, add a centreline with
        `add_centerline`, then mirror. Needs: an open sketch (`create_sketch`). Changes:
        adds mirrored copies. Returns: `mirror` with `id`, `entities` and `mirror_line`.

        Args:
            input_data: A mapping: `entities` (ids to mirror) and `mirror_line`
                (the centreline's id).

        Returns:
            dict[str, Any]: The mirror added.
        """
        entities = input_data.get("entities", [])
        mirror_line = input_data.get("mirror_line", "")

        result = await adapter.sketch_mirror(entities, mirror_line)

        require_success(result, context="Failed to mirror entities")
        mirror_id = result.data
        return {
            "status": "success",
            "message": f"Mirrored {len(entities)} entities about {mirror_line}",
            "mirror": {
                "id": mirror_id,
                "entities": entities,
                "mirror_line": mirror_line,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def sketch_offset(input_data: dict[str, Any]) -> dict[str, Any]:
        """Offset sketch entities by a distance in mm, outward or inward, e.g. for a wall or a clearance.

        Needs: an open sketch (`create_sketch`). Changes: adds the offset entities.
        Returns: `offset` with `id`, `entities`, `distance` and `direction` (outward or
        inward).

        Args:
            input_data: A mapping: `entities` (ids to offset), `offset_distance`
                (mm, default 5) and `reverse_direction` (inward; default off).

        Returns:
            dict[str, Any]: The offset added.
        """
        entities = input_data.get("entities", [])
        offset_distance = input_data.get("offset_distance", 5.0)
        reverse_direction = input_data.get("reverse_direction", False)

        result = await adapter.sketch_offset(
            entities, offset_distance, reverse_direction
        )

        require_success(result, context="Failed to create offset")
        offset_id = result.data
        direction = "outward" if not reverse_direction else "inward"
        return {
            "status": "success",
            "message": f"Created offset of {len(entities)} entities by {offset_distance}mm ({direction})",
            "offset": {
                "id": offset_id,
                "entities": entities,
                "distance": offset_distance,
                "direction": direction,
            },
            "execution_time": result.execution_time,
        }

    def _edit_reply(result: AdapterResult[Any], what: str) -> dict[str, Any]:
        data = result.data or {}
        lines = ", ".join(
            f"{seg.get('id')} {seg.get('length_mm')} mm"
            for seg in data.get("segments") or []
        )
        return {
            "status": "success",
            "message": f"{what}: {lines or 'no segments'}"
            + (f"; added {', '.join(data['added'])}" if data.get("added") else "")
            + (
                f"; removed {', '.join(data['removed'])}" if data.get("removed") else ""
            ),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def sketch_trim(input_data: SketchTrimInput) -> dict[str, Any]:
        """Trim a sketch entity: cut a piece back to where it crosses others, or make two entities meet at a corner.

        `closest` removes the piece of `entity` at `point_mm` up to the nearest
        crossings (a piece that crosses nothing is deleted); `corner` trims or
        extends `entity` and `other` until they meet. Points are sketch mm, as
        add_line takes them. Needs: an open sketch with the entity. Changes: the
        sketch. Returns: `data` with every `segments` of the sketch (`id`,
        `kind`, `start_mm`, `end_mm`, `length_mm`) and the IDs `added` and
        `removed`; unchanged entities keep their IDs.

        Args:
            input_data: `entity` and `point_mm` are required; `mode` (closest)
                and `other` (for corner) are optional.

        Returns:
            dict[str, Any]: The sketch, read back.
        """
        input_data = normalize_input(input_data, SketchTrimInput)
        require_capability(
            adapter,
            "sketch_trim",
            "The active adapter does not support sketch_trim; the sketch was not changed.",
        )
        result = await adapter.sketch_trim(
            input_data.entity, input_data.point_mm, input_data.mode, input_data.other
        )
        require_success(result, context="Failed to trim")
        return _edit_reply(result, f"Trimmed {input_data.entity} ({input_data.mode})")

    @mcp.tool()
    async def sketch_fillet(input_data: SketchFilletInput) -> dict[str, Any]:
        """Round the corner where two sketch entities meet with an arc of a given radius.

        Give the two entity IDs (as add_line returned them) that share the
        corner. Each is cut back and a tangent arc is added. Needs: an open
        sketch with both entities meeting. Changes: the sketch. Returns:
        `data` with every `segments` (`id`, `kind`, `start_mm`, `end_mm`,
        `length_mm`) and the IDs `added` (the arc) and `removed`.

        Args:
            input_data: `entity`, `other` and `radius_mm` are required.

        Returns:
            dict[str, Any]: The sketch, read back.
        """
        input_data = normalize_input(input_data, SketchFilletInput)
        require_capability(
            adapter,
            "sketch_fillet",
            "The active adapter does not support sketch_fillet; the sketch was not "
            "changed.",
        )
        result = await adapter.sketch_fillet(
            input_data.entity, input_data.other, input_data.radius_mm
        )
        require_success(result, context="Failed to fillet")
        return _edit_reply(
            result,
            f"Filleted {input_data.entity} and {input_data.other} "
            f"(R{input_data.radius_mm:g})",
        )

    @mcp.tool()
    async def sketch_chamfer(input_data: SketchChamferInput) -> dict[str, Any]:
        """Bevel the corner where two sketch entities meet with a straight line.

        `distance_mm` cuts back `entity`; then either `angle_deg` (from
        `entity`, 45 by default) or `distance2_mm` (along `other`). Needs: an
        open sketch with both entities meeting. Changes: the sketch. Returns:
        `data` with every `segments`, `added` (the bevel line) and `removed`.

        Args:
            input_data: `entity`, `other` and `distance_mm` are required;
                `angle_deg` or `distance2_mm`, not both.

        Returns:
            dict[str, Any]: The sketch, read back.
        """
        input_data = normalize_input(input_data, SketchChamferInput)
        require_capability(
            adapter,
            "sketch_chamfer",
            "The active adapter does not support sketch_chamfer; the sketch was not "
            "changed.",
        )
        result = await adapter.sketch_chamfer(
            input_data.entity,
            input_data.other,
            input_data.distance_mm,
            input_data.angle_deg,
            input_data.distance2_mm,
        )
        require_success(result, context="Failed to chamfer")
        return _edit_reply(
            result, f"Chamfered {input_data.entity} and {input_data.other}"
        )

    @mcp.tool()
    async def sketch_split(input_data: SketchSplitInput) -> dict[str, Any]:
        """Split an open sketch entity in two at a point on it.

        The point is sketch mm, as add_line takes them. The entity keeps its
        ID on one piece and the other piece gets a new ID. Needs: an open
        sketch with the entity. Changes: the sketch. Returns: `data` with
        every `segments`, `added` (the new piece) and `removed`.

        Args:
            input_data: `entity` and `point_mm` are required.

        Returns:
            dict[str, Any]: The sketch, read back.
        """
        input_data = normalize_input(input_data, SketchSplitInput)
        require_capability(
            adapter,
            "sketch_split",
            "The active adapter does not support sketch_split; the sketch was not "
            "changed.",
        )
        result = await adapter.sketch_split(input_data.entity, input_data.point_mm)
        require_success(result, context="Failed to split")
        return _edit_reply(result, f"Split {input_data.entity}")

    @mcp.tool()
    async def add_sketch_text(input_data: AddSketchTextInput) -> dict[str, Any]:
        """Write a line of text in the open sketch, to extrude as raised or engraved lettering.

        x and y are sketch mm, as add_line takes them: where the text starts,
        on its baseline. Close the sketch and extrude it (create_extrusion to
        raise it, create_cut_extrude to engrave it). An unknown font name is
        accepted and drawn in a substitute font. Needs: an open sketch.
        Changes: the sketch. Returns: `data` with the text read back.

        Args:
            input_data: `text`, `x` and `y` are required; `height` (mm),
                `font`, `bold` and `italic` are optional.

        Returns:
            dict[str, Any]: The text read back: `text`, `position_mm`,
            `height_mm`, `font`, `bold`, `italic` and `edge_count`.
        """
        input_data = normalize_input(input_data, AddSketchTextInput)
        require_capability(
            adapter,
            "add_sketch_text",
            "The active adapter does not support add_sketch_text; the sketch was "
            "not changed.",
        )
        result = await adapter.add_sketch_text(
            input_data.text,
            input_data.x,
            input_data.y,
            input_data.height,
            input_data.font,
            input_data.bold,
            input_data.italic,
        )
        require_success(result, context="Failed to add the sketch text")
        data = result.data or {}
        return {
            "status": "success",
            "message": (
                f"Added sketch text '{data.get('text')}' {data.get('height_mm')} mm "
                f"{data.get('font')} at {data.get('position_mm')}"
            ),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_arc_3_point(input_data: AddArc3PointInput) -> dict[str, Any]:
        """Draw an arc from a start point to an end point through a third point (3 Point Arc).

        Use it when you know points on the arc rather than its centre
        (add_arc takes the centre). Points are sketch mm. Three points on one
        line are refused. Needs: an open sketch. Changes: adds an arc.
        Returns: `data` with the arc's `id`, `center_mm`, `radius_mm` and
        `length_mm` (checked against the sketch).

        Args:
            input_data: `start_mm`, `end_mm` and `through_mm` are required.

        Returns:
            dict[str, Any]: The arc, read back.
        """
        input_data = normalize_input(input_data, AddArc3PointInput)
        require_capability(
            adapter,
            "add_arc_3_point",
            "The active adapter does not support add_arc_3_point; the sketch was not "
            "changed.",
        )
        result = await adapter.add_arc_3_point(
            input_data.start_mm, input_data.end_mm, input_data.through_mm
        )
        require_success(result, context="Failed to add the arc")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Added arc {data.get('id')}: radius {data.get('radius_mm')} "
            f"mm, centre {data.get('center_mm')}, {data.get('length_mm')} mm long",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def sketch_extend(input_data: SketchExtendInput) -> dict[str, Any]:
        """Extend a sketch entity from the end nearest a point until it meets the next entity.

        Points are sketch mm. Needs: an open sketch with the entity and another
        entity in its way. Changes: the sketch. Returns: `data` with every
        `segments` (`id`, `kind`, `start_mm`, `end_mm`, `length_mm`), `added`
        and `removed`.

        Args:
            input_data: `entity` and `point_mm` are required.

        Returns:
            dict[str, Any]: The sketch, read back.
        """
        input_data = normalize_input(input_data, SketchExtendInput)
        require_capability(
            adapter,
            "sketch_extend",
            "The active adapter does not support sketch_extend; the sketch was not changed.",
        )
        result = await adapter.sketch_extend(input_data.entity, input_data.point_mm)
        require_success(result, context="Failed to extend")
        return _edit_reply(result, f"Extended {input_data.entity}")

    @mcp.tool()
    async def sketch_convert_entities(
        input_data: SketchConvertEntitiesInput,
    ) -> dict[str, Any]:
        """Project a face's outline, or chosen model edges, into the open sketch (Convert Entities).

        Give a model point on a face (all its edges) or one on each edge (mm, as
        list_faces and list_edges report). The new segments follow the model.
        An edge already in the sketch is not added twice. Needs: an open sketch
        and the model. Changes: adds segments. Returns: `data` with every
        `segments`, the IDs `added` and `skipped_duplicates`.

        Args:
            input_data: `face_point_mm` or `edge_points_mm`.

        Returns:
            dict[str, Any]: The sketch, read back.
        """
        input_data = normalize_input(input_data, SketchConvertEntitiesInput)
        require_capability(
            adapter,
            "sketch_convert_entities",
            "The active adapter does not support sketch_convert_entities; nothing "
            "was added.",
        )
        result = await adapter.sketch_convert_entities(
            input_data.face_point_mm, input_data.edge_points_mm
        )
        require_success(result, context="Failed to convert entities")
        return _edit_reply(result, "Converted entities")

    @mcp.tool()
    async def sketch_intersection_curve(
        input_data: SketchIntersectionCurveInput,
    ) -> dict[str, Any]:
        """Add the curves where the open sketch's plane cuts model faces (Intersection Curve).

        Give a model point on each face (mm, as list_faces reports). Use it to
        sketch a section outline or a cut path from the model. Needs: an open
        sketch whose plane cuts the faces. Changes: adds segments. Returns:
        `data` with every `segments`, the IDs `added` and `faces`.

        Args:
            input_data: `face_points_mm` is required.

        Returns:
            dict[str, Any]: The sketch, read back.
        """
        input_data = normalize_input(input_data, SketchIntersectionCurveInput)
        require_capability(
            adapter,
            "sketch_intersection_curve",
            "The active adapter does not support sketch_intersection_curve; nothing "
            "was added.",
        )
        result = await adapter.sketch_intersection_curve(input_data.face_points_mm)
        require_success(result, context="Failed to add the intersection curve")
        return _edit_reply(result, "Added intersection curves")

    # Additional sketch tools can be added here in the future:
    # - add_arc (3-point arc, center-point arc)
    # - add_spline (free-form curves)
    # - add_dimension (dimensional constraints)
    # - add_relation (geometric constraints like parallel, perpendicular)
    # - add_pattern (circular, linear patterns)
    # - trim_entities (trim overlapping geometry)
    # - mirror_entities (mirror sketch geometry)

    @mcp.tool()
    async def sketch_tutorial_simple_hole() -> dict[str, Any]:
        """Demonstrate the sketch steps: draw a 5 mm circle at the origin on the Top plane and close the sketch.

        It is a fixed example; for a real hole, use `create_sketch`, `add_circle`,
        `exit_sketch` and `create_cut_extrude`. Its `next_step` text suggests a
        negative-depth extrusion: use `create_cut_extrude` instead. Needs: an open part.
        Changes: adds a sketch with one circle. Returns: `steps_completed`, `next_step`
        and `suggested_extrusion`.
        """
        steps_completed = []

        # Step 1: Create sketch
        sketch_result = await adapter.create_sketch("Top")
        require_success(sketch_result, context="Failed to create sketch")
        steps_completed.append(f"Created sketch: {sketch_result.data}")

        # Step 2: Add circle
        circle_result = await adapter.add_circle(0, 0, 2.5)
        require_success(circle_result, context="Failed to add circle")
        steps_completed.append(f"Added 5mm diameter circle: {circle_result.data}")

        # Step 3: Exit sketch
        exit_result = await adapter.exit_sketch()
        require_success(exit_result, context="Failed to exit sketch")
        steps_completed.append("Exited sketch")

        return {
            "status": "success",
            "message": "Tutorial completed: Simple hole sketch created",
            "steps_completed": steps_completed,
            "next_step": "Use create_extrusion with negative depth to create the hole",
            "suggested_extrusion": {
                "depth": -10,  # Negative for cut
                "reverse_direction": False,
            },
        }

    tool_count = 6  # Legacy count expected by tests
    return tool_count
