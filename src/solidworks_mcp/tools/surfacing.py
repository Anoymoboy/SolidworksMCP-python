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
    guide_curves: list[str] | None = Field(
        default=None,
        description=f"Guide curves the profile follows (sketches or curves). {_SKETCH}",
    )
    guide_edge_points_mm: list[list[float]] | None = Field(
        default=None,
        description=f"Model edges used as guides: a point on each, {_POINT}.",
    )
    orientation: Literal[
        "follow_path",
        "keep_normal_constant",
        "follow_path_and_first_guide",
        "follow_first_and_second_guide",
    ] = Field(
        default="follow_path",
        description=(
            "How the profile turns along the path: 'keep_normal_constant' keeps "
            "it parallel to its starting plane; the guide options need 1 or 2 guides."
        ),
    )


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


class BoundaryCurvesInput(CompatInput):
    """Curves shared by boundary surfaces, bosses and cuts."""

    direction1: list[str | list[float]] = Field(
        min_length=1,
        description=(
            f"Curves in direction 1, in order: names ({_SKETCH}) or model "
            f"edges as a point on each, {_POINT}."
        ),
    )
    direction2: list[str | list[float]] | None = Field(
        default=None,
        description="Curves in direction 2 that cross direction 1, in order.",
    )


class CreateBoundarySurfaceInput(BoundaryCurvesInput):
    """Boundary curves with optional surface end conditions."""

    end_conditions: (
        list[
            Literal[
                "none",
                "direction_vector",
                "normal_to_profile",
                "tangency_to_face",
                "curvature_to_face",
            ]
        ]
        | None
    ) = Field(
        default=None,
        description=(
            "Only 'none' can be built: the SOLIDWORKS API ignores or refuses the "
            "others, so any other value is an error. Set them in SOLIDWORKS."
        ),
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


_SURFACE = "Surface body name as list_surface_bodies shows it, e.g. 'Surface-Extrude1'."


class KnitSurfacesInput(CompatInput):
    """Input schema for knitting surfaces."""

    surface_names: list[str] = Field(
        min_length=2, description=f"Two or more surface bodies to knit. {_SURFACE}"
    )
    create_solid: bool = Field(
        default=False,
        description="Make a solid when the surfaces close a volume with no gaps.",
    )
    merge_entities: bool = Field(
        default=True, description="Merge faces that share a surface into one."
    )
    gap_tolerance_mm: float = Field(
        default=0.0025, gt=0, description="Largest gap (mm) knitted closed."
    )


class CreateFilledSurfaceInput(CompatInput):
    """Input schema for a filled surface."""

    edge_points_mm: list[list[float]] = Field(
        min_length=1,
        description=f"A point on each edge of the loop to patch, {_POINT}.",
    )
    curvature_control: Literal["contact", "tangent", "curvature"] = Field(
        default="contact",
        description=(
            "Only 'contact' can be built: the SOLIDWORKS API ignores the others, "
            "so they are an error. Set them in SOLIDWORKS."
        ),
    )
    optimize_surface: bool = Field(
        default=False,
        description="Must stay false: the API cannot set it. Set it in SOLIDWORKS.",
    )


class ThickenSurfaceInput(CompatInput):
    """Input schema for thickening a surface."""

    surface_name: str = Field(description=f"The surface body. {_SURFACE}")
    thickness_mm: float = Field(
        default=0.0,
        ge=0,
        description="Thickness in mm (above 0 unless fill_volume).",
    )
    side: Literal["side1", "side2", "both"] = Field(
        default="side1",
        description="Which side of the surface to add material on, or both.",
    )
    fill_volume: bool = Field(
        default=False,
        description="Fill the volume a closed surface body encloses instead.",
    )
    merge_result: bool = Field(
        default=True, description="Merge with solid bodies it touches."
    )


class TrimSurfaceInput(CompatInput):
    """Input schema for trimming surfaces."""

    pieces_mm: list[list[float]] = Field(
        min_length=1,
        description=f"A point on each piece to keep (or remove), {_POINT}.",
    )
    trim_tool: str | None = Field(
        default=None,
        description="Standard trim: the cutting surface body, plane or sketch.",
    )
    mutual_surfaces: list[str] | None = Field(
        default=None,
        description="Mutual trim: two or more surface bodies that trim each other.",
    )
    keep_pieces: bool = Field(
        default=True,
        description="True keeps the picked pieces; False removes them.",
    )


class UntrimSurfaceInput(CompatInput):
    """Input schema for untrimming a surface face."""

    face_point_mm: list[float] = Field(
        min_length=3, max_length=3, description=f"A point on the face, {_POINT}."
    )
    edges: Literal["all", "internal", "external"] = Field(
        default="all",
        description="'internal' closes holes; 'external' grows the outer edges.",
    )
    distance_pct: float = Field(
        default=0.0,
        ge=0,
        le=100,
        description="How far outer edges grow, in % of the face's natural size.",
    )
    merge_result: bool = Field(
        default=True, description="Replace the original surface with the result."
    )


class ExtendSurfaceInput(CompatInput):
    """Input schema for extending a surface."""

    distance_mm: float = Field(gt=0, description="How far to extend, in mm.")
    edge_points_mm: list[list[float]] | None = Field(
        default=None, description=f"A point on each edge to extend, {_POINT}."
    )
    face_point_mm: list[float] | None = Field(
        default=None, description=f"Or a point on a face: all its edges, {_POINT}."
    )
    extend_type: Literal["same_surface", "linear"] = Field(
        default="same_surface",
        description="'same_surface' follows the surface's shape; 'linear' goes straight.",
    )


class OffsetSurfaceInput(CompatInput):
    """Input schema for an offset surface."""

    face_points_mm: list[list[float]] = Field(
        min_length=1, description=f"A point on each face to offset, {_POINT}."
    )
    distance_mm: float = Field(
        ge=0, description="Offset in mm; 0 copies the faces as a surface."
    )
    reverse: bool = Field(default=False, description="Offset to the other side.")


class MoveFaceInput(CompatInput):
    """Input schema for moving faces."""

    face_points_mm: list[list[float]] = Field(
        min_length=1, description=f"A point on each face to move, {_POINT}."
    )
    move_type: Literal["offset", "translate", "rotate"] = Field(
        default="offset",
        description="'offset' along the face normal, 'translate' by a vector, 'rotate'.",
    )
    distance_mm: float | None = Field(
        default=None,
        description="Offset: how far, in mm; negative moves into the body.",
    )
    translate_mm: list[float] | None = Field(
        default=None, description="Translate: [dx, dy, dz] in mm."
    )
    origin_mm: list[float] | None = Field(
        default=None, description=f"Rotate: the point to turn about, {_POINT}."
    )
    angles_deg: list[float] | None = Field(
        default=None,
        description="Rotate: [about x, about y, about z] in degrees.",
    )


class DeleteFaceInput(CompatInput):
    """Input schema for deleting faces."""

    face_points_mm: list[list[float]] = Field(
        min_length=1, description=f"A point on each face to delete, {_POINT}."
    )
    mode: Literal["delete", "delete_and_patch", "delete_and_fill"] = Field(
        default="delete",
        description=(
            "'delete' leaves an open surface; 'delete_and_patch' extends the "
            "neighbours to close it (e.g. remove a fillet); 'delete_and_fill' fills it."
        ),
    )


class AddSurfaceFilletInput(CompatInput):
    """Input schema for a fillet on surfaces."""

    radius_mm: float = Field(gt=0, description="Fillet radius in mm.")
    edge_points_mm: list[list[float]] | None = Field(
        default=None,
        description=f"Constant radius: a point on each edge of a surface body, {_POINT}.",
    )
    face1_points_mm: list[list[float]] | None = Field(
        default=None,
        description=f"Face fillet: a point on each face of set 1, {_POINT}.",
    )
    face2_points_mm: list[list[float]] | None = Field(
        default=None,
        description=f"Face fillet: a point on each face of set 2, {_POINT}.",
    )
    side_point_mm: list[float] | None = Field(
        default=None,
        description=(
            "Face fillet: a point in the corner where the fillet goes; without "
            "it SOLIDWORKS picks the side."
        ),
    )
    profile: Literal["circular", "curvature_continuous", "conic_rho"] = Field(
        default="circular",
        description="Cross-section: circular, curvature continuous, or conic by rho.",
    )
    rho: float | None = Field(
        default=None,
        gt=0,
        lt=1,
        description="Conic rho (0 to 1, exclusive) for profile 'conic_rho'.",
    )


class CutWithSurfaceInput(CompatInput):
    """Input schema for cutting with a surface."""

    surface_name: str = Field(
        description=f"The cutting surface body or plane. {_SURFACE}"
    )
    flip: bool = Field(default=False, description="Keep the other side of the cut.")


class ListSurfaceBodiesInput(CompatInput):
    """Input schema for listing surface bodies (nothing to give)."""


class ListEdgesInput(CompatInput):
    """Input schema for listing edges."""

    body: str | None = Field(
        default=None,
        description=(
            "Only this body (its name as list_surface_bodies or list_faces shows "
            "it); every solid and surface body when omitted."
        ),
    )
    open_only: bool = Field(
        default=False, description="Only open edges (used by one face)."
    )
    samples: int = Field(
        default=0, ge=0, le=200, description="Points to return along each edge."
    )
    limit: int = Field(default=200, ge=1, le=10000, description="Most edges returned.")


class MirrorSurfaceInput(CompatInput):
    """Input schema for mirroring surface bodies."""

    surface_names: list[str] = Field(
        min_length=1, description=f"Surface bodies to mirror. {_SURFACE}"
    )
    mirror_plane: str = Field(
        description="Plane to mirror about, e.g. 'Front Plane' or 'Plane1'."
    )
    knit: bool = Field(
        default=True, description="Knit the mirrored copy to the original."
    )


class TraceSketchPictureInput(CompatInput):
    """Input schema for tracing a sketch picture."""

    sketch_name: str = Field(description=f"The sketch holding the picture. {_SKETCH}")
    side: Literal["bottom", "top", "left", "right"] = Field(
        default="bottom",
        description=(
            "Trace the ink seen from this side of the picture: 'bottom' gives "
            "each pixel column's lowest ink pixel, 'left' each row's first."
        ),
    )
    threshold: int = Field(
        default=600,
        ge=1,
        le=765,
        description="A pixel is ink when its R+G+B is below this (0-765).",
    )
    pixel_box: list[int] | None = Field(
        default=None,
        min_length=4,
        max_length=4,
        description="Only look inside [col0, row0, col1, row1] pixels (row 0 at the top).",
    )
    max_points: int = Field(
        default=60, ge=2, le=2000, description="Most outline points returned."
    )
    picture_index: int = Field(
        default=0, ge=0, description="Which picture of the sketch, from 0."
    )


class GetSketchGeometryInput(CompatInput):
    """Input schema for reading a sketch's geometry."""

    sketch_name: str = Field(description=f"The sketch to read. {_SKETCH}")


class CreateRuledSurfaceInput(CompatInput):
    """Input schema for a ruled surface."""

    edge_points_mm: list[list[float]] = Field(
        min_length=1, description=f"A point on each model edge to rule from, {_POINT}."
    )
    ruled_type: Literal[
        "tangent_to_surface",
        "normal_to_surface",
        "tapered_to_vector",
        "perpendicular_to_vector",
        "sweep",
    ] = Field(description="How the surface leaves the edges.")
    distance_mm: float = Field(
        gt=0, description="How far the surface runs from the edges."
    )
    reference_plane: str | None = Field(
        default=None,
        description=(
            "Plane whose normal is the vector, e.g. 'Top Plane'; needed by "
            "tapered_to_vector and perpendicular_to_vector."
        ),
    )
    angle_deg: float = Field(
        default=0.0,
        ge=0,
        lt=180,
        description="tapered_to_vector: angle between the surface and the plane's normal.",
    )
    flip: bool = Field(
        default=False,
        description=(
            "Put the surface on the other side (it leaves the edge the opposite "
            "way); check the far edge with list_edges."
        ),
    )


class DeleteHoleInput(CompatInput):
    """Input schema for deleting holes in a surface body."""

    edge_points_mm: list[list[float]] = Field(
        min_length=1, description=f"A point on one edge of each hole, {_POINT}."
    )


class MeasureCavityVolumeInput(CompatInput):
    """Input schema for a cavity's volume below a level."""

    level_mm: float = Field(
        description="The fill level, in mm along `axis` (e.g. the MAX line's height)."
    )
    axis: Literal["x", "y", "z"] = Field(
        default="y", description="The part axis the level is measured along (up)."
    )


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
        profile must meet the path at its start. Guides (`guide_curves`, or
        model edges by `guide_edge_points_mm`) must touch the profile; with
        `orientation: keep_normal_constant` the profile stays parallel to its
        own plane. Draw a one-line profile in a 2D sketch on a plane; in a 3D
        sketch its plane is undefined. Needs: an active part, both
        closed with `exit_sketch`. Changes: adds a Surface-Sweep feature and
        a surface body. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `profile` and `path` are required.
        """
        input_data = normalize_input(input_data, CreateSweptSurfaceInput)
        _supports("create_swept_surface")
        result = await adapter.create_swept_surface(
            input_data.profile,
            input_data.path,
            input_data.guide_curves,
            input_data.guide_edge_points_mm,
            input_data.orientation,
        )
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
    async def create_boundary_boss(
        input_data: BoundaryCurvesInput,
    ) -> dict[str, Any]:
        """Add solid material between boundary curves.

        Use closed profiles in order and optional crossing guides.
        Needs: an active part and closed sketches.
        Changes: adds a boundary boss feature.
        Returns: `data` with `feature`, `feature_type`, `solid_bodies` (each
        with `name` and `volume_mm3`) and positive `volume_change_mm3`.

        Args:
            input_data: Give at least one curve in `direction1` and two in
                total. Optional `direction2` crosses the first direction.
        """
        input_data = normalize_input(input_data, BoundaryCurvesInput)
        _supports("create_boundary_boss")
        result = await adapter.create_boundary_boss(
            input_data.direction1, input_data.direction2
        )
        require_success(result, context="Failed to build the boundary boss")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_boundary_cut(
        input_data: BoundaryCurvesInput,
    ) -> dict[str, Any]:
        """Remove solid material between boundary curves.

        Use closed profiles in order and optional crossing guides.
        Needs: an active part with a solid body and closed sketches.
        Changes: adds a boundary cut feature.
        Returns: `data` with `feature`, `feature_type`, `solid_bodies` (each
        with `name` and `volume_mm3`) and negative `volume_change_mm3`.

        Args:
            input_data: Give at least one curve in `direction1` and two in
                total. Optional `direction2` crosses the first direction.
        """
        input_data = normalize_input(input_data, BoundaryCurvesInput)
        _supports("create_boundary_cut")
        result = await adapter.create_boundary_cut(
            input_data.direction1, input_data.direction2
        )
        require_success(result, context="Failed to build the boundary cut")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_boundary_surface(
        input_data: CreateBoundarySurfaceInput,
    ) -> dict[str, Any]:
        """Build a boundary surface between curves in one or two directions (Insert > Surface > Boundary Surface).

        Direction 1 curves run one way (e.g. two splines side by side);
        direction 2 curves cross them. Curves are sketches (a 3D sketch with
        `add_spline`), curves, composite curves, or model edges picked by a
        point; put a lone sketch curve in a sketch of its own. End
        conditions (tangency, curvature, draft, tangent length) cannot be set
        through the API: build with none and set them in SOLIDWORKS. Needs:
        an active part.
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
            input_data.direction1, input_data.direction2, input_data.end_conditions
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
    async def knit_surfaces(input_data: KnitSurfacesInput) -> dict[str, Any]:
        """Knit surface bodies that share edges into one, or into a solid (Insert > Surface > Knit).

        With `create_solid` the surfaces must close a volume with no gaps:
        check with `list_surface_bodies` that the knit has no open edges.
        Needs: an active part with the surface bodies. Changes: adds a
        Surface-Knit feature; the inputs are absorbed. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `surface_names` (2 or more) is required.
        """
        input_data = normalize_input(input_data, KnitSurfacesInput)
        _supports("knit_surfaces")
        result = await adapter.knit_surfaces(
            input_data.surface_names,
            input_data.create_solid,
            input_data.merge_entities,
            input_data.gap_tolerance_mm,
        )
        require_success(result, context="Failed to knit the surfaces")
        return _success(result, _built(result))

    @mcp.tool()
    async def create_filled_surface(
        input_data: CreateFilledSurfaceInput,
    ) -> dict[str, Any]:
        """Patch a closed loop of edges with a filled surface (Insert > Surface > Fill), e.g. an open end.

        Pick each edge of the loop by a point on it. For a flat loop
        `create_planar_surface` also works. Needs: an active part. Changes:
        adds a Surface-Fill feature and a surface body. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `edge_points_mm` is required.
        """
        input_data = normalize_input(input_data, CreateFilledSurfaceInput)
        _supports("create_filled_surface")
        result = await adapter.create_filled_surface(
            input_data.edge_points_mm,
            input_data.curvature_control,
            input_data.optimize_surface,
        )
        require_success(result, context="Failed to fill the surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def thicken_surface(input_data: ThickenSurfaceInput) -> dict[str, Any]:
        """Thicken a surface body into a solid (Insert > Boss/Base > Thicken), or fill a closed one.

        `side` picks the side material goes on; check the result's volume.
        `fill_volume` turns a closed surface body into a solid of the volume
        it encloses. Needs: an active part with the surface body. Changes:
        adds a Thicken feature and a solid body. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `surface_name`, plus `thickness_mm` unless `fill_volume`.
        """
        input_data = normalize_input(input_data, ThickenSurfaceInput)
        _supports("thicken_surface")
        result = await adapter.thicken_surface(
            input_data.surface_name,
            input_data.thickness_mm,
            input_data.side,
            input_data.fill_volume,
            input_data.merge_result,
        )
        require_success(result, context="Failed to thicken the surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def trim_surface(input_data: TrimSurfaceInput) -> dict[str, Any]:
        """Trim surfaces where they cross (Insert > Surface > Trim), keeping or removing picked pieces.

        Standard: `trim_tool` (a surface, plane or sketch) cuts the other
        surfaces. Mutual: `mutual_surfaces` cut each other. Pick each piece
        by a point on it (`list_faces` gives points). Needs: an active part.
        Changes: adds a Surface-Trim feature. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `pieces_mm` plus `trim_tool` or `mutual_surfaces`.
        """
        input_data = normalize_input(input_data, TrimSurfaceInput)
        _supports("trim_surface")
        result = await adapter.trim_surface(
            input_data.pieces_mm,
            input_data.trim_tool,
            input_data.mutual_surfaces,
            input_data.keep_pieces,
        )
        require_success(result, context="Failed to trim the surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def untrim_surface(input_data: UntrimSurfaceInput) -> dict[str, Any]:
        """Untrim a surface face (Insert > Surface > Untrim): close its holes and grow its outer edges.

        `internal` closes holes; `external` or `all` also grow the outer
        edges by `distance_pct` of the face's natural size (0 leaves them).
        Needs: an active part with the surface. Changes: adds a
        Surface-Untrim feature. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `face_point_mm` is required.
        """
        input_data = normalize_input(input_data, UntrimSurfaceInput)
        _supports("untrim_surface")
        result = await adapter.untrim_surface(
            input_data.face_point_mm,
            input_data.edges,
            input_data.distance_pct,
            input_data.merge_result,
        )
        require_success(result, context="Failed to untrim the surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def extend_surface(input_data: ExtendSurfaceInput) -> dict[str, Any]:
        """Extend a surface's edges by a distance (Insert > Surface > Extend).

        Pick edges by points on them, or a face to extend all its edges.
        `same_surface` follows the surface's curvature; `linear` goes
        straight out. Needs: an active part with the surface. Changes: adds
        a Surface-Extend feature. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `distance_mm` plus `edge_points_mm` or `face_point_mm`.
        """
        input_data = normalize_input(input_data, ExtendSurfaceInput)
        _supports("extend_surface")
        result = await adapter.extend_surface(
            input_data.distance_mm,
            input_data.edge_points_mm,
            input_data.face_point_mm,
            input_data.extend_type,
        )
        require_success(result, context="Failed to extend the surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def offset_surface(input_data: OffsetSurfaceInput) -> dict[str, Any]:
        """Offset faces of a solid or surface into a new surface body (Insert > Surface > Offset).

        A distance of 0 copies the faces. Pick each face by a point on it.
        Needs: an active part. Changes: adds a Surface-Offset feature and a
        surface body. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `face_points_mm` and `distance_mm` are required.
        """
        input_data = normalize_input(input_data, OffsetSurfaceInput)
        _supports("offset_surface")
        result = await adapter.offset_surface(
            input_data.face_points_mm, input_data.distance_mm, input_data.reverse
        )
        require_success(result, context="Failed to offset the surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def move_face(input_data: MoveFaceInput) -> dict[str, Any]:
        """Move faces of a solid or surface (Insert > Face > Move Face): offset, translate or rotate.

        Offset moves each face along its normal by `distance_mm`; translate
        by `translate_mm`; rotate by `angles_deg` about `origin_mm`. Neighbour
        faces stretch to follow. Needs: an active part. Changes: adds a Move
        Face feature. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `face_points_mm` plus the values `move_type` needs.
        """
        input_data = normalize_input(input_data, MoveFaceInput)
        _supports("move_face")
        result = await adapter.move_face(
            input_data.face_points_mm,
            input_data.move_type,
            input_data.distance_mm,
            input_data.translate_mm,
            input_data.origin_mm,
            input_data.angles_deg,
        )
        require_success(result, context="Failed to move the faces")
        return _success(result, _built(result))

    @mcp.tool()
    async def delete_face(input_data: DeleteFaceInput) -> dict[str, Any]:
        """Delete faces (Insert > Face > Delete): leave a gap, patch it, or fill it.

        Deleting a solid's face leaves a surface body; `delete_and_patch`
        extends the neighbours to close the gap (it removes a fillet, giving
        back the sharp corner). Needs: an active part. Changes: adds a
        DeleteFace feature. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `face_points_mm` is required.
        """
        input_data = normalize_input(input_data, DeleteFaceInput)
        _supports("delete_face")
        result = await adapter.delete_face(input_data.face_points_mm, input_data.mode)
        require_success(result, context="Failed to delete the faces")
        return _success(result, _built(result))

    @mcp.tool()
    async def add_surface_fillet(input_data: AddSurfaceFilletInput) -> dict[str, Any]:
        """Fillet surfaces (Insert > Features > Fillet): edges of a surface body, or between two face sets.

        Constant radius: `edge_points_mm` on edges of one (knitted) body. Face
        fillet: `face1_points_mm` and `face2_points_mm` on two surfaces; it
        trims and joins them. Give `side_point_mm` to pick the corner.
        `profile` picks the cross-section (curvature continuous, conic). If a
        face fillet between separate bodies fails, knit them and fillet the
        shared edge. For a solid's edges use `add_fillet`. Needs: an active part. Changes: adds
        a Fillet feature. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `radius_mm` plus edges or both face sets.
        """
        input_data = normalize_input(input_data, AddSurfaceFilletInput)
        _supports("add_surface_fillet")
        result = await adapter.add_surface_fillet(
            input_data.radius_mm,
            input_data.edge_points_mm,
            input_data.face1_points_mm,
            input_data.face2_points_mm,
            input_data.side_point_mm,
            input_data.profile,
            input_data.rho,
        )
        require_success(result, context="Failed to fillet the surfaces")
        return _success(result, _built(result))

    @mcp.tool()
    async def cut_with_surface(input_data: CutWithSurfaceInput) -> dict[str, Any]:
        """Cut the part's solid bodies with a surface or plane (Insert > Cut > With Surface).

        The surface must cross the solid; `flip` keeps the other side. Check
        the solid's new volume in the result. Needs: an active part with a
        solid body. Changes: adds a SurfaceCut feature. Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `surface_name` is required.
        """
        input_data = normalize_input(input_data, CutWithSurfaceInput)
        _supports("cut_with_surface")
        result = await adapter.cut_with_surface(
            input_data.surface_name, input_data.flip
        )
        require_success(result, context="Failed to cut with the surface")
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

    @mcp.tool()
    async def list_edges(input_data: ListEdgesInput | None = None) -> dict[str, Any]:
        """List the edges of the active part's solid and surface bodies, with their geometry.

        Use it to find an edge's ends and true length (an imported surface's
        boundary, a guide for `create_swept_surface`), or the open edges
        still to close before knitting. Give `samples` for points along each
        edge. Needs: an active part. Read-only. Returns: `data` with `edges`
        (each `index`, `body`, `body_kind`, `curve`, `start_mm`, `mid_mm`,
        `end_mm`, `length_mm`, `open`, and `samples_mm` with `samples`),
        `edge_count`, `returned` and `truncated`.

        Args:
            input_data: nothing is required.
        """
        input_data = normalize_input(input_data, ListEdgesInput)
        _supports("list_edges")
        result = await adapter.list_edges(
            input_data.body, input_data.open_only, input_data.samples, input_data.limit
        )
        require_success(result, context="Failed to list the edges")
        data = result.data or {}
        return _success(
            result, f"{data.get('returned')} of {data.get('edge_count')} edges"
        )

    @mcp.tool()
    async def mirror_surface(input_data: MirrorSurfaceInput) -> dict[str, Any]:
        """Mirror surface bodies about a plane (Insert > Pattern/Mirror > Mirror, bodies).

        For a symmetric shell: build one half, then mirror it on the plane
        its open seam lies on; `knit` (on) joins the copy to the original
        into one body. For solid bodies use `mirror_feature`. Needs: an
        active part. Changes: adds a Mirror feature. Returns: `data` with
        `feature`, `feature_type`, `new_surface_bodies` (each `name`,
        `face_count`, `area_mm2`, `open_edge_count`, `closed`),
        `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `surface_names` and `mirror_plane` are required.
        """
        input_data = normalize_input(input_data, MirrorSurfaceInput)
        _supports("mirror_surface")
        result = await adapter.mirror_surface(
            input_data.surface_names, input_data.mirror_plane, input_data.knit
        )
        require_success(result, context="Failed to mirror the surfaces")
        return _success(result, _built(result))

    @mcp.tool()
    async def trace_sketch_picture(
        input_data: TraceSketchPictureInput,
    ) -> dict[str, Any]:
        """Trace the outline of a sketch picture's dark pixels into points in mm.

        Use it when a shape is given only as an image in a sketch (Tools >
        Sketch Tools > Sketch Picture): pass `points_sketch_mm` to
        `add_spline` in a sketch on the same plane. `side` picks which
        outline (e.g. 'bottom' for a footprint's lower edge); `pixel_box`
        skips labels or other marks. Needs: an active part. Read-only.
        Returns: `data` with `pixels`, `size_mm`, `mm_per_pixel`,
        `pixel_points`, `points_sketch_mm`, `points_mm` (part coordinates)
        and `count`.

        Args:
            input_data: `sketch_name` is required.
        """
        input_data = normalize_input(input_data, TraceSketchPictureInput)
        _supports("trace_sketch_picture")
        result = await adapter.trace_sketch_picture(
            input_data.sketch_name,
            input_data.side,
            input_data.threshold,
            input_data.pixel_box,
            input_data.max_points,
            input_data.picture_index,
        )
        require_success(result, context="Failed to trace the sketch picture")
        data = result.data or {}
        return _success(
            result,
            f"Traced {data.get('count')} points along the picture's {data.get('side')}",
        )

    @mcp.tool()
    async def get_sketch_geometry(input_data: GetSketchGeometryInput) -> dict[str, Any]:
        """Read a sketch's plane and every segment's geometry, in sketch mm and part mm.

        Use it to build curves from a given sketch (a spline's fit points, an
        ellipse's axes, an arc's centre and radius) or to find which lines
        are construction lines. Needs: an active part. Read-only. Returns:
        `data` with `plane` (`origin_mm`, `x_axis`, `y_axis`), `is_3d`,
        `fully_defined`, `segments` (each `index`, `kind`, `construction`,
        `length_mm`, `start`/`end`, and by kind `center` with `radius_mm`,
        `major_point`/`minor_point`, or `fit_points`; every point has
        `sketch_mm` and `part_mm`) and `count`.

        Args:
            input_data: `sketch_name` is required.
        """
        input_data = normalize_input(input_data, GetSketchGeometryInput)
        _supports("get_sketch_geometry")
        result = await adapter.get_sketch_geometry(input_data.sketch_name)
        require_success(result, context="Failed to read the sketch")
        data = result.data or {}
        return _success(
            result, f"{data.get('count')} segments in {input_data.sketch_name}"
        )

    @mcp.tool()
    async def create_ruled_surface(
        input_data: CreateRuledSurfaceInput,
    ) -> dict[str, Any]:
        """Build a ruled surface from model edges (Insert > Surface > Ruled Surface).

        `tapered_to_vector` makes a band at `angle_deg` to a plane's normal
        (a draft flange around a rim); `flip` sends it the other way.
        `perpendicular_to_vector` needs the plane too. Needs: an active part.
        Changes: adds a Ruled Surface feature. Returns: `data` with
        `feature`, `feature_type`, `new_surface_bodies` (each `name`,
        `face_count`, `area_mm2`, `open_edge_count`, `closed`),
        `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `edge_points_mm`, `ruled_type` and `distance_mm` are required.
        """
        input_data = normalize_input(input_data, CreateRuledSurfaceInput)
        _supports("create_ruled_surface")
        result = await adapter.create_ruled_surface(
            input_data.edge_points_mm,
            input_data.ruled_type,
            input_data.distance_mm,
            input_data.reference_plane,
            input_data.angle_deg,
            input_data.flip,
        )
        require_success(result, context="Failed to build the ruled surface")
        return _success(result, _built(result))

    @mcp.tool()
    async def delete_hole(input_data: DeleteHoleInput) -> dict[str, Any]:
        """Close holes in a surface body so no trace of them is left (select a hole's edge, Delete Hole).

        The body's own faces grow across each hole, also when a hole crosses
        a seam between faces (`untrim_surface` closes holes inside one face
        only). Needs: an active part. Changes: adds a Delete Hole feature.
        Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`.

        Args:
            input_data: `edge_points_mm` is required.
        """
        input_data = normalize_input(input_data, DeleteHoleInput)
        _supports("delete_hole")
        result = await adapter.delete_hole(input_data.edge_points_mm)
        require_success(result, context="Failed to delete the holes")
        return _success(result, _built(result))

    @mcp.tool()
    async def measure_cavity_volume(
        input_data: MeasureCavityVolumeInput,
    ) -> dict[str, Any]:
        """Measure the inside of a shelled part below and above a level, e.g. fluid up to a fill line.

        The cavity is the part before its Shell minus the shelled part,
        closed at the top. For mass, multiply `below_mm3` by the fluid's
        density. Needs: an active part with exactly one Shell feature.
        Read-only. The Shell is suppressed for the measurement and restored.
        Returns: `data` with `below_mm3`, `above_mm3`, `total_mm3`,
        `level_mm`, `axis` and `shell_feature`.

        Args:
            input_data: `level_mm` is required.
        """
        input_data = normalize_input(input_data, MeasureCavityVolumeInput)
        _supports("measure_cavity_volume")
        result = await adapter.measure_cavity_volume(
            input_data.level_mm, input_data.axis
        )
        require_success(result, context="Failed to measure the cavity")
        data = result.data or {}
        return _success(
            result,
            f"{data.get('below_mm3')} mm³ below {input_data.level_mm} mm, "
            f"{data.get('above_mm3')} mm³ above",
        )

    return 31
