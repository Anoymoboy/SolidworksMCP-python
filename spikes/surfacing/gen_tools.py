"""Generate tools/surfacing.py's register function from a table (phase 1).

    python spikes/surfacing/gen_tools.py
"""

from __future__ import annotations

from pathlib import Path

PATH = (
    Path(__file__).resolve().parents[2] / "src" / "solidworks_mcp" / "tools" / "surfacing.py"
)

BUILT = """Returns: `data` with `feature`, `feature_type`,
        `new_surface_bodies` (each `name`, `face_count`, `area_mm2`,
        `open_edge_count`, `closed`), `surface_bodies` and `solid_bodies`."""

TOOLS = [
    (
        "create_extruded_surface",
        "CreateExtrudedSurfaceInput",
        f"""Extrude a sketch as a surface (Insert > Surface > Extrude); the sketch may be open.

        One way (`blind`), split about the sketch plane (`mid_plane`), or both
        ways with `depth2_mm`. Needs: an active part, the sketch closed with
        `exit_sketch`. Changes: adds a Surface-Extrude feature and a surface
        body. {BUILT}

        Args:
            input_data: `sketch_name` and `depth_mm` are required.""",
        """adapter.create_extruded_surface(
            input_data.sketch_name,
            input_data.depth_mm,
            input_data.end_condition,
            input_data.reverse,
            input_data.depth2_mm,
            input_data.cap_ends,
        )""",
        "Failed to extrude the surface",
    ),
    (
        "create_revolved_surface",
        "CreateRevolvedSurfaceInput",
        f"""Revolve a sketch about its centerline as a surface (Insert > Surface > Revolve).

        The sketch may be open (a profile line revolves into a shell). Draw
        the axis with `add_centerline`. Needs: an active part, the sketch
        closed. Changes: adds a Surface-Revolve feature and a surface body.
        {BUILT}

        Args:
            input_data: `sketch_name` is required; `angle_deg` defaults to 360.""",
        """adapter.create_revolved_surface(
            input_data.sketch_name,
            input_data.angle_deg,
            input_data.reverse,
            input_data.mid_plane,
        )""",
        "Failed to revolve the surface",
    ),
    (
        "create_planar_surface",
        "CreatePlanarSurfaceInput",
        f"""Fill a closed flat sketch, or a closed flat loop of model edges, with a planar surface.

        Use it to cap an open end before knitting into a solid. Edges are
        picked by a point on each (see `list_faces` for coordinates). Needs:
        an active part. Changes: adds a Surface-Plane feature and a surface
        body. {BUILT}

        Args:
            input_data: give `sketch_name` or `edge_points_mm`.""",
        """adapter.create_planar_surface(
            input_data.sketch_name, input_data.edge_points_mm
        )""",
        "Failed to build the planar surface",
    ),
    (
        "create_swept_surface",
        "CreateSweptSurfaceInput",
        f"""Sweep a profile sketch along a path as a surface (Insert > Surface > Sweep).

        The profile may be open; the path is a sketch, a helix
        (`create_helix`) or a curve (`create_curve_through_points`). The
        profile must meet the path at its start. Needs: an active part, both
        closed with `exit_sketch`. Changes: adds a Surface-Sweep feature and
        a surface body. {BUILT}

        Args:
            input_data: `profile` and `path` are required.""",
        "adapter.create_swept_surface(input_data.profile, input_data.path)",
        "Failed to sweep the surface",
    ),
    (
        "create_lofted_surface",
        "CreateLoftedSurfaceInput",
        f"""Loft a surface through two or more profiles in order (Insert > Surface > Loft).

        Profiles may be open curves (2D or 3D sketches, curves); guide curves
        steer the shape between them. For curves in two directions use
        `create_boundary_surface`. Needs: an active part. Changes: adds a
        Surface-Loft feature and a surface body. {BUILT}

        Args:
            input_data: `profiles` (2 or more) is required.""",
        """adapter.create_lofted_surface(
            input_data.profiles, input_data.guide_curves, input_data.closed
        )""",
        "Failed to loft the surface",
    ),
    (
        "create_boundary_surface",
        "CreateBoundarySurfaceInput",
        f"""Build a boundary surface between curves in one or two directions (Insert > Surface > Boundary Surface).

        Direction 1 curves run one way (e.g. two splines side by side);
        direction 2 curves cross them. Curves are sketches (a 3D sketch with
        `add_spline`), curves or composite curves. Needs: an active part.
        Changes: adds a Boundary-Surface feature and a surface body.
        {BUILT}

        Args:
            input_data: `direction1` is required; two curves in all.""",
        """adapter.create_boundary_surface(
            input_data.direction1, input_data.direction2
        )""",
        "Failed to build the boundary surface",
    ),
    (
        "create_curve_through_points",
        "CreateCurveThroughPointsInput",
        """Build a 3D curve through XYZ points (Insert > Curve > Curve Through XYZ Points).

        Use it for a path or a boundary curve given as a table of points. For
        a curve inside a sketch use `add_spline` in a 3D sketch instead.
        Needs: an active part. Changes: adds a Curve feature (no body).
        Returns: `data` with `feature` (e.g. 'Curve1') and `feature_type`.

        Args:
            input_data: `points_mm` (2 or more) is required.""",
        """adapter.create_curve_through_points(
            input_data.points_mm, input_data.closed
        )""",
        "Failed to build the curve",
    ),
    (
        "create_projected_curve",
        "CreateProjectedCurveInput",
        """Project a sketch onto another sketch or onto faces, making a 3D curve (Insert > Curve > Projected).

        Sketch on sketch: two sketches on crossing planes give the curve where
        their extrusions meet. Sketch on faces: wraps the sketch onto faces
        picked by points. Needs: an active part. Changes: adds a Curve
        feature. Returns: `data` with `feature` and `feature_type`.

        Args:
            input_data: `sketch_name` plus `onto_sketch` or `face_points_mm`.""",
        """adapter.create_projected_curve(
            input_data.sketch_name,
            input_data.onto_sketch,
            input_data.face_points_mm,
            input_data.reverse,
        )""",
        "Failed to project the curve",
    ),
    (
        "create_composite_curve",
        "CreateCompositeCurveInput",
        """Join connected sketch segments and model edges into one curve (Insert > Curve > Composite).

        The pieces must meet end to end. Use it to make one path or boundary
        curve from several. Needs: an active part. Changes: adds a CompCurve
        feature. Returns: `data` with `feature` (e.g. 'CompCurve1') and
        `feature_type`.

        Args:
            input_data: `sketch_names`, `edge_points_mm` or both.""",
        """adapter.create_composite_curve(
            input_data.sketch_names, input_data.edge_points_mm
        )""",
        "Failed to build the composite curve",
    ),
    (
        "create_helix",
        "CreateHelixInput",
        """Build a helix on a circle sketch (Insert > Curve > Helix/Spiral), e.g. a spring's sweep path.

        Give two of height, pitch and revolutions as `defined_by` says; the
        third is worked out. Needs: an active part and a sketch holding one
        circle. Changes: adds a Helix/Spiral feature. Returns: `data` with
        `feature`, `feature_type`, `height_mm`, `pitch_mm` and `revolutions`.

        Args:
            input_data: `sketch_name` and the two sizes are required.""",
        """adapter.create_helix(
            input_data.sketch_name,
            input_data.defined_by,
            input_data.height_mm,
            input_data.pitch_mm,
            input_data.revolutions,
            input_data.clockwise,
            input_data.reverse,
            input_data.start_angle_deg,
        )""",
        "Failed to build the helix",
    ),
    (
        "knit_surfaces",
        "KnitSurfacesInput",
        f"""Knit surface bodies that share edges into one, or into a solid (Insert > Surface > Knit).

        With `create_solid` the surfaces must close a volume with no gaps:
        check with `list_surface_bodies` that the knit has no open edges.
        Needs: an active part with the surface bodies. Changes: adds a
        Surface-Knit feature; the inputs are absorbed. {BUILT}

        Args:
            input_data: `surface_names` (2 or more) is required.""",
        """adapter.knit_surfaces(
            input_data.surface_names,
            input_data.create_solid,
            input_data.merge_entities,
            input_data.gap_tolerance_mm,
        )""",
        "Failed to knit the surfaces",
    ),
    (
        "create_filled_surface",
        "CreateFilledSurfaceInput",
        f"""Patch a closed loop of edges with a filled surface (Insert > Surface > Fill), e.g. an open end.

        Pick each edge of the loop by a point on it. For a flat loop
        `create_planar_surface` also works. Needs: an active part. Changes:
        adds a Surface-Fill feature and a surface body. {BUILT}

        Args:
            input_data: `edge_points_mm` is required.""",
        "adapter.create_filled_surface(input_data.edge_points_mm)",
        "Failed to fill the surface",
    ),
    (
        "thicken_surface",
        "ThickenSurfaceInput",
        f"""Thicken a surface body into a solid (Insert > Boss/Base > Thicken), or fill a closed one.

        `side` picks the side material goes on; check the result's volume.
        `fill_volume` turns a closed surface body into a solid of the volume
        it encloses. Needs: an active part with the surface body. Changes:
        adds a Thicken feature and a solid body. {BUILT}

        Args:
            input_data: `surface_name`, plus `thickness_mm` unless `fill_volume`.""",
        """adapter.thicken_surface(
            input_data.surface_name,
            input_data.thickness_mm,
            input_data.side,
            input_data.fill_volume,
            input_data.merge_result,
        )""",
        "Failed to thicken the surface",
    ),
    (
        "trim_surface",
        "TrimSurfaceInput",
        f"""Trim surfaces where they cross (Insert > Surface > Trim), keeping or removing picked pieces.

        Standard: `trim_tool` (a surface, plane or sketch) cuts the other
        surfaces. Mutual: `mutual_surfaces` cut each other. Pick each piece
        by a point on it (`list_faces` gives points). Needs: an active part.
        Changes: adds a Surface-Trim feature. {BUILT}

        Args:
            input_data: `pieces_mm` plus `trim_tool` or `mutual_surfaces`.""",
        """adapter.trim_surface(
            input_data.pieces_mm,
            input_data.trim_tool,
            input_data.mutual_surfaces,
            input_data.keep_pieces,
        )""",
        "Failed to trim the surface",
    ),
    (
        "untrim_surface",
        "UntrimSurfaceInput",
        f"""Untrim a surface face (Insert > Surface > Untrim): close its holes and grow its outer edges.

        `internal` closes holes; `external` or `all` also grow the outer
        edges by `distance_pct` of the face's natural size (0 leaves them).
        Needs: an active part with the surface. Changes: adds a
        Surface-Untrim feature. {BUILT}

        Args:
            input_data: `face_point_mm` is required.""",
        """adapter.untrim_surface(
            input_data.face_point_mm,
            input_data.edges,
            input_data.distance_pct,
            input_data.merge_result,
        )""",
        "Failed to untrim the surface",
    ),
    (
        "extend_surface",
        "ExtendSurfaceInput",
        f"""Extend a surface's edges by a distance (Insert > Surface > Extend).

        Pick edges by points on them, or a face to extend all its edges.
        `same_surface` follows the surface's curvature; `linear` goes
        straight out. Needs: an active part with the surface. Changes: adds
        a Surface-Extend feature. {BUILT}

        Args:
            input_data: `distance_mm` plus `edge_points_mm` or `face_point_mm`.""",
        """adapter.extend_surface(
            input_data.distance_mm,
            input_data.edge_points_mm,
            input_data.face_point_mm,
            input_data.extend_type,
        )""",
        "Failed to extend the surface",
    ),
    (
        "offset_surface",
        "OffsetSurfaceInput",
        f"""Offset faces of a solid or surface into a new surface body (Insert > Surface > Offset).

        A distance of 0 copies the faces. Pick each face by a point on it.
        Needs: an active part. Changes: adds a Surface-Offset feature and a
        surface body. {BUILT}

        Args:
            input_data: `face_points_mm` and `distance_mm` are required.""",
        """adapter.offset_surface(
            input_data.face_points_mm, input_data.distance_mm, input_data.reverse
        )""",
        "Failed to offset the surface",
    ),
    (
        "move_face",
        "MoveFaceInput",
        f"""Move faces of a solid or surface (Insert > Face > Move Face): offset, translate or rotate.

        Offset moves each face along its normal by `distance_mm`; translate
        by `translate_mm`; rotate by `angles_deg` about `origin_mm`. Neighbour
        faces stretch to follow. Needs: an active part. Changes: adds a Move
        Face feature. {BUILT}

        Args:
            input_data: `face_points_mm` plus the values `move_type` needs.""",
        """adapter.move_face(
            input_data.face_points_mm,
            input_data.move_type,
            input_data.distance_mm,
            input_data.translate_mm,
            input_data.origin_mm,
            input_data.angles_deg,
        )""",
        "Failed to move the faces",
    ),
    (
        "delete_face",
        "DeleteFaceInput",
        f"""Delete faces (Insert > Face > Delete): leave a gap, patch it, or fill it.

        Deleting a solid's face leaves a surface body; `delete_and_patch`
        extends the neighbours to close the gap (it removes a fillet, giving
        back the sharp corner). Needs: an active part. Changes: adds a
        DeleteFace feature. {BUILT}

        Args:
            input_data: `face_points_mm` is required.""",
        "adapter.delete_face(input_data.face_points_mm, input_data.mode)",
        "Failed to delete the faces",
    ),
    (
        "add_surface_fillet",
        "AddSurfaceFilletInput",
        f"""Fillet surfaces (Insert > Features > Fillet): edges of a surface body, or between two face sets.

        Constant radius: `edge_points_mm` on edges of one (knitted) body. Face
        fillet: `face1_points_mm` and `face2_points_mm` on two surfaces; it
        trims and joins them. Give `side_point_mm` to pick the corner. For a
        solid's edges use `add_fillet`. Needs: an active part. Changes: adds
        a Fillet feature. {BUILT}

        Args:
            input_data: `radius_mm` plus edges or both face sets.""",
        """adapter.add_surface_fillet(
            input_data.radius_mm,
            input_data.edge_points_mm,
            input_data.face1_points_mm,
            input_data.face2_points_mm,
            input_data.side_point_mm,
        )""",
        "Failed to fillet the surfaces",
    ),
    (
        "cut_with_surface",
        "CutWithSurfaceInput",
        f"""Cut the part's solid bodies with a surface or plane (Insert > Cut > With Surface).

        The surface must cross the solid; `flip` keeps the other side. Check
        the solid's new volume in the result. Needs: an active part with a
        solid body. Changes: adds a SurfaceCut feature. {BUILT}

        Args:
            input_data: `surface_name` is required.""",
        "adapter.cut_with_surface(input_data.surface_name, input_data.flip)",
        "Failed to cut with the surface",
    ),
]

HEAD = '''async def register_surfacing_tools(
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
'''

TAIL = '''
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

    return COUNT
'''


def main() -> None:
    text = PATH.read_text(encoding="utf-8")
    text = text[: text.index("async def register_surfacing_tools(")]
    out = HEAD
    for name, model, doc, call, ctx in TOOLS:
        out += f'''
    @mcp.tool()
    async def {name}(input_data: {model}) -> dict[str, Any]:
        """{doc}
        """
        input_data = normalize_input(input_data, {model})
        _supports("{name}")
        result = await {call}
        require_success(result, context="{ctx}")
        return _success(result, _built(result))
'''
    out += TAIL.replace("COUNT", str(len(TOOLS) + 1))
    PATH.write_text(text + out, encoding="utf-8")


if __name__ == "__main__":
    main()
