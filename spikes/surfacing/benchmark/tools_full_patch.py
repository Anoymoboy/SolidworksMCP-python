"""One-off: tool layer for surfacing-full-benchmark-gaps (four new tools)."""
from pathlib import Path

p = Path("src/solidworks_mcp/tools/surfacing.py")
t = p.read_text(encoding="utf-8")


def sub(old: str, new: str) -> None:
    global t
    assert t.count(old) == 1, old[:70]
    t = t.replace(old, new, 1)


sub('''def _success(result: AdapterResult[Any], message: str) -> dict[str, Any]:''', '''class GetSketchGeometryInput(CompatInput):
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
    distance_mm: float = Field(gt=0, description="How far the surface runs from the edges.")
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


def _success(result: AdapterResult[Any], message: str) -> dict[str, Any]:''')

sub('''            f"Traced {data.get('count')} points along the picture's {data.get('side')}",
        )

    return 25''', '''            f"Traced {data.get('count')} points along the picture's {data.get('side')}",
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
        return _success(result, f"{data.get('count')} segments in {input_data.sketch_name}")

    @mcp.tool()
    async def create_ruled_surface(input_data: CreateRuledSurfaceInput) -> dict[str, Any]:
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
        Read-only (it suppresses the Shell briefly and restores it).
        Returns: `data` with `below_mm3`, `above_mm3`, `total_mm3`,
        `level_mm`, `axis` and `shell_feature`.

        Args:
            input_data: `level_mm` is required.
        """
        input_data = normalize_input(input_data, MeasureCavityVolumeInput)
        _supports("measure_cavity_volume")
        result = await adapter.measure_cavity_volume(input_data.level_mm, input_data.axis)
        require_success(result, context="Failed to measure the cavity")
        data = result.data or {}
        return _success(
            result,
            f"{data.get('below_mm3')} mm³ below {input_data.level_mm} mm, "
            f"{data.get('above_mm3')} mm³ above",
        )

    return 29''')
p.write_text(t, encoding="utf-8")
print("ok")
