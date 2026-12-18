"""Part feature tools: shell, draft, rib, pattern, holes, threads, combine, split and cuts.

Inputs are in millimetres and degrees. Faces are `face_id`s from
`list_faces` or `[x, y, z]` points on them, in mm. Every tool reports the
feature it built and the change it measured (`change`: volume and solid body
count before and after; `measured_change` adds the bounding box). A feature
SOLIDWORKS builds without changing anything is deleted and reported as an
error.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import AdapterResult, SolidWorksAdapter
from ..adapters.solidworks import body_scale as _bs
from ..adapters.solidworks import cut_features as _cf
from ..adapters.solidworks import part_features as _pf
from ..adapters.solidworks import wrap_feature as _wf
from .input_compat import CompatInput
from .modeling import _attach_measured_change, _read_summary
from .tool_boundary import (
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

_FACE = "a face_id from list_faces, or an [x, y, z] point on the face in mm"
_FaceItem = str | list[float]


class AddShellInput(CompatInput):
    """Input schema for a shell.

    Attributes:
        faces_to_remove (list[_FaceItem]): Faces left open.
        thickness_mm (float): Wall thickness.
        outward (bool): Grow the walls outside the part.
    """

    faces_to_remove: list[_FaceItem] = Field(
        default_factory=list,
        description=f"Faces to remove, leaving the part open there: each {_FACE}. "
        "Empty: a closed hollow part",
    )
    thickness_mm: float = Field(description="Wall thickness in mm")
    outward: bool = Field(
        default=False,
        description="Grow the walls outside the part (keeping its inside size) "
        "instead of inside it",
    )

    def model_post_init(self, __context: Any) -> None:
        self.faces_to_remove = _pf.face_items(
            self.faces_to_remove, "faces_to_remove", allow_empty=True
        )
        self.thickness_mm = _pf.positive(self.thickness_mm, "thickness_mm")


class AddDraftInput(CompatInput):
    """Input schema for a draft.

    Attributes:
        faces (list[_FaceItem]): Faces to taper.
        neutral (str | list[float]): Neutral face or plane.
        angle_deg (float): Draft angle.
        reverse (bool): Taper the other way.
    """

    faces: list[_FaceItem] = Field(description=f"Faces to draft: each {_FACE}")
    neutral: str | list[float] = Field(
        description="The face or plane the draft pivots about (it keeps its size): "
        f"{_FACE}, or a reference plane's name such as 'Top Plane'"
    )
    angle_deg: float = Field(description="Draft angle in degrees, above 0 and below 90")
    reverse: bool = Field(
        default=False,
        description="Taper the other way. By default the faces lean outwards away "
        "from the neutral face (adding material); reverse leans them in",
    )

    def model_post_init(self, __context: Any) -> None:
        self.faces = _pf.face_items(self.faces, "faces")
        _pf.neutral_reference(self.neutral)
        self.angle_deg = _pf.normalize_draft_angle(self.angle_deg)


class AddRibInput(CompatInput):
    """Input schema for a rib.

    Attributes:
        thickness_mm (float): Rib thickness.
        both_sides (bool): Centre the thickness on the contour.
        direction (str): parallel or normal to the sketch.
        reverse_material (bool): Grow the rib the other way.
        sketch (str | None): The sketch with the open contour.
    """

    thickness_mm: float = Field(description="Rib thickness in mm")
    both_sides: bool = Field(
        default=True,
        description="Centre the thickness on the sketch line; off: all of it on one side",
    )
    direction: str = Field(
        default="parallel",
        description="'parallel': the rib grows in the sketch plane until it meets "
        "the walls (a gusset drawn across a corner); 'normal': it grows out of the "
        "sketch plane",
    )
    reverse_material: bool = Field(
        default=False,
        description="Grow the rib the other way from its line, when it grows away "
        "from the walls",
    )
    sketch: str | None = Field(
        default=None,
        description="The sketch holding the rib's open contour, e.g. 'Sketch3'; "
        "the sketch closed last when omitted",
    )

    def model_post_init(self, __context: Any) -> None:
        self.thickness_mm = _pf.positive(self.thickness_mm, "thickness_mm")
        self.direction = _pf.normalize_rib_direction(self.direction)


class AddWrapInput(CompatInput):
    """Input schema for wrapping a sketch onto a face.

    Attributes:
        face (str | list[float]): The face: a face_id or a point on it (mm).
        kind (str): emboss, deboss or scribe.
        thickness_mm (float): How far an emboss stands out or a deboss sinks in.
        reverse (bool): Wrap the other way.
        sketch (str | None): The sketch to wrap.
    """

    face: str | list[float] = Field(
        description="The face to wrap onto: a face_id from list_faces or an "
        "[x, y, z] point on it in mm (a cylinder's side, or a flat face)"
    )
    kind: str = Field(
        default="emboss",
        description="'emboss' (raised), 'deboss' (sunk in) or 'scribe' (only "
        "split lines on the face)",
    )
    thickness_mm: float = Field(
        default=1.0,
        description="How far an emboss stands out or a deboss sinks in, mm "
        "(ignored for scribe)",
    )
    reverse: bool = Field(
        default=False, description="Wrap the other way when nothing is built"
    )
    sketch: str | None = Field(
        default=None,
        description="The sketch with the closed contours, e.g. 'Sketch2'; the "
        "sketch closed last when omitted",
    )

    def model_post_init(self, __context: Any) -> None:
        checked = _wf.wrap_request(self.face, self.kind, self.thickness_mm)
        self.face, self.kind = checked["face"], checked["kind"]


_DIRECTION = (
    "a point [x, y, z] in mm on a straight edge of the part (the pattern runs "
    "along it), or a reference axis's or plane's name (along the axis, or the "
    "plane's normal: 'Right Plane' = +X)"
)


class PatternLinearInput(CompatInput):
    """Input schema for a linear pattern.

    Attributes:
        features (list[str]): Features to repeat.
        direction (str | list[float]): First direction.
        count (int): Instances along it, the seed included.
        spacing_mm (float): Distance between instances.
        reverse (bool): Run the other way.
        direction2 (str | list[float] | None): Second direction.
        count2 (int | None): Instances along it.
        spacing2_mm (float | None): Distance along it.
        reverse2 (bool): Run the second direction the other way.
    """

    features: list[str] = Field(
        description="Features to repeat, as the tree names them, e.g. "
        "['Cut-Extrude1'] (a hole's cut, a boss)"
    )
    direction: str | list[float] = Field(description=f"First direction: {_DIRECTION}")
    count: int = Field(
        description="Instances along the first direction, the seed included (2 or more)"
    )
    spacing_mm: float = Field(description="Distance between instances, mm")
    reverse: bool = Field(
        default=False,
        description="Run the other way along the first direction (when the "
        "instances would fall off the part)",
    )
    direction2: str | list[float] | None = Field(
        default=None, description=f"Second direction for a grid: {_DIRECTION}"
    )
    count2: int | None = Field(
        default=None,
        description="Instances along the second direction (with direction2)",
    )
    spacing2_mm: float | None = Field(
        default=None,
        description="Distance along the second direction, mm (with direction2)",
    )
    reverse2: bool = Field(
        default=False, description="Run the second direction the other way"
    )

    def model_post_init(self, __context: Any) -> None:
        _pf.normalize_pattern(
            self.features,
            self.direction,
            self.count,
            self.spacing_mm,
            self.direction2,
            self.count2,
            self.spacing2_mm,
        )


class AddHoleInput(CompatInput):
    """Input schema for Hole Wizard holes.

    Attributes:
        points (list[list[float]]): Hole centres on one planar face.
        hole_type (str): simple, counterbore, countersink or tapped.
        size (str | None): ISO size, e.g. M6 (all but simple).
        diameter_mm (float | None): A simple hole's diameter.
        end (str | None): through_all or blind.
        depth_mm (float | None): Depth of a blind hole.
        thread_depth_mm (float | None): A tapped hole's thread depth.
    """

    points: list[list[float]] = Field(
        description="Hole centres, [x, y, z] in mm, all on one planar face of the "
        "part (1 to 50)"
    )
    hole_type: str = Field(
        default="simple",
        description="'simple' (a drilled hole of diameter_mm), 'counterbore' or "
        "'countersink' (for a screw of size, through all), or 'tapped' (threaded "
        "for size, blind)",
    )
    size: str | None = Field(
        default=None,
        description="ISO metric screw size for counterbore, countersink and tapped "
        "holes, e.g. 'M6'",
    )
    diameter_mm: float | None = Field(
        default=None, description="A simple hole's diameter in mm"
    )
    end: str | None = Field(
        default=None,
        description="'through_all' or 'blind' (with depth_mm). Simple holes take "
        "either; counterbores and countersinks go through; tapped holes are blind",
    )
    depth_mm: float | None = Field(
        default=None,
        description="Depth of a blind hole in mm (to the drill point's start)",
    )
    thread_depth_mm: float | None = Field(
        default=None,
        description="A tapped hole's thread depth in mm, shallower than depth_mm; "
        "default the smaller of twice the size and depth_mm less two pitches",
    )

    def model_post_init(self, __context: Any) -> None:
        _pf.normalize_hole(
            self.points,
            self.hole_type,
            self.size,
            self.diameter_mm,
            self.end,
            self.depth_mm,
            self.thread_depth_mm,
        )


class AddCosmeticThreadInput(CompatInput):
    """Input schema for a cosmetic thread.

    Attributes:
        edge (list[float]): A point on a circular edge.
        size (str): ISO thread size.
        length_mm (float): Thread length.
    """

    edge: list[float] = Field(
        description="[x, y, z] in mm on the circular edge where the thread starts: "
        "a shaft's end or a hole's rim"
    )
    size: str = Field(description="ISO metric thread size, e.g. 'M20'")
    length_mm: float = Field(description="Thread length in mm")

    def model_post_init(self, __context: Any) -> None:
        if not _pf.is_point(self.edge):
            raise ValueError(
                "edge must be an [x, y, z] point in mm on a circular edge."
            )
        self.size = _pf.iso_size(self.size)
        self.length_mm = _pf.positive(self.length_mm, "length_mm")


class ScaleBodyInput(CompatInput):
    """Input schema for scaling a part.

    Attributes:
        factor (float | list[float]): One factor, or [x, y, z].
        about (str): origin or centroid.
    """

    factor: float | list[float] = Field(
        description="Scale factor, e.g. 2 (twice the size), or [x, y, z] per axis"
    )
    about: str = Field(
        default="origin",
        description="Scale about the part 'origin' (default) or the 'centroid'",
    )

    def model_post_init(self, __context: Any) -> None:
        self.about = _bs.scale_request(self.factor, self.about)["about"]


class CombineBodiesInput(CompatInput):
    """Input schema for combining bodies.

    Attributes:
        operation (str): add, subtract or common.
        bodies (list[list[float]]): A point on each body.
        main_body (list[float] | None): The body to keep (subtract).
    """

    operation: str = Field(
        description="'add' (join the bodies into one), 'subtract' (take the bodies "
        "away from main_body) or 'common' (keep only where they overlap)"
    )
    bodies: list[list[float]] = Field(
        description="A point [x, y, z] in mm on a face of each body: two or more for "
        "add and common; the bodies to take away for subtract"
    )
    main_body: list[float] | None = Field(
        default=None,
        description="Subtract only: a point [x, y, z] in mm on the body to keep",
    )

    def model_post_init(self, __context: Any) -> None:
        _pf.normalize_combine(self.operation, self.bodies, self.main_body)


class SplitBodyInput(CompatInput):
    """Input schema for splitting bodies.

    Attributes:
        plane (str): The reference plane to cut with.
    """

    plane: str = Field(
        description="The reference plane to split with, e.g. 'Right Plane' or a "
        "plane made with create_reference_plane"
    )

    def model_post_init(self, __context: Any) -> None:
        self.plane = _pf.plane_name(self.plane)


class CreateCutRevolveInput(CompatInput):
    """Input schema for a revolved cut.

    Attributes:
        angle_deg (float): The angle revolved.
        sketch (str | None): The sketch with the profile and its centreline.
        both_directions (bool): Revolve the angle each way.
        reverse (bool): Revolve the other way.
    """

    angle_deg: float = Field(
        default=360.0, description="Degrees to revolve, more than 0 and up to 360"
    )
    sketch: str | None = Field(
        default=None,
        description="The sketch holding the closed profile to cut and a centreline "
        "on the axis, e.g. 'Sketch2'; the sketch closed last when omitted",
    )
    both_directions: bool = Field(
        default=False, description="Revolve angle_deg each way from the sketch"
    )
    reverse: bool = Field(default=False, description="Revolve the other way")

    def model_post_init(self, __context: Any) -> None:
        self.angle_deg = _cf.cut_angle(self.angle_deg)
        if self.sketch is not None:
            self.sketch = _cf.sketch_name(self.sketch, "sketch")


class CreateCutSweepInput(CompatInput):
    """Input schema for a swept cut.

    Attributes:
        path (str): The path: a sketch or a curve.
        profile (str | None): The closed profile sketch.
        circular_diameter_mm (float | None): A circle swept instead of a profile.
    """

    path: str = Field(
        description="The path: a sketch, a 3D sketch or a curve, as the tree "
        "names it, e.g. 'Sketch2' or 'Helix/Spiral1'"
    )
    profile: str | None = Field(
        default=None,
        description="The closed profile sketch at the path's start; the sketch "
        "closed last that is not the path when omitted",
    )
    circular_diameter_mm: float | None = Field(
        default=None,
        description="Sweep a circle of this diameter (mm) along the path instead of "
        "a profile sketch",
    )

    def model_post_init(self, __context: Any) -> None:
        self.path, self.profile, self.circular_diameter_mm = _cf.sweep_inputs(
            self.path, self.profile, self.circular_diameter_mm
        )


class CreateCutLoftInput(CompatInput):
    """Input schema for a lofted cut.

    Attributes:
        profiles (list[str]): The profile sketches, in order.
    """

    profiles: list[str] = Field(
        description="Two or more closed profile sketches, each on its own plane, "
        "in the order the loft passes through them"
    )

    def model_post_init(self, __context: Any) -> None:
        self.profiles = _cf.loft_profiles(self.profiles)


def _bodies_text(data: dict[str, Any]) -> str:
    bodies = data.get("bodies_after") or []
    volumes = [b.get("volume_mm3") for b in bodies]
    shown = ", ".join(f"{v} mm³" for v in volumes if v is not None)
    return f"{len(bodies)} body(ies)" + (f" ({shown})" if shown else "")


def _reply(result: AdapterResult[Any], message: str) -> dict[str, Any]:
    return {
        "status": "success",
        "message": message,
        "data": result.data,
        "execution_time": result.execution_time,
    }


def _delta_text(data: dict[str, Any]) -> str:
    delta = (data.get("change") or {}).get("volume_delta_mm3")
    return "" if delta is None else f" ({delta:+.3f} mm³)"


async def register_part_feature_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register the part feature tools with FastMCP.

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
    async def add_shell(input_data: AddShellInput) -> dict[str, Any]:
        """Hollow the active part to a wall thickness, leaving chosen faces open (a shell: boxes, cups, housings).

        Pick the faces to remove with `list_faces` (the open top of a box); none
        gives a closed hollow part. Walls grow inside the part unless `outward`.
        A wall of half the part's thinnest size or more is refused. Check the
        volume change against outer minus inner box. Needs: an active part.
        Changes: adds a Shell feature. Returns: `data` with `name`,
        `thickness_mm`, `outward`, `faces_removed` and `change` (volume and body
        count before and after), plus `measured_change`.

        Args:
            input_data: `thickness_mm` is required; `faces_to_remove` (none) and
                `outward` (off) are optional.

        Returns:
            dict[str, Any]: The shell built.
        """
        input_data = normalize_input(input_data, AddShellInput)
        _supports("add_shell")
        before = await _read_summary(adapter)
        result = await adapter.add_shell(
            input_data.faces_to_remove, input_data.thickness_mm, input_data.outward
        )
        require_success(result, context="Failed to shell the part")
        after = await _read_summary(adapter)
        data = result.data or {}
        return _attach_measured_change(
            _reply(
                result,
                f"Shelled to {data.get('thickness_mm')} mm walls: "
                f"{data.get('name')}{_delta_text(data)}",
            ),
            before,
            after,
        )

    @mcp.tool()
    async def add_draft(input_data: AddDraftInput) -> dict[str, Any]:
        """Taper faces of the active part by an angle about a neutral face or plane (draft, for moulding or casting).

        The neutral face (often the bottom, or the parting plane) keeps its
        size; the faces to draft lean by `angle_deg` from it, outwards by
        default (adding material) or inwards with `reverse`. The reply's
        `material` says which way it went. Needs: an active part. Changes: adds
        a Draft feature. Returns: `data` with `name`, `angle_deg`, `neutral`,
        `reverse`, `faces_drafted`, `material` ('added' or 'removed') and
        `change`, plus `measured_change`.

        Args:
            input_data: `faces`, `neutral` and `angle_deg` are required;
                `reverse` (off) is optional.

        Returns:
            dict[str, Any]: The draft built.
        """
        input_data = normalize_input(input_data, AddDraftInput)
        _supports("add_draft")
        before = await _read_summary(adapter)
        result = await adapter.add_draft(
            input_data.faces,
            input_data.neutral,
            input_data.angle_deg,
            input_data.reverse,
        )
        require_success(result, context="Failed to draft the faces")
        after = await _read_summary(adapter)
        data = result.data or {}
        return _attach_measured_change(
            _reply(
                result,
                f"Drafted {data.get('faces_drafted')} face(s) by "
                f"{data.get('angle_deg')}°, material {data.get('material')}: "
                f"{data.get('name')}{_delta_text(data)}",
            ),
            before,
            after,
        )

    @mcp.tool()
    async def add_rib(input_data: AddRibInput) -> dict[str, Any]:
        """Add a rib (a thin web or gusset) to the active part from an open sketch contour.

        Draw the rib's line on a plane through the walls it joins (a line
        across the inside corner of an L for a gusset), close the sketch, then
        call this: the rib grows in the sketch plane until it meets the walls.
        If nothing is built, try `reverse_material`. Needs: an active part and
        the sketch. Changes: adds a Rib feature. Returns: `data` with `name`,
        `sketch`, `thickness_mm`, `both_sides`, `direction`,
        `reverse_material` and `change`, plus `measured_change`.

        Args:
            input_data: `thickness_mm` is required; `both_sides` (on),
                `direction` ('parallel'), `reverse_material` (off) and `sketch`
                (the last one) are optional.

        Returns:
            dict[str, Any]: The rib built.
        """
        input_data = normalize_input(input_data, AddRibInput)
        _supports("add_rib")
        before = await _read_summary(adapter)
        result = await adapter.add_rib(
            input_data.thickness_mm,
            input_data.both_sides,
            input_data.direction,
            input_data.reverse_material,
            input_data.sketch,
        )
        require_success(result, context="Failed to add the rib")
        after = await _read_summary(adapter)
        data = result.data or {}
        return _attach_measured_change(
            _reply(
                result,
                f"Added a {data.get('thickness_mm')} mm rib from "
                f"{data.get('sketch')}: {data.get('name')}{_delta_text(data)}",
            ),
            before,
            after,
        )

    @mcp.tool()
    async def add_wrap(input_data: AddWrapInput) -> dict[str, Any]:
        """Wrap a closed sketch onto a face of the active part: raised (emboss), sunk in (deboss) or split lines (scribe).

        For a label or logo on a cylinder: draw closed contours on a plane
        facing the face (Top Plane over a cylinder lying along z), close the
        sketch, then call this with a point on the face. The sketch keeps its
        size measured along the curved face. An emboss or deboss is judged
        by the volume change and a scribe by the faces it adds: a wrap that
        changes nothing is deleted and reported. Needs: an active part and
        the sketch. Changes: adds a Wrap feature. Returns: `data` with
        `name`, `sketch`, `kind`, `thickness_mm`, `reverse`, and `change`
        (emboss, deboss) or `faces_before` and `faces_after` (scribe), plus
        `measured_change`.

        Args:
            input_data: `face` is required; `kind` ('emboss'),
                `thickness_mm` (1), `reverse` (off) and `sketch` (the last
                one) are optional.

        Returns:
            dict[str, Any]: The wrap built.
        """
        input_data = normalize_input(input_data, AddWrapInput)
        _supports("add_wrap")
        before = await _read_summary(adapter)
        result = await adapter.add_wrap(
            input_data.face,
            input_data.kind,
            input_data.thickness_mm,
            input_data.reverse,
            input_data.sketch,
        )
        require_success(result, context="Failed to wrap the sketch")
        after = await _read_summary(adapter)
        data = result.data or {}
        return _attach_measured_change(
            _reply(
                result,
                f"Wrapped {data.get('sketch')} onto the face ({data.get('kind')}): "
                f"{data.get('name')}{_delta_text(data)}",
            ),
            before,
            after,
        )

    @mcp.tool()
    async def pattern_linear(input_data: PatternLinearInput) -> dict[str, Any]:
        """Repeat features of the active part in a row, or a grid with a second direction (linear pattern).

        Give the seed features by name (`list_features`), a direction (a point on
        a straight edge, or an axis or plane name), the number of instances
        including the seed, and the spacing; add `direction2`, `count2` and
        `spacing2_mm` for a grid. Cuts and bosses both pattern. If the instances
        fall off the part nothing changes: the pattern is removed and reported,
        and `reverse` runs it the other way. Needs: an active part. Changes:
        adds a linear pattern. Returns: `data` with `name`, `features`,
        `instances`, `count`, `spacing_mm`, `count2`, `spacing2_mm` and
        `change`, plus `measured_change`.

        Args:
            input_data: `features`, `direction`, `count` and `spacing_mm` are
                required; the second direction and the reverse flags are optional.

        Returns:
            dict[str, Any]: The pattern built.
        """
        input_data = normalize_input(input_data, PatternLinearInput)
        _supports("pattern_linear")
        before = await _read_summary(adapter)
        result = await adapter.pattern_linear(
            input_data.features,
            input_data.direction,
            input_data.count,
            input_data.spacing_mm,
            input_data.reverse,
            input_data.direction2,
            input_data.count2,
            input_data.spacing2_mm,
            input_data.reverse2,
        )
        require_success(result, context="Failed to pattern the features")
        after = await _read_summary(adapter)
        data = result.data or {}
        return _attach_measured_change(
            _reply(
                result,
                f"Patterned {', '.join(data.get('features') or [])} into "
                f"{data.get('instances')} instances: {data.get('name')}"
                f"{_delta_text(data)}",
            ),
            before,
            after,
        )

    @mcp.tool()
    async def add_hole(input_data: AddHoleInput) -> dict[str, Any]:
        """Drill standard ISO holes in the active part with the Hole Wizard: simple, counterbored, countersunk or tapped, at one or more centres.

        Give the hole centres on one flat face (`list_faces`) and the type: a
        `simple` hole by `diameter_mm` (through all, or `blind` with `depth_mm`),
        a `counterbore` or `countersink` for a screw `size` such as 'M6' (through
        all), or a `tapped` hole of `size` (blind, with a cosmetic thread). The
        reply reads back what SOLIDWORKS made (tap drill, counterbore and
        countersink sizes) and each centre. For a row of holes, give every
        centre, or one hole and `pattern_linear`. Needs: an active part.
        Changes: adds a Hole Wizard feature. Returns: `data` with `name`,
        `hole_type`, `size`, `count`, `centres_mm`, `read_back` and `change`,
        plus `measured_change`.

        Args:
            input_data: `points` is required, with `diameter_mm` (simple) or
                `size`; `end`, `depth_mm` and `thread_depth_mm` as the type needs.

        Returns:
            dict[str, Any]: The holes made.
        """
        input_data = normalize_input(input_data, AddHoleInput)
        _supports("add_hole")
        before = await _read_summary(adapter)
        result = await adapter.add_hole(
            input_data.points,
            input_data.hole_type,
            input_data.size,
            input_data.diameter_mm,
            input_data.end,
            input_data.depth_mm,
            input_data.thread_depth_mm,
        )
        require_success(result, context="Failed to make the holes")
        after = await _read_summary(adapter)
        data = result.data or {}
        return _attach_measured_change(
            _reply(
                result,
                f"Made {data.get('count')} {data.get('size')} {data.get('hole_type')} "
                f"hole(s): {data.get('name')}{_delta_text(data)}",
            ),
            before,
            after,
        )

    @mcp.tool()
    async def add_cosmetic_thread(input_data: AddCosmeticThreadInput) -> dict[str, Any]:
        """Mark an ISO thread on a shaft end or a hole rim as a cosmetic thread (drawn, not modelled).

        Give a point on the circular edge where the thread starts, the thread
        size and its length. The geometry does not change; drawings show the
        thread and its callout. Tapped holes from `add_hole` already carry one.
        Needs: an active part. Changes: adds a Cosmetic Thread. Returns: `data`
        with `name`, `size`, `callout`, `length_mm` and `minor_diameter_mm` as
        SOLIDWORKS reads them back, and `edge_radius_mm`.

        Args:
            input_data: `edge`, `size` and `length_mm` are required.

        Returns:
            dict[str, Any]: The thread added.
        """
        input_data = normalize_input(input_data, AddCosmeticThreadInput)
        _supports("add_cosmetic_thread")
        result = await adapter.add_cosmetic_thread(
            input_data.edge, input_data.size, input_data.length_mm
        )
        require_success(result, context="Failed to add the cosmetic thread")
        data = result.data or {}
        return _reply(
            result,
            f"Added cosmetic thread {data.get('callout')} {data.get('length_mm')} mm "
            f"long: {data.get('name')}",
        )

    @mcp.tool()
    async def scale_body(input_data: ScaleBodyInput) -> dict[str, Any]:
        """Scale the active part's bodies by a factor (one, or per axis), checked by the volume.

        For shrink allowance on a casting or mould, a model drawn in the
        wrong unit, or a scaled prototype. The volume must change by the
        product of the factors, or the scale is reported as not taken.
        Needs: an active part with a solid body. Changes: adds a Scale
        feature. Returns: `data` with `feature`, `factors`, `about`,
        `volume_before_mm3`, `volume_after_mm3` and `volume_ratio`.

        Args:
            input_data: `factor` is required; `about` optional.

        Returns:
            dict[str, Any]: The scale, read back.
        """
        input_data = normalize_input(input_data, ScaleBodyInput)
        _supports("scale_body")
        result = await adapter.scale_body(input_data.factor, input_data.about)
        require_success(result, context="Failed to scale the part")
        data = result.data or {}
        return _reply(
            result,
            f"Scaled the part x{data.get('factors')} about the {data.get('about')}: "
            f"{data.get('volume_before_mm3')} -> {data.get('volume_after_mm3')} mm³",
        )

    @mcp.tool()
    async def combine_bodies(input_data: CombineBodiesInput) -> dict[str, Any]:
        """Combine solid bodies of the active part: add them into one, subtract some from another, or keep their common volume.

        Name each body by a point on one of its faces (build separate bodies with
        `create_extrusion` and `merge_result: false`). `add` and `common` take two
        or more bodies; `subtract` keeps `main_body` and takes the others away.
        The reply lists the bodies left and their volumes. Needs: an active
        multi-body part. Changes: adds a Combine feature. Returns: `data` with
        `name`, `operation`, `main_body`, `bodies`, `bodies_after` (`name`,
        `volume_mm3`) and `change`, plus `measured_change`.

        Args:
            input_data: `operation` and `bodies` are required; `main_body` for
                subtract.

        Returns:
            dict[str, Any]: The combine built.
        """
        input_data = normalize_input(input_data, CombineBodiesInput)
        _supports("combine_bodies")
        before = await _read_summary(adapter)
        result = await adapter.combine_bodies(
            input_data.operation, input_data.bodies, input_data.main_body
        )
        require_success(result, context="Failed to combine the bodies")
        after = await _read_summary(adapter)
        data = result.data or {}
        return _attach_measured_change(
            _reply(
                result,
                f"{str(data.get('operation')).capitalize()}: {data.get('name')}, "
                f"{_bodies_text(data)} left",
            ),
            before,
            after,
        )

    @mcp.tool()
    async def split_body(input_data: SplitBodyInput) -> dict[str, Any]:
        """Split the solid bodies of the active part with a reference plane, keeping every piece as a body.

        Every body the plane passes through is cut in two; the pieces stay in
        the part (use `get_body_mass_properties` or the reply's `bodies_after`
        to see them). Needs: an active part. Changes: adds a Split feature.
        Returns: `data` with `name`, `plane`, `bodies_after` (`name`,
        `volume_mm3`) and `change`, plus `measured_change`.

        Args:
            input_data: `plane` is required.

        Returns:
            dict[str, Any]: The split built.
        """
        input_data = normalize_input(input_data, SplitBodyInput)
        _supports("split_body")
        before = await _read_summary(adapter)
        result = await adapter.split_body(input_data.plane)
        require_success(result, context="Failed to split the bodies")
        after = await _read_summary(adapter)
        data = result.data or {}
        return _attach_measured_change(
            _reply(
                result,
                f"Split with {data.get('plane')}: {data.get('name')}, "
                f"{_bodies_text(data)}",
            ),
            before,
            after,
        )

    async def _cut_reply(
        result: AdapterResult[Any], what: str, before: Any
    ) -> dict[str, Any]:
        after = await _read_summary(adapter)
        data = result.data or {}
        return _attach_measured_change(
            _reply(result, f"Cut {what}: {data.get('name')}{_delta_text(data)}"),
            before,
            after,
        )

    @mcp.tool()
    async def create_cut_revolve(input_data: CreateCutRevolveInput) -> dict[str, Any]:
        """Cut the active part by revolving a closed sketch about its centreline (a groove in a shaft).

        Draw the material to remove as a closed profile and a centreline on the
        axis in one sketch, close it, then call this. Check the volume removed
        against a hand value (a groove: pi (R^2 - r^2) width). Needs: an
        active part and the sketch. Changes: adds a Cut-Revolve feature.
        Returns: `data` with `name`, `sketch`, `angle_deg`, `both_directions`,
        `reverse` and `change`, plus `measured_change`.

        Args:
            input_data: All optional: `angle_deg` (360), `sketch` (the last),
                `both_directions` and `reverse` (off).

        Returns:
            dict[str, Any]: The cut built.
        """
        input_data = normalize_input(input_data, CreateCutRevolveInput)
        _supports("create_cut_revolve")
        before = await _read_summary(adapter)
        result = await adapter.create_cut_revolve(
            input_data.angle_deg,
            input_data.sketch,
            input_data.both_directions,
            input_data.reverse,
        )
        require_success(result, context="Failed to cut by revolving")
        return await _cut_reply(result, "by revolving", before)

    @mcp.tool()
    async def create_cut_sweep(input_data: CreateCutSweepInput) -> dict[str, Any]:
        """Cut the active part by sweeping a closed profile, or a circle, along a path sketch or curve (a channel, a slot, a thread).

        Draw the path as one sketch and the closed profile at its start as
        another, or give `circular_diameter_mm` and no profile. The path may
        also be a 3D sketch or a curve: a thread is a `create_helix` on the
        shaft and the groove's section where the helix starts. Needs: an
        active part and the sketches. Changes: adds a Cut-Sweep feature.
        Returns: `data` with `name`, `path`, `profile`,
        `circular_diameter_mm` and `change`, plus `measured_change`.

        Args:
            input_data: `path` is required; `profile` (the last other sketch)
                or `circular_diameter_mm`, not both.

        Returns:
            dict[str, Any]: The cut built.
        """
        input_data = normalize_input(input_data, CreateCutSweepInput)
        _supports("create_cut_sweep")
        before = await _read_summary(adapter)
        result = await adapter.create_cut_sweep(
            input_data.path, input_data.profile, input_data.circular_diameter_mm
        )
        require_success(result, context="Failed to cut by sweeping")
        return await _cut_reply(result, "by sweeping", before)

    @mcp.tool()
    async def create_cut_loft(input_data: CreateCutLoftInput) -> dict[str, Any]:
        """Cut the active part by lofting through two or more closed profile sketches (a tapered pocket).

        Put each profile on its own plane (`create_reference_plane`) and list
        them in order. Check the volume removed against a hand value (a
        square taper: the frustum h/3 (A1 + A2 + sqrt(A1 A2))). Needs: an
        active part and the sketches. Changes: adds a Cut-Loft feature.
        Returns: `data` with `name`, `profiles` and `change`, plus
        `measured_change`.

        Args:
            input_data: `profiles` (two or more sketch names) is required.

        Returns:
            dict[str, Any]: The cut built.
        """
        input_data = normalize_input(input_data, CreateCutLoftInput)
        _supports("create_cut_loft")
        before = await _read_summary(adapter)
        result = await adapter.create_cut_loft(input_data.profiles)
        require_success(result, context="Failed to cut by lofting")
        return await _cut_reply(result, "by lofting", before)

    return 13
