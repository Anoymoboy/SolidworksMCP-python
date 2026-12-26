"""Modeling tools for SolidWorks MCP Server.

Provides tools for creating and manipulating SolidWorks models, including parts,
assemblies, drawings, and features like extrusions, revolves, etc.
"""

import math
from typing import Annotated, Any, Literal

from fastmcp import FastMCP
from pydantic import BaseModel, Field

from ..adapters.base import (
    AdapterResult,
    ExtrusionParameters,
    LoftParameters,
    RevolveParameters,
    SolidWorksAdapter,
    SweepParameters,
)
from ..adapters.solidworks import component_patterns as _cp
from ..adapters.solidworks import exploded_views as _ev
from ..adapters.solidworks import mates as _mt
from ..adapters.solidworks import reference_axis as _ra
from ..adapters.solidworks.configurations import config_name, normalize_scope
from ..adapters.solidworks.mold_cavity import cavity_request
from .input_compat import CompatInput
from .tool_boundary import (
    InvalidInputError,
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

# Input schemas using Python 3.14 built-in types


def _result_value(data: Any, *keys: str, default: Any = None) -> Any:
    """Build internal result value.

    Args:
        data (Any): The data value.
        *keys (str): Additional positional arguments forwarded to the call.
        default (Any): Fallback value returned when the operation fails. Defaults to None.

    Returns:
        Any: The result produced by the operation.
    """
    if isinstance(data, dict):
        for key in keys:
            if key in data and data[key] is not None:
                return data[key]
        return default

    for key in keys:
        if hasattr(data, key):
            value = getattr(data, key)
            if value is not None:
                return value
    return default


def _dimension_units(result: Any) -> str:
    """The unit ``get_dimension`` read in: from its data or metadata, else mm."""
    units = _result_value(result.data, "units")
    if units is None and isinstance(result.metadata, dict):
        units = result.metadata.get("units")
    return str(units or "mm")


async def _read_summary(adapter: Any) -> AdapterResult[dict[str, Any]] | None:
    """Read the geometry summary, or ``None`` if the adapter has no such read.

    Args:
        adapter: The active adapter.

    Returns:
        AdapterResult[dict[str, Any]] | None: The summary result.
    """
    reader = getattr(adapter, "get_model_geometry_summary", None)
    if reader is None:
        return None
    result: AdapterResult[dict[str, Any]] = await reader()
    return result


def _box_size(summary: dict[str, Any]) -> Any:
    """Return a summary's bounding-box size ``[x, y, z]``, or ``None``."""
    box = summary.get("bounding_box_mm")
    return box.get("size") if isinstance(box, dict) else None


def _attach_measured_change(
    reply: dict[str, Any],
    before: AdapterResult[dict[str, Any]] | None,
    after: AdapterResult[dict[str, Any]] | None,
) -> dict[str, Any]:
    """Add the feature's measured volume and size change to its reply.

    Best-effort: when the "before" read failed (or the adapter has none) the
    reply is returned unchanged; anything else unmeasurable is ``None`` with a
    ``note``. A feature that succeeded without changing the volume gets a
    ``warning``, since that is how SolidWorks reports a silent no-op.

    Args:
        reply: The feature tool's success reply.
        before: Summary read before the feature.
        after: Summary read after the feature.

    Returns:
        dict[str, Any]: ``reply``, with ``measured_change`` when measurable.
    """
    if before is None or not before.is_success:
        return reply
    old = before.data or {}
    new = (after.data or {}) if after is not None and after.is_success else None
    volume_before = old.get("volume_mm3")
    volume_after = new.get("volume_mm3") if new is not None else None
    numbers = (int, float)
    delta = (
        round(volume_after - volume_before, 4)
        if isinstance(volume_before, numbers) and isinstance(volume_after, numbers)
        else None
    )
    change: dict[str, Any] = {
        "volume_before_mm3": volume_before,
        "volume_after_mm3": volume_after,
        "volume_delta_mm3": delta,
        "bounding_box_before_mm": _box_size(old),
        "bounding_box_after_mm": _box_size(new) if new is not None else None,
        "solid_body_count_before": old.get("solid_body_count"),
        "solid_body_count_after": (
            new.get("solid_body_count") if new is not None else None
        ),
    }
    if new is None:
        error = after.error if after is not None else None
        change["note"] = f"Could not read the model after the feature: {error}"
    elif delta is None:
        change["note"] = "Volume is not determinable with the active adapter"
    reply["measured_change"] = change
    if delta == 0:
        reply["warning"] = (
            "The feature reported success but changed no volume; SolidWorks "
            "may have accepted it without doing anything. Check the sketch, "
            "the direction and the depth."
        )
    return reply


class CreateRouteInput(BaseModel, extra="forbid", strict=True, allow_inf_nan=False):
    """A connector and the ordered waypoints of an electrical harness."""

    connector_path: str = Field(
        pattern=r"\.[sS][lL][dD]([pP][rR][tT]|[aA][sS][mM])$",
        description="Existing Routing connector part or assembly",
    )
    points_mm: list[Annotated[list[float], Field(min_length=3, max_length=3)]] = Field(
        min_length=1, description="Ordered [x, y, z] waypoints in mm"
    )
    configuration: str = Field(
        default="", description="Connector configuration, empty for the default"
    )
    relative_to_stub: bool = Field(
        default=True, description="Measure all waypoints from the connector stub end"
    )
    end_component: str | None = Field(
        default=None,
        min_length=1,
        description="Existing top-level connector name from list_components or insert_component",
    )


class OpenModelInput(CompatInput):
    """Input schema for opening a SolidWorks model.

    Attributes:
        file_path (str): The file path value.
    """

    file_path: str = Field(
        description="Full path to the SolidWorks file (.sldprt, .sldasm, .slddrw)"
    )


class CreatePartInput(CompatInput):
    """Input schema for creating a new SolidWorks part.

    Attributes:
        material (str | None): The material value.
        name (str): The name value.
        template (str | None): The template value.
        units (str | None): The units value.
    """

    name: str = Field(description="Name for the new part")
    template: str | None = Field(
        default=None,
        description=(
            "Part template (.prtdot) path; omit to use the SolidWorks default"
        ),
    )
    units: str | None = Field(default=None, description="Document units")
    material: str | None = Field(default=None, description="Material name")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the create part input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.

        Raises:
            ValueError: Name is required.
        """
        if not self.name.strip():
            raise ValueError("name is required")


class CreateExtrusionInput(CompatInput):
    """Input schema for creating an extrusion feature.

    Attributes:
        both_directions (bool): The both directions value.
        depth (float): The depth value.
        direction (str): The direction value.
        draft_angle (float): The draft angle value.
        end_condition (str): The end condition value.
        merge_result (bool): The merge result value.
        reverse (bool | None): The reverse value.
        reverse_direction (bool): The reverse direction value.
        sketch_name (str | None): The sketch to extrude; the one closed last
            when left out.
        thin_feature (bool): The thin feature value.
        thin_thickness (float | None): The thin thickness value.
        thin_side (str): The side a thin wall grows on.
    """

    sketch_name: str | None = Field(
        default=None,
        description=(
            "The sketch to extrude, e.g. 'Sketch2'; left out, the sketch "
            "`exit_sketch` closed last"
        ),
    )
    depth: float = Field(description="Extrusion depth in millimeters")
    direction: str = Field(default="blind", description="Extrusion direction")
    reverse: bool | None = Field(default=None, description="Reverse direction alias")
    draft_angle: float = Field(
        default=0.0,
        description=(
            "Draft angle in degrees: every wall of the extrusion leans by it. The "
            "reply's draft_outward says which way; use add_draft to pick the way"
        ),
    )
    reverse_direction: bool = Field(
        default=False, description="Reverse extrusion direction"
    )
    both_directions: bool = Field(
        default=False,
        description=(
            "Extrude symmetrically about the sketch plane (mid-plane): `depth` is "
            "the total thickness, half on each side"
        ),
    )
    thin_feature: bool = Field(
        default=False,
        description=(
            "Make a thin wall of `thin_thickness` from the sketch's outline; the "
            "sketch may be an open chain (a bent plate's centreline)"
        ),
    )
    thin_thickness: float | None = Field(
        default=None, description="Wall thickness in mm; required with thin_feature"
    )
    thin_side: Literal["one_side", "other_side", "mid_plane"] = Field(
        default="one_side",
        description=(
            "Which side of the sketch line the thin wall grows on: one_side, "
            "other_side, or mid_plane (half each side)"
        ),
    )
    end_condition: str = Field(default="Blind", description="End condition type")
    merge_result: bool = Field(default=True, description="Merge with existing geometry")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the create extrusion input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.

        Raises:
            ValueError: A depth that is not positive, a cut, a thin wall with
                no thickness, or one its draft would taper away.
        """
        if self.depth <= 0:
            raise ValueError("depth must be positive")
        if self.direction.strip().lower() == "cut":
            raise ValueError(
                "create_extrusion only adds material; use create_cut_extrude to cut"
            )
        if self.sketch_name is not None and not self.sketch_name.strip():
            self.sketch_name = None
        if self.reverse is not None:
            self.reverse_direction = self.reverse
        if self.thin_feature and not (self.thin_thickness and self.thin_thickness > 0):
            raise ValueError("thin_feature needs a positive thin_thickness (mm)")
        if self.thin_feature and self.thin_thickness and self.draft_angle:
            # Both faces of the wall lean in, so it runs out at a knife edge.
            depth = self.depth / 2 if self.both_directions else self.depth
            slope = 2 * math.tan(math.radians(abs(self.draft_angle)))
            if depth * slope >= self.thin_thickness:
                raise ValueError(
                    f"a {self.thin_thickness:g} mm wall drafted "
                    f"{self.draft_angle:g} degrees on both faces runs out after "
                    f"{self.thin_thickness / slope:.1f} mm, short of the "
                    f"{depth:g} mm asked for; use less draft or a thicker wall"
                )


class CreateRevolveInput(CompatInput):
    """Input schema for creating a revolve feature.

    Attributes:
        angle (float): The angle value.
        axis_entity (str): The axis entity value.
        both_directions (bool): The both directions value.
        direction (str): The direction value.
        merge_result (bool): The merge result value.
        reverse_direction (bool): The reverse direction value.
        sketch_name (str): The sketch name value.
        thin_feature (bool): The thin feature value.
        thin_thickness (float | None): The thin thickness value.
    """

    sketch_name: str = Field(description="Sketch name to revolve")
    axis_entity: str = Field(description="Axis entity for the revolve")
    angle: float = Field(description="Revolve angle in degrees")
    direction: str = Field(default="one_direction", description="Revolve direction")
    reverse_direction: bool = Field(
        default=False, description="Reverse revolve direction"
    )
    both_directions: bool = Field(
        default=False, description="Revolve in both directions"
    )
    thin_feature: bool = Field(default=False, description="Create as thin wall feature")
    thin_thickness: float | None = Field(
        default=None, description="Wall thickness in mm; required with thin_feature"
    )
    merge_result: bool = Field(default=True, description="Merge with existing geometry")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the create revolve input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.

        Raises:
            ValueError: An angle that is not positive, or a thin wall with no
                thickness.
        """
        if self.angle <= 0:
            raise ValueError("angle must be positive")
        if self.thin_feature and not (self.thin_thickness and self.thin_thickness > 0):
            raise ValueError("thin_feature needs a positive thin_thickness (mm)")


class CreateSweepInput(CompatInput):
    """Input schema for creating a sweep feature.

    Attributes:
        merge_result (bool): The merge result value.
        path (str): The path value.
        twist_along_path (bool): The twist along path value.
        twist_angle (float): The twist angle value.
    """

    path: str = Field(description="Name or ID of the sweep path")
    twist_along_path: bool = Field(default=False, description="Twist along path")
    twist_angle: float = Field(default=0.0, description="Twist angle in degrees")
    merge_result: bool = Field(default=True, description="Merge with existing geometry")
    profile: str | None = Field(
        default=None,
        description=(
            "The closed profile sketch; by default the last sketch drawn "
            "that is not the path."
        ),
    )
    guide_curves: list[str] | None = Field(
        default=None,
        description="Guide sketches or curves the profile follows (they must touch it).",
    )
    guide_edge_points_mm: list[list[float]] | None = Field(
        default=None,
        description="Model edges used as guides: a point on each, [x, y, z] in mm.",
    )
    orientation: Literal[
        "follow_path",
        "keep_normal_constant",
        "follow_path_and_first_guide",
        "follow_first_and_second_guide",
    ] = Field(
        default="follow_path",
        description="How the profile turns along the path; ignored with a twist.",
    )


class CreateLoftInput(CompatInput):
    """Input schema for creating a loft feature.

    Attributes:
        end_tangent (str | None): The end tangent value.
        guide_curves (list[str] | None): The guide curves value.
        merge_result (bool): The merge result value.
        profiles (list[str]): The profiles value.
        start_tangent (str | None): The start tangent value.
    """

    profiles: list[str] = Field(description="List of profile names or IDs")
    guide_curves: list[str] | None = Field(
        default=None, description="List of guide curve names or IDs"
    )
    start_tangent: str | None = Field(
        default=None, description="Start tangent condition"
    )
    end_tangent: str | None = Field(default=None, description="End tangent condition")
    merge_result: bool = Field(default=True, description="Merge with existing geometry")


class GetDimensionInput(CompatInput):
    """Input schema for getting a dimension value.

    Attributes:
        dimension_name (str | None): The dimension name value.
        name (str | None): The name value.
    """

    name: str | None = Field(
        default=None,
        description="Dimension name (e.g., 'D1@Sketch1', 'D1@Boss-Extrude1')",
    )
    dimension_name: str | None = Field(default=None, description="Dimension name alias")
    configuration: str | None = Field(
        default=None,
        description="Read the value in this configuration (list_configurations) "
        "without changing the active one; the active configuration when omitted",
    )

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the get dimension input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.

        Raises:
            ValueError: Name is required.
        """
        if self.name is None:
            self.name = self.dimension_name
        if not self.name:
            raise ValueError("name is required")
        if self.configuration is not None:
            self.configuration = config_name(self.configuration, "configuration")


#: The unit names ``set_dimension`` accepts, and what the adapter calls them.
_DIMENSION_UNIT_NAMES = {
    **dict.fromkeys(
        ("mm", "millimeter", "millimeters", "millimetre", "millimetres"), "mm"
    ),
    **dict.fromkeys(("deg", "degree", "degrees", "°"), "deg"),
}


class SetDimensionInput(CompatInput):
    """Input schema for setting a dimension value.

    Attributes:
        dimension_name (str | None): The dimension name value.
        name (str | None): The name value.
        units (str | None): The units value.
        value (float): The value value.
    """

    name: str | None = Field(
        default=None,
        description="Dimension name (e.g., 'D1@Sketch1', 'D1@Boss-Extrude1')",
    )
    dimension_name: str | None = Field(default=None, description="Dimension name alias")
    value: float = Field(
        description="New dimension value: millimetres for a length, degrees for an "
        "angle, a whole number for a count of instances"
    )
    units: str | None = Field(
        default=None,
        description="Leave out: the dimension's own type sets the unit. 'mm' or "
        "'deg' is checked against it; any other unit is refused",
    )
    configurations: str | list[str] | None = Field(
        default=None,
        description="Where the value applies: 'this' (the active configuration, "
        "the default), 'all', or a list of configuration names. The value is read "
        "back in each one",
    )

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the set dimension input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.

        Raises:
            ValueError: Name is required.
        """
        if self.name is None:
            self.name = self.dimension_name
        if not self.name:
            raise ValueError("name is required")
        if self.units is not None:
            unit = _DIMENSION_UNIT_NAMES.get(self.units.strip().lower())
            if unit is None:
                raise ValueError(
                    f"units {self.units!r} is not used: value is always millimetres "
                    "for a length and degrees for an angle; convert it and leave "
                    "units out"
                )
            self.units = unit
        if self.configurations is not None:
            scope, names = normalize_scope(self.configurations)
            self.configurations = names if scope == "named" else scope


class SetUnitsInput(CompatInput):
    """Input schema for setting the active document's unit system.

    Attributes:
        unit_system (str): Target linear unit - ``mm``, ``cm``, ``m``, ``in``
            or ``ft`` (aliases such as ``inch`` / ``millimeters`` accepted).
    """

    unit_system: str = Field(description="Linear unit system: mm, cm, m, in, or ft")

    def model_post_init(self, __context: Any) -> None:
        if not self.unit_system.strip():
            raise ValueError("unit_system is required")


class CloseModelInput(CompatInput):
    """Input schema for closing a model.

    Attributes:
        save (bool): The save value.
    """

    save: bool = Field(default=False, description="Save the model before closing")


class CreateCutExtrudeInput(CompatInput):
    """Input schema for creating a cut-extrude feature.

    Attributes:
        depth (float): Cut depth in millimeters.
        draft_angle (float): Draft angle in degrees.
        end_condition (str): End condition type.
        reverse (bool | None): Alias of ``reverse_direction``.
        reverse_direction (bool): Reverse cut direction.
        both_directions (bool): With ``"ThroughAll"``, cut both ways.
        sketch_name (str | None): Sketch to cut from.
    """

    depth: float = Field(description="Cut depth in millimeters")
    draft_angle: float = Field(
        default=0.0,
        description=(
            "Draft angle in degrees: every wall of the cut leans by it. The reply's "
            "draft_outward says which way"
        ),
    )
    reverse: bool | None = Field(default=None, description="Reverse direction alias")
    reverse_direction: bool = Field(
        default=False,
        description=(
            "Cut against the sketch normal instead of along it. Usually not "
            "needed: if the requested direction finds no material, the cut is "
            "retried the other way and the reply sets direction_flipped"
        ),
    )
    end_condition: str = Field(
        default="Blind",
        description=(
            "'Blind' (cut 'depth' mm), 'ThroughAll' (through the body, one "
            "way) or 'ThroughAllBoth' (through the body both ways, for a "
            "sketch inside the body)"
        ),
    )
    both_directions: bool = Field(
        default=False,
        description=(
            "With end_condition 'ThroughAll', cut through the body both ways "
            "(same as 'ThroughAllBoth'); refused with 'Blind'"
        ),
    )
    sketch_name: str | None = Field(
        default=None,
        description=(
            "Sketch to cut from, e.g. 'Sketch3'. If omitted, the sketch most "
            "recently created/exited in this session is used, but only if it "
            "still exists in the model — there is no other fallback. Pass "
            "this explicitly whenever more than one unconsumed sketch could "
            "exist, or after any operation that might have changed the "
            "active sketch."
        ),
    )

    def model_post_init(self, __context: Any) -> None:
        if self.reverse is not None:
            self.reverse_direction = self.reverse
        if self.depth <= 0:
            raise ValueError("depth must be positive")


class AddFilletInput(CompatInput):
    """Input schema for adding a fillet feature.

    Attributes:
        edge_names (list[str]): Edge names to fillet.
        radius (float): Fillet radius in millimeters.
    """

    radius: float = Field(description="Fillet radius in millimeters")
    edge_names: list[str] = Field(
        default_factory=list,
        description=(
            "Edges (or faces) to fillet. Accepts a topology name (e.g. "
            "'Edge<1>'), a coordinate hint in metres ('x,y,z') to select the "
            "nearest edge, or 'face:x,y,z' to select a whole face — which "
            "fillets every edge bounding it in one call. Prefer 'face:' over "
            "a coordinate on an edge that sits exactly on a shared boundary "
            "between two faces (e.g. a hole rim flush with a flat face): the "
            "nearest-edge match there can silently resolve to a different, "
            "unrelated edge. Leave empty to use whatever is *currently "
            "selected* in the live SolidWorks UI (e.g. entities read back "
            "via get_selected_entities and left selected) without touching "
            "the selection — this is the most reliable option when the user "
            "has hand-picked specific edges, since it never round-trips "
            "through coordinates. Falls back to filleting all edges only if "
            "nothing at all is selected."
        ),
    )

    def model_post_init(self, __context: Any) -> None:
        if self.radius <= 0:
            raise ValueError("radius must be positive")


class AddChamferInput(CompatInput):
    """Input schema for adding a chamfer feature.

    Attributes:
        distance (float): Chamfer distance in millimeters.
        edge_names (list[str]): Edge names to chamfer.
        angle (float): Chamfer angle in degrees.
        flip (bool): Measure the distance along the other face.
    """

    distance: float = Field(
        description="Chamfer distance in millimeters, along one of the edge's faces"
    )
    angle: float = Field(
        default=45.0,
        description=(
            "Chamfer angle in degrees, between 0 and 90; 45 makes both legs "
            "equal to distance"
        ),
    )
    flip: bool = Field(
        default=False,
        description=(
            "Measure distance along the edge's other face (swaps the long and "
            "short legs of an angled chamfer)"
        ),
    )
    edge_names: list[str] = Field(
        default_factory=list,
        description=(
            "Edges (or faces) to chamfer. Accepts a topology name (e.g. "
            "'Edge<1>'), a coordinate hint in metres ('x,y,z') to select the "
            "nearest edge, or 'face:x,y,z' to select a whole face — which "
            "chamfers every edge bounding it in one call. Prefer 'face:' over "
            "a coordinate on an edge that sits exactly on a shared boundary "
            "between two faces (e.g. a hole rim flush with a flat face): the "
            "nearest-edge match there can silently resolve to a different, "
            "unrelated edge. Leave empty to use whatever is *currently "
            "selected* in the live SolidWorks UI (e.g. entities read back "
            "via get_selected_entities and left selected) without touching "
            "the selection — this is the most reliable option when the user "
            "has hand-picked specific edges, since it never round-trips "
            "through coordinates. Falls back to chamfering all edges only if "
            "nothing at all is selected."
        ),
    )

    def model_post_init(self, __context: Any) -> None:
        if self.distance <= 0:
            raise ValueError("distance must be positive")
        if not 0 < self.angle < 90:
            raise ValueError("angle must be between 0 and 90 degrees")


class CreateAssemblyInput(CompatInput):
    """Input schema for creating a new assembly.

    Attributes:
        components (list[str]): The components value.
        name (str): The name value.
        template (str | None): The template value.
    """

    name: str = Field(description="Name for the new assembly")
    template: str | None = Field(
        default=None,
        description=(
            "Assembly template (.asmdot) path; omit to use the SolidWorks default"
        ),
    )
    components: list[str] = Field(default_factory=list, description="Component list")


class ComponentItem(BaseModel):
    """One origin in assembly coordinates, in millimetres."""

    model_config = {"extra": "forbid", "allow_inf_nan": False}
    file_path: str = Field(
        pattern=r"\S", description="Path of the saved part or assembly"
    )
    x_mm: float = Field(
        strict=True, description="Component origin along assembly X in mm"
    )
    y_mm: float = Field(
        strict=True, description="Component origin along assembly Y in mm"
    )
    z_mm: float = Field(
        strict=True, description="Component origin along assembly Z in mm"
    )
    configuration: str | None = Field(
        default=None, description="Configuration to show, or omit for the file default"
    )
    fixed: bool | None = Field(
        default=None,
        strict=True,
        description="True fixes the component and false floats it",
    )


class InsertComponentsInput(CompatInput):
    """Components to insert in order."""

    items: list[ComponentItem] = Field(
        min_length=1,
        max_length=100,
        description="1 to 100 components in insertion order",
    )


class InsertComponentInput(CompatInput):
    """Input schema for inserting a component into an assembly.

    Attributes:
        file_path (str): Path to the part or sub-assembly.
        x (float): X position in millimetres.
        y (float): Y position in millimetres.
        z (float): Z position in millimetres.
    """

    file_path: str = Field(
        description="Absolute path to the .sldprt or .sldasm to insert"
    )
    x: float = Field(default=0.0, description="X position in millimetres")
    y: float = Field(default=0.0, description="Y position in millimetres")
    z: float = Field(default=0.0, description="Z position in millimetres")
    rotation: list[float] | None = Field(
        default=None,
        description=(
            "[rx, ry, rz] in degrees: turns about the assembly's X, then Y, "
            "then Z axis (e.g. [0, 0, 90] turns the part's X axis onto Y)"
        ),
    )
    anchor: Literal["center", "origin"] = Field(
        default="center",
        description=(
            "Which point of the component the position places: 'center' (the "
            "centre of its bounding box, SolidWorks' own insert rule) or "
            "'origin' (the part's origin)"
        ),
    )
    configuration: str | None = Field(
        default=None,
        description=(
            "The file's configuration to show, e.g. 'Long' (list_configurations "
            "on the part); leave it out for SolidWorks' choice"
        ),
    )

    def model_post_init(self, __context: Any) -> None:
        if self.configuration is not None and not self.configuration.strip():
            self.configuration = None
        if not self.file_path.strip():
            raise ValueError("file_path is required")
        if self.rotation is not None and len(self.rotation) != 3:
            raise ValueError("rotation must be [rx, ry, rz] in degrees")


class SetComponentConfigurationInput(CompatInput):
    """Input schema for switching a component's configuration.

    Attributes:
        component (str): The component's instance name.
        configuration (str): One of its file's configurations.
    """

    component: str = Field(
        description="Component instance name from list_components, e.g. 'arm-1'"
    )
    configuration: str = Field(
        description="One of the component file's configurations, e.g. 'Long'"
    )

    def model_post_init(self, __context: Any) -> None:
        if not self.component.strip():
            raise ValueError("component is required")
        if not self.configuration.strip():
            raise ValueError("configuration is required")


class GetComponentTransformInput(CompatInput):
    """Input schema for reading a component's placement.

    Attributes:
        component (str): The component's instance name.
    """

    component: str = Field(
        description="Component instance name from list_components, e.g. 'arm-1'"
    )

    def model_post_init(self, __context: Any) -> None:
        if not self.component.strip():
            raise ValueError("component is required")


class SetComponentTransformInput(CompatInput):
    """Input schema for moving and turning a component.

    Attributes:
        component (str): The component's instance name.
        position (list[float] | None): Where the anchor goes, mm.
        rotation (list[float] | None): Degrees about X, Y, Z.
        anchor (str): ``center`` or ``origin``.
    """

    component: str = Field(
        description="Component instance name from list_components, e.g. 'arm-1'"
    )
    position: list[float] | None = Field(
        default=None,
        description=(
            "[x, y, z] in mm from the assembly origin for the anchor point; "
            "leave it out to turn the component in place"
        ),
    )
    rotation: list[float] | None = Field(
        default=None,
        description=(
            "[rx, ry, rz] in degrees: turns about the assembly's X, then Y, "
            "then Z axis (e.g. [0, 0, 90] turns the part's X axis onto Y)"
        ),
    )
    anchor: Literal["center", "origin"] = Field(
        default="center",
        description=(
            "Which point of the component the position places: 'center' (the "
            "centre of its bounding box, SolidWorks' own insert rule) or "
            "'origin' (the part's origin)"
        ),
    )

    def model_post_init(self, __context: Any) -> None:
        if not self.component.strip():
            raise ValueError("component is required")
        for label, value in (("position", self.position), ("rotation", self.rotation)):
            if value is not None and len(value) != 3:
                raise ValueError(f"{label} must have three values")
        if self.position is None and self.rotation is None:
            raise ValueError("give position, rotation or both")


class DeleteFeatureInput(CompatInput):
    """Input schema for deleting a feature.

    Attributes:
        name (str): Feature or sketch name to delete.
    """

    name: str = Field(
        description="Feature or sketch name, e.g. 'Boss-Extrude1' or 'Sketch1'"
    )


class SuppressFeatureInput(CompatInput):
    """Input schema for suppressing or unsuppressing a feature.

    Attributes:
        name (str): Feature name to toggle.
        suppress (bool): True to suppress, False to unsuppress.
    """

    name: str = Field(description="Feature name, e.g. 'Fillet1'")
    suppress: bool = Field(
        default=True, description="True to suppress, False to unsuppress"
    )


class RenameFeatureInput(CompatInput):
    """Input schema for renaming a feature.

    Attributes:
        old_name (str): Current feature name.
        new_name (str): New feature name.
    """

    old_name: str = Field(description="Current feature name, e.g. 'Fillet1'")
    new_name: str = Field(description="New feature name, e.g. 'MountingEdgeFillet'")

    def model_post_init(self, __context: Any) -> None:
        if not self.old_name.strip():
            raise ValueError("old_name is required")
        if not self.new_name.strip():
            raise ValueError("new_name is required")


class SelectFeatureInput(CompatInput):
    """Input schema for selecting a named feature.

    Attributes:
        feature_name (str): Feature, sketch, plane or component name.
        append (bool): Add to the current selection instead of replacing it.
    """

    feature_name: str = Field(
        description="Feature, sketch, plane or component name, e.g. "
        "'Boss-Extrude1', 'Sketch1', 'Front Plane' (an '@Part1' suffix is ok)"
    )
    append: bool = Field(
        default=False,
        description="Add to the current selection instead of replacing it",
    )

    def model_post_init(self, __context: Any) -> None:
        self.feature_name = self.feature_name.strip()
        if not self.feature_name:
            raise ValueError("feature_name is required")


class SelectFaceEdgesInput(CompatInput):
    """Input schema for multi-selecting every edge of one face.

    Attributes:
        point (list[float] | None): A point on the face, [x, y, z] in mm.
        side (str | None): Which way the face points.
        plane (str | None): Reference plane the face lies on.
        edge_type (str): Edge filter: all, linear or circular.
        append (bool): Add to the current selection instead of replacing it.
    """

    point: list[float] | None = Field(
        default=None, description="A point on the face, [x, y, z] in mm"
    )
    side: str | None = Field(
        default=None,
        description="Outward direction of the face: +X/-X/+Y/-Y/+Z/-Z or "
        "right/left/top/bottom/front/back (top=+Y, front=+Z, right=+X, as in "
        "SolidWorks' default views); picks the furthest flat face that way",
    )
    plane: str | None = Field(
        default=None,
        description="Reference plane name, e.g. 'Front Plane'; picks the body "
        "face(s) lying on it",
    )
    edge_type: str = Field(
        default="all", description="'all', 'linear' or 'circular' (e.g. hole rims)"
    )
    append: bool = Field(
        default=False,
        description="Add to the current selection instead of replacing it",
    )

    def model_post_init(self, __context: Any) -> None:
        from ..adapters.solidworks.face_selection import validate_face_query

        self.edge_type = str(self.edge_type or "all").strip().lower()
        problem = validate_face_query(self.point, self.side, self.plane, self.edge_type)
        if problem:
            raise ValueError(problem)


class ListFacesInput(CompatInput):
    """Input schema for listing the faces of the active part.

    Attributes:
        surface_type (list[str] | str | None): Keep only these surface types
            (normalised to a lower-case list).
        min_area_mm2 (float | None): Keep only faces at least this large.
        limit (int): Return at most this many faces.
        component (str | None): On an assembly, the component to describe.
    """

    surface_type: list[str] | str | None = Field(
        default=None,
        description="Keep only these surface types: plane, cylinder, cone, "
        "sphere, torus, other (e.g. ['cylinder'] or 'cylinder' for holes and "
        "shafts); all types when omitted",
    )
    min_area_mm2: float | None = Field(
        default=None,
        description="Keep only faces with at least this area, in mm2 (drops "
        "small fillets and chamfers)",
    )
    limit: int = Field(
        default=200,
        description="Return at most this many faces (filters apply first; "
        "`truncated` says when more matched)",
    )
    component: str | None = Field(
        default=None,
        description="Assembly only (required there): the component instance "
        "name (e.g. 'Plate-1') whose faces to list; positions are in its own "
        "part coordinates, ready for a simulation tool's "
        '{"component", "point_mm"} faces',
    )

    def model_post_init(self, __context: Any) -> None:
        from ..adapters.solidworks.face_selection import (
            normalize_surface_types,
            validate_face_list_query,
        )

        self.surface_type = normalize_surface_types(self.surface_type)
        problem = validate_face_list_query(
            self.surface_type, self.min_area_mm2, self.limit
        )
        if problem:
            raise ValueError(problem)


class RebuildModelInput(CompatInput):
    """Input schema for forcing a model rebuild.

    Attributes:
        top_level_only (bool): Rebuild only the top level of an assembly.
    """

    top_level_only: bool = Field(
        default=False,
        description="Rebuild only the top level of an assembly (default: full "
        "rebuild including sub-assemblies)",
    )


class UndoInput(CompatInput):
    """Input schema for undoing model operations.

    Attributes:
        count (int): Number of operations to undo.
    """

    count: int = Field(default=1, ge=1, description="Number of operations to undo")


class CreateMoldCavityInput(CompatInput):
    """Cut one or more core shapes from a mold part."""

    mold_component: str = Field(
        min_length=1, description="Top-level mold part instance from list_components"
    )
    core_components: list[str] = Field(
        min_length=1, description="Top-level core instances that intersect the mold"
    )
    scale_percent: float = Field(
        default=0,
        gt=-100,
        allow_inf_nan=False,
        strict=True,
        description="Uniform linear change in percent, e.g. 1 for 1% larger",
    )
    scale_about: Literal[
        "centroid", "component_origin", "mold_origin", "coordinate_system"
    ] = Field(default="centroid", description="Reference for scaling each core")

    def model_post_init(self, __context: Any) -> None:
        self.mold_component, self.core_components = cavity_request(
            self.mold_component,
            self.core_components,
            self.scale_percent,
            self.scale_about,
        )


class PatternComponentsLinearInput(CompatInput):
    """Input schema for a linear component pattern.

    Attributes:
        components (list[str]): The components to pattern.
        edge_point_mm (list[float]): A point on the edge giving the direction.
        count (int): Instances, the original included.
        spacing_mm (float): Distance between instances.
        reverse (bool): Go the other way along the edge.
    """

    components: list[str] = Field(
        description="Component instance names, e.g. ['bolt-1'] (list_components)"
    )
    edge_point_mm: list[float] = Field(
        description="Assembly point [x, y, z] in mm on a straight component edge; "
        "the pattern runs along it",
        json_schema_extra={"items": {"type": "number"}},
    )
    count: int = Field(description="Instances in all, the original included (2+)")
    spacing_mm: float = Field(description="Distance between instances, mm")
    reverse: bool = Field(default=False, description="Run the other way along the edge")

    def model_post_init(self, __context: Any) -> None:
        self.components = _cp.components_request(self.components)
        self.edge_point_mm = _cp.edge_point(self.edge_point_mm, "edge_point_mm")
        _cp.count_request(self.count)
        _cp.positive(self.spacing_mm, "spacing_mm")


class PatternComponentsCircularInput(CompatInput):
    """Input schema for a circular component pattern.

    Attributes:
        components (list[str]): The components to pattern.
        axis_edge_point_mm (list[float]): A point on the edge used as the axis.
        count (int): Instances, the original included.
        angle_deg (float): The angle they are spread over.
    """

    components: list[str] = Field(
        description="Component instance names, e.g. ['blade-1'] (list_components)"
    )
    axis_edge_point_mm: list[float] = Field(
        description="Assembly point [x, y, z] in mm on a straight or circular "
        "component edge used as the axis",
        json_schema_extra={"items": {"type": "number"}},
    )
    count: int = Field(description="Instances in all, the original included (2+)")
    angle_deg: float = Field(
        default=360.0, description="Angle the instances are spread evenly over"
    )

    def model_post_init(self, __context: Any) -> None:
        self.components = _cp.components_request(self.components)
        self.axis_edge_point_mm = _cp.edge_point(
            self.axis_edge_point_mm, "axis_edge_point_mm"
        )
        _cp.count_request(self.count)
        _cp.positive(self.angle_deg, "angle_deg", 360.0)


class MirrorComponentsInput(CompatInput):
    """Input schema for mirrored component copies.

    Attributes:
        components (list[str]): The components to mirror.
        plane (str): The plane to mirror about.
    """

    components: list[str] = Field(
        description="Component instance names, e.g. ['bracket-1'] (list_components)"
    )
    plane: str = Field(
        description="Plane to mirror about: 'Front Plane', 'Top Plane', 'Right "
        "Plane' or a reference plane's name"
    )

    def model_post_init(self, __context: Any) -> None:
        self.components = _cp.components_request(self.components)
        self.plane = _cp.plane_name(self.plane)


class AddExplodeStepInput(CompatInput):
    """Input schema for an explode step.

    Attributes:
        components (list[str]): The components to move.
        axis (str): The assembly axis to move along.
        distance_mm (float): How far.
    """

    components: list[str] = Field(
        description="Component instance names, e.g. ['bracket-1'] (list_components)"
    )
    axis: str = Field(description="Assembly axis: x, y, z, -x, -y or -z")
    distance_mm: float = Field(description="How far to move them, in mm")

    def model_post_init(self, __context: Any) -> None:
        checked = _ev.step_request(self.components, self.axis, self.distance_mm)
        self.components, self.axis = checked["components"], checked["axis"]


class ExplodeStepNameInput(CompatInput):
    """Input schema naming an explode step.

    Attributes:
        name (str): The step's name.
    """

    name: str = Field(description="The step's name, e.g. 'Explode Step1'")


class SetExplodedInput(CompatInput):
    """Input schema for exploding or collapsing.

    Attributes:
        exploded (bool): Explode (true) or collapse (false).
        view (str | None): The exploded view; None for the current one.
    """

    exploded: bool = Field(description="True to explode the view, false to collapse it")
    view: str | None = Field(
        default=None,
        description=(
            "An exploded view's name from list_explode_steps (`views_by_configuration`); "
            "a view of another configuration activates that configuration. Leave "
            "out for the current view."
        ),
    )


class MeasureClearanceInput(CompatInput):
    """Two component names or one against several."""

    component_a: str = Field(min_length=1, description="Reference component instance")
    component_b: str | list[str] = Field(
        min_length=1, description="One or more other component instances"
    )


class SweepMateInput(CompatInput):
    """Sample the active configuration, including both endpoints."""

    name: str = Field(
        min_length=1, description="Distance or angle mate from list_mates"
    )
    start: float = Field(
        allow_inf_nan=False, description="First distance in mm or angle in degrees"
    )
    end: float = Field(
        allow_inf_nan=False, description="Last distance in mm or angle in degrees"
    )
    steps: int = Field(
        strict=True,
        ge=2,
        le=100,
        description="Number of poses including both endpoints",
    )
    components: list[str] | None = Field(
        default=None,
        min_length=2,
        description="Only count collisions within this group (list_components); "
        "a sub-assembly brings the parts inside it",
    )
    clearance_pairs: list[tuple[str, str]] | None = Field(
        default=None, description="Component pairs to measure at every pose"
    )
    count_contact: bool = Field(
        default=True,
        description=(
            "Count touching faces as a collision. Set false for parts that "
            "slide on each other (a jaw on its way): only overlaps count"
        ),
    )


class EditMateInput(CompatInput):
    """Input schema for changing a mate.

    Attributes:
        name (str): The mate's name.
        distance_mm (float | None): A distance mate's new value.
        angle_deg (float | None): An angle mate's new value.
        flip (bool): Flip the mate's alignment.
        configurations (str | list[str] | None): Where the value applies.
    """

    name: str = Field(description="The mate's name, e.g. 'Distance1' (list_mates)")
    distance_mm: float | None = Field(
        default=None, description="A distance mate's new distance in mm"
    )
    angle_deg: float | None = Field(
        default=None, description="An angle mate's new angle in degrees"
    )
    flip: bool = Field(
        default=False, description="Flip the mate: put the component on the other side"
    )
    configurations: str | list[str] | None = Field(
        default=None,
        description="Where the new distance or angle applies: every configuration "
        "when omitted or 'all'; 'this' (the active one) or configuration names to "
        "give each configuration its own pose. A flip applies to all.",
    )

    def model_post_init(self, __context: Any) -> None:
        self.name = _mt.mate_name(self.name)
        flip = _mt.edit_request(self.distance_mm, self.angle_deg, self.flip)[2]
        _mt.mate_scope(self.configurations, flip)


class ListMatesInput(CompatInput):
    """Optional top-level sub-assembly instance from list_components."""

    subassembly: str | None = Field(
        default=None,
        pattern=r"\S",
        description="Saved sub-assembly instance from list_components, e.g. Wrist-1",
    )


class DeleteMateInput(ListMatesInput):
    """Input schema for deleting a mate.

    Attributes:
        name (str): The mate's name.
    """

    name: str = Field(description="The mate's name, e.g. 'Distance1' (list_mates)")

    def model_post_init(self, __context: Any) -> None:
        self.name = _mt.mate_name(self.name)


class AddMateInput(ListMatesInput):
    """Input schema for mating two assembly components.

    Attributes:
        component_a (str): First component instance name.
        component_b (str): Second component instance name.
        entity_a (str): Named feature on the first component.
        entity_b (str): Named feature on the second component.
        mate_type (str): Mate type.
        alignment (str): Mate alignment.
        distance (float): Distance in millimetres for a distance mate.
        angle (float): Angle in degrees for an angle mate.
    """

    component_a: str = Field(
        description="First component instance name, as reported by list_components"
    )
    component_b: str = Field(description="Second component instance name")
    entity_a: str | None = Field(
        default=None,
        description=(
            "Named reference plane or axis on the first component, e.g. 'Front "
            "Plane'; defaults to 'Front Plane' when face_a is not given either"
        ),
    )
    entity_b: str | None = Field(
        default=None,
        description=(
            "Named reference plane or axis on the second component; defaults "
            "to 'Front Plane' when face_b is not given either"
        ),
    )
    face_a: list[float] | None = Field(
        default=None,
        description=(
            "[x, y, z] in mm on a face of the first component, in that part's "
            "own coordinates (as it was modelled), instead of entity_a: e.g. a "
            "point on a pin's round face for a concentric mate"
        ),
    )
    face_b: list[float] | None = Field(
        default=None,
        description=(
            "[x, y, z] in mm on a face of the second component, in its own "
            "part coordinates, instead of entity_b"
        ),
    )
    mate_type: str = Field(
        default="coincident",
        description=(
            "coincident, concentric, perpendicular, parallel, tangent, "
            "distance, angle or lock (holds the two components together; "
            "takes no entities or faces)"
        ),
    )
    alignment: str = Field(
        default="aligned", description="aligned, anti_aligned or closest"
    )
    distance: float = Field(
        default=0.0, description="Distance in millimetres, for a distance mate"
    )
    angle: float = Field(default=0.0, description="Angle in degrees, for an angle mate")
    min_distance: float | None = Field(
        default=None,
        description=(
            "Minimum distance in mm: with max_distance, makes a distance mate "
            "a limit mate that lets the parts move between the two"
        ),
    )
    max_distance: float | None = Field(
        default=None, description="Maximum distance in mm, for a limit distance mate"
    )
    min_angle: float | None = Field(
        default=None,
        description=(
            "Minimum angle in degrees: with max_angle, makes an angle mate a limit mate"
        ),
    )
    max_angle: float | None = Field(
        default=None, description="Maximum angle in degrees, for a limit angle mate"
    )

    def limits(self) -> list[float] | None:
        """``[min, max]`` for a limit mate, or None."""
        for low, high in (
            (self.min_distance, self.max_distance),
            (self.min_angle, self.max_angle),
        ):
            if low is not None and high is not None:
                return [low, high]
        return None

    def model_post_init(self, __context: Any) -> None:
        if not self.component_a.strip() or not self.component_b.strip():
            raise ValueError("component_a and component_b are required")
        distance_set = (self.min_distance is None, self.max_distance is None)
        angle_set = (self.min_angle is None, self.max_angle is None)
        if len(set(distance_set)) > 1 or len(set(angle_set)) > 1:
            raise ValueError("give the minimum and the maximum together")
        if not all(distance_set) and not all(angle_set):
            raise ValueError("a limit mate limits a distance or an angle, not both")
        from ..adapters.solidworks.mates import limit_request

        limit_request(
            self.mate_type.strip().lower(), self.distance, self.angle, self.limits()
        )
        for side in ("a", "b"):
            entity, face = (
                getattr(self, f"entity_{side}"),
                getattr(self, f"face_{side}"),
            )
            if entity and face is not None:
                raise ValueError(f"give entity_{side} or face_{side}, not both")
            if face is not None and len(face) != 3:
                raise ValueError(f"face_{side} must be [x, y, z] in millimetres")


class SetComponentStateInput(CompatInput):
    """Input schema for fixing, floating and flexing a component.

    Attributes:
        component (str): Component instance name.
        fixed (bool | None): True fixes it, False floats it.
        flexible (bool | None): True flexible, False rigid.
    """

    component: str = Field(
        description="Component instance name, as reported by list_components"
    )
    fixed: bool | None = Field(
        default=None,
        description=(
            "true fixes the component in place; false floats it so mates can "
            "move it; leave it out to keep it as it is"
        ),
    )
    flexible: bool | None = Field(
        default=None,
        description=(
            "For a sub-assembly: true lets its own mates move inside this "
            "assembly (a crank that turns); false makes it rigid; leave it out "
            "to keep it as it is"
        ),
    )

    def model_post_init(self, __context: Any) -> None:
        if not self.component.strip():
            raise ValueError("component is required")
        if self.fixed is None and self.flexible is None:
            raise ValueError("give fixed, flexible or both")


class CreateReferencePlaneInput(CompatInput):
    """Input schema for creating a reference plane.

    Attributes:
        reference (str): Name of the reference plane.
        face_point (list[float] | None): A point on a flat face to use instead.
        offset (float): Offset distance in millimetres.
        angle (float): Angle in degrees.
        axis (str | None): Axis to rotate about, for an angle.
        flip (bool): Reverse the offset or angle direction.
    """

    reference: str = Field(
        default="",
        description=(
            "Name of the reference plane, e.g. 'Front Plane' or 'Plane1'; leave "
            "it out when giving face_point"
        ),
    )
    face_point: list[float] | None = Field(
        default=None,
        description=(
            "[x, y, z] in mm on a flat face of the part (sloped or not), to use "
            "that face as the reference instead of a named plane"
        ),
    )
    offset: float = Field(
        default=0.0,
        description=(
            "Offset distance in millimetres. Non-zero for a named plane; 0 with "
            "face_point puts the plane on the face"
        ),
    )
    angle: float = Field(
        default=0.0,
        description="Angle in degrees between the new plane and the reference, about axis",
    )
    axis: str | None = Field(
        default=None,
        description=(
            "Name of the axis the plane rotates about, e.g. 'Axis1' from "
            "create_axis; required with angle"
        ),
    )
    flip: bool = Field(
        default=False, description="Reverse the offset side or the angle direction"
    )

    def model_post_init(self, __context: Any) -> None:
        if bool(self.reference.strip()) == (self.face_point is not None):
            raise ValueError("give exactly one of reference or face_point")
        if self.face_point is not None and len(self.face_point) != 3:
            raise ValueError("face_point must be [x, y, z] in millimetres")
        if self.angle and not self.axis:
            raise ValueError("an angled plane needs axis, the axis to rotate about")


class CreateAxisInput(CompatInput):
    """Input schema for creating a reference axis.

    Attributes:
        reference (str): Principal axis direction.
    """

    reference: str | None = Field(
        default=None,
        description="Principal direction: 'x', 'y' or 'z' (case-insensitive; a "
        "leading +/- is stripped). Alone, the axis goes through the origin; "
        "with through_mm, through that point",
    )
    through_mm: list[float] | None = Field(
        default=None,
        description="[x, y, z] mm: a point the axis passes through; give one of "
        "reference, direction or to_mm with it",
    )
    direction: list[float] | None = Field(
        default=None, description="[dx, dy, dz]: the axis direction (with through_mm)"
    )
    to_mm: list[float] | None = Field(
        default=None,
        description="[x, y, z] mm: a second point on the axis (with through_mm)",
    )

    def model_post_init(self, __context: Any) -> None:
        _ra.axis_request(self.reference, self.through_mm, self.direction, self.to_mm)


class AddBoundingBoxInput(CompatInput):
    """Input schema for a bounding box reference feature.

    Attributes:
        plane (str | None): Plane to fit the box to; the best fit when omitted.
        include_hidden_bodies (bool): Count hidden bodies.
        include_surfaces (bool): Count surface bodies.
    """

    plane: str | None = Field(
        default=None,
        description="Plane the box's base lies parallel to, e.g. 'Top Plane' "
        "(or 'Top', 'Front', 'Right'); left out, SOLIDWORKS fits the smallest "
        "box (best fit)",
    )
    include_hidden_bodies: bool = Field(
        default=False, description="Count hidden bodies too"
    )
    include_surfaces: bool = Field(
        default=False, description="Count surface bodies too"
    )


class CreateReferencePointInput(CompatInput):
    """Input schema for creating a reference point.

    Attributes:
        mode (str): "along_curve" or "face_center".
        x (float): X of a point on the target edge/face, in millimetres.
        y (float): Y of a point on the target edge/face, in millimetres.
        z (float): Z of a point on the target edge/face, in millimetres.
        distance (float | None): For "along_curve", offset from the edge
            start in millimetres.
        percent (float | None): For "along_curve", position as 0-100 of the
            edge length.
    """

    mode: str = Field(
        description="'along_curve' (a point on an edge) or 'face_center' "
        "(the centroid of a face)"
    )
    x: float = Field(description="X of a point on the target edge/face, in mm")
    y: float = Field(description="Y of a point on the target edge/face, in mm")
    z: float = Field(description="Z of a point on the target edge/face, in mm")
    distance: float | None = Field(
        default=None,
        description="along_curve only: offset from the edge start in mm "
        "(give exactly one of distance or percent)",
    )
    percent: float | None = Field(
        default=None,
        description="along_curve only: position as 0-100 of the edge length",
    )

    def model_post_init(self, __context: Any) -> None:
        if str(self.mode or "").strip().lower() not in (
            "along_curve",
            "face_center",
        ):
            raise ValueError("mode must be 'along_curve' or 'face_center'")


class MirrorFeatureInput(CompatInput):
    """Input schema for mirroring solid bodies or features.

    Attributes:
        features (list[str]): Body or feature names to mirror.
        mirror_plane (str): Plane name to mirror about.
        merge (bool): Merge the mirrored result with the original.
        mirror_bodies (bool): Mirror whole bodies rather than features.
    """

    features: list[str] = Field(
        default_factory=list,
        description="Body or feature names to mirror. At least one required. "
        "For a body mirror these are the names as they appear under Solid "
        "Bodies, which for a lofted wing is the loft's own name",
    )
    mirror_plane: str = Field(
        description="Plane name to mirror about, e.g. 'Right Plane'"
    )
    merge: bool = Field(
        default=True,
        description="Merge the mirrored result with the original body",
    )
    mirror_bodies: bool = Field(
        default=True,
        description="Mirror whole solid bodies rather than individual "
        "features. Defaults to True, which is what works for anything "
        "built from a loft or sweep - a feature mirror only resolves when "
        "the feature's own sketch sits on the mirror plane",
    )

    def model_post_init(self, __context: Any) -> None:
        if not self.features:
            raise ValueError("features must contain at least one name")
        if not self.mirror_plane.strip():
            raise ValueError("mirror_plane is required")


class PatternCircularInput(CompatInput):
    """Input schema for patterning features around an axis.

    Attributes:
        features (list[str]): Names of the features to pattern.
        axis (str): Name of the axis to rotate about.
        count (int): Total number of instances including the original.
        angle (float): Total angle in degrees to spread instances over.
        equal_spacing (bool): Space instances evenly across angle.
    """

    features: list[str] = Field(
        default_factory=list,
        description="Names of the features to pattern. At least one required.",
    )
    axis: str = Field(
        description="Name of the axis to rotate about, e.g. 'Axis1' as "
        "created by create_axis"
    )
    count: int = Field(
        description="Total number of instances including the original. "
        "Must be at least 2 - a pattern of one is just the original feature"
    )
    angle: float = Field(
        default=360.0,
        description="Total angle in degrees to spread the instances over. "
        "Defaults to a full 360",
    )
    equal_spacing: bool = Field(
        default=True,
        description="Space instances evenly across 'angle'",
    )

    def model_post_init(self, __context: Any) -> None:
        if not self.features:
            raise ValueError("features must contain at least one name")
        if not self.axis.strip():
            raise ValueError("axis is required")
        if self.count < 2:
            raise ValueError("count must be at least 2")


class CreateDrawingInput(CompatInput):
    """Input schema for creating a new drawing.

    Attributes:
        model_path (str | None): The model path value.
        name (str): The name value.
        sheet_format (str | None): The sheet format value.
        template (str | None): The template value.
    """

    name: str = Field(description="Name for the new drawing")
    template: str | None = Field(
        default=None,
        description=(
            "Drawing template (.drwdot) path; omit to use the SolidWorks default"
        ),
    )
    model_path: str | None = Field(default=None, description="Source model path")
    sheet_format: str | None = Field(default=None, description="Sheet format template")


async def register_modeling_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register modeling tools with FastMCP.

    Registers comprehensive modeling tools for SolidWorks automation including model
    creation, feature creation, and model management operations.

    Args:
        mcp (FastMCP): The mcp value.
        adapter (SolidWorksAdapter): Adapter instance used for the operation.
        config (dict[str, Any]): Configuration values for the operation.

    Returns:
        int: The computed numeric result.

    Example:
                        ```python
                        from solidworks_mcp.tools.modeling import register_modeling_tools

                        tool_count = await register_modeling_tools(mcp, adapter, config)
                        print(f"Registered {tool_count} modeling tools")
                        ```
    """
    mcp = with_tool_boundary(mcp)
    tool_count = 0

    @mcp.tool()
    async def open_model(input_data: OpenModelInput) -> dict[str, Any]:
        """Open a part, assembly or drawing from disk and make it the active document.

        Use it to start work on an existing file. To switch to a document that is
        already open, use `activate_document`. Needs: the file on disk (a vault file
        must be checked out). Changes: opens the document; nothing is written. Returns:
        `model` with `title`, `type`, `path` and `configuration`.

        Args:
            input_data: The file. `file_path` (.sldprt, .sldasm or .slddrw) is
                required.

        Returns:
            dict[str, Any]: The opened document.
        """
        input_data = normalize_input(input_data, OpenModelInput)
        result = await adapter.open_model(input_data.file_path)

        require_success(result, context="Failed to open model")
        model = result.data
        title = _result_value(model, "title", "name", default=input_data.file_path)
        model_type = _result_value(model, "type", default="Part")
        path = _result_value(model, "path", "file_path", default=input_data.file_path)
        configuration = _result_value(model, "configuration", default="Default")
        return {
            "status": "success",
            "message": f"Opened {model_type}: {title}",
            "model": {
                "title": title,
                "name": title,
                "type": model_type,
                "path": path,
                "configuration": configuration,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_part(input_data: CreatePartInput) -> dict[str, Any]:
        """Create a new, empty part document and make it active, ready for `create_sketch`.

        Uses `template` (a .prtdot) or the default part template, then sets `units` if
        given. The part is not saved until `save_part`. Needs: SolidWorks running.
        Changes: opens a new part document. Returns: `part` with `name`, `units` and
        `template`. `material` is not applied; use `set_material` after the first
        feature.

        Args:
            input_data: The part. `name` is required: the document's title
                until it is saved (the reply gives the title SolidWorks kept);
                `template` and `units` (mm, cm, m, in, ft) have defaults, and
                `material` is not used.

        Returns:
            dict[str, Any]: The new part.
        """
        input_data = normalize_input(input_data, CreatePartInput)
        result = await adapter.create_part(
            input_data.name, input_data.units, input_data.template
        )

        require_success(result, context="Failed to create part")
        model = result.data
        part_name = _result_value(model, "name", default=input_data.name)
        units = _result_value(model, "units", default=input_data.units or "mm")
        return {
            "status": "success",
            "message": f"Created new part: {part_name}",
            "part": {
                "name": part_name,
                "units": units,
                "material": input_data.material,
                "template": input_data.template,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_assembly(input_data: CreateAssemblyInput) -> dict[str, Any]:
        """Create a new, empty assembly document and make it active, ready for `insert_component`.

        Uses `template` (an .asmdot) or the default assembly template. It is not saved
        until `save_assembly`. Needs: SolidWorks running. Changes: opens a new assembly
        document. Returns: `assembly` with `name` and `template`. `components` are not
        inserted; call `insert_component` for each.

        Args:
            input_data: The assembly. `name` is required; `template` has a default,
                and `components` is not used.

        Returns:
            dict[str, Any]: The new assembly.
        """
        input_data = normalize_input(input_data, CreateAssemblyInput)
        result = await adapter.create_assembly(input_data.name, input_data.template)

        require_success(result, context="Failed to create assembly")
        model = result.data
        assembly_name = _result_value(model, "name", default=input_data.name)
        return {
            "status": "success",
            "message": f"Created new assembly: {assembly_name}",
            "assembly": {
                "name": assembly_name,
                "components": input_data.components,
                "template": input_data.template,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_drawing(input_data: CreateDrawingInput) -> dict[str, Any]:
        """Create a new, empty drawing document and make it active.

        Uses `template` (a .drwdot) or the default drawing template. Then place views
        with `create_drawing_view`; for a whole drawing from a model in one call, use
        `generate_drawing_package` instead. Needs: SolidWorks running. Changes: opens a
        new drawing document. Returns: `drawing` with `name` and `template`.

        Args:
            input_data: The drawing. `name` is required; `template` has a default,
                and `model_path` and `sheet_format` are not used.

        Returns:
            dict[str, Any]: The new drawing.
        """
        input_data = normalize_input(input_data, CreateDrawingInput)
        result = await adapter.create_drawing(input_data.name, input_data.template)

        require_success(result, context="Failed to create drawing")
        model = result.data
        drawing_name = _result_value(model, "name", default=input_data.name)
        sheet_format = _result_value(
            model, "sheet_format", default=input_data.sheet_format
        )
        return {
            "status": "success",
            "message": f"Created new drawing: {drawing_name}",
            "drawing": {
                "name": drawing_name,
                "model_path": input_data.model_path,
                "sheet_format": sheet_format,
                "template": input_data.template,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def close_model(input_data: CloseModelInput) -> dict[str, Any]:
        """Close the active document, saving it first only if asked.

        Use it when you are done with a document. Unsaved changes are lost unless `save`
        is on. Needs: an open, active document; with `save`, one already saved once
        (`save_part`, `save_assembly` or `save_as` give it a file). Changes: with `save`
        writes the document and closes it only when that worked, else just closes it.
        Returns: `saved`, whether it was saved.

        Args:
            input_data: The close. Nothing is required: `save` is off.

        Returns:
            dict[str, Any]: The close result.
        """
        input_data = normalize_input(input_data, CloseModelInput)
        result = await adapter.close_model(input_data.save)

        require_success(result, context="Failed to close model")
        return {
            "status": "success",
            "message": "Model closed successfully",
            "saved": input_data.save,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_extrusion(input_data: CreateExtrusionInput) -> dict[str, Any]:
        """Extrude the sketch you just closed into a solid boss, added to the active part.

        Use it after `exit_sketch`; to remove material, use `create_cut_extrude`. It
        extrudes `sketch_name` (any sketch in the part, used or not), or the sketch
        `exit_sketch` closed last when that is left out; an unknown name is
        not_found and lists the sketches. End
        conditions: Blind (default), MidPlane, ThroughAll, UpToNext; `both_directions`
        means MidPlane. With `thin_feature` and `thin_thickness` it makes a wall from the
        sketch's outline, and an open chain works (a bent plate from its centreline).
        Needs: an open part and a profile just exited (closed, unless thin). Changes:
        adds a Boss-Extrude feature. Returns: `extrusion` (`name`, `depth`, the
        `end_condition` SolidWorks used, `both_directions`, `thin` when thin, and
        `draft_angle`/`draft_outward` when drafted) and `measured_change` (volume,
        bounding box and solid-body count before and after; left out when the model
        can't be read).

        Args:
            input_data: The extrusion. `depth` (mm) is required; `sketch_name`,
                `end_condition`, `both_directions`, `reverse_direction`,
                `draft_angle`, `thin_feature`/`thin_thickness` and `merge_result`
                have defaults.

        Returns:
            dict[str, Any]: The created feature.
        """
        input_data = normalize_input(input_data, CreateExtrusionInput)
        # Convert input to ExtrusionParameters
        params = ExtrusionParameters(
            depth=input_data.depth,
            draft_angle=input_data.draft_angle,
            reverse_direction=input_data.reverse_direction,
            both_directions=input_data.both_directions,
            thin_feature=input_data.thin_feature,
            thin_thickness=input_data.thin_thickness,
            thin_side=input_data.thin_side,
            end_condition=input_data.end_condition,
            merge_result=input_data.merge_result,
            feature_scope=False,
            auto_select=True,
            sketch_name=input_data.sketch_name,
        )

        before = await _read_summary(adapter)
        result = await adapter.create_extrusion(params)

        require_success(result, context="Failed to create extrusion")
        after = await _read_summary(adapter) if before is not None else None
        feature = result.data
        name = _result_value(feature, "feature_name", "name", default="Extrusion")
        applied = _result_value(feature, "parameters", default=None) or {}
        extrusion: dict[str, Any] = {
            "name": name,
            "sketch": applied.get("sketch") or input_data.sketch_name,
            "depth": input_data.depth,
            "end_condition": applied.get("end_condition")
            or ("MidPlane" if input_data.both_directions else input_data.end_condition),
            "both_directions": input_data.both_directions,
        }
        if input_data.thin_feature:
            extrusion["thin"] = {
                "thickness": input_data.thin_thickness,
                "side": input_data.thin_side,
            }
        if input_data.draft_angle:
            extrusion["draft_angle"] = input_data.draft_angle
            extrusion["draft_outward"] = applied.get("draft_outward")
        reply = {
            "status": "success",
            "message": f"Created extrusion: {name}",
            "extrusion": extrusion,
            "execution_time": result.execution_time,
        }
        return _attach_measured_change(reply, before, after)

    @mcp.tool()
    async def create_revolve(input_data: CreateRevolveInput) -> dict[str, Any]:
        """Revolve the sketch you just closed around the centreline drawn in it, adding a solid to the active part.

        Use it for turned shapes (shafts, knobs). Draw the axis with `add_centerline` in
        the same sketch; `sketch_name` and `axis_entity` are not used: the sketch
        `exit_sketch` closed and its centreline are. Needs: an open part and a closed
        profile with a centreline. Changes: adds a Revolve feature. Returns: `revolve`
        (`name`, `angle`) and `measured_change` (volume, bounding box and solid-body
        count before and after; left out when the model can't be read).

        Args:
            input_data: The revolve. `sketch_name`, `axis_entity` and `angle`
                (degrees, 360 for a full turn) are required; `both_directions`,
                `reverse_direction`, `thin_feature` (needs `thin_thickness`) and
                `merge_result` have defaults.

        Returns:
            dict[str, Any]: The created feature.
        """
        input_data = normalize_input(input_data, CreateRevolveInput)
        # Convert input to RevolveParameters
        params = RevolveParameters(
            angle=input_data.angle,
            reverse_direction=input_data.reverse_direction,
            both_directions=input_data.both_directions,
            thin_feature=input_data.thin_feature,
            thin_thickness=input_data.thin_thickness,
            merge_result=input_data.merge_result,
        )

        before = await _read_summary(adapter)
        result = await adapter.create_revolve(params)

        require_success(result, context="Failed to create revolve")
        after = await _read_summary(adapter) if before is not None else None
        feature = result.data
        reply = {
            "status": "success",
            "message": f"Created revolve: {_result_value(feature, 'feature_name', 'name', default='Revolve')}",
            "revolve": {
                "name": _result_value(
                    feature, "feature_name", "name", default="Revolve"
                ),
                "sketch": input_data.sketch_name,
                "axis_entity": input_data.axis_entity,
                "angle": input_data.angle,
                "direction": input_data.direction,
            },
            "execution_time": result.execution_time,
        }
        return _attach_measured_change(reply, before, after)

    @mcp.tool()
    async def get_dimension(input_data: GetDimensionInput) -> dict[str, Any]:
        """Read one dimension of the active model by its full name, e.g. "D1@Sketch1".

        Find names with `list_model_dimensions`. Give `configuration` to read the
        value in another configuration of a part; the active one stays active.
        Needs: an open part or assembly. Read-only. Returns: `dimension` with
        `name`, `value` and `units` (`mm` for a length, `deg` for an angle,
        `count` for a number of instances), plus `configuration` when one was
        given.

        Args:
            input_data: The dimension. Give `name` (or `dimension_name`), e.g.
                "D1@Boss-Extrude1"; `configuration` is optional.

        Returns:
            dict[str, Any]: The dimension's value.
        """
        input_data = normalize_input(input_data, GetDimensionInput)
        if input_data.configuration is not None:
            require_capability(
                adapter,
                "get_dimension_in_configuration",
                "The active adapter cannot read a dimension in another "
                "configuration; nothing was done.",
            )
            found = await adapter.get_dimension_in_configuration(
                input_data.name, input_data.configuration
            )
            require_success(found, context="Failed to get dimension")
            data = found.data or {}
            return {
                "status": "success",
                "message": f"Dimension {input_data.name} = {data.get('value')} "
                f"{data.get('units', 'mm')} in {data.get('configuration')} "
                f"(active: {data.get('active')})",
                "dimension": {
                    "name": input_data.name,
                    "value": data.get("value"),
                    "units": data.get("units", "mm"),
                    "configuration": data.get("configuration"),
                },
                "execution_time": found.execution_time,
            }
        result = await adapter.get_dimension(input_data.name)

        require_success(result, context="Failed to get dimension")
        value = result.data
        dimension_value = _result_value(value, "value", default=value)
        dimension_units = _dimension_units(result)
        return {
            "status": "success",
            "message": f"Dimension {input_data.name} = {dimension_value} {dimension_units}",
            "dimension": {
                "name": input_data.name,
                "value": dimension_value,
                "units": dimension_units,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def set_dimension(input_data: SetDimensionInput) -> dict[str, Any]:
        """Change one dimension of the active model, rebuild and read it back.

        Use it to resize an existing model; find the full name with
        `list_model_dimensions` and check the result with `rebuild_model` or
        `verify_model`. The value is millimetres for a length, degrees for an
        angle and a whole number for a count of instances. A dimension that does
        not take the value (an equation or a design table drives it, or it is a
        reference dimension) is an error. In a part with several configurations,
        `configurations` says where it applies: 'this' (the active one, as by
        default), 'all', or a list of names; the value is then read back in each.
        Needs: an open part or assembly. Changes: the dimension and the geometry
        it drives. Returns: `dimension_update` with `name`, `old_value`,
        `new_value` and `units` (`mm`, `deg` or `count`), plus `values` per
        configuration when `configurations` was given.

        Args:
            input_data: The change. `value` is required, with `name` (or
                `dimension_name`) such as "D1@Sketch1"; `configurations` is
                optional; leave `units` out.

        Returns:
            dict[str, Any]: The old and new values.
        """
        input_data = normalize_input(input_data, SetDimensionInput)
        if input_data.units is not None:
            found = await adapter.get_dimension(input_data.name)
            require_success(found, context="Failed to set dimension")
            actual = _dimension_units(found)
            if actual != input_data.units:
                raise InvalidInputError(
                    f"{input_data.name} is in {actual}, not {input_data.units}; "
                    "nothing was changed. Leave units out."
                )
        if input_data.configurations is not None:
            require_capability(
                adapter,
                "set_dimension_in_configurations",
                "The active adapter cannot set a dimension per configuration; "
                "nothing was done.",
            )
            done = await adapter.set_dimension_in_configurations(
                input_data.name, input_data.value, input_data.configurations
            )
            require_success(done, context="Failed to set dimension")
            data = done.data or {}
            values = data.get("values") or {}
            unit = data.get("units", "mm")
            return {
                "status": "success",
                "message": f"Set dimension {input_data.name} = {input_data.value} "
                f"{unit} in {', '.join(values) or data.get('scope')}",
                "dimension_update": {
                    "name": input_data.name,
                    "old_value": data.get("old_value"),
                    "new_value": data.get("value", input_data.value),
                    "units": unit,
                    "scope": data.get("scope"),
                    "values": values,
                    "active": data.get("active"),
                },
                "execution_time": done.execution_time,
            }
        result = await adapter.set_dimension(input_data.name, input_data.value)

        require_success(result, context="Failed to set dimension")
        payload = result.data
        unit = _result_value(payload, "units", default="mm")
        return {
            "status": "success",
            "message": f"Set dimension {input_data.name} = {input_data.value} {unit}",
            "dimension_update": {
                "name": input_data.name,
                "old_value": _result_value(payload, "old_value"),
                "new_value": _result_value(
                    payload, "new_value", default=input_data.value
                ),
                "units": unit,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def set_units(input_data: SetUnitsInput) -> dict[str, Any]:
        """Set the active document's length units: mm, cm, m, in or ft.

        Use it on a new part before sketching if you want other than the template's
        units. Aliases such as "inch" are accepted. The setting is read back, so success
        means it applied. Tool inputs stay in mm whatever the document shows. Needs: an
        open, active document. Changes: the document's unit system. Returns: `data` with
        `unit_system`, the values applied and observed, and `verified`.

        Args:
            input_data: The units. `unit_system` (mm, cm, m, in or ft) is
                required.

        Returns:
            dict[str, Any]: The units set.
        """
        input_data = normalize_input(input_data, SetUnitsInput)
        result = await adapter.set_units(input_data.unit_system)
        require_success(result, context="Failed to set units")
        data = result.data if isinstance(result.data, dict) else {}
        applied = data.get("unit_system", input_data.unit_system)
        message = f"Set document units to {applied}"
        if data.get("verified") is None:
            message += " (could not be read back to confirm)"
        return {
            "status": "success",
            "message": message,
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_cut_extrude(input_data: CreateCutExtrudeInput) -> dict[str, Any]:
        """Cut material from the active part with a closed sketch profile: holes, slots, windows.

        Use it after `exit_sketch`. Pass `sketch_name` unless the sketch you just closed
        is the one: with no name only that sketch is used, and any doubt is an error
        naming the sketches found. A one-way cut that finds no material is retried the
        other way (`direction_flipped`). For a sketch inside the body, use
        ThroughAllBoth. Needs: an open part with a solid body. Changes: adds a
        Cut-Extrude feature. Returns: `cut_extrude` (`name`, `sketch_name`, the
        `end_condition` used, `direction_flipped`, and `draft_angle`/`draft_outward`
        when drafted) and `measured_change` (volume, bounding box and solid-body
        count before and after; left out when the model can't be read).

        Args:
            input_data: The cut. `depth` (mm) is required; `sketch_name`,
                `end_condition` (Blind, ThroughAll, ThroughAllBoth; others are an error),
                `both_directions`, `reverse_direction` and `draft_angle` have
                defaults.

        Returns:
            dict[str, Any]: The created cut.
        """
        input_data = normalize_input(input_data, CreateCutExtrudeInput)
        params = ExtrusionParameters(
            depth=input_data.depth,
            draft_angle=input_data.draft_angle,
            reverse_direction=input_data.reverse_direction,
            both_directions=input_data.both_directions,
            thin_feature=False,
            thin_thickness=None,
            end_condition=input_data.end_condition,
            merge_result=False,
            feature_scope=False,
            auto_select=True,
            sketch_name=input_data.sketch_name,
        )
        before = await _read_summary(adapter)
        result = await adapter.create_cut_extrude(params)
        require_success(result, context="Failed to create cut-extrude")
        after = await _read_summary(adapter) if before is not None else None
        feature = result.data
        feature_params = _result_value(feature, "parameters", default={})
        sketch_used = (
            feature_params.get("sketch_name")
            if isinstance(feature_params, dict)
            else None
        ) or input_data.sketch_name
        flipped = bool(
            isinstance(feature_params, dict) and feature_params.get("direction_flipped")
        )
        name = _result_value(feature, "feature_name", "name", default="Cut-Extrude")
        message = f"Created cut-extrude: {name}"
        if flipped:
            message += (
                " (the requested direction found no material, so it cut the other way)"
            )
        applied = feature_params if isinstance(feature_params, dict) else {}
        cut: dict[str, Any] = {
            "name": name,
            "depth": input_data.depth,
            "sketch_name": sketch_used,
            "end_condition": applied.get("end_condition") or input_data.end_condition,
            "direction_flipped": flipped,
        }
        if input_data.draft_angle:
            cut["draft_angle"] = input_data.draft_angle
            cut["draft_outward"] = applied.get("draft_outward")
        reply = {
            "status": "success",
            "message": message,
            "cut_extrude": cut,
            "execution_time": result.execution_time,
        }
        return _attach_measured_change(reply, before, after)

    @mcp.tool()
    async def add_fillet(input_data: AddFilletInput) -> dict[str, Any]:
        """Round edges of the active part with a constant-radius fillet.

        Name the edges as "Edge<1>", a point "x,y,z" (metres) or "face:x,y,z" for every
        edge of a face; or leave `edge_names` empty to use the current selection (e.g.
        from `select_face_edges`). A fillet that leaves the volume unchanged is an
        error. Needs: an open part with a solid body. Changes: adds a Fillet feature.
        Returns: `fillet` with `name` (null if unreadable), `radius` and `edges`.

        Args:
            input_data: The fillet. `radius` (mm) is required; `edge_names`
                defaults to the current selection.

        Returns:
            dict[str, Any]: The created fillet.
        """
        input_data = normalize_input(input_data, AddFilletInput)
        result = await adapter.add_fillet(input_data.radius, input_data.edge_names)
        require_success(result, context="Failed to add fillet")
        name = _result_value(result.data, "feature_name", "name") or None
        return {
            "status": "success",
            "message": f"Created fillet: {name or 'its name could not be read'}",
            "fillet": {
                "name": name,
                "radius": input_data.radius,
                "edges": input_data.edge_names,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_chamfer(input_data: AddChamferInput) -> dict[str, Any]:
        """Bevel edges of the active part with a chamfer: `distance` along one face at `angle` (45 by default).

        Name the edges as "Edge<1>", a point "x,y,z" (metres) or "face:x,y,z" for every
        edge of a face; or leave `edge_names` empty to use the current selection (e.g.
        from `select_face_edges`). At 45 degrees both legs equal `distance`; at another
        angle, `flip` swaps which face `distance` is measured on. Needs: an open part
        with a solid body. Changes: adds a Chamfer feature. Returns: `chamfer` with
        `name`, `distance`, `angle`, `flip` and `edges`.

        Args:
            input_data: The chamfer. `distance` (mm) is required; `edge_names`
                defaults to the current selection.

        Returns:
            dict[str, Any]: The created chamfer.
        """
        input_data = normalize_input(input_data, AddChamferInput)
        result = await adapter.add_chamfer(
            input_data.distance,
            input_data.edge_names,
            input_data.angle,
            input_data.flip,
        )
        require_success(result, context="Failed to add chamfer")
        feature = result.data
        return {
            "status": "success",
            "message": f"Created chamfer: {_result_value(feature, 'feature_name', 'name', default='Chamfer')}",
            "chamfer": {
                "name": _result_value(
                    feature, "feature_name", "name", default="Chamfer"
                ),
                "distance": input_data.distance,
                "angle": input_data.angle,
                "flip": input_data.flip,
                "edges": input_data.edge_names,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_sweep(input_data: CreateSweepInput) -> dict[str, Any]:
        """Sweep a closed profile sketch along a path sketch to make a solid (Insert > Boss/Base > Sweep).

        Draw the closed profile and the open path as two sketches first. The profile is
        the sketch you closed last that isn't the path, or `profile`. Guides
        (`guide_curves`, or model edges by `guide_edge_points_mm`) stretch the
        profile where they touch it, e.g. a handle that widens to the middle.
        Needs: an open part with both
        sketches. Changes: adds a Sweep feature. Returns: `sweep` with `name`, `path`,
        `twist_along_path` and `twist_angle`.

        Args:
            input_data: The sweep. `path` (the path sketch's name) is required;
                `twist_along_path`, `twist_angle` (degrees) and `merge_result` have
                defaults.

        Returns:
            dict[str, Any]: The created sweep.
        """
        input_data = normalize_input(input_data, CreateSweepInput)
        params = SweepParameters(
            path=input_data.path,
            twist_along_path=input_data.twist_along_path,
            twist_angle=input_data.twist_angle,
            merge_result=input_data.merge_result,
            profile=input_data.profile,
            guide_curves=input_data.guide_curves,
            guide_edge_points_mm=input_data.guide_edge_points_mm,
            orientation=input_data.orientation,
        )
        result = await adapter.create_sweep(params)
        require_success(result, context="Failed to create sweep")
        feature = result.data
        return {
            "status": "success",
            "message": f"Created sweep: {_result_value(feature, 'feature_name', 'name', default='Sweep')}",
            "sweep": {
                "name": _result_value(feature, "feature_name", "name", default="Sweep"),
                "path": input_data.path,
                "twist_along_path": input_data.twist_along_path,
                "twist_angle": input_data.twist_angle,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_loft(input_data: CreateLoftInput) -> dict[str, Any]:
        """Loft a solid through two or more closed profile sketches, in order (Insert > Boss/Base > Loft).

        Use it for shapes that change section, such as a wing or a transition duct. Put
        each profile on its own plane (see `create_reference_plane`). Needs: an open
        part with the profile sketches. Changes: adds a Loft feature. Returns: `loft`
        with `name`, `profiles` and `guide_curves`.

        Args:
            input_data: The loft. `profiles` (sketch names, in order) is required;
                `guide_curves`, `start_tangent`, `end_tangent` and `merge_result`
                have defaults.

        Returns:
            dict[str, Any]: The created loft.
        """
        input_data = normalize_input(input_data, CreateLoftInput)
        params = LoftParameters(
            profiles=input_data.profiles,
            guide_curves=input_data.guide_curves,
            start_tangent=input_data.start_tangent,
            end_tangent=input_data.end_tangent,
            merge_result=input_data.merge_result,
        )
        result = await adapter.create_loft(params)
        require_success(result, context="Failed to create loft")
        feature = result.data
        return {
            "status": "success",
            "message": f"Created loft: {_result_value(feature, 'feature_name', 'name', default='Loft')}",
            "loft": {
                "name": _result_value(feature, "feature_name", "name", default="Loft"),
                "profiles": input_data.profiles,
                "guide_curves": input_data.guide_curves,
            },
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def insert_components(input_data: InsertComponentsInput) -> dict[str, Any]:
        """Insert 1 to 100 parts or assemblies and rebuild once.

        Needs: an active assembly. Changes: inserts items in order and keeps
        earlier inserts on failure. Returns: inserted names, paths and measured
        origin positions in mm, plus count.

        Args:
            input_data: Each item needs file_path, x_mm, y_mm and z_mm.
                Optionally give configuration and fixed (true fixes, false floats).

        Returns:
            dict[str, Any]: Inserted components in request order.
        """
        request = normalize_input(input_data, InsertComponentsInput)
        require_capability(
            adapter,
            "insert_components",
            "The active adapter does not support insert_components.",
        )
        result = await adapter.insert_components(
            [item.model_dump(exclude_none=True) for item in request.items]
        )
        require_success(result, context="Failed to insert components", with_data=True)
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Inserted {data['count']} component(s)",
            **data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def insert_component(input_data: InsertComponentInput) -> dict[str, Any]:
        """Insert a part or sub-assembly file into the active assembly at a position in mm.

        Use it after `create_assembly`, then position components with `add_mate`.
        SolidWorks places the centre of the part's bounding box at x, y, z;
        `anchor: origin` places the part's origin there instead, and `rotation`
        turns it. The first component is fixed. The file must contain solid
        geometry. Needs: an open, active assembly and the file on disk. Changes:
        adds a component. Returns: `component` with its instance name (which
        `add_mate` takes), `position`, `transform` (where its origin and centre
        ended up, `rotation_deg`, `fixed`) and the counts before and after.

        Args:
            input_data: The component. `file_path` is required; `x`, `y`, `z` (mm
                from the assembly origin) default to 0; `rotation` [rx, ry, rz]
                degrees; `anchor` center (default) or origin.

        Returns:
            dict[str, Any]: The inserted component.
        """
        input_data = normalize_input(input_data, InsertComponentInput)
        result = await adapter.insert_component(
            input_data.file_path,
            input_data.x,
            input_data.y,
            input_data.z,
            input_data.rotation,
            input_data.anchor,
            input_data.configuration,
        )
        require_success(result, context="Failed to insert component")
        data = result.data if isinstance(result.data, dict) else {}
        shown = data.get("configuration")
        return {
            "status": "success",
            "message": f"Inserted {data.get('component', 'component')}"
            + (f" showing {shown}" if shown else ""),
            "component": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def set_component_configuration(
        input_data: SetComponentConfigurationInput,
    ) -> dict[str, Any]:
        """Switch which configuration of its part an assembly component shows.

        Use it to show a part's variant (e.g. a 'Long' configuration) in the
        assembly after `insert_component`, which also takes `configuration`. The
        name is checked against the file's configurations (case ignored).
        Needs: an open assembly; the component unsuppressed and resolved.
        Changes: the component's referenced configuration, then rebuilds.
        Returns: `configuration` read back, `previous` and the file's
        `configurations`.

        Args:
            input_data: `component` (from `list_components`) and `configuration`.

        Returns:
            dict[str, Any]: The configuration before and after.
        """
        input_data = normalize_input(input_data, SetComponentConfigurationInput)
        result = await adapter.set_component_configuration(
            input_data.component, input_data.configuration
        )
        require_success(result, context="Failed to switch the configuration")
        data = result.data if isinstance(result.data, dict) else {}
        return {
            "status": "success",
            "message": f"{data.get('component', input_data.component)} shows "
            f"{data.get('configuration')} (was {data.get('previous')})",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def get_component_transform(
        input_data: GetComponentTransformInput,
    ) -> dict[str, Any]:
        """Read where an assembly component sits: its origin, centre and rotation.

        Use it to check a placement after `insert_component`, `add_mate` or
        `set_component_transform`. Needs: an open assembly with the component.
        Changes: nothing. Returns: `transform` with `origin_mm` (the part's origin in
        the assembly), `center_mm` (its bounding-box centre), `rotation_deg` ([rx,
        ry, rz] about X, then Y, then Z), `axes` (where the part's X, Y and Z axes
        point) and `fixed`.

        Args:
            input_data: `component`, the instance name from `list_components`.

        Returns:
            dict[str, Any]: The component's placement.
        """
        input_data = normalize_input(input_data, GetComponentTransformInput)
        result = await adapter.get_component_transform(input_data.component)
        require_success(result, context="Failed to read the component's placement")
        data = result.data if isinstance(result.data, dict) else {}
        return {
            "status": "success",
            "message": f"{data.get('component', input_data.component)} has its "
            f"origin at {data.get('origin_mm')} mm, turned "
            f"{data.get('rotation_deg')} degrees",
            "transform": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def set_component_transform(
        input_data: SetComponentTransformInput,
    ) -> dict[str, Any]:
        """Move and turn an assembly component to an exact position and rotation.

        `position` is where the anchor point goes (mm from the assembly origin):
        `center` (default) is the part's bounding-box centre, `origin` its origin.
        `rotation` [rx, ry, rz] turns it about the assembly X, then Y, then Z axes
        from its unturned state; leave `position` out to turn it in place, or
        `rotation` out to keep it. The fixed first component moves too. Mates win:
        a mated component may stay where they hold it (`moved_as_asked` false).
        Needs: an open assembly. Changes: the component's placement. Returns:
        `transform` read back after a rebuild, with `before`, `asked` and
        `moved_as_asked`.

        Args:
            input_data: `component` and at least one of `position` and
                `rotation`; `anchor` center (default) or origin.

        Returns:
            dict[str, Any]: The placement before and after.
        """
        input_data = normalize_input(input_data, SetComponentTransformInput)
        result = await adapter.set_component_transform(
            input_data.component,
            input_data.position,
            input_data.rotation,
            input_data.anchor,
        )
        require_success(result, context="Failed to place the component")
        data = result.data if isinstance(result.data, dict) else {}
        name = data.get("component", input_data.component)
        message = (
            f"Moved {name}: origin at {data.get('origin_mm')} mm, turned "
            f"{data.get('rotation_deg')} degrees"
            if data.get("moved_as_asked", True)
            else f"{name} did not move as asked: its mates hold it"
        )
        return {
            "status": "success",
            "message": message,
            "transform": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_mate(input_data: AddMateInput) -> dict[str, Any]:
        """Mate two components of the active assembly: coincident, concentric, parallel, perpendicular, tangent, distance, angle, limit or lock.

        Give subassembly to save the entire child file. Use names local to it.
        Each side is a named reference plane or axis (`entity_a`, e.g. "Front Plane"),
        or a face given by a point on it (`face_a`, mm, in that part's own coordinates):
        a pin's round face and a hole's face make a concentric mate. A limit mate is a
        distance or angle mate with `min_distance`/`max_distance` (mm) or
        `min_angle`/`max_angle` (degrees); its `distance`/`angle` must lie between.
        `lock` holds the two components together and takes no entities or faces. Get
        instance names from `list_components`. Needs: an open assembly with both
        components. Changes: adds a mate and may move components. Returns: `mate` with
        `name` (what `edit_mate`, `sweep_mate` and `delete_mate` take), `mate_type`,
        `components`, `entities`, `limits` (read back), `geometry_moved` and
        `moved_components`.

        Args:
            input_data: The mate. `component_a` and `component_b` are required;
                each side takes `entity_*` or `face_*` (default "Front Plane");
                `mate_type` (coincident), `alignment`, `distance` (mm), `angle`
                (degrees) and the limits have defaults.

        Returns:
            dict[str, Any]: The mate added.
        """
        input_data = normalize_input(input_data, AddMateInput)
        result = await adapter.add_mate(
            input_data.component_a,
            input_data.component_b,
            input_data.entity_a or "Front Plane",
            input_data.entity_b or "Front Plane",
            input_data.mate_type,
            input_data.alignment,
            input_data.distance,
            input_data.angle,
            input_data.face_a,
            input_data.face_b,
            input_data.limits(),
            input_data.subassembly,
        )
        require_success(result, context="Failed to add mate")
        data = result.data if isinstance(result.data, dict) else {}
        kind = ("limit " if data.get("limits") else "") + input_data.mate_type
        message = (
            f"Added {kind} mate between "
            f"{input_data.component_a} and {input_data.component_b}"
        )
        # SolidWorks accepts a mate whose constraint is already
        # satisfied and moves nothing. That is a real success, but
        # saying so plainly beats leaving the caller to infer it.
        if data.get("geometry_moved") is False:
            message += " (no component moved - the constraint was already satisfied)"
        return {
            "status": "success",
            "message": message,
            "mate": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def measure_clearance(input_data: MeasureClearanceInput) -> dict[str, Any]:
        """Find the smallest gap from component_a to one or more component_b instances.

        Read-only. Needs an active assembly. Returns the nearest pair and both closest
        points in assembly mm. At zero use check_interference to check overlap.

        Args:
            input_data: Reference component and one or more other instances.
        """
        request = normalize_input(input_data, MeasureClearanceInput)
        require_capability(
            adapter,
            "measure_clearance",
            "The active adapter does not support measure_clearance.",
        )
        result = await adapter.measure_clearance(
            request.component_a, request.component_b
        )
        require_success(result, context="Failed to measure clearance")
        return {
            "status": "success",
            "message": f"Minimum clearance {(result.data or {}).get('clearance_mm')} mm",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def sweep_mate(input_data: SweepMateInput) -> dict[str, Any]:
        """Sample a distance or angle mate in an assembly and restore it.

        Changes: temporarily edits the mate and rebuilds at each step. Negative
        distances temporarily flip the mate across configurations. Contact
        counts as collision unless `count_contact` is false (give that for a
        slide, a hinge or anything else whose parts touch while they move;
        then only overlaps count). Only sampled poses are checked. Returns
        steps, worst measured gap, first_collision and restoration readback.

        Args:
            input_data: Mate name, endpoints in mm or degrees, 2 to 100 steps and optional component names and pairs.
        """
        request = normalize_input(input_data, SweepMateInput)
        require_capability(
            adapter, "sweep_mate", "The active adapter does not support sweep_mate."
        )
        result = await adapter.sweep_mate(
            request.name,
            request.start,
            request.end,
            request.steps,
            request.components,
            request.clearance_pairs,
            request.count_contact,
        )
        require_success(result, context="Failed to sweep mate")
        return {
            "status": "success",
            "message": f"Checked {request.steps} poses and restored {request.name}",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def list_mates(input_data: ListMatesInput | None = None) -> dict[str, Any]:
        """List the mates of the active assembly: type, components, distance or angle.

        Give subassembly to inspect a child assembly by instance name.
        Use it to see how an assembly is held together before changing it.
        Needs: an open assembly. Changes: nothing. Returns: `data` with
        `mates` (each `name`, `type`, `alignment`, `flipped`, `components`,
        `distance_mm`, `angle_deg`, `suppressed`) and `count`.

        Args:
            input_data: Optional subassembly instance from list_components.

        Returns:
            dict[str, Any]: The mates in the requested assembly.
        """
        require_capability(
            adapter, "list_mates", "The active adapter does not support list_mates."
        )
        request = normalize_input(input_data or {}, ListMatesInput)
        result = await adapter.list_mates(request.subassembly)
        require_success(result, context="Failed to list the mates")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"{data.get('count')} mate(s): "
            + ", ".join(f"{m['name']} ({m['type']})" for m in data.get("mates", [])),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def edit_mate(input_data: EditMateInput) -> dict[str, Any]:
        """Change a distance or angle mate's value, or flip a mate, in the active assembly.

        Give the mate's `name` (from `list_mates`) and `distance_mm` (a
        distance mate), `angle_deg` (an angle mate) and/or `flip`. The
        assembly is rebuilt; a change the other mates can't satisfy is put
        back and reported. A coincident, concentric, parallel or tangent mate
        flips by its alignment (aligned / anti-aligned); a flip that changes
        nothing is an error. A value applies to every configuration unless
        `configurations` is 'this' or names some: that is how each
        configuration keeps its own pose (check it with
        `verify_configuration_poses`). Needs: an open assembly. Changes: the
        mate and the components it moves. Returns: `data` with the `mate`
        read back, its values `before`, `moved_components`, `scope`, `active`
        and, for some configurations, the `values` read back in each.

        Args:
            input_data: `name` is required; at least one of `distance_mm`,
                `angle_deg` and `flip`.

        Returns:
            dict[str, Any]: The mate, read back.
        """
        input_data = normalize_input(input_data, EditMateInput)
        require_capability(
            adapter,
            "edit_mate",
            "The active adapter does not support edit_mate; no mate was changed.",
        )
        result = await adapter.edit_mate(
            input_data.name,
            input_data.distance_mm,
            input_data.angle_deg,
            input_data.flip,
            input_data.configurations,
        )
        require_success(result, context="Failed to change the mate")
        data = result.data or {}
        mate = data.get("mate") or {}
        if mate.get("distance_mm") is not None:
            value = f" to {mate.get('distance_mm')} mm"
        elif mate.get("angle_deg") is not None:
            value = f" to {mate.get('angle_deg')}°"
        else:
            value = ""
        moved = ", ".join(data.get("moved_components") or []) or "nothing"
        # Coincident, concentric, parallel and tangent mates flip by alignment.
        side = (
            f"alignment {mate.get('alignment')}"
            if mate.get("type") in ("coincident", "concentric", "parallel", "tangent")
            else f"flipped {mate.get('flipped')}"
        )
        values = data.get("values")
        where = (
            f" in {', '.join(values)}"
            if values
            else (
                " in every configuration"
                if input_data.distance_mm is not None
                or input_data.angle_deg is not None
                else ""
            )
        )
        return {
            "status": "success",
            "message": f"Set {mate.get('name')}{value}{where}, {side}; moved {moved}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def delete_mate(input_data: DeleteMateInput) -> dict[str, Any]:
        """Delete a mate from the active assembly by name.

        Give subassembly to delete there and save the entire child file.
        The components stay where they are, free to move where the mate held
        them. Needs: an open assembly. Changes: removes the mate. Returns:
        `data` with `deleted` and the `mates` left (as `list_mates`).

        Args:
            input_data: `name` (from `list_mates`) is required.

        Returns:
            dict[str, Any]: The mates left.
        """
        input_data = normalize_input(input_data, DeleteMateInput)
        require_capability(
            adapter,
            "delete_mate",
            "The active adapter does not support delete_mate; no mate was deleted.",
        )
        result = await adapter.delete_mate(input_data.name, input_data.subassembly)
        require_success(result, context="Failed to delete the mate")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Deleted {data.get('deleted')}; {data.get('count')} mate(s) left",
            "data": data,
            "execution_time": result.execution_time,
        }

    def _explode_reply(result: Any, what: str) -> dict[str, Any]:
        data = result.data or {}
        steps = "; ".join(
            f"{s.get('name')}: {', '.join(s.get('components') or [])} "
            f"{s.get('distance_mm')} mm"
            for s in data.get("steps", [])
        )
        return {
            "status": "success",
            "message": f"{what}: {steps or 'no steps'}; "
            f"{'exploded' if data.get('exploded') else 'collapsed'}"
            + (f" ({data['view']})" if data.get("view") else ""),
            "data": data,
            "execution_time": result.execution_time,
        }

    def _copies_reply(result: Any, what: str) -> dict[str, Any]:
        data = result.data or {}
        added = data.get("added") or {}
        where = ", ".join(
            f"{name} at {centre} mm" if centre else name
            for name, centre in added.items()
        )
        return {
            "status": "success",
            "message": f"{what} {', '.join(data.get('seed') or [])}: {where}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_mold_cavity(input_data: CreateMoldCavityInput) -> dict[str, Any]:
        """Cut the shapes of assembly cores into a mold part.

        Needs: an active assembly with intersecting top-level components.
        Changes: adds a Cavity feature to the mold part in context.
        Returns: the component names, feature name and mold volumes in mm^3.

        Args:
            input_data: Mold and core instance names, optional scale percent and reference.

        Returns:
            dict[str, Any]: The feature, volumes before and after, and removed volume.
        """
        input_data = normalize_input(input_data, CreateMoldCavityInput)
        require_capability(
            adapter,
            "create_mold_cavity",
            "The active adapter does not support create_mold_cavity.",
        )
        result = await adapter.create_mold_cavity(
            input_data.mold_component,
            input_data.core_components,
            input_data.scale_percent,
            input_data.scale_about,
        )
        require_success(result, context="Failed to create the mold cavity")
        return {
            "status": "success",
            "message": f"Created a cavity in {input_data.mold_component}.",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def pattern_components_linear(
        input_data: PatternComponentsLinearInput,
    ) -> dict[str, Any]:
        """Repeat assembly components in a row along a component edge.

        `count` instances in all (the original included), `spacing_mm` apart,
        along the straight edge through `edge_point_mm`; `reverse` runs the
        other way. The reply gives every new instance's centre of mass, so
        check it went the way you meant. Needs: an open assembly. Changes:
        adds a pattern feature and instances. Returns: `data` with `feature`,
        `added` (name -> centre, mm) and `components`.

        Args:
            input_data: `components`, `edge_point_mm`, `count` and
                `spacing_mm` are required; `reverse` is optional.

        Returns:
            dict[str, Any]: The new instances, read back.
        """
        input_data = normalize_input(input_data, PatternComponentsLinearInput)
        require_capability(
            adapter,
            "pattern_components_linear",
            "The active adapter does not support pattern_components_linear; nothing "
            "was added.",
        )
        result = await adapter.pattern_components_linear(
            input_data.components,
            input_data.edge_point_mm,
            input_data.count,
            input_data.spacing_mm,
            input_data.reverse,
        )
        require_success(result, context="Failed to pattern the components")
        return _copies_reply(result, "Patterned")

    @mcp.tool()
    async def pattern_components_circular(
        input_data: PatternComponentsCircularInput,
    ) -> dict[str, Any]:
        """Repeat assembly components round an axis given by a component edge.

        `count` instances in all, spread evenly over `angle_deg` (360 for a
        full circle) about the edge through `axis_edge_point_mm`. The reply
        gives every new instance's centre of mass. Needs: an open assembly.
        Changes: adds a pattern feature and instances. Returns: `data` with
        `feature`, `added` (name -> centre, mm) and `components`.

        Args:
            input_data: `components`, `axis_edge_point_mm` and `count` are
                required; `angle_deg` is optional.

        Returns:
            dict[str, Any]: The new instances, read back.
        """
        input_data = normalize_input(input_data, PatternComponentsCircularInput)
        require_capability(
            adapter,
            "pattern_components_circular",
            "The active adapter does not support pattern_components_circular; "
            "nothing was added.",
        )
        result = await adapter.pattern_components_circular(
            input_data.components,
            input_data.axis_edge_point_mm,
            input_data.count,
            input_data.angle_deg,
        )
        require_success(result, context="Failed to pattern the components")
        return _copies_reply(result, "Patterned")

    @mcp.tool()
    async def mirror_components(input_data: MirrorComponentsInput) -> dict[str, Any]:
        """Mirror assembly components about a plane as copies of the same parts.

        No new part files are made: each copy is the same part placed as the
        mirror image's position (for a true opposite-hand part, make one).
        The reply gives every copy's centre of mass. Needs: an open assembly.
        Changes: adds a mirror feature and copies. Returns: `data` with
        `feature`, `plane`, `added` (name -> centre, mm) and `components`.

        Args:
            input_data: `components` and `plane` are required.

        Returns:
            dict[str, Any]: The copies, read back.
        """
        input_data = normalize_input(input_data, MirrorComponentsInput)
        require_capability(
            adapter,
            "mirror_components",
            "The active adapter does not support mirror_components; nothing was added.",
        )
        result = await adapter.mirror_components(
            input_data.components, input_data.plane
        )
        require_success(result, context="Failed to mirror the components")
        return _copies_reply(result, "Mirrored")

    @mcp.tool()
    async def add_explode_step(input_data: AddExplodeStepInput) -> dict[str, Any]:
        """Pull components of the active assembly apart along an axis, as a step of its exploded view.

        The exploded view is made on the first step and shown. Each step
        moves the components `distance_mm` along an assembly axis (x, y, z or
        negative); the reply reads every step back and how far each
        component moved. Needs: an open assembly. Changes: adds an explode
        step (mates are untouched). Returns: `data` with `steps` (each
        `name`, `components`, `distance_mm`, `move_mm`), `exploded`, `view`,
        and `moved_mm` per component.

        Args:
            input_data: `components`, `axis` and `distance_mm` are required.

        Returns:
            dict[str, Any]: The steps, read back.
        """
        input_data = normalize_input(input_data, AddExplodeStepInput)
        require_capability(
            adapter,
            "add_explode_step",
            "The active adapter does not support add_explode_step; nothing was moved.",
        )
        result = await adapter.add_explode_step(
            input_data.components, input_data.axis, input_data.distance_mm
        )
        require_success(result, context="Failed to add the explode step")
        return _explode_reply(result, "Explode step added")

    @mcp.tool()
    async def list_explode_steps() -> dict[str, Any]:
        """List the explode steps of the active assembly, its exploded views and whether it is shown exploded.

        The steps are the current view's. Read-only. Needs: an open
        assembly. Returns: `data` with `steps` (each `name`, `components`,
        `distance_mm`, `move_mm`), `exploded`, `configuration`, `view` (the
        current one, null when it cannot be told), `views` (this
        configuration's) and `views_by_configuration`.
        """
        require_capability(
            adapter,
            "list_explode_steps",
            "The active adapter does not support list_explode_steps.",
        )
        result = await adapter.list_explode_steps()
        require_success(result, context="Failed to list the explode steps")
        return _explode_reply(result, "Explode steps")

    @mcp.tool()
    async def add_exploded_view() -> dict[str, Any]:
        """Add a new, empty exploded view to the active assembly's active configuration and show it.

        An assembly can hold several exploded views (a full explode and a
        partial one), each configuration its own; `add_explode_step` calls
        after this fill the new view, and `set_exploded` with `view` switches
        between them. Needs: an open assembly. Changes: adds an exploded
        view. Returns: `data` with `added` (its name), `steps` (none),
        `exploded`, `configuration`, `view`, `views` and
        `views_by_configuration`.
        """
        require_capability(
            adapter,
            "add_exploded_view",
            "The active adapter does not support add_exploded_view; nothing was added.",
        )
        result = await adapter.add_exploded_view()
        require_success(result, context="Failed to add the exploded view")
        return _explode_reply(result, f"Added {(result.data or {}).get('added')}")

    @mcp.tool()
    async def delete_explode_step(input_data: ExplodeStepNameInput) -> dict[str, Any]:
        """Delete an explode step of the active assembly by name; its components move back.

        Needs: an open assembly with the step. Changes: removes the step.
        Returns: `data` with the `steps` left, `exploded` and `deleted`.

        Args:
            input_data: `name` (from `list_explode_steps`) is required.

        Returns:
            dict[str, Any]: The steps left.
        """
        input_data = normalize_input(input_data, ExplodeStepNameInput)
        require_capability(
            adapter,
            "delete_explode_step",
            "The active adapter does not support delete_explode_step.",
        )
        result = await adapter.delete_explode_step(input_data.name)
        require_success(result, context="Failed to delete the explode step")
        return _explode_reply(result, f"Deleted {(result.data or {}).get('deleted')}")

    @mcp.tool()
    async def auto_explode() -> dict[str, Any]:
        """Explode the active assembly automatically: SOLIDWORKS moves the parts apart along their mates.

        A quick exploded view without choosing components or distances.
        SOLIDWORKS strings the parts out along the mate directions, often in
        one long line: 13 parts spread about 1.6 m. For a compact, readable
        layout use `add_explode_step` per component instead. Refused while the
        assembly already has explode steps (delete them first). The move is
        read from the components' positions, and a call that moves nothing
        is an error. Needs: an open assembly with two or more components.
        Changes: adds an exploded view and its steps, shown exploded.
        Returns: `data` with `steps`, `exploded`, `view`, `moved_mm` (each
        component's move) and `moved` (the components that moved).
        """
        require_capability(
            adapter,
            "auto_explode",
            "The active adapter does not support auto_explode; nothing was moved.",
        )
        result = await adapter.auto_explode()
        require_success(result, context="Failed to explode the assembly")
        moved = (result.data or {}).get("moved") or []
        return _explode_reply(
            result, f"Exploded automatically; moved {', '.join(moved)}"
        )

    @mcp.tool()
    async def set_exploded(input_data: SetExplodedInput) -> dict[str, Any]:
        """Explode or collapse the active assembly's exploded view, or show another one.

        Each configuration has its own exploded views; name one in `view` to
        show it (its configuration is activated first when needed). Needs:
        an open assembly with an exploded view. Changes: how the assembly is
        shown and, for a view of another configuration, the active
        configuration (no positions or mates change). Returns: `data` with
        `steps`, `exploded`, `configuration`, `view`, `views` and
        `views_by_configuration`.

        Args:
            input_data: `exploded` (true to explode, false to collapse) and
                optionally `view`.

        Returns:
            dict[str, Any]: The view's state, read back.
        """
        input_data = normalize_input(input_data, SetExplodedInput)
        require_capability(
            adapter, "set_exploded", "The active adapter does not support set_exploded."
        )
        result = await adapter.set_exploded(input_data.exploded, input_data.view)
        require_success(result, context="Failed to change the exploded view")
        return _explode_reply(
            result, "Exploded" if input_data.exploded else "Collapsed"
        )

    @mcp.tool()
    async def set_component_state(input_data: SetComponentStateInput) -> dict[str, Any]:
        """Fix or float a component of the active assembly, or make a sub-assembly rigid or flexible.

        Float a part so mates can position it (the first part inserted is fixed); fix
        one to hold it still. Make a sub-assembly flexible so its own mates move in
        this assembly (a crank whose knob turns). Only what you pass changes: the
        component's suppression, visibility and configuration are kept. Needs: an
        open assembly. Changes: the component's fixed or solving state. Returns:
        `state` with `component`, `before` and `after` (`fixed`, `flexible` and the
        properties kept).

        Args:
            input_data: The component and what to change: `fixed`, `flexible` or
                both.

        Returns:
            dict[str, Any]: The state before and after.
        """
        input_data = normalize_input(input_data, SetComponentStateInput)
        result = await adapter.set_component_state(
            input_data.component, input_data.fixed, input_data.flexible
        )
        require_success(result, context="Failed to set the component state")
        data = result.data if isinstance(result.data, dict) else {}
        after = data.get("after", {})
        words = []
        if input_data.fixed is not None:
            words.append("fixed" if after.get("fixed") else "floating")
        if input_data.flexible is not None:
            words.append("flexible" if after.get("flexible") else "rigid")
        return {
            "status": "success",
            "message": f"{input_data.component} is now {' and '.join(words)}",
            "state": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_route(input_data: CreateRouteInput) -> dict[str, Any]:
        """Create a cable route from a connector through waypoints in mm.

        Needs: a saved active assembly and SOLIDWORKS Routing loaded at startup.
        Changes: places the connector at the origin and adds a harness.
        Set end_component to finish at an existing top-level connector after the last waypoint.
        Returns: the component, connector, stub ends, absolute waypoints,
        segment count and measured length in mm.

        Args:
            input_data: Connector path, configuration and points in mm. Each
                point is relative to the stub end unless relative_to_stub is false.

        Returns:
            dict[str, Any]: The new harness and its measured length.
        """
        request = normalize_input(input_data, CreateRouteInput)
        require_capability(
            adapter, "create_route", "The active adapter does not support create_route."
        )
        result = await adapter.create_route(
            request.connector_path,
            request.points_mm,
            request.configuration,
            request.relative_to_stub,
            request.end_component,
        )
        require_success(result, context="Failed to create a cable route")
        return {
            "status": "success",
            "message": "Created a cable route.",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def list_routes() -> dict[str, Any]:
        """List cable routes, segment lengths, bend radii and wires in the active assembly.

        Needs: an active assembly and SOLIDWORKS Routing to inspect harnesses.
        Read-only. Returns: top-level routes with lengths in mm.
        """
        require_capability(
            adapter, "list_routes", "The active adapter does not support list_routes."
        )
        result = await adapter.list_routes()
        require_success(result, context="Failed to list cable routes")
        routes = (result.data or {}).get("routes", [])
        return {
            "status": "success",
            "message": f"Found {len(routes)} cable route(s)."
            if routes
            else "No cable routes in the active assembly.",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def list_components() -> dict[str, Any]:
        """List the top-level components of the active assembly by instance name, e.g. "bracket-1".

        Use it before `add_mate`, which takes these names. Needs: an open, active
        assembly. Read-only. Returns: `components` (instance names).
        """
        result = await adapter.list_components()
        require_success(result, context="Failed to list components")
        components = result.data if isinstance(result.data, list) else []
        return {
            "status": "success",
            "message": f"{len(components)} component(s) in the assembly",
            "components": components,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def delete_feature(input_data: DeleteFeatureInput) -> dict[str, Any]:
        """Delete a feature or sketch from the active model, along with the features that depend on it.

        Use `suppress_feature` instead when you might want it back. Find names with
        `list_features`. Needs: an open part or assembly. Changes: removes the feature
        and its dependents (`undo` can restore them). Returns: `data` with `deleted`,
        `features_before`, `features_after` and `features_removed`.

        Args:
            input_data: The feature. `name` (e.g. "Fillet1") is required.

        Returns:
            dict[str, Any]: What was deleted.
        """
        input_data = normalize_input(input_data, DeleteFeatureInput)
        result = await adapter.delete_feature(input_data.name)
        require_success(result, context="Failed to delete feature")
        data = result.data if isinstance(result.data, dict) else {}
        removed = data.get("removed_features") or [input_data.name]
        return {
            "status": "success",
            "message": (
                f"Deleted {input_data.name}"
                + (
                    f" and {len(removed) - 1} dependent feature(s)"
                    if len(removed) > 1
                    else ""
                )
            ),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def suppress_feature(input_data: SuppressFeatureInput) -> dict[str, Any]:
        """Suppress or unsuppress a feature of the active model; suppressed features stay in the tree but are not built.

        Use it to turn off a feature that breaks the rebuild without deleting it. Needs:
        an open part or assembly. Changes: the feature's suppression state, and its
        children's. Returns: `data` with `feature`, `requested`, `suppressed` (read
        back; null when unreadable) and `was_suppressed`.

        Args:
            input_data: The feature. `name` is required; `suppress` defaults to on
                (pass false to unsuppress).

        Returns:
            dict[str, Any]: The new state.
        """
        input_data = normalize_input(input_data, SuppressFeatureInput)
        result = await adapter.suppress_feature(input_data.name, input_data.suppress)
        require_success(result, context="Failed to suppress feature")
        data = result.data if isinstance(result.data, dict) else {}
        verb = "Suppressed" if input_data.suppress else "Unsuppressed"
        message = f"{verb} {input_data.name}"
        if data.get("suppressed") is None:
            message += " (state could not be read back)"
        return {
            "status": "success",
            "message": message,
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def rename_feature(input_data: RenameFeatureInput) -> dict[str, Any]:
        """Rename a feature in the active model's feature tree.

        Use it to give features meaningful names (e.g. "MountingHoles"). The new name is
        read back: a name another feature already uses is an error. Renaming to the
        current name succeeds with no change. Needs: an open part or assembly. Changes:
        the feature's name. Returns: `data` with `old_name`, `new_name`, `renamed` and,
        when unchanged, `reason`.

        Args:
            input_data: The rename. `old_name` and `new_name` are required.

        Returns:
            dict[str, Any]: The rename.
        """
        input_data = normalize_input(input_data, RenameFeatureInput)
        result = await adapter.rename_feature(input_data.old_name, input_data.new_name)
        require_success(result, context="Failed to rename feature")
        data = result.data if isinstance(result.data, dict) else {}
        if data.get("renamed") is False:
            return {
                "status": "success",
                "message": (
                    f"{input_data.old_name} unchanged: "
                    + str(data.get("reason") or "no change")
                ),
                "data": data,
                "execution_time": result.execution_time,
            }
        return {
            "status": "success",
            "message": (
                f"Renamed {data.get('old_name', input_data.old_name)} to "
                f"{data.get('new_name', input_data.new_name)}"
            ),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def select_feature(input_data: SelectFeatureInput) -> dict[str, Any]:
        """Select a feature, sketch, plane or component by name in the active document.

        Use it to set up a selection that the next SolidWorks operation acts on.
        `append` adds to the selection instead of replacing it. A name that can't be
        selected is an error. Needs: an open document. Changes: the selection only.
        Returns: `data` with `selected_name` and `selection_count`.

        Args:
            input_data: The selection. `feature_name` is required; `append` is off.

        Returns:
            dict[str, Any]: The selection.
        """
        input_data = normalize_input(input_data, SelectFeatureInput)
        result = await adapter.select_feature(
            input_data.feature_name, input_data.append
        )
        require_success(result)
        data = result.data if isinstance(result.data, dict) else {}
        return {
            "status": "success",
            "message": (
                f"Selected {data.get('selected_name', input_data.feature_name)} "
                f"({data.get('selection_count', '?')} selected)"
            ),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def select_face_edges(input_data: SelectFaceEdgesInput) -> dict[str, Any]:
        """Select every edge of one face of the active part, ready for `add_fillet` or `add_chamfer` with no edge names.

        Pick the face with one of `point` (a point on it, mm), `side` (top, bottom,
        front, back, right, left or +X..-Z; the furthest flat face that way) or `plane`
        (the face lying on that plane). `edge_type` narrows to linear or circular edges
        (hole rims). Needs: an open part. Changes: the selection only. Returns: `data`
        with `face`, `edges`, `selected_edges` and `selection_count`.

        Args:
            input_data: The face. Give exactly one of `point`, `side` or `plane`;
                `edge_type` (all) and `append` (off) have defaults.

        Returns:
            dict[str, Any]: The edges selected.
        """
        input_data = normalize_input(input_data, SelectFaceEdgesInput)
        result = await adapter.select_face_edges(
            input_data.point,
            input_data.side,
            input_data.plane,
            input_data.edge_type,
            input_data.append,
        )
        require_success(result)
        data = result.data if isinstance(result.data, dict) else {}
        kinds = sorted({e.get("curve", "other") for e in data.get("edges", [])})
        return {
            "status": "success",
            "message": (
                f"Selected {data.get('selected_edges', 0)} edge(s) "
                f"({', '.join(kinds)}) on the face at "
                f"{data.get('face', {}).get('center_mm')} mm"
            ),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def list_faces(input_data: ListFacesInput | None = None) -> dict[str, Any]:
        """List the faces of the active part with their geometry, to find a described face ("the two bolt holes", "the ring-shaped end face") before acting on it.

        Each face has its surface type (plane, cylinder, cone, sphere, torus,
        other), area, box, `loop_count` (a face with a hole has 2+),
        `adjacent_faces`, a `point_on_face_mm` that lies on the face itself
        (never in a hole) and a `face_id` that stays valid across calls and
        rebuilds. Planes give an outward `normal`; cylinders an `axis`,
        `radius_mm` and `convexity` (`internal` = a hole or bore, `external` = a
        shaft or boss); cones an `axis_point_mm`, `radius_mm` and
        `half_angle_deg`. `groups` collects faces of the same type and size
        (e.g. two equal holes). To act on a face, pass its `point_on_face_mm`
        (mm) as the `point` of `select_face_edges` (then `add_fillet` /
        `add_chamfer` with empty `edge_names`) or as an `add_mate` face point;
        never as an `add_fillet` `'face:x,y,z'` spec, which takes metres.
        Needs: an open part. Read-only. Returns: `data` with `faces`, `groups`,
        `face_count`, `returned` and `truncated`.

        Args:
            input_data: Optional filters: `surface_type`, `min_area_mm2` and
                `limit` (200); omit for every face.

        Returns:
            dict[str, Any]: The faces and their groups.
        """
        input_data = normalize_input(input_data or ListFacesInput(), ListFacesInput)
        surface_types = input_data.surface_type
        result = await adapter.list_faces(
            None if surface_types is None else list(surface_types),
            input_data.min_area_mm2,
            input_data.limit,
            input_data.component,
        )
        require_success(result)
        data = result.data if isinstance(result.data, dict) else {}
        counts: dict[str, int] = {}
        for face in data.get("faces", []):
            counts[face.get("surface", "other")] = (
                counts.get(face.get("surface", "other"), 0) + 1
            )
        summary = ", ".join(f"{n} {kind}" for kind, n in counts.items()) or "none"
        more = " (truncated - raise `limit` or filter)" if data.get("truncated") else ""
        return {
            "status": "success",
            "message": (
                f"Listed {data.get('returned', 0)} of {data.get('face_count', 0)} "
                f"face(s): {summary}{more}"
            ),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def rebuild_model(
        input_data: RebuildModelInput | None = None,
    ) -> dict[str, Any]:
        """Rebuild the active model and report each feature that fails, with the reason and a fix.

        Use it after `set_dimension` or other edits to confirm the model is sound.
        Failing features make the call an error whose `data.errors` names each one, its
        SolidWorks error, what it depends on and a `hint`; warnings alone still succeed.
        Needs: an open part or assembly. Changes: rebuilds the model. Returns: `data`
        with `rebuilt`, `errors`, `error_count`, `warning_count` and `summary`.

        Args:
            input_data: Nothing is required: `top_level_only` is off (a full
                rebuild).

        Returns:
            dict[str, Any]: The rebuild report.
        """
        input_data = normalize_input(input_data or {}, RebuildModelInput)
        result = require_success(
            await adapter.rebuild_model(input_data.top_level_only), with_data=True
        )
        data = result.data if isinstance(result.data, dict) else None
        response: dict[str, Any] = {
            "status": "success",
            "message": (data or {}).get("summary") or "Rebuilt",
            "execution_time": result.execution_time,
        }
        if data is not None:
            response["data"] = data
        return response

    @mcp.tool()
    async def undo(input_data: UndoInput | None = None) -> dict[str, Any]:
        """Undo the last operations in the active model (Edit > Undo).

        Use it to step back after a feature went wrong. SolidWorks accepts an undo with
        nothing to undo, so the reply says whether the feature tree changed. Needs: an
        open document. Changes: reverts the last `count` operations. Returns: `data`
        with `requested_steps`, `features_before`, `features_after` and `tree_changed`.

        Args:
            input_data: Nothing is required: `count` defaults to 1.

        Returns:
            dict[str, Any]: What changed.
        """
        input_data = normalize_input(input_data or UndoInput(), UndoInput)
        result = await adapter.undo(input_data.count)
        require_success(result, context="Failed to undo")
        data = result.data if isinstance(result.data, dict) else {}
        changed = data.get("tree_changed")
        if changed is False:
            message = (
                f"Undo of {input_data.count} step(s) left the feature "
                "tree unchanged - there was nothing to undo"
            )
        else:
            message = f"Undid {input_data.count} step(s)"
        return {
            "status": "success",
            "message": message,
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_reference_plane(
        input_data: CreateReferencePlaneInput,
    ) -> dict[str, Any]:
        """Add a reference plane offset from, at an angle to, or on a plane or flat face.

        Use it to sketch somewhere other than the three default planes: pass the new
        plane's name to `create_sketch`. Offset: `reference` and a non-zero `offset`
        (mm). Angle: `reference`, `angle` (degrees) and `axis`, an axis lying in the
        reference (make one with `create_axis`). Face: `face_point`, a point on a flat
        face (sloped or not), with an `offset` or 0 for a plane on the face. Needs: an
        open part. Changes: adds a plane feature. Returns: `plane` with `name` and the
        inputs used.

        Args:
            input_data: The plane. Exactly one of `reference` and `face_point`;
                then `offset`, or `angle` with `axis`; `flip` is off.

        Returns:
            dict[str, Any]: The new plane.
        """
        input_data = normalize_input(input_data, CreateReferencePlaneInput)
        result = await adapter.create_reference_plane(
            input_data.reference,
            input_data.offset,
            input_data.angle,
            input_data.flip,
            input_data.axis,
            input_data.face_point,
        )
        require_success(result, context="Failed to create reference plane")
        data = result.data if isinstance(result.data, dict) else {}
        return {
            "status": "success",
            "message": f"Created reference plane: {data.get('name', 'Plane')}",
            "plane": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_axis(input_data: CreateAxisInput) -> dict[str, Any]:
        """Add a reference axis: along x, y or z through the origin, or through any point along a direction or to a second point.

        Use it before `pattern_circular`, which rotates features about an axis,
        or for a joint axis off the origin. `reference` alone: built where two
        default planes meet. `through_mm` with `reference`, `direction` or
        `to_mm`: built along a line in a hidden 3D sketch, and read back.
        Needs: an open part. Changes: adds an axis feature (and the hidden
        sketch). Returns: `axis` with `name` (e.g. "Axis1", for
        `create_reference_plane`'s `axis`), `reference`, and either `planes`
        or `through_mm`, `direction`, `start_mm`, `end_mm` read back.

        Args:
            input_data: The axis: `reference`, or `through_mm` with one of
                `reference`, `direction` or `to_mm`.

        Returns:
            dict[str, Any]: The new axis.
        """
        input_data = normalize_input(input_data, CreateAxisInput)
        if input_data.through_mm is None:
            result = await adapter.create_axis(input_data.reference)
        else:
            result = await adapter.create_axis(
                input_data.reference,
                input_data.through_mm,
                input_data.direction,
                input_data.to_mm,
            )
        require_success(result, context="Failed to create axis")
        data = result.data if isinstance(result.data, dict) else {}
        if data.get("through_mm") is not None:
            message = (
                f"Created {data.get('name')} through {data['through_mm']} mm "
                f"along {data.get('direction')}"
            )
        else:
            message = f"Created {data.get('reference', input_data.reference)} axis"
        return {
            "status": "success",
            "message": message,
            "axis": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_reference_point(
        input_data: CreateReferencePointInput,
    ) -> dict[str, Any]:
        """Add a reference point on an edge (at a distance or percentage along it) or at the centre of a face.

        Use it to mark a position for a later feature or measurement. Pick the edge or
        face with a point on it in mm. Needs: an open part with that edge or face.
        Changes: adds a point feature. Returns: `point` with `mode`, `at_mm`,
        `distance_mm` or `percent`, and the feature counts.

        Args:
            input_data: The point. `mode` (along_curve or face_center) and `x`,
                `y`, `z` (mm) are required; for along_curve give one of `distance`
                (mm) or `percent`.

        Returns:
            dict[str, Any]: The new point.
        """
        input_data = normalize_input(input_data, CreateReferencePointInput)
        result = await adapter.create_reference_point(
            input_data.mode,
            input_data.x,
            input_data.y,
            input_data.z,
            input_data.distance,
            input_data.percent,
        )
        require_success(result, context="Failed to create reference point")
        data = result.data if isinstance(result.data, dict) else {}
        where = (
            f"{data.get('percent')}% along a curve"
            if data.get("percent") is not None
            else (
                f"{data.get('distance_mm')} mm along a curve"
                if data.get("distance_mm") is not None
                else "a face centre"
            )
        )
        return {
            "status": "success",
            "message": f"Created a reference point at {where}",
            "point": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_bounding_box(
        input_data: AddBoundingBoxInput | None = None,
    ) -> dict[str, Any]:
        """Add a bounding box around the active part's bodies (Insert > Reference Geometry > Bounding Box).

        Use it for stock size or packaging: SOLIDWORKS fits the smallest box
        (or one square to `plane`) and keeps its length, width, thickness and
        volume as configuration properties that update with the model. A part
        holds one box; delete it with `delete_feature` to fit another. Needs:
        an open part with a solid body. Changes: adds a "Bounding Box"
        feature and four configuration properties. Returns: `data` with
        `name`, `fit`, `length_mm`, `width_mm`, `thickness_mm` and
        `volume_mm3`, read back from those properties.

        Args:
            input_data: Optional `plane`, `include_hidden_bodies`,
                `include_surfaces`; the best fit when omitted.

        Returns:
            dict[str, Any]: The box's name and size.
        """
        input_data = normalize_input(
            input_data or AddBoundingBoxInput(), AddBoundingBoxInput
        )
        require_capability(
            adapter,
            "add_bounding_box",
            "The active adapter does not support add_bounding_box.",
        )
        result = await adapter.add_bounding_box(
            input_data.plane,
            input_data.include_hidden_bodies,
            input_data.include_surfaces,
        )
        require_success(result, context="Failed to add the bounding box")
        data = result.data or {}
        fit = (
            "best fit"
            if data.get("fit") == "best_fit"
            else f"square to {data.get('fit')}"
        )
        return {
            "status": "success",
            "message": f"{data.get('name')} ({fit}): {data.get('length_mm')} x "
            f"{data.get('width_mm')} x {data.get('thickness_mm')} mm, "
            f"{data.get('volume_mm3')} mm^3",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def mirror_feature(input_data: MirrorFeatureInput) -> dict[str, Any]:
        """Mirror solid bodies or features of the active part about a plane.

        Use it for symmetric parts: model one half, then mirror. Body mirroring (the
        default) is what works for lofts and sweeps; mirror a cut as a feature
        (`mirror_bodies` off). A mirror that changes the volume neither way is an
        error and is removed again. Needs: an open part with the named bodies or
        features. Changes: adds a Mirror feature. Returns: `mirror` with `name`,
        `mirrored`, `mirror_plane`, `merge`, `mirror_bodies`, `volume_before`,
        `volume_after` and `change` (`added` or `removed`).

        Args:
            input_data: The mirror. `features` (at least one name) and
                `mirror_plane` (e.g. "Right Plane") are required; `merge` and
                `mirror_bodies` are on.

        Returns:
            dict[str, Any]: The mirror created.
        """
        input_data = normalize_input(input_data, MirrorFeatureInput)
        result = await adapter.mirror_feature(
            input_data.features,
            input_data.mirror_plane,
            input_data.merge,
            input_data.mirror_bodies,
        )
        require_success(result, context="Failed to mirror feature")
        data = result.data if isinstance(result.data, dict) else {}
        return {
            "status": "success",
            "message": f"Mirrored {', '.join(input_data.features)} "
            f"about {input_data.mirror_plane}",
            "mirror": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def pattern_circular(input_data: PatternCircularInput) -> dict[str, Any]:
        """Repeat features of the active part around an axis, e.g. a ring of holes, bosses or ribs.

        Create the axis first with `create_axis`. Works on cuts and bosses: a pattern
        that changes the volume neither way is an error and is removed again. Needs: an
        open part with the named features and axis. Changes: adds a circular pattern
        feature. Returns: `pattern` with `name`, `patterned`, `axis`, `count`, `angle`,
        `equal_spacing`, `volume_before`, `volume_after` and `change` (`added` or
        `removed`).

        Args:
            input_data: The pattern. `features` (at least one), `axis` and `count`
                (2 or more, the original included) are required; `angle` (360) and
                `equal_spacing` (on) have defaults.

        Returns:
            dict[str, Any]: The pattern created.
        """
        input_data = normalize_input(input_data, PatternCircularInput)
        result = await adapter.pattern_circular(
            input_data.features,
            input_data.axis,
            input_data.count,
            input_data.angle,
            input_data.equal_spacing,
        )
        require_success(result, context="Failed to pattern feature")
        data = result.data if isinstance(result.data, dict) else {}
        return {
            "status": "success",
            "message": f"Patterned {', '.join(input_data.features)} "
            f"around {input_data.axis} ({input_data.count} instances)",
            "pattern": data,
            "execution_time": result.execution_time,
        }

    # Counted from the registry rather than hand-maintained. The literal that
    # used to live here had drifted: it read 15 while 16 tools were actually
    # registered, so the function misreported its own work and the test
    # enshrined the wrong number.
    tool_count = len(await mcp.list_tools())
    return tool_count
