"""Surfacing tools: surfaces from sketches and curves, 3D curves, surface bodies.

Inputs are in millimetres and degrees. Sketches, curves and surfaces are
named as the feature tree shows them ('Sketch1', '3DSketch2', 'Curve1');
faces and edges are picked by a point on them, in mm. Every tool reports
the feature it built and each surface body's area, measured after the
build, because SOLIDWORKS returns nothing from several of these calls.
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

_POINT = "[x, y, z] in mm, in the part's coordinates"
_SKETCH = "Sketch or curve name as the tree shows it, e.g. 'Sketch1' or '3DSketch2'."


class CreateExtrudedSurfaceInput(CompatInput):
    """Input schema for an extruded surface."""

    sketch_name: str = Field(description=f"The sketch to extrude. {_SKETCH}")
    depth_mm: float = Field(
        gt=0, description="Depth in mm (the total depth when mid_plane)."
    )
    end_condition: Literal["blind", "mid_plane"] = Field(
        default="blind",
        description="'blind' (one way, depth_mm) or 'mid_plane' (depth_mm split evenly).",
    )
    reverse: bool = Field(
        default=False, description="Extrude the other way from the sketch plane."
    )
    depth2_mm: float | None = Field(
        default=None,
        gt=0,
        description="Also extrude this far the opposite way (blind only).",
    )
    cap_ends: bool = Field(
        default=False,
        description="Close the ends with flat faces (a closed sketch only).",
    )


class CreateRevolvedSurfaceInput(CompatInput):
    """Input schema for a revolved surface."""

    sketch_name: str = Field(
        description=f"The sketch to revolve; it needs a centerline as the axis. {_SKETCH}"
    )
    angle_deg: float = Field(
        default=360.0, gt=0, le=360, description="Revolve angle in degrees."
    )
    reverse: bool = Field(default=False, description="Revolve the other way.")
    mid_plane: bool = Field(
        default=False, description="Split the angle evenly about the sketch plane."
    )


class CreatePlanarSurfaceInput(CompatInput):
    """Input schema for a planar surface."""

    sketch_name: str | None = Field(
        default=None,
        description=f"A closed sketch to fill. {_SKETCH} Give this or edge_points_mm.",
    )
    edge_points_mm: list[list[float]] | None = Field(
        default=None,
        description=f"Points on edges that close a flat loop, each {_POINT}.",
    )


class CreateSweptSurfaceInput(CompatInput):
    """Input schema for a swept surface."""

    profile: str = Field(description=f"The profile sketch (open or closed). {_SKETCH}")
    path: str = Field(description=f"The path: a sketch, helix or curve. {_SKETCH}")


class CreateLoftedSurfaceInput(CompatInput):
    """Input schema for a lofted surface."""

    profiles: list[str] = Field(
        min_length=2, description=f"Two or more profiles, in loft order. {_SKETCH}"
    )
    guide_curves: list[str] | None = Field(
        default=None, description="Optional guide curves (sketches or curves)."
    )
    closed: bool = Field(
        default=False, description="Close the loft from the last profile to the first."
    )


class CreateBoundarySurfaceInput(CompatInput):
    """Input schema for a boundary surface."""

    direction1: list[str] = Field(
        min_length=1,
        description=f"Curves in direction 1, in order. {_SKETCH}",
    )
    direction2: list[str] | None = Field(
        default=None,
        description="Curves in direction 2 that cross direction 1, in order.",
    )


class CreateCurveThroughPointsInput(CompatInput):
    """Input schema for a curve through XYZ points."""

    points_mm: list[list[float]] = Field(
        min_length=2, description=f"The points the curve passes through, each {_POINT}."
    )
    closed: bool = Field(
        default=False, description="Join the last point back to the first."
    )


class CreateProjectedCurveInput(CompatInput):
    """Input schema for a projected curve."""

    sketch_name: str = Field(description=f"The sketch to project. {_SKETCH}")
    onto_sketch: str | None = Field(
        default=None,
        description="Sketch on sketch: the second sketch, on a crossing plane.",
    )
    face_points_mm: list[list[float]] | None = Field(
        default=None,
        description=f"Sketch on faces: a point on each face, {_POINT}.",
    )
    reverse: bool = Field(
        default=False, description="Project the other way (sketch on faces)."
    )


class CreateCompositeCurveInput(CompatInput):
    """Input schema for a composite curve."""

    sketch_names: list[str] | None = Field(
        default=None, description=f"Sketches whose segments join the curve. {_SKETCH}"
    )
    edge_points_mm: list[list[float]] | None = Field(
        default=None, description=f"A point on each model edge to add, {_POINT}."
    )


class CreateHelixInput(CompatInput):
    """Input schema for a helix."""

    sketch_name: str = Field(
        description=f"A sketch holding one circle (the helix's base). {_SKETCH}"
    )
    defined_by: Literal[
        "pitch_and_revolutions", "height_and_revolutions", "height_and_pitch"
    ] = Field(
        default="pitch_and_revolutions",
        description="Which two sizes you give; the third is worked out.",
    )
    height_mm: float | None = Field(default=None, gt=0, description="Height in mm.")
    pitch_mm: float | None = Field(
        default=None, gt=0, description="Rise per revolution in mm."
    )
    revolutions: float | None = Field(
        default=None, gt=0, description="Number of turns."
    )
    clockwise: bool = Field(default=False, description="Turn clockwise.")
    reverse: bool = Field(
        default=False, description="Grow the other way from the sketch plane."
    )
    start_angle_deg: float = Field(
        default=0.0, description="Where on the circle the helix starts, in degrees."
    )


class ListSurfaceBodiesInput(CompatInput):
    """Input schema for listing surface bodies (nothing to give)."""


def _success(result: AdapterResult[Any], message: str) -> dict[str, Any]:
    return {
        "status": "success",
        "message": message,
        "data": result.data,
        "execution_time": result.execution_time,
    }


def _built(result: AdapterResult[Any]) -> str:
    data = result.data or {}
    new = data.get("new_surface_bodies") or []
    area = f", {new[-1]['area_mm2']} mm²" if new else ""
    return f"Built {data.get('feature')}{area}"


async def register_surfacing_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register surfacing tools with FastMCP.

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
    async def create_extruded_surface(
        input_data: CreateExtrudedSurfaceInput,
    ) -> dict[str, Any]:
        """Extrude a sketch as a surface (Insert > Surface > Extrude); the sketch may be open.

        One way (`blind`), split about the sketch plane (`mid_plane`), or both
        ways with `depth2_mm`. Needs: an active part, the sketch closed with
        `exit_sketch`. Changes: adds a Surface-Extrude feature and a surface
        body. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `sketch_name` and `depth_mm` are required.
        """
        input_data = normalize_input(input_data, CreateExtrudedSurfaceInput)
        _supports("create_extruded_surface")
        result = await adapter.create_extruded_surface(
            input_data.sketch_name,
            input_data.depth_mm,
            input_data.end_condition,
            input_data.reverse,
            input_data.depth2_mm,
            input_data.cap_ends,
        )
        require_success(result, context="Failed to extrude the surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_revolved_surface(
        input_data: CreateRevolvedSurfaceInput,
    ) -> dict[str, Any]:
        """Revolve a sketch about its centerline as a surface (Insert > Surface > Revolve).

        The sketch may be open (a profile line revolves into a shell). Draw
        the axis with `add_centerline`. Needs: an active part, the sketch
        closed. Changes: adds a Surface-Revolve feature and a surface body.
        Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `sketch_name` is required; `angle_deg` defaults to 360.
        """
        input_data = normalize_input(input_data, CreateRevolvedSurfaceInput)
        _supports("create_revolved_surface")
        result = await adapter.create_revolved_surface(
            input_data.sketch_name,
            input_data.angle_deg,
            input_data.reverse,
            input_data.mid_plane,
        )
        require_success(result, context="Failed to revolve the surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_planar_surface(
        input_data: CreatePlanarSurfaceInput,
    ) -> dict[str, Any]:
        """Fill a closed flat sketch, or a closed flat loop of model edges, with a planar surface.

        Use it to cap an open end before knitting into a solid. Edges are
        picked by a point on each (see `list_faces` for coordinates). Needs:
        an active part. Changes: adds a Surface-Plane feature and a surface
        body. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: give `sketch_name` or `edge_points_mm`.
        """
        input_data = normalize_input(input_data, CreatePlanarSurfaceInput)
        _supports("create_planar_surface")
        result = await adapter.create_planar_surface(
            input_data.sketch_name, input_data.edge_points_mm
        )
        require_success(result, context="Failed to build the planar surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_swept_surface(
        input_data: CreateSweptSurfaceInput,
    ) -> dict[str, Any]:
        """Sweep a profile sketch along a path as a surface (Insert > Surface > Sweep).

        The profile may be open; the path is a sketch, a helix
        (`create_helix`) or a curve (`create_curve_through_points`). The
        profile must meet the path at its start. Needs: an active part, both
        closed with `exit_sketch`. Changes: adds a Surface-Sweep feature and
        a surface body. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `profile` and `path` are required.
        """
        input_data = normalize_input(input_data, CreateSweptSurfaceInput)
        _supports("create_swept_surface")
        result = await adapter.create_swept_surface(input_data.profile, input_data.path)
        require_success(result, context="Failed to sweep the surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_lofted_surface(
        input_data: CreateLoftedSurfaceInput,
    ) -> dict[str, Any]:
        """Loft a surface through two or more profiles in order (Insert > Surface > Loft).

        Profiles may be open curves (2D or 3D sketches, curves); guide curves
        steer the shape between them. For curves in two directions use
        `create_boundary_surface`. Needs: an active part. Changes: adds a
        Surface-Loft feature and a surface body. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `profiles` (2 or more) is required.
        """
        input_data = normalize_input(input_data, CreateLoftedSurfaceInput)
        _supports("create_lofted_surface")
        result = await adapter.create_lofted_surface(
            input_data.profiles, input_data.guide_curves, input_data.closed
        )
        require_success(result, context="Failed to loft the surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_boundary_surface(
        input_data: CreateBoundarySurfaceInput,
    ) -> dict[str, Any]:
        """Build a boundary surface between curves in one or two directions (Insert > Surface > Boundary Surface).

        Direction 1 curves run one way (e.g. two splines side by side);
        direction 2 curves cross them. Curves are sketches (a 3D sketch with
        `add_spline`), curves or composite curves. Needs: an active part.
        Changes: adds a Boundary-Surface feature and a surface body.
        Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `direction1` is required; two curves in all.
        """
        input_data = normalize_input(input_data, CreateBoundarySurfaceInput)
        _supports("create_boundary_surface")
        result = await adapter.create_boundary_surface(
            input_data.direction1, input_data.direction2
        )
        require_success(result, context="Failed to build the boundary surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_curve_through_points(
        input_data: CreateCurveThroughPointsInput,
    ) -> dict[str, Any]:
        """Build a 3D curve through XYZ points (Insert > Curve > Curve Through XYZ Points).

        Use it for a path or a boundary curve given as a table of points. For
        a curve inside a sketch use `add_spline` in a 3D sketch instead.
        Needs: an active part. Changes: adds a Curve feature (no body).
        Returns: `data` with `feature` (e.g. 'Curve1') and `feature_type`.

        Args:
            input_data: `points_mm` (2 or more) is required.
        """
        input_data = normalize_input(input_data, CreateCurveThroughPointsInput)
        _supports("create_curve_through_points")
        result = await adapter.create_curve_through_points(
            input_data.points_mm, input_data.closed
        )
        require_success(result, context="Failed to build the curve")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_projected_curve(
        input_data: CreateProjectedCurveInput,
    ) -> dict[str, Any]:
        """Project a sketch onto another sketch or onto faces, making a 3D curve (Insert > Curve > Projected).

        Sketch on sketch: two sketches on crossing planes give the curve where
        their extrusions meet. Sketch on faces: wraps the sketch onto faces
        picked by points. Needs: an active part. Changes: adds a Curve
        feature. Returns: `data` with `feature` and `feature_type`.

        Args:
            input_data: `sketch_name` plus `onto_sketch` or `face_points_mm`.
        """
        input_data = normalize_input(input_data, CreateProjectedCurveInput)
        _supports("create_projected_curve")
        result = await adapter.create_projected_curve(
            input_data.sketch_name,
            input_data.onto_sketch,
            input_data.face_points_mm,
            input_data.reverse,
        )
        require_success(result, context="Failed to project the curve")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_composite_curve(
        input_data: CreateCompositeCurveInput,
    ) -> dict[str, Any]:
        """Join connected sketch segments and model edges into one curve (Insert > Curve > Composite).

        The pieces must meet end to end. Use it to make one path or boundary
        curve from several. Needs: an active part. Changes: adds a CompCurve
        feature. Returns: `data` with `feature` (e.g. 'CompCurve1') and
        `feature_type`.

        Args:
            input_data: `sketch_names`, `edge_points_mm` or both.
        """
        input_data = normalize_input(input_data, CreateCompositeCurveInput)
        _supports("create_composite_curve")
        result = await adapter.create_composite_curve(
            input_data.sketch_names, input_data.edge_points_mm
        )
        require_success(result, context="Failed to build the composite curve")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_helix(input_data: CreateHelixInput) -> dict[str, Any]:
        """Build a helix on a circle sketch (Insert > Curve > Helix/Spiral), e.g. a spring's sweep path.

        Give two of height, pitch and revolutions as `defined_by` says; the
        third is worked out. Needs: an active part and a sketch holding one
        circle. Changes: adds a Helix/Spiral feature. Returns: `data` with
        `feature`, `feature_type`, `height_mm`, `pitch_mm` and `revolutions`.

        Args:
            input_data: `sketch_name` and the two sizes are required.
        """
        input_data = normalize_input(input_data, CreateHelixInput)
        _supports("create_helix")
        result = await adapter.create_helix(
            input_data.sketch_name,
            input_data.defined_by,
            input_data.height_mm,
            input_data.pitch_mm,
            input_data.revolutions,
            input_data.clockwise,
            input_data.reverse,
            input_data.start_angle_deg,
        )
        require_success(result, context="Failed to build the helix")
        return _success(result, _built(result))

    @mcp.tool()
    async def list_surface_bodies(
        input_data: ListSurfaceBodiesInput | None = None,
    ) -> dict[str, Any]:
        """List the active part's surface bodies with their area and open edges.

        Use it to check a surface before knitting or thickening: a body with
        `open_edge_count` 0 is `closed` and can become a solid. Needs: an
        active part. Read-only. Returns: `data` with `surface_bodies` (each
        `name`, `face_count`, `area_mm2`, `edge_count`, `open_edge_count`,
        `closed`), `count`, `total_area_mm2` and `solid_bodies`.

        Args:
            input_data: nothing to give.
        """
        normalize_input(input_data, ListSurfaceBodiesInput)
        _supports("list_surface_bodies")
        result = await adapter.list_surface_bodies()
        require_success(result, context="Failed to list the surface bodies")
        data = result.data or {}
        return _success(
            result,
            f"{data.get('count')} surface bodies, {data.get('total_area_mm2')} mm²",
        )

    return 11
