"""Base adapter interface for SolidWorks integration.

Defines the common interface that all SolidWorks adapters must implement, following the
adapter pattern from the original TypeScript implementation.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path
from typing import Any

from pydantic import BaseModel


class AdapterHealth(BaseModel):
    """Health status information for adapters.

    Attributes:
        average_response_time (float): The average response time value.
        connection_status (str): The connection status value.
        error_count (int): The error count value.
        healthy (bool): The healthy value.
        last_check (datetime): The last check value.
        metrics (dict[str, Any] | None): The metrics value.
        success_count (int): The success count value.
    """

    healthy: bool
    last_check: datetime
    error_count: int
    success_count: int
    average_response_time: float
    connection_status: str
    metrics: dict[str, Any] | None = None

    def __getitem__(self, key: str) -> Any:
        """Build internal getitem.

        Args:
            key (str): The key value.

        Returns:
            Any: The result produced by the operation.
        """
        if key == "status":
            return "healthy" if self.healthy else "unhealthy"
        if key == "connected":
            return self.connection_status == "connected"
        if key == "adapter_type":
            return (self.metrics or {}).get("adapter_type")
        if key == "version":
            return (self.metrics or {}).get("version", "mock-1.0")
        if key == "uptime":
            return (self.metrics or {}).get("uptime", 0.0)
        return self.model_dump().get(key)

    def __contains__(self, key: str) -> bool:
        """Build internal contains.

        Args:
            key (str): The key value.

        Returns:
            bool: True if contains, otherwise False.
        """
        legacy_keys = {"status", "connected", "adapter_type", "version", "uptime"}
        if key in legacy_keys:
            return True
        return key in self.model_dump()


class AdapterResultStatus(StrEnum):
    """Result status for adapter operations.

    Attributes:
        ERROR (Any): The error value.
        SUCCESS (Any): The success value.
        TIMEOUT (Any): The timeout value.
        WARNING (Any): The warning value.
    """

    SUCCESS = "success"
    ERROR = "error"
    WARNING = "warning"
    TIMEOUT = "timeout"


@dataclass
class AdapterResult[T]:
    """Result wrapper for adapter operations.

    Attributes:
        data (T | None): The data value.
        error (str | None): The error value.
        execution_time (float | None): The execution time value.
        metadata (dict[str, Any] | None): The metadata value.
        status (AdapterResultStatus): The status value.
    """

    status: AdapterResultStatus
    data: T | None = None
    error: str | None = None
    execution_time: float | None = None
    metadata: dict[str, Any] | None = None

    @property
    def is_success(self) -> bool:
        """Check if operation was successful.

        Returns:
            bool: True if success, otherwise False.
        """
        return self.status == AdapterResultStatus.SUCCESS

    @property
    def is_error(self) -> bool:
        """Check if operation had an error.

        Returns:
            bool: True if error, otherwise False.
        """
        return self.status == AdapterResultStatus.ERROR


# SolidWorks data models
class SolidWorksModel(BaseModel):
    """SolidWorks model information.

    Attributes:
        configuration (str | None): The configuration value.
        is_active (bool): The is active value.
        name (str): The name value.
        path (str): The path value.
        properties (dict[str, Any] | None): The properties value.
        type (str): The type value.
    """

    path: str
    name: str
    type: str  # "Part", "Assembly", "Drawing"
    is_active: bool
    configuration: str | None = None
    properties: dict[str, Any] | None = None

    def __getitem__(self, key: str) -> Any:
        """Build internal getitem.

        Args:
            key (str): The key value.

        Returns:
            Any: The result produced by the operation.
        """
        if key == "title":
            return self.name
        if key == "units":
            return (self.properties or {}).get("units")
        return self.model_dump().get(key)


class SolidWorksFeature(BaseModel):
    """SolidWorks feature information.

    Attributes:
        id (str | None): The id value.
        name (str): The name value.
        parameters (dict[str, Any] | None): The parameters value.
        parent (str | None): The parent value.
        properties (dict[str, Any] | None): The properties value.
        type (str): The type value.
    """

    name: str
    type: str
    id: str | None = None
    parent: str | None = None
    properties: dict[str, Any] | None = None
    parameters: dict[str, Any] | None = None

    def __getitem__(self, key: str) -> Any:
        """Build internal getitem.

        Args:
            key (str): The key value.

        Returns:
            Any: The result produced by the operation.
        """
        if self.parameters and key in self.parameters:
            return self.parameters.get(key)
        return self.model_dump().get(key)


class ExtrusionParameters(BaseModel):
    """Parameters for extrusion operations.

    Attributes:
        auto_select (bool): The auto select value.
        both_directions (bool): The both directions value.
        depth (float): The depth value.
        draft_angle (float): The draft angle value.
        end_condition (str): The end condition value.
        feature_scope (bool): The feature scope value.
        merge_result (bool): The merge result value.
        reverse_direction (bool): The reverse direction value.
        sketch_name (str | None): Explicit sketch to operate on. When set,
            callers (e.g. create_cut_extrude) must select exactly this
            sketch and fail with a clear error if it doesn't exist rather
            than silently falling back to some other sketch.
        thin_feature (bool): The thin feature value.
        thin_thickness (float | None): The thin thickness value.
        thin_side (str): Which side of the sketch a thin wall grows on:
            ``one_side``, ``other_side`` or ``mid_plane``.
        up_to_surface (str | None): The up to surface value.
    """

    depth: float
    draft_angle: float = 0.0
    reverse_direction: bool = False
    both_directions: bool = False
    thin_feature: bool = False
    thin_thickness: float | None = None
    thin_side: str = "one_side"
    auto_fillet_corners: bool = False
    fillet_corners_radius: float = 0.0
    end_condition: str = "Blind"
    up_to_surface: str | None = None
    merge_result: bool = True
    feature_scope: bool = False
    auto_select: bool = True
    sketch_name: str | None = None


class RevolveParameters(BaseModel):
    """Parameters for revolve operations.

    Attributes:
        angle (float): The angle value.
        both_directions (bool): The both directions value.
        merge_result (bool): The merge result value.
        reverse_direction (bool): The reverse direction value.
        thin_feature (bool): The thin feature value.
        thin_thickness (float | None): The thin thickness value.
    """

    angle: float
    reverse_direction: bool = False
    both_directions: bool = False
    thin_feature: bool = False
    thin_thickness: float | None = None
    merge_result: bool = True


class SweepParameters(BaseModel):
    """Parameters for sweep operations.

    Attributes:
        merge_result (bool): The merge result value.
        path (str): The path value.
        twist_along_path (bool): The twist along path value.
        twist_angle (float): The twist angle value.
        profile (str | None): The profile sketch; the last sketch drawn
            that is not the path when omitted.
        guide_curves (list[str] | None): Guide sketches or curves.
        guide_edge_points_mm (list[list[float]] | None): A point on each
            model edge used as a guide, in mm.
        orientation (str): How the profile turns (``follow_path``,
            ``keep_normal_constant``, ``follow_path_and_first_guide``,
            ``follow_first_and_second_guide``); ignored with a twist.
    """

    path: str
    twist_along_path: bool = False
    twist_angle: float = 0.0
    merge_result: bool = True
    profile: str | None = None
    guide_curves: list[str] | None = None
    guide_edge_points_mm: list[list[float]] | None = None
    orientation: str = "follow_path"


class LoftParameters(BaseModel):
    """Parameters for loft operations.

    Attributes:
        end_tangent (str | None): The end tangent value.
        guide_curves (list[str] | None): The guide curves value.
        merge_result (bool): The merge result value.
        profiles (list[str]): The profiles value.
        start_tangent (str | None): The start tangent value.
    """

    profiles: list[str]
    guide_curves: list[str] | None = None
    start_tangent: str | None = None
    end_tangent: str | None = None
    merge_result: bool = True


class MassProperties(BaseModel):
    """Mass properties information.

    Attributes:
        center_of_mass (list[float]): The center of mass value.
        mass (float): The mass value.
        moments_of_inertia (dict[str, float]): The moments of inertia value.
        principal_axes (dict[str, list[float]] | None): The principal axes value.
        surface_area (float): The surface area value.
        volume (float): The volume value.
    """

    volume: float
    surface_area: float
    mass: float
    center_of_mass: list[float]  # [x, y, z]
    moments_of_inertia: dict[str, float]
    principal_axes: dict[str, list[float]] | None = None


class SolidWorksAdapter(ABC):
    """Base adapter interface for SolidWorks integration.

    Args:
        config (object | None): Configuration values for the operation. Defaults to None.

    Attributes:
        _metrics (Any): The metrics value.
        config (Any): The config value.
        config_dict (Any): The config dict value.
    """

    def __init__(self, config: object | None = None):
        """Initialize adapter with configuration.

        Args:
            config (object | None): Configuration values for the operation. Defaults to None.
        """
        if config is None:
            normalized_config: dict[str, Any] = {}
        elif isinstance(config, Mapping):
            normalized_config = dict(config)
        elif hasattr(config, "model_dump"):
            normalized_config = dict(config.model_dump())
        else:
            normalized_config = {}

        # Preserve original config object for compatibility with tests and
        # call sites that compare object identity/equality.
        self.config = config
        # Keep a normalized mapping for adapter internals.
        self.config_dict = normalized_config
        self._metrics = {
            "operations_count": 0,
            "errors_count": 0,
            "average_response_time": 0.0,
        }
        # SolidWorks-as-Code session logging. Set soc_session_id to enable
        # automatic ToolCallRecord writes for every adapter operation.
        self.soc_session_id: str | None = None
        self.soc_db_path: Path | None = None

    # Connection Management
    @abstractmethod
    async def connect(self) -> None:
        """Connect to SolidWorks application.

        Returns:
            None: None.
        """
        pass

    @abstractmethod
    async def disconnect(self) -> None:
        """Disconnect from SolidWorks application.

        Returns:
            None: None.
        """
        pass

    @abstractmethod
    def is_connected(self) -> bool:
        """Check if connected to SolidWorks.

        Returns:
            bool: True if connected, otherwise False.
        """
        pass

    @abstractmethod
    async def health_check(self) -> AdapterHealth:
        """Get adapter health status.

        Returns:
            AdapterHealth: The result produced by the operation.
        """
        pass

    # Model Operations
    @abstractmethod
    async def open_model(self, file_path: str) -> AdapterResult[SolidWorksModel]:
        """Open a SolidWorks model (part, assembly, or drawing).

        Args:
            file_path (str): Path to the target file.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def close_model(self, save: bool = False) -> AdapterResult[None]:
        """Close the current model.

        Args:
            save (bool): The save value. Defaults to False.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        pass

    async def save_file(self, file_path: str | None = None) -> AdapterResult[Any]:
        """Save the active model to the existing path or the provided path.

        Args:
            file_path (str | None): Path to the target file. Defaults to None.

        Returns:
            AdapterResult[Any]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="save_file is not implemented by this adapter",
        )

    @abstractmethod
    async def get_model_info(self) -> AdapterResult[dict[str, Any]]:
        """Get metadata for the active model.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def list_features(
        self, include_suppressed: bool = False, max_assembly_depth: int = 2
    ) -> AdapterResult[list[dict[str, Any]]]:
        """List model features from the feature tree.

        For a Part document, returns that document's own feature list,
        unchanged from prior behavior. For an Assembly document, returns a
        single flat list containing the assembly's own top-level features
        plus every resolved component's features, recursing into
        sub-assemblies up to ``max_assembly_depth``. Every descriptor gains
        ``component``, ``component_path``, and ``component_parent`` keys:
        ``None`` for a document's own features (Part features, or an Assembly's
        top-level features), or the owning component's name/path for a
        component-derived feature. ``component_parent`` is the immediate parent
        component name when the component is nested inside a sub-assembly,
        otherwise ``None``. A component that cannot be resolved (suppressed,
        lightweight-and-unloaded, missing file) is represented by one descriptor
        with ``type: "UnresolvedComponent"`` instead of being silently dropped.

        Args:
            include_suppressed (bool): The include suppressed value. Defaults to False.
                Applied independently to the assembly's own features and to
                each component's features.
            max_assembly_depth (int): How many levels of sub-assembly to
                recurse into. Defaults to 2. Ignored for Part documents. A
                component beyond the configured depth still appears in the
                result as a single descriptor (name + path), not expanded.

        Returns:
            AdapterResult[list[dict[str, Any]]]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def list_configurations(self) -> AdapterResult[list[str]]:
        """List configuration names for the active model.

        Returns:
            AdapterResult[list[str]]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def create_part(
        self,
        name: str | None = None,
        units: str | None = None,
        template: str | None = None,
    ) -> AdapterResult[SolidWorksModel]:
        """Create a new part document.

        Args:
            name (str | None): The name value. Defaults to None.
            units (str | None): The units value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def create_assembly(
        self, name: str | None = None, template: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Create a new assembly document.

        Args:
            name (str | None): The name value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def create_drawing(
        self, name: str | None = None, template: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Create a new drawing document.

        Args:
            name (str | None): The name value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        pass

    # Feature Operations
    @abstractmethod
    async def create_extrusion(
        self, params: ExtrusionParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create an extrusion feature.

        Args:
            params (ExtrusionParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def create_revolve(
        self, params: RevolveParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create a revolve feature.

        Args:
            params (RevolveParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def create_sweep(
        self, params: SweepParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create a sweep feature.

        Args:
            params (SweepParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def create_loft(
        self, params: LoftParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Create a loft feature.

        Args:
            params (LoftParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        pass

    # Sketch Operations
    @abstractmethod
    async def create_sketch(self, plane: str) -> AdapterResult[str]:
        """Create a new sketch on the specified plane.

        Args:
            plane (str): The plane value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def add_line(
        self, x1: float, y1: float, x2: float, y2: float, construction: bool = False
    ) -> AdapterResult[str]:
        """Add a line to the current sketch.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def add_circle(
        self,
        center_x: float,
        center_y: float,
        radius: float,
        construction: bool = False,
    ) -> AdapterResult[str]:
        """Add a circle to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            radius (float): The radius value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        pass

    @abstractmethod
    async def add_rectangle(
        self, x1: float, y1: float, x2: float, y2: float, construction: bool = False
    ) -> AdapterResult[str]:
        """Add a rectangle to the current sketch.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        pass

    async def add_arc(
        self,
        center_x: float,
        center_y: float,
        start_x: float,
        start_y: float,
        end_x: float,
        end_y: float,
        direction: str = "counterclockwise",
    ) -> AdapterResult[str]:
        """Add an arc to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            start_x (float): The start x value.
            start_y (float): The start y value.
            end_x (float): The end x value.
            end_y (float): The end y value.
            direction (str): ``counterclockwise`` (default) or ``clockwise``,
                the way the arc runs from start to end around its centre.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_arc is not implemented by this adapter",
        )

    async def add_spline(
        self, points: list[dict[str, float]], closed: bool = False
    ) -> AdapterResult[str]:
        """Add a spline through the provided points.

        Args:
            points (list[dict[str, float]]): ``x``, ``y`` and, in a 3D sketch,
                ``z`` (mm).
            closed (bool): Close the spline back to its first point.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_spline is not implemented by this adapter",
        )

    async def add_centerline(
        self, x1: float, y1: float, x2: float, y2: float
    ) -> AdapterResult[str]:
        """Add a centerline to the current sketch.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_centerline is not implemented by this adapter",
        )

    async def add_polygon(
        self, center_x: float, center_y: float, radius: float, sides: int
    ) -> AdapterResult[str]:
        """Add a regular polygon to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            radius (float): The radius value.
            sides (int): The sides value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_polygon is not implemented by this adapter",
        )

    async def add_parabola(
        self,
        focus_x: float,
        focus_y: float,
        apex_x: float,
        apex_y: float,
        start_x: float,
        start_y: float,
        end_x: float,
        end_y: float,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a parabolic arc in sketch mm and return its ID and length in mm."""
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_parabola is not implemented by this adapter",
        )

    async def add_ellipse(
        self,
        center_x: float,
        center_y: float,
        major_axis: float,
        minor_axis: float,
        angle_deg: float = 0.0,
    ) -> AdapterResult[str]:
        """Add an ellipse to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            major_axis (float): The major axis value.
            minor_axis (float): The minor axis value.
            angle_deg (float): The major axis's angle from the sketch x axis.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_ellipse is not implemented by this adapter",
        )

    async def add_sketch_constraint(
        self,
        entity1: str,
        entity2: str | None,
        relation_type: str,
        entity3: str | None = None,
    ) -> AdapterResult[str]:
        """Apply a geometric constraint between sketch entities.

        Args:
            entity1 (str): The entity1 value.
            entity2 (str | None): The entity2 value.
            relation_type (str): The relation type value.
            entity3 (str | None): Third entity ID — only used by the
                ``symmetric`` relation (the centerline of symmetry). All
                other relation types reject a non-null ``entity3``.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_sketch_constraint is not implemented by this adapter",
        )

    async def add_sketch_dimension(
        self,
        entity1: str,
        entity2: str | None,
        dimension_type: str,
        value: float,
    ) -> AdapterResult[str]:
        """Add a sketch dimension.

        Args:
            entity1 (str): The entity1 value.
            entity2 (str | None): The entity2 value.
            dimension_type (str): The dimension type value.
            value (float): The value value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_sketch_dimension is not implemented by this adapter",
        )

    async def fully_define_sketch(
        self,
        sketch_name: str | None = None,
        relations: bool = True,
        dimensions: bool = True,
        datum: str = "origin",
    ) -> AdapterResult[dict[str, Any]]:
        """Add constraints and report the change in sketch definition."""
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="fully_define_sketch is not implemented by this adapter",
        )

    async def check_sketch_fully_defined(
        self, sketch_name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Check whether a sketch is fully defined.

        Args:
            sketch_name (str | None): Optional sketch name to inspect. Defaults to None.

        Returns:
            AdapterResult[dict[str, Any]]: Definition status payload.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="check_sketch_fully_defined is not implemented by this adapter",
        )

    async def sketch_linear_pattern(
        self,
        entities: list[str],
        direction_x: float,
        direction_y: float,
        spacing: float,
        count: int,
    ) -> AdapterResult[str]:
        """Create a linear pattern of sketch entities.

        Args:
            entities (list[str]): The entities value.
            direction_x (float): The direction x value.
            direction_y (float): The direction y value.
            spacing (float): The spacing value.
            count (int): The count value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="sketch_linear_pattern is not implemented by this adapter",
        )

    async def sketch_circular_pattern(
        self,
        entities: list[str],
        angle: float,
        count: int,
    ) -> AdapterResult[str]:
        """Create a circular pattern of sketch entities around the sketch origin.

        The rotation axis is always the sketch origin — SW's
        ``CreateCircularSketchStepAndRepeat`` has no pattern-centre
        parameter and derives the axis from the seed's geometry. Place
        the seed entity at the desired radius from the origin.

        Args:
            entities (list[str]): The entities value.
            angle (float): The angle value.
            count (int): The count value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="sketch_circular_pattern is not implemented by this adapter",
        )

    async def sketch_mirror(
        self, entities: list[str], mirror_line: str
    ) -> AdapterResult[str]:
        """Mirror sketch entities about a mirror line.

        Args:
            entities (list[str]): The entities value.
            mirror_line (str): The mirror line value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="sketch_mirror is not implemented by this adapter",
        )

    async def sketch_offset(
        self,
        entities: list[str],
        offset_distance: float,
        reverse_direction: bool,
    ) -> AdapterResult[str]:
        """Offset sketch entities.

        Args:
            entities (list[str]): The entities value.
            offset_distance (float): The offset distance value.
            reverse_direction (bool): The reverse direction value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="sketch_offset is not implemented by this adapter",
        )

    async def add_sketch_circle(
        self,
        center_x: float,
        center_y: float,
        radius: float,
        construction: bool = False,
    ) -> AdapterResult[str]:
        """Alias for add_circle used by some tool flows.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            radius (float): The radius value.
            construction (bool): The construction value. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self.add_circle(center_x, center_y, radius, construction)

    async def create_cut(self, sketch_name: str, depth: float) -> AdapterResult[str]:
        """Create a cut feature from an existing sketch.

        Args:
            sketch_name (str): The sketch name value.
            depth (float): The depth value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_cut is not implemented by this adapter",
        )

    async def create_cut_extrude(
        self, params: ExtrusionParameters
    ) -> AdapterResult[Any]:
        """Create a cut-extrude feature from the active sketch.

        Cuts material from the current solid body using the active sketch profile.
        Equivalent to SolidWorks Insert > Cut > Extrude.

        Args:
            params (ExtrusionParameters): Depth and direction parameters.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_cut_extrude is not implemented by this adapter",
        )

    async def add_fillet(
        self, radius: float, edge_names: list[str]
    ) -> AdapterResult[Any]:
        """Add a fillet feature to selected edges.

        Rounds the selected edges of the current solid body with the given radius.

        Args:
            radius (float): Fillet radius in millimeters.
            edge_names (list[str]): List of edge names to fillet.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_fillet is not implemented by this adapter",
        )

    async def add_chamfer(
        self,
        distance: float,
        edge_names: list[str],
        angle: float = 45.0,
        flip: bool = False,
    ) -> AdapterResult[Any]:
        """Add an angle-distance chamfer to the named or selected edges.

        At the default 45 degrees both legs equal ``distance``.

        Args:
            distance (float): Chamfer distance in millimeters, along one face.
            edge_names (list[str]): List of edge names to chamfer.
            angle (float): Chamfer angle in degrees. Defaults to 45.
            flip (bool): Measure ``distance`` along the other face.

        Returns:
            AdapterResult: Feature result or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_chamfer is not implemented by this adapter",
        )

    async def get_selected_entities(self) -> AdapterResult[list[dict[str, Any]]]:
        """Report the faces/edges/vertices currently selected in the live UI.

        Lets an agent see exactly what the user has clicked on in SolidWorks
        (e.g. "chamfer THIS face") instead of inferring it from a screenshot.

        Returns:
            AdapterResult[list[dict[str, Any]]]: One descriptor per selected
            entity. See the PyWin32 adapter's implementation for the field
            set (varies by entity type).
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_selected_entities is not implemented by this adapter",
        )

    async def select_feature(
        self, feature_name: str, append: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Select a named feature, sketch, plane or component.

        Args:
            feature_name (str): The feature name, optionally ``@document``
                qualified.
            append (bool): Add to the current selection instead of replacing
                it. Defaults to False.

        Returns:
            AdapterResult[dict[str, Any]]: On success ``selected`` (True),
            ``feature_name``, ``selected_name``, ``entity_type`` and
            ``selection_count``. ERROR when nothing could be selected - never
            SUCCESS with ``selected: False``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="select_feature is not implemented by this adapter",
        )

    async def select_face_edges(
        self,
        point: list[float] | None = None,
        side: str | None = None,
        plane: str | None = None,
        edge_type: str = "all",
        append: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Multi-select every edge bounding one face of the active part.

        Exactly one of ``point``/``side``/``plane`` identifies the face.

        Args:
            point (list[float] | None): ``[x, y, z]`` in mm on the face.
            side (str | None): ``+X``..``-Z`` or ``top/bottom/front/back/
                right/left``; the furthest planar face facing that way.
            plane (str | None): Reference plane name; the body face(s) lying
                on it.
            edge_type (str): ``all``, ``linear`` or ``circular``.
            append (bool): Add to the current selection. Defaults to False.

        Returns:
            AdapterResult[dict[str, Any]]: ``face`` (or ``faces``), ``edges``
            (one descriptor per selected edge) and ``selection_count``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="select_face_edges is not implemented by this adapter",
        )

    async def list_faces(
        self,
        surface_type: list[str] | None = None,
        min_area_mm2: float | None = None,
        limit: int = 200,
        component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Describe the faces of the active part's solid bodies (read-only).

        Changes neither the model nor the selection.

        Args:
            surface_type (list[str] | None): Keep only these surface types
                (``plane``, ``cylinder``, ``cone``, ``sphere``, ``torus``,
                ``other``). Defaults to all.
            min_area_mm2 (float | None): Keep only faces at least this large.
            limit (int): Return at most this many faces (filters apply
                first). Defaults to 200.
            component (str | None): On an assembly, the component whose
                faces to describe (required there); positions are in its own
                part coordinates, each entry carries ``component`` and
                ``face_id`` is None. Refused on a part.

        Returns:
            AdapterResult[dict[str, Any]]: ``faces`` (one dict per face:
            ``index``, ``face_id``, ``body_index``, ``body`` (name),
            ``body_kind`` (``solid`` or ``surface``), ``surface``, ``area_mm2``,
            ``box_mm`` (``min``/``max``), ``point_on_face_mm`` and
            ``point_source`` (``tessellation`` or ``box_center``),
            ``loop_count``, ``edge_count``, ``adjacent_faces``, plus the
            surface's own parameters: ``normal`` for a plane;
            ``axis_point_mm``/``axis``/``radius_mm``/``convexity`` for a
            cylinder; ``axis_point_mm``/``axis``/``radius_mm``/
            ``half_angle_deg`` for a cone; ``center_mm``/``radius_mm`` for a
            sphere; ``center_mm``/``axis``/``major_radius_mm``/
            ``minor_radius_mm`` for a torus - ``None`` when unreadable),
            ``groups`` (``surface``, ``count``, ``faces``, ``description``),
            ``face_count`` (matches before ``limit``), ``returned`` and
            ``truncated``. Solid bodies come first, then surface bodies.
            ERROR when no part is active, it has no solid or surface body,
            or an input is invalid.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_faces is not implemented by this adapter",
        )

    async def resolve_face_id(self, face_id: str) -> AdapterResult[dict[str, Any]]:
        """Resolve a ``face_id`` from ``list_faces`` back to its face.

        For tools that act on faces. The same face is found across calls and
        rebuilds; a face that no longer exists, or an id from another part,
        is an ERROR - never a different face.

        Args:
            face_id (str): An id from ``list_faces``.

        Returns:
            AdapterResult[dict[str, Any]]: That face, described as one
            ``list_faces`` entry (without ``index``, ``body_index`` and
            ``adjacent_faces``).
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="resolve_face_id is not implemented by this adapter",
        )

    # ---- SOLIDWORKS Simulation (linear static studies on the active part) ----
    #
    # Units throughout: N, MPa (N/mm2), mm. ``faces`` items are ``face_id``s
    # from ``list_faces`` or ``[x, y, z]`` points (mm) on the face. ``study``
    # omitted means the active study. Each method is ERROR when no part is
    # active, the study does not exist, or (``error`` starting "SOLIDWORKS
    # Simulation is not available") the Simulation add-in cannot be used.

    def _not_implemented(self, name: str) -> AdapterResult[dict[str, Any]]:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error=f"{name} is not implemented by this adapter",
        )

    async def create_study(
        self,
        name: str,
        study_type: str = "static",
        adaptive: str = "none",
        modes: int | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create a study on the active part and make it the active study.

        Loads the Simulation add-in when it is not loaded. ``study_type`` is
        ``static``, ``frequency`` or ``buckling``. ``adaptive`` is ``none`` or
        ``h`` (H-adaptive with SOLIDWORKS' default settings; static only).
        ``modes`` is the number of modes a frequency or buckling study finds
        (1-50; default 5 and 1); it is refused on a static study.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``study_type``,
            ``material`` (the part's material, or None), ``adaptive``
            (``method`` and, for ``h``, ``target_accuracy``,
            ``accuracy_bias``, ``max_loops``), ``body_treatment`` (``solid``
            or ``shell``) and ``shell_count``, plus ``modes`` (read back) on a
            frequency or buckling study.
        """
        return self._not_implemented("create_study")

    async def set_study_material(
        self,
        material_name: str,
        database: str | None = None,
        study: str | None = None,
        component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Apply a library material to the study's bodies and to the part.

        On an assembly, to ``component``'s bodies in the study, or to every
        component when it is None (the part files are not changed);
        ``component`` is refused on a part.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``material``,
            ``database``, ``elastic_modulus_mpa``, ``poisson_ratio`` and
            ``yield_strength_mpa`` (None when the library has no value),
            plus ``components`` (the components changed) on an assembly and
            ``study_recreated`` on a part: a study without fixtures or loads
            is made again to take the material. ERROR, with nothing changed,
            when that would remove its mesh controls, beam settings or
            fatigue events.
        """
        return self._not_implemented("set_study_material")

    async def add_fixture(
        self,
        faces: list[Any],
        fixture_type: str = "fixed",
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a fixture on the faces (all resolved before anything is added).

        ``fixture_type`` is ``fixed`` (all degrees of freedom), ``immovable``
        (translations only; differs from ``fixed`` on shells), ``roller``
        (planar faces slide in their plane), ``hinge`` (cylindrical faces
        turn about their axis) or ``symmetry`` (a half or quarter model's
        planar cut faces).

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``name``,
            ``fixture_type`` and ``faces`` (``face_id``, ``surface``,
            ``area_mm2`` each).
        """
        return self._not_implemented("add_fixture")

    async def add_contact_set(
        self,
        faces_a: list[Any],
        faces_b: list[Any],
        contact_type: str = "no_penetration",
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a contact set between two components of an assembly study.

        ``faces_a`` and ``faces_b`` are ``{"component", "point_mm"}`` items on
        different components. ``contact_type`` is ``no_penetration``,
        ``bonded`` or ``free``. Touching components are bonded unless a
        contact set says otherwise; frequency and buckling studies take
        bonded sets only.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``name``,
            ``contact_type`` (as SOLIDWORKS reads it back), ``faces_a``,
            ``faces_b`` (``component``, ``surface``, ``area_mm2`` each) and
            ``contact_set_count``.
        """
        return self._not_implemented("add_contact_set")

    async def add_bolt_connector(
        self,
        head_edge: Any,
        nut_edge: Any,
        shank_diameter_mm: float,
        head_diameter_mm: float | None = None,
        preload_n: float = 1.0,
        material: str = "Alloy Steel",
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Join two components of an assembly study with a bolt and nut.

        ``head_edge`` and ``nut_edge`` are ``{"component", "point_mm"}``
        points on the rims of the holes where the head and the nut sit, on
        different components. ``preload_n`` must be positive (a zero preload
        stops the solve in a SOLIDWORKS dialog), and the study needs a
        contact set between the two components (else another dialog).

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``name``, the read-back
            ``shank_diameter_mm``, ``head_diameter_mm`` and ``preload_n``,
            ``material``, ``head_edge`` and ``nut_edge`` (``component``,
            ``radius_mm``) and ``connector_count``.
        """
        return self._not_implemented("add_bolt_connector")

    async def add_pin_connector(
        self,
        faces_a: list[Any],
        faces_b: list[Any],
        keyed: bool = False,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Join two components of an assembly study with a pin.

        ``faces_a`` and ``faces_b`` are the coaxial hole cylinders, as
        ``{"component", "point_mm"}`` items on two components. ``keyed``
        stops rotation about the pin.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``name``, ``keyed``,
            ``faces_a``, ``faces_b`` and ``connector_count``.
        """
        return self._not_implemented("add_pin_connector")

    async def add_load(
        self,
        faces: list[Any] | None,
        load_type: str,
        value: float,
        direction: str = "normal",
        reverse: bool = False,
        study: str | None = None,
        beams: Any = None,
        per_length: bool = False,
        axis: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a force (N, total), a pressure (MPa) or a torque (N·m) on faces, or a force on beams.

        ``direction`` is ``normal`` (into each face) or, for a force, a
        reference plane's name (along its normal); ``reverse`` flips it.
        A torque turns about ``axis`` (a reference axis's name) or, without
        it, about the common axis of the faces' cylinders (a reference axis
        is created there); positive is right-handed about the reported
        ``axis_direction``.
        ``beams`` (``"all"``, beam names or mm points on them) replaces
        ``faces`` for a force along a plane's normal: ``value`` is N on each
        beam, or N/m with ``per_length``, applied as N/m times each beam's
        length. Faces on a body the study treats as a beam are refused.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``name``,
            ``load_type``, ``value``, ``units``, ``direction``, ``reverse``
            and ``faces``; a torque adds ``axis`` (``name``, ``created``,
            ``axis_point_mm``, ``axis_direction``, ``sense``); on beams,
            ``beams`` (``name``, ``length_mm``, ``applied_total_n``,
            ``load``), ``per_length`` and ``applied_total_n`` instead of
            ``faces``.
        """
        return self._not_implemented("add_load")

    async def add_thermal_load(
        self,
        faces: list[Any],
        load_type: str,
        value: float,
        ambient_c: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a temperature, heat power, heat flux or convection to a thermal study.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``load_type``, ``value``
            and ``unit`` read back (``ambient_c`` for convection), ``faces``
            and the study's ``thermal_loads``.
        """
        return self._not_implemented("add_thermal_load")

    async def set_thermal_transient(
        self,
        total_time_s: float,
        time_step_s: float,
        initial_temperature_c: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Make a thermal study transient, with a starting temperature on the part.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``solution``,
            ``total_time_s``, ``time_step_s``, ``steps`` and
            ``initial_temperature_c`` read back.
        """
        return self._not_implemented("set_thermal_transient")

    async def add_fatigue_event(
        self,
        static_study: str,
        cycles: int,
        loading: str = "fully_reversed",
        loading_ratio: float | None = None,
        scale: float = 1.0,
        strength_reduction_factor: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a constant-amplitude event, cycling a static study, to a fatigue study.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``event``,
            ``static_study``, ``cycles``, ``loading`` (``loading_ratio``),
            ``scale``, ``strength_reduction_factor`` and ``events``.
        """
        return self._not_implemented("add_fatigue_event")

    async def create_route(
        self,
        connector_path: str,
        points_mm: list[list[float]],
        configuration: str = "",
        relative_to_stub: bool = True,
        end_component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create a harness in a saved assembly and return its measured length in mm."""
        return self._not_implemented("create_route")

    async def list_routes(self) -> AdapterResult[dict[str, Any]]:
        """Read top-level electrical routes, their segments and wires."""
        return self._not_implemented("list_routes")

    async def create_motion_study(
        self, name: str, duration_s: float, gravity: str | None = "-y"
    ) -> AdapterResult[dict[str, Any]]:
        """Make (or reuse) a Motion Analysis study on the assembly, with gravity.

        A reused study keeps its motors, springs and gravity. ERROR when it
        has another gravity than ``gravity`` asks for.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``study_type``,
            ``duration_s`` and ``gravity`` (``direction``, ``strength_m_s2``,
            ``feature``) or None.
        """
        return self._not_implemented("create_motion_study")

    async def add_motion_motor(
        self,
        component_name: str,
        face_point_mm: list[float],
        speed_rpm: float | None = None,
        study: str | None = None,
        profile: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a motor: rotary on a cylindrical face, or linear on a flat one.

        ``speed_rpm`` alone makes a constant-speed rotary motor; ``profile``
        (see ``motion_study.motor_request``) picks the kind (``motor_type``),
        the ``motion`` (constant, distance, oscillating), its values and
        ``relative_to``.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``motor``,
            ``component``, ``motor_type``, ``motion``, ``relative_to`` and
            the motion's values (``speed_rpm`` and ``speed_rad_s`` for a
            constant rotary motor).
        """
        return self._not_implemented("add_motion_motor")

    async def add_motion_spring(
        self,
        component_a: str,
        face_point_a_mm: list[float],
        component_b: str,
        face_point_b_mm: list[float],
        stiffness_n_mm: float,
        free_length_mm: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a linear spring between faces of two components in a motion study.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``spring``,
            ``components``, ``stiffness_n_mm`` and ``free_length_mm``.
        """
        return self._not_implemented("add_motion_spring")

    async def add_motion_force(
        self,
        component_name: str,
        face_point_mm: list[float],
        force_n: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a constant force on a component's flat face in a motion study.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``force``,
            ``component``, ``force_n`` and ``direction``.
        """
        return self._not_implemented("add_motion_force")

    async def add_motion_torque(
        self,
        component_name: str,
        face_point_mm: list[float],
        torque_n_m: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a constant torque about a component's cylindrical face's axis.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``torque``,
            ``component`` and ``torque_n_m``.
        """
        return self._not_implemented("add_motion_torque")

    async def add_motion_damper(
        self,
        component_a: str,
        face_point_a_mm: list[float],
        component_b: str,
        face_point_b_mm: list[float],
        damping_n_s_mm: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a linear damper between faces of two components.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``damper``,
            ``components`` and ``damping_n_s_mm``.
        """
        return self._not_implemented("add_motion_damper")

    async def run_motion_study(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Calculate a Motion Analysis study.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``duration_s``,
            ``frames``, ``features`` and ``solve_seconds``.
        """
        return self._not_implemented("run_motion_study")

    async def get_motion_results(
        self,
        components: list[str],
        study: str | None = None,
        max_samples: int = 50,
    ) -> AdapterResult[dict[str, Any]]:
        """Read components' positions and rotations over a calculated motion study.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``duration_s`` and
            ``components``: per name ``displacement_mm``, ``rotation_deg``,
            the averages and ``frames`` (``time_s``, ``origin_mm``,
            ``rotation_deg``).
        """
        return self._not_implemented("get_motion_results")

    async def trace_motion_point(
        self,
        component_name: str,
        point_mm: list[float] | None = None,
        study: str | None = None,
        samples: int | None = None,
        reference_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Trace a component-local point in assembly mm over a solved study.

        Returns:
            AdapterResult[dict[str, Any]]: Path rows, length, bounds and
            maximum distance if an assembly reference was supplied.
        """
        return self._not_implemented("trace_motion_point")

    async def create_flow_project(
        self,
        name: str,
        template: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create an internal-flow project (Flow Simulation) on the open, saved part.

        Returns:
            AdapterResult[dict[str, Any]]: ``project``, ``template`` (the
            ``.fwp`` used) and the part's ``projects``.
        """
        return self._not_implemented("create_flow_project")

    async def add_flow_boundary(
        self,
        faces: list[Any],
        condition: str,
        value: float,
        project: str | None = None,
        temperature_k: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add an inlet, outlet or pressure opening (SI value) to faces of a flow project.

        Returns:
            AdapterResult[dict[str, Any]]: ``project``, ``name``,
            ``condition``, ``value`` and ``unit`` read back, and ``faces``
            (the references Flow Simulation took).
        """
        return self._not_implemented("add_flow_boundary")

    async def add_flow_goal(
        self,
        faces: list[Any],
        parameter: str,
        calculate: str | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a surface goal (pressure, velocity, flow or temperature) on faces of a flow project.

        Returns:
            AdapterResult[dict[str, Any]]: ``project``, ``name``,
            ``parameter``, ``calculate``, ``unit`` and ``faces``.
        """
        return self._not_implemented("add_flow_goal")

    async def run_flow_project(
        self,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Rebuild (domain and mesh reset) and solve a flow project.

        Returns:
            AdapterResult[dict[str, Any]]: ``project``, its ``conditions``
            and the ``goals`` (``name``, ``value``, ``unit``, SI).
        """
        return self._not_implemented("run_flow_project")

    async def get_flow_results(
        self,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """The goals of a flow project's last solve.

        Returns:
            AdapterResult[dict[str, Any]]: ``project`` and ``goals``
            (``name``, ``value``, ``unit``, SI).
        """
        return self._not_implemented("get_flow_results")

    async def get_flow_field(
        self,
        quantities: list[str] | None = None,
        points_mm: list[list[float]] | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Min, max and point values of flow quantities from a solved project.

        Returns:
            AdapterResult[dict[str, Any]]: ``project``, ``result_file``,
            ``quantities`` (each ``unit``, ``min``, ``max``, ``min_at_mm``,
            ``max_at_mm``) and ``points`` (``point_mm``, ``in_fluid`` and a
            value per quantity, SI).
        """
        return self._not_implemented("get_flow_field")

    async def set_flow_heat_transfer(
        self,
        conduction: bool,
        solid_material: str | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Turn heat conduction in solids on or off and set the solid material.

        Returns:
            AdapterResult[dict[str, Any]]: ``project``, ``conduction`` and
            ``solid_material`` read back.
        """
        return self._not_implemented("set_flow_heat_transfer")

    async def add_flow_heat_source(
        self,
        faces: list[Any],
        kind: str,
        value: float,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a surface heat source (W or W/m^2) on faces of a flow project.

        Returns:
            AdapterResult[dict[str, Any]]: ``project``, ``name``, ``kind``,
            ``value`` and ``unit`` read back, and ``faces``.
        """
        return self._not_implemented("add_flow_heat_source")

    async def set_flow_ambient(
        self,
        velocity_mps: list[float] | None = None,
        pressure_pa: float | None = None,
        temperature_k: float | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Set a flow project's ambient (free stream) or initial conditions.

        Returns:
            AdapterResult[dict[str, Any]]: ``project``, ``velocity_mps``,
            ``pressure_pa`` and ``temperature_k`` read back.
        """
        return self._not_implemented("set_flow_ambient")

    async def set_flow_mesh(
        self, level: int, project: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Set a flow project's global mesh level (1-7).

        Returns:
            AdapterResult[dict[str, Any]]: ``project`` and ``level`` read back.
        """
        return self._not_implemented("set_flow_mesh")

    async def export_flow_plot(
        self,
        quantity: str,
        plane: str,
        offset_mm: float,
        bounds_mm: list[float],
        output_path: str,
        pixels: int | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Write a colour map of a solved flow quantity on a plane as a PNG.

        Returns:
            AdapterResult[dict[str, Any]]: ``path``, ``quantity``, ``unit``,
            ``min``, ``max``, ``in_fluid_fraction``, the plane and the size.
        """
        return self._not_implemented("export_flow_plot")

    async def add_flow_lids(
        self, face_points_mm: list[list[float]], thickness_mm: float = 3.0
    ) -> AdapterResult[dict[str, Any]]:
        """Close openings with lids (solid caps) for internal flow.

        Returns:
            AdapterResult[dict[str, Any]]: ``thickness_mm`` and ``lids``
            (``face_point_mm``, ``feature``, ``volume_added_mm3``).
        """
        return self._not_implemented("add_flow_lids")

    async def add_remote_load(
        self,
        faces: list[Any],
        force_n: list[float],
        location_mm: list[float],
        connection: str,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a remote force ``force_n`` (N, global X/Y/Z) acting at a point.

        ``location_mm`` is the point in the global coordinate system;
        ``connection`` is ``rigid`` or ``distributed``.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``name``, ``force_n``,
            ``location_mm``, ``connection``, ``coordinate_system`` and
            ``faces``.
        """
        return self._not_implemented("add_remote_load")

    async def mesh_study(
        self,
        quality: str = "high",
        element_size_mm: float | None = None,
        study: str | None = None,
        mesher: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mesh the study (default element size when none is given).

        ``mesher`` (``standard``, ``curvature``, ``blended_curvature``) None
        keeps the study's, except that an H-adaptive study gets ``standard``.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``quality``,
            ``mesher``, ``element_size_mm``, ``node_count`` and
            ``element_count``.
        """
        return self._not_implemented("mesh_study")

    async def run_study(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Solve the study, meshing it first with the defaults if needed.

        ERROR (naming what is missing) without a material, a fixture or a
        load.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``solve_seconds``,
            ``meshed_with_defaults``, ``adaptive`` and, from SolidWorks,
            ``remeshed_for_new_geometry``, ``mesh_compared`` (False when the
            mesh was not made in this session, so a change before it cannot be
            seen; None on a fatigue study), ``mesh_settings_kept`` and
            ``solver_restarted`` (it got stuck and was started once more).
        """
        return self._not_implemented("run_study")

    async def get_study_results(
        self, study: str | None = None, reactions: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Key results of a solved study.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``displacement_mm``
            (``max_resultant``, and min/max of ``ux``, ``uy``, ``uz``, each
            ``{value, node}``), ``von_mises_mpa`` (min/max) and
            ``factor_of_safety`` (``min``, ``criterion``), on an assembly
            ``component_stress`` (``component``, ``von_mises_max_mpa`` with
            its ``node``, ``displacement_max_mm``),
            ``reaction_force_n`` (summed ``{x, y, z}``, or None; None too
            when ``reactions`` is False, which skips a read of every node that
            SolidWorks makes slow on a fine mesh) and ``mesh``
            (``adaptive``, ``node_count``, ``element_count`` of the solved,
            final mesh). Also ``geometry_since_solve``: ``unchanged``, or
            ``unknown`` with a ``freshness_note``. ERROR when the study has no
            results, or results of an older geometry.
        """
        return self._not_implemented("get_study_results")

    async def set_study_beams(
        self,
        bodies: Any = "all",
        element: str = "beam",
        torsional_constant_mm4: float | None = None,
        shear_factor_y: float | None = None,
        shear_factor_z: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Treat bodies of a static study as beams, trusses or solids.

        ``bodies`` is ``"all"`` (the structural members and any body already a
        beam) or a list of body names (part or study names) and [x, y, z] mm
        points on bodies. ``element`` is ``beam``, ``truss`` or ``solid``;
        the section values (mm4 and factors) apply to beams and trusses. The
        study's joints are recalculated afterwards, which connects beam ends
        to solid bodies they touch.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``bodies`` (``name``,
            ``study_body``, ``element`` and, for beams and trusses,
            ``torsional_constant_mm4``, ``shear_factor_y``,
            ``shear_factor_z``), ``changed``, ``beam_count``,
            ``body_treatment`` and ``joints_recalculated``.
        """
        return self._not_implemented("set_study_beams")

    async def add_gravity(
        self,
        direction: str = "Top Plane",
        reverse: bool = False,
        acceleration_m_s2: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add gravity to a study, or edit the one it has.

        Gravity pulls against ``direction``'s normal (a reference plane; down
        for Top Plane), along it with ``reverse``; ``acceleration_m_s2``
        defaults to 9.81.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``name``, ``direction``,
            ``reverse``, ``acceleration_m_s2``, ``vector_m_s2`` (read back,
            in the plane's axes), ``vector_axes`` and ``replaced``.
        """
        return self._not_implemented("add_gravity")

    async def list_studies(self) -> AdapterResult[dict[str, Any]]:
        """Every study of the active part (never loads the add-in).

        Returns:
            AdapterResult[dict[str, Any]]: ``studies`` (``name``,
            ``study_type``, ``active``, ``material``, ``fixture_count``,
            ``load_count``, ``meshed``, ``node_count``, ``element_count``,
            ``has_results``, ``geometry_since_solve`` (None without results),
            ``adaptive``, ``body_treatment``), ``active_study`` and ``simulation_loaded``.
        """
        return self._not_implemented("list_studies")

    async def list_study_setup(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Every fixture, load, contact set, connector and mesh control of a study.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``items`` (``name`` as
            SOLIDWORKS holds it, ``kind`` - ``fixture``, ``load``,
            ``contact_set``, ``connector`` or ``mesh_control`` - ``type``,
            ``entity_count`` and ``suppressed``) and ``counts`` per kind.
        """
        return self._not_implemented("list_study_setup")

    async def remove_study_item(
        self, name: str, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Delete one study item by its name (exact, else ignoring case).

        The study's results, if any, are left in place but are stale until
        the next solve. An unknown name is an ERROR listing the items, and
        nothing is removed.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``removed`` (``name``,
            ``kind``, ``type``), ``counts`` per kind left and
            ``results_stale``.
        """
        return self._not_implemented("remove_study_item")

    async def add_mesh_control(
        self,
        faces: list[Any] | None = None,
        edges: list[Any] | None = None,
        element_size_mm: float = 0.0,
        ratio: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Refine the mesh locally on faces or edges (one of them).

        ``element_size_mm`` must be below the study's global element size;
        ``ratio`` (1.1 to 3, default 1.5) is the growth from the control
        outwards. The next ``mesh_study`` (or ``run_study`` on a study with no
        current mesh) applies it.

        Returns:
            AdapterResult[dict[str, Any]]: ``study``, ``name``,
            ``element_size_mm`` and ``ratio`` as read back, ``entity_count``,
            ``faces`` or ``edges``, ``global_element_size_mm`` and ``note``.
        """
        return self._not_implemented("add_mesh_control")

    async def probe_study_results(
        self, points: list[Any], study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Displacement and von Mises stress at points of a solved static study.

        ``points`` (1 to 50) are ``[x, y, z]`` mm on a part or
        ``{component, point_mm}`` on an assembly (the point in that part's
        coordinates), each within the larger of 1 mm and the study's global
        element size of a mesh node. Values are read at each point's
        nearest mesh node.

        Returns:
            AdapterResult[dict[str, Any]]: ``study`` and ``points``, each with
            ``point``, ``node``, ``node_mm``, ``distance_mm``,
            ``displacement_mm`` (``ux``, ``uy``, ``uz``, ``resultant``) and
            ``von_mises_mpa``.
        """
        return self._not_implemented("probe_study_results")

    async def add_shell(
        self,
        faces_to_remove: list[Any] | None,
        thickness_mm: float,
        outward: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Hollow the active part to a wall thickness, removing the given faces.

        ``faces_to_remove`` are face ids or mm points (empty: a closed hollow
        body); ``thickness_mm`` is the wall; ``outward`` grows the walls
        outside the part instead of inside. A feature that changes nothing is
        deleted and reported as an error.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``thickness_mm``,
            ``outward``, ``faces_removed`` and ``change`` (volume and body
            count before and after).
        """
        return self._not_implemented("add_shell")

    async def add_draft(
        self,
        faces: list[Any],
        neutral: Any,
        angle_deg: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Draft faces by an angle about a neutral face or plane.

        ``neutral`` is a planar face (face id or mm point) or a reference
        plane's name; ``reverse`` tapers the other way.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``angle_deg``,
            ``neutral``, ``reverse``, ``faces_drafted``, ``material``
            (``added`` or ``removed``) and ``change``.
        """
        return self._not_implemented("add_draft")

    async def add_rib(
        self,
        thickness_mm: float,
        both_sides: bool = True,
        direction: str = "parallel",
        reverse_material: bool = False,
        sketch: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a rib from an open sketch contour (the last sketch by default).

        ``direction`` is ``parallel`` (the rib grows in the sketch plane) or
        ``normal``; ``both_sides`` centres the thickness on the contour.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``sketch``,
            ``thickness_mm``, ``both_sides``, ``direction``,
            ``reverse_material`` and ``change``.
        """
        return self._not_implemented("add_rib")

    async def add_wrap(
        self,
        face: Any,
        kind: str = "emboss",
        thickness_mm: float = 1.0,
        reverse: bool = False,
        sketch: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Wrap a closed sketch onto a face: ``emboss``, ``deboss`` or ``scribe``.

        ``face`` is a face_id or an [x, y, z] mm point on it; the sketch is the
        last one closed by default.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``sketch``, ``kind``,
            ``thickness_mm``, ``reverse``, and ``change`` (emboss, deboss) or
            ``faces_before`` / ``faces_after`` (scribe).
        """
        return self._not_implemented("add_wrap")

    async def create_cut_revolve(
        self,
        angle_deg: float = 360.0,
        sketch: str | None = None,
        both_directions: bool = False,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Revolve a closed sketch about its centreline to cut the part.

        ``sketch`` defaults to the sketch closed last; ``angle_deg`` is more
        than 0 and at most 360.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``sketch``, ``angle_deg``,
            ``both_directions``, ``reverse`` and ``change``.
        """
        return self._not_implemented("create_cut_revolve")

    async def create_cut_sweep(
        self,
        path: str,
        profile: str | None = None,
        circular_diameter_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Sweep a closed profile (or a circle) along a path to cut the part.

        ``path`` is a sketch, a 3D sketch or a curve (a helix cuts a thread).
        ``profile`` defaults to the sketch closed last that is not the path;
        ``circular_diameter_mm`` sweeps a circle instead (not with a profile).

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``path``, ``profile``,
            ``circular_diameter_mm`` and ``change``.
        """
        return self._not_implemented("create_cut_sweep")

    async def create_cut_loft(
        self, profiles: list[str]
    ) -> AdapterResult[dict[str, Any]]:
        """Loft a cut through two or more closed profile sketches, in order.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``profiles`` and ``change``.
        """
        return self._not_implemented("create_cut_loft")

    async def pattern_linear(
        self,
        features: list[str],
        direction: Any,
        count: int,
        spacing_mm: float,
        reverse: bool = False,
        direction2: Any = None,
        count2: int | None = None,
        spacing2_mm: float | None = None,
        reverse2: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Repeat features in a row, or a grid with a second direction.

        ``direction`` is a point (mm) on a straight edge, or a reference axis's
        or plane's name (along its normal); ``count`` includes the seed. A
        pattern whose instances fall off the part changes nothing: it is
        deleted and reported, and ``reverse`` runs it the other way.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``features``,
            ``instances``, ``count``, ``spacing_mm``, ``reverse``, ``count2``,
            ``spacing2_mm``, ``reverse2`` and ``change``.
        """
        return self._not_implemented("pattern_linear")

    async def add_hole(
        self,
        points: list[Any],
        hole_type: str = "simple",
        size: str | None = None,
        diameter_mm: float | None = None,
        end: str | None = None,
        depth_mm: float | None = None,
        thread_depth_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Hole Wizard holes (ISO) at one or more centres on a planar face.

        ``hole_type`` is ``simple`` (``diameter_mm``; ``through_all`` or
        ``blind`` with ``depth_mm``), ``counterbore`` or ``countersink``
        (``size`` such as ``M6``; through all) or ``tapped`` (``size``;
        blind with ``depth_mm`` and ``thread_depth_mm``, with a cosmetic
        thread).

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``hole_type``, ``size``,
            ``end``, ``count``, ``centres_mm``, ``asked``, ``read_back``
            (the diameters, depths and angles SOLIDWORKS holds) and
            ``change``.
        """
        return self._not_implemented("add_hole")

    async def add_cosmetic_thread(
        self, edge: list[float], size: str, length_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """A cosmetic thread (ISO ``size``, ``length_mm``) on a circular edge.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``size``, ``callout``,
            ``length_mm``, ``minor_diameter_mm``, ``edge_radius_mm`` and
            ``change`` (no volume change).
        """
        return self._not_implemented("add_cosmetic_thread")

    async def scale_body(
        self, factor: Any, about: str = "origin"
    ) -> AdapterResult[dict[str, Any]]:
        """Scale the active part's bodies, uniformly or per axis.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``factors``, ``about``,
            ``volume_before_mm3``, ``volume_after_mm3`` and ``volume_ratio``.
        """
        return self._not_implemented("scale_body")

    async def combine_bodies(
        self,
        operation: str,
        bodies: list[Any],
        main_body: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add, subtract or intersect solid bodies named by a point on each.

        ``add`` and ``common`` take two or more ``bodies``; ``subtract``
        takes ``main_body`` (kept) and the ``bodies`` taken away from it.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``operation``,
            ``main_body``, ``bodies`` (names), ``bodies_after`` (each body's
            ``name`` and ``volume_mm3``) and ``change``.
        """
        return self._not_implemented("combine_bodies")

    async def split_body(self, plane: str) -> AdapterResult[dict[str, Any]]:
        """Split the solid bodies a reference plane cuts, keeping every piece.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``plane``,
            ``bodies_after`` (each body's ``name`` and ``volume_mm3``) and
            ``change``.
        """
        return self._not_implemented("split_body")

    async def add_configuration(
        self,
        name: str,
        copy_from: str | None = None,
        description: str | None = None,
        activate: bool = True,
        derived: bool = False,
        comment: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a configuration to the active part, a copy of ``copy_from``.

        ``copy_from`` defaults to the active configuration; ``activate``
        leaves the new one active (otherwise the one active before stays).
        ``derived`` makes it a child of ``copy_from`` (a derived
        configuration); ``comment`` is stored on it.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``copied_from``,
            ``description``, ``parent`` (None unless derived), ``comment``,
            ``configurations`` and ``active``, read back.
        """
        return self._not_implemented("add_configuration")

    async def activate_configuration(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Activate a configuration of the active part by name.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``previous``,
            ``configurations`` and ``active``, read back.
        """
        return self._not_implemented("activate_configuration")

    async def delete_configuration(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Delete a configuration that is not active (never the last one).

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``configurations`` and
            ``active``, read back.
        """
        return self._not_implemented("delete_configuration")

    async def get_dimension_in_configuration(
        self, name: str, configuration: str
    ) -> AdapterResult[dict[str, Any]]:
        """Read a dimension (mm) in a configuration, leaving the active one active.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``configuration``,
            ``value``, ``units`` and ``active``.
        """
        return self._not_implemented("get_dimension_in_configuration")

    async def set_dimension_in_configurations(
        self, name: str, value: float, configurations: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Set a dimension (mm) in this, all or the named configurations and rebuild.

        ``configurations`` is ``"this"`` (default), ``"all"``, a name or a
        list of names.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``value``, ``scope``,
            ``old_value`` (the active configuration's), ``values`` (read back
            in each target configuration) and ``active``.
        """
        return self._not_implemented("set_dimension_in_configurations")

    async def list_equations(self) -> AdapterResult[dict[str, Any]]:
        """List the active part's global variables and equations.

        Returns:
            AdapterResult[dict[str, Any]]: ``equations`` (each ``index``,
            ``equation``, ``name``, ``value`` in model units and
            ``global_variable``) and ``count``.
        """
        return self._not_implemented("list_equations")

    async def add_equation(self, equation: str) -> AdapterResult[dict[str, Any]]:
        """Add a global variable or equation (all configurations) and rebuild.

        ``equation`` is SOLIDWORKS syntax, e.g. ``"Width" = 40``. One that
        cannot be evaluated is an error and leaves the part as it was.

        Returns:
            AdapterResult[dict[str, Any]]: The new entry's ``index``,
            ``equation``, ``name``, ``value``, ``global_variable``, and
            ``equations``, read back after the rebuild.
        """
        return self._not_implemented("add_equation")

    async def edit_equation(
        self, equation: str, index: int | None = None, name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Replace the text of the equation at ``index`` or setting ``name``.

        Returns:
            AdapterResult[dict[str, Any]]: The entry read back after the
            rebuild, ``previous`` (the old text) and ``equations``.
        """
        return self._not_implemented("edit_equation")

    async def delete_equation(
        self, index: int | None = None, name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Delete the equation at ``index`` or setting ``name``.

        A variable other equations use is refused. Driven dimensions keep
        their last value.

        Returns:
            AdapterResult[dict[str, Any]]: The deleted entry and the
            ``equations`` left.
        """
        return self._not_implemented("delete_equation")

    async def link_equation_file(
        self, file_path: str | None = None, link: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Link the part's equations to an external ``.txt`` file, or unlink them.

        Linking brings in the file's equations and takes its values; calling
        it again re-reads the file. ``link=False`` unlinks (the equations
        stay).

        Returns:
            AdapterResult[dict[str, Any]]: ``file``, ``linked``,
            ``from_file`` (the names the file sets), ``not_taken`` (those the
            part did not take), ``equations`` and ``count``.
        """
        return self._not_implemented("link_equation_file")

    async def create_section_view(
        self,
        view: str,
        through_mm: list[float],
        direction: str = "vertical",
        label: str | None = None,
        flip: bool = False,
        position_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Cut a section view through a model point of ``view``.

        ``through_mm`` is a model point in mm; ``direction`` is ``vertical``
        or ``horizontal`` in the parent; ``position_mm`` (sheet mm) defaults
        to beside the parent.

        Returns:
            AdapterResult[dict[str, Any]]: The new view as
            ``analyze_drawing_views`` describes it, and the sheet's ``views``.
        """
        return self._not_implemented("create_section_view")

    async def create_detail_view(
        self,
        view: str,
        center_mm: list[float],
        radius_mm: float,
        scale: Any = None,
        label: str | None = None,
        position_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Magnify a circle of ``radius_mm`` around a model point of ``view``.

        ``scale`` is the detail's scale ("2:1" or 2); left out, twice the
        parent's.

        Returns:
            AdapterResult[dict[str, Any]]: The new view and the sheet's ``views``.
        """
        return self._not_implemented("create_detail_view")

    async def create_break_view(
        self,
        view: str,
        from_mm: list[float],
        to_mm: list[float],
        direction: str = "vertical",
        style: str = "zigzag",
    ) -> AdapterResult[dict[str, Any]]:
        """Break a drawing view: remove the length between two model points.

        Returns:
            AdapterResult[dict[str, Any]]: ``view``, ``broken``, ``direction``,
            ``style``, ``removed_mm`` (model), ``shortened_mm`` (sheet) and
            ``outline_mm``.
        """
        return self._not_implemented("create_break_view")

    async def crop_view(
        self, view: str, center_mm: list[float], radius_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """Crop a drawing view to a circle around a model point.

        Returns:
            AdapterResult[dict[str, Any]]: ``view``, ``cropped``,
            ``center_sheet_mm`` and ``radius_sheet_mm``.
        """
        return self._not_implemented("crop_view")

    async def add_centerlines(self, view: str) -> AdapterResult[dict[str, Any]]:
        """Add centerlines to a drawing view's cylindrical faces seen side-on.

        Returns:
            AdapterResult[dict[str, Any]]: ``view``, ``added`` and
            ``centerlines``.
        """
        return self._not_implemented("add_centerlines")

    async def add_weld_symbol(
        self,
        view: str,
        edge_point_mm: list[float],
        symbol: str,
        size: Any = None,
        length: Any = None,
        side: str = "arrow",
        field_weld: bool = False,
        all_around: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a weld symbol on a drawing view's edge.

        Returns:
            AdapterResult[dict[str, Any]]: ``view``, ``sides`` (each side's
            ``size``, ``symbol``, ``length``), ``field_weld``, ``all_around``,
            ``weld_symbols`` and ``added``.
        """
        return self._not_implemented("add_weld_symbol")

    async def add_datum_target(
        self, view: str, point_mm: list[float], label: str
    ) -> AdapterResult[dict[str, Any]]:
        """Add a datum target symbol on a drawing view's edge.

        Returns:
            AdapterResult[dict[str, Any]]: ``view``, ``label`` and
            ``datum_targets``.
        """
        return self._not_implemented("add_datum_target")

    async def add_drawing_layer(
        self,
        name: str,
        description: str | None = None,
        color: list[int] | None = None,
        visible: bool = True,
        current: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a layer to the active drawing.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``description``,
            ``color``, ``visible``, ``printable`` and ``current``.
        """
        return self._not_implemented("add_drawing_layer")

    async def list_drawing_layers(self) -> AdapterResult[dict[str, Any]]:
        """List the active drawing's layers.

        Returns:
            AdapterResult[dict[str, Any]]: ``layers`` and ``count``.
        """
        return self._not_implemented("list_drawing_layers")

    async def create_auxiliary_view(
        self,
        view: str,
        edge_point_mm: list[float],
        label: str | None = None,
        flip: bool = False,
        position_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Look square onto the straight edge of ``view`` nearest a model point.

        The new view is aligned to the edge's normal; ``flip`` looks from the
        other side. Left out, ``position_mm`` puts it on that normal, clear of
        the parent.

        Returns:
            AdapterResult[dict[str, Any]]: The new view and the sheet's ``views``.
        """
        return self._not_implemented("create_auxiliary_view")

    async def add_balloons(
        self, view: str, layout: str = "square", ignore_multiple: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Balloon the components of ``view`` with their item numbers.

        ``layout`` is square, circular, top, bottom, left or right;
        ``ignore_multiple`` balloons one instance of a repeated component.

        Returns:
            AdapterResult[dict[str, Any]]: The new ``balloons`` (``item``) and
            their ``count``.
        """
        return self._not_implemented("add_balloons")

    async def create_projected_view(
        self, view: str, side: str, position_mm: list[float] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Project ``view`` to its ``left``, ``right``, ``above`` or ``below``.

        Returns:
            AdapterResult[dict[str, Any]]: The new view and the sheet's ``views``.
        """
        return self._not_implemented("create_projected_view")

    async def analyze_drawing_views(self) -> AdapterResult[dict[str, Any]]:
        """Describe every view on the active drawing's sheet.

        Returns:
            AdapterResult[dict[str, Any]]: ``views`` (each ``name``, ``type``,
            ``orientation``, ``scale``, ``scale_decimal``, ``parent``,
            ``model``, ``position_mm`` and ``outline_mm``) and ``count``.
        """
        return self._not_implemented("analyze_drawing_views")

    async def add_dimension(
        self,
        view: str,
        kind: str,
        points_mm: list[list[float]],
        offset_mm: float = 10.0,
        arc_condition: str | list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Dimension view geometry picked by model points (mm).

        ``kind`` is horizontal, vertical, aligned, diameter, radius or angle;
        a diameter or radius takes one point, the others two.

        Returns:
            AdapterResult[dict[str, Any]]: The dimension's ``view``, ``name``,
            ``kind``, ``value`` (mm or degrees), ``units``, ``text``,
            ``driven``, what was ``selected`` and a ``note`` when the kind
            differs.
        """
        return self._not_implemented("add_dimension")

    async def auto_dimension_view(
        self, view: str, scheme: str = "baseline"
    ) -> AdapterResult[dict[str, Any]]:
        """Auto-dimension one view (``baseline``, ``chain`` or ``ordinate``).

        Returns:
            AdapterResult[dict[str, Any]]: The dimensions ``added`` and the
            view's total.
        """
        return self._not_implemented("auto_dimension_view")

    async def add_hole_callout(
        self, view: str, point_mm: list[float], offset_mm: float = 10.0
    ) -> AdapterResult[dict[str, Any]]:
        """Add a hole callout on the hole edge at a model point (mm).

        Returns:
            AdapterResult[dict[str, Any]]: The callout as a dimension, with its
            ``text``.
        """
        return self._not_implemented("add_hole_callout")

    async def analyze_drawing_dimensions(self) -> AdapterResult[dict[str, Any]]:
        """Every dimension on the active drawing, view by view.

        Returns:
            AdapterResult[dict[str, Any]]: ``dimensions``, ``count`` and
            ``per_view``.
        """
        return self._not_implemented("analyze_drawing_dimensions")

    async def update_sheet_format(
        self,
        paper_size: str | None = None,
        width_mm: float | None = None,
        height_mm: float | None = None,
        scale: Any = None,
        projection: str | None = None,
        format_file: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Set the sheet's paper size, scale, projection or format file.

        ``paper_size`` is A4...A0, A...E (``A4 portrait``, ``A portrait``) or
        ``custom`` with ``width_mm`` and ``height_mm``; ``scale`` a ratio
        such as "1:2"; ``projection`` ``first`` or ``third``; ``format_file``
        a ``.slddrt`` (its size wins). What is left out stays.

        Returns:
            AdapterResult[dict[str, Any]]: The sheet read back (``paper_size``,
            ``width_mm``, ``height_mm``, ``scale``, ``projection``,
            ``format_file``) and ``previous``.
        """
        return self._not_implemented("update_sheet_format")

    async def list_sheets(self) -> AdapterResult[dict[str, Any]]:
        """List the drawing's sheets.

        Returns:
            AdapterResult[dict[str, Any]]: ``sheets`` (each ``name``,
            ``current``, paper size, scale, projection, format and ``views``),
            ``current`` and ``count``.
        """
        return self._not_implemented("list_sheets")

    async def add_sheet(
        self,
        name: str | None = None,
        paper_size: str | None = None,
        scale: Any = None,
        projection: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a sheet (the current sheet's size, scale and projection unless
        given) and make it current.

        Returns:
            AdapterResult[dict[str, Any]]: The new ``sheet`` and the sheets.
        """
        return self._not_implemented("add_sheet")

    async def activate_sheet(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Make a sheet current.

        Returns:
            AdapterResult[dict[str, Any]]: The sheets, as ``list_sheets``.
        """
        return self._not_implemented("activate_sheet")

    async def rename_sheet(
        self, name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Rename a sheet of the active drawing.

        Returns:
            AdapterResult[dict[str, Any]]: ``renamed``, ``name`` and the sheets.
        """
        return self._not_implemented("rename_sheet")

    async def reorder_sheets(self, order: list[str]) -> AdapterResult[dict[str, Any]]:
        """Put the active drawing's sheets in the given order.

        Returns:
            AdapterResult[dict[str, Any]]: The sheets, in their new order.
        """
        return self._not_implemented("reorder_sheets")

    async def add_general_table(
        self, rows: list[list[Any]], position_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Add a general table with the given cell texts to the active drawing sheet.

        Returns:
            AdapterResult[dict[str, Any]]: ``rows``, ``columns``,
            ``position_mm`` and ``cells`` read back.
        """
        return self._not_implemented("add_general_table")

    async def delete_sheet(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Delete a sheet and its views (not the only sheet).

        Returns:
            AdapterResult[dict[str, Any]]: ``deleted``, ``views_removed`` and
            the sheets left.
        """
        return self._not_implemented("delete_sheet")

    async def add_surface_finish(
        self,
        view: str,
        edge_point_mm: list[float],
        roughness: float,
        roughness_min: float | None = None,
        machining: str = "required",
        method: str | None = None,
        allowance: str | None = None,
        sampling_length: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Attach a surface finish symbol to the edge of ``view`` nearest a model point.

        Returns:
            AdapterResult[dict[str, Any]]: The symbol read back and the view's
            ``surface_finish_count``.
        """
        return self._not_implemented("add_surface_finish")

    async def move_drawing_view(
        self, view: str, position_mm: list[float], break_alignment: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Move a view so its centre is at a sheet point (mm).

        Returns:
            AdapterResult[dict[str, Any]]: The view read back with its
            ``alignment``, ``requested_mm``, ``held_by_alignment`` (axes an
            alignment kept it on) and every view's centre in ``views``.
        """
        return self._not_implemented("move_drawing_view")

    async def align_drawing_view(
        self, view: str, to_view: str | None = None, direction: str = "horizontal"
    ) -> AdapterResult[dict[str, Any]]:
        """Line a view up with another (``horizontal``, ``vertical``) or free it (``none``).

        Returns:
            AdapterResult[dict[str, Any]]: The view read back with
            ``alignment``, ``aligned_to`` and ``direction``.
        """
        return self._not_implemented("align_drawing_view")

    async def set_view_scale(
        self, view: str, scale: Any
    ) -> AdapterResult[dict[str, Any]]:
        """Give a view its own scale (``"2:1"``, 0.5) or the sheet's (``"sheet"``).

        Returns:
            AdapterResult[dict[str, Any]]: The view read back with
            ``uses_sheet_scale``.
        """
        return self._not_implemented("set_view_scale")

    async def edit_drawing_annotation(
        self,
        name: str,
        view: str | None = None,
        text: str | None = None,
        position_mm: list[float] | None = None,
        dimension_text: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Change a drawing note's text, a dimension's text parts, or move either.

        ``dimension_text`` keys: ``prefix``, ``suffix``, ``callout_above``,
        ``callout_below``; ``position_mm`` is [x, y] on the sheet.

        Returns:
            AdapterResult[dict[str, Any]]: ``view``, ``name``, ``type``,
            ``position_mm`` and ``text`` (a note) or ``dimension_text``,
            read back.
        """
        return self._not_implemented("edit_drawing_annotation")

    async def delete_drawing_annotation(
        self, name: str, view: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Delete a note, dimension or other annotation from the drawing.

        Returns:
            AdapterResult[dict[str, Any]]: ``deleted``, ``count`` and the
            ``annotations`` left.
        """
        return self._not_implemented("delete_drawing_annotation")

    async def set_drawing_view_exploded(
        self, view: str, exploded: bool
    ) -> AdapterResult[dict[str, Any]]:
        """Show an assembly drawing view exploded, or collapse it.

        Returns:
            AdapterResult[dict[str, Any]]: ``view``, ``exploded``,
            ``scale``, ``outline_mm`` and ``outline_before_mm``.
        """
        return self._not_implemented("set_drawing_view_exploded")

    async def list_revisions(self) -> AdapterResult[dict[str, Any]]:
        """The current sheet's revision table.

        Returns:
            AdapterResult[dict[str, Any]]: ``revisions`` (each ``revision``,
            ``description``, ``date``, ``approved``, ``zone``), ``current``,
            ``count`` and ``table`` (whether the sheet has one).
        """
        return self._not_implemented("list_revisions")

    async def add_revision(
        self,
        description: str,
        revision: str | None = None,
        date: str | None = None,
        approved: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a revision row (the table is made the first time).

        Returns:
            AdapterResult[dict[str, Any]]: As ``list_revisions``, with
            ``added`` and ``table_created``.
        """
        return self._not_implemented("add_revision")

    async def update_title_block(
        self, fields: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        """Write title block fields as properties and read them back.

        ``title`` is the model's ``Description``; the others are drawing
        properties the standard title blocks show.

        Returns:
            AdapterResult[dict[str, Any]]: ``fields`` (each ``property``,
            ``on``, ``value`` and the sheet notes that show it), the model
            changed, and the fields ``not_shown``.
        """
        return self._not_implemented("update_title_block")

    async def analyze_drawing_annotations(self) -> AdapterResult[dict[str, Any]]:
        """Every annotation on the sheet and in each view (title block apart).

        Returns:
            AdapterResult[dict[str, Any]]: ``annotations`` (``view``, ``type``,
            ``name``, ``text``, ``dangling``), ``count``, ``by_type``,
            ``per_view``, ``dangling`` and ``sheet_format_items``.
        """
        return self._not_implemented("analyze_drawing_annotations")

    async def validate_drawing_completeness(self) -> AdapterResult[dict[str, Any]]:
        """Check the active drawing for what it lacks.

        Returns:
            AdapterResult[dict[str, Any]]: ``complete``, ``findings`` (each
            ``code``, ``message`` naming the tool that fixes it, and the
            ``view``, ``field`` or ``dimension``), ``by_code`` and ``checked``.
        """
        return self._not_implemented("validate_drawing_completeness")

    async def sketch_trim(
        self,
        entity: str,
        point_mm: list[float],
        mode: str = "closest",
        other: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Trim an entity of the open sketch at a sketch point (mm).

        ``closest`` removes the piece at the point up to the nearest
        intersections; ``corner`` makes ``entity`` and ``other`` meet.

        Returns:
            AdapterResult[dict[str, Any]]: Every ``segments`` of the sketch
            (``id``, ``kind``, ``start_mm``, ``end_mm``, ``length_mm``) and the
            IDs ``added`` and ``removed``.
        """
        return self._not_implemented("sketch_trim")

    async def sketch_extend(
        self, entity: str, point_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Extend an entity from the end nearest a sketch point to the next entity.

        Returns:
            AdapterResult[dict[str, Any]]: The sketch's ``segments``, ``added``
            and ``removed``.
        """
        return self._not_implemented("sketch_extend")

    async def sketch_fillet(
        self, entity: str, other: str, radius_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """Round the corner where ``entity`` and ``other`` meet with ``radius_mm``.

        Returns:
            AdapterResult[dict[str, Any]]: The sketch's ``segments`` (with IDs and
            lengths), ``added`` and ``removed`` IDs.
        """
        return self._not_implemented("sketch_fillet")

    async def sketch_chamfer(
        self,
        entity: str,
        other: str,
        distance_mm: float,
        angle_deg: float | None = None,
        distance2_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Bevel the corner of ``entity`` and ``other``.

        ``distance_mm`` along ``entity``, then ``angle_deg`` from it (45 by
        default) or ``distance2_mm`` along ``other``.

        Returns:
            AdapterResult[dict[str, Any]]: As ``sketch_fillet``.
        """
        return self._not_implemented("sketch_chamfer")

    async def sketch_split(
        self, entity: str, point_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Split an open entity in two at a sketch point on it.

        Returns:
            AdapterResult[dict[str, Any]]: As ``sketch_fillet``.
        """
        return self._not_implemented("sketch_split")

    async def add_sketch_text(
        self,
        text: str,
        x: float,
        y: float,
        height: float | None = None,
        font: str | None = None,
        bold: bool | None = None,
        italic: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Write text in the open sketch at a sketch point (mm).

        Returns:
            AdapterResult[dict[str, Any]]: ``text``, ``position_mm``,
            ``height_mm``, ``font``, ``bold``, ``italic`` and ``edge_count``,
            read back.
        """
        return self._not_implemented("add_sketch_text")

    async def add_arc_3_point(
        self, start_mm: list[float], end_mm: list[float], through_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Add an arc from start to end through a third point to the open sketch.

        Returns:
            AdapterResult[dict[str, Any]]: ``id``, the points, ``center_mm``,
            ``radius_mm`` and ``length_mm`` (read back).
        """
        return self._not_implemented("add_arc_3_point")

    async def sketch_intersection_curve(
        self, face_points_mm: list[list[float]]
    ) -> AdapterResult[dict[str, Any]]:
        """Add the curves where the open sketch's plane cuts the faces at the points.

        Returns:
            AdapterResult[dict[str, Any]]: As ``sketch_convert_entities``,
            with ``faces``.
        """
        return self._not_implemented("sketch_intersection_curve")

    async def sketch_convert_entities(
        self,
        face_point_mm: list[float] | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Project a face's edges, or chosen edges, into the open sketch.

        Returns:
            AdapterResult[dict[str, Any]]: The sketch's ``segments``, the IDs
            ``added`` and ``skipped_duplicates``.
        """
        return self._not_implemented("sketch_convert_entities")

    async def create_solid_copy(
        self, output_path: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Re-import the active part as a plain solid part (Parasolid round trip).

        Simulation always meshes sheet metal as a shell; the copy has no
        sheet-metal features, so it meshes as a solid. The copy keeps the
        material, is saved to ``output_path`` (default
        ``<name>_solid.sldprt`` beside the part) and becomes the active
        document.

        Returns:
            AdapterResult[dict[str, Any]]: ``path``, ``parasolid_path``,
            ``material`` and ``volume_mm3`` (``original``, ``copy``).
        """
        return self._not_implemented("create_solid_copy")

    async def rebuild_model(
        self, top_level_only: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Force a rebuild and report per-feature rebuild errors.

        Args:
            top_level_only (bool): Rebuild only the top level of an assembly.
                Defaults to False (full rebuild).

        Returns:
            AdapterResult[dict[str, Any]]: ``rebuilt``, ``top_level_only``,
            ``errors`` (one entry per failing feature with ``feature``,
            ``type``, ``code``, ``code_name``, ``severity``, ``description``,
            ``parents``, ``hint``), ``error_count`` and ``warning_count``.
            ERROR (still carrying ``data``) when any error-severity entry
            remains.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="rebuild_model is not implemented by this adapter",
        )

    async def create_reference_plane(
        self,
        reference: str,
        offset: float = 0.0,
        angle: float = 0.0,
        flip: bool = False,
        axis: str | None = None,
        face_point: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create a reference plane offset from, angled to, or on a plane or face.

        Args:
            reference (str): Name of the reference plane.
            offset (float): Offset distance in millimetres. Defaults to 0.0.
            angle (float): Angle in degrees about ``axis``. Defaults to 0.0.
            flip (bool): Reverse the offset or angle direction. Defaults to False.
            axis (str | None): Named axis to rotate about; needed with ``angle``.
            face_point (list[float] | None): ``[x, y, z]`` mm on a flat face to
                use as the reference instead of ``reference``.

        Returns:
            AdapterResult[dict[str, Any]]: The new plane's name and parameters, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_reference_plane is not implemented by this adapter",
        )

    async def create_axis(
        self,
        reference: str | None = None,
        through_mm: list[float] | None = None,
        direction: list[float] | None = None,
        to_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create a reference axis: through the origin, or anywhere.

        Args:
            reference (str | None): "x", "y" or "z" (case-insensitive, leading
                +/- stripped); alone, the axis goes through the origin.
            through_mm (list[float] | None): A point the axis passes through;
                with one of ``reference``, ``direction`` or ``to_mm``.
            direction (list[float] | None): The axis direction, a vector.
            to_mm (list[float] | None): A second point on the axis.

        Returns:
            AdapterResult[dict[str, Any]]: The plane pair used and feature counts, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_axis is not implemented by this adapter",
        )

    async def create_reference_point(
        self,
        mode: str,
        x: float,
        y: float,
        z: float,
        distance: float | None = None,
        percent: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create a reference point on the active part.

        Args:
            mode (str): "along_curve" or "face_center".
            x (float): X of a point on the target edge/face, in millimetres.
            y (float): Y of a point on the target edge/face, in millimetres.
            z (float): Z of a point on the target edge/face, in millimetres.
            distance (float | None): For "along_curve", offset from the edge
                start in millimetres.
            percent (float | None): For "along_curve", position as 0-100 of
                the edge length.

        Returns:
            AdapterResult[dict[str, Any]]: The mode and feature counts, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_reference_point is not implemented by this adapter",
        )

    async def mirror_feature(
        self,
        features: list[str],
        mirror_plane: str,
        merge: bool = True,
        mirror_bodies: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mirror solid bodies or features about a plane.

        Args:
            features (list[str]): Body or feature names to mirror.
            mirror_plane (str): Plane name to mirror about.
            merge (bool): Merge the mirrored result with the original. Defaults to True.
            mirror_bodies (bool): Mirror whole bodies rather than features. Defaults to True.

        Returns:
            AdapterResult[dict[str, Any]]: The mirror feature's name, inputs and volume
            before/after, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="mirror_feature is not implemented by this adapter",
        )

    async def pattern_circular(
        self,
        features: list[str],
        axis: str,
        count: int,
        angle: float = 360.0,
        equal_spacing: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Pattern features around an axis.

        Args:
            features (list[str]): Names of the features to pattern.
            axis (str): Name of the axis to rotate about.
            count (int): Total number of instances including the original.
            angle (float): Total angle in degrees to spread them over. Defaults to 360.0.
            equal_spacing (bool): Space instances evenly across ``angle``. Defaults to True.

        Returns:
            AdapterResult[dict[str, Any]]: What was patterned and the volume
            before/after, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="pattern_circular is not implemented by this adapter",
        )

    # Assembly Operations
    async def insert_components(
        self, items: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """Insert 1 to 100 components by origin and return their measured positions."""
        return self._not_implemented("insert_components")

    async def insert_component(
        self,
        file_path: str,
        x: float = 0.0,
        y: float = 0.0,
        z: float = 0.0,
        rotation: list[float] | None = None,
        anchor: str = "center",
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Insert a part or sub-assembly into the active assembly.

        Args:
            file_path (str): Absolute path to the ``.sldprt`` or ``.sldasm``.
            x (float): X position in millimetres. Defaults to 0.0.
            y (float): Y position in millimetres. Defaults to 0.0.
            z (float): Z position in millimetres. Defaults to 0.0.
            rotation (list[float] | None): Degrees about the assembly X, Y, Z.
            anchor (str): ``center`` (bounding-box centre) or ``origin``.
            configuration (str | None): The file's configuration to show;
                ``None`` leaves SOLIDWORKS' choice.

        Returns:
            AdapterResult[dict[str, Any]]: Component name and counts, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="insert_component is not implemented by this adapter",
        )

    async def set_component_configuration(
        self, component: str, configuration: str
    ) -> AdapterResult[dict[str, Any]]:
        """Switch the configuration of its file an assembly component shows.

        Args:
            component (str): Instance name, as ``list_components`` reports it.
            configuration (str): One of the file's configurations.

        Returns:
            AdapterResult[dict[str, Any]]: ``component``, ``configuration``
            (read back), ``previous`` and the file's ``configurations``.
        """
        return self._not_implemented("set_component_configuration")

    async def verify_configuration_poses(
        self, tolerance_mm: float | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Save, close and reopen the active assembly, then compare each configuration's pose.

        Args:
            tolerance_mm (float | None): How far (mm) a component's origin may
                move and still count as the same place; default 0.01.

        Returns:
            AdapterResult[dict[str, Any]]: ``file``, ``configurations``,
            ``reopened_in``, ``active``, ``poses`` (configuration to
            component to ``origin_mm`` and ``rotation_deg``, after
            reopening), ``changed`` and ``all_match``.
        """
        return self._not_implemented("verify_configuration_poses")

    async def get_component_transform(
        self, component: str
    ) -> AdapterResult[dict[str, Any]]:
        """Where an assembly component sits: origin, centre, rotation, fixed.

        Returns:
            AdapterResult[dict[str, Any]]: ``origin_mm``, ``center_mm``,
            ``rotation_deg`` ([rx, ry, rz] about X, Y, Z), ``axes`` and
            ``fixed``.
        """
        return self._not_implemented("get_component_transform")

    async def set_component_transform(
        self,
        component: str,
        position_mm: list[float] | None = None,
        rotation_deg: list[float] | None = None,
        anchor: str = "center",
    ) -> AdapterResult[dict[str, Any]]:
        """Move and turn an assembly component; the placement is read back.

        ``position_mm`` is where the ``anchor`` (``center`` or ``origin``)
        goes, ``None`` keeping it; ``rotation_deg`` is [rx, ry, rz] about the
        assembly X, Y, Z axes, ``None`` keeping the rotation.

        Returns:
            AdapterResult[dict[str, Any]]: The placement after, ``before``,
            ``asked`` and ``moved_as_asked`` (false when mates hold it).
        """
        return self._not_implemented("set_component_transform")

    async def list_components(self) -> AdapterResult[list[str]]:
        """List the top-level components of the active assembly.

        Returns:
            AdapterResult[list[str]]: Component instance names, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_components is not implemented by this adapter",
        )

    async def reset_circuit_breakers(
        self, operation: str | None = None
    ) -> AdapterResult[dict[str, list[str]]]:
        """Re-open operations a circuit breaker paused.

        An adapter without a circuit breaker has nothing paused; the breaker
        and the connection pool override this.

        Args:
            operation: The operation to reset; ``None`` resets every one.

        Returns:
            AdapterResult[dict[str, list[str]]]: ``reset``, the operations that were paused.
        """
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"reset": []})

    async def get_model_geometry_summary(self) -> AdapterResult[dict[str, Any]]:
        """Summarise the active part or assembly without changing it.

        Must not rebuild the model, modify it, or clear the selection, so
        callers can read it around a feature call. Values the adapter cannot
        determine are ``None``, never guessed.

        Returns:
            AdapterResult[dict[str, Any]]: ``document_type`` (``"part"`` or
            ``"assembly"``), ``volume_mm3``, ``bounding_box_mm`` (``min``,
            ``max`` and ``size`` as ``[x, y, z]``), ``bounding_box_method``,
            ``solid_body_count``, and for assemblies ``component_count`` and
            ``mate_count``. Error when there is no active part or assembly.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_model_geometry_summary is not implemented by this adapter",
        )

    async def create_design_table(
        self, parameters: list[str], rows: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """Make a design table on the active part: a configuration per row.

        ``parameters`` are dimension full names; each row is
        ``{"configuration": name, "values": [mm, ...]}``.

        Returns:
            AdapterResult[dict[str, Any]]: ``table`` (as read), ``values`` (each
            configuration's dimensions read back) and ``configurations``.
        """
        return self._not_implemented("create_design_table")

    async def read_design_table(self) -> AdapterResult[dict[str, Any]]:
        """The active part's design table.

        Returns:
            AdapterResult[dict[str, Any]]: ``exists``, ``parameters`` and ``rows``.
        """
        return self._not_implemented("read_design_table")

    async def edit_design_table(
        self,
        cells: dict[str, dict[str, float]] | None = None,
        add_rows: list[dict[str, Any]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Change cells and add rows (new configurations) of the design table.

        Returns:
            AdapterResult[dict[str, Any]]: As ``create_design_table``.
        """
        return self._not_implemented("edit_design_table")

    async def delete_design_table(self) -> AdapterResult[dict[str, Any]]:
        """Delete the design table; the configurations and values stay.

        Returns:
            AdapterResult[dict[str, Any]]: ``deleted`` and ``configurations``.
        """
        return self._not_implemented("delete_design_table")

    async def list_references(
        self, document_path: str, all_levels: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """The files a document on disk references, each flagged when missing.

        Returns:
            AdapterResult[dict[str, Any]]: ``document``, ``references``
            (``name``, ``path``, ``missing``), ``count`` and ``missing``. A path
            on another server is not looked up: ``missing`` None and
            ``network_path`` True.
        """
        return self._not_implemented("list_references")

    async def replace_references(
        self,
        document_path: str,
        replacements: list[dict[str, str]] | None = None,
        folder_map: dict[str, str] | None = None,
        all_levels: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Validate and repoint references across closed files."""
        return self._not_implemented("replace_references")

    async def save_assembly_references(
        self, file_path: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Save the assembly and its modified references silently."""
        return self._not_implemented("save_assembly_references")

    async def replace_reference(
        self, document_path: str, old_reference: str, new_reference: str
    ) -> AdapterResult[dict[str, Any]]:
        """Point a closed document at a different file in place of one it references.

        Returns:
            AdapterResult[dict[str, Any]]: The references read back, with
            ``replaced`` and ``with``.
        """
        return self._not_implemented("replace_reference")

    async def validate_export(
        self,
        file_path: str,
        expected: dict[str, Any] | None = None,
        volume_tolerance_pct: float = 0.5,
    ) -> AdapterResult[dict[str, Any]]:
        """Compare exported geometry with expected measurements or the active model."""
        return self._not_implemented("validate_export")

    async def import_model(
        self,
        file_path: str,
        save_as: str | None = None,
        bodies: list[str | int] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Open a STEP, IGES or Parasolid file as a part or assembly.

        Returns:
            AdapterResult[dict[str, Any]]: ``document_type``, ``format``,
            ``title``, ``solid_bodies``, ``surface_bodies``, ``volume_mm3``, load diagnostics,
            ``bounding_box_mm``, ``saved_as`` and ``route``.
        """
        return self._not_implemented("import_model")

    async def import_dxf(
        self, file_path: str, unit: str = "mm", save_as: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Import a DXF or DWG file into a new part as a sketch.

        Returns:
            AdapterResult[dict[str, Any]]: ``title``, ``format``, ``unit``,
            ``sketch``, ``segments`` (counts by kind), ``segment_count``,
            ``size_mm`` and ``saved_as``.
        """
        return self._not_implemented("import_dxf")

    async def create_mold_cavity(
        self,
        mold_component: str,
        core_components: list[str],
        scale_percent: float = 0,
        scale_about: str = "centroid",
    ) -> AdapterResult[dict[str, Any]]:
        """Cut the cores into the mold part and report the feature and volumes in mm^3."""
        return self._not_implemented("create_mold_cavity")

    async def pattern_components_linear(
        self,
        components: list[str],
        edge_point_mm: list[float],
        count: int,
        spacing_mm: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Pattern components along a component edge, ``count`` in all, ``spacing_mm`` apart.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``seed``, ``added``
            and ``components`` (centres of mass, mm).
        """
        return self._not_implemented("pattern_components_linear")

    async def pattern_components_circular(
        self,
        components: list[str],
        axis_edge_point_mm: list[float],
        count: int,
        angle_deg: float = 360.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Pattern components round a component edge used as the axis.

        Returns:
            AdapterResult[dict[str, Any]]: As ``pattern_components_linear``.
        """
        return self._not_implemented("pattern_components_circular")

    async def mirror_components(
        self, components: list[str], plane: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mirror components about a plane as copies.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``plane``, ``seed``,
            ``added`` and ``components`` (centres of mass, mm).
        """
        return self._not_implemented("mirror_components")

    async def add_explode_step(
        self, components: list[str], axis: str, distance_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """Explode ``components`` ``distance_mm`` along an assembly axis.

        Returns:
            AdapterResult[dict[str, Any]]: ``steps``, ``exploded``, ``view``,
            ``added`` and ``moved_mm`` (each component's move).
        """
        return self._not_implemented("add_explode_step")

    async def list_explode_steps(self) -> AdapterResult[dict[str, Any]]:
        """The active configuration's explode steps.

        Returns:
            AdapterResult[dict[str, Any]]: ``steps`` (the current view's),
            ``exploded``, ``configuration``, ``view`` (the current view, None
            when it cannot be told), ``views`` (this configuration's) and
            ``views_by_configuration``.
        """
        return self._not_implemented("list_explode_steps")

    async def delete_explode_step(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Delete an explode step by name.

        Returns:
            AdapterResult[dict[str, Any]]: The steps left and ``deleted``.
        """
        return self._not_implemented("delete_explode_step")

    async def list_display_states(self) -> AdapterResult[dict[str, Any]]:
        """The active configuration's display states (the active one first).

        Returns:
            AdapterResult[dict[str, Any]]: ``configuration``, ``display_states`` and ``active``.
        """
        return self._not_implemented("list_display_states")

    async def add_display_state(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Add a display state to the active configuration (it becomes active).

        Returns:
            AdapterResult[dict[str, Any]]: ``name`` and the listing (``display_states``, ``active``).
        """
        return self._not_implemented("add_display_state")

    async def rename_display_state(
        self, name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Rename a display state of the active configuration.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``previous_name`` and the listing.
        """
        return self._not_implemented("rename_display_state")

    async def apply_display_state(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Make a display state the active one.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``previous`` and the listing.
        """
        return self._not_implemented("apply_display_state")

    async def auto_explode(self) -> AdapterResult[dict[str, Any]]:
        """Explode the active assembly automatically (no explode steps yet).

        Returns:
            AdapterResult[dict[str, Any]]: ``steps``, ``exploded``, ``view``, ``moved_mm`` and ``moved``.
        """
        return self._not_implemented("auto_explode")

    async def set_exploded(
        self, exploded: bool, view: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Explode or collapse the assembly view.

        Args:
            exploded: True to explode, False to collapse.
            view: An exploded view's name (``list_explode_steps``); one of
                another configuration activates that configuration first.
                None for the current view.

        Returns:
            AdapterResult[dict[str, Any]]: As ``list_explode_steps``.
        """
        return self._not_implemented("set_exploded")

    async def add_exploded_view(self) -> AdapterResult[dict[str, Any]]:
        """Add a new, empty exploded view to the active configuration and show it.

        Returns:
            AdapterResult[dict[str, Any]]: As ``list_explode_steps``, plus
            ``added`` (the new view's name).
        """
        return self._not_implemented("add_exploded_view")

    async def measure_clearance(
        self, component_a: str, component_b: str | list[str]
    ) -> AdapterResult[dict[str, Any]]:
        """Find the nearest component and the two closest points in mm."""
        return self._not_implemented("measure_clearance")

    async def sweep_mate(
        self,
        name: str,
        start: float,
        end: float,
        steps: int,
        components: list[str] | None = None,
        clearance_pairs: list[tuple[str, str]] | None = None,
        count_contact: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Sample a mate in mm or degrees, then restore its value.

        With ``count_contact`` false only overlaps are collisions, so parts
        that slide on each other can be swept.
        """
        return self._not_implemented("sweep_mate")

    async def list_mates(
        self, subassembly: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """List mates in the active assembly or a named sub-assembly.

        Returns:
            AdapterResult[dict[str, Any]]: ``mates`` (``name``, ``type``,
            ``alignment``, ``flipped``, ``components``, ``distance_mm``,
            ``angle_deg``, ``suppressed``) and ``count``.
        """
        return self._not_implemented("list_mates")

    async def edit_mate(
        self,
        name: str,
        distance_mm: float | None = None,
        angle_deg: float | None = None,
        flip: bool = False,
        configurations: Any = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Change a distance or angle mate's value, or flip its alignment.

        Args:
            configurations: Where the new value applies: None or ``"all"``
                every configuration, ``"this"`` the active one, or a name or
                list of names. A flip always applies to every configuration.

        Returns:
            AdapterResult[dict[str, Any]]: The ``mate`` read back, ``before``,
            ``moved_components``, ``scope``, ``active`` and (unless every
            configuration) the ``values`` read back in each one.
        """
        return self._not_implemented("edit_mate")

    async def delete_mate(
        self, name: str, subassembly: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Delete a mate by name. A named sub-assembly is saved after deletion.

        Returns:
            AdapterResult[dict[str, Any]]: ``deleted`` and the ``mates`` left.
        """
        return self._not_implemented("delete_mate")

    async def set_component_state(
        self,
        component: str,
        fixed: bool | None = None,
        flexible: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Fix or float a component, and make a sub-assembly rigid or flexible.

        Args:
            component (str): Instance name, as ``list_components`` reports it.
            fixed (bool | None): True fixes it, False floats it.
            flexible (bool | None): True flexible, False rigid.

        Returns:
            AdapterResult[dict[str, Any]]: The state before and after, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_component_state is not implemented by this adapter",
        )

    async def add_mate(
        self,
        component_a: str,
        component_b: str,
        entity_a: str = "Front Plane",
        entity_b: str = "Front Plane",
        mate_type: str = "coincident",
        alignment: str = "aligned",
        distance: float = 0.0,
        angle: float = 0.0,
        face_a: list[float] | None = None,
        face_b: list[float] | None = None,
        limits: list[float] | None = None,
        subassembly: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mate two components together in the active assembly.

        Args:
            component_a (str): First component instance name.
            component_b (str): Second component instance name.
            entity_a (str): Named feature on the first component. Defaults to
                "Front Plane".
            entity_b (str): Named feature on the second component. Defaults to
                "Front Plane".
            mate_type (str): Mate type, e.g. ``coincident``. Defaults to
                "coincident".
            alignment (str): ``aligned``, ``anti_aligned`` or ``closest``.
                Defaults to "aligned".
            distance (float): Distance in millimetres, for a distance mate.
                Defaults to 0.0.
            angle (float): Angle in degrees, for an angle mate. Defaults to 0.0.
            face_a (list[float] | None): A point on a face of the first
                component, in its part coordinates (mm), used instead of
                ``entity_a``.
            face_b (list[float] | None): The same for the second component.
            subassembly (str | None): Save the mate inside this instance using local names.
            limits (list[float] | None): ``[min, max]`` (mm or degrees) making
                a distance or angle mate a limit mate.

        Returns:
            AdapterResult[dict[str, Any]]: Mate details, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_mate is not implemented by this adapter",
        )

    # Drawing Operations
    async def create_drawing_view(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Place a view of a model on the active drawing sheet.

        Args:
            payload (Any): Tool payload carrying the model path, orientation,
                position in millimetres and optional view scale.

        Returns:
            AdapterResult[dict[str, Any]]: The new view's details, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_drawing_view is not implemented by this adapter",
        )

    async def add_drawing_view(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Add a view of a model to the active drawing sheet.

        Args:
            payload (Any): Tool payload carrying the model path, orientation,
                position in millimetres and optional view scale.

        Returns:
            AdapterResult[dict[str, Any]]: The new view's details, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_drawing_view is not implemented by this adapter",
        )

    async def create_technical_drawing(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Lay out the standard views of a model on the active sheet.

        Args:
            payload (Any): Tool payload carrying the model path and the
                projection angle.

        Returns:
            AdapterResult[dict[str, Any]]: The view names created, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_technical_drawing is not implemented by this adapter",
        )

    async def add_note(self, payload: Any = None) -> AdapterResult[dict[str, Any]]:
        """Place a text note on the active drawing sheet.

        Args:
            payload (Any): Tool payload carrying the note text, its position in
                millimetres and an optional font size in points.

        Returns:
            AdapterResult[dict[str, Any]]: The note's details, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_note is not implemented by this adapter",
        )

    async def list_drawing_views(self) -> AdapterResult[list[str]]:
        """List the views on the active drawing.

        Returns:
            AdapterResult[list[str]]: View names, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_drawing_views is not implemented by this adapter",
        )

    async def auto_center_marks(
        self,
        view_name: str,
        mark_holes: bool = True,
        mark_fillets: bool = False,
        mark_slots: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Auto-insert centre marks on circular features in a drawing view.

        Args:
            view_name (str): Name of a view on the active drawing.
            mark_holes (bool): Mark holes / bores.
            mark_fillets (bool): Mark fillets.
            mark_slots (bool): Mark slots.

        Returns:
            AdapterResult[dict[str, Any]]: The view and before/after centre-mark
            counts, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="auto_center_marks is not implemented by this adapter",
        )

    async def save_body_as_part(
        self, body_name: str, file_path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Extract one solid body from the active multibody part to a new file.

        Args:
            body_name (str): Name of a solid body in the active part.
            file_path (str): Absolute path for the new ``.sldprt``.

        Returns:
            AdapterResult[dict[str, Any]]: The body, the written path, and the
            solid-body names found, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="save_body_as_part is not implemented by this adapter",
        )

    async def check_interference(
        self, params: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Check the active assembly for interfering components.

        Args:
            params (Any): Optional settings; ``coincident``, ``components``.

        Returns:
            AdapterResult[dict[str, Any]]: Interference details, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="check_interference is not implemented by this adapter",
        )

    # Feature Editing
    async def delete_feature(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Delete a named feature or sketch from the active model.

        Args:
            name (str): Feature or sketch name.

        Returns:
            AdapterResult[dict[str, Any]]: What was deleted, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="delete_feature is not implemented by this adapter",
        )

    async def suppress_feature(
        self, name: str, suppress: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Suppress or unsuppress a named feature.

        Args:
            name (str): Feature name.
            suppress (bool): True to suppress, False to unsuppress.

        Returns:
            AdapterResult[dict[str, Any]]: The resulting state, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="suppress_feature is not implemented by this adapter",
        )

    async def rename_feature(
        self, old_name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Rename an existing feature on the feature tree.

        Args:
            old_name (str): Current feature name.
            new_name (str): New feature name.

        Returns:
            AdapterResult[dict[str, Any]]: The old and new names, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="rename_feature is not implemented by this adapter",
        )

    async def undo(self, count: int = 1) -> AdapterResult[dict[str, Any]]:
        """Undo the last operations in the active model.

        Args:
            count (int): Number of steps to undo.

        Returns:
            AdapterResult[dict[str, Any]]: Whether the tree changed, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="undo is not implemented by this adapter",
        )

    async def set_units(self, unit_system: str) -> AdapterResult[dict[str, Any]]:
        """Set the active document's linear unit system.

        Args:
            unit_system (str): One of ``mm``, ``cm``, ``m``, ``in``, ``ft``.

        Returns:
            AdapterResult[dict[str, Any]]: What was applied, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_units is not implemented by this adapter",
        )

    async def get_solidworks_options(self) -> AdapterResult[dict[str, Any]]:
        """Get solidworks options."""
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_solidworks_options is not implemented by this adapter",
        )

    async def set_solidworks_options(
        self, options: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        """Set solidworks options."""
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_solidworks_options is not implemented by this adapter",
        )

    async def list_addins(self) -> AdapterResult[dict[str, Any]]:
        """List addins."""
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_addins is not implemented by this adapter",
        )

    async def set_addin(
        self, clsid: str, loaded: bool | None, load_at_startup: bool | None
    ) -> AdapterResult[dict[str, Any]]:
        """Set addin."""
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_addin is not implemented by this adapter",
        )

    async def clear_selection(self) -> AdapterResult[dict[str, Any]]:
        """Clear the active selection and verify the count."""
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="clear_selection is not implemented by this adapter",
        )

    async def list_unsaved_documents(self) -> AdapterResult[dict[str, Any]]:
        """List modified and never-saved documents."""
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_unsaved_documents is not implemented by this adapter",
        )

    async def get_solidworks_health(self) -> AdapterResult[dict[str, Any]]:
        """Read process and document health."""
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_solidworks_health is not implemented by this adapter",
        )

    async def restart_solidworks(
        self, reopen: bool = True, timeout_seconds: float = 300.0
    ) -> AdapterResult[dict[str, Any]]:
        """Close and restart SolidWorks, then reopen the documents that were open.

        Refused while any document has unsaved changes or was never saved.

        Args:
            reopen: Reopen the documents that had a window (the active one last).
            timeout_seconds: Limit for closing and starting again.

        Returns:
            AdapterResult[dict[str, Any]]: old_pid, new_pid, seconds, reopened
            and failed documents and the active document.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="restart_solidworks is not implemented by this adapter",
        )

    async def list_open_documents(self) -> AdapterResult[list[dict[str, Any]]]:
        """Enumerate every document currently open in SolidWorks.

        Returns:
            AdapterResult[list[dict[str, Any]]]: One entry per open document
            (``title``, ``path``, ``type``, ``is_active``), or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_open_documents is not implemented by this adapter",
        )

    async def activate_document(
        self, title_or_path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Make an already-open document the active one.

        Args:
            title_or_path (str): Title, full path, or file name of an open
                document.

        Returns:
            AdapterResult[dict[str, Any]]: What was activated, or error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="activate_document is not implemented by this adapter",
        )

    @abstractmethod
    async def exit_sketch(self) -> AdapterResult[None]:
        """Exit sketch editing mode.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        pass

    # Analysis Operations
    @abstractmethod
    async def get_mass_properties(self) -> AdapterResult[MassProperties]:
        """Get mass properties of the current model.

        Returns:
            AdapterResult[MassProperties]: The result produced by the operation.
        """
        pass

    async def pack_and_go_assembly(
        self, source_path: str, target_dir: str
    ) -> AdapterResult[dict[str, Any]]:
        """Copy an assembly and every file it uses into one folder.

        Args:
            source_path (str): The saved assembly.
            target_dir (str): The folder to copy into.

        Returns:
            AdapterResult[dict[str, Any]]: The files written, or an error.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="pack_and_go_assembly is not implemented by this adapter",
        )

    # Export Operations
    @abstractmethod
    async def export_image(self, payload: dict) -> AdapterResult[dict]:
        """Export a viewport screenshot (PNG/JPG) of the current model.

        Payload keys: file_path (str): Absolute output path. width (int): Image width in pixels.
        height (int): Image height in pixels. view_orientation (str): One of "isometric",
        "front", "top", "right", "back", "bottom", "left", "dimetric", "trimetric", "current".
        model_path (str): Refused unless it is the active document. A file already at file_path
        is replaced (``replaced_existing``) and kept when no picture is written.

        Args:
            payload (dict): The payload value.

        Returns:
            AdapterResult[dict]: The result produced by the operation.
        """
        pass

    async def print_document(
        self,
        printer: str | None = None,
        sheets: Any = "all",
        copies: int = 1,
        output_file: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Print the active document to an installed printer, without dialogs.

        Returns:
            AdapterResult[dict[str, Any]]: ``printer``, ``sheets``, ``copies``,
            ``output_file`` and, when printed to a file, ``file_size_bytes``,
            ``pages`` and, when a file was replaced, ``replaced_existing``.
        """
        return self._not_implemented("print_document")

    @abstractmethod
    async def export_file(
        self,
        file_path: str,
        format_type: str,
        *,
        selected_only: bool = False,
        stl_options: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, float] | None]:
        """Export the current model to a file.

        Args:
            file_path (str): Path to the target file.
            format_type (str): The format type value.
            selected_only: Keep and require a nonempty selection.
            stl_options: Validated STL settings for export and readback.

        Returns:
            AdapterResult[dict[str, float] | None]: The result produced by the operation.
        """
        pass

    # Dimension Operations
    @abstractmethod
    async def get_dimension(self, name: str) -> AdapterResult[float]:
        """Get the value of a dimension.

        Args:
            name (str): The name value.

        Returns:
            AdapterResult[float]: The value in the unit ``metadata["units"]``
            names: ``mm`` (when absent), ``deg`` or ``count``.
        """
        pass

    @abstractmethod
    async def set_dimension(
        self, name: str, value: float
    ) -> AdapterResult[dict[str, Any]]:
        """Set the value of a dimension.

        Args:
            name (str): The name value.
            value (float): mm for a length, degrees for an angle.

        Returns:
            AdapterResult[dict[str, Any]]: ``old_value``, ``new_value`` and
            ``units``; a value that did not take is an error.
        """
        pass

    # Utility Methods
    def update_metrics(self, operation_time: float, success: bool) -> None:
        """Update adapter metrics.

        Args:
            operation_time (float): The operation time value.
            success (bool): The success value.

        Returns:
            None: None.
        """
        self._metrics["operations_count"] += 1
        if not success:
            self._metrics["errors_count"] += 1

        # Update average response time
        current_avg = self._metrics["average_response_time"]
        count = self._metrics["operations_count"]
        self._metrics["average_response_time"] = (
            current_avg * (count - 1) + operation_time
        ) / count

    def get_metrics(self) -> dict[str, Any]:
        """Get adapter metrics.

        Returns:
            dict[str, Any]: A dictionary containing the resulting values.
        """
        return self._metrics.copy()

    # --- Engineering-data and drawing-documentation methods ---

    async def list_model_dimensions(
        self,
        feature_name: str | None = None,
    ) -> AdapterResult[list[dict[str, Any]]]:
        """List every dimension in the active part or assembly.

        Returns:
            AdapterResult[list[dict[str, Any]]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_model_dimensions is not implemented by this adapter",
        )

    async def measure_entities(
        self,
        entities: list[str],
    ) -> AdapterResult[dict[str, Any]]:
        """Measure one or two selected entities.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="measure_entities is not implemented by this adapter",
        )

    async def get_material(
        self,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Read the material assigned to the active part.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_material is not implemented by this adapter",
        )

    async def add_model_note(
        self,
        text: str,
        position_mm: list[float],
        face_point_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Put a note on the active part's or assembly's 3D model, optionally with a leader to a face.

        Returns:
            AdapterResult[dict[str, Any]]: The note read back (``name``,
            ``text``, ``position_mm``, ``attached_to``, ``leaders``) and the
            model's annotations in ``model``.
        """
        return self._not_implemented("add_model_note")

    async def list_model_annotations(self) -> AdapterResult[dict[str, Any]]:
        """The annotations on the active part's or assembly's 3D model.

        Returns:
            AdapterResult[dict[str, Any]]: ``annotations`` and ``count``.
        """
        return self._not_implemented("list_model_annotations")

    async def delete_model_annotation(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Delete an annotation from the 3D model by name.

        Returns:
            AdapterResult[dict[str, Any]]: ``deleted`` and the annotations left.
        """
        return self._not_implemented("delete_model_annotation")

    async def set_appearance(
        self,
        color: Any,
        scope: str = "part",
        point_mm: list[float] | None = None,
        transparency: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Colour the active part, the body or the face at a point; ``None`` removes a body's or face's.

        Returns:
            AdapterResult[dict[str, Any]]: ``scope``, ``point_mm``, ``color``
            (``#RRGGBB``), ``rgb`` and ``transparency``, read back.
        """
        return self._not_implemented("set_appearance")

    async def set_material(
        self,
        material_name: str,
        database: str | None = None,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Assign a material to the active part.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_material is not implemented by this adapter",
        )

    async def remove_material(
        self, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Take the material off the active part (all configurations by default).

        Returns:
            AdapterResult[dict[str, Any]]: ``removed`` (the material it had),
            ``material`` (``None``) and ``configuration``.
        """
        return self._not_implemented("remove_material")

    async def convert_file_format(
        self,
        source_file: str,
        target_format: str,
        target_file: str | None = None,
        *,
        selected_only: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Convert a SolidWorks file on disk to another format.

        Returns:
            AdapterResult[dict[str, Any]]: ``source_file``, ``target_file``,
            ``format``, ``size_bytes`` and ``was_open``.
        """
        return self._not_implemented("convert_file_format")

    async def batch_export(
        self,
        source_directory: str,
        output_directory: str,
        target_format: str,
        patterns: list[str] | None = None,
        recursive: bool = False,
        *,
        selected_only: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Convert every matching SolidWorks file in a folder to one format.

        Returns:
            AdapterResult[dict[str, Any]]: ``exported``, ``skipped``,
            ``failed`` and ``counts``.
        """
        return self._not_implemented("batch_export")

    async def analyze_geometry(
        self,
        analysis_type: str,
        pull_direction: list[float] | None = None,
        min_draft_deg: float = 1.0,
        min_thickness_mm: float | None = None,
        limit: int = 200,
    ) -> AdapterResult[dict[str, Any]]:
        """Draft or wall-thickness analysis of the active part's faces.

        ``draft`` needs ``pull_direction`` and classes each face by its
        draft range against ``min_draft_deg``; ``thickness`` casts a ray
        inward from each face and flags walls under ``min_thickness_mm``.

        Returns:
            AdapterResult[dict[str, Any]]: ``analysis_type``, ``faces``,
            the summary for the type, ``face_count``, ``analyzed`` and
            ``truncated``.
        """
        return self._not_implemented("analyze_geometry")

    async def get_material_properties(
        self, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """The physical properties of the active part's material, from its library.

        Returns:
            AdapterResult[dict[str, Any]]: ``material``, ``database``,
            ``classification``, ``file``, ``properties``, ``missing`` and
            ``density_read_kg_m3``.
        """
        return self._not_implemented("get_material_properties")

    async def find_appearances(
        self, search: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Search the installed appearance (``.p2m``) library.

        Returns:
            AdapterResult[dict[str, Any]]: ``appearances`` (name, folder, file),
            ``count``, ``total`` and ``truncated``.
        """
        return self._not_implemented("find_appearances")

    async def apply_appearance(
        self, appearance: str, scope: str = "part", point_mm: list[float] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Apply a library appearance to the part, or the body or face through a point.

        Returns:
            AdapterResult[dict[str, Any]]: ``appearance``, ``file``, ``scope``,
            ``target`` and ``appearances`` (read back).
        """
        return self._not_implemented("apply_appearance")

    async def list_appearances(self) -> AdapterResult[dict[str, Any]]:
        """The library appearances the active part carries, with their targets.

        Returns:
            AdapterResult[dict[str, Any]]: ``appearances`` and ``count``.
        """
        return self._not_implemented("list_appearances")

    async def remove_appearance(
        self, appearance: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Remove one library appearance (every target), or all of them.

        Returns:
            AdapterResult[dict[str, Any]]: ``removed`` and ``appearances`` left.
        """
        return self._not_implemented("remove_appearance")

    async def cast_rays(
        self, rays: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """Cast rays (``origin_mm``, ``direction``) at the active part's solid bodies.

        Returns:
            AdapterResult[dict[str, Any]]: ``rays`` (each with ``hits`` nearest
            first, ``starts_inside`` and ``material_mm``) and ``hit_count``.
        """
        return self._not_implemented("cast_rays")

    async def create_material(
        self,
        name: str,
        properties: dict[str, Any] | None = None,
        classification: str | None = None,
        library: str | None = None,
        based_on: str | None = None,
        apply: bool = True,
        replace: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Write a custom material to a server-owned library; assign it by default.

        Returns:
            AdapterResult[dict[str, Any]]: ``material``, ``library``, ``path``,
            ``properties``, ``materials``, ``applied``, ``assigned`` and
            ``density_read_kg_m3``.
        """
        return self._not_implemented("create_material")

    async def delete_material(
        self, name: str, library: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Take a material out of a server-owned library.

        Returns:
            AdapterResult[dict[str, Any]]: ``deleted``, ``library``, ``path``
            and ``materials``.
        """
        return self._not_implemented("delete_material")

    async def list_available_materials(
        self,
        search: str | None = None,
    ) -> AdapterResult[list[dict[str, str]]]:
        """List materials from the configured material libraries.

        Returns:
            AdapterResult[list[dict[str, str]]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_available_materials is not implemented by this adapter",
        )

    async def get_custom_properties(
        self,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Read the custom properties of the active document.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_custom_properties is not implemented by this adapter",
        )

    async def get_cut_list_properties(self) -> AdapterResult[dict[str, Any]]:
        """Read the cut-list properties of the active part, evaluated.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_cut_list_properties is not implemented by this adapter",
        )

    async def set_custom_property(
        self,
        name: str,
        value: str,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Create or overwrite one custom property.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_custom_property is not implemented by this adapter",
        )

    async def export_flat_pattern(
        self,
        file_path: str,
    ) -> AdapterResult[dict[str, Any]]:
        """Export the active sheet-metal part's flat pattern.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="export_flat_pattern is not implemented by this adapter",
        )

    async def create_base_flange(
        self,
        sketch_name: str,
        thickness_mm: float | None = None,
        bend_radius_mm: float | None = None,
        k_factor: float | None = None,
        depth_mm: float | None = None,
        reverse_thickness: bool = False,
        bend_calculation: str = "k_factor",
        bend_allowance_mm: float | None = None,
        bend_deduction_mm: float | None = None,
        bend_table_path: str | None = None,
        gauge_table_path: str | None = None,
        gauge: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a base flange on the active part from a named sketch.

        A closed profile gives a flat plate; an open profile is bent at its
        corners and extruded to ``depth_mm``, which it then needs. Only a
        part with no sheet metal yet is accepted.

        Args:
            sketch_name (str): The profile sketch, e.g. ``"Sketch1"``.
            thickness_mm (float | None): Sheet thickness; leave out with a gauge.
            bend_radius_mm (float | None): Default inside bend radius; with a
                gauge, one of that gauge's radii (default: the table's first).
            k_factor (float | None): K-factor (0-1) for ``k_factor``; default
                the gauge table's, else 0.5.
            depth_mm (float | None): Extrusion depth for an open profile.
            reverse_thickness (bool): Thicken to the other side.
            bend_calculation (str): ``k_factor``, ``bend_allowance``,
                ``bend_deduction`` or ``bend_table``.
            bend_allowance_mm (float | None): Bend allowance, for ``bend_allowance``.
            bend_deduction_mm (float | None): Bend deduction, for ``bend_deduction``.
            bend_table_path (str | None): Bend table file, for ``bend_table``.
            gauge_table_path (str | None): Sheet metal gauge table file.
            gauge (str | None): Gauge in that table, e.g. ``"Gauge 14"``.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``profile``
            (``closed``/``open``), ``volume_mm3`` and ``parameters`` (as
            :meth:`get_sheet_metal_parameters`).
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_base_flange is not implemented by this adapter",
        )

    async def get_sheet_metal_parameters(self) -> AdapterResult[dict[str, Any]]:
        """Read the active part's sheet metal parameters (read-only).

        Returns:
            AdapterResult[dict[str, Any]]: ``thickness_mm``,
            ``bend_radius_mm``, ``bend_allowance_type`` (``k_factor``,
            ``bend_allowance``, ``bend_deduction``, ``bend_table`` or
            ``other``), the value that type uses (``k_factor``,
            ``bend_allowance_mm``, ``bend_deduction_mm`` or
            ``bend_table_path``; the others ``None``), ``gauge_table_path``
            and ``gauge`` (``None`` without a gauge table), ``flattened``
            (``None`` when unreadable) and ``bend_count``. ERROR when the
            part is not sheet metal.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_sheet_metal_parameters is not implemented by this adapter",
        )

    async def set_sheet_metal_bend_parameters(
        self,
        bend_calculation: str,
        k_factor: float | None = None,
        bend_allowance_mm: float | None = None,
        bend_deduction_mm: float | None = None,
        bend_table_path: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Change the active sheet metal part's bend calculation.

        Every existing bend and the part's default take the new calculation,
        so flanges added later use it too. A flattened part is folded first.

        Args:
            bend_calculation (str): ``k_factor``, ``bend_allowance``,
                ``bend_deduction`` or ``bend_table``.
            k_factor (float | None): K-factor (0-1); default 0.5.
            bend_allowance_mm (float | None): Bend allowance.
            bend_deduction_mm (float | None): Bend deduction.
            bend_table_path (str | None): Bend table file.

        Returns:
            AdapterResult[dict[str, Any]]: ``bends_changed``,
            ``folded_first`` and ``parameters`` (as
            :meth:`get_sheet_metal_parameters`).
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_sheet_metal_bend_parameters is not implemented by this adapter",
        )

    async def set_sheet_metal_flat(self, flat: bool) -> AdapterResult[dict[str, Any]]:
        """Flatten (``flat=True``) or fold the active sheet metal part.

        Asking for the state the part is in changes nothing.

        Args:
            flat (bool): True to flatten, False to fold.

        Returns:
            AdapterResult[dict[str, Any]]: ``flattened``, ``changed`` and
            ``volume_mm3``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_sheet_metal_flat is not implemented by this adapter",
        )

    async def add_edge_flange(
        self,
        edge_points_mm: list[list[float]],
        length_mm: float,
        angle_deg: float = 90.0,
        length_reference: str = "outer_virtual_sharp",
        position: str = "material_inside",
        bend_radius_mm: float | None = None,
        one_feature: bool = False,
        gap_mm: float | None = None,
        trim_side_bends: bool | None = None,
        start_offset_mm: float | None = None,
        end_offset_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add an edge flange on each straight edge named by a point (mm).

        Args:
            edge_points_mm (list[list[float]]): ``[x, y, z]`` on each edge.
            length_mm (float): Flange length.
            angle_deg (float): Flange angle; 90 by default.
            length_reference (str): ``outer_virtual_sharp`` (default),
                ``inner_virtual_sharp`` or ``tangent_bend``.
            position (str): ``material_inside`` (default),
                ``material_outside`` or ``bend_outside``.
            bend_radius_mm (float | None): Override the part's bend radius.
            one_feature (bool): Put every edge in one edge flange feature, so
                SOLIDWORKS mitres the corners where the flanges meet; the
                default builds one feature per edge.
            gap_mm (float | None): Corner gap between flanges of one feature;
                SOLIDWORKS' default when ``None``.
            trim_side_bends (bool | None): Turn "Trim side bends" on or off;
                SOLIDWORKS' default when ``None``.
            start_offset_mm (float | None): Stop each flange this far from its
                edge's start: the end with the lower coordinate along the edge.
                Separate flanges only (not with ``one_feature`` on several
                edges).
            end_offset_mm (float | None): Stop each flange this far from its
                edge's other end.

        Returns:
            AdapterResult[dict[str, Any]]: ``features``,
            ``volume_before_mm3``, ``volume_after_mm3``, ``bend_count`` and
            ``folded_first`` (the part was flat and was folded first); with
            offsets also ``start_offset_mm``, ``end_offset_mm`` and
            ``profiles`` (per flange: ``edge_mm``, ``edge_length_mm``,
            ``profile_mm``).
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_edge_flange is not implemented by this adapter",
        )

    async def add_hem(
        self,
        edge_points_mm: list[list[float]],
        hem_type: str = "closed",
        position: str = "inside",
        length_mm: float = 0.0,
        gap_mm: float = 0.0,
        angle_deg: float = 0.0,
        radius_mm: float = 0.0,
        inset_start_mm: float = 0.0,
        inset_end_mm: float = 0.0,
        miter_gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a hem on the straight edges named by points (mm).

        With an inset the hem stops short of its edge's ends: the edge's end
        face is split at each inset with a split line and the hem built on the
        middle edge (``width_route`` ``split_line``; SOLIDWORKS' hem has no
        offsets of its own).

        Args:
            edge_points_mm (list[list[float]]): ``[x, y, z]`` on each edge.
            hem_type (str): ``open``, ``closed`` (default), ``tear_drop`` or
                ``rolled``.
            position (str): ``inside`` (default) or ``outside``.
            length_mm (float): Length (open and closed hems).
            gap_mm (float): Gap (open hem).
            angle_deg (float): Angle (tear drop and rolled hems).
            radius_mm (float): Radius (tear drop and rolled hems).
            inset_start_mm (float): Gap between the hem and the edge's start:
                its end with the lower coordinate along the edge.
            inset_end_mm (float): Gap between the hem and the edge's other end.
            miter_gap_mm (float): Gap where hems on adjacent edges meet.

        Returns:
            AdapterResult[dict[str, Any]]: As :meth:`add_edge_flange`, plus
            ``width_route``, ``miter_gap_mm`` and, with an inset,
            ``inset_start_mm``, ``inset_end_mm`` and ``hem_edges_mm`` (each
            hemmed edge's ends, start first).
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_hem is not implemented by this adapter",
        )

    async def add_miter_flange(
        self,
        edge_points_mm: list[list[float]],
        profile_mm: list[list[float]],
        gap_mm: float = 0.1,
        trim_side_bends: bool = False,
        position: str = "material_inside",
        bend_radius_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add one miter flange along a chain of edges, bends included.

        The profile line is sketched on a plane perpendicular to the first
        edge, through the end of that edge where the profile starts; the
        flange runs along every edge given, with ``gap_mm`` at the corners.

        Args:
            edge_points_mm (list[list[float]]): ``[x, y, z]`` on each edge of
                the chain, in order, the first one where the profile starts.
            profile_mm (list[list[float]]): Start (an end of the first edge)
                and end of the profile line; its length is the flange length.
            gap_mm (float): Rip gap at the corners.
            trim_side_bends (bool): Turn "Trim side bends" on.
            position (str): ``material_inside`` (default),
                ``material_outside`` or ``bend_outside``.
            bend_radius_mm (float | None): Override the part's bend radius.

        Returns:
            AdapterResult[dict[str, Any]]: As :meth:`add_edge_flange`.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_miter_flange is not implemented by this adapter",
        )

    async def add_closed_corner(
        self,
        face_points_mm: list[list[float]],
        corner_type: str = "overlap",
        gap_mm: float = 0.1,
        overlap_ratio: float | None = None,
        open_bend_region: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Close sheet metal corners by extending the flange end faces named.

        Args:
            face_points_mm (list[list[float]]): ``[x, y, z]`` on each flange
                end face to extend; the flanges must be separate features.
            corner_type (str): ``overlap`` (default, as SOLIDWORKS), ``underlap`` or
                ``butt`` (which also trims the other flange).
            gap_mm (float): Gap between the closed faces.
            overlap_ratio (float | None): Overlap/underlap ratio, ``(0, 1]``;
                overlap and underlap corners only.
            open_bend_region (bool): Leave the bend region open.

        Returns:
            AdapterResult[dict[str, Any]]: As :meth:`add_edge_flange`, plus
            ``faces`` and the corner's ``corner_type``, ``gap_mm``,
            ``overlap_ratio`` and ``open_bend_region`` read back.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_closed_corner is not implemented by this adapter",
        )

    async def add_sketched_bend(
        self,
        face_point_mm: list[float],
        line_mm: list[list[float]],
        fixed_point_mm: list[float],
        angle_deg: float = 90.0,
        position: str = "bend_centerline",
        bend_radius_mm: float | None = None,
        flip_direction: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Bend a face of a sheet metal part along a line (Sketched Bend).

        Args:
            face_point_mm (list[float]): ``[x, y, z]`` on the flat face to bend.
            line_mm (list[list[float]]): Start and end of the bend line, on
                that face, in model mm.
            fixed_point_mm (list[float]): A point on the same face, on the
                side that stays put.
            angle_deg (float): Bend angle.
            position (str): ``bend_centerline`` (default), ``material_inside``,
                ``material_outside`` or ``bend_outside``.
            bend_radius_mm (float | None): Override the part's bend radius.
            flip_direction (bool): Bend away from the side the face looks at.

        Returns:
            AdapterResult[dict[str, Any]]: As :meth:`add_edge_flange`.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_sketched_bend is not implemented by this adapter",
        )

    async def add_jog(
        self,
        face_point_mm: list[float],
        line_mm: list[list[float]],
        fixed_point_mm: list[float],
        offset_mm: float,
        offset_reference: str = "outside",
        position: str = "material_inside",
        angle_deg: float = 90.0,
        bend_radius_mm: float | None = None,
        flip_direction: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Jog a face of a sheet metal part along a line: two opposite bends.

        Built as two sketched bends (``InsertSheetMetalJog`` builds nothing
        through the API); the second line is placed so the offset comes out
        as asked.

        Args:
            face_point_mm (list[float]): ``[x, y, z]`` on the flat face to jog.
            line_mm (list[list[float]]): The first bend line, on that face.
            fixed_point_mm (list[float]): A point on the side that stays put.
            offset_mm (float): Jog height.
            offset_reference (str): ``outside`` (default), ``inside`` or
                ``overall``: the faces the offset is measured between.
            position (str): As :meth:`add_sketched_bend`; default
                ``material_inside``.
            angle_deg (float): Jog angle, at most 90.
            bend_radius_mm (float | None): Override the part's bend radius.
            flip_direction (bool): Jog away from the side the face looks at.

        Returns:
            AdapterResult[dict[str, Any]]: As :meth:`add_edge_flange`, plus
            ``route``, ``line_spacing_mm`` and ``second_line_mm``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_jog is not implemented by this adapter",
        )

    # ------------------------------------------------------------------
    # Weldments
    # ------------------------------------------------------------------

    async def create_3d_sketch(self) -> AdapterResult[str]:
        """Open a 3D sketch on the active part.

        ``exit_sketch`` closes it. Lines go in with :meth:`add_3d_line`.

        Returns:
            AdapterResult[str]: The sketch name, e.g. ``"3DSketch1"``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_3d_sketch is not implemented by this adapter",
        )

    async def add_3d_line(
        self, start_mm: list[float], end_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Add a line between two points in space to the open 3D sketch.

        Args:
            start_mm (list[float]): ``[x, y, z]`` of the start, mm.
            end_mm (list[float]): ``[x, y, z]`` of the end, mm.

        Returns:
            AdapterResult[dict[str, Any]]: ``entity_id``, ``segment_name``
            (SOLIDWORKS' name, e.g. ``"Line1"``, which
            :meth:`add_structural_member` takes), ``sketch`` and ``length_mm``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_3d_line is not implemented by this adapter",
        )

    async def list_weldment_profiles(
        self, standard: str | None = None, profile_type: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """List the weldment profile library: standards, types and sizes.

        Args:
            standard (str | None): Keep only this standard (sizes are read
                only when a standard is given).
            profile_type (str | None): Keep only this profile type.

        Returns:
            AdapterResult[dict[str, Any]]: ``library`` (the folder) and
            ``standards``, each with ``name`` and ``types`` (``name``,
            ``path``, ``layout``, ``sizes``).
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_weldment_profiles is not implemented by this adapter",
        )

    async def add_structural_member(
        self,
        sketch_name: str,
        standard: str,
        profile_type: str,
        size: str | None,
        groups: list[dict[str, Any]],
        pierce_point: Any = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build structural members along segments of a sketch.

        The Weldment feature is added first when the part has none.
        ``pierce_point`` (``center`` by default, a named point of the
        profile outline such as ``bottom_mid``, or ``[u, v]`` mm in the
        profile sketch) is where the path runs through the profile; it
        applies to the whole member feature. The payload's
        ``pierce_point_mm`` is that point (``None`` for the centre).

        Args:
            sketch_name (str): The 2D or 3D sketch holding the path segments.
            standard (str): Profile standard folder, e.g. ``"ansi inch"``.
            profile_type (str): Profile type, e.g. ``"square tube"``.
            size (str | None): Size, e.g. ``"2 x 2 x 0.25"``; ``None`` for a
                profile with one size.
            groups (list[dict[str, Any]]): Each with ``segments`` (names) and
                optional ``corner_treatment`` (``none``/``miter``),
                ``gap_within_group_mm``, ``gap_other_groups_mm`` and
                ``rotation_deg``.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``weldment_added``,
            ``profile_path``, ``size``, ``groups``, ``body_count``,
            ``volume_mm3`` and ``members`` (cut list folder, quantity,
            length).
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_structural_member is not implemented by this adapter",
        )

    async def trim_extend_members(
        self,
        corner_type: str,
        trim_points_mm: list[list[float]],
        boundary_points_mm: list[list[float]],
        boundary: str = "bodies",
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Trim weldment members against other members or a face (Trim/Extend).

        Args:
            corner_type (str): ``end_miter``, ``end_butt1`` or ``end_butt2``
                (``end_trim`` is refused: use :meth:`trim_members_to_plane`).
            trim_points_mm (list[list[float]]): A point (mm) on a face of each
                member to trim.
            boundary_points_mm (list[list[float]]): A point on each boundary
                member, or on the boundary face.
            boundary (str): ``bodies`` or ``face``.
            gap_mm (float): Weld gap at a miter or butt corner.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``corner_type``,
            ``volume_before_mm3``, ``volume_mm3``, ``body_count`` and
            ``members``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="trim_extend_members is not implemented by this adapter",
        )

    async def add_end_cap(
        self,
        face_point_mm: list[float],
        thickness_mm: float,
        direction: str = "outward",
        offset_mm: float | None = None,
        thickness_ratio: float = 0.5,
        chamfer_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Close a weldment member's open end with an end cap.

        Args:
            face_point_mm (list[float]): A point (mm) on the member's end face.
            thickness_mm (float): Cap thickness.
            direction (str): ``outward`` (beyond the end) or ``inward``.
            offset_mm (float | None): Inset from the member's outer edges;
                ``None`` insets by ``thickness_ratio`` x the wall.
            thickness_ratio (float): Inset as a fraction of the wall.
            chamfer_mm (float | None): Chamfer on the cap's corners.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``direction``,
            ``volume_before_mm3``, ``volume_mm3`` and ``body_count``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_end_cap is not implemented by this adapter",
        )

    async def add_gusset(
        self,
        face_points_mm: list[list[float]],
        leg1_mm: float,
        leg2_mm: float,
        thickness_mm: float,
        profile: str = "triangular",
        polygon_edge_mm: float | None = None,
        thickness_side: str = "both",
        location: str = "mid",
    ) -> AdapterResult[dict[str, Any]]:
        """Add a gusset between two flat faces of weldment members.

        Args:
            face_points_mm (list[list[float]]): A point (mm) on each face.
            leg1_mm (float): Leg along the first face.
            leg2_mm (float): Leg along the second face.
            thickness_mm (float): Gusset thickness.
            profile (str): ``triangular`` or ``polygonal``.
            polygon_edge_mm (float | None): A polygonal gusset's third side.
            thickness_side (str): ``both``, ``side1`` or ``side2``.
            location (str): ``mid``, ``start`` or ``end`` of the faces'
                shared edge.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``profile``,
            ``volume_before_mm3``, ``volume_mm3`` and ``body_count``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_gusset is not implemented by this adapter",
        )

    async def get_structural_member(
        self, feature_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Read a structural member feature's profile and groups.

        Args:
            feature_name (str): The member feature, as add_structural_member
                named it.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``profile_path``,
            ``standard``, ``profile_type``, ``size`` and ``groups`` (each with
            ``group``, ``segments``, ``corner_treatment``,
            ``gap_within_group_mm``, ``gap_other_groups_mm``,
            ``rotation_deg``).
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_structural_member is not implemented by this adapter",
        )

    async def edit_structural_member(
        self,
        feature_name: str,
        size: str | None = None,
        standard: str | None = None,
        profile_type: str | None = None,
        groups: list[dict[str, Any]] | None = None,
        pierce_point: Any = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Change a structural member's profile, size and group settings.

        Args:
            feature_name (str): The member feature.
            size (str | None): New size; alone, it keeps the profile type.
            standard (str | None): New profile standard (with profile_type).
            profile_type (str | None): New profile type (with standard).
            groups (list[dict[str, Any]] | None): Changes per ``group``
                (1-based): ``corner_treatment``, ``gap_within_group_mm``,
                ``gap_other_groups_mm``, ``rotation_deg``.
            pierce_point (Any): New pierce point, as for
                :meth:`add_structural_member`.

        Returns:
            AdapterResult[dict[str, Any]]: As :meth:`get_structural_member`,
            plus ``renamed_from`` (SOLIDWORKS renames the feature after its
            profile), ``body_count``, ``volume_mm3`` and ``members``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="edit_structural_member is not implemented by this adapter",
        )

    async def create_weldment_profile(
        self,
        sketch_name: str,
        standard: str,
        profile_type: str,
        size: str,
        description: str | None = None,
        overwrite: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Save the active part's 2D sketch as a weldment profile in the library.

        Args:
            sketch_name (str): The closed profile sketch; the origin becomes
                the member's pierce point.
            standard (str): Library standard folder (created if new).
            profile_type (str): Profile type folder (created if new).
            size (str): The size, the file name.
            description (str | None): Cut list DESCRIPTION; default
                "<PROFILE_TYPE> <SIZE>".
            overwrite (bool): Replace an existing size.

        Returns:
            AdapterResult[dict[str, Any]]: ``path``, ``standard``,
            ``profile_type``, ``size``, ``description`` and
            ``profile_document_closed``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_weldment_profile is not implemented by this adapter",
        )

    async def manage_cut_list(
        self,
        folder: str | None = None,
        rename_to: str | None = None,
        properties: dict[str, str] | None = None,
        exclude: bool | None = None,
        automatic: bool | None = None,
        automatic_update: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Update the active part's cut list and change its settings or one folder.

        Args:
            folder (str | None): The folder to change, by name.
            rename_to (str | None): Its new name.
            properties (dict[str, str] | None): Text properties to set on it.
            exclude (bool | None): Leave it out of the drawing's cut list.
            automatic (bool | None): Automatic cut list on or off.
            automatic_update (bool | None): Automatic update on or off.

        Returns:
            AdapterResult[dict[str, Any]]: ``automatic``,
            ``automatic_update``, ``updated``, ``changes``, ``folder`` and
            ``folders``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="manage_cut_list is not implemented by this adapter",
        )

    async def insert_weldment_cut_list(
        self,
        view_name: str,
        template_path: str | None = None,
        x_mm: float | None = None,
        y_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Insert the weldment cut list table for a view on the active drawing.

        Args:
            view_name (str): A view of a weldment part.
            template_path (str | None): A ``.sldwldtbt`` table template.
            x_mm (float | None): Optional table position on the sheet.
            y_mm (float | None): Optional table position on the sheet.

        Returns:
            AdapterResult[dict[str, Any]]: ``view``, ``template``,
            ``row_count``, ``columns``, ``rows``, ``table_box_mm`` and
            ``moved_onto_sheet``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="insert_weldment_cut_list is not implemented by this adapter",
        )

    async def add_3d_arc(
        self,
        start_mm: list[float],
        through_mm: list[float],
        end_mm: list[float],
    ) -> AdapterResult[dict[str, Any]]:
        """Add a circular arc through three points to the open 3D sketch.

        Args:
            start_mm (list[float]): The arc's start, mm.
            through_mm (list[float]): A point on the arc between its ends, mm.
            end_mm (list[float]): The arc's end, mm.

        Returns:
            AdapterResult[dict[str, Any]]: ``entity_id``, ``segment_name`` (e.g.
            ``"Arc1"``), ``sketch``, ``length_mm``, ``radius_mm`` and
            ``center_mm``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_3d_arc is not implemented by this adapter",
        )

    async def get_sketch_lengths(
        self,
        sketch_name: str,
    ) -> AdapterResult[dict[str, Any]]:
        """Read every segment's length in a sketch, and the totals.

        Args:
            sketch_name (str): The sketch, e.g. ``"3DSketch1"``.

        Returns:
            AdapterResult[dict[str, Any]]: ``sketch``, ``segments`` (``name``,
            ``type``, ``length_mm``, ``construction``), ``segment_count``,
            ``total_length_mm`` and ``total_without_construction_mm``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_sketch_lengths is not implemented by this adapter",
        )

    async def trim_members_to_plane(
        self,
        member_points_mm: list[list[float]],
        face_point_mm: list[float] | None = None,
        point_mm: list[float] | None = None,
        normal: list[float] | None = None,
        extend: bool = False,
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Cut weldment members flat at a plane (a member face, or a point and normal).

        Args:
            member_points_mm (list[list[float]]): A point on a face of each
                member to cut.
            face_point_mm (list[float] | None): A point on a flat member face
                whose plane cuts; the side the face looks toward is kept.
            point_mm (list[float] | None): A point on the cutting plane.
            normal (list[float] | None): The plane's normal, toward the side
                to keep.
            extend (bool): Lengthen each member first so its end passes the
                plane (a T-joint End Trim with no notches).
            gap_mm (float): Cut this far from the plane, on the kept side.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``plane``,
            ``plane_point_mm``, ``kept_side_normal``, ``gap_mm``,
            ``extended``, ``members_cut``, ``volume_before_mm3``,
            ``volume_mm3``, ``body_count`` and ``members``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="trim_members_to_plane is not implemented by this adapter",
        )

    async def miter_corner(
        self,
        sketch_name: str,
        segments: list[str],
        gap_mm: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Join two or more members meeting at a sketch point in one mitred corner.

        Args:
            sketch_name (str): The path sketch.
            segments (list[str]): The straight segments that meet at the
                corner.
            gap_mm (float): The gap between each pair of mitred faces; each
                is set back half of it from the bisecting plane.

        Returns:
            AdapterResult[dict[str, Any]]: ``corner_mm``, ``corner_members``
            (``segment``, ``volume_before_mm3``, ``volume_mm3``), ``gap_mm``,
            ``squared_off`` (members whose angled end was squared first),
            ``features``, ``volume_before_mm3``, ``volume_mm3``,
            ``body_count`` and ``members``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="miter_corner is not implemented by this adapter",
        )

    async def get_component_mass_properties(
        self, components: list[str] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mass, volume, density and centre of mass of each assembly component.

        Returns:
            AdapterResult[dict[str, Any]]: ``components`` (each with
            ``share_pct`` of the assembly), ``listed_mass_kg`` and
            ``assembly_mass_kg``.
        """
        return self._not_implemented("get_component_mass_properties")

    async def override_mass_properties(
        self,
        mass_kg: float | None = None,
        center_of_mass_mm: list[float] | None = None,
        clear: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Override the mass and/or centre of mass of the active configuration.

        ``clear`` removes both overrides. The values are read back.

        Returns:
            AdapterResult[dict[str, Any]]: ``cleared``, ``before`` and ``after``
            (each with ``mass_kg``, ``center_of_mass_mm``, ``volume_mm3``,
            ``mass_overridden`` and ``center_of_mass_overridden``).
        """
        return self._not_implemented("override_mass_properties")

    async def add_bounding_box(
        self,
        plane: str | None = None,
        include_hidden_bodies: bool = False,
        include_surfaces: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a bounding box reference feature to the active part.

        The best fit when ``plane`` is left out, else fitted to that plane.

        Returns:
            AdapterResult[dict[str, Any]]: ``name``, ``fit``, ``length_mm``,
            ``width_mm``, ``thickness_mm`` and ``volume_mm3``.
        """
        return self._not_implemented("add_bounding_box")

    async def set_model_section(
        self, plane: str, offset_mm: float = 0.0, reverse: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Cut the active part or assembly on screen with a plane.

        The model is not changed; pictures show the cut.

        Returns:
            AdapterResult[dict[str, Any]]: ``section`` (``plane``,
            ``offset_mm``, ``reverse``) and ``replaced`` (the earlier one).
        """
        return self._not_implemented("set_model_section")

    async def clear_model_section(self) -> AdapterResult[dict[str, Any]]:
        """Take the on-screen section cut off.

        Returns:
            AdapterResult[dict[str, Any]]: ``removed`` (the section, or None).
        """
        return self._not_implemented("clear_model_section")

    async def set_view(
        self,
        orientation: str | None = None,
        zoom_to_fit: bool = True,
        display_mode: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Turn, zoom and draw the active part or assembly on screen.

        Args:
            orientation: A standard view (front ... trimetric); None keeps it.
            zoom_to_fit: Zoom so the whole model fills the window.
            display_mode: wireframe, hidden_lines_removed,
                hidden_lines_visible, shaded or shaded_with_edges; None
                keeps it.

        Returns:
            AdapterResult[dict[str, Any]]: As ``get_view``, plus ``before``
            and ``zoomed_to_fit``.
        """
        return self._not_implemented("set_view")

    async def get_view(self) -> AdapterResult[dict[str, Any]]:
        """Read the on-screen view of the active part or assembly.

        Returns:
            AdapterResult[dict[str, Any]]: ``orientation`` (a standard view or
            "custom"), ``toward_viewer``, ``scale`` and ``display_mode``.
        """
        return self._not_implemented("get_view")

    async def get_body_mass_properties(
        self,
        body_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Measure the mass, volume and centre of mass of chosen bodies (or all).

        Args:
            body_points_mm (list[list[float]] | None): A point on a face of each
                body; every solid body when omitted.

        Returns:
            AdapterResult[dict[str, Any]]: ``bodies`` (``name``, ``mass_kg``,
            ``mass_g``, ``volume_mm3``, ``center_of_mass_mm``) and ``total``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_body_mass_properties is not implemented by this adapter",
        )

    async def create_extruded_surface(
        self,
        sketch_name: str,
        depth_mm: float,
        end_condition: str = "blind",
        reverse: bool = False,
        depth2_mm: float | None = None,
        cap_ends: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Extrude a sketch (open or closed) as a surface.

        Args:
            sketch_name (str): see the ``create_extruded_surface`` tool.
            depth_mm (float): see the ``create_extruded_surface`` tool.
            end_condition (str): see the ``create_extruded_surface`` tool.
            reverse (bool): see the ``create_extruded_surface`` tool.
            depth2_mm (float | None): see the ``create_extruded_surface`` tool.
            cap_ends (bool): see the ``create_extruded_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_extruded_surface is not implemented by this adapter",
        )

    async def create_revolved_surface(
        self,
        sketch_name: str,
        angle_deg: float = 360.0,
        reverse: bool = False,
        mid_plane: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Revolve a sketch about its centerline as a surface.

        Args:
            sketch_name (str): see the ``create_revolved_surface`` tool.
            angle_deg (float): see the ``create_revolved_surface`` tool.
            reverse (bool): see the ``create_revolved_surface`` tool.
            mid_plane (bool): see the ``create_revolved_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_revolved_surface is not implemented by this adapter",
        )

    async def create_planar_surface(
        self,
        sketch_name: str | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Fill a closed sketch, or a closed flat loop of edges, with a planar surface.

        Args:
            sketch_name (str | None): see the ``create_planar_surface`` tool.
            edge_points_mm (list[list[float]] | None): see the ``create_planar_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_planar_surface is not implemented by this adapter",
        )

    async def create_lofted_surface(
        self,
        profiles: list[str],
        guide_curves: list[str] | None = None,
        closed: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Loft a surface through two or more profiles, in order.

        Args:
            profiles (list[str]): see the ``create_lofted_surface`` tool.
            guide_curves (list[str] | None): see the ``create_lofted_surface`` tool.
            closed (bool): see the ``create_lofted_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_lofted_surface is not implemented by this adapter",
        )

    async def create_boundary_boss(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a boundary boss between curves in one or two directions.

        Args:
            direction1 (list[str | list[float]]): see the ``create_boundary_boss`` tool.
            direction2 (list[str | list[float]] | None): see the ``create_boundary_boss`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies``, ``solid_bodies`` and ``volume_change_mm3``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_boundary_boss is not implemented by this adapter",
        )

    async def create_boundary_cut(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a boundary cut between curves in one or two directions.

        Args:
            direction1 (list[str | list[float]]): see the ``create_boundary_cut`` tool.
            direction2 (list[str | list[float]] | None): see the ``create_boundary_cut`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies``, ``solid_bodies`` and ``volume_change_mm3``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_boundary_cut is not implemented by this adapter",
        )

    async def create_boundary_surface(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
        end_conditions: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a boundary surface between curves in one or two directions.

        Args:
            direction1 (list[str | list[float]]): see the ``create_boundary_surface`` tool.
            direction2 (list[str | list[float]] | None): see the ``create_boundary_surface`` tool.
            end_conditions (list[str] | None): see the ``create_boundary_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_boundary_surface is not implemented by this adapter",
        )

    async def create_curve_through_points(
        self,
        points_mm: list[list[float]],
        closed: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a Curve Through XYZ Points.

        Args:
            points_mm (list[list[float]]): see the ``create_curve_through_points`` tool.
            closed (bool): see the ``create_curve_through_points`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_curve_through_points is not implemented by this adapter",
        )

    async def create_projected_curve(
        self,
        sketch_name: str,
        onto_sketch: str | None = None,
        face_points_mm: list[list[float]] | None = None,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Project a sketch onto another sketch, or onto faces picked by points.

        Args:
            sketch_name (str): see the ``create_projected_curve`` tool.
            onto_sketch (str | None): see the ``create_projected_curve`` tool.
            face_points_mm (list[list[float]] | None): see the ``create_projected_curve`` tool.
            reverse (bool): see the ``create_projected_curve`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_projected_curve is not implemented by this adapter",
        )

    async def create_composite_curve(
        self,
        sketch_names: list[str] | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Join connected sketch segments and edges into one composite curve.

        Args:
            sketch_names (list[str] | None): see the ``create_composite_curve`` tool.
            edge_points_mm (list[list[float]] | None): see the ``create_composite_curve`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_composite_curve is not implemented by this adapter",
        )

    async def create_helix(
        self,
        sketch_name: str,
        defined_by: str = "pitch_and_revolutions",
        height_mm: float | None = None,
        pitch_mm: float | None = None,
        revolutions: float | None = None,
        clockwise: bool = False,
        reverse: bool = False,
        start_angle_deg: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a helix on a sketch that holds one circle.

        Args:
            sketch_name (str): see the ``create_helix`` tool.
            defined_by (str): see the ``create_helix`` tool.
            height_mm (float | None): see the ``create_helix`` tool.
            pitch_mm (float | None): see the ``create_helix`` tool.
            revolutions (float | None): see the ``create_helix`` tool.
            clockwise (bool): see the ``create_helix`` tool.
            reverse (bool): see the ``create_helix`` tool.
            start_angle_deg (float): see the ``create_helix`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_helix is not implemented by this adapter",
        )

    async def list_surface_bodies(
        self,
    ) -> AdapterResult[dict[str, Any]]:
        """List the active part's surface bodies.

        Returns:
            AdapterResult[dict[str, Any]]: ``surface_bodies`` (``name``,
            ``face_count``, ``area_mm2``, ``edge_count``,
            ``open_edge_count``, ``closed``), ``count``,
            ``total_area_mm2`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_surface_bodies is not implemented by this adapter",
        )

    async def knit_surfaces(
        self,
        surface_names: list[str],
        create_solid: bool = False,
        merge_entities: bool = True,
        gap_tolerance_mm: float = 0.0025,
    ) -> AdapterResult[dict[str, Any]]:
        """Knit surface bodies into one, or into a solid when they close a volume.

        Args:
            surface_names (list[str]): see the ``knit_surfaces`` tool.
            create_solid (bool): see the ``knit_surfaces`` tool.
            merge_entities (bool): see the ``knit_surfaces`` tool.
            gap_tolerance_mm (float): see the ``knit_surfaces`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="knit_surfaces is not implemented by this adapter",
        )

    async def create_filled_surface(
        self,
        edge_points_mm: list[list[float]],
        curvature_control: str = "contact",
        optimize_surface: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Patch a closed loop of edges with a filled surface.

        Args:
            edge_points_mm (list[list[float]]): see the ``create_filled_surface`` tool.
            curvature_control (str): see the ``create_filled_surface`` tool.
            optimize_surface (bool): see the ``create_filled_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_filled_surface is not implemented by this adapter",
        )

    async def thicken_surface(
        self,
        surface_name: str,
        thickness_mm: float,
        side: str = "side1",
        fill_volume: bool = False,
        merge_result: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Thicken a surface body into a solid, or fill a closed one's volume.

        Args:
            surface_name (str): see the ``thicken_surface`` tool.
            thickness_mm (float): see the ``thicken_surface`` tool.
            side (str): see the ``thicken_surface`` tool.
            fill_volume (bool): see the ``thicken_surface`` tool.
            merge_result (bool): see the ``thicken_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="thicken_surface is not implemented by this adapter",
        )

    async def trim_surface(
        self,
        pieces_mm: list[list[float]],
        trim_tool: str | None = None,
        mutual_surfaces: list[str] | None = None,
        keep_pieces: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Trim surfaces with a tool, or against each other, keeping or removing picked pieces.

        Args:
            pieces_mm (list[list[float]]): see the ``trim_surface`` tool.
            trim_tool (str | None): see the ``trim_surface`` tool.
            mutual_surfaces (list[str] | None): see the ``trim_surface`` tool.
            keep_pieces (bool): see the ``trim_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="trim_surface is not implemented by this adapter",
        )

    async def untrim_surface(
        self,
        face_point_mm: list[float],
        edges: str = "all",
        distance_pct: float = 0.0,
        merge_result: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Untrim a surface face: close its holes and extend its outer edges.

        Args:
            face_point_mm (list[float]): see the ``untrim_surface`` tool.
            edges (str): see the ``untrim_surface`` tool.
            distance_pct (float): see the ``untrim_surface`` tool.
            merge_result (bool): see the ``untrim_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="untrim_surface is not implemented by this adapter",
        )

    async def extend_surface(
        self,
        distance_mm: float,
        edge_points_mm: list[list[float]] | None = None,
        face_point_mm: list[float] | None = None,
        extend_type: str = "same_surface",
    ) -> AdapterResult[dict[str, Any]]:
        """Extend a surface's edges, or every edge of a face, by a distance.

        Args:
            distance_mm (float): see the ``extend_surface`` tool.
            edge_points_mm (list[list[float]] | None): see the ``extend_surface`` tool.
            face_point_mm (list[float] | None): see the ``extend_surface`` tool.
            extend_type (str): see the ``extend_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="extend_surface is not implemented by this adapter",
        )

    async def offset_surface(
        self,
        face_points_mm: list[list[float]],
        distance_mm: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Offset faces into a new surface body.

        Args:
            face_points_mm (list[list[float]]): see the ``offset_surface`` tool.
            distance_mm (float): see the ``offset_surface`` tool.
            reverse (bool): see the ``offset_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="offset_surface is not implemented by this adapter",
        )

    async def move_face(
        self,
        face_points_mm: list[list[float]],
        move_type: str = "offset",
        distance_mm: float | None = None,
        translate_mm: list[float] | None = None,
        origin_mm: list[float] | None = None,
        angles_deg: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Offset, translate or rotate faces of a solid or surface body.

        Args:
            face_points_mm (list[list[float]]): see the ``move_face`` tool.
            move_type (str): see the ``move_face`` tool.
            distance_mm (float | None): see the ``move_face`` tool.
            translate_mm (list[float] | None): see the ``move_face`` tool.
            origin_mm (list[float] | None): see the ``move_face`` tool.
            angles_deg (list[float] | None): see the ``move_face`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="move_face is not implemented by this adapter",
        )

    async def delete_face(
        self,
        face_points_mm: list[list[float]],
        mode: str = "delete",
    ) -> AdapterResult[dict[str, Any]]:
        """Delete faces, or delete and patch / fill the gap.

        Args:
            face_points_mm (list[list[float]]): see the ``delete_face`` tool.
            mode (str): see the ``delete_face`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="delete_face is not implemented by this adapter",
        )

    async def cut_with_surface(
        self,
        surface_name: str,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Cut the solid bodies with a surface body or plane.

        Args:
            surface_name (str): see the ``cut_with_surface`` tool.
            flip (bool): see the ``cut_with_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="cut_with_surface is not implemented by this adapter",
        )

    async def create_swept_surface(
        self,
        profile: str,
        path: str,
        guide_curves: list[str] | None = None,
        guide_edge_points_mm: list[list[float]] | None = None,
        orientation: str = "follow_path",
    ) -> AdapterResult[dict[str, Any]]:
        """Sweep a profile sketch along a path as a surface, optionally along guides.

        Args:
            profile (str): see the ``create_swept_surface`` tool.
            path (str): see the ``create_swept_surface`` tool.
            guide_curves (list[str] | None): see the ``create_swept_surface`` tool.
            guide_edge_points_mm (list[list[float]] | None): see the ``create_swept_surface`` tool.
            orientation (str): see the ``create_swept_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_swept_surface is not implemented by this adapter",
        )

    async def add_surface_fillet(
        self,
        radius_mm: float,
        edge_points_mm: list[list[float]] | None = None,
        face1_points_mm: list[list[float]] | None = None,
        face2_points_mm: list[list[float]] | None = None,
        side_point_mm: list[float] | None = None,
        profile: str = "circular",
        rho: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Fillet edges of a surface body, or between two face sets.

        Args:
            radius_mm (float): see the ``add_surface_fillet`` tool.
            edge_points_mm (list[list[float]] | None): see the ``add_surface_fillet`` tool.
            face1_points_mm (list[list[float]] | None): see the ``add_surface_fillet`` tool.
            face2_points_mm (list[list[float]] | None): see the ``add_surface_fillet`` tool.
            side_point_mm (list[float] | None): see the ``add_surface_fillet`` tool.
            profile (str): see the ``add_surface_fillet`` tool.
            rho (float | None): see the ``add_surface_fillet`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_surface_fillet is not implemented by this adapter",
        )

    async def list_edges(
        self,
        body: str | None = None,
        open_only: bool = False,
        samples: int = 0,
        limit: int = 200,
    ) -> AdapterResult[dict[str, Any]]:
        """List the edges of the part's solid and surface bodies with their geometry.

        Args:
            body (str | None): see the ``list_edges`` tool.
            open_only (bool): see the ``list_edges`` tool.
            samples (int): see the ``list_edges`` tool.
            limit (int): see the ``list_edges`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``edges`` (each ``index``,
            ``body``, ``body_kind``, ``curve``, ``start_mm``, ``mid_mm``,
            ``end_mm``, ``length_mm``, ``open`` and, with ``samples``,
            ``samples_mm``), ``edge_count``, ``returned`` and ``truncated``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="list_edges is not implemented by this adapter",
        )

    async def mirror_surface(
        self,
        surface_names: list[str],
        mirror_plane: str,
        knit: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mirror surface bodies about a plane, knitting the copy on by default.

        Args:
            surface_names (list[str]): see the ``mirror_surface`` tool.
            mirror_plane (str): see the ``mirror_surface`` tool.
            knit (bool): see the ``mirror_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="mirror_surface is not implemented by this adapter",
        )

    async def trace_sketch_picture(
        self,
        sketch_name: str,
        side: str = "bottom",
        threshold: int = 600,
        pixel_box: list[int] | None = None,
        max_points: int = 60,
        picture_index: int = 0,
    ) -> AdapterResult[dict[str, Any]]:
        """Trace the outline of a sketch picture's ink into points in mm.

        Args:
            sketch_name (str): see the ``trace_sketch_picture`` tool.
            side (str): see the ``trace_sketch_picture`` tool.
            threshold (int): see the ``trace_sketch_picture`` tool.
            pixel_box (list[int] | None): see the ``trace_sketch_picture`` tool.
            max_points (int): see the ``trace_sketch_picture`` tool.
            picture_index (int): see the ``trace_sketch_picture`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``sketch``, ``side``, ``pixels``,
            ``size_mm``, ``mm_per_pixel``, ``pixel_points``,
            ``points_sketch_mm``, ``points_mm`` and ``count``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="trace_sketch_picture is not implemented by this adapter",
        )

    async def get_sketch_geometry(
        self,
        sketch_name: str,
    ) -> AdapterResult[dict[str, Any]]:
        """Read a sketch's plane and segments, in sketch mm and part mm.

        Args:
            sketch_name (str): see the ``get_sketch_geometry`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``sketch``, ``is_3d``,
            ``fully_defined``, ``plane`` (``origin_mm``, ``x_axis``,
            ``y_axis``), ``segments`` and ``count``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="get_sketch_geometry is not implemented by this adapter",
        )

    async def create_ruled_surface(
        self,
        edge_points_mm: list[list[float]],
        ruled_type: str,
        distance_mm: float,
        reference_plane: str | None = None,
        angle_deg: float = 0.0,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a ruled surface from model edges.

        Args:
            edge_points_mm (list[list[float]]): see the ``create_ruled_surface`` tool.
            ruled_type (str): see the ``create_ruled_surface`` tool.
            distance_mm (float): see the ``create_ruled_surface`` tool.
            reference_plane (str | None): see the ``create_ruled_surface`` tool.
            angle_deg (float): see the ``create_ruled_surface`` tool.
            flip (bool): see the ``create_ruled_surface`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_ruled_surface is not implemented by this adapter",
        )

    async def delete_hole(
        self,
        edge_points_mm: list[list[float]],
    ) -> AdapterResult[dict[str, Any]]:
        """Close holes in a surface body, picked by an edge of each hole.

        Args:
            edge_points_mm (list[list[float]]): see the ``delete_hole`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,
            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="delete_hole is not implemented by this adapter",
        )

    async def measure_cavity_volume(
        self,
        level_mm: float,
        axis: str = "y",
    ) -> AdapterResult[dict[str, Any]]:
        """Measure the inside of a shelled part below and above a level.

        Args:
            level_mm (float): see the ``measure_cavity_volume`` tool.
            axis (str): see the ``measure_cavity_volume`` tool.

        Returns:
            AdapterResult[dict[str, Any]]: ``below_mm3``, ``above_mm3``,
            ``total_mm3``, ``level_mm``, ``axis`` and ``shell_feature``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="measure_cavity_volume is not implemented by this adapter",
        )

    async def add_unfold(
        self,
        fixed_face_point_mm: list[float],
        bend_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Unfold bends of a sheet metal part as an Unfold feature.

        Args:
            fixed_face_point_mm (list[float]): A point on the flat face that
                stays put, mm.
            bend_points_mm (list[list[float]] | None): A point on each bend's
                curved face; every bend when omitted.

        Returns:
            AdapterResult[dict[str, Any]]: ``features``, ``bends`` (bend
            feature names), ``body_box_mm``, ``volume_before_mm3``,
            ``volume_after_mm3``, ``bend_count`` and ``folded_first``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_unfold is not implemented by this adapter",
        )

    async def add_fold(
        self,
        fixed_face_point_mm: list[float],
        bend_names: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Fold unfolded bends back as a Fold feature.

        Args:
            fixed_face_point_mm (list[float]): A point on the flat face that
                stays put, mm.
            bend_names (list[str] | None): Bend feature names; the bends of
                the newest Unfold when omitted.

        Returns:
            AdapterResult[dict[str, Any]]: As :meth:`add_unfold`.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_fold is not implemented by this adapter",
        )

    async def convert_to_sheet_metal(
        self,
        fixed_face_point_mm: list[float],
        thickness_mm: float,
        bend_radius_mm: float,
        bend_edge_points_mm: list[list[float]],
        reverse_thickness: bool = False,
        rip_gap_mm: float = 0.1,
        corner_type: str = "open_butt",
        overlap_ratio: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Convert the active part's solid body to sheet metal.

        Args:
            fixed_face_point_mm (list[float]): A point on the flat face that
                stays put, mm.
            thickness_mm (float): Sheet thickness, mm.
            bend_radius_mm (float): Bend radius, mm.
            bend_edge_points_mm (list[list[float]]): A point on each edge of
                the fixed face to bend along, mm.
            reverse_thickness (bool): Put the sheet outside the selected faces
                instead of inside them.
            rip_gap_mm (float): Gap at the rips SOLIDWORKS finds, mm.
            corner_type (str): ``open_butt``, ``overlap`` or ``underlap``.
            overlap_ratio (float | None): For overlap and underlap; 0.5 when
                omitted.

        Returns:
            AdapterResult[dict[str, Any]]: ``features``, ``bends``,
            ``bend_count``, ``thickness_mm``, ``bend_radius_mm``,
            ``corner_type``, ``body_box_mm``, ``volume_before_mm3`` and
            ``volume_after_mm3``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="convert_to_sheet_metal is not implemented by this adapter",
        )

    async def insert_forming_tool(
        self,
        tool: str,
        face_point_mm: list[float],
        rotation_deg: float = 0.0,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Place a forming tool on a sheet metal face.

        Args:
            tool (str): A Design Library forming tool name (``louver``) or a
                ``.sldftp`` path.
            face_point_mm (list[float]): The tool's centre, on the face, mm.
            rotation_deg (float): Rotation about the face normal, degrees.
            flip (bool): Form to the other side of the sheet.

        Returns:
            AdapterResult[dict[str, Any]]: ``features``, ``tool_path``,
            ``rotation_deg``, ``flip``, ``body_count``, ``volume_before_mm3``,
            ``volume_after_mm3``, ``bend_count`` and ``folded_first``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="insert_forming_tool is not implemented by this adapter",
        )

    async def pattern_forming_tool(
        self,
        feature_name: str,
        direction: list[float],
        spacing_mm: float,
        count: int,
    ) -> AdapterResult[dict[str, Any]]:
        """Repeat a form tool feature in a row as a linear pattern.

        Args:
            feature_name (str): The form tool feature to pattern.
            direction (list[float]): The row's direction; a straight edge of
                the part must run along it.
            spacing_mm (float): Distance between copies, mm.
            count (int): Copies in the row, the original included.

        Returns:
            AdapterResult[dict[str, Any]]: ``features``, ``route``, ``seed``,
            ``count``, ``spacing_mm``, ``body_count``, ``volume_before_mm3``,
            ``volume_after_mm3``, ``bend_count`` and ``folded_first``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="pattern_forming_tool is not implemented by this adapter",
        )

    async def edit_flange_profile(
        self,
        feature_name: str,
        start_offset_mm: float | None = None,
        end_offset_mm: float | None = None,
        length_mm: float | None = None,
        profile_mm: list[list[float]] | None = None,
        relief_type: str | None = None,
        relief_width_mm: float | None = None,
        relief_depth_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Change one edge flange's offsets, length, outline or relief.

        The profile is redrawn (its lines held on the edge by SOLIDWORKS are
        replaced by plain lines), so the flange no longer follows later
        changes to its edge's length. A change that does not rebuild leaves
        the flange as it was.

        Args:
            feature_name (str): The edge flange, e.g. ``Edge-Flange1``.
            start_offset_mm (float | None): Distance from the edge's start
                (its end with the lower coordinate along it) to the flange.
            end_offset_mm (float | None): Distance from the edge's other end.
            length_mm (float | None): New flange length (its own reference).
            profile_mm (list[list[float]] | None): A new outline as ``[u, v]``
                points: ``u`` along the edge from its start, ``v`` away from
                the edge; one side lies on the edge (``v = 0``).
            relief_type (str | None): ``rectangular``, ``obround`` or ``tear``.
            relief_width_mm (float | None): Relief width (rectangular, obround).
            relief_depth_mm (float | None): Relief depth (rectangular, obround).

        Returns:
            AdapterResult[dict[str, Any]]: As :meth:`add_edge_flange`, plus the
            flange's ``length_mm``, ``relief_type``, ``relief_width_mm``,
            ``relief_depth_mm``, ``bend_radius_mm`` and, after an outline
            change, ``edge_mm``, ``edge_length_mm`` and ``profile_mm``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="edit_flange_profile is not implemented by this adapter",
        )

    async def set_bend_radius(
        self,
        feature_name: str,
        radius_mm: float,
        bend_calculation: str | None = None,
        k_factor: float | None = None,
        bend_allowance_mm: float | None = None,
        bend_deduction_mm: float | None = None,
        bend_table_path: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Give one edge flange its own bend radius and, optionally, allowance.

        The part's default radius and other bends are left alone.

        Args:
            feature_name (str): The edge flange, e.g. ``Edge-Flange1``.
            radius_mm (float): The flange's bend radius.
            bend_calculation (str | None): Its own calculation, as
                :meth:`create_base_flange`; ``None`` keeps the current one.
            k_factor (float | None): K-factor (``k_factor``).
            bend_allowance_mm (float | None): Allowance (``bend_allowance``).
            bend_deduction_mm (float | None): Deduction (``bend_deduction``).
            bend_table_path (str | None): Bend table file (``bend_table``).

        Returns:
            AdapterResult[dict[str, Any]]: As :meth:`add_edge_flange`, plus
            ``bend_radius_mm``, ``bend_calculation`` and
            ``part_bend_radius_mm``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_bend_radius is not implemented by this adapter",
        )

    async def apply_gauge_table(
        self,
        gauge_table_path: str,
        gauge: str,
        bend_radius_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Apply a gauge table and gauge to an existing sheet metal part.

        The Base-Flange takes the table, the gauge's thickness and radius, and
        every bend the table's K-factor. When SOLIDWORKS lists the gauges but
        cannot read their values (an ``.xls`` table without a working Excel),
        the table is read directly and the thickness and radius set on the
        Base-Flange (``route`` ``read_without_excel``).

        Args:
            gauge_table_path (str): The gauge table file.
            gauge (str): A gauge it lists, e.g. ``Gauge 14``.
            bend_radius_mm (float | None): One of the gauge's radii; the
                table's choice when ``None``.

        Returns:
            AdapterResult[dict[str, Any]]: ``gauge``, ``route``,
            ``thickness_mm``, ``bend_radius_mm``, ``k_factor``,
            ``bends_changed``, ``body_count``, the volumes, ``folded_first``
            and ``parameters``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="apply_gauge_table is not implemented by this adapter",
        )

    async def check_flat_pattern(self) -> AdapterResult[dict[str, Any]]:
        """Flatten the part, report its flat extents and self-overlap, fold it.

        Returns:
            AdapterResult[dict[str, Any]]: ``flat_box_mm``,
            ``flat_extents_mm`` (x, y, z), ``overlaps``, ``crossings``,
            ``overlapping_features``, ``was_flat``, ``folded`` and
            ``volume_mm3``.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="check_flat_pattern is not implemented by this adapter",
        )

    async def insert_model_dimensions(
        self,
        view_name: str | None = None,
        include_hole_wizard: bool = True,
        features: list[str] | None = None,
        marked_only: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Bring model dimensions into drawing views.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="insert_model_dimensions is not implemented by this adapter",
        )

    async def arrange_dimensions(
        self,
        view_name: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Move drawing dimensions so none overlaps, then verify.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="arrange_dimensions is not implemented by this adapter",
        )

    async def insert_bom_table(
        self,
        view_name: str,
        template_path: str | None = None,
        bom_type: str = "top_level_only",
        x_mm: float | None = None,
        y_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Insert a BOM table anchored to an assembly drawing view.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="insert_bom_table is not implemented by this adapter",
        )

    async def set_sheet_scale(
        self,
        numerator: float,
        denominator: float,
    ) -> AdapterResult[dict[str, Any]]:
        """Set the active drawing sheet's scale.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="set_sheet_scale is not implemented by this adapter",
        )

    async def add_gtol(
        self,
        characteristic: str,
        tolerance: float,
        x_mm: float,
        y_mm: float,
        diameter_zone: bool = False,
        material_condition: str = "none",
        datums: list[str] | None = None,
        attach_at_mm: tuple[float, float] | None = None,
        dimension: tuple[str, str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a GD&T feature control frame to the active drawing.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_gtol is not implemented by this adapter",
        )

    async def add_datum_tag(
        self,
        label: str,
        attach_at_mm: tuple[float, float],
        x_mm: float,
        y_mm: float,
    ) -> AdapterResult[dict[str, Any]]:
        """Add a datum feature symbol on a drawing edge.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="add_datum_tag is not implemented by this adapter",
        )

    async def create_standard_drawing(
        self,
        model_path: str,
        output_dir: str | None = None,
        title: str | None = None,
        subtitle: str | None = None,
        drawing_number: str | None = None,
        author: str = "",
        revision: str = "A",
        company: str = "",
        drawn_date: str | None = None,
        notes: list[str] | None = None,
        include_isometric: bool = True,
        write_model_properties: bool = True,
        title_block_text_height_mm: float | None = None,
        include_bom: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Create a complete standard A3 drawing.

        Returns:
            AdapterResult[dict[str, Any]]: Error unless the adapter implements it.
        """
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="create_standard_drawing is not implemented by this adapter",
        )
