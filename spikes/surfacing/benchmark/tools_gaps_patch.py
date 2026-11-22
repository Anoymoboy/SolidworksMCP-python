"""One-off: tool layer for surfacing-benchmark-gaps."""
from pathlib import Path

p = Path("src/solidworks_mcp/tools/surfacing.py")
t = p.read_text(encoding="utf-8")


def sub(old: str, new: str) -> None:
    global t
    assert old in t, old[:70]
    t = t.replace(old, new, 1)


# -- inputs -------------------------------------------------------------
sub('''    profile: str = Field(description=f"The profile sketch (open or closed). {_SKETCH}")
    path: str = Field(description=f"The path: a sketch, helix or curve. {_SKETCH}")
''', '''    profile: str = Field(description=f"The profile sketch (open or closed). {_SKETCH}")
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
''')
sub('''            "Face fillet: a point in the corner where the fillet goes; without "
            "it SOLIDWORKS picks the side."
        ),
    )
''', '''            "Face fillet: a point in the corner where the fillet goes; without "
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
''')
sub('''class ListSurfaceBodiesInput(CompatInput):
    """Input schema for listing surface bodies (nothing to give)."""
''', '''class ListSurfaceBodiesInput(CompatInput):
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
''')

# -- tools --------------------------------------------------------------
sub('''        profile must meet the path at its start. Needs: an active part, both
        closed with `exit_sketch`. Changes: adds a Surface-Sweep feature and
        a surface body.''', '''        profile must meet the path at its start. Guides (`guide_curves`, or
        model edges by `guide_edge_points_mm`) must touch the profile; with
        `orientation: keep_normal_constant` the profile stays parallel to its
        own plane. Needs: an active part, both
        closed with `exit_sketch`. Changes: adds a Surface-Sweep feature and
        a surface body.''')
sub('''        result = await adapter.create_swept_surface(input_data.profile, input_data.path)''', '''        result = await adapter.create_swept_surface(
            input_data.profile,
            input_data.path,
            input_data.guide_curves,
            input_data.guide_edge_points_mm,
            input_data.orientation,
        )''')
sub('''        trims and joins them. Give `side_point_mm` to pick the corner. For a
        solid's edges use `add_fillet`.''', '''        trims and joins them. Give `side_point_mm` to pick the corner.
        `profile` picks the cross-section (curvature continuous, conic). If a
        face fillet between separate bodies fails, knit them and fillet the
        shared edge. For a solid's edges use `add_fillet`.''')
sub('''            input_data.side_point_mm,
        )
        require_success(result, context="Failed to fillet the surfaces")''', '''            input_data.side_point_mm,
            input_data.profile,
            input_data.rho,
        )
        require_success(result, context="Failed to fillet the surfaces")''')
sub('''            f"{data.get('count')} surface bodies, {data.get('total_area_mm2')} mm²",
        )

    return 22''', '''            f"{data.get('count')} surface bodies, {data.get('total_area_mm2')} mm²",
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

    return 25''')
p.write_text(t, encoding="utf-8")
print("ok")
