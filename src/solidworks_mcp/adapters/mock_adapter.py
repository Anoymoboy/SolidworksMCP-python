"""Mock SolidWorks adapter for testing and development.

This adapter simulates SolidWorks operations for testing on non-Windows platforms or
when SolidWorks is not available.
"""

from __future__ import annotations

import asyncio
import math
import os
import random
import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

from ..exceptions import SolidWorksOperationError
from .base import (
    AdapterHealth,
    AdapterResult,
    AdapterResultStatus,
    ExtrusionParameters,
    LoftParameters,
    MassProperties,
    RevolveParameters,
    SolidWorksAdapter,
    SolidWorksFeature,
    SolidWorksModel,
    SweepParameters,
)
from .mock_surfacing import MockSurfacingMixin
from .mock_weldments import MockWeldmentsMixin
from .solidworks.document_identity import unsaved_problem
from .solidworks.drawing_standard import gtol_problem
from .solidworks.features import _AXIS_PLANE_PAIRS
from .solidworks.file_conversion import SolidWorksFileConversionMixin
from .solidworks.geometry_analysis import SolidWorksGeometryAnalysisMixin
from .solidworks.io import _normalise_unit_system as _normalise_mock_unit_system
from .solidworks.sheet_metal import (
    bend_calculation_spec,
    check_base_flange_inputs,
    check_bend_calculation,
    check_edge_flange_inputs,
    check_edge_points,
    check_hem_inputs,
    check_miter_flange_inputs,
)
from .solidworks.sheet_metal_convert import check_convert_inputs
from .solidworks.sheet_metal_features import (
    check_closed_corner_inputs,
    check_jog_inputs,
    check_sketched_bend_inputs,
)
from .solidworks.sheet_metal_flange_edits import (
    check_bend_radius_inputs,
    check_edit_inputs,
    check_offsets,
)
from .solidworks.sheet_metal_folds import check_fold_inputs
from .solidworks.sheet_metal_forming import (
    FORM_TOOL_SUFFIX,
    check_forming_tool_inputs,
    check_pattern_inputs,
)
from .solidworks.sheet_metal_gauge import check_gauge_inputs
from .solidworks.sheet_metal_hems import check_hem_width_inputs
from .solidworks.sketch import ARC_DIRECTIONS, RELATION_NAME_MAP, plane_candidates

#: Documents whose configurations can be added, activated and deleted.
_PART_OR_ASSEMBLY: frozenset[str] = frozenset({"Part", "Assembly"})

#: Bounding-box centre (mm, in its own coordinates) of the canned block every
#: mock component is: 40 x 30 x 20 mm drawn from its origin.
_MOCK_CENTER_MM: list[float] = [20.0, 15.0, 10.0]
# Every mock component file has these configurations.
_MOCK_COMPONENT_CONFIGS: list[str] = ["Default", "Long"]

#: Orientations the mock accepts for a drawing view. Kept in step with
#: ``_NAMED_VIEWS`` in ``adapters/solidworks/io.py`` by a test — the two lists
#: are maintained separately, and an orientation accepted live but rejected
#: here could never be covered, since the suite runs against the mock.
_MOCK_NAMED_VIEWS: frozenset[str] = frozenset(
    {
        "front",
        "back",
        "left",
        "right",
        "top",
        "bottom",
        "isometric",
        "iso",
        "trimetric",
        "dimetric",
        "current",
    }
)


#: Canned assembly component tree used by ``list_features`` when a mock
#: Assembly's ``_assembly_components`` hasn't been configured by a test.
#: Two top-level Part components plus one nested sub-assembly one level
#: deep, per ``docs/agents`` / OpenSpec change ``assembly-aware-list-features``.
_DEFAULT_ASSEMBLY_COMPONENTS: dict[str, dict[str, Any]] = {
    "PartA": {
        "type": "Part",
        "path": "Mock://PartA.sldprt",
        "features": [
            {"name": "Boss-Extrude1", "type": "Extrusion", "suppressed": False},
            {"name": "Fillet1", "type": "Fillet", "suppressed": False},
        ],
    },
    "PartB": {
        "type": "Part",
        "path": "Mock://PartB.sldprt",
        "features": [
            {"name": "Cut-Extrude1", "type": "Cut", "suppressed": False},
        ],
    },
    "SubAssembly1": {
        "type": "Assembly",
        "path": "Mock://SubAssembly1.sldasm",
        "features": [
            {"name": "Mate1", "type": "Mate", "suppressed": False},
        ],
        "components": {
            "PartC": {
                "type": "Part",
                "path": "Mock://PartC.sldprt",
                "features": [
                    {"name": "Boss-Extrude1", "type": "Extrusion", "suppressed": False},
                ],
            },
        },
    },
}


class _BoolCallable:
    """Compatibility shim that behaves as both bool and callable.

    Args:
        getter (Callable[[], bool]): The getter value.

    Attributes:
        _getter (Any): The getter value.
    """

    def __init__(self, getter: Callable[[], bool]) -> None:
        """Initialize the bool callable.

        Args:
            getter (Callable[[], bool]): The getter value.

        Returns:
            None: None.
        """
        self._getter = getter

    def __call__(self) -> bool:
        """Build internal call.

        Returns:
            bool: True if call, otherwise False.
        """
        return bool(self._getter())

    def __bool__(self) -> bool:
        """Build internal bool.

        Returns:
            bool: True if bool, otherwise False.
        """
        return bool(self._getter())


def ntpath_stem(path: str) -> str:
    """A forming tool's name from a name or a Windows path (``louver``)."""
    import ntpath

    return ntpath.splitext(ntpath.basename(path))[0] or "Form"


class MockSolidWorksAdapter(
    MockSurfacingMixin,
    MockWeldmentsMixin,
    SolidWorksFileConversionMixin,
    SolidWorksGeometryAnalysisMixin,
    SolidWorksAdapter,
):
    """Mock adapter that simulates SolidWorks operations.

    Args:
        config (object | None): Configuration values for the operation. Defaults to None.

    Attributes:
        _connected (Any): The connected value.
        _delays (Any): The delays value.
        _is_connected_proxy (Any): The is connected proxy value.
        _operation_count (Any): The operation count value.
        _simulate_errors (Any): The simulate errors value.
    """

    @property
    def _current_model(self) -> SolidWorksModel | None:
        """The active mock document."""
        return self.__dict__.get("_active_model")

    @_current_model.setter
    def _current_model(self, model: SolidWorksModel | None) -> None:
        # Switching documents drops the selection, as in real SolidWorks:
        # edges selected on one part must never feed an empty-edge_names
        # fillet/chamfer on another.
        if model is not self.__dict__.get("_active_model"):
            self.__dict__.get("_selection", []).clear()
            self._selection_cleared = False
        self.__dict__["_active_model"] = model

    def __init__(self, config: object | None = None) -> None:
        """Initialize the mock solid works adapter.

        Args:
            config (object | None): Configuration values for the operation. Defaults to None.

        Returns:
            None: None.
        """
        super().__init__(config)
        cfg: dict[str, Any] = dict(self.config_dict)
        self._options: dict[str, Any] = {
            "verification_on_rebuild": False,
            "large_assembly_mode": True,
            "large_assembly_threshold": 500,
            "lightweight_loading": True,
            "shaded_deviation": 0.0001,
            "transparency_quality": "normal",
            "automatic_drawing_rebuild": True,
            "backup_copies": 1,
            "auto_recover_interval": 10,
        }
        self._addins = [
            {
                "name": "SOLIDWORKS Simulation",
                "clsid": "{081FC34C-496D-42E2-8A3D-E885172C6BCB}",
                "loaded": True,
                "load_at_startup": False,
            },
            {
                "name": "SOLIDWORKS Utilities",
                "clsid": "{F80FA0F1-B13D-11D4-944A-000629992CFE}",
                "loaded": False,
                "load_at_startup": False,
            },
        ]
        self._connected = False
        self._current_model = None
        self._models: dict[str, SolidWorksModel] = {}
        self._modified_paths: set[str] = set()
        self._features: dict[str, SolidWorksFeature] = {}
        # Names suppressed via suppress_feature. Kept beside _features rather
        # than on SolidWorksFeature, which has no suppression field.
        self._suppressed_features: set[str] = set()
        # Component tree for an Assembly-type current model, keyed by
        # component name. See ``_flatten_assembly_components`` for shape.
        # Empty means "use the canned default fixture" (see list_features).
        self._assembly_components: dict[str, dict[str, Any]] = {}
        self._sketch_pending: dict[str, tuple[int, int]] = {}
        self._sketches: dict[str, str] = {}
        self._current_sketch: str | None = None
        # Sheet metal state per document key (see create_base_flange).
        self._sheet_metal: dict[str, dict[str, Any]] = {}
        # Names currently "selected" via select_feature / select_face_edges,
        # so append and selection_count behave like the real selection set.
        self._selection: list[str] = []
        # Test hook: RawRebuildIssue objects rebuild_model should report, so
        # the error/warning paths can be exercised without real geometry.
        self.injected_rebuild_issues: list[Any] = []
        # Tracks IDs returned by add_line/add_arc/add_circle/add_centerline/
        # add_rectangle/add_spline so add_sketch_constraint can validate
        # entity1/entity2 the same way the real adapter validates against
        # its sketch-entity registry.
        self._sketch_entity_ids: set[str] = set()
        # The open sketch's lines by ID: [x1, y1, x2, y2] in mm.
        self._mock_lines: dict[str, list[float]] = {}
        # Fillet arcs of the open sketch: ID -> (length mm, [x1, y1, x2, y2]).
        self._mock_arcs: dict[str, tuple[float, list[float]]] = {}
        self._dimensions: dict[str, float] = {}
        # Configurations per document once one is added (add_configuration).
        self._configs_by_doc: dict[str, dict[str, Any]] = {}
        # Equation texts per document (add_equation), in order.
        self._equations_by_doc: dict[str, list[str]] = {}
        # Assembly components inserted via insert_component, keyed by
        # insertion order. See insert_component/list_components/add_mate.
        self._components: list[str] = []
        self._mold_state: dict[str, tuple[int, float]] = {}
        # Each component's (rotation matrix, origin mm), for the transform tools.
        self._component_placements: dict[str, tuple[Any, list[float]]] = {}
        self._linked_equation_files: dict[str, str] = {}
        self._component_configs: dict[str, str] = {}
        # Mates added via add_mate, in order, so the geometry summary can
        # report a mate count without real geometry.
        self._mates: list[dict[str, Any]] = []
        self._component_paths: dict[str, str] = {}
        self._saved_mates: dict[str, list[dict[str, Any]]] = {}
        self._saved_instances: dict[str, list[str]] = {}
        self._component_states: dict[str, dict[str, bool]] = {}
        # Drawing views placed via create_drawing_view / add_drawing_view /
        # create_technical_drawing, in sheet order. See list_drawing_views.
        self._drawing_views: list[str] = []
        # Each view's details (type, parent, scale, outline) by name.
        self._drawing_view_info: dict[str, dict[str, Any]] = {}
        # Dimensions added to each view (add_dimension and friends).
        self._imported_dimensions: dict[str, set[str]] = {}
        self._drawing_dims: dict[str, list[dict[str, Any]]] = {}
        self._mock_annotation_edits: dict[tuple[str, str], dict[str, Any]] = {}
        self._mock_exploded_views: set[str] = set()
        self._drawing_balloons: dict[str, list[str]] = {}
        # Notes placed on the sheet (add_note), sheet setup and properties.
        # A deleted note leaves None, so the others keep their names.
        self._drawing_notes: list[str | None] = []
        self._mock_sheet_props: list[float] = [0.0, 13.0, 2.0, 1.0, 0.0, 0.2794, 0.2159]
        self._mock_sheet_template = ""
        # Sheets: the current one's props live in _mock_sheet_props; the others
        # are kept here. Views remember the sheet they were made on.
        self._mock_sheets: dict[str, tuple[list[float], str]] = {}
        self._mock_sheet_order: list[str] = ["Sheet1"]
        self._mock_current_sheet = "Sheet1"
        self._mock_sheets_made = 1
        self._mock_view_sheet: dict[str, str] = {}
        # Revision rows of each sheet's revision table, by sheet.
        self._mock_revisions: dict[str, list[dict[str, Any]]] = {}
        # Design tables by part: parameters and rows ({configuration, values}).
        self._mock_design_tables: dict[str, dict[str, Any]] = {}
        # Explode steps and the exploded flag, by assembly.
        self._mock_neutral_files: dict[str, dict[str, float | None]] = {}
        self._mock_imported: dict[str, dict[str, Any]] = {}
        self._mock_explodes: dict[str, dict[str, Any]] = {}
        # Display states per document and configuration (list_display_states).
        self._mock_display_states: dict[tuple[str, str], list[str]] = {}
        # Surface finish symbols by drawing view.
        self._mock_finishes: dict[str, list[dict[str, Any]]] = {}
        self._mock_texts: list[dict[str, Any]] = []
        #: Document path -> the paths it references (tests seed it).
        self._mock_references: dict[str, list[str]] = {}
        self._mock_model_notes: list[dict[str, Any]] = []
        self._mock_drawing_props: dict[str, str] = {}
        self._mock_model_props: dict[str, str] = {}
        # Reference planes created via create_reference_plane, in creation
        # order, used to invent sequential "PlaneN" names. Shared feature
        # tree counter with create_axis mirrors the live adapter's
        # features_before/features_after pair (see _feature_count in
        # solidworks/features.py).
        self._reference_planes: list[str] = []
        # Axes created via create_axis, in creation order, used to invent
        # sequential "AxisN" names the same way self._reference_planes
        # invents "PlaneN" names, and to validate the axis name passed to
        # pattern_circular the same way known_sources validates mirror
        # sources.
        self._axes: list[str] = []
        # Reference points created via create_reference_point, in creation
        # order, invented "PointN" names on the same pattern as _axes.
        self._reference_points: list[str] = []
        # Centre-mark count per drawing-view name, grown by auto_center_marks.
        self._center_marks: dict[str, int] = {}
        self._feature_tree_count = 0
        # Volume tracked for mirror_feature, in mm^3. Seeded at the
        # live-measured 1819569.1 mm^3 wing volume from
        # _mirror_feature_impl in solidworks/features.py, then doubled on
        # each successful mirror so volume_before/volume_after/volume_ratio
        # stay self-consistent without a real geometry engine.
        self._mirror_volume: float = 1819569.1
        # Volume tracked for pattern_circular, in mm^3. Seeded at the
        # live-measured 48431.5 mm^3 hub+blade volume from
        # _pattern_circular_impl in solidworks/features.py, then grown by
        # _PATTERN_BLADE_VOLUME per extra instance on each successful
        # pattern so volume_before/volume_after/volume_ratio stay
        # self-consistent without a real geometry engine.
        self._pattern_volume: float = 48431.5
        self._operation_count = 0

        # Configurable simulation delays (in seconds)
        self._delays = {
            "connect": cfg.get("mock_connect_delay", 0.1),
            "model_operation": cfg.get("mock_model_delay", 0.02),
            "feature_operation": cfg.get("mock_feature_delay", 0.03) if cfg else 0.03,
            "sketch_operation": cfg.get("mock_sketch_delay", 0.1),
        }
        self._is_connected_proxy = _BoolCallable(lambda: self._connected)
        self._simulate_errors = bool(cfg.get("simulate_errors", False))

    def __getattribute__(self, name: str) -> Any:
        """Build internal getattribute.

        Args:
            name (str): The name value.

        Returns:
            Any: The result produced by the operation.
        """
        if name == "is_connected":
            return object.__getattribute__(self, "_is_connected_proxy")
        return object.__getattribute__(self, name)

    async def connect(self) -> None:
        """Mock connection to SolidWorks.

        Returns:
            None: None.
        """
        await asyncio.sleep(self._delays["connect"])
        self._connected = True

        # Initialize some sample data
        self._dimensions = {
            "D1@Sketch1": 10.0,
            "D2@Sketch1": 20.0,
            "D1@Boss-Extrude1": 50.0,
        }

    async def disconnect(self) -> None:
        """Mock disconnection from SolidWorks.

        Returns:
            None: None.
        """
        self._connected = False
        self._current_model = None
        self._models.clear()
        self._modified_paths.clear()
        self._features.clear()
        self._sketch_pending.clear()
        self._sketches.clear()
        self._current_sketch = None
        self._selection.clear()
        self._sheet_metal.clear()
        self.__dict__.pop("_weldment_state", None)

    def is_connected(self) -> bool:
        """Check if mock connection is active.

        Returns:
            bool: True if connected, otherwise False.
        """
        return self._connected

    async def health_check(self) -> AdapterHealth:
        """Get mock health status.

        Returns:
            AdapterHealth: The result produced by the operation.
        """
        error_count = int(self._metrics["errors_count"])
        success_count = int(
            self._metrics["operations_count"] - self._metrics["errors_count"]
        )
        return AdapterHealth(
            healthy=self._connected,
            last_check=datetime.now(),
            error_count=error_count,
            success_count=success_count,
            average_response_time=self._metrics["average_response_time"],
            connection_status="connected" if self._connected else "disconnected",
            metrics={
                "adapter_type": "mock",
                "operations_count": self._operation_count,
                "models_count": len(self._models),
                "features_count": len(self._features),
                "sketches_count": len(self._sketches),
            },
        )

    async def open_model(self, file_path: str) -> AdapterResult[SolidWorksModel]:
        """Mock opening a SolidWorks model.

        Args:
            file_path (str): Path to the target file.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.

        Raises:
            SolidWorksOperationError: Simulated adapter failure.
        """
        if not self._connected:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        if self._simulate_errors:
            raise SolidWorksOperationError("Simulated adapter failure")

        await asyncio.sleep(self._delays["model_operation"])
        self._operation_count += 1

        # Determine model type from file extension
        file_path_lower = file_path.lower()
        if file_path_lower.endswith(".sldprt"):
            model_type = "Part"
        elif file_path_lower.endswith(".sldasm"):
            model_type = "Assembly"
        elif file_path_lower.endswith(".slddrw"):
            model_type = "Drawing"
        else:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Unsupported file type: {file_path}",
            )

        # Create mock model
        model_name = file_path.split("/")[-1].split("\\")[-1]
        model = SolidWorksModel(
            path=file_path,
            name=model_name,
            type=model_type,
            is_active=True,
            configuration="Default",
            properties={
                "created": datetime.now().isoformat(),
                "model_id": model_name or f"Part{len(self._models) + 1}",
                "file_size": random.randint(100000, 5000000),
            },
        )

        self._current_model = model
        self._models[file_path] = model
        self._modified_paths.discard(file_path)

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=model,
            execution_time=self._delays["model_operation"],
        )

    async def _close_unchanged(self, source: str, opened: Any) -> AdapterResult[None]:
        """Close a converted file unless the mock has changed it."""
        problem = unsaved_problem(source in self._modified_paths)
        if problem:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        return await self.close_model(False)

    async def close_model(self, save: bool = False) -> AdapterResult[None]:
        """Mock closing the current model.

        Args:
            save (bool): The save value. Defaults to False.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.WARNING, error="No active model to close"
            )

        await asyncio.sleep(self._delays["model_operation"] / 2)
        self._operation_count += 1

        if save:
            # Simulate save operation
            await asyncio.sleep(self._delays["model_operation"])

        self._models.pop(self._current_model.path, None)
        self._modified_paths.discard(self._current_model.path)
        self._current_model = None

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=None,
            execution_time=self._delays["model_operation"],
        )

    async def get_model_info(self) -> AdapterResult[dict[str, Any]]:
        """Mock metadata for the currently active model.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active model",
            )

        await asyncio.sleep(self._delays["model_operation"] / 2)
        self._operation_count += 1

        model = self._current_model
        feature_count = len(self._features)
        info = {
            "title": model.name,
            "path": model.path,
            "type": model.type,
            "configuration": model.configuration or "Default",
            "is_dirty": False,
            "feature_count": feature_count,
            "rebuild_status": 0,
            "needs_rebuild": False,
        }

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=info,
            execution_time=self._delays["model_operation"] / 2,
        )

    async def list_features(
        self, include_suppressed: bool = False, max_assembly_depth: int = 2
    ) -> AdapterResult[list[dict[str, Any]]]:
        """Mock feature tree listing for the active model.

        For an Assembly model, flattens in every configured component's
        features (see ``_assembly_components``) alongside the document's own
        features, tagged with ``component``/``component_path`` the same way
        the real adapter does. Falls back to a small canned two-component
        fixture (plus one nested sub-assembly) when no components have been
        configured, mirroring the existing "seed realistic feature names"
        behavior for an empty Part.

        Args:
            include_suppressed (bool): The include suppressed value. Defaults to False.
            max_assembly_depth (int): Sub-assembly recursion budget. Ignored
                for non-Assembly models. Defaults to 2.

        Returns:
            AdapterResult[list[dict[str, Any]]]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active model",
            )

        await asyncio.sleep(self._delays["feature_operation"] / 2)
        self._operation_count += 1

        is_assembly = self._current_model.type == "Assembly"

        # Seed realistic feature names for empty mock state.
        if not self._features:
            seeded: list[dict[str, Any]] = [
                {
                    "name": "Origin",
                    "type": "OriginProfileFeature",
                    "suppressed": False,
                    "component": None,
                    "component_path": None,
                    "component_parent": None,
                },
                {
                    "name": "Front Plane",
                    "type": "RefPlane",
                    "suppressed": False,
                    "component": None,
                    "component_path": None,
                    "component_parent": None,
                },
                {
                    "name": "Right Plane",
                    "type": "RefPlane",
                    "suppressed": False,
                    "component": None,
                    "component_path": None,
                    "component_parent": None,
                },
                {
                    "name": "Top Plane",
                    "type": "RefPlane",
                    "suppressed": False,
                    "component": None,
                    "component_path": None,
                    "component_parent": None,
                },
                {
                    "name": "Sketch1",
                    "type": "ProfileFeature",
                    "suppressed": False,
                    "component": None,
                    "component_path": None,
                    "component_parent": None,
                },
            ]
            if is_assembly:
                components = self._assembly_components or _DEFAULT_ASSEMBLY_COMPONENTS
                seeded.extend(
                    self._flatten_assembly_components(
                        components, include_suppressed, max_assembly_depth - 1, None
                    )
                )
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data=seeded,
                execution_time=self._delays["feature_operation"] / 2,
            )

        feature_rows: list[dict[str, Any]] = []
        for i, feature in enumerate(self._features.values()):
            row = {
                "name": feature.name,
                "type": feature.type,
                "suppressed": bool((feature.properties or {}).get("suppressed", False)),
                "position": i,
                "component": None,
                "component_path": None,
                "component_parent": None,
            }
            if include_suppressed or not row["suppressed"]:
                feature_rows.append(row)

        if is_assembly:
            components = self._assembly_components or _DEFAULT_ASSEMBLY_COMPONENTS
            feature_rows.extend(
                self._flatten_assembly_components(
                    components,
                    include_suppressed,
                    max_assembly_depth - 1,
                    None,
                )
            )

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=feature_rows,
            execution_time=self._delays["feature_operation"] / 2,
        )

    def _flatten_assembly_components(
        self,
        components: dict[str, dict[str, Any]],
        include_suppressed: bool,
        depth_remaining: int,
        parent_component: str | None,
    ) -> list[dict[str, Any]]:
        """Flatten a mock component tree into tagged feature descriptors.

        Mirrors the real adapter's recursion rules: a sub-assembly component
        is expanded (its own features plus a recursive pass over its
        components) only while ``depth_remaining > 0``; beyond that it is
        represented by a single bare descriptor. An unresolvable component
        (``type: "Unresolved"`` in the fixture) always produces one
        ``UnresolvedComponent`` descriptor.

        Args:
            components: Mapping of component name to a fixture dict with
                ``type`` ("Part", "Assembly", or "Unresolved"), ``path``,
                ``features`` (list of ``{name, type, suppressed}``), and,
                for "Assembly" components, a nested ``components`` mapping.
            include_suppressed: Include suppressed entries when ``True``.
            depth_remaining: Sub-assembly recursion budget remaining.
            parent_component: Name of the component this level of
                ``components`` is nested inside, or ``None`` for top-level.

        Returns:
            list[dict[str, Any]]: Flattened, component-tagged descriptors.
        """
        results: list[dict[str, Any]] = []
        for name, comp in components.items():
            comp_type = comp.get("type")
            path = comp.get("path")

            if comp_type == "Unresolved":
                results.append(
                    {
                        "name": name,
                        "type": "UnresolvedComponent",
                        "suppressed": False,
                        "position": -1,
                        "component": name,
                        "component_path": None,
                        "component_parent": parent_component,
                    }
                )
                continue

            if comp_type == "Assembly" and depth_remaining <= 0:
                results.append(
                    {
                        "name": name,
                        "type": "Component",
                        "suppressed": False,
                        "position": -1,
                        "component": name,
                        "component_path": path,
                        "component_parent": parent_component,
                    }
                )
                continue

            for i, feature in enumerate(comp.get("features", [])):
                suppressed = bool(feature.get("suppressed", False))
                if not include_suppressed and suppressed:
                    continue
                results.append(
                    {
                        "name": feature["name"],
                        "type": feature["type"],
                        "suppressed": suppressed,
                        "position": i,
                        "component": name,
                        "component_path": path,
                        "component_parent": parent_component,
                    }
                )

            if comp_type == "Assembly":
                results.extend(
                    self._flatten_assembly_components(
                        comp.get("components", {}),
                        include_suppressed,
                        depth_remaining - 1,
                        name,
                    )
                )

        return results

    #: Default tree items every new part has, selectable like the real ones.
    _DEFAULT_SELECTABLE = ("Front Plane", "Top Plane", "Right Plane", "Origin")

    async def select_feature(
        self, feature_name: str, append: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Mock feature selection, mirroring the real adapter's contract.

        Succeeds only for names the mock is tracking for the active model
        (created features, sketches, default planes); anything else is an
        ERROR naming the feature - never SUCCESS with ``selected: False``.

        Args:
            feature_name (str): The feature name, optionally ``@doc`` qualified.
            append (bool): Add to the current selection. Defaults to False.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active model",
            )
        await asyncio.sleep(self._delays["feature_operation"] / 4)
        self._operation_count += 1

        bare = feature_name.split("@", 1)[0].strip()
        known = (
            {f.name for f in self._features.values()}
            | set(self._sketches)
            | set(self._DEFAULT_SELECTABLE)
        )
        if bare not in known:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Feature not found or could not be selected: {feature_name}",
            )
        if not append:
            self._selection.clear()
        if bare not in self._selection:
            self._selection.append(bare)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "selected": True,
                "feature_name": feature_name,
                "selected_name": bare,
                "entity_type": "mock",
                "selection_count": len(self._selection),
            },
            execution_time=self._delays["feature_operation"] / 4,
        )

    async def get_selected_entities(self) -> AdapterResult[list[dict[str, Any]]]:
        """Mock UI selection — always reports one canned face and one canned edge.

        There's no real UI to read a selection from in mock mode, so this
        returns a stable, plausible-shaped fixture rather than an empty list,
        so callers exercising this tool in tests get realistic field names.

        Returns:
            AdapterResult[list[dict[str, Any]]]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active model",
            )
        if self._selection_cleared and not self._selection:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=[])
        await asyncio.sleep(self._delays["feature_operation"] / 4)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=[
                {
                    "index": 1,
                    "type": "FACE",
                    "bounding_box_mm": {
                        "min": [0.0, 0.0, 0.0],
                        "max": [30.0, 30.0, 0.0],
                    },
                    "center_mm": [15.0, 15.0, 0.0],
                    "area_mm2": 900.0,
                    "normal": [0.0, 0.0, 1.0],
                },
                {
                    "index": 2,
                    "type": "EDGE",
                    "start_mm": [0.0, 0.0, -15.0],
                    "end_mm": [30.0, 0.0, -15.0],
                    "length_mm": 30.0,
                },
            ],
            execution_time=self._delays["feature_operation"] / 4,
        )

    async def select_face_edges(
        self,
        point: list[float] | None = None,
        side: str | None = None,
        plane: str | None = None,
        edge_type: str = "all",
        append: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock face-edge multi-selection on a canned 10 mm block.

        Mirrors the real adapter's contract: the same input validation, the
        same payload shape, and the same failure cases. The block spans
        0..10 mm on every axis; the +Z/-Z faces carry a 2 mm radius hole rim
        once any circle has been sketched, so ``edge_type="circular"``
        behaves like a real drilled part. ``Front Plane`` (z = 0) is the only
        reference plane with a face on it.
        """
        from .solidworks.face_selection import side_vector, validate_face_query

        problem = validate_face_query(point, side, plane, edge_type)
        if problem:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if getattr(self._current_model, "type", "Part") != "Part":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="select_face_edges requires an active part document.",
            )
        await asyncio.sleep(self._delays["feature_operation"] / 4)

        if point is not None:
            normal = self._mock_face_at(point)
            if normal is None:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=f"No face found at point {list(point)} mm.",
                )
        elif side is not None:
            normal = side_vector(side)
        elif plane == "Front Plane":
            normal = (0.0, 0.0, -1.0)
        else:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"No body face lies on {plane!r}.",
            )

        center = [5.0 + 5.0 * c for c in normal]
        has_hole = any(e.startswith("Circle") for e in self._sketch_entity_ids)
        edges: list[dict[str, Any]] = [
            {"curve": "linear", "length_mm": 10.0, "face_index": 0} for _ in range(4)
        ]
        if has_hole and normal[2] != 0:
            edges.append(
                {
                    "curve": "circular",
                    "center_mm": [5.0, 5.0, center[2]],
                    "axis": [0.0, 0.0, 1.0],
                    "radius_mm": 2.0,
                    "face_index": 0,
                }
            )
        edges = [e for e in edges if edge_type == "all" or e["curve"] == edge_type]
        if not edges:
            kind = "" if edge_type == "all" else f"{edge_type} "
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"The selected face has no {kind}edges (face centre {center} mm).",
            )

        if not append:
            self._selection.clear()
        self._selection.extend(f"Edge{i}" for i in range(len(edges)))
        face = {
            "index": 0,
            "center_mm": center,
            "normal": [float(c) for c in normal],
            "area_mm2": 100.0,
            "planar": True,
        }
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "face": face,
                "faces": [face],
                "edge_type": edge_type,
                "edges": edges,
                "selected_edges": len(edges),
                "selection_count": len(self._selection),
            },
            execution_time=self._delays["feature_operation"] / 4,
        )

    def _mock_block_faces(self) -> list[dict[str, Any]]:
        """The canned part's faces, keyed by a fixed ``mock:<n>`` id.

        The same 10 mm block as :meth:`select_face_edges` (0..10 mm on every
        axis); once a circle has been sketched it has a 2 mm radius through
        hole along Z at (5, 5), which makes the ±Z faces two-loop rings.
        """
        has_hole = any(e.startswith("Circle") for e in self._sketch_entity_ids)
        hole_area = math.pi * 2.0**2
        faces: list[dict[str, Any]] = []
        for axis in range(3):
            for sign in (1.0, -1.0):
                normal = [0.0, 0.0, 0.0]
                normal[axis] = sign
                lo = [0.0, 0.0, 0.0]
                hi = [10.0, 10.0, 10.0]
                at = 10.0 if sign > 0 else 0.0
                lo[axis] = hi[axis] = at
                ring = has_hole and axis == 2
                point = [5.0, 5.0, 5.0]
                point[axis] = at
                if ring:
                    point[0] = point[1] = 8.0  # on material, off the hole
                faces.append(
                    {
                        "id": len(faces),
                        "surface": "plane",
                        "area_mm2": round(100.0 - (hole_area if ring else 0.0), 4),
                        "box_mm": {"min": lo, "max": hi},
                        "point_on_face_mm": point,
                        "point_source": "tessellation",
                        "loop_count": 2 if ring else 1,
                        "edge_count": 5 if ring else 4,
                        "normal": normal,
                    }
                )
        if has_hole:
            faces.append(
                {
                    "id": len(faces),
                    "surface": "cylinder",
                    "area_mm2": round(2 * math.pi * 2.0 * 10.0, 4),
                    "box_mm": {"min": [3.0, 3.0, 0.0], "max": [7.0, 7.0, 10.0]},
                    "point_on_face_mm": [7.0, 5.0, 5.0],
                    "point_source": "tessellation",
                    "loop_count": 2,
                    "edge_count": 2,
                    "axis_point_mm": [5.0, 5.0, 0.0],
                    "axis": [0.0, 0.0, 1.0],
                    "radius_mm": 2.0,
                    "convexity": "internal",
                }
            )
        return faces

    @staticmethod
    def _mock_faces_touch(a: dict[str, Any], b: dict[str, Any]) -> bool:
        """Whether two canned faces share an edge."""
        if a["surface"] == "cylinder" or b["surface"] == "cylinder":
            other = b if a["surface"] == "cylinder" else a
            return bool(other["surface"] == "plane" and other["normal"][2] != 0)
        # block planes touch unless they are opposite (parallel)
        return bool(a["normal"] != [-c for c in b["normal"]] and a is not b)

    def _mock_part_check(self, operation: str) -> AdapterResult[dict[str, Any]] | None:
        """The no-document / not-a-part errors list_faces shares with the COM adapter."""
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if getattr(self._current_model, "type", "Part") != "Part":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} requires an active part document.",
            )
        return None

    def _mock_is_assembly(self) -> bool:
        return getattr(self._current_model, "type", "Part") == "Assembly"

    def _mock_study_doc_check(
        self, operation: str
    ) -> AdapterResult[dict[str, Any]] | None:
        """The no-document / not-a-part-or-assembly errors of the simulation tools."""
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if getattr(self._current_model, "type", "Part") not in ("Part", "Assembly"):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} requires an active part or assembly document.",
            )
        return None

    def _mock_component_problem(self, name: str) -> str | None:
        if name in self._components:
            return None
        return (
            f"Component(s) not found: {name}. The assembly holds: "
            f"{', '.join(self._components) or 'nothing'}."
        )

    async def list_faces(
        self,
        surface_type: list[str] | None = None,
        min_area_mm2: float | None = None,
        limit: int = 200,
        component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock face listing for the canned block (see :meth:`_mock_block_faces`).

        Mirrors the real adapter: the same validation, filters before the
        limit, groups and adjacency over the returned faces only, and the
        same error cases.
        """
        from .solidworks.face_selection import (
            group_faces,
            normalize_surface_types,
            validate_face_list_query,
        )

        types = normalize_surface_types(surface_type)
        problem = validate_face_list_query(types, min_area_mm2, limit)
        if problem:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        failure = self._mock_study_doc_check("list_faces")
        if failure:
            return failure
        assembly = self._mock_is_assembly()
        name = str(component).strip() if component is not None else None
        if name is not None and not assembly:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="component applies to an assembly; the active document is a "
                "part, so leave it out.",
            )
        if assembly and not name:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="On an assembly, give component: the instance name of the "
                "component whose faces to list (the assembly holds: "
                f"{', '.join(self._components) or 'nothing'}).",
            )
        if name is not None and (missing := self._mock_component_problem(name)):
            return AdapterResult(status=AdapterResultStatus.ERROR, error=missing)
        await asyncio.sleep(self._delays["feature_operation"] / 4)

        matched = [
            f
            for f in self._mock_block_faces()
            if (types is None or f["surface"] in types)
            and (min_area_mm2 is None or f["area_mm2"] >= min_area_mm2)
        ]
        returned = matched[:limit]
        faces = []
        for index, face in enumerate(returned):
            entry = {k: v for k, v in face.items() if k != "id"}
            entry = {
                "index": index,
                "face_id": f"mock:{face['id']}",
                "body_index": 0,
                "body": "Boss-Extrude1",
                "body_kind": "solid",
                **entry,
                "adjacent_faces": [
                    i
                    for i, other in enumerate(returned)
                    if i != index and self._mock_faces_touch(face, other)
                ],
            }
            if name is not None:
                entry = {"component": name, **entry, "face_id": None}
            faces.append(entry)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "faces": faces,
                "groups": group_faces(faces),
                "face_count": len(matched),
                "returned": len(faces),
                "truncated": len(matched) > len(faces),
            },
            execution_time=self._delays["feature_operation"] / 4,
        )

    async def resolve_face_id(self, face_id: str) -> AdapterResult[dict[str, Any]]:
        """Resolve a ``mock:<n>`` id from :meth:`list_faces` on the canned block.

        The hole's id stops resolving once the part has no circle, like a
        real face whose feature was deleted.
        """
        failure = self._mock_part_check("resolve_face_id")
        if failure:
            return failure
        prefix = "mock:"
        number = face_id[len(prefix) :] if isinstance(face_id, str) else ""
        if not (isinstance(face_id, str) and face_id.startswith(prefix)) or not (
            number.isdigit()
        ):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{face_id!r} is not a face_id from list_faces.",
            )
        faces = {f["id"]: f for f in self._mock_block_faces()}
        face = faces.get(int(number))
        if face is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "That face no longer exists in the active part, or the face_id "
                    "is from another part. Call list_faces again for current ids."
                ),
            )
        entry = {k: v for k, v in face.items() if k != "id"}
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"face_id": face_id, **entry}
        )

    # --- SOLIDWORKS Simulation (linear static) ---
    # Mirrors SolidWorksSimulationMixin (solidworks/simulation.py): the same
    # validation, errors and payloads, with studies kept per mock part. The
    # results are a simple axial estimate on the canned 10 mm block (load /
    # area, stretch = F L / E A) - consistent, not engineering truth.

    #: E (MPa), Poisson's ratio, yield (MPa) for the mock material library.
    _MOCK_MATERIAL_PROPERTIES: dict[str, tuple[float, float, float | None]] = {
        "AISI 1020": (200000.0, 0.29, 351.571),
        "AISI 304": (190000.0, 0.29, 206.807),
        "6061-T6 (SS)": (69000.0, 0.33, 275.0),
        "ABS": (2000.0, 0.394, None),
    }

    def _mock_sim(self) -> dict[str, Any]:
        """This part's studies: ``{"studies": [...], "active": index}``."""
        if not hasattr(self, "_sim_parts"):
            self._sim_parts: dict[str, dict[str, Any]] = {}
        return self._sim_parts.setdefault(
            self._mock_doc_key(), {"studies": [], "active": -1}
        )

    def _mock_study(
        self, study: str | None
    ) -> tuple[dict[str, Any] | None, AdapterResult[dict[str, Any]] | None]:
        sim = self._mock_sim()
        studies = sim["studies"]
        if study is None:
            if sim["active"] < 0:
                return None, AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error="The active part has no simulation study; call create_study first.",
                )
            return studies[sim["active"]], None
        for entry in studies:
            if entry["name"] == study:
                return entry, None
        names = ", ".join(s["name"] for s in studies) or "none"
        return None, AdapterResult(
            status=AdapterResultStatus.ERROR,
            error=f"No study named {study!r} (studies: {names}).",
        )

    def _mock_part_material(self) -> str | None:
        if self._mock_is_assembly():
            return "per component"
        assigned = getattr(self, "_materials", {}).get(self._mock_doc_key())
        return assigned["name"] if assigned else None

    def _mock_resolve_faces(
        self, faces: list[Any]
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Resolve face ids / mm points on the canned block, all or nothing.

        On an assembly each item is ``{"component", "point_mm"}`` and resolves
        on that component's canned block.
        """
        from .solidworks.simulation import validate_faces
        from .solidworks.simulation_assembly import check_items_for_document

        try:
            items = validate_faces(faces)
            check_items_for_document(items, self._mock_is_assembly())
        except ValueError as exc:
            return [], str(exc)
        if self._mock_is_assembly():
            out = []
            for item in items:
                missing = self._mock_component_problem(item["component"])
                if missing:
                    return [], missing
                found, error = self._mock_resolve_part_items([item["point_mm"]])
                if error:
                    return [], (
                        f"Face {item!r}: no face of {item['component']} at "
                        f"{item['point_mm']} mm (its own part coordinates)."
                    )
                out.append(
                    {
                        "component": item["component"],
                        **{k: v for k, v in found[0].items() if k != "face_id"},
                    }
                )
            return out, None
        return self._mock_resolve_part_items(items)

    def _mock_resolve_part_items(
        self, items: list[Any]
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Resolve validated part items on the canned block."""
        block = self._mock_block_faces()
        resolved = []
        for item in items:
            match = None
            if isinstance(item, str):
                if item.startswith("mock:") and item[5:].isdigit():
                    match = next((f for f in block if f["id"] == int(item[5:])), None)
            else:
                match = next(
                    (
                        f
                        for f in block
                        if all(
                            abs(a - b) <= 1e-6
                            for a, b in zip(f["point_on_face_mm"], item, strict=True)
                        )
                    ),
                    None,
                )
                normal = self._mock_face_at(item) if match is None else None
                if normal is not None:
                    match = next(
                        (f for f in block if f.get("normal") == list(normal)), None
                    )
            if match is None:
                return [], (
                    f"Face {item!r} is not a face of the active part (use a "
                    "face_id from list_faces or a point on the face, mm)."
                )
            resolved.append(
                {
                    "face_id": f"mock:{match['id']}",
                    "surface": match["surface"],
                    "area_mm2": match["area_mm2"],
                }
            )
        return resolved, None

    async def create_study(
        self,
        name: str,
        study_type: str = "static",
        adaptive: str = "none",
        modes: int | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock creating a static, frequency or buckling study on the active part."""
        from .solidworks.simulation import (
            normalize_adaptive,
            normalize_study_type,
            validate_study_name,
        )
        from .solidworks.simulation_modes import check_adaptive, normalize_modes

        try:
            name = validate_study_name(name)
            kind = normalize_study_type(study_type)
            method = normalize_adaptive(adaptive)
            check_adaptive(kind, method)
            count = normalize_modes(kind, modes)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_study_doc_check("create_study")
        if failure:
            return failure
        sim = self._mock_sim()
        if any(s["name"] == name for s in sim["studies"]):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"A study named {name!r} already exists.",
            )
        sim["studies"].append(
            {
                "name": name,
                "fixtures": [],
                "loads": [],
                "mesh": None,
                "results": None,
                "adaptive": method,
                "study_type": kind,
                "modes": count,
            }
        )
        sim["active"] = len(sim["studies"]) - 1
        settings: dict[str, Any] = {"method": method}
        if method == "h":  # SOLIDWORKS' defaults, as read back live
            settings.update(target_accuracy=2, accuracy_bias=0.5, max_loops=3)
        created: dict[str, Any] = {
            "name": name,
            "study_type": kind,
            "material": self._mock_part_material(),
            "adaptive": settings,
            "body_treatment": "solid",
            "shell_count": 0,
        }
        if count is not None:
            created["modes"] = count
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=created)

    @staticmethod
    def _mock_noted(entry: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
        """A load reply, with the pre-stress note on a frequency study."""
        from .solidworks.simulation_modes import with_prestress_note

        return with_prestress_note(data, entry.get("study_type", "static"))

    async def set_study_material(
        self,
        material_name: str,
        database: str | None = None,
        study: str | None = None,
        component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock applying a library material to the study and the part."""
        failure = self._mock_study_doc_check("set_study_material")
        if failure:
            return failure
        assembly = self._mock_is_assembly()
        if component is not None and not assembly:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="component applies to an assembly; the active document is a "
                "part.",
            )
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        if assembly:
            return self._mock_component_material(
                entry, material_name, database, component
            )
        empty = not entry["fixtures"] and not entry["loads"]
        lost = [
            what
            for key, what in (
                ("events", "fatigue events"),
                ("mesh_controls", "mesh controls"),
                ("beams_changed", "beam settings"),
            )
            if entry.get(key)
        ]
        if empty and lost:
            from .solidworks.simulation import material_loss_message

            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=material_loss_message(entry["name"], lost),
            )
        applied = await self.set_material(material_name, database)
        if not applied.is_success:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=applied.error)
        if empty:  # the study is made again, without a mesh
            entry["mesh"] = None
        name = applied.data["material"]
        e, nu, yld = self._MOCK_MATERIAL_PROPERTIES.get(name, (None, None, None))
        entry["results"] = None
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "material": name,
                "database": applied.data["database"],
                "elastic_modulus_mpa": e,
                "poisson_ratio": nu,
                "yield_strength_mpa": yld,
                "study_recreated": empty,
            },
        )

    def _mock_component_material(
        self,
        entry: dict[str, Any],
        material_name: str,
        database: str | None,
        component: str | None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a material on one component of an assembly study, or on all."""
        name = str(material_name or "").strip()
        if name not in self._MOCK_MATERIAL_PROPERTIES:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Material {name!r} not found; use list_available_materials.",
            )
        if component is not None and (
            missing := self._mock_component_problem(component)
        ):
            return AdapterResult(status=AdapterResultStatus.ERROR, error=missing)
        targets = [component] if component is not None else list(self._components)
        materials = entry.setdefault("materials", {})
        for target in targets:
            materials[target] = name
        entry["results"] = None
        e, nu, yld = self._MOCK_MATERIAL_PROPERTIES[name]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "material": name,
                "database": database or "SOLIDWORKS Materials",
                "components": targets,
                "elastic_modulus_mpa": e,
                "poisson_ratio": nu,
                "yield_strength_mpa": yld,
            },
        )

    async def add_fixture(
        self,
        faces: list[Any],
        fixture_type: str = "fixed",
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock adding a fixture (fixed, immovable, roller, hinge or symmetry)."""
        from .solidworks.simulation import (
            FIXTURE_LABELS,
            check_fixture_surfaces,
            normalize_fixture_type,
        )

        try:
            kind = normalize_fixture_type(fixture_type)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_study_doc_check("add_fixture")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        resolved, error = self._mock_resolve_faces(faces)
        if error:
            error = self._mock_beam_face(entry, faces) or error
            return AdapterResult(status=AdapterResultStatus.ERROR, error=error)
        try:
            check_fixture_surfaces(kind, resolved)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        name = self._mock_item_name(entry, FIXTURE_LABELS[kind])
        entry["fixtures"].append({"faces": resolved, "type": kind, "name": name})
        entry["results"] = None
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "name": name,
                "fixture_type": kind,
                "faces": resolved,
            },
        )

    async def add_contact_set(
        self,
        faces_a: list[Any],
        faces_b: list[Any],
        contact_type: str = "no_penetration",
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock adding a contact set between two components of an assembly."""
        from .solidworks.simulation import validate_faces
        from .solidworks.simulation_assembly import (
            ASSEMBLY_ONLY,
            check_contact_components,
            check_contact_for_study,
            check_items_for_document,
            normalize_contact_type,
        )

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            kind = normalize_contact_type(contact_type)
            items_a = validate_faces(faces_a)
            items_b = validate_faces(faces_b)
        except ValueError as exc:
            return _error(str(exc))
        failure = self._mock_study_doc_check("add_contact_set")
        if failure:
            return failure
        if not self._mock_is_assembly():
            return _error(ASSEMBLY_ONLY.format(operation="add_contact_set"))
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        try:
            check_items_for_document(items_a + items_b, True)
            check_contact_components(items_a, items_b)
            check_contact_for_study(kind, entry.get("study_type", "static"))
        except ValueError as exc:
            return _error(str(exc))
        resolved_a, error = self._mock_resolve_faces(items_a)
        if error:
            return _error(error)
        resolved_b, error = self._mock_resolve_faces(items_b)
        if error:
            return _error(error)
        contacts = entry.setdefault("contacts", [])
        name = self._mock_item_name(entry, "Contact Set")
        contacts.append(
            {"type": kind, "faces_a": resolved_a, "faces_b": resolved_b, "name": name}
        )
        entry["results"] = None
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "name": name,
                "contact_type": kind,
                "faces_a": resolved_a,
                "faces_b": resolved_b,
                "contact_set_count": len(contacts),
            },
        )

    @staticmethod
    def _mock_item_name(entry: dict[str, Any], label: str) -> str:
        """``<label>-<n>``, numbered per label as SOLIDWORKS does."""
        counters = entry.setdefault("counters", {})
        counters[label] = counters.get(label, 0) + 1
        return f"{label}-{counters[label]}"

    def _mock_setup_items(self, entry: dict[str, Any]) -> list[dict[str, Any]]:
        """The study's items as ``list_study_setup`` gives them, with ``_where``."""
        from .solidworks.simulation_setup import setup_item

        items = []
        for i, fixture in enumerate(entry["fixtures"]):
            row = setup_item(
                fixture["name"], "fixture", fixture["type"], len(fixture["faces"]), 0
            )
            items.append({**row, "_where": ("fixtures", i)})
        for i, load in enumerate(entry["loads"]):
            row = setup_item(load["name"], "load", load["kind"], load["entities"], 0)
            items.append({**row, "_where": ("loads", i)})
        for i, contact in enumerate(entry.get("contacts", [])):
            count = len(contact["faces_a"]) + len(contact["faces_b"])
            row = setup_item(contact["name"], "contact_set", contact["type"], count, 0)
            items.append({**row, "_where": ("contacts", i)})
        for i, connector in enumerate(entry.get("connectors", [])):
            row = setup_item(connector["name"], "connector", connector["type"], 2, 0)
            items.append({**row, "_where": ("connectors", i)})
        for i, control in enumerate(entry.get("mesh_controls", [])):
            row = setup_item(
                control["name"],
                "mesh_control",
                "mesh_control",
                control["entities"],
                None,
            )
            items.append({**row, "_where": ("mesh_controls", i)})
        return items

    async def list_study_setup(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock listing a study's fixtures, loads, contacts, connectors and controls."""
        from .solidworks.simulation_setup import kind_counts, public

        failure = self._mock_study_doc_check("list_study_setup")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        items = public(self._mock_setup_items(entry))
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"study": entry["name"], "items": items, "counts": kind_counts(items)},
        )

    async def remove_study_item(
        self, name: str, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock removing a study item by name; results are kept but stale."""
        from .solidworks.simulation_setup import (
            find_item,
            kind_counts,
            public,
            validate_item_name,
        )

        try:
            wanted = validate_item_name(name)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_study_doc_check("remove_study_item")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        try:
            item = find_item(self._mock_setup_items(entry), wanted, entry["name"])
        except LookupError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        key, index = item["_where"]
        del entry[key][index]
        left = public(self._mock_setup_items(entry))
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "removed": {k: item[k] for k in ("name", "kind", "type")},
                "counts": kind_counts(left),
                "results_stale": entry["results"] is not None,
            },
        )

    def _mock_connector_gate(
        self, operation: str, study: str | None
    ) -> tuple[dict[str, Any] | None, AdapterResult[dict[str, Any]] | None]:
        """The document, assembly and study checks of the connector tools."""
        from .solidworks.simulation_assembly import ASSEMBLY_ONLY

        failure = self._mock_study_doc_check(operation)
        if failure:
            return None, failure
        if not self._mock_is_assembly():
            return None, AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=ASSEMBLY_ONLY.format(operation=operation),
            )
        return self._mock_study(study)

    def _mock_add_connector(
        self, entry: dict[str, Any], kind: str, data: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        found = entry.setdefault("connectors", [])
        number = sum(1 for c in found if c["type"] == kind) + 1
        name = f"{'Bolt' if kind == 'bolt' else 'Pin'} Connector-{number}"
        found.append({"name": name, "type": kind, "entities": 2})
        entry["results"] = None
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "name": name,
                **data,
                "connector_count": len(found),
            },
        )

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
        """Mock a bolt between two components (rim points on the canned blocks)."""
        from .solidworks.simulation_connectors import (
            joins,
            no_contact_message,
            validate_bolt,
        )

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            bolt = validate_bolt(
                head_edge,
                nut_edge,
                shank_diameter_mm,
                head_diameter_mm,
                preload_n,
                material,
            )
        except ValueError as exc:
            return _error(str(exc))
        entry, problem = self._mock_connector_gate("add_bolt_connector", study)
        if problem:
            return problem
        assert entry is not None
        head, nut = bolt["head"]["component"], bolt["nut"]["component"]
        sides = [
            (
                {f["component"] for f in c["faces_a"]},
                {f["component"] for f in c["faces_b"]},
            )
            for c in entry.get("contacts", [])
        ]
        if not joins(sides, head, nut):
            return _error(no_contact_message(head, nut))
        for item in (bolt["head"], bolt["nut"]):
            _found, error = self._mock_resolve_faces([item])
            if error:
                return _error(error)
        shank = bolt["shank_diameter_mm"]
        return self._mock_add_connector(
            entry,
            "bolt",
            {
                "shank_diameter_mm": shank,
                "head_diameter_mm": bolt["head_diameter_mm"] or 1.5 * shank,
                "preload_n": bolt["preload_n"],
                "preload_type": "axial",
                "material": bolt["material"],
                "head_edge": {"component": head, "radius_mm": shank / 2},
                "nut_edge": {"component": nut, "radius_mm": shank / 2},
            },
        )

    async def add_pin_connector(
        self,
        faces_a: list[Any],
        faces_b: list[Any],
        keyed: bool = False,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a pin between two components."""
        from .solidworks.simulation import validate_faces
        from .solidworks.simulation_assembly import (
            check_contact_components,
            check_items_for_document,
        )

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            items_a = validate_faces(faces_a)
            items_b = validate_faces(faces_b)
        except ValueError as exc:
            return _error(str(exc))
        entry, problem = self._mock_connector_gate("add_pin_connector", study)
        if problem:
            return problem
        assert entry is not None
        try:
            check_items_for_document(items_a + items_b, True)
            check_contact_components(items_a, items_b)
        except ValueError as exc:
            return _error(str(exc).replace("a contact set", "a pin"))
        resolved_a, error = self._mock_resolve_faces(items_a)
        if error:
            return _error(error)
        resolved_b, error = self._mock_resolve_faces(items_b)
        if error:
            return _error(error)
        return self._mock_add_connector(
            entry,
            "pin",
            {"keyed": bool(keyed), "faces_a": resolved_a, "faces_b": resolved_b},
        )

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
        """Mock adding a force (N), a pressure (MPa) or a torque (N·m) on faces, or a force on beams."""
        from .solidworks.simulation import LOAD_LABELS, LOAD_UNITS, normalize_load
        from .solidworks.simulation_beams import validate_beam_load
        from .solidworks.simulation_setup import (
            check_torque_request,
            normalize_axis_name,
        )

        try:
            kind, amount, where = normalize_load(load_type, value, direction)
            axis_name = normalize_axis_name(axis)
            check_torque_request(kind, bool(per_length), axis_name)
            on_beams = validate_beam_load(faces, beams, kind, where, bool(per_length))
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_study_doc_check("add_load")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        if where != "normal" and where not in (
            "Front Plane",
            "Top Plane",
            "Right Plane",
        ):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"No reference plane named {where!r}.",
            )
        if on_beams is not None:
            return self._mock_beam_load(
                entry, on_beams, amount, where, bool(reverse), bool(per_length)
            )
        assert faces is not None
        resolved, error = self._mock_resolve_faces(faces)
        if error:
            error = self._mock_beam_face(entry, faces) or error
            return AdapterResult(status=AdapterResultStatus.ERROR, error=error)
        torque = None
        if kind == "torque":
            torque, error = self._mock_torque_axis(resolved, axis_name)
            if error:
                return AdapterResult(status=AdapterResultStatus.ERROR, error=error)
        total = {
            "force": amount,
            "pressure": amount * sum(f["area_mm2"] for f in resolved),
            "torque": 0.0,  # a torque adds no force to the reaction
        }[kind]
        name = self._mock_item_name(entry, LOAD_LABELS[kind])
        entry["loads"].append(
            {"kind": kind, "force_n": total, "name": name, "entities": len(resolved)}
        )
        entry["results"] = None
        payload = {
            "study": entry["name"],
            "name": name,
            "load_type": kind,
            "value": amount,
            "units": LOAD_UNITS[kind],
            "direction": where,
            "reverse": bool(reverse),
            "faces": resolved,
        }
        if torque is not None:
            from .solidworks.simulation_setup import torque_payload

            payload = torque_payload(payload, *torque)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=self._mock_noted(entry, payload),
        )

    def _mock_torque_axis(
        self, resolved: list[dict[str, Any]], axis_name: str | None
    ) -> tuple[tuple[str, bool, dict[str, Any] | None] | None, str | None]:
        """``((name, created, geometry), None)`` or ``(None, error)``.

        A named axis must be one ``create_axis`` made; otherwise the faces
        must be coaxial cylinders of the canned part, and a new ``AxisN`` is
        made through them, as the live adapter does.
        """
        from .solidworks.simulation_setup import torque_axis

        if axis_name is not None:
            if axis_name not in self._axes:
                return None, (
                    f"No reference axis named {axis_name!r}; create one with "
                    "create_axis or leave axis out to turn about the faces' "
                    "cylinder."
                )
            return (axis_name, False, None), None
        if self._mock_is_assembly():
            return None, (
                "On an assembly a torque needs axis: the name of a reference "
                "axis of the assembly (create_axis)."
            )
        block = {f"mock:{f['id']}": f for f in self._mock_block_faces()}
        described = [
            {**block.get(f["face_id"], {}), "face_id": f["face_id"]} for f in resolved
        ]
        try:
            geometry = torque_axis(described)
        except ValueError as exc:
            return None, str(exc)
        self._axes.append(f"Axis{len(self._axes) + 1}")
        self._feature_tree_count += 1
        return (self._axes[-1], True, geometry), None

    async def add_thermal_load(
        self,
        faces: list[Any],
        load_type: str,
        value: float,
        ambient_c: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a thermal load on a thermal study."""
        from .solidworks.simulation import validate_faces
        from .solidworks.simulation_thermal import THERMAL_LOADS, thermal_request

        try:
            validate_faces(faces)
            request = thermal_request(load_type, value, ambient_c)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_study_doc_check("add_thermal_load")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        if entry.get("study_type") != "thermal":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Study {entry['name']!r} is not a thermal study; create one with "
                "create_study(study_type='thermal').",
            )
        resolved, error = self._mock_resolve_faces(faces)
        if error:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=error)
        kind = request["load_type"]
        name = self._mock_item_name(entry, THERMAL_LOADS[kind][1])
        entry["loads"].append(
            {
                "kind": kind,
                "force_n": 0.0,
                "name": name,
                "entities": len(resolved),
                "value": request["value"],
                "ambient_c": request["ambient_c"],
            }
        )
        entry["results"] = None
        data: dict[str, Any] = {
            "study": entry["name"],
            "name": name,
            "load_type": kind,
            "value": request["value"],
            "unit": THERMAL_LOADS[kind][2],
            "faces": resolved,
            "thermal_loads": self._mock_thermal_kinds(entry),
        }
        if kind == "convection":
            data["ambient_c"] = request["ambient_c"]
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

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
        """Mock a constant-amplitude fatigue event."""
        from .solidworks.simulation_fatigue import fatigue_request

        try:
            request = fatigue_request(
                static_study,
                cycles,
                loading,
                loading_ratio,
                scale,
                strength_reduction_factor,
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_study_doc_check("add_fatigue_event")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        if entry.get("study_type") != "fatigue":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Study {entry['name']!r} is not a fatigue study; create one with "
                "create_study(study_type='fatigue').",
            )
        static, problem = self._mock_study(request["static_study"])
        if problem:
            return problem
        assert static is not None
        if static.get("study_type", "static") != "static":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Study {static['name']!r} is not a static study: a fatigue "
                "event cycles a solved static study.",
            )
        if request["strength_reduction_factor"] is not None:
            entry["kf"] = request["strength_reduction_factor"]
        events = entry.setdefault("events", [])
        events.append({**request, "static_study": static["name"]})
        entry["results"] = None
        reply: dict[str, Any] = {
            "study": entry["name"],
            "event": f"Event-{len(events)}",
            "static_study": static["name"],
            "cycles": request["cycles"],
            "loading": request["loading"],
            "scale": request["scale"],
        }
        if request["loading_ratio"] is not None:
            reply["loading_ratio"] = request["loading_ratio"]
        reply["strength_reduction_factor"] = entry.get("kf", 1.0)
        reply["events"] = len(events)
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=reply)

    async def create_route(
        self,
        connector_path: str,
        points_mm: list[list[float]],
        configuration: str = "",
        relative_to_stub: bool = True,
        end_component: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Model the sample connector with a 10 mm stub and 5 mm fillets."""
        from itertools import pairwise

        from .solidworks.component_transform import apply
        from .solidworks.routing import UNSAVED, _mm, route_points, validate_route

        failure = self._mock_assembly_check("create_route")
        if failure:
            return failure
        model = self._current_model
        if not model.path or model.path.startswith("Mock://"):
            return AdapterResult(status=AdapterResultStatus.ERROR, error=UNSAVED)
        try:
            validate_route(connector_path, points_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        stub = [0.0, 0.0, -33.71]
        points = route_points(stub, points_mm, relative_to_stub)
        face = [0, 0, -23.71]
        path = [face, stub, *points]
        end_stub = None
        if end_component is not None:
            if end_component not in self._components:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=f"Unknown top-level end_component: {end_component!r}.",
                )
            _, (matrix, origin) = self._mock_component(end_component)
            end_stub, end_face = route_points(
                origin, [apply(matrix, p) for p in (stub, face)], True
            )
            path.extend([end_stub, end_face])
        legs = [
            [y - x for x, y in zip(start, end, strict=True)]
            for start, end in pairwise(path)
        ]
        lengths = [math.hypot(*leg) for leg in legs]
        length = sum(lengths)
        bends = 0
        for i, (first, second) in enumerate(pairwise(legs)):
            product = lengths[i] * lengths[i + 1]
            if product:
                angle = math.acos(
                    max(-1, min(1, math.sumprod(first, second) / product))
                )
                setback = 5 * math.tan(angle / 2)
                if 1e-6 < setback <= min(lengths[i], lengths[i + 1]) / 2 + 1e-9:
                    length += 5 * angle - 2 * setback
                    bends += 1
        model.properties = model.properties or {}
        routes = model.properties.setdefault("routes", [])
        name = f"Harness{len(routes) + 1}-1"
        segment = {
            "id": 1,
            "sketch_segment_count": len(legs) + bends,
            "length_mm": length,
            "route_type": 0,
            "route_type_name": "electrical",
            "bend_radius_mm": 5.0,
        }
        routes.append(
            {
                "component": name,
                "path": os.path.join(os.path.dirname(model.path), name + ".sldasm"),
                "segments": [segment],
                "length_mm": length,
                "wires": [],
            }
        )
        self._components.append(name)
        self._mark_modified()
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "component": name,
                "connector_path": connector_path,
                "stub_end_mm": stub,
                "end_component": end_component,
                "end_stub_mm": _mm(end_stub) if end_stub is not None else None,
                "points_mm": points,
                "segment_count": 1,
                "length_mm": length,
            },
        )

    async def list_routes(self) -> AdapterResult[dict[str, Any]]:
        """Return this assembly's recorded electrical harnesses."""
        from copy import deepcopy

        failure = self._mock_assembly_check("list_routes")
        if failure:
            return failure
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "routes": deepcopy(
                    (self._current_model.properties or {}).get("routes", [])
                )
            },
        )

    # ---- motion studies --------------------------------------------------------

    def _mock_assembly_check(
        self, operation: str
    ) -> AdapterResult[dict[str, Any]] | None:
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if getattr(self._current_model, "type", "Part") != "Assembly":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} works on an assembly.",
            )
        return None

    def _mock_motion_study(
        self, study: str | None
    ) -> tuple[dict[str, Any] | None, AdapterResult[dict[str, Any]] | None]:
        studies = getattr(self, "_motion_studies", {})
        if study is None and studies:
            return list(studies.values())[-1], None
        if study in studies:
            return studies[study], None
        return None, AdapterResult(
            status=AdapterResultStatus.ERROR,
            error=f"No motion study named {study!r}; the assembly has: "
            f"{', '.join(studies) or 'none'}.",
        )

    def _mock_is_fixed(self, name: str) -> bool:
        state = self._component_states.get(name, {})
        if "fixed" in state:
            return bool(state["fixed"])
        return bool(self._components) and name == self._components[0]

    async def create_motion_study(
        self, name: str, duration_s: float, gravity: str | None = "-y"
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a Motion Analysis study."""
        from .solidworks.motion_study import gravity_conflict, motion_request

        try:
            request = motion_request(name, duration_s, gravity)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_assembly_check("create_motion_study")
        if failure:
            return failure
        studies = self.__dict__.setdefault("_motion_studies", {})
        before = studies.pop(request["name"], None)
        if before is None:
            studies[request["name"]] = {**request, "motors": {}, "calculated": False}
        else:  # an existing study is reused: it keeps its motors and gravity
            studies[request["name"]] = before
            if before["gravity"] not in (None, request["gravity"]):
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=gravity_conflict(
                        request["name"],
                        f"gravity {before['gravity']} (Gravity)",
                        request["gravity"],
                    ),
                )
            before.update(request, calculated=False)
        gravity_reply = None
        if request["gravity"] is not None:
            gravity_reply = {
                "direction": request["gravity"],
                "strength_m_s2": 9.80665,
                "feature": "Gravity",
            }
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": request["name"],
                "study_type": "motion_analysis",
                "duration_s": request["duration_s"],
                "gravity": gravity_reply,
            },
        )

    async def add_motion_motor(
        self,
        component_name: str,
        face_point_mm: list[float],
        speed_rpm: float | None = None,
        study: str | None = None,
        profile: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a motor (any face fits; only rotary motors turn the mock part)."""
        from .solidworks.motion_study import motor_request

        try:
            request = motor_request(component_name, face_point_mm, speed_rpm, profile)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_assembly_check("add_motion_motor")
        if failure:
            return failure
        entry, problem = self._mock_motion_study(study)
        if problem:
            return problem
        assert entry is not None
        problem_text = self._mock_component_problem(request["component"])
        if problem_text:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem_text)
        if self._mock_is_fixed(request["component"]):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{request['component']} is fixed, so a motor cannot move it: "
                "mate it so it can move (e.g. concentric for a hinge) and float "
                "it with set_component_state.",
            )
        relative = request["relative_to"]
        problem_text = relative and self._mock_component_problem(relative)
        if problem_text:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem_text)
        entry["motors"][request["component"]] = request
        entry["calculated"] = False
        values = {
            k: v
            for k, v in request.items()
            if k not in ("component", "point", "motor_type", "motion", "relative_to")
        }
        if "speed_rpm" in values:
            values["speed_rad_s"] = round(values["speed_rpm"] * 2 * math.pi / 60, 6)
        kind = "Rotary" if request["motor_type"] == "rotary" else "Linear"
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "motor": f"{kind}Motor{len(entry['motors'])}",
                "component": request["component"],
                "motor_type": request["motor_type"],
                "motion": request["motion"],
                "relative_to": relative,
                **values,
            },
        )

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
        """Mock a linear spring (recorded; the mock's motion ignores it)."""
        from .solidworks.motion_study import spring_request

        try:
            request = spring_request(
                component_a,
                face_point_a_mm,
                component_b,
                face_point_b_mm,
                stiffness_n_mm,
                free_length_mm,
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_assembly_check("add_motion_spring")
        if failure:
            return failure
        entry, problem = self._mock_motion_study(study)
        if problem:
            return problem
        assert entry is not None
        for name, _point in request["ends"]:
            problem_text = self._mock_component_problem(name)
            if problem_text:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR, error=problem_text
                )
        springs = entry.setdefault("springs", [])
        springs.append(request)
        entry["calculated"] = False
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "spring": f"LinearSpring{len(springs)}",
                "components": [name for name, _point in request["ends"]],
                "stiffness_n_mm": request["stiffness_n_mm"],
                "free_length_mm": request["free_length_mm"],
            },
        )

    async def add_motion_force(
        self,
        component_name: str,
        face_point_mm: list[float],
        force_n: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a constant force (recorded; the mock's motion ignores it)."""
        from .solidworks.motion_study import force_request

        try:
            request = force_request(component_name, face_point_mm, force_n)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_assembly_check("add_motion_force")
        if failure:
            return failure
        entry, problem = self._mock_motion_study(study)
        if problem:
            return problem
        assert entry is not None
        problem_text = self._mock_component_problem(request["component"])
        if problem_text:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem_text)
        forces = entry.setdefault("forces", [])
        forces.append(request)
        entry["calculated"] = False
        sign = -1.0 if request["force_n"] < 0 else 1.0
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "force": f"Force{len(forces)}",
                "component": request["component"],
                "force_n": request["force_n"],
                "direction": [0.0, sign, 0.0],
            },
        )

    async def add_motion_torque(
        self,
        component_name: str,
        face_point_mm: list[float],
        torque_n_m: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a constant torque (recorded; the mock's motion ignores it)."""
        from .solidworks.motion_study import torque_request

        try:
            request = torque_request(component_name, face_point_mm, torque_n_m)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        entry, problem = self._mock_motion_entry("add_motion_torque", study)
        if problem:
            return problem
        assert entry is not None
        problem_text = self._mock_component_problem(request["component"])
        if problem_text:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem_text)
        torques = entry.setdefault("torques", [])
        torques.append(request)
        entry["calculated"] = False
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "torque": f"Torque{len(torques)}",
                "component": request["component"],
                "torque_n_m": request["torque_n_m"],
            },
        )

    async def add_motion_damper(
        self,
        component_a: str,
        face_point_a_mm: list[float],
        component_b: str,
        face_point_b_mm: list[float],
        damping_n_s_mm: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a linear damper (recorded; the mock's motion ignores it)."""
        from .solidworks.motion_study import damper_request

        try:
            request = damper_request(
                component_a,
                face_point_a_mm,
                component_b,
                face_point_b_mm,
                damping_n_s_mm,
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        entry, problem = self._mock_motion_entry("add_motion_damper", study)
        if problem:
            return problem
        assert entry is not None
        for name, _point in request["ends"]:
            problem_text = self._mock_component_problem(name)
            if problem_text:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR, error=problem_text
                )
        dampers = entry.setdefault("dampers", [])
        dampers.append(request)
        entry["calculated"] = False
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "damper": f"LinearDamper{len(dampers)}",
                "components": [name for name, _point in request["ends"]],
                "damping_n_s_mm": request["damping_n_s_mm"],
            },
        )

    def _mock_motion_entry(
        self, operation: str, study: str | None
    ) -> tuple[dict[str, Any] | None, AdapterResult[dict[str, Any]] | None]:
        failure = self._mock_assembly_check(operation)
        if failure:
            return None, failure
        return self._mock_motion_study(study)

    async def run_motion_study(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock calculating a motion study."""
        from .solidworks.motion_study import FPS

        failure = self._mock_assembly_check("run_motion_study")
        if failure:
            return failure
        entry, problem = self._mock_motion_study(study)
        if problem:
            return problem
        assert entry is not None
        entry["calculated"] = True
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "duration_s": entry["duration_s"],
                "frames": max(1, math.ceil(entry["duration_s"] * FPS - 1e-9)),
                "features": len(entry["motors"])
                + len(entry.get("springs", []))
                + len(entry.get("forces", []))
                + len(entry.get("torques", []))
                + len(entry.get("dampers", []))
                + (entry["gravity"] is not None),
                "solve_seconds": 0.01,
            },
        )

    async def get_motion_results(
        self,
        components: list[str],
        study: str | None = None,
        max_samples: int = 50,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock motion: motored components turn about z, free unmated ones fall."""
        from .solidworks.motion_study import MAX_SAMPLES

        names = [str(c).strip() for c in (components or []) if str(c).strip()]
        if not names:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="components must name one or more components.",
            )
        if (
            isinstance(max_samples, bool)
            or not isinstance(max_samples, int)
            or not 2 <= max_samples <= MAX_SAMPLES
        ):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"max_samples must be a whole number from 2 to {MAX_SAMPLES}.",
            )
        return self._mock_motion_results(names, study, max_samples)

    async def trace_motion_point(
        self,
        component_name: str,
        point_mm: list[float] | None = None,
        study: str | None = None,
        samples: int | None = None,
        reference_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Trace the same simulated motion as get_motion_results."""
        from .solidworks.motion_study import trace_request
        from .solidworks.simulation import _invalid

        try:
            name, point, reference = trace_request(
                component_name, point_mm, samples, reference_mm
            )
        except ValueError as exc:
            return _invalid(str(exc))
        return self._mock_motion_results([name], study, samples, point, reference)

    def _mock_motion_results(
        self,
        names: list[str],
        study: str | None,
        samples: int | None,
        point: list[float] | None = None,
        reference: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        from .solidworks import component_transform as ct
        from .solidworks.motion_study import (
            GRAVITY_DIRECTIONS,
            UNCHECKED,
            frame_times,
            point_trace,
            sample,
            summary,
            trace_times,
            track,
        )

        failure = self._mock_assembly_check(
            "get_motion_results" if point is None else "trace_motion_point"
        )
        if failure:
            return failure
        entry, problem = self._mock_motion_study(study)
        if problem:
            return problem
        assert entry is not None
        for name in names:
            problem_text = self._mock_component_problem(name)
            if problem_text:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR, error=problem_text
                )
        if not entry["calculated"]:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Motion study {entry['name']!r} has no results; call "
                "run_motion_study first.",
            )
        mated = {c for mate in self._mates for c in mate["components"]}
        times = (
            frame_times(entry["duration_s"])
            if point is None
            else trace_times(entry["duration_s"], samples)
        )
        results = {}
        for name in names:
            _, (placement, start) = self._mock_component(name)
            falls = not self._mock_is_fixed(name) and name not in mated
            transforms = []
            for t in times:
                # The mock motor turns about the component's own Z axis.
                angle = self._mock_turn(entry["motors"], name, t)
                turn = ct.rotation_matrix([0.0, 0.0, angle])
                matrix = [
                    [sum(row[k] * turn[k][j] for k in range(3)) for j in range(3)]
                    for row in placement
                ]
                origin = list(start)
                if entry["gravity"] is not None and falls:
                    axis, reverse = GRAVITY_DIRECTIONS[entry["gravity"]]
                    origin[axis] += (-1 if reverse else 1) * 9806.65 * t * t / 2
                transforms.append(ct.to_array(matrix, origin))
            if point is not None:
                return AdapterResult(
                    status=AdapterResultStatus.SUCCESS,
                    data=point_trace(
                        entry["name"], name, point, reference, times, transforms
                    ),
                )
            assert samples is not None
            rows = track(transforms, times)
            results[name] = {**summary(rows), "frames": sample(rows, samples)}
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "duration_s": entry["duration_s"],
                "components": results,
                **UNCHECKED,
            },
        )

    @staticmethod
    def _mock_turn(
        motors: dict[str, Any], name: str, t: float, seen: frozenset[str] = frozenset()
    ) -> float:
        """Degrees rotary motors have turned ``name`` at ``t``, with its base's."""
        from .solidworks.motion_study import motor_travel

        request = motors.get(name)
        if name in seen or request is None or request["motor_type"] != "rotary":
            return 0.0
        base = request["relative_to"]
        own = motor_travel(request, t)
        if not base:
            return own
        return own + MockSolidWorksAdapter._mock_turn(motors, base, t, seen | {name})

    @staticmethod
    def _mock_thermal_kinds(entry: dict[str, Any]) -> list[str]:
        from .solidworks.simulation_thermal import THERMAL_LOADS

        return [
            load["kind"]
            for load in entry["loads"]
            if load["kind"] in THERMAL_LOADS or load["kind"] == "initial_temperature"
        ]

    async def set_thermal_transient(
        self,
        total_time_s: float,
        time_step_s: float,
        initial_temperature_c: float,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock making a thermal study transient."""
        from .solidworks.simulation_transient import transient_request

        try:
            request = transient_request(
                total_time_s, time_step_s, initial_temperature_c
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_study_doc_check("set_thermal_transient")
        if failure:
            return failure
        if getattr(self._current_model, "type", "Part") != "Part":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="set_thermal_transient works on a part.",
            )
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        if entry.get("study_type") != "thermal":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Study {entry['name']!r} is not a thermal study; create one with "
                "create_study(study_type='thermal').",
            )
        entry["transient"] = (request["total_time_s"], request["time_step_s"])
        entry["loads"] = [
            load for load in entry["loads"] if load["kind"] != "initial_temperature"
        ] + [
            {
                "kind": "initial_temperature",
                "force_n": 0.0,
                "name": "Temperature-initial",
                "entities": 1,
                "value": request["initial_temperature_c"],
                "ambient_c": None,
            }
        ]
        entry["results"] = None
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "solution": "transient",
                "total_time_s": request["total_time_s"],
                "time_step_s": request["time_step_s"],
                "steps": request["steps"],
                "initial_temperature_c": request["initial_temperature_c"],
            },
        )

    def _mock_flow_project(
        self, project: str | None
    ) -> tuple[dict[str, Any] | None, AdapterResult[dict[str, Any]] | None]:
        """The named (or last) mock flow project, or the error result."""
        projects = getattr(self, "_flow_projects", {})
        if not projects:
            return None, AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="The part has no flow project: create one with "
                "create_flow_project.",
            )
        if project is None:
            return list(projects.values())[-1], None
        if project not in projects:
            return None, AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"No flow project named {project!r}; the part has: "
                f"{', '.join(projects)}.",
            )
        return projects[project], None

    def _mock_flow_check(self, operation: str) -> AdapterResult[dict[str, Any]] | None:
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if getattr(self._current_model, "type", "Part") not in ("Part", "Assembly"):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} works on a part or an assembly.",
            )
        return None

    async def create_flow_project(
        self, name: str, template: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock an internal-flow project from a template."""
        from .solidworks.flow_simulation import project_name, template_path

        try:
            name = project_name(name)
            path = template_path(template, "2025")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_flow_check("create_flow_project")
        if failure:
            return failure
        projects = self.__dict__.setdefault("_flow_projects", {})
        if name in projects:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"The part already has a flow project named {name!r}.",
            )
        projects[name] = {"name": name, "features": [], "goals": None}
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"project": name, "template": path, "projects": list(projects)},
        )

    async def add_flow_boundary(
        self,
        faces: list[Any],
        condition: str,
        value: float,
        project: str | None = None,
        temperature_k: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock an inlet, outlet or pressure opening."""
        from .solidworks.flow_simulation import boundary_request

        try:
            request = boundary_request(condition, value, temperature_k)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        return self._mock_flow_feature(faces, project, "add_flow_boundary", request)

    async def add_flow_goal(
        self,
        faces: list[Any],
        parameter: str,
        calculate: str | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a surface goal."""
        from .solidworks.flow_simulation import goal_request

        try:
            request = goal_request(parameter, calculate)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        return self._mock_flow_feature(faces, project, "add_flow_goal", request)

    def _mock_flow_feature(
        self,
        faces: list[Any],
        project: str | None,
        operation: str,
        request: dict[str, Any],
    ) -> AdapterResult[dict[str, Any]]:
        failure = self._mock_flow_check(operation)
        if failure:
            return failure
        resolved, error = self._mock_resolve_faces(faces)
        if error:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=error)
        entry, problem = self._mock_flow_project(project)
        if problem:
            return problem
        assert entry is not None
        number = len(entry["features"]) + 1
        refs = [f"Body1//Face<{i + 1}>" for i in range(len(resolved))]
        if "condition" in request:
            label = request["condition"].replace("_", " ").title()
            data = {
                "name": f"{label} {number}",
                "condition": request["condition"],
                "value": request["value"],
            }
            if request["temperature_k"] is not None:
                data["temperature_k"] = request["temperature_k"]
        else:
            how = (request["calculate"] or "").replace("_", " ").title()
            label = request["parameter"].replace("_", " ").title()
            data = {
                "name": " ".join(w for w in ("SG", how, label, str(number)) if w),
                "parameter": request["parameter"],
                "calculate": request["calculate"],
            }
        entry["features"].append({**data, "unit": request["unit"]})
        entry["goals"] = None
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "project": entry["name"],
                **data,
                "unit": request["unit"],
                "faces": refs,
            },
        )

    async def run_flow_project(
        self, project: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a solve: canned goal values."""
        from .solidworks.flow_simulation import missing_for_run

        failure = self._mock_flow_check("run_flow_project")
        if failure:
            return failure
        entry, problem = self._mock_flow_project(project)
        if problem:
            return problem
        assert entry is not None
        conditions = [f["condition"] for f in entry["features"] if "condition" in f]
        goals = [f for f in entry["features"] if "parameter" in f]
        missing = missing_for_run(conditions, len(goals))
        if missing:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="The flow project needs " + "; and ".join(missing) + ".",
            )
        canned = {
            "Pa": 101325.0,
            "m/s": 0.01,
            "m^3/s": 7.85e-7,
            "kg/s": 7.83e-4,
            "K": 293.2,
            "N": 1.05e-6,
        }
        entry["goals"] = [
            {"name": g["name"], "value": canned[g["unit"]], "unit": g["unit"]}
            for g in goals
        ]
        entry["solved_for"] = self._mock_geometry()
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "project": entry["name"],
                "conditions": conditions,
                "goals": entry["goals"],
            },
        )

    async def get_flow_results(
        self, project: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock reading a flow project's goals."""
        failure = self._mock_flow_check("get_flow_results")
        if failure:
            return failure
        entry, problem = self._mock_flow_project(project)
        if problem:
            return problem
        assert entry is not None
        if entry["goals"] is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="The flow project has no results: run it with run_flow_project.",
            )
        check, outdated = self._mock_solve_check(
            entry, "Flow project", "run_flow_project"
        )
        if outdated:
            return outdated
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"project": entry["name"], "goals": entry["goals"], **check},
        )

    async def get_flow_field(
        self,
        quantities: list[str] | None = None,
        points_mm: list[list[float]] | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock flow field: canned values, points inside a 5 mm radius are fluid."""
        from .solidworks.flow_field import QUANTITIES, field_request

        try:
            request = field_request(quantities, points_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_flow_check("get_flow_field")
        if failure:
            return failure
        entry, problem = self._mock_flow_project(project)
        if problem:
            return problem
        assert entry is not None
        if entry["goals"] is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="The flow project has no results: run it with run_flow_project.",
            )
        check, outdated = self._mock_solve_check(
            entry, "Flow project", "run_flow_project"
        )
        if outdated:
            return outdated
        canned = {"Pa": 101325.0, "m/s": 0.02, "K": 293.2, "kg/m^3": 998.2, "1/s": 0.0}
        fields = {
            name: {
                "unit": QUANTITIES[name][1],
                "min": 0.0,
                "max": canned[QUANTITIES[name][1]],
                "min_at_mm": [0.0, 0.0, 0.0],
                "max_at_mm": [0.0, 100.0, 0.0],
            }
            for name in request["quantities"]
        }
        points = []
        for point in request["points_mm"]:
            inside = point[0] ** 2 + point[2] ** 2 < 25.0
            points.append(
                {
                    "point_mm": point,
                    "in_fluid": inside,
                    **{
                        name: canned[QUANTITIES[name][1]] if inside else None
                        for name in request["quantities"]
                    },
                }
            )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "project": entry["name"],
                "result_file": "mock/1/1.fld",
                "quantities": fields,
                "points": points,
                **check,
            },
        )

    async def set_flow_heat_transfer(
        self,
        conduction: bool,
        solid_material: str | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock heat conduction in solids and the solid material."""
        from .solidworks.flow_heat import material_path

        if not isinstance(conduction, bool):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="conduction must be true or false.",
            )
        try:
            path = None if solid_material is None else material_path(solid_material)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_flow_check("set_flow_heat_transfer")
        if failure:
            return failure
        entry, problem = self._mock_flow_project(project)
        if problem:
            return problem
        assert entry is not None
        if path is not None:
            entry["solid_material"] = path
        material = entry.get("solid_material")
        if conduction and not material:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="Conduction in solids needs a solid_material (e.g. "
                r"'Metals\Aluminum').",
            )
        entry["conduction"] = conduction
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "project": entry["name"],
                "conduction": conduction,
                "solid_material": material,
            },
        )

    async def add_flow_heat_source(
        self,
        faces: list[Any],
        kind: str,
        value: float,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a surface heat source."""
        from .solidworks.flow_heat import source_request

        try:
            request = source_request(kind, value)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_flow_check("add_flow_heat_source")
        if failure:
            return failure
        resolved, error = self._mock_resolve_faces(faces)
        if error:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=error)
        entry, problem = self._mock_flow_project(project)
        if problem:
            return problem
        assert entry is not None
        sources = entry.setdefault("sources", [])
        sources.append(request)
        label = (
            "Heat Generation Rate"
            if request["kind"] == "power"
            else "Surface Heat Generation Rate"
        )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "project": entry["name"],
                "name": f"SS {label} {len(sources)}",
                "kind": request["kind"],
                "value": request["value"],
                "unit": request["unit"],
                "faces": [f"Body1//Face<{i + 1}>" for i in range(len(resolved))],
            },
        )

    async def set_flow_ambient(
        self,
        velocity_mps: list[float] | None = None,
        pressure_pa: float | None = None,
        temperature_k: float | None = None,
        project: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock ambient conditions."""
        from .solidworks.flow_conditions import ambient_request

        try:
            request = ambient_request(velocity_mps, pressure_pa, temperature_k)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_flow_check("set_flow_ambient")
        if failure:
            return failure
        entry, problem = self._mock_flow_project(project)
        if problem:
            return problem
        assert entry is not None
        ambient = entry.setdefault(
            "ambient",
            {
                "velocity_mps": [0.0, 0.0, 0.0],
                "pressure_pa": 101325.0,
                "temperature_k": 293.2,
            },
        )
        for key, value in request.items():
            if value is not None:
                ambient[key] = value
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"project": entry["name"], **ambient},
        )

    async def set_flow_mesh(
        self, level: int, project: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock the global mesh level."""
        from .solidworks.flow_conditions import mesh_level

        try:
            wanted = mesh_level(level)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_flow_check("set_flow_mesh")
        if failure:
            return failure
        entry, problem = self._mock_flow_project(project)
        if problem:
            return problem
        assert entry is not None
        entry["mesh_level"] = wanted
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"project": entry["name"], "level": wanted},
        )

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
        """Mock a flow plot: a canned map written as a real PNG."""
        from .solidworks.flow_field import QUANTITIES, field_request
        from .solidworks.flow_plot import plot_request, png_bytes, render

        try:
            name = field_request([quantity], None)["quantities"][0]
            grid = plot_request(plane, offset_mm, bounds_mm, pixels, output_path)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_flow_check("export_flow_plot")
        if failure:
            return failure
        entry, problem = self._mock_flow_project(project)
        if problem:
            return problem
        assert entry is not None
        if entry["goals"] is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="The flow project has no results: run it with run_flow_project.",
            )
        check, outdated = self._mock_solve_check(
            entry, "Flow project", "run_flow_project"
        )
        if outdated:
            return outdated
        values = [
            [None if i == 0 else float(i) for i in range(grid["width"])]
            for _ in range(grid["height"])
        ]
        rows, drawn = render(values)
        with open(grid["output_path"], "wb") as handle:
            handle.write(png_bytes(rows))
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "project": entry["name"],
                "path": grid["output_path"],
                "quantity": name,
                "unit": QUANTITIES[name][1],
                **drawn,
                "plane": grid["plane"],
                "offset_mm": grid["offset_mm"],
                "bounds_mm": grid["bounds_mm"],
                "width": grid["width"],
                "height": grid["height"],
                "result_file": "mock/1/1.fld",
                **check,
            },
        )

    async def add_flow_lids(
        self, face_points_mm: list[list[float]], thickness_mm: float = 3.0
    ) -> AdapterResult[dict[str, Any]]:
        """Mock lids: each adds a 30 mm disc of the given thickness."""
        import math

        from .solidworks.flow_lids import lids_request

        try:
            request = lids_request(face_points_mm, thickness_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if getattr(self._current_model, "type", "Part") != "Part":
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="add_flow_lids works on a part."
            )
        lids = []
        for point in request["points"]:
            self._feature_tree_count += 1
            lids.append(
                {
                    "face_point_mm": point,
                    "feature": f"Boss-Extrude{self._feature_tree_count}",
                    "volume_added_mm3": round(
                        math.pi * 15.0**2 * request["thickness_mm"], 3
                    ),
                }
            )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"thickness_mm": request["thickness_mm"], "lids": lids},
        )

    async def add_remote_load(
        self,
        faces: list[Any],
        force_n: list[float],
        location_mm: list[float],
        connection: str,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock adding a remote force acting at a point (global axes)."""
        from .solidworks.simulation import normalize_remote_load

        try:
            force, where, kind = normalize_remote_load(force_n, location_mm, connection)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_study_doc_check("add_remote_load")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        resolved, error = self._mock_resolve_faces(faces)
        if error:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=error)
        name = self._mock_item_name(entry, "Remote Load")
        entry["loads"].append(
            {
                "kind": "remote",
                "force_n": math.hypot(*force),
                "vector": force,
                "name": name,
                "entities": len(resolved),
            }
        )
        entry["results"] = None
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=self._mock_noted(
                entry,
                {
                    "study": entry["name"],
                    "name": name,
                    "force_n": force,
                    "location_mm": where,
                    "connection": kind,
                    "coordinate_system": "global",
                    "faces": resolved,
                },
            ),
        )

    async def mesh_study(
        self,
        quality: str = "high",
        element_size_mm: float | None = None,
        study: str | None = None,
        mesher: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock meshing: counts scale with the element size."""
        from .solidworks.simulation import (
            normalize_mesher,
            normalize_quality,
            validate_element_size,
        )

        try:
            level = normalize_quality(quality)
            size = validate_element_size(element_size_mm)
            kind = normalize_mesher(mesher)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_study_doc_check("mesh_study")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        adaptive = entry.get("adaptive", "none")
        if adaptive == "h" and kind not in (None, "standard"):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Study {entry['name']!r} is H-adaptive, which needs the "
                    "standard mesher (omit mesher or pass 'standard')."
                ),
            )
        if kind is None:
            previous = (entry["mesh"] or {}).get("mesher") or "blended_curvature"
            kind = "standard" if adaptive == "h" else previous
        used = size if size is not None else 1.0
        cells = max(1, round((10.0 / used) ** 3))
        refined = 2 if entry.get("mesh_controls") else 1  # controls add elements
        entry["mesh"] = {
            "quality": level,
            "mesher": kind,
            "element_size_mm": used,
            "node_count": cells * (10 if level == "high" else 4) * refined,
            "element_count": cells * 6 * refined,
        }
        entry["results"] = None
        data = {"study": entry["name"], **entry["mesh"]}
        if entry.get("mesh_controls"):
            from .solidworks.simulation_setup import mesh_control_entry

            data["mesh_controls"] = [
                mesh_control_entry(
                    c["name"], c["element_size_mm"], c["ratio"], c["entities"]
                )
                for c in entry["mesh_controls"]
            ]
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    #: The mock's default element size, mm (mesh_study's without a size).
    _MOCK_GLOBAL_ELEMENT_MM = 1.0

    def _mock_global_size(self, entry: dict[str, Any]) -> float:
        """The study's global element size: its mesh's, else the default."""
        mesh = entry["mesh"] or {}
        return float(mesh.get("element_size_mm", self._MOCK_GLOBAL_ELEMENT_MM))

    def _mock_resolve_edges(
        self, items: list[Any]
    ) -> tuple[list[dict[str, Any]], str | None]:
        """Points on an edge of the canned 10 mm block (two coordinates at 0 or 10)."""
        from .solidworks.simulation_assembly import check_items_for_document

        try:
            check_items_for_document(items, self._mock_is_assembly())
        except ValueError as exc:
            return [], str(exc)
        out = []
        for item in items:
            point = item["point_mm"] if isinstance(item, dict) else item
            if isinstance(item, dict):
                missing = self._mock_component_problem(item["component"])
                if missing:
                    return [], missing
            on_rim = sum(1 for c in point if abs(c) < 1e-6 or abs(c - 10.0) < 1e-6)
            if on_rim < 2 or not all(-1e-6 <= c <= 10.0 + 1e-6 for c in point):
                return [], (
                    f"Edge {item!r}: {point} mm is on none of the model's edges; "
                    "give a point on the edge."
                )
            summary: dict[str, Any] = {"curve": "linear"}
            if isinstance(item, dict):
                summary["component"] = item["component"]
            out.append(summary)
        return out, None

    async def add_mesh_control(
        self,
        faces: list[Any] | None = None,
        edges: list[Any] | None = None,
        element_size_mm: float = 0.0,
        ratio: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a local mesh control on faces or edges of the canned block."""
        from .solidworks.simulation_setup import (
            check_control_size,
            mesh_control_entry,
            normalize_mesh_control,
        )

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            where, items, size, growth = normalize_mesh_control(
                faces, edges, element_size_mm, ratio
            )
        except ValueError as exc:
            return _error(str(exc))
        failure = self._mock_study_doc_check("add_mesh_control")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        try:
            check_control_size(size, self._mock_global_size(entry))
        except ValueError as exc:
            return _error(str(exc))
        if where == "faces":
            resolved, error = self._mock_resolve_faces(items)
        else:
            resolved, error = self._mock_resolve_edges(items)
        if error:
            return _error(error)
        name = self._mock_item_name(entry, "Control")
        entry.setdefault("mesh_controls", []).append(
            {
                "name": name,
                "entities": len(resolved),
                "element_size_mm": size,
                "ratio": growth,
            }
        )
        current = entry["mesh"] is not None
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                **mesh_control_entry(name, size, growth, len(resolved)),
                where: resolved,
                "global_element_size_mm": self._mock_global_size(entry),
                "note": (
                    "The study's mesh predates this control: call mesh_study to "
                    "apply it before run_study."
                    if current
                    else "The next mesh_study or run_study applies it."
                ),
            },
        )

    def _mock_geometry(self) -> tuple[Any, ...]:
        """What the mock knows of the model's shape, to compare after a solve."""
        return (
            dict(self._mock_active_values()),
            tuple(self._features),
            tuple(self._components),
        )

    def _mock_solve_check(
        self, entry: dict[str, Any], what: str, rerun: str
    ) -> tuple[dict[str, str], AdapterResult[dict[str, Any]] | None]:
        """``(what to say about the results, the refusal of outdated ones)``."""
        from .solidworks.simulation_geometry import outdated_message

        if entry["solved_for"] == self._mock_geometry():
            return {"geometry_since_solve": "unchanged"}, None
        return {}, AdapterResult(
            status=AdapterResultStatus.ERROR,
            error=outdated_message(f"{what} {entry['name']!r}", rerun),
        )

    async def run_study(
        self, study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock solving: refuses an incomplete study, meshes if needed."""
        from .solidworks.simulation import missing_for_run

        failure = self._mock_study_doc_check("run_study")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        material = self._mock_part_material()
        if entry.get("study_type") == "thermal":
            from .solidworks.simulation_thermal import missing_for_thermal

            missing = missing_for_thermal(
                material,
                [load["kind"] for load in entry["loads"]],
                entry.get("transient") is not None,
            )
        elif entry.get("study_type") == "fatigue":
            from .solidworks.simulation_fatigue import missing_for_fatigue

            missing = missing_for_fatigue(len(entry.get("events", [])))
        else:
            missing = missing_for_run(
                material,
                len(entry["fixtures"]),
                len(entry["loads"]),
                entry.get("study_type", "static"),
            )
        if missing:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Study {entry['name']!r} needs {', '.join(missing)} before it can run.",
            )
        defaulted = entry["mesh"] is None
        if defaulted:
            await self.mesh_study(study=entry["name"])
        props = None
        e, yld = 200000.0, 250.0
        if material and not self._mock_is_assembly():
            assigned = await self.get_material_properties()
            props = (assigned.data or {}).get("properties", {})
            e = props.get("elastic_modulus_mpa") or e
            yld = props.get("yield_strength_mpa")
        force = sum(load["force_n"] for load in entry["loads"])
        stress = force / 100.0
        stretch = force * 10.0 / (e * 100.0)
        adaptive = entry.get("adaptive", "none")
        if adaptive == "h":  # each loop refines the mesh; three loops here
            entry["mesh"]["node_count"] *= 8
            entry["mesh"]["element_count"] *= 8
        remote = [load for load in entry["loads"] if load["kind"] == "remote"]
        reactions = None
        if remote and len(remote) == len(entry["loads"]):
            total = [sum(load["vector"][k] for load in remote) for k in range(3)]
            reactions = [1.0, *(-c for c in total), 0.0, 0.0, 0.0, 0.0, 0.0]
        entry["results"] = {
            "properties": props,
            "reactions": reactions,
            "ux": (1, -stretch, 2, 0.0),
            "uy": (3, -stretch * 0.01, 4, stretch * 0.01),
            "uz": (5, -stretch * 0.01, 6, stretch * 0.01),
            "ures": (7, 0.0, 1, stretch),
            "von_mises": (8, stress * 0.5, 9, stress),
            "fos": [yld / stress, yld / (stress * 0.5)] if yld and stress else None,
        }
        entry["results"].update(self._mock_mode_results(entry, force))
        if entry.get("study_type") == "thermal":
            # Not engineering: the canned 20 x 10 x 100 mm steel bar, L / (k A).
            loads = entry["loads"]
            fixed = [x["value"] for x in loads if x["kind"] == "temperature"]
            ambient = [x["ambient_c"] for x in loads if x["kind"] == "convection"]
            start = [x["value"] for x in loads if x["kind"] == "initial_temperature"]
            base = (fixed or ambient or start)[0]
            power = sum(x["value"] for x in loads if x["kind"] == "heat_power")
            entry["results"]["thermal"] = {
                "temperature_c": {
                    "min": base,
                    "min_node": 1,
                    "max": round(base + power * 11.6279, 4),
                    "max_node": 2,
                },
                "heat_flux_w_m2": {
                    "min": power / 2e-4,
                    "min_node": 1,
                    "max": power / 2e-4,
                    "max_node": 2,
                },
            }
            if entry.get("transient") is not None:
                entry["results"]["thermal"] = self._mock_transient(
                    entry["transient"], start[0], base
                )
        entry["solved_for"] = self._mock_geometry()
        if entry.get("study_type") == "fatigue":
            entry["results"]["fatigue"] = self._mock_fatigue(entry)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "solve_seconds": 0.01,
                "meshed_with_defaults": defaulted,
                "adaptive": adaptive,
            },
        )

    @staticmethod
    def _mock_fatigue(entry: dict[str, Any]) -> dict[str, Any]:
        """Not engineering: 1e5 cycles at scale 1, halved amplitude zero based."""
        life = 1e5 * entry.get("kf", 1.0) ** 8
        damage = 0.0
        for event in entry["events"]:
            amplitude = event["scale"] * (
                0.5 if event["loading"] == "zero_based" else 1
            )
            damage += event["cycles"] / (life / amplitude**8)
        cycles = round(min(4e7, life / max(amplitude, 1e-9) ** 8), 4)
        return {
            "life_cycles": {"min": cycles, "min_node": 1, "max": cycles, "max_node": 2},
            "damage_percent": {
                "min": round(damage * 100, 4),
                "min_node": 1,
                "max": round(damage * 100, 4),
                "max_node": 2,
            },
            "load_factor": {"min": 1.0, "min_node": 1, "max": 1.0, "max_node": 2},
        }

    @staticmethod
    def _mock_transient(
        times: tuple[float, float], start: float, base: float
    ) -> dict[str, Any]:
        """Not engineering: a backward-Euler cool-down with tau 429 s."""
        from .solidworks.simulation_transient import history_row

        total, step = times
        steps = max(1, round(total / step))
        history = []
        for n in range(1, steps + 1):
            t = round(base + (start - base) / (1 + step / 429.0) ** n, 4)
            history.append(history_row(n, step, {"min": t, "max": t}))
        last = history[-1]["max_c"]
        return {
            "solution": "transient",
            "time_s": round(steps * step, 6),
            "temperature_c": {"min": last, "min_node": 1, "max": last, "max_node": 2},
            "heat_flux_w_m2": None,
            "history": history,
        }

    #: The mock's first natural frequency (Hz) and its Euler load (N); mode n
    #: is n^2 times them. Deterministic stand-ins, not engineering results.
    _MOCK_BASE_HZ, _MOCK_EULER_N = 100.0, 40000.0

    def _mock_mode_results(self, entry: dict[str, Any], force: float) -> dict[str, Any]:
        """Raw frequency or buckling tuples, flat as SOLIDWORKS returns them."""
        kind, count = entry.get("study_type", "static"), entry.get("modes") or 0
        if kind == "frequency":
            frequencies: list[float] = []
            shares: list[float] = []
            for n in range(1, count + 1):
                hz = self._MOCK_BASE_HZ * n * n
                frequencies += [n, 2 * math.pi * hz, hz, 1 / hz]
                shares += [n, 0.0, 0.6 / (n * n), 0.1 / (n * n)]
            return {"frequencies": tuple(frequencies), "participation": tuple(shares)}
        if kind == "buckling":
            factors: list[float] = []
            for n in range(1, count + 1):
                factors += [n, self._MOCK_EULER_N * n * n / max(force, 1.0)]
            return {"buckling": tuple(factors)}
        return {}

    async def get_study_results(
        self, study: str | None = None, reactions: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Mock results of a solved study."""
        from .solidworks.simulation import add_material_factors, results_payload
        from .solidworks.simulation_modes import buckling_payload, frequency_payload

        failure = self._mock_study_doc_check("get_study_results")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        raw = entry["results"]
        if raw is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Study {entry['name']!r} has no results; call run_study first.",
            )
        check, outdated = self._mock_solve_check(entry, "Study", "run_study")
        if outdated:
            return outdated
        kind = entry.get("study_type", "static")
        if kind == "fatigue":
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={
                    "study": entry["name"],
                    "study_type": kind,
                    **raw["fatigue"],
                    **check,
                },
            )
        if kind == "thermal":
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={
                    "study": entry["name"],
                    "study_type": kind,
                    **raw["thermal"],
                    **check,
                    "mesh": {
                        "node_count": entry["mesh"]["node_count"],
                        "element_count": entry["mesh"]["element_count"],
                    },
                },
            )
        if kind != "static":
            modal = (
                frequency_payload(raw["frequencies"], raw["participation"])
                if kind == "frequency"
                else buckling_payload(raw["buckling"])
            )
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={
                    "study": entry["name"],
                    "study_type": kind,
                    **modal,
                    **check,
                    "mesh": {
                        "adaptive": "none",
                        "node_count": entry["mesh"]["node_count"],
                        "element_count": entry["mesh"]["element_count"],
                    },
                },
            )
        payload = results_payload(
            {k: raw[k] for k in ("ux", "uy", "uz", "ures")},
            raw["von_mises"],
            raw["fos"],
            reactions=raw.get("reactions") if reactions else None,
            mesh={
                "adaptive": entry.get("adaptive", "none"),
                "node_count": entry["mesh"]["node_count"],
                "element_count": entry["mesh"]["element_count"],
            },
        )
        treatment, beams = self._mock_beam_treatment(entry)
        if beams:
            from .solidworks.simulation_beams import (
                beam_stress_payload,
                with_beam_results,
            )

            top = raw["von_mises"][3]
            stress = {
                "axial": (1, -top, 2, top),
                "bending_dir1": (3, -top / 2, 4, top / 2),
                "bending_dir2": (5, -top / 2, 6, top / 2),
                "worst_case": (1, -top, 2, top),
            }
            payload = with_beam_results(
                payload, treatment, beams, beam_stress_payload(stress)
            )
        if entry.get("connectors"):
            # Not engineering: each connector reports the applied load, axial
            # for a bolt and shear for a pin, so the shape is testable.
            from .solidworks.simulation_connectors import (
                connector_force_entry,
                with_connector_forces,
            )

            total = sum(load["force_n"] for load in entry["loads"])
            forces = [
                connector_force_entry(
                    c["name"],
                    c["type"],
                    [0.0] * 3
                    + [0.0 if c["type"] == "bolt" else total]
                    + [0.0] * 3
                    + [total if c["type"] == "bolt" else 0.0]
                    + [0.0] * 8,
                )
                for c in entry["connectors"]
            ]
            payload = with_connector_forces(payload, forces)
        if self._mock_is_assembly():
            from .solidworks.simulation_probe import component_stress_entry

            # Not engineering: each component carries the model's peak stress;
            # its largest displacement grows along the chain.
            count = len(self._components) or 1
            payload["component_stress"] = [
                component_stress_entry(
                    name,
                    {i * 100 + 9: raw["von_mises"][3]},
                    {i * 100 + 1: raw["ures"][3] * (i + 1) / count},
                )
                for i, name in enumerate(self._components)
            ]
        add_material_factors(payload, raw["properties"])
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "study": entry["name"],
                "study_type": "static",
                **payload,
                **check,
            },
        )

    async def probe_study_results(
        self, points: list[Any], study: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock results at points: the axial estimate on the canned 10 mm block.

        ``ux`` grows linearly from 0 at x = 0 to the solved end value at
        x = 10; the stress is the solved peak everywhere.
        """
        from .solidworks.simulation_assembly import check_items_for_document
        from .solidworks.simulation_probe import (
            ON_MODEL_MM,
            off_model_message,
            probe_entry,
            validate_probe_points,
        )

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            items = validate_probe_points(points)
            check_items_for_document(items, self._mock_is_assembly())
        except ValueError as exc:
            return _error(str(exc))
        failure = self._mock_study_doc_check("probe_study_results")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        kind = entry.get("study_type", "static")
        if kind != "static":
            return _error(
                f"Study {entry['name']!r} is a {kind} study; probe_study_results "
                "reads a static study's displacement and stress. Use "
                "get_study_results."
            )
        raw = entry["results"]
        if raw is None:
            return _error(
                f"Study {entry['name']!r} has no results; call run_study first."
            )
        check, outdated = self._mock_solve_check(entry, "Study", "run_study")
        if outdated:
            return outdated
        out = []
        for i, item in enumerate(items):
            point = item["point_mm"] if isinstance(item, dict) else item
            if isinstance(item, dict):
                missing = self._mock_component_problem(item["component"])
                if missing:
                    return _error(missing)
            gap = math.dist(point, [min(max(c, 0.0), 10.0) for c in point])
            limit = max(ON_MODEL_MM, self._mock_global_size(entry))
            if gap > limit:
                return _error(off_model_message(item, gap, limit))
            ux = raw["ux"][1] * min(max(point[0], 0.0), 10.0) / 10.0
            out.append(
                probe_entry(
                    item,
                    i + 1,
                    point,
                    0.0,
                    {
                        "ux": ux,
                        "uy": 0.0,
                        "uz": 0.0,
                        "resultant": abs(ux),
                        "von_mises": raw["von_mises"][3],
                    },
                )
            )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"study": entry["name"], "points": out, **check},
        )

    #: SOLIDWORKS' defaults for a new beam, as read live on a 1.5 sch 40 pipe.
    _MOCK_BEAM_DEFAULTS = {
        "torsional_constant_mm4": 257975.586,
        "shear_factor_y": 0.505629,
        "shear_factor_z": 0.505629,
    }

    def _mock_study_bodies(self, entry: dict[str, Any]) -> dict[str, dict[str, Any]]:
        """The study's bodies by part name: members start as beams, the block solid."""
        bodies = entry.setdefault("bodies", {})
        members = self._wm_mock_members() or []
        for i, member in enumerate(members):
            name = f"{member['feature']}[{i + 1}]"
            if name not in bodies:
                bodies[name] = {"element": "beam", **self._MOCK_BEAM_DEFAULTS}
        bodies.setdefault("Boss-Extrude1", {"element": "solid"})
        return bodies

    def _mock_body_at(self, point: list[float]) -> str | None:
        """The block if the point is on its face, else the member within 30 mm."""
        _faces, error = self._mock_resolve_faces([point])
        if error is None:
            return "Boss-Extrude1"
        best, gap = None, 30.0
        for i, member in enumerate(self._wm_mock_members() or []):
            start, end = member["ends"]
            along = [end[k] - start[k] for k in range(3)]
            length2 = sum(v * v for v in along) or 1.0
            t = sum((point[k] - start[k]) * along[k] for k in range(3)) / length2
            t = max(0.0, min(1.0, t))
            near = [start[k] + t * along[k] for k in range(3)]
            if math.dist(point, near) <= gap:
                best, gap = f"{member['feature']}[{i + 1}]", math.dist(point, near)
        return best

    async def set_study_beams(
        self,
        bodies: Any = "all",
        element: str = "beam",
        torsional_constant_mm4: float | None = None,
        shear_factor_y: float | None = None,
        shear_factor_z: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock treating bodies as beams, trusses or solids (no geometry)."""
        from .solidworks.simulation_beams import (
            beams_payload,
            find_body,
            no_body_message,
            normalize_element,
            validate_bodies,
            validate_section,
        )

        try:
            items = validate_bodies(bodies)
            kind = normalize_element(element)
            section = validate_section(
                kind, torsional_constant_mm4, shear_factor_y, shear_factor_z
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        failure = self._mock_part_check("set_study_beams")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        state = self._mock_study_bodies(entry)
        names = list(state)
        study_names = [f"SolidBody {i + 1}({n})" for i, n in enumerate(names)]
        if items == "all":
            members = {
                f"{m['feature']}[{i + 1}]"
                for i, m in enumerate(self._wm_mock_members() or [])
            }
            chosen = [
                n for n in names if n in members or state[n]["element"] != "solid"
            ]
        else:
            chosen = []
            for item in items:
                if isinstance(item, str):
                    index = find_body(item, study_names)
                    name = names[index] if index is not None else None
                else:
                    name = self._mock_body_at(item)
                if name is None:
                    return AdapterResult(
                        status=AdapterResultStatus.ERROR, error=no_body_message(item)
                    )
                if name not in chosen:
                    chosen.append(name)
        changed = []
        for name in chosen:
            body = state[name]
            if kind == "solid":
                if body["element"] != "solid":
                    state[name] = {"element": "solid"}
                    changed.append(name)
                continue
            was = body["element"]
            if was == "solid":
                body.update(self._MOCK_BEAM_DEFAULTS)
            body["element"] = kind
            body.update(section)
            if was != kind or section:
                changed.append(name)
        entry["beams_changed"] = entry.get("beams_changed", False) or bool(changed)
        entry["results"] = None
        rows = []
        for i, name in enumerate(names):
            row = {"name": name, "study_body": study_names[i], **state[name]}
            rows.append(row)
        beams = any(row["element"] != "solid" for row in rows)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=beams_payload(entry["name"], rows, changed, 0 if beams else None),
        )

    def _mock_beam_treatment(self, entry: dict[str, Any]) -> tuple[str | None, int]:
        """``(beam|mixed, beam_count)`` of a study on a weldment, else (None, 0)."""
        if not self._wm_mock_members():
            return None, 0
        elements = [b["element"] for b in self._mock_study_bodies(entry).values()]
        beams = sum(1 for e in elements if e != "solid")
        if not beams:
            return None, 0
        return ("beam" if beams == len(elements) else "mixed"), beams

    def _mock_beam_face(self, entry: dict[str, Any], faces: list[Any]) -> str | None:
        """The refusal for a point on a member the study treats as a beam."""
        from .solidworks.simulation_beams import beam_face_message

        state = self._mock_study_bodies(entry)
        for item in faces if isinstance(faces, list) else []:
            if isinstance(item, str):
                continue
            name = self._mock_body_at(list(item))
            if name and state[name]["element"] != "solid":
                return beam_face_message(item, name)
        return None

    def _mock_member_lengths(self) -> dict[str, float]:
        """Each member body's length (mm), from its sketch segment's ends."""
        return {
            f"{m['feature']}[{i + 1}]": math.dist(*m["ends"])
            for i, m in enumerate(self._wm_mock_members() or [])
        }

    def _mock_beam_load(
        self,
        entry: dict[str, Any],
        items: Any,
        amount: float,
        where: str,
        reverse: bool,
        per_length: bool,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock ``add_load`` with ``beams``: N, or N/m times each length."""
        from .solidworks.simulation_beams import (
            beam_load_payload,
            beam_total_n,
            find_body,
            no_beams_message,
            no_body_message,
            not_beam_message,
        )

        state = self._mock_study_bodies(entry)
        names = list(state)
        beams = [n for n in names if state[n]["element"] != "solid"]
        if not beams:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=no_beams_message(entry["name"]),
            )
        if items == "all":
            chosen = beams
        else:
            study_names = [f"SolidBody {i + 1}({n})" for i, n in enumerate(names)]
            chosen = []
            for item in items:
                if isinstance(item, str):
                    index = find_body(item, study_names)
                    name = names[index] if index is not None else None
                else:
                    name = self._mock_body_at(item)
                if name is None:
                    return AdapterResult(
                        status=AdapterResultStatus.ERROR, error=no_body_message(item)
                    )
                if name not in beams:
                    return AdapterResult(
                        status=AdapterResultStatus.ERROR,
                        error=not_beam_message(name, entry["name"]),
                    )
                if name not in chosen:
                    chosen.append(name)
        lengths = self._mock_member_lengths()
        rows = []
        for name in chosen:
            length = lengths.get(name, 100.0)
            total = beam_total_n(amount, length, per_length)
            load_name = self._mock_item_name(entry, "Force")
            entry["loads"].append(
                {"kind": "force", "force_n": total, "name": load_name, "entities": 1}
            )
            rows.append(
                {
                    "name": name,
                    "length_mm": round(length, 4),
                    "applied_total_n": round(total, 6),
                    "load": load_name,
                }
            )
        entry["results"] = None
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=self._mock_noted(
                entry,
                beam_load_payload(
                    entry["name"],
                    [row["load"] for row in rows],
                    rows,
                    amount,
                    where,
                    reverse,
                    per_length,
                ),
            ),
        )

    async def add_gravity(
        self,
        direction: str = "Top Plane",
        reverse: bool = False,
        acceleration_m_s2: float | None = None,
        study: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock adding (or editing) a study's gravity."""
        from .solidworks.simulation_beams import (
            gravity_payload,
            gravity_values,
            normalize_gravity,
        )

        try:
            size = normalize_gravity(acceleration_m_s2)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        where = str(direction or "").strip()
        if not where or where.lower() == "normal":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="direction must be a reference plane's name (e.g. 'Top "
                "Plane'); gravity acts along its normal.",
            )
        failure = self._mock_study_doc_check("add_gravity")
        if failure:
            return failure
        entry, problem = self._mock_study(study)
        if problem:
            return problem
        assert entry is not None
        if where not in ("Front Plane", "Top Plane", "Right Plane"):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"No reference plane named {where!r}.",
            )
        replaced = any(load["kind"] == "gravity" for load in entry["loads"])
        entry["loads"] = [load for load in entry["loads"] if load["kind"] != "gravity"]
        entry["loads"].append(
            {"kind": "gravity", "force_n": 0.0, "name": "Gravity-1", "entities": 1}
        )
        entry["results"] = None
        vector = gravity_values(size, bool(reverse))
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=self._mock_noted(
                entry,
                gravity_payload(
                    entry["name"],
                    "Gravity-1",
                    where,
                    bool(reverse),
                    size,
                    vector,
                    replaced,
                ),
            ),
        )

    async def list_studies(self) -> AdapterResult[dict[str, Any]]:
        """Mock listing this part's studies."""
        from .solidworks.simulation import study_summary
        from .solidworks.simulation_modes import ANALYSIS_TYPE_CODES

        failure = self._mock_study_doc_check("list_studies")
        if failure:
            return failure
        sim = self._mock_sim()
        material = self._mock_part_material()
        studies = [
            study_summary(
                s["name"],
                analysis_type=ANALYSIS_TYPE_CODES[s.get("study_type", "static")],
                active=i == sim["active"],
                material=material,
                fixture_count=len(s["fixtures"]),
                load_count=len(s["loads"]),
                mesh_state=1 if s["mesh"] else 0,
                node_count=(s["mesh"] or {}).get("node_count"),
                element_count=(s["mesh"] or {}).get("element_count"),
                has_results=s["results"] is not None,
                adaptive=s.get("adaptive", "none"),
                treatment=self._mock_beam_treatment(s)[0] or "solid",
                beam_count=self._mock_beam_treatment(s)[1],
                modes=s.get("modes"),
                contact_set_count=(
                    len(s.get("contacts", [])) if self._mock_is_assembly() else None
                ),
                connector_count=(
                    len(s.get("connectors", [])) if self._mock_is_assembly() else None
                ),
            )
            | {
                "geometry_since_solve": None
                if s["results"] is None
                else "unchanged"
                if s["solved_for"] == self._mock_geometry()
                else "changed"
            }
            for i, s in enumerate(sim["studies"])
        ]
        active = sim["studies"][sim["active"]]["name"] if sim["active"] >= 0 else None
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "studies": studies,
                "active_study": active,
                "simulation_loaded": True,
            },
        )

    async def create_solid_copy(
        self, output_path: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock re-importing the active part as a solid (no file is written)."""
        from .solidworks.simulation import solid_copy_paths

        failure = self._mock_part_check("create_solid_copy")
        if failure:
            return failure
        source = (self._current_model.path if self._current_model else "") or ""
        try:
            path, parasolid = solid_copy_paths(source, output_path)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        material = self._mock_part_material()
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "path": path,
                "parasolid_path": parasolid,
                "material": material,
                "volume_mm3": {"original": 1000.0, "copy": 1000.0},
            },
        )

    async def add_fillet(
        self, radius: float, edge_names: list[str]
    ) -> AdapterResult[SolidWorksFeature]:
        """Mock constant-radius fillet (see :meth:`_mock_edge_feature`)."""
        return await self._mock_edge_feature("Fillet", radius, edge_names)

    async def add_chamfer(
        self,
        distance: float,
        edge_names: list[str],
        angle: float = 45.0,
        flip: bool = False,
    ) -> AdapterResult[SolidWorksFeature]:
        """Mock angle-distance chamfer (see :meth:`_mock_edge_feature`)."""
        result = await self._mock_edge_feature("Chamfer", distance, edge_names)
        if result.is_success:
            result.data.parameters.update({"angle": angle, "flip": flip})
        return result

    async def _mock_edge_feature(
        self, kind: str, size: float, edge_names: list[str]
    ) -> AdapterResult[SolidWorksFeature]:
        """Create a mock fillet/chamfer on named edges or the live selection.

        Mirrors the real contract: an empty ``edge_names`` acts on whatever is
        currently selected (e.g. after ``select_face_edges``), and is an error
        when nothing is.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if size <= 0:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{kind} size must be positive",
            )
        edges = list(edge_names) or list(self._selection)
        if not edges:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"No edges given and nothing is selected for the {kind.lower()}",
            )
        await asyncio.sleep(self._delays["feature_operation"] / 4)
        count = sum(1 for f in self._features.values() if f.type == kind) + 1
        feature = SolidWorksFeature(
            name=f"{kind}{count}",
            type=kind,
            id=f"{kind.lower()}_{uuid.uuid4().hex[:8]}",
            parameters={"size": size, "edges": edges},
            properties={"created": datetime.now().isoformat(), "mock": True},
        )
        self._features[feature.id or feature.name] = feature
        self._mark_modified()
        self._selection.clear()
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=feature,
            execution_time=self._delays["feature_operation"] / 4,
        )

    async def rebuild_model(
        self, top_level_only: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Mock rebuild with the real adapter's diagnostics contract.

        Clean by default; issues placed in ``injected_rebuild_issues`` are
        explained with the same ``rebuild_diagnostics`` logic the real
        adapter uses, so ERROR-with-data / warnings-only behave identically.
        """
        from .solidworks.rebuild_diagnostics import explain, summarize

        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        await asyncio.sleep(self._delays["model_operation"] / 4)
        entries = [explain(i) for i in self.injected_rebuild_issues]
        error_count, warning_count, summary = summarize(entries)
        data = {
            "rebuilt": True,
            "top_level_only": top_level_only,
            "errors": entries,
            "error_count": error_count,
            "warning_count": warning_count,
            "summary": summary,
        }
        return AdapterResult(
            status=(
                AdapterResultStatus.ERROR
                if error_count
                else AdapterResultStatus.SUCCESS
            ),
            data=data,
            error=summary if error_count else None,
            execution_time=self._delays["model_operation"] / 4,
        )

    @staticmethod
    def _mock_face_at(point: list[float]) -> tuple[float, float, float] | None:
        """Return the outward normal of the mock block face containing ``point``."""
        if not all(-1e-6 <= c <= 10.0 + 1e-6 for c in point):
            return None
        for axis in range(3):
            for value, sign in ((0.0, -1.0), (10.0, 1.0)):
                if abs(point[axis] - value) <= 1e-6:
                    normal = [0.0, 0.0, 0.0]
                    normal[axis] = sign
                    return (normal[0], normal[1], normal[2])
        return None

    async def list_configurations(self) -> AdapterResult[list[str]]:
        """Mock configuration listing for the active model.

        Returns:
            AdapterResult[list[str]]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active model",
            )

        await asyncio.sleep(self._delays["model_operation"] / 2)
        self._operation_count += 1

        tracked = self._mock_tracked_configs()
        active = self._current_model.configuration or "Default"
        if tracked is not None:
            configs = list(tracked["names"])
        else:
            configs = [active] if active == "Default" else ["Default", active]

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=configs,
            execution_time=self._delays["model_operation"] / 2,
        )

    async def create_part(
        self,
        name: str | None = None,
        units: str | None = None,
        template: str | None = None,
    ) -> AdapterResult[SolidWorksModel]:
        """Mock creating a new part.

        Args:
            name (str | None): The name value. Defaults to None.
            units (str | None): The units value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        if not self._connected:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        token = "mm"
        if units is not None and str(units).strip():
            token = _normalise_mock_unit_system(str(units))
            if token is None:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=(
                        f"Unrecognised units {units!r}. "
                        "Expected one of: mm, cm, m, in, ft."
                    ),
                )

        await asyncio.sleep(self._delays["model_operation"])
        self._operation_count += 1

        model_id = name or f"Part{len(self._models) + 1}"
        model = SolidWorksModel(
            path=f"Mock://{model_id}.sldprt",
            name=f"{model_id}",
            type="Part",
            is_active=True,
            configuration="Default",
            properties={
                "created": datetime.now().isoformat(),
                "mock": True,
                "units": token,
                "template": template,
            },
        )

        self._current_model = model
        self._models[model.path] = model

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=model,
            execution_time=self._delays["model_operation"],
        )

    async def create_assembly(
        self, name: str | None = None, template: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Mock creating a new assembly.

        Args:
            name (str | None): The name value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        if not self._connected:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        await asyncio.sleep(self._delays["model_operation"])
        self._operation_count += 1

        self._mates = []
        self._components = []
        self._mold_state.clear()
        self._component_states.clear()
        self._component_paths.clear()
        self._component_configs.clear()
        self._component_placements.clear()
        model_id = name or f"Assembly{len(self._models) + 1}"
        model = SolidWorksModel(
            path=f"Mock://{model_id}.sldasm",
            name=f"{model_id}",
            type="Assembly",
            is_active=True,
            configuration="Default",
            properties={
                "created": datetime.now().isoformat(),
                "mock": True,
                "template": template,
            },
        )

        self._current_model = model
        self._models[model.path] = model

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=model,
            execution_time=self._delays["model_operation"],
        )

    async def create_drawing(
        self, name: str | None = None, template: str | None = None
    ) -> AdapterResult[SolidWorksModel]:
        """Mock creating a new drawing.

        Args:
            name (str | None): The name value. Defaults to None.
            template (str | None): Template file path. Defaults to None.

        Returns:
            AdapterResult[SolidWorksModel]: The result produced by the operation.
        """
        if not self._connected:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        await asyncio.sleep(self._delays["model_operation"])
        self._operation_count += 1

        model_id = name or f"Drawing{len(self._models) + 1}"
        model = SolidWorksModel(
            path=f"Mock://{model_id}.slddrw",
            name=f"{model_id}",
            type="Drawing",
            is_active=True,
            configuration="Default",
            properties={
                "created": datetime.now().isoformat(),
                "mock": True,
                "template": template,
            },
        )

        self._current_model = model
        self._models[model.path] = model

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=model,
            execution_time=self._delays["model_operation"],
        )

    async def create_extrusion(
        self,
        params: ExtrusionParameters | str,
        depth: float | None = None,
        direction: str | None = None,
    ) -> AdapterResult[SolidWorksFeature]:
        """Mock creating an extrusion feature.

        Args:
            params (ExtrusionParameters | str): The params value.
            depth (float | None): The depth value. Defaults to None.
            direction (str | None): The direction value. Defaults to None.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        if isinstance(params, str):
            params = ExtrusionParameters(depth=depth or 0.0)

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1

        feature_id = f"Boss-Extrude{len(self._features) + 1}"
        feature = SolidWorksFeature(
            name=feature_id,
            type="Extrusion",
            id=str(uuid.uuid4()),
            parameters={
                "depth": params.depth,
                "direction": direction or "blind",
                "draft_angle": params.draft_angle,
                "reverse_direction": params.reverse_direction,
                "both_directions": params.both_directions,
                "end_condition": "MidPlane"
                if params.both_directions
                else params.end_condition,
                "thin_feature": params.thin_feature,
                "thin_thickness": params.thin_thickness,
                "thin_side": params.thin_side if params.thin_feature else None,
                "merge_result": params.merge_result,
            },
            properties={"created": datetime.now().isoformat(), "mock": True},
        )

        feature_key = feature.id or feature.name
        self._features[feature_key] = feature
        # Give surfacing cuts a nominal solid with a 1000 mm² cross section.
        self._sf_mock_solids().append(
            {"name": feature.name, "volume_mm3": 1000.0 * params.depth}
        )
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=feature,
            execution_time=self._delays["feature_operation"],
        )

    async def create_revolve(
        self, params: RevolveParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Mock creating a revolve feature.

        Args:
            params (RevolveParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1

        feature_id = f"Boss-Revolve{len(self._features) + 1}"
        feature = SolidWorksFeature(
            name=feature_id,
            type="Revolve",
            id=str(uuid.uuid4()),
            parameters={
                "angle": params.angle,
                "reverse_direction": params.reverse_direction,
                "both_directions": params.both_directions,
                "thin_feature": params.thin_feature,
                "thin_thickness": params.thin_thickness,
            },
            properties={"created": datetime.now().isoformat(), "mock": True},
        )

        feature_key = feature.id or feature.name
        self._features[feature_key] = feature
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=feature,
            execution_time=self._delays["feature_operation"],
        )

    async def create_sweep(
        self, params: SweepParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Mock creating a sweep feature.

        Args:
            params (SweepParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        from .solidworks.surfacing import check_sweep

        problem = check_sweep(
            getattr(params, "guide_curves", None),
            getattr(params, "guide_edge_points_mm", None),
            getattr(params, "orientation", "follow_path"),
        )
        if problem:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1

        feature_id = f"Boss-Sweep{len(self._features) + 1}"
        feature = SolidWorksFeature(
            name=feature_id,
            type="Sweep",
            id=str(uuid.uuid4()),
            parameters={
                "path": params.path,
                "twist_along_path": params.twist_along_path,
                "twist_angle": params.twist_angle,
            },
            properties={"created": datetime.now().isoformat(), "mock": True},
        )

        feature_key = feature.id or feature.name
        self._features[feature_key] = feature
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=feature,
            execution_time=self._delays["feature_operation"],
        )

    async def create_loft(
        self, params: LoftParameters
    ) -> AdapterResult[SolidWorksFeature]:
        """Mock creating a loft feature.

        Args:
            params (LoftParameters): The params value.

        Returns:
            AdapterResult[SolidWorksFeature]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1

        feature_id = f"Boss-Loft{len(self._features) + 1}"
        feature = SolidWorksFeature(
            name=feature_id,
            type="Loft",
            id=str(uuid.uuid4()),
            parameters={
                "profiles": params.profiles,
                "guide_curves": params.guide_curves,
                "start_tangent": params.start_tangent,
                "end_tangent": params.end_tangent,
            },
            properties={"created": datetime.now().isoformat(), "mock": True},
        )

        feature_key = feature.id or feature.name
        self._features[feature_key] = feature
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=feature,
            execution_time=self._delays["feature_operation"],
        )

    async def create_sketch(self, plane: str) -> AdapterResult[dict[str, Any]]:  # type: ignore[override]
        """Mock creating a sketch.

        Args:
            plane (str): The plane value.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        if not self._current_model:
            # Legacy tests start sketching immediately after connect.
            await self.create_part()

        planes = [*sorted(self._BUILTIN_PLANES), *self._reference_planes]
        if not set(plane_candidates(plane)) & set(planes):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Failed to select plane: {plane}. Planes in this document: "
                    f"{', '.join(planes)}"
                ),
            )

        await asyncio.sleep(self._delays["sketch_operation"])
        self._operation_count += 1

        sketch_id = f"Sketch{len(self._sketches) + 1}"
        self._sketches[sketch_id] = plane
        self._mark_modified()
        self._current_sketch = sketch_id
        self._mock_lines = {}
        self._mock_arcs = {}

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "id": sketch_id,
                "name": sketch_id,
                "sketch_name": sketch_id,
                "plane": plane,
            },
            execution_time=self._delays["sketch_operation"],
        )

    async def add_sketch_line(
        self,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        construction: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Legacy compatibility wrapper around add_line.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.
            construction (bool): The construction value. Defaults to False.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        result = await self.add_line(x1, y1, x2, y2, construction)
        if not result.is_success:
            return AdapterResult(
                status=result.status,
                error=result.error,
                execution_time=result.execution_time,
            )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "id": result.data,
                "start": {"x": x1, "y": y1},
                "end": {"x": x2, "y": y2},
                "construction": construction,
            },
            execution_time=result.execution_time,
        )

    async def save_file(
        self, file_path: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Legacy compatibility save operation for tests.

        Args:
            file_path (str | None): Path to the target file. Defaults to None.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active model",
            )
        await asyncio.sleep(0.02)
        self._operation_count += 1
        resolved_path = file_path or self._current_model.path
        if self._current_model.type == "Assembly":
            self._saved_mates[resolved_path.casefold()] = self._mates
            self._saved_instances[resolved_path.casefold()] = self._components
        model = self._current_model
        self._modified_paths.discard(model.path)
        if file_path and file_path != model.path:
            self._models.pop(model.path, None)
            model.path = file_path
            model.name = file_path.replace("\\", "/").split("/")[-1]
            self._models[file_path] = model
        if self._current_model.properties and self._current_model.properties.get(
            "modified"
        ):
            self._current_model.properties["modified"] = False
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"file_path": resolved_path, "saved": True},
            execution_time=0.02,
        )

    def _record_geometry(self, dimensions: int, relations: int = 0) -> None:
        """Approximate missing dimensions and candidate relations per sketch."""
        name = self._current_sketch
        assert name is not None
        dims, rels = self._sketch_pending.get(name, (0, 0))
        self._sketch_pending[name] = (dims + dimensions, rels + relations)

    async def add_line(
        self, x1: float, y1: float, x2: float, y2: float, construction: bool = False
    ) -> AdapterResult[str]:
        """Mock adding a line to sketch.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        line_id = f"Line{random.randint(1000, 9999)}"
        self._sketch_entity_ids.add(line_id)
        self._record_geometry(4)
        self._mark_modified()
        self._mock_lines[line_id] = [float(x1), float(y1), float(x2), float(y2)]

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=line_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def add_centerline(
        self, x1: float, y1: float, x2: float, y2: float
    ) -> AdapterResult[str]:
        """Mock adding a construction centerline to sketch.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        centerline_id = f"Centerline_{random.randint(1000, 9999)}"
        self._sketch_entity_ids.add(centerline_id)
        self._record_geometry(4)
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=centerline_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def add_spline(
        self, points: list[dict[str, float]], closed: bool = False
    ) -> AdapterResult[str]:
        """Mock adding a NURBS spline through the supplied points.

        Args:
            points (list[dict[str, float]]): Ordered control points with
                ``"x"`` / ``"y"`` (and, in a 3D sketch, ``"z"``) keys.
                Minimum 2 points.
            closed (bool): Close the spline; needs at least 3 points.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )
        if len(points) < 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="add_spline requires at least 2 points",
            )
        if closed and len(points) < 3:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="A closed spline needs at least 3 points",
            )
        # Match the real adapter's point contract: each dict must carry
        # both ``x`` and ``y`` keys, or the live impl raises KeyError on
        # ``point["x"]``. Validating here keeps mock/live parity so tests
        # that pass against the mock won't fail live on malformed input.
        for index, point in enumerate(points):
            if not isinstance(point, dict) or "x" not in point or "y" not in point:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=(
                        f"add_spline point at index {index} is missing "
                        "required 'x' and/or 'y' keys"
                    ),
                )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        spline_id = f"Spline_{random.randint(1000, 9999)}"
        self._sketch_entity_ids.add(spline_id)
        self._record_geometry(4)
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=spline_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def add_circle(
        self,
        center_x: float,
        center_y: float,
        radius: float,
        construction: bool = False,
    ) -> AdapterResult[str]:
        """Mock adding a circle to sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            radius (float): The radius value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        circle_id = f"Circle{random.randint(1000, 9999)}"
        self._sketch_entity_ids.add(circle_id)
        self._record_geometry(3)
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=circle_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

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
        """Mock adding a circular arc to sketch (direction checked only).

        Args:
            center_x (float): Arc centre X.
            center_y (float): Arc centre Y.
            start_x (float): Arc start point X.
            start_y (float): Arc start point Y.
            end_x (float): Arc end point X.
            end_y (float): Arc end point Y.
            direction (str): ``counterclockwise`` or ``clockwise``.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if direction not in ARC_DIRECTIONS:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"direction must be one of {sorted(ARC_DIRECTIONS)}",
            )
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        arc_id = f"Arc_{random.randint(1000, 9999)}"
        self._sketch_entity_ids.add(arc_id)
        self._record_geometry(5)
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=arc_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def add_rectangle(
        self, x1: float, y1: float, x2: float, y2: float, construction: bool = False
    ) -> AdapterResult[str]:
        """Mock adding a rectangle to sketch.

        Args:
            x1 (float): The x1 value.
            y1 (float): The y1 value.
            x2 (float): The x2 value.
            y2 (float): The y2 value.
            construction (bool): Make it construction geometry. Defaults to False.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )

        await asyncio.sleep(self._delays["sketch_operation"])
        self._operation_count += 1

        rect_id = f"Rectangle{random.randint(1000, 9999)}"
        sides = {s: f"{rect_id}_{s}" for s in ("bottom", "right", "top", "left")}
        self._sketch_entity_ids.update((rect_id, *sides.values()))
        self._record_geometry(4, 4)
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=rect_id,
            execution_time=self._delays["sketch_operation"],
            metadata={"sides": sides},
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
        """Measure the arc in the parabola's local coordinate system."""
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )

        dx, dy = focus_x - apex_x, focus_y - apex_y
        focal = math.hypot(dx, dy)
        if not focal:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Focus and apex must differ"
            )

        def arc_length_from_apex(x: float, y: float) -> float:
            # Project onto the tangent at the apex. Integrate sqrt(1 + (u / 2f)^2).
            u = ((x - apex_x) * dy - (y - apex_y) * dx) / focal
            slope = u / (2 * focal)
            return 0.5 * u * math.hypot(1, slope) + focal * math.asinh(slope)

        length = abs(
            arc_length_from_apex(end_x, end_y) - arc_length_from_apex(start_x, start_y)
        )
        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1
        entity_id = f"Parabola_{random.randint(1000, 9999)}"
        self._sketch_entity_ids.add(entity_id)
        self._record_geometry(6)
        self._mark_modified()
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"id": entity_id, "length_mm": length},
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def add_ellipse(
        self,
        center_x: float,
        center_y: float,
        major_axis: float,
        minor_axis: float,
        angle_deg: float = 0.0,
    ) -> AdapterResult[str]:
        """Mock adding an ellipse to sketch.

        Args:
            center_x (float): Ellipse centre X in millimetres.
            center_y (float): Ellipse centre Y in millimetres.
            major_axis (float): Full major-axis length in millimetres.
            minor_axis (float): Full minor-axis length in millimetres.
            angle_deg (float): Major axis angle from the sketch x axis.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        ellipse_id = f"Ellipse_{random.randint(1000, 9999)}"
        self._sketch_entity_ids.add(ellipse_id)
        self._record_geometry(5)
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=ellipse_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def add_polygon(
        self, center_x: float, center_y: float, radius: float, sides: int
    ) -> AdapterResult[str]:
        """Mock adding a regular polygon to sketch.

        Args:
            center_x (float): Polygon centre X in millimetres.
            center_y (float): Polygon centre Y in millimetres.
            radius (float): Circumradius in millimetres (distance from centre
                to each vertex; matches the real adapter's
                ``CreatePolygon(..., Inscribed=True)`` semantics).
            sides (int): Number of polygon sides.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        # ID format mirrors the real PyWin32 adapter, which uses
        # ``_register_sketch_entity("Polygon", ...)`` (counter-based) so the
        # returned ID is a valid input to downstream sketch_linear_pattern /
        # sketch_circular_pattern / sketch_mirror / sketch_offset calls.
        polygon_id = f"Polygon_{len(self._sketch_entity_ids) + 1}"
        self._sketch_entity_ids.add(polygon_id)
        self._record_geometry(4)
        self._mark_modified()
        _ = sides  # informational only; the sides count is no longer part of the ID

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=polygon_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def sketch_linear_pattern(
        self,
        entities: list[str],
        direction_x: float,
        direction_y: float,
        spacing: float,
        count: int,
    ) -> AdapterResult[str]:
        """Mock creating a linear sketch pattern.

        Mirrors the real adapter's validation rules — empty entities,
        count < 2, non-positive spacing, and a zero direction vector each
        produce a clear error without "creating" a pattern.

        Args:
            entities (list[str]): Seed entity IDs.
            direction_x (float): Pattern direction X component.
            direction_y (float): Pattern direction Y component.
            spacing (float): Distance between instances in millimetres.
            count (int): Total number of instances (including the seed).

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )
        if not entities:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="sketch_linear_pattern requires at least one entity",
            )
        if count < 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="sketch_linear_pattern requires count >= 2",
            )
        if spacing <= 0:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="sketch_linear_pattern requires spacing > 0",
            )
        if math.hypot(direction_x, direction_y) < 1e-9:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=("sketch_linear_pattern requires a non-zero direction vector"),
            )
        for ent in entities:
            if ent not in self._sketch_entity_ids:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=(
                        f"Unknown sketch entity '{ent}'. Use IDs returned by "
                        "add_line/add_arc/add_circle/add_spline/add_centerline."
                    ),
                )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        pattern_id = f"LinearPattern_{count}x{spacing}_{random.randint(1000, 9999)}"
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=pattern_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def sketch_circular_pattern(
        self,
        entities: list[str],
        angle: float,
        count: int,
    ) -> AdapterResult[str]:
        """Mock creating a circular sketch pattern around the sketch origin.

        Args:
            entities (list[str]): Seed entity IDs.
            angle (float): Total swept angle in degrees.
            count (int): Total number of instances (including the seed).

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )
        if not entities:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="sketch_circular_pattern requires at least one entity",
            )
        if count < 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="sketch_circular_pattern requires count >= 2",
            )
        if angle <= 0:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="sketch_circular_pattern requires angle > 0",
            )
        for ent in entities:
            if ent not in self._sketch_entity_ids:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=(
                        f"Unknown sketch entity '{ent}'. Use IDs returned by "
                        "add_line/add_arc/add_circle/add_spline/add_centerline."
                    ),
                )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        pattern_id = f"CircularPattern_{count}x{angle}deg_{random.randint(1000, 9999)}"
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=pattern_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def sketch_mirror(
        self, entities: list[str], mirror_line: str
    ) -> AdapterResult[str]:
        """Mock mirroring sketch entities about a centerline.

        Args:
            entities (list[str]): IDs of segments to mirror.
            mirror_line (str): ID of the centerline to mirror across.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )
        if not entities:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="sketch_mirror requires at least one entity",
            )
        if not mirror_line:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "sketch_mirror requires a mirror_line entity ID (add_centerline)"
                ),
            )
        if mirror_line not in self._sketch_entity_ids:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Unknown mirror_line entity '{mirror_line}'. Use the "
                    "ID returned by add_centerline."
                ),
            )
        # Mirror the real adapter — IModelDoc2::SketchMirror needs a
        # centreline as the mirror axis; other segments silently no-op.
        if not mirror_line.startswith("Centerline_"):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"mirror_line must be a centerline (from add_centerline), "
                    f"got '{mirror_line}'"
                ),
            )
        for ent in entities:
            if ent not in self._sketch_entity_ids:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=(
                        f"Unknown sketch entity '{ent}'. Use IDs returned by "
                        "add_line/add_arc/add_circle/add_spline/add_centerline."
                    ),
                )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        mirror_id = f"Mirror_{mirror_line}_{random.randint(1000, 9999)}"
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=mirror_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def sketch_offset(
        self,
        entities: list[str],
        offset_distance: float,
        reverse_direction: bool,
    ) -> AdapterResult[str]:
        """Mock offsetting sketch entities by a fixed distance.

        Args:
            entities (list[str]): IDs of segments to offset.
            offset_distance (float): Distance in millimetres. Must be > 0.
            reverse_direction (bool): Flip the offset direction.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )
        if not entities:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="sketch_offset requires at least one entity",
            )
        if offset_distance <= 0:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "sketch_offset requires offset_distance > 0 — use "
                    "reverse_direction to flip the side"
                ),
            )
        for ent in entities:
            if ent not in self._sketch_entity_ids:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=(
                        f"Unknown sketch entity '{ent}'. Use IDs returned by "
                        "add_line/add_arc/add_circle/add_spline/add_centerline."
                    ),
                )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        direction = "inward" if reverse_direction else "outward"
        offset_id = f"Offset_{offset_distance}_{direction}_{random.randint(1000, 9999)}"
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=offset_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def add_sketch_constraint(
        self,
        entity1: str,
        entity2: str | None,
        relation_type: str,
        entity3: str | None = None,
    ) -> AdapterResult[str]:
        """Mock adding a geometric constraint between sketch entities.

        Args:
            entity1 (str): Primary sketch-entity ID.
            entity2 (str | None): Secondary sketch-entity ID, or None for
                single-entity relations (horizontal, vertical, fix).
            relation_type (str): Constraint name (see RELATION_NAME_MAP).
            entity3 (str | None): Third entity ID — only used by the
                ``symmetric`` relation (the centerline of symmetry). All
                other relation types reject a non-null ``entity3``.

        Returns:
            AdapterResult[str]: SUCCESS with a placeholder constraint ID, or
                ERROR if no active sketch, the relation_type is unsupported,
                arity is wrong, or an entity ID is unknown.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )

        rt_norm = (relation_type or "").strip().lower()
        if rt_norm not in RELATION_NAME_MAP:
            supported = ", ".join(sorted(RELATION_NAME_MAP))
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Unsupported relation type '{relation_type}'. "
                    f"Supported: {supported}"
                ),
            )

        # Arity validation — mirror the real adapter
        if rt_norm == "symmetric":
            if entity2 is None or entity3 is None:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=(
                        f"Relation '{relation_type}' requires entity1, "
                        "entity2, and entity3 (the centerline of symmetry)"
                    ),
                )
        elif entity3 is not None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Relation '{relation_type}' does not accept entity3 — "
                    "only 'symmetric' takes a third entity (the centerline)"
                ),
            )

        # Validate entity IDs against the in-process sketch-entity registry
        # so the mock surfaces the same "Unknown sketch entity" error as the
        # real adapter (which checks adapter._sketch_entities).
        for ent in (entity1, entity2, entity3):
            if ent is not None and ent not in self._sketch_entity_ids:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=(
                        f"Unknown sketch entity '{ent}'. Use IDs returned by "
                        "add_line/add_arc/add_circle/add_spline/add_centerline."
                    ),
                )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._operation_count += 1

        constraint_id = f"Constraint_{relation_type}_{random.randint(1000, 9999)}"

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=constraint_id,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def exit_sketch(self) -> AdapterResult[None]:
        """Mock exiting sketch mode.

        Returns:
            AdapterResult[None]: The result produced by the operation.
        """
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.WARNING, error="No active sketch to exit"
            )

        await asyncio.sleep(self._delays["sketch_operation"] / 2)
        self._current_sketch = None

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=None,
            execution_time=self._delays["sketch_operation"] / 2,
        )

    async def fully_define_sketch(
        self,
        sketch_name: str | None = None,
        relations: bool = True,
        dimensions: bool = True,
        datum: str = "origin",
    ) -> AdapterResult[dict[str, Any]]:
        """Add constraints and report the change in sketch definition."""
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        name = sketch_name or self._current_sketch
        if not name:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active sketch"
            )
        if name not in self._sketches:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Sketch not found: {name}"
            )
        if self._current_sketch and self._current_sketch != name:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="A different sketch is open"
            )
        if datum != "origin":
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Sketch datum must be origin"
            )
        self._current_sketch = name
        pending, inferred = self._sketch_pending.get(name, (0, 0))
        added = pending if dimensions else 0
        self._sketch_pending[name] = (
            pending - added,
            0 if relations or dimensions else inferred,
        )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "state_before": "under_defined" if pending else "fully_defined",
                "state_after": "under_defined" if pending - added else "fully_defined",
                "relations_added": inferred if relations else 0,
                "dimensions_added": added,
            },
        )

    async def check_sketch_fully_defined(
        self, sketch_name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock check for sketch definition status.

        Args:
            sketch_name (str | None): Optional sketch name to inspect. Defaults to None.

        Returns:
            AdapterResult[dict[str, Any]]: Definition status payload.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active model",
            )

        await asyncio.sleep(self._delays["sketch_operation"] / 3)
        self._operation_count += 1

        resolved_name = (
            sketch_name
            or self._current_sketch
            or next(reversed(self._sketches), "Sketch1")
        )
        defined = self._sketch_pending.get(resolved_name, (0, 0))[0] == 0
        if sketch_name and sketch_name not in self._sketches:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Sketch not found: {sketch_name}",
            )

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "sketch_name": resolved_name,
                "is_fully_defined": defined,
                "definition_state": "fully_defined" if defined else "under_defined",
                "source": "mock",
                "raw_status": defined,
            },
            execution_time=self._delays["sketch_operation"] / 3,
        )

    async def get_mass_properties(self) -> AdapterResult[MassProperties]:
        """Mock getting mass properties.

        Returns:
            AdapterResult[MassProperties]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1

        # Generate realistic mock data
        properties = MassProperties(
            volume=random.uniform(1000, 100000),  # mm³
            surface_area=random.uniform(1000, 50000),  # mm²
            mass=random.uniform(0.1, 50.0),  # kg (assuming typical density)
            center_of_mass=[
                random.uniform(-100, 100),
                random.uniform(-100, 100),
                random.uniform(-100, 100),
            ],
            moments_of_inertia={
                "Ixx": random.uniform(1, 1e3),  # kg·m²
                "Iyy": random.uniform(1, 1e3),
                "Izz": random.uniform(1, 1e3),
                "Ixy": random.uniform(-100, 100),
                "Ixz": random.uniform(-100, 100),
                "Iyz": random.uniform(-100, 100),
            },
        )

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=properties,
            execution_time=self._delays["feature_operation"],
        )

    async def export_image(self, payload: dict) -> AdapterResult[dict]:
        """Mock export of a PNG/JPG viewport screenshot.

        Args:
            payload (dict): The payload value.

        Returns:
            AdapterResult[dict]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        import pathlib

        from .solidworks import bitmap
        from .solidworks.output_files import checked_extension

        file_path = payload.get("file_path", "")
        width = int(payload.get("width", 1280))
        height = int(payload.get("height", 720))
        try:
            orientation = bitmap.checked_view(payload.get("view_orientation"))
            checked_extension(file_path, bitmap.IMAGE_EXTENSIONS)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        wanted = payload.get("model_path")
        if wanted and os.path.normcase(os.path.abspath(wanted)) != os.path.normcase(
            os.path.abspath(self._current_model.path)
        ):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"model_path {wanted} is not the active document "
                f"({self._current_model.path}), which is the one pictured. Open it "
                "(open_model) or activate it (activate_document) first.",
            )

        await asyncio.sleep(0.3)
        self._operation_count += 1

        out = pathlib.Path(file_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        replaced = {"replaced_existing": True} if out.is_file() else {}

        # Write a valid 1×1 white PNG binary so UI image tags don't break
        _PNG_1X1_WHITE = (
            b"\x89PNG\r\n\x1a\n"  # PNG signature
            b"\x00\x00\x00\rIHDR"  # IHDR chunk length+type
            b"\x00\x00\x00\x01\x00\x00\x00\x01"  # 1x1
            b"\x08\x02\x00\x00\x00\x90wS\xde"  # 8-bit RGB + CRC
            b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xff\xff\xff\x00\x05\xfe\x02\xfe\xdc\xcaY\xe7"  # IDAT
            b"\x00\x00\x00\x00IEND\xaeB`\x82"  # IEND
        )
        out.write_bytes(_PNG_1X1_WHITE)

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "file_path": file_path,
                "format": "PNG",
                "dimensions": f"{width}x{height}",
                "view": orientation,
                **replaced,
            },
            execution_time=0.3,
            metadata={"mock": True, "orientation": orientation},
        )

    async def pack_and_go_assembly(
        self,
        source_path: str,
        target_dir: str,
    ) -> AdapterResult[dict]:
        """Mock Pack-and-Go: simulate copying an assembly to a target directory.

        Args:
            source_path (str): Path to the source .sldasm file.
            target_dir (str): Directory to copy files into.

        Returns:
            AdapterResult[dict]: Simulated pack-and-go result.
        """
        import pathlib

        await asyncio.sleep(0.05)
        self._operation_count += 1

        source = pathlib.Path(source_path)
        out_dir = pathlib.Path(target_dir)
        mock_parts = [f"MockPart{i}.SLDPRT" for i in range(1, 3)]
        source_files = [str(source)] + [str(source.parent / p) for p in mock_parts]
        copied_files = [str(out_dir / source.name)] + [
            str(out_dir / p) for p in mock_parts
        ]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "source_assembly": str(source),
                "target_dir": str(out_dir),
                "copied_files": copied_files,
                "source_files": source_files,
                "renamed": {},
                "relinked": len(mock_parts),
                "references_checked": len(mock_parts),
            },
            execution_time=0.05,
            metadata={"mock": True},
        )

    async def print_document(
        self,
        printer: str | None = None,
        sheets: Any = "all",
        copies: int = 1,
        output_file: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock printing to "Microsoft Print to PDF"; a file gets one page per sheet."""
        from .solidworks import printing as _pr

        try:
            request = _pr.print_request(printer, sheets, copies, output_file)
            name = _pr.pick_printer(
                request["printer"], ["Microsoft Print to PDF"], "Microsoft Print to PDF"
            )
        except (ValueError, LookupError) as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if request["output_file"] is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{name!r} prints to a file: give output_file, or it would stop "
                "to ask where to save.",
            )
        wanted = request["sheets"]
        first, last = (1, 1) if wanted in ("all", "current") else tuple(wanted)
        pages = (last - first + 1) * request["copies"]
        replaced = (
            {"replaced_existing": True}
            if os.path.exists(request["output_file"])
            else {}
        )
        with open(request["output_file"], "wb") as handle:
            handle.write(b"%PDF-1.7 " + b"<< /Type /Page >> " * pages)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "printer": name,
                "sheets": [first, last],
                "copies": request["copies"],
                "output_file": request["output_file"],
                "file_size_bytes": os.path.getsize(request["output_file"]),
                "pages": _pr.pdf_pages(request["output_file"]),
                **replaced,
            },
        )

    async def export_file(
        self,
        file_path: str,
        format_type: str,
        *,
        selected_only: bool = False,
        stl_options: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, float] | None]:
        """Mock exporting a file.

        Args:
            file_path (str): Path to the target file.
            format_type (str): The format type value.
            selected_only: Keep and require a nonempty selection.
            stl_options: Validated STL settings for export and readback.

        Returns:
            AdapterResult[dict[str, float] | None]: The result produced by the operation.
        """
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        from .solidworks.file_conversion import (
            EMPTY_SELECTION,
            EXPORT_EXTENSIONS,
            MODEL_FORMATS,
            checked_export_path,
        )

        metadata: dict[str, Any] = {
            "exported_format": format_type,
            "file_path": file_path,
        }
        if format_type.lower() in EXPORT_EXTENSIONS:
            try:
                checked_export_path(file_path, format_type)
            except ValueError as exc:
                return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if os.path.isfile(file_path):
            metadata["replaced_existing"] = True
        if format_type.lower() in MODEL_FORMATS:
            count = len(self._selection)
            if selected_only:
                if not count:
                    return AdapterResult(
                        status=AdapterResultStatus.ERROR, error=EMPTY_SELECTION
                    )
                metadata["export_selection"] = {"selection_count": count}
            else:
                await self.clear_selection()
                metadata["export_selection"] = {"selection_cleared": count}

        # Simulate export time based on format
        export_times = {
            "step": 2.0,
            "iges": 1.5,
            "stl": 1.0,
            "pdf": 0.5,
            "jpg": 0.3,
            "glb": 1.2,
            "gltf": 1.2,
        }

        format_lower = format_type.lower()
        delay = export_times.get(format_lower, 1.0)

        await asyncio.sleep(delay)
        self._operation_count += 1

        measurements = None
        if format_lower == "stl":
            import pathlib

            out = pathlib.Path(file_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            from .solidworks import stl_mesh

            settings = stl_options or {"units": "mm", "binary": False}
            stl_mesh.write_box(out, settings["units"], settings["binary"])
            if stl_options is not None:
                measurements = stl_mesh.measure(out, settings["units"], 24000.0)

        if format_lower in ("parasolid", "3mf", "sat", "amf", "ifc", "vda"):
            import pathlib
            import zipfile

            from .solidworks import export_formats as _ef

            out = pathlib.Path(file_path)
            out.parent.mkdir(parents=True, exist_ok=True)
            if format_lower == "3mf":
                with zipfile.ZipFile(out, "w") as package:
                    package.writestr("3D/3dmodel.model", _ef.box_3mf(60.0, 40.0, 10.0))
            else:
                out.write_bytes(_ef.mock_file(format_lower))

        self._exported_paths = getattr(self, "_exported_paths", set())
        self._exported_paths.add(os.path.abspath(file_path))
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=measurements,
            execution_time=delay,
            metadata=metadata,
        )

    def _written_size(self, path: str) -> int | None:
        """A file the mock wrote, or a placeholder size for one it only pretended to."""
        size = SolidWorksFileConversionMixin._written_size(self, path)
        if size is None and os.path.abspath(path) in getattr(
            self, "_exported_paths", set()
        ):
            return 2048
        return size

    async def get_dimension(self, name: str) -> AdapterResult[float]:
        """Mock getting a dimension value.

        Args:
            name (str): The name value.

        Returns:
            AdapterResult[float]: The result produced by the operation.
        """
        await asyncio.sleep(0.05)  # Very fast operation
        self._operation_count += 1

        values = self._mock_active_values()
        if name in values:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data=values[name],
                execution_time=0.05,
            )
        else:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Dimension '{name}' not found"
            )

    async def set_dimension(
        self, name: str, value: float
    ) -> AdapterResult[dict[str, Any]]:
        """Mock setting a dimension value.

        Args:
            name (str): The name value.
            value (float): The value value.

        Returns:
            AdapterResult[dict[str, Any]]: ``old_value``, ``new_value``, ``units``.
        """
        await asyncio.sleep(0.1)  # Fast operation
        self._operation_count += 1
        old = self._mock_active_values().get(name)

        if self._current_model and self._current_model.properties is not None:
            self._current_model.properties["modified"] = True
        tracked = self._mock_tracked_configs()
        if tracked is None:
            self._dimensions[name] = value
        else:  # the active configuration only, as SOLIDWORKS does
            tracked["values"][tracked["active"]][name] = value
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"old_value": old, "new_value": value, "units": "mm"},
            execution_time=0.1,
        )

    async def set_units(self, unit_system: str) -> AdapterResult[dict[str, Any]]:
        """Mock setting the active document's linear unit system.

        Mirrors the real adapter: an unrecognised token is an error, and the
        applied token is recorded on the current model's ``properties``.

        Args:
            unit_system (str): One of ``mm``, ``cm``, ``m``, ``in``, ``ft``
                (aliases such as ``inch`` / ``millimeters`` accepted).

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        await asyncio.sleep(0.1)

        token = _normalise_mock_unit_system(unit_system)
        if token is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Unrecognised unit system {unit_system!r}. "
                    "Expected one of: mm, cm, m, in, ft."
                ),
            )
        if self._current_model is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        self._operation_count += 1
        props = dict(self._current_model.properties or {})
        props["units"] = token
        self._current_model.properties = props
        self._mark_modified()

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"unit_system": token, "verified": True},
            execution_time=0.1,
        )

    async def get_solidworks_options(self) -> AdapterResult[dict[str, Any]]:
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"options": self._options.copy()}
        )

    async def set_solidworks_options(
        self, options: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        before = {k: self._options[k] for k in options}
        self._options.update(options)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"before": before, "after": options.copy()},
        )

    async def list_addins(self) -> AdapterResult[dict[str, Any]]:
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"addins": [entry.copy() for entry in self._addins]},
        )

    async def set_addin(
        self, clsid: str, loaded: bool | None, load_at_startup: bool | None
    ) -> AdapterResult[dict[str, Any]]:
        for entry in self._addins:
            if entry["clsid"] == clsid.upper():
                before = entry.copy()
                if loaded is not None:
                    entry["loaded"] = loaded
                if load_at_startup is not None:
                    entry["load_at_startup"] = load_at_startup
                return AdapterResult(
                    status=AdapterResultStatus.SUCCESS,
                    data={"before": before, "after": entry.copy()},
                )
        return AdapterResult(
            status=AdapterResultStatus.ERROR, error=f"Add-in {clsid} is not registered"
        )

    def _mark_modified(self) -> None:
        """Keep the mock save flag with the document across activation changes."""
        if self._current_model is not None:
            self._modified_paths.add(self._current_model.path)

    async def clear_selection(self) -> AdapterResult[dict[str, Any]]:
        """Clear the selection used by mock feature operations."""
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active document"
            )
        self._selection.clear()
        self._selection_cleared = True
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"selection_count": 0}
        )

    async def list_unsaved_documents(self) -> AdapterResult[dict[str, Any]]:
        """Mock paths identify new documents until their first save."""
        if not self._connected:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )
        pending = []
        for model in self._models.values():
            never = not model.path or model.path.startswith("Mock://")
            modified = model.path in self._modified_paths
            if modified or never:
                pending.append(
                    {
                        "title": model.name,
                        "path": "" if never else model.path,
                        "type": model.type,
                        "modified": modified,
                        "never_saved": never,
                    }
                )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "documents": pending,
                "count": len(pending),
                "open_count": len(self._models),
            },
        )

    async def get_solidworks_health(self) -> AdapterResult[dict[str, Any]]:
        """Return simulated process values and actual mock document counts."""
        if not self._connected:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "pid": 1234,
                "working_set_mb": 512.0,
                "private_mb": 384.0,
                "revision": "Mock",
                "responding": True,
                "response_ms": 1.0,
                "open_count": len(self._models),
                "modified_count": len(self._modified_paths.intersection(self._models)),
                "active_document": self._current_model.name
                if self._current_model
                else None,
                "dialog_open": False,
                "warnings": [],
            },
        )

    async def restart_solidworks(
        self, reopen: bool = True, timeout_seconds: float = 300.0
    ) -> AdapterResult[dict[str, Any]]:
        """Refuse like SolidWorks would while anything is unsaved, else 'restart'."""
        pending = await self.list_unsaved_documents()
        if not pending.is_success:
            return pending
        unsaved = pending.data["documents"]
        if unsaved:
            names = ", ".join(d["title"] for d in unsaved)
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Restart refused: {len(unsaved)} document(s) have unsaved "
                    f"changes or were never saved: {names}. Save or close them first."
                ),
                data={"unsaved": unsaved},
            )
        models = list(self._models.values())
        active = self._current_model
        if not reopen:
            self._models.clear()
            self._current_model = None
        reopened = (
            [{"title": m.name, "path": m.path, "type": m.type} for m in models]
            if reopen
            else []
        )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "restarted": True,
                "old_pid": 1234,
                "new_pid": 1235,
                "seconds": 0.0,
                "documents_before": len(models),
                "reopened": reopened,
                "failed": [],
                "active_document": active.name if reopen and active else None,
            },
        )

    async def list_open_documents(self) -> AdapterResult[list[dict[str, Any]]]:
        """Mock enumerating the currently open documents.

        Returns every model the mock has created or opened this session, with
        ``is_active`` reflecting ``self._current_model``.

        Returns:
            AdapterResult[list[dict[str, Any]]]: The result produced by the
            operation.
        """
        await asyncio.sleep(0.05)
        if not self._connected:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )

        active_path = (
            self._current_model.path if self._current_model is not None else None
        )
        docs = [
            {
                "title": model.name,
                "path": model.path,
                "type": model.type,
                "is_active": model.path == active_path,
            }
            for model in self._models.values()
        ]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data=docs, execution_time=0.05
        )

    async def activate_document(
        self, title_or_path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock making an already-open document active.

        Args:
            title_or_path (str): Title, full path, or file name of an open
                document.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        await asyncio.sleep(0.05)
        if not self._connected:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Not connected to SolidWorks"
            )
        target = (title_or_path or "").strip()
        if not target:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="title_or_path is required"
            )

        needle = target.lower()
        match = None
        for model in self._models.values():
            names = {
                model.name.lower(),
                model.path.lower(),
                model.path.rsplit("/", 1)[-1].lower(),
            }
            if needle in names:
                match = model
                break
        if match is None:
            open_titles = ", ".join(m.name for m in self._models.values()) or "none"
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"No open document matches {target!r}. Open: {open_titles}",
            )

        self._current_model = match
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"activated": match.name, "verified": True},
            execution_time=0.05,
        )

    async def insert_components(
        self, items: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """Record each successful insert, including when a later item fails."""
        from .solidworks.io import batch_failure

        if not 1 <= len(items) <= 100:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="Expected 1 to 100 component items.",
            )
        guard = self._mock_doc_error({"Assembly"}, "insert_components")
        if guard is not None:
            return guard
        rows = []
        for index, item in enumerate(items, 1):
            result = await self.insert_component(
                item["file_path"],
                item["x_mm"],
                item["y_mm"],
                item["z_mm"],
                anchor="origin",
                configuration=item.get("configuration"),
            )
            if not result.is_success:
                return batch_failure(rows, index, str(result.error))
            name = result.data["component"]
            if item.get("fixed") is not None:
                await self.set_component_state(name, fixed=item["fixed"])
            transform = await self.get_component_transform(name)
            rows.append(
                {
                    "name": name,
                    "file_path": item["file_path"],
                    "position_mm": transform.data["origin_mm"],
                }
            )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"inserted": rows, "count": len(rows)},
        )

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
        """Mock inserting a component into the active assembly.

        Records the component in ``self._components`` so repeated inserts
        accumulate and ``list_components`` reflects them.

        Args:
            file_path (str): Path to the part or sub-assembly to insert.
            x (float): X position in millimetres. Defaults to 0.0.
            y (float): Y position in millimetres. Defaults to 0.0.
            z (float): Z position in millimetres. Defaults to 0.0.
            rotation (list[float] | None): Degrees about the assembly X, Y, Z.
            anchor (str): ``center`` (bounding-box centre) or ``origin``.
            configuration (str | None): One of ``_MOCK_COMPONENT_CONFIGS``.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        import os as _os

        from .solidworks import component_configuration as _cc
        from .solidworks import component_transform as _ct

        try:
            turn = _ct.rotation_request(rotation)
            anchor = _ct.anchor_request(anchor)
            wanted = _cc.configuration_request(configuration)
            config = _cc.pick_configuration(
                _MOCK_COMPONENT_CONFIGS,
                wanted or "Default",
                _os.path.basename(file_path),
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        await asyncio.sleep(self._delays["model_operation"])
        self._operation_count += 1

        name = f"component-{len(self._components) + 1}"
        self._components.append(name)
        self._mark_modified()
        if self._current_model and self._current_model.type == "Assembly":
            self._mock_references.setdefault(self._current_model.path, []).append(
                file_path
            )
        matrix = _ct.rotation_matrix(turn or [0.0, 0.0, 0.0])
        origin = _ct.placement([x, y, z], matrix, anchor, _MOCK_CENTER_MM)
        self._component_placements[name] = (matrix, origin)
        self._component_configs[name] = config
        self._component_paths[name] = file_path

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "component": name,
                "file_path": file_path,
                "configuration": config,
                "position": {"x": x, "y": y, "z": z},
                "anchor": anchor,
                "rotation": turn,
                "transform": {
                    "component": name,
                    **_ct.describe(matrix, origin, _MOCK_CENTER_MM),
                    "fixed": len(self._components) == 1,
                },
                "components_before": len(self._components) - 1,
                "components_after": len(self._components),
            },
            execution_time=self._delays["model_operation"],
        )

    def _mock_component(self, component: str) -> tuple[str, Any]:
        """The mock component called ``component`` and its placement.

        Raises:
            LookupError: Naming the assembly's components.
        """
        from .solidworks import component_mass as _cm
        from .solidworks import component_transform as _ct

        name = _cm.pick(list(self._components), [str(component).strip()])[0]
        placed = self._component_placements.get(name)
        if placed is None:
            placed = (_ct.rotation_matrix([0.0, 0.0, 0.0]), [-20.0, -15.0, -10.0])
        return name, placed

    async def verify_configuration_poses(
        self, tolerance_mm: float | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a saved assembly reopens with every pose as it was."""
        from .solidworks import component_transform as _ct
        from .solidworks import poses as _ps

        try:
            tolerance = _ps.tolerance_request(tolerance_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Assembly"}, "verify_configuration_poses")
        if guard is not None:
            return guard
        path = getattr(self._current_model, "path", None)
        if not path:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="The assembly has never been saved: save it first "
                "(save_file); its poses are checked by reopening the file.",
            )
        configs = self._mock_configs()
        shown = {}
        for name in self._components:
            _, (matrix, origin) = self._mock_component(name)
            placed = _ct.describe(matrix, origin, None)
            shown[name] = {
                "origin_mm": placed["origin_mm"],
                "rotation_deg": placed["rotation_deg"],
            }
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "file": path,
                "configurations": list(configs["names"]),
                "reopened_in": configs["active"],
                "active": configs["active"],
                "tolerance_mm": tolerance,
                "poses": {c: dict(shown) for c in configs["names"]},
                "changed": {},
                "all_match": True,
            },
        )

    async def set_component_configuration(
        self, component: str, configuration: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: every component file has ``_MOCK_COMPONENT_CONFIGS``."""
        from .solidworks import component_configuration as _cc

        if not str(component or "").strip():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="component is required."
            )
        try:
            wanted = _cc.configuration_request(configuration)
            if wanted is None:
                raise ValueError("configuration is required.")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Assembly"}, "set_component_configuration")
        if guard is not None:
            return guard
        try:
            name, _ = self._mock_component(component)
            real = _cc.pick_configuration(_MOCK_COMPONENT_CONFIGS, wanted, name)
        except (LookupError, ValueError) as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        previous = self._component_configs.get(name, "Default")
        self._component_configs[name] = real
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "component": name,
                "configuration": real,
                "previous": previous,
                "configurations": list(_MOCK_COMPONENT_CONFIGS),
            },
        )

    async def get_component_transform(
        self, component: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: every component is the canned 40 x 30 x 20 mm block."""
        from .solidworks import component_transform as _ct

        if not str(component or "").strip():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="component is required."
            )
        guard = self._mock_doc_error({"Assembly"}, "get_component_transform")
        if guard is not None:
            return guard
        try:
            name, (matrix, origin) = self._mock_component(component)
        except LookupError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "component": name,
                **_ct.describe(matrix, origin, _MOCK_CENTER_MM),
                "fixed": self._component_states.get(name, {}).get(
                    "fixed", name == self._components[0]
                ),
            },
        )

    async def set_component_transform(
        self,
        component: str,
        position_mm: list[float] | None = None,
        rotation_deg: list[float] | None = None,
        anchor: str = "center",
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: moves the canned block exactly as asked (no mates hold it)."""
        from .solidworks import component_transform as _ct

        try:
            position = _ct.position_request(position_mm)
            rotation = _ct.rotation_request(rotation_deg)
            anchor = _ct.anchor_request(anchor)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if not str(component or "").strip():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="component is required."
            )
        if position is None and rotation is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="Give position_mm, rotation_deg or both.",
            )
        guard = self._mock_doc_error({"Assembly"}, "set_component_transform")
        if guard is not None:
            return guard
        try:
            name, (old_matrix, old_origin) = self._mock_component(component)
        except LookupError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        before = _ct.describe(old_matrix, old_origin, _MOCK_CENTER_MM)
        matrix = old_matrix if rotation is None else _ct.rotation_matrix(rotation)
        if position is None:
            position = before["center_mm" if anchor == "center" else "origin_mm"]
        origin = _ct.placement(position, matrix, anchor, _MOCK_CENTER_MM)
        self._component_placements[name] = (matrix, origin)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "component": name,
                **_ct.describe(matrix, origin, _MOCK_CENTER_MM),
                "fixed": name == self._components[0],
                "anchor": anchor,
                "asked": {"position_mm": position, "rotation_deg": rotation},
                "before": before,
                "moved_as_asked": True,
            },
        )

    async def get_component_mass_properties(
        self, components: list[str] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: every component is the canned 24 000 mm3 block at 1 000 kg/m3."""
        from .solidworks import component_mass as _cm

        try:
            wanted = _cm.names_request(components)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Assembly"}, "get_component_mass_properties")
        if guard is not None:
            return guard
        try:
            chosen = _cm.pick(list(self._components), wanted)
        except LookupError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        rows = [
            _cm.row(name, None, None, 0.024, 2.4e-5, 1000.0, [0.0, 0.0, 0.0])
            for name in chosen
        ]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=_cm.summarise(rows, 0.024 * len(self._components)),
        )

    async def override_mass_properties(
        self,
        mass_kg: float | None = None,
        center_of_mass_mm: list[float] | None = None,
        clear: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: the canned 24 000 mm3 block, 24 g at (20, 15, 10) mm."""
        from .solidworks import mass_override as _mo

        try:
            request = _mo.override_request(mass_kg, center_of_mass_mm, clear)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Part", "Assembly"}, "override_mass_properties")
        if guard is not None:
            return guard
        held: dict[str, Any] = self.__dict__.setdefault(
            "_mock_mass_override", {}
        ).setdefault(self._mock_doc_key(), {})

        def reading() -> dict[str, Any]:
            return _mo.state(
                held.get("mass", 0.024),
                [c / 1000.0 for c in held.get("centre", [20.0, 15.0, 10.0])],
                2.4e-5,
                "mass" in held,
                "centre" in held,
            )

        before = reading()
        if request["clear"]:
            held.clear()
        if request["mass_kg"] is not None:
            held["mass"] = request["mass_kg"]
        if request["center_of_mass_mm"] is not None:
            held["centre"] = list(request["center_of_mass_mm"])
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "cleared": request["clear"],
                "configuration": "active",
                "before": before,
                "after": reading(),
            },
        )

    async def list_components(self) -> AdapterResult[list[str]]:
        """Mock listing the top-level components of the active assembly.

        Returns:
            AdapterResult[list[str]]: The result produced by the operation.
        """
        await asyncio.sleep(self._delays["model_operation"] / 2)
        self._operation_count += 1

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=list(self._components),
            execution_time=self._delays["model_operation"] / 2,
        )

    # ---- part features (add-part-features) -------------------------------

    def _mock_part_feature(
        self, kind: str, parameters: dict[str, Any], delta: float
    ) -> dict[str, Any]:
        """Record a part feature on the canned 10 mm block; its name and change.

        Not engineering: the volumes are the canned block's, so tests can
        check shapes and signs without SOLIDWORKS.
        """
        count = sum(1 for f in self._features.values() if f.type == kind) + 1
        feature = SolidWorksFeature(
            name=f"{kind}{count}",
            type=kind,
            id=f"{kind.lower()}_{uuid.uuid4().hex[:8]}",
            parameters=parameters,
            properties={"created": datetime.now().isoformat(), "mock": True},
        )
        self._features[feature.id or feature.name] = feature
        self._mark_modified()
        before = 1000.0
        return {
            "name": feature.name,
            "change": {
                "volume_before_mm3": before,
                "volume_after_mm3": round(before + delta, 4),
                "volume_delta_mm3": round(delta, 4),
                "body_count_before": 1,
                "body_count_after": 1,
            },
        }

    async def add_bounding_box(
        self,
        plane: str | None = None,
        include_hidden_bodies: bool = False,
        include_surfaces: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a bounding box around the canned 10 mm block."""
        from .solidworks import bounding_box as _bb

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            fit_plane = _bb.plane_request(plane)
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_doc_error({"Part"}, "add_bounding_box")
        if guard is not None:
            return guard
        if any(f.type == "BoundingBox" for f in self._features.values()):
            return _error(
                "The part already has a bounding box (Bounding Box); delete it "
                "with delete_feature to fit a new one."
            )
        planes = {"Top Plane", "Front Plane", "Right Plane"} | {
            f.name for f in self._features.values()
        }
        if fit_plane and fit_plane not in planes:
            return _error(f"No reference plane named {fit_plane!r}.")
        feature = SolidWorksFeature(
            name="Bounding Box",
            type="BoundingBox",
            id=f"boundingbox_{uuid.uuid4().hex[:8]}",
            parameters={"plane": fit_plane},
            properties={"created": datetime.now().isoformat(), "mock": True},
        )
        self._features[feature.id or feature.name] = feature
        self._mark_modified()
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": feature.name,
                "fit": fit_plane or "best_fit",
                "include_hidden_bodies": bool(include_hidden_bodies),
                "include_surfaces": bool(include_surfaces),
                "length_mm": 10.0,
                "width_mm": 10.0,
                "thickness_mm": 10.0,
                "volume_mm3": 1000.0,
            },
        )

    async def set_model_section(
        self, plane: str, offset_mm: float = 0.0, reverse: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Mock an on-screen section cut, kept per document."""
        from .solidworks import model_section as _ms

        try:
            request = _ms.section_request(plane, offset_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Part", "Assembly"}, "set_model_section")
        if guard is not None:
            return guard
        planes = {"Top Plane", "Front Plane", "Right Plane"} | {
            f.name for f in self._features.values()
        }
        if request["plane"] not in planes:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"No reference plane named {request['plane']!r}.",
            )
        sections: dict[str, Any] = self.__dict__.setdefault("_mock_sections", {})
        replaced = sections.get(self._mock_doc_key())
        shown = {**request, "reverse": bool(reverse)}
        sections[self._mock_doc_key()] = shown
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"section": shown, "replaced": replaced},
        )

    async def clear_model_section(self) -> AdapterResult[dict[str, Any]]:
        """Mock taking the section cut off."""
        guard = self._mock_doc_error({"Part", "Assembly"}, "clear_model_section")
        if guard is not None:
            return guard
        sections: dict[str, Any] = self.__dict__.setdefault("_mock_sections", {})
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"removed": sections.pop(self._mock_doc_key(), None)},
        )

    def _mock_screen(self) -> dict[str, Any]:
        views: dict[str, Any] = self.__dict__.setdefault("_mock_views", {})
        return views.setdefault(
            self._mock_doc_key(),
            {"orientation": "isometric", "display_mode": "shaded_with_edges"},
        )

    def _mock_screen_reply(self, view: dict[str, Any]) -> dict[str, Any]:
        from .solidworks import model_view as _mv

        rotation = _mv.ROTATIONS[view["orientation"]]
        return {
            "orientation": view["orientation"],
            "toward_viewer": _mv.toward_viewer(rotation),
            "scale": 4.5 if view.get("fitted") else 1.0,
            "display_mode": view["display_mode"],
        }

    async def get_view(self) -> AdapterResult[dict[str, Any]]:
        """Mock reading the on-screen view."""
        guard = self._mock_doc_error({"Part", "Assembly"}, "get_view")
        if guard is not None:
            return guard
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=self._mock_screen_reply(self._mock_screen()),
        )

    async def set_view(
        self,
        orientation: str | None = None,
        zoom_to_fit: bool = True,
        display_mode: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock turning, zooming and drawing the view, kept per document."""
        from .solidworks import model_view as _mv

        try:
            request = _mv.view_request(orientation, display_mode)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Part", "Assembly"}, "set_view")
        if guard is not None:
            return guard
        view = self._mock_screen()
        before = self._mock_screen_reply(view)
        if request["orientation"] is not None:
            view["orientation"], view["fitted"] = request["orientation"], False
        if request["display_mode"] is not None:
            view["display_mode"] = request["display_mode"]
        if zoom_to_fit:
            view["fitted"] = True
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                **self._mock_screen_reply(view),
                "before": before,
                "zoomed_to_fit": bool(zoom_to_fit),
            },
        )

    def _mock_face_normals(self, items: list[Any]) -> tuple[list[Any], str | None]:
        """The canned faces' normals for validated face items (or an error)."""
        resolved, error = self._mock_resolve_part_items(items)
        if error:
            return [], error
        block = {f"mock:{f['id']}": f for f in self._mock_block_faces()}
        return [block[f["face_id"]].get("normal") for f in resolved], None

    async def add_shell(
        self,
        faces_to_remove: list[Any] | None,
        thickness_mm: float,
        outward: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a shell of the canned 10 mm block."""
        from .solidworks.part_features import (
            check_shell_thickness,
            face_items,
            positive,
        )

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            items = face_items(faces_to_remove, "faces_to_remove", allow_empty=True)
            t = positive(thickness_mm, "thickness_mm")
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_doc_error({"Part"}, "add_shell")
        if guard is not None:
            return guard
        normals, error = self._mock_face_normals(items)
        if error:
            return _error(error)
        try:
            check_shell_thickness(t, [10.0, 10.0, 10.0])
        except ValueError as exc:
            return _error(str(exc))
        open_per_axis = [
            sum(1 for n in normals if n and abs(n[k]) == 1.0) for k in range(3)
        ]
        if outward:
            outer = math.prod(10.0 + 2 * t - t * o for o in open_per_axis)
            delta = outer - 2000.0  # the walls outside, less the open hollow
        else:
            inner = math.prod(10.0 - 2 * t + t * o for o in open_per_axis)
            delta = -inner
        built = self._mock_part_feature(
            "Shell", {"thickness_mm": t, "outward": bool(outward)}, delta
        )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": built["name"],
                "thickness_mm": t,
                "outward": bool(outward),
                "faces_removed": len(normals),
                "change": built["change"],
            },
        )

    async def add_draft(
        self,
        faces: list[Any],
        neutral: Any,
        angle_deg: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a draft of the canned block's faces: each adds or removes a wedge."""
        from .solidworks.part_features import (
            face_items,
            neutral_reference,
            normalize_draft_angle,
        )

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            items = face_items(faces, "faces")
            kind, reference = neutral_reference(neutral)
            angle = normalize_draft_angle(angle_deg)
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_doc_error({"Part"}, "add_draft")
        if guard is not None:
            return guard
        normals, error = self._mock_face_normals(items)
        if error:
            return _error(error)
        if kind == "face":
            neutral_normals, error = self._mock_face_normals([reference])
            if error:
                return _error(error)
            if neutral_normals[0] in normals:
                return _error("The neutral face cannot also be a face to draft.")
        elif reference not in ("Front Plane", "Top Plane", "Right Plane"):
            return _error(f"No reference plane named {reference!r}.")
        wedge = 500.0 * math.tan(math.radians(angle))  # 10 x 10 x 10 tan / 2
        delta = (-1 if reverse else 1) * wedge * len(normals)
        built = self._mock_part_feature(
            "Draft", {"angle_deg": angle, "reverse": bool(reverse)}, delta
        )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": built["name"],
                "angle_deg": angle,
                "neutral": reference,
                "reverse": bool(reverse),
                "faces_drafted": len(normals),
                "material": "added" if delta > 0 else "removed",
                "change": built["change"],
            },
        )

    async def add_rib(
        self,
        thickness_mm: float,
        both_sides: bool = True,
        direction: str = "parallel",
        reverse_material: bool = False,
        sketch: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a rib from the last sketch: a 10 x 10 / 2 triangle web."""
        from .solidworks.part_features import normalize_rib_direction, positive

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            t = positive(thickness_mm, "thickness_mm")
            how = normalize_rib_direction(direction)
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_doc_error({"Part"}, "add_rib")
        if guard is not None:
            return guard
        names = list(self._sketches)
        wanted = sketch if sketch is not None else (names[-1] if names else None)
        if wanted is None or wanted not in names:
            return _error(
                "There is no sketch for the rib: draw its open contour (a line "
                "across the walls), close the sketch, then call add_rib."
                if sketch is None
                else f"No sketch {sketch!r} for the rib (sketches: "
                f"{', '.join(names) or 'none'})."
            )
        built = self._mock_part_feature(
            "Rib", {"thickness_mm": t, "sketch": wanted}, 50.0 * t
        )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": built["name"],
                "sketch": wanted,
                "thickness_mm": t,
                "both_sides": bool(both_sides),
                "direction": how,
                "reverse_material": bool(reverse_material),
                "change": built["change"],
            },
        )

    def _mock_cut(
        self, operation: str, kind: str, parameters: dict[str, Any], wanted: list[str]
    ) -> dict[str, Any] | AdapterResult[dict[str, Any]]:
        """A canned cut of 100 mm3 from the mock part, or the error."""
        from .solidworks.cut_features import missing

        guard = self._mock_doc_error({"Part"}, operation)
        if guard is not None:
            return guard
        what = {"Cut-Revolve": "revolved cut", "Cut-Sweep": "swept cut"}.get(
            kind, "lofted cut"
        )
        absent = missing(wanted, list(self._sketches), what)
        if absent:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=absent)
        return self._mock_part_feature(kind, parameters, -100.0)

    async def add_wrap(
        self,
        face: Any,
        kind: str = "emboss",
        thickness_mm: float = 1.0,
        reverse: bool = False,
        sketch: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a wrap from the last sketch: +-20 mm^3 per mm, or 1 face more."""
        from .solidworks import wrap_feature as _wf

        try:
            request = _wf.wrap_request(face, kind, thickness_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Part"}, "add_wrap")
        if guard is not None:
            return guard
        names = list(self._sketches)
        wanted = sketch if sketch is not None else (names[-1] if names else None)
        if wanted is None or wanted not in names:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="There is no sketch to wrap: draw closed contours on a plane "
                "facing the face, close the sketch, then call add_wrap."
                if sketch is None
                else f"No sketch {sketch!r} to wrap (sketches: "
                f"{', '.join(names) or 'none'}).",
            )
        sign = {"emboss": 1.0, "deboss": -1.0, "scribe": 0.0}[request["kind"]]
        built = self._mock_part_feature(
            "Wrap",
            {"sketch": wanted, "kind": request["kind"]},
            sign * 20.0 * request["thickness_mm"],
        )
        out = {
            "name": built["name"],
            "sketch": wanted,
            "kind": request["kind"],
            "thickness_mm": request["thickness_mm"],
            "reverse": bool(reverse),
        }
        if request["kind"] == "scribe":
            out.update(faces_before=6, faces_after=7)
        else:
            out["change"] = built["change"]
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=out)

    async def create_cut_revolve(
        self,
        angle_deg: float = 360.0,
        sketch: str | None = None,
        both_directions: bool = False,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a revolved cut from the last sketch (or ``sketch``)."""
        from .solidworks import cut_features as _cf

        try:
            angle = _cf.cut_angle(angle_deg)
            named = None if sketch is None else _cf.sketch_name(sketch, "sketch")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        names = list(self._sketches)
        if named is None and not names:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=_cf.NO_REVOLVE_SKETCH
            )
        wanted = named or names[-1]
        built = self._mock_cut(
            "create_cut_revolve", "Cut-Revolve", {"angle_deg": angle}, [wanted]
        )
        if isinstance(built, AdapterResult):
            return built
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": built["name"],
                "sketch": wanted,
                "angle_deg": angle,
                "both_directions": bool(both_directions),
                "reverse": bool(reverse),
                "change": built["change"],
            },
        )

    async def create_cut_sweep(
        self,
        path: str,
        profile: str | None = None,
        circular_diameter_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a swept cut along ``path``."""
        from .solidworks import cut_features as _cf

        try:
            path_name, shape, size = _cf.sweep_inputs(
                path, profile, circular_diameter_mm
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        others = [n for n in self._sketches if n != path_name]
        chosen = shape
        if chosen is None and size is None:
            if not others:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR, error=_cf.NO_SWEEP_PROFILE
                )
            chosen = others[-1]
        sketches = list(self._sketches)
        if path_name not in sketches:
            curves = [
                f.name
                for f in self._features.values()
                if f.type in _cf.PATH_CURVE_TYPES
            ]
            if path_name not in curves:
                guard = self._mock_doc_error({"Part"}, "create_cut_sweep")
                if guard is not None:
                    return guard
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=_cf.no_path(path_name, sketches, curves),
                )
        built = self._mock_cut(
            "create_cut_sweep",
            "Cut-Sweep",
            {"path": path_name},
            [chosen] if chosen else [],
        )
        if isinstance(built, AdapterResult):
            return built
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": built["name"],
                "path": path_name,
                "profile": chosen,
                "circular_diameter_mm": size,
                "change": built["change"],
            },
        )

    async def create_cut_loft(
        self, profiles: list[str]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a lofted cut through ``profiles``."""
        from .solidworks import cut_features as _cf

        try:
            wanted = _cf.loft_profiles(profiles)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        built = self._mock_cut(
            "create_cut_loft", "Cut-Loft", {"profiles": wanted}, wanted
        )
        if isinstance(built, AdapterResult):
            return built
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"name": built["name"], "profiles": wanted, "change": built["change"]},
        )

    def _mock_body_count(self) -> int:
        """Solid bodies of the mock part: one, plus each unmerged extrusion,
        plus what combines and splits changed."""
        extrusions = [f for f in self._features.values() if f.type == "Extrusion"]
        count = (1 if extrusions else 0) + sum(
            1
            for f in extrusions[1:]
            if (f.parameters or {}).get("merge_result") is False
        )
        return count + sum(
            int((f.parameters or {}).get("body_delta", 0))
            for f in self._features.values()
        )

    async def scale_body(
        self, factor: Any, about: str = "origin"
    ) -> AdapterResult[dict[str, Any]]:
        """Mock scaling the canned 60 x 40 x 10 mm block."""
        from .solidworks import body_scale as _bs

        try:
            request = _bs.scale_request(factor, about)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if getattr(self._current_model, "type", "Part") != "Part":
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="scale_body works on a part."
            )
        ratio = math.prod(request["factors"])
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": "Scale1",
                "factors": request["factors"],
                "about": request["about"],
                "volume_before_mm3": 24000.0,
                "volume_after_mm3": round(24000.0 * ratio, 3),
                "volume_ratio": round(ratio, 6),
            },
        )

    async def combine_bodies(
        self,
        operation: str,
        bodies: list[Any],
        main_body: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock combining bodies: the body count falls, the volume is canned."""
        from .solidworks.part_features import normalize_combine

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            req = normalize_combine(operation, bodies, main_body)
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_doc_error({"Part"}, "combine_bodies")
        if guard is not None:
            return guard
        points = req["bodies"] + ([req["main_body"]] if req["main_body"] else [])
        _faces, error = self._mock_resolve_part_items(points)
        if error:
            return _error(error.replace("Face", "Body point"))
        have = self._mock_body_count()
        if have < len(points):
            return _error(
                f"The part has {have} solid body(ies); {req['operation']} needs "
                f"{len(points)}. Extrude with merge_result false to keep bodies apart."
            )
        merged = len(req["bodies"]) - (1 if req["main_body"] is None else 0)
        built = self._mock_part_feature(
            "Combine", {"operation": req["operation"], "body_delta": -merged}, -100.0
        )
        built["change"].update(body_count_before=have, body_count_after=have - merged)
        names = [f"Body{i + 1}" for i in range(len(req["bodies"]))]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": built["name"],
                "operation": req["operation"],
                "main_body": "Body0" if req["main_body"] else None,
                "bodies": names,
                "bodies_after": [
                    {"name": f"Body{i + 1}", "volume_mm3": None}
                    for i in range(have - merged)
                ],
                "change": built["change"],
            },
        )

    async def split_body(self, plane: str) -> AdapterResult[dict[str, Any]]:
        """Mock splitting the canned part with a standard plane: one more body."""
        from .solidworks.part_features import plane_name

        try:
            name = plane_name(plane)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Part"}, "split_body")
        if guard is not None:
            return guard
        if name not in ("Front Plane", "Top Plane", "Right Plane"):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"No reference plane named {name!r}.",
            )
        have = self._mock_body_count()
        if have == 0:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{name!r} does not cut any solid body of the part.",
            )
        built = self._mock_part_feature("Split", {"plane": name, "body_delta": 1}, 0.0)
        built["change"].update(body_count_before=have, body_count_after=have + 1)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": built["name"],
                "plane": name,
                "bodies_after": [
                    {"name": f"Body{i + 1}", "volume_mm3": None}
                    for i in range(have + 1)
                ],
                "change": built["change"],
            },
        )

    # ---- configurations (add-configurations-equations) -----------------------------

    def _mock_configs(self) -> dict[str, Any]:
        """The active part's configurations: ``names``, ``active`` and ``values``.

        ``values[config]`` holds the dimensions that differ from the shared
        ``_dimensions`` table; a new configuration copies its source's values.
        """
        model = self._current_model
        first = getattr(model, "configuration", None) or "Default"
        return self._configs_by_doc.setdefault(
            self._mock_doc_key(),
            {"names": [first], "active": first, "values": {first: {}}},
        )

    def _mock_tracked_configs(self) -> dict[str, Any] | None:
        """The active document's configurations, once one was added."""
        if self._current_model is None:
            return None
        return self._configs_by_doc.get(self._mock_doc_key())

    def _mock_active_values(self) -> dict[str, float]:
        """Every dimension's value in the active configuration."""
        tracked = self._mock_tracked_configs()
        if tracked is None:
            return self._dimensions
        return self._mock_config_values(tracked, tracked["active"])

    def _mock_config_values(
        self, configs: dict[str, Any], config: str
    ) -> dict[str, float]:
        """Every dimension's value in ``config``."""
        return {**self._dimensions, **configs["values"][config]}

    def _mock_config_reply(
        self, configs: dict[str, Any], **data: Any
    ) -> AdapterResult[dict[str, Any]]:
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                **data,
                "configurations": list(configs["names"]),
                "active": configs["active"],
            },
        )

    def _mock_config_guard(
        self, operation: str, kinds: frozenset[str] = frozenset({"Part"})
    ) -> AdapterResult[Any] | None:
        return self._mock_doc_error(set(kinds), operation)

    def _mock_set_active(self, configs: dict[str, Any], name: str) -> None:
        configs["active"] = name
        self._current_model.configuration = name

    def _mock_table_reply(
        self, table: dict[str, Any], wanted: dict[str, dict[str, float]]
    ) -> AdapterResult[dict[str, Any]]:
        configs = self._mock_configs()
        for config, row in wanted.items():
            if config not in configs["names"]:
                configs["names"].append(config)
                configs["values"][config] = {}
            configs["values"][config].update(row)
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "table": {
                    "parameters": list(table["parameters"]),
                    "rows": [
                        {
                            "configuration": r["configuration"],
                            "values": {p: f"{v:g}" for p, v in r["values"].items()},
                        }
                        for r in table["rows"]
                    ],
                },
                "values": {c: dict(v) for c, v in wanted.items()},
                "configurations": list(configs["names"]),
            },
        )

    async def create_design_table(
        self, parameters: list[str], rows: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a design table: a configuration per row on the mock's dimensions."""
        from .solidworks import design_tables as _dt

        try:
            params = _dt.parameter_names(parameters)
            checked = _dt.design_rows(rows, len(params))
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_config_guard("create_design_table")
        if guard is not None:
            return guard
        key = self._mock_doc_key()
        if key in self._mock_design_tables:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=_dt.HAS_TABLE)
        for param in params:
            if param not in self._dimensions:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=f"Dimension {param!r} not found; use list_model_dimensions "
                    "for full names such as 'D1@Boss-Extrude1'.",
                )
        table = {
            "parameters": params,
            "rows": [
                {
                    "configuration": r["configuration"],
                    "values": dict(zip(params, r["values"], strict=True)),
                }
                for r in checked
            ],
        }
        self._mock_design_tables[key] = table
        return self._mock_table_reply(
            table, {r["configuration"]: dict(r["values"]) for r in table["rows"]}
        )

    async def read_design_table(self) -> AdapterResult[dict[str, Any]]:
        """Mock reading the design table."""
        guard = self._mock_config_guard("read_design_table")
        if guard is not None:
            return guard
        table = self._mock_design_tables.get(self._mock_doc_key())
        if table is None:
            data: dict[str, Any] = {"exists": False, "parameters": [], "rows": []}
        else:
            data = {
                "exists": True,
                "parameters": list(table["parameters"]),
                "rows": [
                    {
                        "configuration": r["configuration"],
                        "values": {p: f"{v:g}" for p, v in r["values"].items()},
                    }
                    for r in table["rows"]
                ],
            }
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    async def edit_design_table(
        self,
        cells: dict[str, dict[str, float]] | None = None,
        add_rows: list[dict[str, Any]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock changing cells and adding rows."""
        from .solidworks import design_tables as _dt

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            edits = _dt.cell_edits(cells)
            if not edits and not add_rows:
                raise ValueError("Give cells to change or add_rows: nothing to edit.")
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_config_guard("edit_design_table")
        if guard is not None:
            return guard
        table = self._mock_design_tables.get(self._mock_doc_key())
        if table is None:
            return _error(_dt.NO_TABLE)
        params = table["parameters"]
        rows = {r["configuration"]: r for r in table["rows"]}
        try:
            new = _dt.design_rows(add_rows, len(params), "add_rows") if add_rows else []
        except ValueError as exc:
            return _error(str(exc))
        wanted: dict[str, dict[str, float]] = {}
        for config, row in edits.items():
            found = _dt.match_name(config, list(rows))
            if found is None:
                return _error(
                    f"No row {config!r} in the design table; it has: {', '.join(rows)}."
                )
            for param, value in row.items():
                column = _dt.match_name(param, params)
                if column is None:
                    return _error(
                        f"No parameter {param!r} in the design table; it has: "
                        f"{', '.join(params)}."
                    )
                wanted.setdefault(found, {})[column] = value
        for row in new:
            if _dt.match_name(row["configuration"], list(rows)) is not None:
                return _error(
                    f"The design table already has a row {row['configuration']!r}: "
                    "change it with cells."
                )
            wanted[row["configuration"]] = dict(zip(params, row["values"], strict=True))
        for config, values in wanted.items():
            if config in rows:
                rows[config]["values"].update(values)
            else:
                table["rows"].append({"configuration": config, "values": dict(values)})
        return self._mock_table_reply(table, wanted)

    async def delete_design_table(self) -> AdapterResult[dict[str, Any]]:
        """Mock deleting the design table; the configurations stay."""
        from .solidworks import design_tables as _dt

        guard = self._mock_config_guard("delete_design_table")
        if guard is not None:
            return guard
        if self._mock_design_tables.pop(self._mock_doc_key(), None) is None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=_dt.NO_TABLE)
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "deleted": True,
                "configurations": list(self._mock_configs()["names"]),
            },
        )

    async def add_configuration(
        self,
        name: str,
        copy_from: str | None = None,
        description: str | None = None,
        activate: bool = True,
        derived: bool = False,
        comment: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock adding a configuration, a copy of the active one or ``copy_from``."""
        from .solidworks import configurations as _cf

        try:
            new = _cf.config_name(name)
            source = (
                None if copy_from is None else _cf.config_name(copy_from, "copy_from")
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_config_guard("add_configuration", _PART_OR_ASSEMBLY)
        if guard is not None:
            return guard
        configs = self._mock_configs()
        names = configs["names"]
        if _cf.match_config(new, names) is not None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Configuration {new!r} already exists; the model has: "
                f"{', '.join(names)}.",
            )
        copied = configs["active"]
        if source is not None:
            copied = _cf.match_config(source, names)
            if copied is None:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=_cf.unknown_config(source, names),
                )
        names.append(new)
        configs["values"][new] = dict(configs["values"][copied])
        if activate:
            self._mock_set_active(configs, new)
        return self._mock_config_reply(
            configs,
            name=new,
            copied_from=copied,
            description=description or "",
            parent=copied if derived else None,
            comment=comment or "",
        )

    async def activate_configuration(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Mock activating a configuration by name."""
        from .solidworks import configurations as _cf

        try:
            wanted = _cf.config_name(name)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_config_guard("activate_configuration", _PART_OR_ASSEMBLY)
        if guard is not None:
            return guard
        configs = self._mock_configs()
        target = _cf.match_config(wanted, configs["names"])
        if target is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=_cf.unknown_config(wanted, configs["names"]),
            )
        previous = configs["active"]
        self._mock_set_active(configs, target)
        return self._mock_config_reply(configs, name=target, previous=previous)

    async def delete_configuration(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Mock deleting a configuration that is not active and not the last."""
        from .solidworks import configurations as _cf

        try:
            wanted = _cf.config_name(name)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_config_guard("delete_configuration", _PART_OR_ASSEMBLY)
        if guard is not None:
            return guard
        configs = self._mock_configs()
        names = configs["names"]
        target = _cf.match_config(wanted, names)
        error = None
        if target is None:
            error = _cf.unknown_config(wanted, names)
        elif len(names) == 1:
            error = (
                f"Configuration {target!r} is the model's only configuration "
                "and cannot be deleted."
            )
        elif target == configs["active"]:
            error = (
                f"Configuration {target!r} is active and cannot be deleted; "
                "activate another first (activate_configuration)."
            )
        if error is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=error)
        names.remove(target)
        configs["values"].pop(target)
        return self._mock_config_reply(configs, name=target)

    async def get_dimension_in_configuration(
        self, name: str, configuration: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock reading a dimension in a configuration."""
        from .solidworks import configurations as _cf

        try:
            wanted = _cf.config_name(configuration, "configuration")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_config_guard("get_dimension_in_configuration")
        if guard is not None:
            return guard
        configs = self._mock_configs()
        target = _cf.match_config(wanted, configs["names"])
        if target is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=_cf.unknown_config(wanted, configs["names"]),
            )
        values = self._mock_config_values(configs, target)
        if name not in values:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Dimension {name!r} not found"
            )
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": name,
                "configuration": target,
                "value": values[name],
                "units": "mm",
                "active": configs["active"],
            },
        )

    async def set_dimension_in_configurations(
        self, name: str, value: float, configurations: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock setting a dimension in this, all or the named configurations."""
        from .solidworks import configurations as _cf

        try:
            scope, wanted = _cf.normalize_scope(configurations)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_config_guard("set_dimension_in_configurations")
        if guard is not None:
            return guard
        configs = self._mock_configs()
        try:
            targets = {
                "this": [configs["active"]],
                "all": list(configs["names"]),
                "named": [],
            }[scope] or _cf.resolve_names(wanted, configs["names"])
        except LookupError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if name not in self._mock_config_values(configs, configs["active"]):
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Dimension {name!r} not found"
            )
        old = self._mock_config_values(configs, configs["active"])[name]
        for config in targets:
            configs["values"][config][name] = float(value)
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": name,
                "value": float(value),
                "units": "mm",
                "scope": scope,
                "old_value": old,
                "values": {
                    c: self._mock_config_values(configs, c)[name] for c in targets
                },
                "active": configs["active"],
            },
        )

    # ---- equations (add-configurations-equations, phase B) -------------------------

    def _mock_equations(self) -> list[str]:
        """The active part's equation texts, in order."""
        return self._equations_by_doc.setdefault(self._mock_doc_key(), [])

    def _mock_solve(
        self, texts: list[str]
    ) -> tuple[list[dict[str, Any]], dict[str, float]]:
        """Rows and driven dimension values for ``texts`` (raises ValueError)."""
        from .solidworks import equations as _eq

        return _eq.evaluate_all(texts, dict(self._mock_active_values()))

    def _mock_apply(self, driven: dict[str, float]) -> None:
        """Set the driven dimensions in every configuration."""
        tracked = self._mock_tracked_configs()
        for name, value in driven.items():
            self._dimensions[name] = value
            for values in (tracked or {"values": {}})["values"].values():
                values.pop(name, None)

    def _mock_equation_reply(self, **data: Any) -> AdapterResult[dict[str, Any]]:
        self._operation_count += 1
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    async def list_equations(self) -> AdapterResult[dict[str, Any]]:
        """Mock listing the part's global variables and equations."""
        guard = self._mock_config_guard("list_equations")
        if guard is not None:
            return guard
        rows, _ = self._mock_solve(self._mock_equations())
        return self._mock_equation_reply(
            equations=rows,
            count=len(rows),
            linked_file=self._linked_equation_files.get(self._mock_doc_key()),
        )

    async def link_equation_file(
        self, file_path: str | None = None, link: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Mock linking equations to a file: each line replaces or adds one."""
        from pathlib import Path

        from .solidworks import equations as _eq

        try:
            path = _eq.equation_file_request(file_path, link)
            names = [] if path is None else _eq.read_file_names(path)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_config_guard("link_equation_file")
        if guard is not None:
            return guard
        key = self._mock_doc_key()
        texts = self._mock_equations()
        if path is None:
            was = self._linked_equation_files.pop(key, None)
            rows, _ = self._mock_solve(texts)
            return self._mock_equation_reply(
                file=was, linked=False, equations=rows, count=len(rows)
            )
        for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
            name = _eq.lhs_name(line)
            if name is None:
                continue
            rows, _ = self._mock_solve(texts)
            found = _eq.find_by_name(name, rows)
            trial = list(texts)
            if found is None:
                trial.append(line.strip())
            else:
                trial[found["index"]] = line.strip()
            try:
                self._mock_solve(trial)
            except ValueError:
                continue
            texts[:] = trial
        self._linked_equation_files[key] = path
        rows, driven = self._mock_solve(texts)
        self._mock_apply(driven)
        self._mark_modified()
        return self._mock_equation_reply(
            file=path,
            linked=True,
            from_file=names,
            not_taken=[n for n in names if _eq.find_by_name(n, rows) is None],
            equations=rows,
            count=len(rows),
        )

    async def add_equation(self, equation: str) -> AdapterResult[dict[str, Any]]:
        """Mock adding an equation: refused (nothing added) unless it evaluates."""
        from .solidworks import equations as _eq

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            text = _eq.equation_text(equation)
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_config_guard("add_equation")
        if guard is not None:
            return guard
        texts = self._mock_equations()
        rows, _ = self._mock_solve(texts)
        try:
            _eq.duplicate(_eq.lhs_name(text), rows)
        except ValueError as exc:
            return _error(str(exc))
        try:
            after, driven = self._mock_solve([*texts, text])
        except ValueError as exc:
            return _error(_eq.refused_message(text, str(exc)))
        texts.append(text)
        self._mock_apply(driven)
        self._mark_modified()
        return self._mock_equation_reply(**after[-1], equations=after)

    async def edit_equation(
        self, equation: str, index: int | None = None, name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock replacing an equation's text: kept as it was unless it evaluates."""
        from .solidworks import equations as _eq

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            text = _eq.equation_text(equation)
            at, called = _eq.check_target(index, name)
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_config_guard("edit_equation")
        if guard is not None:
            return guard
        texts = self._mock_equations()
        rows, _ = self._mock_solve(texts)
        try:
            target = _eq.resolve(rows, at, called)
            _eq.duplicate(_eq.lhs_name(text), rows, skip=target["index"])
        except (LookupError, ValueError) as exc:
            return _error(str(exc))
        trial = list(texts)
        trial[target["index"]] = text
        try:
            after, driven = self._mock_solve(trial)
        except ValueError as exc:
            return _error(_eq.kept_message(target["equation"], text, str(exc)))
        texts[target["index"]] = text
        self._mock_apply(driven)
        self._mark_modified()
        return self._mock_equation_reply(
            **after[target["index"]], previous=target["equation"], equations=after
        )

    async def delete_equation(
        self, index: int | None = None, name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock deleting an equation; a variable others use is refused."""
        from .solidworks import equations as _eq

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            at, called = _eq.check_target(index, name)
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_config_guard("delete_equation")
        if guard is not None:
            return guard
        texts = self._mock_equations()
        rows, _ = self._mock_solve(texts)
        try:
            target = _eq.resolve(rows, at, called)
            _eq.users(target, rows)
        except (LookupError, ValueError) as exc:
            return _error(str(exc))
        del texts[target["index"]]
        after, _ = self._mock_solve(texts)
        return self._mock_equation_reply(**target, equations=after)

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
        """Mock Hole Wizard holes on one face of the canned 10 mm block.

        Not engineering: each hole removes a plain cylinder (through: 10 mm).
        """
        from .solidworks.part_features import normalize_hole

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            req = normalize_hole(
                points, hole_type, size, diameter_mm, end, depth_mm, thread_depth_mm
            )
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_doc_error({"Part"}, "add_hole")
        if guard is not None:
            return guard
        resolved, error = self._mock_resolve_part_items(req["points"])
        if error:
            return _error(error.replace("Face", "Hole centre"))
        if len({f["face_id"] for f in resolved}) > 1:
            return _error("The hole centres must all lie on one planar face.")
        length = req["depth_mm"] if req["end"] == "blind" else 10.0
        each = math.pi * (req["diameter_mm"] / 2) ** 2 * length
        built = self._mock_part_feature(
            "Hole", {"size": req["size"]}, -each * len(req["points"])
        )
        read_back = {"diameter_mm": req["diameter_mm"]}
        if req["hole_type"] == "tapped":
            read_back.update(
                tap_drill_depth_mm=req["depth_mm"],
                thread_depth_mm=req["thread_depth_mm"],
                cosmetic_thread=True,
            )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": built["name"],
                "hole_type": req["hole_type"],
                "size": req["size"],
                "end": req["end"],
                "count": len(req["points"]),
                "centres_mm": req["points"],
                "asked": {
                    "diameter_mm": req["diameter_mm"],
                    "depth_mm": req["depth_mm"],
                    "thread_depth_mm": req["thread_depth_mm"],
                },
                "read_back": read_back,
                "change": built["change"],
            },
        )

    async def add_cosmetic_thread(
        self, edge: list[float], size: str, length_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a cosmetic thread on the canned block's 2 mm hole rim."""
        from .solidworks.part_features import (
            is_point,
            iso_size,
            positive,
            thread_minor_mm,
        )

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            if not is_point(edge):
                raise ValueError(
                    "edge must be an [x, y, z] point (mm) on a circular edge: a "
                    f"shaft's end or a hole's rim (got {edge!r})."
                )
            label = iso_size(size)
            length = positive(length_mm, "length_mm")
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_doc_error({"Part"}, "add_cosmetic_thread")
        if guard is not None:
            return guard
        x, y, z = (float(c) for c in edge)
        has_hole = any(e.startswith("Circle") for e in self._sketch_entity_ids)
        on_rim = abs(math.hypot(x - 5.0, y - 5.0) - 2.0) < 1e-6 and z in (0.0, 10.0)
        if not (has_hole and on_rim):
            return _error(
                f"The edge at {[x, y, z]} mm is not circular; a cosmetic thread "
                "goes on a circular edge (a shaft's end or a hole's rim)."
            )
        built = self._mock_part_feature("Cosmetic Thread", {"size": label}, 0.0)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": built["name"],
                "size": label,
                "callout": label,
                "length_mm": length,
                "minor_diameter_mm": thread_minor_mm(label),
                "edge_radius_mm": 2.0,
                "change": built["change"],
            },
        )

    #: The canned volume change of one pattern instance, mm3 (a small cut).
    _MOCK_SEED_DELTA_MM3 = -10.0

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
        """Mock a linear pattern: each extra instance repeats a canned seed change."""
        from .solidworks.part_features import normalize_pattern

        def _error(message: str) -> AdapterResult[dict[str, Any]]:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=message)

        try:
            req = normalize_pattern(
                features, direction, count, spacing_mm, direction2, count2, spacing2_mm
            )
        except ValueError as exc:
            return _error(str(exc))
        guard = self._mock_doc_error({"Part"}, "pattern_linear")
        if guard is not None:
            return guard
        known = {f.name for f in self._features.values()} | set(self._sketches)
        for name in req["features"]:
            if name not in known:
                return _error(f"No feature named {name!r} to pattern.")
        planes = {"Front Plane", "Top Plane", "Right Plane", *self._axes}
        for kind, value in filter(None, (req["direction"], req["direction2"])):
            if kind == "name" and value not in planes:
                return _error(
                    f"No reference axis or plane named {value!r} to pattern along."
                )
        instances = req["count"] * req["count2"]
        built = self._mock_part_feature(
            "LPattern",
            {"features": req["features"], "instances": instances},
            self._MOCK_SEED_DELTA_MM3 * (instances - 1),
        )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": built["name"],
                "features": req["features"],
                "instances": instances,
                "count": req["count"],
                "spacing_mm": req["spacing_mm"],
                "reverse": bool(reverse),
                "count2": req["count2"] if req["direction2"] else None,
                "spacing2_mm": req["spacing2_mm"],
                "reverse2": bool(reverse2) if req["direction2"] else None,
                "change": built["change"],
            },
        )

    async def get_model_geometry_summary(self) -> AdapterResult[dict[str, Any]]:
        """Mock summary of the active part or assembly.

        The mock has no geometry, so volume, bounding box and body count are
        ``None`` ("not determinable") rather than invented numbers a caller
        could mistake for a measurement. Component and mate counts are real:
        they come from ``insert_component`` and ``add_mate`` this session.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        guard = self._mock_doc_error({"Part", "Assembly"}, "get_model_geometry_summary")
        if guard is not None:
            return guard
        await asyncio.sleep(self._delays["model_operation"] / 2)
        self._operation_count += 1

        is_assembly = self._current_model.type == "Assembly"
        summary: dict[str, Any] = {
            "document_type": "assembly" if is_assembly else "part",
            "volume_mm3": None,
            "bounding_box_mm": None,
            "bounding_box_method": None,
            "solid_body_count": None,
        }
        if is_assembly:
            summary["component_count"] = len(self._components)
            summary["mate_count"] = len(self._mates)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=summary,
            execution_time=self._delays["model_operation"] / 2,
        )

    # Drawing Operations
    def _mock_place_view(self, payload: Any) -> AdapterResult[dict[str, Any]]:
        """Record a drawing view so ``list_drawing_views`` reflects it.

        Args:
            payload (Any): Tool payload, as the real adapter receives it.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        data = payload if isinstance(payload, dict) else {}
        model_path = data.get("model_path") or data.get("model_file")
        if not model_path:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="A model path is required (model_path or model_file)",
            )

        # As the real adapter: orientation, else view_type when it names an
        # orientation, else front.
        view_type = str(data.get("view_type") or "").strip().lower()
        orientation = str(
            data.get("orientation")
            or (view_type if view_type in _MOCK_NAMED_VIEWS else "front")
        )
        if orientation.strip().lower() not in _MOCK_NAMED_VIEWS:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Unknown orientation '{orientation}'. Use one of: "
                    f"{', '.join(sorted(_MOCK_NAMED_VIEWS))}."
                ),
            )
        from .solidworks import drawing_layout as _dl
        from .solidworks import drawing_views as _dv

        scale = data.get("scale")
        try:
            ratio = None if scale is None else _dl.scale_request(scale)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))

        before = len(self._drawing_views)
        self._drawing_views.append(f"Drawing View{before + 1}")
        self._mock_view_sheet[self._drawing_views[-1]] = self._mock_current_sheet
        raw = self._mock_record_view(
            self._drawing_views[-1],
            float(data.get("position_x", 100.0)),
            float(data.get("position_y", 150.0)),
            orientation=f"*{orientation.strip().title()}",
            scale=ratio or (1.0, 1.0),
            model=str(model_path),
        )
        self._operation_count += 1

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": self._drawing_views[-1],
                "model_path": model_path,
                "orientation": orientation,
                "position": {
                    "x": float(data.get("position_x", 100.0)),
                    "y": float(data.get("position_y", 150.0)),
                },
                "scale": raw["scale_decimal"],
                "scale_ratio": _dv.scale_text(*raw["scale_ratio"]),
                "uses_sheet_scale": ratio is None,
                "scale_applied": None if scale is None else True,
                "views_before": before,
                "views_after": len(self._drawing_views),
            },
            execution_time=self._delays["model_operation"],
        )

    async def create_drawing_view(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock placing a view of a model on the active drawing sheet.

        Args:
            payload (Any): Tool payload carrying the model path and orientation.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        await asyncio.sleep(self._delays["model_operation"])
        return self._mock_place_view(payload)

    async def add_drawing_view(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock adding a view of a model to the active drawing sheet.

        Args:
            payload (Any): Tool payload carrying the model path and orientation.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        await asyncio.sleep(self._delays["model_operation"])
        return self._mock_place_view(payload)

    async def create_technical_drawing(
        self, payload: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock laying out the three standard views of a model.

        Args:
            payload (Any): Tool payload carrying the model path and projection.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        await asyncio.sleep(self._delays["model_operation"])
        data = payload if isinstance(payload, dict) else {}
        model_path = data.get("model_path") or data.get("model_file")
        if not model_path:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="A model path is required (model_path or model_file)",
            )

        third_angle = bool(data.get("third_angle", True))
        if str(data.get("projection", "")).lower() in {"first", "first_angle"}:
            third_angle = False

        before = len(self._drawing_views)
        added = [f"Drawing View{before + offset}" for offset in (1, 2, 3)]
        self._drawing_views.extend(added)
        for index, name in enumerate(added):
            self._mock_record_view(
                name, 100.0 + 120.0 * index, 150.0, model=str(model_path)
            )
        self._operation_count += 1

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "views": added,
                "model_path": model_path,
                "projection": "third_angle" if third_angle else "first_angle",
                "views_before": before,
                "views_after": len(self._drawing_views),
            },
            execution_time=self._delays["model_operation"],
        )

    async def add_note(self, payload: Any = None) -> AdapterResult[dict[str, Any]]:
        """Mock placing a text note on the active drawing sheet.

        Args:
            payload (Any): Tool payload carrying the text and position.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        await asyncio.sleep(self._delays["model_operation"])
        data = payload if isinstance(payload, dict) else {}
        text = data.get("text")
        if not text:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="add_note requires text"
            )

        self._operation_count += 1
        self._drawing_notes.append(str(text))
        self._mock_annotation_edits[
            ("Sheet1", f"DetailItem{len(self._drawing_notes)}")
        ] = {
            "position_mm": [
                float(data.get("position_x", 100.0)),
                float(data.get("position_y", 100.0)),
            ]
        }
        font_points = float(data.get("font_size") or 0.0)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "text": text,
                "position": {
                    "x": float(data.get("position_x", 100.0)),
                    "y": float(data.get("position_y", 50.0)),
                },
                # The real adapter sets this from IAnnotation::SetPosition's
                # return. Mock mode has no sheet to place anything on, so it
                # reports "not determinable" rather than claiming success at a
                # check it never performed.
                "positioned": None,
                "font_size_points": font_points or None,
            },
            execution_time=self._delays["model_operation"],
        )

    # ---- drawing views (add-drawing-details, phase A) ------------------------------

    def _mock_record_view(
        self,
        name: str,
        x: float,
        y: float,
        *,
        kind: int = 7,
        orientation: str | None = "*Front",
        scale: tuple[float, float] = (1.0, 1.0),
        parent: str | None = None,
        model: str | None = None,
        size: tuple[float, float] = (60.0, 40.0),
    ) -> dict[str, Any]:
        """Record a view of the canned 60 x 40 x 10 mm plate centred at (x, y)."""
        k = scale[0] / scale[1]
        half_w, half_h = size[0] * k / 2 + 4.3, size[1] * k / 2 + 4.3
        raw = {
            "name": name,
            "type": kind,
            "orientation": orientation,
            "scale_ratio": list(scale),
            "scale_decimal": k,
            "parent": parent,
            "model": model,
            "outline_mm": [
                round(x - half_w, 3),
                round(y - half_h, 3),
                round(x + half_w, 3),
                round(y + half_h, 3),
            ],
        }
        self._drawing_view_info[name] = raw
        return raw

    def _mock_view(self, name: str) -> dict[str, Any] | str:
        """The raw view ``name`` (case ignored), or the unknown-view message."""
        from .solidworks import drawing_views as _dv

        folded = name.casefold()
        found = next((n for n in self._drawing_views if n.casefold() == folded), None)
        if found is None:
            return _dv.unknown_view(name, self._drawing_views)
        return self._drawing_view_info.get(found) or self._mock_record_view(
            found, 100.0, 150.0
        )

    def _mock_to_sheet(self, raw: dict[str, Any], point: list[float]) -> list[float]:
        """A plate point on the sheet in a front-like view."""
        out = raw["outline_mm"]
        cx, cy = (out[0] + out[2]) / 2, (out[1] + out[3]) / 2
        k = raw["scale_decimal"]
        return [
            round(cx + k * (point[0] - 30.0), 3),
            round(cy + k * (point[1] - 20.0), 3),
        ]

    def _mock_spot(
        self, parent: dict[str, Any], side: str, half: float | None = None
    ) -> list[float]:
        """Where a new view goes on ``side`` of ``parent``, clear of the others."""
        from .solidworks import drawing_views as _dv

        box = _dv.shrink(parent["outline_mm"])
        others = [
            self._drawing_view_info[n]["outline_mm"]
            for n in self._drawing_views
            if n != parent["name"] and n in self._drawing_view_info
        ]
        if half is None:
            half = max(box[2] - box[0], box[3] - box[1]) / 2
        return _dv.place(box, side, half, others)

    def _mock_add_view(
        self, before: list[str], raw: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        from .solidworks import drawing_views as _dv

        self._drawing_views.append(raw["name"])
        self._mock_view_sheet[raw["name"]] = self._mock_current_sheet
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={**_dv.describe(raw), "views": list(self._drawing_views)},
        )

    def _mock_parent(
        self, operation: str, name: str, point: list[float] | None
    ) -> dict[str, Any] | AdapterResult[dict[str, Any]]:
        """The parent view, or the error (wrong document, unknown view, point outside)."""
        from .solidworks import drawing_views as _dv

        guard = self._mock_doc_error({"Drawing"}, operation)
        if guard is not None:
            return guard
        raw = self._mock_view(name)
        if isinstance(raw, str):
            return AdapterResult(status=AdapterResultStatus.ERROR, error=raw)
        if point is not None:
            sheet = self._mock_to_sheet(raw, point)
            if not _dv.inside(_dv.shrink(raw["outline_mm"]), sheet, 0.5):
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=_dv.outside_message(point, raw["name"], sheet),
                )
        return raw

    async def create_section_view(
        self,
        view: str,
        through_mm: list[float],
        direction: str = "vertical",
        label: str | None = None,
        flip: bool = False,
        position_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a section through a plate point: 10 mm deep, as the plate is."""
        from .solidworks import drawing_views as _dv

        try:
            parent_name = _dv.view_name(view)
            through = _dv.point_mm(through_mm, "through_mm")
            way = _dv.choice(direction, _dv.DIRECTIONS, "direction")
            position = _dv.sheet_point(position_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        parent = self._mock_parent("create_section_view", parent_name, through)
        if isinstance(parent, AdapterResult):
            return parent
        before = list(self._drawing_views)
        text = label or _dv.next_label(before)
        vertical = way == "vertical"
        where = position or self._mock_spot(parent, "right" if vertical else "below")
        raw = self._mock_record_view(
            f"Section View {text}-{text}",
            *where,
            kind=2,
            orientation=None,
            scale=tuple(parent["scale_ratio"]),
            parent=parent["name"],
            model=parent["model"],
            size=(10.0, 40.0) if vertical else (60.0, 10.0),
        )
        return self._mock_add_view(before, raw)

    async def create_detail_view(
        self,
        view: str,
        center_mm: list[float],
        radius_mm: float,
        scale: Any = None,
        label: str | None = None,
        position_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a detail circle around a plate point."""
        from .solidworks import drawing_views as _dv

        try:
            parent_name = _dv.view_name(view)
            centre = _dv.point_mm(center_mm, "center_mm")
            if (
                isinstance(radius_mm, bool)
                or not isinstance(radius_mm, (int, float))
                or radius_mm <= 0
            ):
                raise ValueError("radius_mm must be a positive model length in mm.")
            ratio = None if scale is None else _dv.parse_scale(scale)
            position = _dv.sheet_point(position_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        parent = self._mock_parent("create_detail_view", parent_name, centre)
        if isinstance(parent, AdapterResult):
            return parent
        before = list(self._drawing_views)
        text = label or _dv.next_label(before)
        s1, s2 = ratio or (2 * parent["scale_decimal"], 1.0)
        where = position or self._mock_spot(parent, "right", radius_mm * s1 / s2 + 5.0)
        raw = self._mock_record_view(
            f"Detail View {text} ({s1:g} : {s2:g})",
            *where,
            kind=3,
            orientation=None,
            scale=(s1, s2),
            parent=parent["name"],
            model=parent["model"],
            size=(2 * radius_mm, 2 * radius_mm),
        )
        return self._mock_add_view(before, raw)

    async def create_break_view(
        self,
        view: str,
        from_mm: list[float],
        to_mm: list[float],
        direction: str = "vertical",
        style: str = "zigzag",
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a break: the plate shortened by the span, less a 10 mm gap."""
        from .solidworks import drawing_breaks as _db

        try:
            request = _db.break_request(view, from_mm, to_mm, direction, style)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        parent = self._mock_parent(
            "create_break_view", request["view"], request["from"]
        )
        if isinstance(parent, AdapterResult):
            return parent
        a = self._mock_to_sheet(parent, request["from"])
        b = self._mock_to_sheet(parent, request["to"])
        out = parent["outline_mm"]
        centre = [(out[0] + out[2]) / 2, (out[1] + out[3]) / 2]
        try:
            low, high = _db.break_positions(a, b, centre, request["direction"])
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        axis = 0 if request["direction"] == "vertical" else 1
        cut = round((high - low) * 1000.0 - 10.0, 3)
        outline = list(out)
        outline[axis] += cut / 2
        outline[axis + 2] -= cut / 2
        parent["outline_mm"] = [round(v, 3) for v in outline]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "view": parent["name"],
                "broken": True,
                "direction": request["direction"],
                "style": request["style"],
                "removed_mm": round((high - low) * 1000.0 / parent["scale_decimal"], 3),
                "shortened_mm": cut,
                "outline_mm": parent["outline_mm"],
            },
        )

    async def crop_view(
        self, view: str, center_mm: list[float], radius_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """Mock cropping a view to a circle."""
        from .solidworks import drawing_breaks as _db

        try:
            request = _db.crop_request(view, center_mm, radius_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        parent = self._mock_parent("crop_view", request["view"], request["center"])
        if isinstance(parent, AdapterResult):
            return parent
        if parent.get("cropped"):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"View {parent['name']!r} is already cropped.",
            )
        parent["cropped"] = True
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "view": parent["name"],
                "cropped": True,
                "center_sheet_mm": self._mock_to_sheet(parent, request["center"]),
                "radius_sheet_mm": round(
                    request["radius_mm"] * parent["scale_decimal"], 3
                ),
            },
        )

    async def add_centerlines(self, view: str) -> AdapterResult[dict[str, Any]]:
        """Mock centerlines: the plate's hole seen side-on gives one per call."""
        from .solidworks import drawing_views as _dv

        try:
            name = _dv.view_name(view)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        parent = self._mock_parent("add_centerlines", name, None)
        if isinstance(parent, AdapterResult):
            return parent
        if str(parent.get("orientation") or "").strip("*").casefold() == "front":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"SOLIDWORKS added no centerline to view {parent['name']!r}: it "
                "has no cylindrical faces seen side-on (holes or shafts seen end-on "
                "take center marks: auto_center_marks).",
            )
        parent["centerlines"] = parent.get("centerlines", 0) + 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "view": parent["name"],
                "added": 1,
                "centerlines": parent["centerlines"],
            },
        )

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
        """Mock a weld symbol on a plate edge."""
        from .solidworks import drawing_symbols as _sy

        try:
            request = _sy.weld_request(
                view, edge_point_mm, symbol, size, length, side, field_weld, all_around
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        parent = self._mock_parent("add_weld_symbol", request["view"], request["point"])
        if isinstance(parent, AdapterResult):
            return parent
        parent["welds"] = parent.get("welds", 0) + 1
        texts = {
            "size": request["size"],
            "symbol": request["symbol"],
            "length": request["length"],
        }
        sides = ("other", "arrow") if request["side"] == "both" else (request["side"],)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "view": parent["name"],
                "sides": {s: dict(texts) for s in sides},
                "field_weld": request["field_weld"],
                "all_around": request["all_around"],
                "weld_symbols": parent["welds"],
                "added": 1,
            },
        )

    async def add_datum_target(
        self, view: str, point_mm: list[float], label: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a datum target on a plate edge."""
        from .solidworks import drawing_symbols as _sy

        try:
            request = _sy.target_request(view, point_mm, label)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        parent = self._mock_parent(
            "add_datum_target", request["view"], request["point"]
        )
        if isinstance(parent, AdapterResult):
            return parent
        parent["targets"] = parent.get("targets", 0) + 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "view": parent["name"],
                "label": request["label"],
                "datum_targets": parent["targets"],
            },
        )

    async def add_drawing_layer(
        self,
        name: str,
        description: str | None = None,
        color: list[int] | None = None,
        visible: bool = True,
        current: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a drawing layer."""
        from .solidworks import drawing_symbols as _sy

        try:
            request = _sy.layer_request(
                name, description, color or [0, 0, 0], visible, current
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Drawing"}, "add_drawing_layer")
        if guard is not None:
            return guard
        layers = self.__dict__.setdefault("_mock_layers", {})
        if request["name"] in layers:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"The drawing already has a layer {request['name']!r}.",
            )
        if request["current"]:
            for layer in layers.values():
                layer["current"] = False
        layers[request["name"]] = {
            "name": request["name"],
            "description": request["description"],
            "color": _sy.colour_rgb(request["color"]),
            "visible": request["visible"],
            "printable": request["visible"],
            "current": request["current"],
        }
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data=dict(layers[request["name"]])
        )

    async def list_drawing_layers(self) -> AdapterResult[dict[str, Any]]:
        """Mock the drawing's layers."""
        guard = self._mock_doc_error({"Drawing"}, "list_drawing_layers")
        if guard is not None:
            return guard
        layers = [dict(v) for v in self.__dict__.get("_mock_layers", {}).values()]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"layers": layers, "count": len(layers)},
        )

    async def create_projected_view(
        self, view: str, side: str, position_mm: list[float] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a projected view of the plate on one side of its parent."""
        from .solidworks import drawing_views as _dv

        try:
            parent_name = _dv.view_name(view)
            where_to = _dv.choice(side, _dv.SIDES, "side")
            position = _dv.sheet_point(position_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        parent = self._mock_parent("create_projected_view", parent_name, None)
        if isinstance(parent, AdapterResult):
            return parent
        before = list(self._drawing_views)
        where = position or self._mock_spot(parent, where_to)
        sideways = where_to in ("left", "right")
        raw = self._mock_record_view(
            f"Drawing View{len(before) + 1}",
            *where,
            kind=4,
            orientation=None,
            scale=tuple(parent["scale_ratio"]),
            parent=parent["name"],
            model=parent["model"],
            size=(10.0, 40.0) if sideways else (60.0, 10.0),
        )
        return self._mock_add_view(before, raw)

    async def create_auxiliary_view(
        self,
        view: str,
        edge_point_mm: list[float],
        label: str | None = None,
        flip: bool = False,
        position_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock an auxiliary view square to an outer edge of the plate."""
        from .solidworks import drawing_dimensions as _dd
        from .solidworks import drawing_views as _dv

        try:
            parent_name = _dv.view_name(view)
            point = _dv.point_mm(edge_point_mm, "edge_point_mm")
            position = _dv.sheet_point(position_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        parent = self._mock_parent("create_auxiliary_view", parent_name, None)
        if isinstance(parent, AdapterResult):
            return parent
        if parent["type"] == 3:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=_dv.detail_refused(parent["name"], parent["parent"]),
            )
        x, y = point[0], point[1]
        gaps = {
            "x": min(abs(x), abs(x - 60.0)) if 0 <= y <= 40 else 1e9,
            "y": min(abs(y), abs(y - 40.0)) if 0 <= x <= 60 else 1e9,
        }
        axis = min(gaps, key=gaps.get)
        if gaps[axis] > _dd.EDGE_TOLERANCE_MM:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=_dd.nothing_selected(point, parent["name"], None),
            )
        if axis == "x":
            edge_x = 0.0 if abs(x) < abs(x - 60.0) else 60.0
            ends = [[edge_x, 0.0, 0.0], [edge_x, 40.0, 0.0]]
        else:
            edge_y = 0.0 if abs(y) < abs(y - 40.0) else 40.0
            ends = [[0.0, edge_y, 0.0], [60.0, edge_y, 0.0]]
        before = list(self._drawing_views)
        a, b = (self._mock_to_sheet(parent, e) for e in ends)
        box = _dv.shrink(parent["outline_mm"])
        k = parent["scale_decimal"]
        where = position or _dv.along_normal(box, a, b, 10.0 * k / 2 + 4.3)
        raw = self._mock_record_view(
            f"Drawing View{len(before) + 1}",
            *where,
            kind=5,
            orientation=None,
            scale=tuple(parent["scale_ratio"]),
            parent=parent["name"],
            model=parent["model"],
            size=(10.0, 40.0) if axis == "x" else (60.0, 10.0),
        )
        return self._mock_add_view(before, raw)

    async def add_balloons(
        self, view: str, layout: str = "square", ignore_multiple: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Mock ballooning a view: one balloon per inserted component (one for a part)."""
        from .solidworks import drawing_balloons as _db
        from .solidworks import drawing_views as _dv

        try:
            name = _dv.view_name(view)
            _db.layout_code(layout)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Drawing"}, "add_balloons")
        if guard is not None:
            return guard
        raw = self._mock_view(name)
        if isinstance(raw, str):
            return AdapterResult(status=AdapterResultStatus.ERROR, error=raw)
        real = raw["name"]
        before = self._drawing_balloons.setdefault(real, [])
        # Mock components are all different, so ignore_multiple changes nothing.
        wanted = [str(i + 1) for i in range(len(self._components) or 1)]
        added = [] if before else wanted
        if not added:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=_db.none_added(real)
            )
        before.extend(added)
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "view": real,
                "layout": layout.strip().casefold(),
                "balloons": [{"item": item} for item in added],
                "count": len(added),
                "balloons_in_view": len(before),
            },
        )

    async def analyze_drawing_views(self) -> AdapterResult[dict[str, Any]]:
        """Mock describing every view on the sheet."""
        from .solidworks import drawing_views as _dv

        guard = self._mock_doc_error({"Drawing"}, "analyze_drawing_views")
        if guard is not None:
            return guard
        views = [_dv.describe(self._mock_view(n)) for n in self._drawing_views]
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"views": views, "count": len(views)},
        )

    # ---- drawing dimensions (add-drawing-details, phase B) -------------------------

    def _mock_dim_view(
        self, operation: str, name: str
    ) -> dict[str, Any] | AdapterResult[dict[str, Any]]:
        guard = self._mock_doc_error({"Drawing"}, operation)
        if guard is not None:
            return guard
        raw = self._mock_view(name)
        if isinstance(raw, str):
            return AdapterResult(status=AdapterResultStatus.ERROR, error=raw)
        return raw

    def _mock_hits(self, raw: dict[str, Any], point: list[float]) -> str | None:
        """None when the point lies on the plate in the view, else the message."""
        from .solidworks import drawing_dimensions as _dd
        from .solidworks import drawing_views as _dv

        if raw["type"] == 3:
            return _dd.detail_refused(raw["name"], raw["parent"])
        sheet = self._mock_to_sheet(raw, point)
        if _dv.inside(_dv.shrink(raw["outline_mm"]), sheet, 0.5):
            return None
        return _dd.nothing_selected(point, raw["name"], None)

    def _mock_record_dim(
        self, view: str, kind: str, value: float, prefix: str = "", suffix: str = ""
    ) -> dict[str, Any]:
        from .solidworks import drawing_dimensions as _dd

        dims = self._drawing_dims.setdefault(view, [])
        total = sum(len(d) for d in self._drawing_dims.values())
        codes = {"linear": 2, "diameter": 6, "radius": 5, "angle": 3}
        made = _dd.describe(
            view,
            {
                "type": codes[kind],
                "value": value,
                "full_name": f"RD{total + 1}@{view}@Draw1.Drawing",
                "driven": 1,
                "prefix": prefix,
                "suffix": suffix,
            },
        )
        dims.append(made)
        self._operation_count += 1
        return made

    async def add_dimension(
        self,
        view: str,
        kind: str,
        points_mm: list[list[float]],
        offset_mm: float = 10.0,
        arc_condition: str | list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a dimension of the canned plate: distances from the points, the hole's size."""
        import math

        from .solidworks import drawing_dimensions as _dd
        from .solidworks import drawing_views as _dv

        try:
            name = _dv.view_name(view)
            asked = _dv.choice(kind, _dd.KINDS, "kind")
            points = _dd.points_for(asked, points_mm)
            offset = _dd.offset_value(offset_mm)
            settings = _dd.arc_settings(asked, arc_condition)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        raw = self._mock_dim_view("add_dimension", name)
        if isinstance(raw, AdapterResult):
            return raw
        for point in points:
            missed = self._mock_hits(raw, point)
            if missed:
                return AdapterResult(status=AdapterResultStatus.ERROR, error=missed)
        first = points[0]
        if asked in ("diameter", "radius"):
            radius = math.hypot(first[0] - 30.0, first[1] - 20.0)
            made = self._mock_record_dim(
                raw["name"],
                asked,
                2 * radius if asked == "diameter" else radius,
                "<MOD-DIAM>" if asked == "diameter" else "R",
            )
        elif asked == "angle":
            made = self._mock_record_dim(raw["name"], "angle", 90.0)
        else:
            arcs = [
                abs(math.hypot(x - 30, y - 20) - 5) <= _dd.EDGE_TOLERANCE_MM
                for x, y, _ in points
            ]
            try:
                ends = _dd.arc_targets(settings, arcs, arc_condition)
            except ValueError as exc:
                return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
            first, second = [
                (30, 20) if arc else p[:2] for p, arc in zip(points, arcs, strict=True)
            ]
            dx, dy = abs(second[0] - first[0]), abs(second[1] - first[1])
            value = {"horizontal": dx, "vertical": dy}.get(asked, math.hypot(dx, dy))
            value += sum({"min": -5, "max": 5}.get(end, 0) for end in ends)
            made = self._mock_record_dim(raw["name"], "linear", value)
            if any(ends):
                made["arc_condition"] = ends
        position = _dd.text_position(
            asked,
            [self._mock_to_sheet(raw, p) for p in points],
            _dv.shrink(raw["outline_mm"]),
            offset,
        )
        self._mock_annotation_edits[(raw["name"], made["name"].split("@")[0])] = {
            "position_mm": position
        }
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={**made, "selected": ["edge"] * len(points), "note": None},
        )

    async def auto_dimension_view(
        self, view: str, scheme: str = "baseline"
    ) -> AdapterResult[dict[str, Any]]:
        """Mock auto-dimensioning: the plate's width and height."""
        from .solidworks import drawing_dimensions as _dd
        from .solidworks import drawing_views as _dv

        try:
            name = _dv.view_name(view)
            chosen = _dv.choice(scheme, tuple(_dd.SCHEMES), "scheme")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        raw = self._mock_dim_view("auto_dimension_view", name)
        if isinstance(raw, AdapterResult):
            return raw
        added = [
            self._mock_record_dim(raw["name"], "linear", 60.0),
            self._mock_record_dim(raw["name"], "linear", 40.0),
        ]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "view": raw["name"],
                "scheme": chosen,
                "added": added,
                "count": len(added),
                "dimensions_in_view": len(self._drawing_dims[raw["name"]]),
            },
        )

    async def add_hole_callout(
        self, view: str, point_mm: list[float], offset_mm: float = 10.0
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a callout on the canned plate's 10 mm hole."""
        import math

        from .solidworks import drawing_dimensions as _dd
        from .solidworks import drawing_views as _dv

        try:
            name = _dv.view_name(view)
            point = _dv.point_mm(point_mm, "point_mm")
            _dd.offset_value(offset_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        raw = self._mock_dim_view("add_hole_callout", name)
        if isinstance(raw, AdapterResult):
            return raw
        missed = self._mock_hits(raw, point)
        if missed:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=missed)
        if abs(math.hypot(point[0] - 30.0, point[1] - 20.0) - 5.0) > 0.5:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="SOLIDWORKS made no hole callout: the point must be on a hole's "
                "edge (it selected edge).",
            )
        made = self._mock_record_dim(
            raw["name"], "diameter", 10.0, "<MOD-DIAM>", " THRU"
        )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={**made, "selected": ["edge"]}
        )

    async def analyze_drawing_dimensions(self) -> AdapterResult[dict[str, Any]]:
        """Mock listing every dimension, view by view."""
        guard = self._mock_doc_error({"Drawing"}, "analyze_drawing_dimensions")
        if guard is not None:
            return guard
        per_view = {n: len(self._drawing_dims.get(n, [])) for n in self._drawing_views}
        dimensions = [
            d for n in self._drawing_views for d in self._drawing_dims.get(n, [])
        ]
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "dimensions": dimensions,
                "count": len(dimensions),
                "per_view": per_view,
            },
        )

    # ---- sheet and title block (add-drawing-details, phase C) ----------------------

    def _mock_sheet_notes(self) -> list[tuple[str, str]]:
        """The title block notes a standard format shows (linked, shown)."""
        if int(self._mock_sheet_props[1]) > 11:  # no format, or a custom file
            return []
        from .solidworks import drawing_sheet as _ds

        notes = []
        for field, (owner, prop) in _ds.TITLE_FIELDS.items():
            if field == "drawing_number":
                continue  # the standard formats show the file name there
            props = (
                self._mock_model_props if owner == "model" else self._mock_drawing_props
            )
            notes.append((_ds.link_for(field), props.get(prop, "")))
        return notes

    async def update_sheet_format(
        self,
        paper_size: str | None = None,
        width_mm: float | None = None,
        height_mm: float | None = None,
        scale: Any = None,
        projection: str | None = None,
        format_file: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock setting up the sheet: standard sizes, custom sizes and format files."""
        from .solidworks import drawing_sheet as _ds

        try:
            request = _ds.sheet_request(
                paper_size, width_mm, height_mm, scale, projection, format_file
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Drawing"}, "update_sheet_format")
        if guard is not None:
            return guard
        before = _ds.describe_sheet(self._mock_sheet_props, self._mock_sheet_template)
        args = _ds.setup_arguments(
            self._mock_sheet_props, self._mock_sheet_template, request
        )
        sizes = {
            6: (0.297, 0.21),
            8: (0.42, 0.297),
            9: (0.594, 0.42),
            0: (0.2794, 0.2159),
        }
        paper = args["paper"]
        width, height = args["width_m"], args["height_m"]
        if args["format"] == _ds.FORMAT_FILE:
            paper, (width, height) = 8, sizes[8]  # the file's own size: A3 here
        elif paper in sizes:
            width, height = sizes[paper]
        self._mock_sheet_props = [
            float(paper),
            float(args["format"]),
            args["s1"],
            args["s2"],
            1.0 if args["first_angle"] else 0.0,
            width,
            height,
        ]
        self._mock_sheet_template = args["format_file"]
        self._operation_count += 1
        after = _ds.describe_sheet(self._mock_sheet_props, self._mock_sheet_template)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={**after, "previous": before}
        )

    def _mock_sheet_list(self) -> dict[str, Any]:
        from .solidworks import drawing_sheet as _ds

        self._mock_sheets[self._mock_current_sheet] = (
            list(self._mock_sheet_props),
            self._mock_sheet_template,
        )
        sheets = []
        for name in self._mock_sheet_order:
            props, template = self._mock_sheets[name]
            sheets.append(
                {
                    "name": name,
                    "current": name == self._mock_current_sheet,
                    **_ds.describe_sheet(props, template),
                    "views": [
                        v
                        for v in self._drawing_views
                        if self._mock_view_sheet.get(v, "Sheet1") == name
                    ],
                }
            )
        return {
            "sheets": sheets,
            "current": self._mock_current_sheet,
            "count": len(sheets),
        }

    def _mock_switch_sheet(self, name: str) -> None:
        self._mock_sheet_list()  # keep the current sheet's props
        self._mock_current_sheet = name
        props, template = self._mock_sheets[name]
        self._mock_sheet_props, self._mock_sheet_template = list(props), template

    async def list_sheets(self) -> AdapterResult[dict[str, Any]]:
        """Mock listing the drawing's sheets."""
        guard = self._mock_doc_error({"Drawing"}, "list_sheets")
        if guard is not None:
            return guard
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data=self._mock_sheet_list()
        )

    async def add_sheet(
        self,
        name: str | None = None,
        paper_size: str | None = None,
        scale: Any = None,
        projection: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock adding a sheet (A3/A4/A size standard formats) and making it current."""
        from .solidworks import drawing_sheet as _ds

        try:
            wanted = None if name is None else _ds.sheet_name(name)
            request = _ds.new_sheet_request(paper_size, scale, projection)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Drawing"}, "add_sheet")
        if guard is not None:
            return guard
        if wanted and any(
            n.casefold() == wanted.casefold() for n in self._mock_sheet_order
        ):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"The drawing already has a sheet named {wanted!r}: pick "
                "another name.",
            )
        args = _ds.new_sheet_arguments(self._mock_sheet_props, request)
        sizes = {6: (0.297, 0.21), 8: (0.42, 0.297)}
        width, height = sizes.get(args["paper"], (0.2794, 0.2159))
        self._mock_sheets_made += 1
        new = wanted or f"Sheet{self._mock_sheets_made}"
        self._mock_sheets[new] = (
            [
                float(args["paper"]),
                float(args["format"]),
                args["s1"],
                args["s2"],
                1.0 if args["first_angle"] else 0.0,
                width,
                height,
            ],
            "",
        )
        self._mock_sheet_order.append(new)
        self._mock_switch_sheet(new)
        self._operation_count += 1
        listed = self._mock_sheet_list()
        sheet = next(s for s in listed["sheets"] if s["name"] == new)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"sheet": sheet, **listed}
        )

    async def activate_sheet(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Mock making a sheet current."""
        from .solidworks import drawing_sheet as _ds

        try:
            wanted = _ds.sheet_name(name)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Drawing"}, "activate_sheet")
        if guard is not None:
            return guard
        try:
            found = _ds.match_sheet(wanted, self._mock_sheet_order)
        except LookupError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        self._mock_switch_sheet(found)
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data=self._mock_sheet_list()
        )

    async def rename_sheet(
        self, name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock renaming a sheet."""
        from .solidworks import drawing_sheet as _ds

        try:
            wanted = _ds.sheet_name(name)
            target = _ds.sheet_name(new_name, "new_name")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Drawing"}, "rename_sheet")
        if guard is not None:
            return guard
        try:
            found = _ds.match_sheet(wanted, self._mock_sheet_order)
        except LookupError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if any(
            n.casefold() == target.casefold()
            for n in self._mock_sheet_order
            if n != found
        ):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"The drawing already has a sheet named {target!r}: pick another "
                "name.",
            )
        self._mock_sheet_order[self._mock_sheet_order.index(found)] = target
        self._mock_sheets[target] = self._mock_sheets.pop(found)
        for view, sheet in list(self._mock_view_sheet.items()):
            if sheet == found:
                self._mock_view_sheet[view] = target
        if self._mock_current_sheet == found:
            self._mock_current_sheet = target
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"renamed": found, "name": target, **self._mock_sheet_list()},
        )

    async def reorder_sheets(self, order: list[str]) -> AdapterResult[dict[str, Any]]:
        """Mock reordering sheets."""
        from .solidworks import drawing_sheet as _ds

        if not isinstance(order, (list, tuple)) or not order:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="order must list the drawing's sheet names, first first.",
            )
        guard = self._mock_doc_error({"Drawing"}, "reorder_sheets")
        if guard is not None:
            return guard
        try:
            matched = [
                _ds.match_sheet(_ds.sheet_name(n, "order"), self._mock_sheet_order)
                for n in order
            ]
        except (ValueError, LookupError) as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if sorted(matched) != sorted(self._mock_sheet_order) or len(
            set(matched)
        ) != len(matched):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="order must name every sheet once; the drawing has: "
                f"{', '.join(self._mock_sheet_order)}.",
            )
        self._mock_sheet_order[:] = matched
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data=self._mock_sheet_list()
        )

    async def add_general_table(
        self, rows: list[list[Any]], position_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a general table."""
        from .solidworks import drawing_tables as _dt

        try:
            request = _dt.table_request(rows, position_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Drawing"}, "add_general_table")
        if guard is not None:
            return guard
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "rows": request["rows"],
                "columns": request["columns"],
                "position_mm": request["position"],
                "cells": request["cells"],
            },
        )

    async def delete_sheet(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Mock deleting a sheet and its views."""
        from .solidworks import drawing_sheet as _ds

        try:
            wanted = _ds.sheet_name(name)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Drawing"}, "delete_sheet")
        if guard is not None:
            return guard
        try:
            found = _ds.match_sheet(wanted, self._mock_sheet_order)
        except LookupError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if len(self._mock_sheet_order) < 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="A drawing keeps at least one sheet: add another before "
                f"deleting {found!r}.",
            )
        views = next(
            s["views"] for s in self._mock_sheet_list()["sheets"] if s["name"] == found
        )
        self._drawing_views = [v for v in self._drawing_views if v not in views]
        self._mock_sheet_order.remove(found)
        if found == self._mock_current_sheet:
            # SOLIDWORKS moves to another sheet; the mock takes the first.
            self._mock_current_sheet = self._mock_sheet_order[0]
            props, template = self._mock_sheets[self._mock_current_sheet]
            self._mock_sheet_props, self._mock_sheet_template = list(props), template
        del self._mock_sheets[found]
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"deleted": found, "views_removed": views, **self._mock_sheet_list()},
        )

    def _mock_layout_view(
        self, operation: str, name: str
    ) -> dict[str, Any] | AdapterResult[dict[str, Any]]:
        guard = self._mock_doc_error({"Drawing"}, operation)
        if guard is not None:
            return guard
        raw = self._mock_view(name)
        if isinstance(raw, str):
            return AdapterResult(status=AdapterResultStatus.ERROR, error=raw)
        return raw

    def _mock_shift(self, raw: dict[str, Any], dx: float, dy: float) -> None:
        out = raw["outline_mm"]
        raw["outline_mm"] = [
            round(out[0] + dx, 3),
            round(out[1] + dy, 3),
            round(out[2] + dx, 3),
            round(out[3] + dy, 3),
        ]

    def _mock_centres(self) -> dict[str, Any]:
        from .solidworks import drawing_views as _dv

        return {
            n: _dv.describe(self._drawing_view_info[n])["position_mm"]
            for n in self._drawing_views
            if n in self._drawing_view_info
        }

    async def move_drawing_view(
        self, view: str, position_mm: list[float], break_alignment: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Mock moving a view: free views go where asked."""
        from .solidworks import drawing_views as _dv

        try:
            name = _dv.view_name(view)
            target = _dv.sheet_point(position_mm)
            if target is None:
                raise ValueError("position_mm must be a sheet point [x, y] in mm.")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        raw = self._mock_layout_view("move_drawing_view", name)
        if isinstance(raw, AdapterResult):
            return raw
        now = _dv.describe(raw)["position_mm"]
        self._mock_shift(raw, target[0] - now[0], target[1] - now[1])
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                **_dv.describe(raw),
                "alignment": "free",
                "requested_mm": target,
                "held_by_alignment": [],
                "views": self._mock_centres(),
            },
        )

    async def align_drawing_view(
        self, view: str, to_view: str | None = None, direction: str = "horizontal"
    ) -> AdapterResult[dict[str, Any]]:
        """Mock lining a view up with another."""
        from .solidworks import drawing_layout as _dl
        from .solidworks import drawing_views as _dv

        try:
            name = _dv.view_name(view)
            way = _dv.choice(direction, _dl.DIRECTIONS, "direction")
            base = None if way == "none" else _dv.view_name(to_view, "to_view")
            if base is not None and base.casefold() == name.casefold():
                raise ValueError("to_view must be another view.")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        raw = self._mock_layout_view("align_drawing_view", name)
        if isinstance(raw, AdapterResult):
            return raw
        if base is None:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={
                    **_dv.describe(raw),
                    "alignment": "free",
                    "aligned_to": None,
                    "direction": "none",
                },
            )
        other = self._mock_layout_view("align_drawing_view", base)
        if isinstance(other, AdapterResult):
            return other
        here, there = (
            _dv.describe(raw)["position_mm"],
            _dv.describe(other)["position_mm"],
        )
        if way == "horizontal":
            self._mock_shift(raw, 0.0, there[1] - here[1])
        else:
            self._mock_shift(raw, there[0] - here[0], 0.0)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                **_dv.describe(raw),
                "alignment": "aligned",
                "aligned_to": other["name"],
                "direction": way,
                "views": self._mock_centres(),
            },
        )

    async def set_view_scale(
        self, view: str, scale: Any
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a view's own scale; the sheet's is 1:1."""
        from .solidworks import drawing_layout as _dl
        from .solidworks import drawing_views as _dv

        try:
            name = _dv.view_name(view)
            ratio = _dl.scale_request(scale)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        raw = self._mock_layout_view("set_view_scale", name)
        if isinstance(raw, AdapterResult):
            return raw
        s1, s2 = ratio or (1.0, 1.0)
        old, new = raw["scale_decimal"], s1 / s2
        out = raw["outline_mm"]
        cx, cy = (out[0] + out[2]) / 2, (out[1] + out[3]) / 2
        hw, hh = (out[2] - out[0]) / 2 * new / old, (out[3] - out[1]) / 2 * new / old
        raw.update(
            scale_ratio=[s1, s2],
            scale_decimal=new,
            outline_mm=[
                round(cx - hw, 3),
                round(cy - hh, 3),
                round(cx + hw, 3),
                round(cy + hh, 3),
            ],
        )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                **_dv.describe(raw),
                "alignment": "free",
                "uses_sheet_scale": ratio is None,
            },
        )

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
        """Mock a surface finish symbol on an outer edge of the canned plate."""
        from .solidworks import drawing_dimensions as _dd
        from .solidworks import drawing_finish as _df
        from .solidworks import drawing_views as _dv

        try:
            name = _dv.view_name(view)
            point = _dv.point_mm(edge_point_mm, "edge_point_mm")
            request = _df.finish_request(
                roughness, roughness_min, machining, method, allowance, sampling_length
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        raw = self._mock_parent("add_surface_finish", name, None)
        if isinstance(raw, AdapterResult):
            return raw
        x, y = point[0], point[1]
        on_edge = (
            min(abs(x), abs(x - 60.0)) <= _dd.EDGE_TOLERANCE_MM and 0 <= y <= 40
        ) or (min(abs(y), abs(y - 40.0)) <= _dd.EDGE_TOLERANCE_MM and 0 <= x <= 60)
        if not on_edge:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=_dd.nothing_selected(point, raw["name"], None),
            )
        texts = {_df.FIELDS[k]: v for k, v in request["texts"].items()}
        made = _df.describe(raw["name"], request["code"], texts, (1,))
        symbols = self._mock_finishes.setdefault(raw["name"], [])
        symbols.append(made)
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={**made, "surface_finish_count": len(symbols)},
        )

    def _mock_revision_view(self) -> dict[str, Any]:
        rows = self._mock_revisions.get(self._mock_current_sheet)
        if rows is None:
            return {"revisions": [], "current": None, "count": 0, "table": False}
        return {
            "revisions": [dict(r) for r in rows],
            "current": rows[-1]["revision"] if rows else None,
            "count": len(rows),
            "table": True,
        }

    async def list_revisions(self) -> AdapterResult[dict[str, Any]]:
        """Mock the current sheet's revision table."""
        guard = self._mock_doc_error({"Drawing"}, "list_revisions")
        if guard is not None:
            return guard
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data=self._mock_revision_view()
        )

    async def add_revision(
        self,
        description: str,
        revision: str | None = None,
        date: str | None = None,
        approved: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock adding a revision row (A, B, ... when no letter is given)."""
        from .solidworks import drawing_revisions as _dr

        try:
            request = _dr.revision_request(description, revision, date, approved)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Drawing"}, "add_revision")
        if guard is not None:
            return guard
        created = self._mock_current_sheet not in self._mock_revisions
        rows = self._mock_revisions.setdefault(self._mock_current_sheet, [])
        letter = request["revision"]
        if letter and any(r["revision"].casefold() == letter.casefold() for r in rows):
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=_dr.already_used(letter)
            )
        rows.append(
            {
                "zone": None,
                "revision": letter or chr(ord("A") + len(rows)),
                "description": request["description"],
                "date": request["date"] or "12/5/2026",
                "approved": request["approved"],
            }
        )
        self._operation_count += 1
        view = self._mock_revision_view()
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={**view, "added": view["revisions"][-1], "table_created": created},
        )

    async def update_title_block(
        self, fields: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock writing title block fields as properties."""
        from .solidworks import drawing_sheet as _ds

        try:
            given = _ds.title_request(fields)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Drawing"}, "update_title_block")
        if guard is not None:
            return guard
        if "title" in given and not self._drawing_views:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="title is the model's Description, but the sheet has no view of a "
                "model: place a view first (create_drawing_view).",
            )
        written: dict[str, Any] = {}
        for field, value in given.items():
            owner, prop = _ds.TITLE_FIELDS[field]
            props = (
                self._mock_model_props if owner == "model" else self._mock_drawing_props
            )
            props[prop] = value
            written[field] = {"property": prop, "on": owner, "value": value}
        notes = self._mock_sheet_notes()
        for field, entry in written.items():
            entry["shown"] = _ds.shown_in(field, notes)
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "fields": written,
                "model_changed": "plate" if "title" in given else None,
                "not_shown": [f for f, e in written.items() if not e["shown"]],
            },
        )

    async def analyze_drawing_annotations(self) -> AdapterResult[dict[str, Any]]:
        """Mock listing the notes on the sheet and the dimensions in each view."""
        from .solidworks import drawing_sheet as _ds

        guard = self._mock_doc_error({"Drawing"}, "analyze_drawing_annotations")
        if guard is not None:
            return guard
        items = [
            {
                "view": "Sheet1",
                "type": "note",
                "name": f"DetailItem{i + 1}",
                "text": text,
                "dangling": False,
                "sheet_format": False,
            }
            for i, text in enumerate(self._drawing_notes)
            if text is not None
        ]
        items += [
            {
                "view": "Sheet1",
                "type": "note",
                "name": f"Format{i + 1}",
                "text": text,
                "dangling": False,
                "sheet_format": True,
            }
            for i, (_, text) in enumerate(self._mock_sheet_notes())
        ]
        for view in self._drawing_views:
            items += [
                {
                    "view": view,
                    "type": "dimension",
                    "name": d["name"].split("@")[0],
                    "text": None,
                    "dangling": False,
                    "sheet_format": False,
                }
                for d in self._drawing_dims.get(view, [])
            ]
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data=_ds.summarize_annotations(items)
        )

    # ---- annotation edits ------------------------------------------------------------

    def _mock_annotation_rows(self) -> list[dict[str, Any]]:
        """The mock drawing's notes and dimensions, as the real lookup finds them."""
        found = [
            {"view": "Sheet1", "name": f"DetailItem{i + 1}", "type": "note", "kind": 6}
            for i, text in enumerate(self._drawing_notes)
            if text is not None
        ]
        for view in self._drawing_views:
            found += [
                {
                    "view": view,
                    "name": d["name"].split("@")[0],
                    "type": "dimension",
                    "kind": 4,
                }
                for d in self._drawing_dims.get(view, [])
            ]
        return found

    def _mock_annotation_reply(self, row: dict[str, Any]) -> dict[str, Any]:
        from .solidworks.drawing_annotations import DIMENSION_TEXT

        state = self._mock_annotation_edits.get((row["view"], row["name"]), {})
        reply = {
            "view": row["view"],
            "name": row["name"],
            "type": row["type"],
            "position_mm": state.get("position_mm"),
        }
        if row["kind"] == 6:
            reply["text"] = self._drawing_notes[int(row["name"][10:]) - 1]
        else:
            reply["dimension_text"] = {
                part: state.get(part, "") for part in DIMENSION_TEXT
            }
        return reply

    async def edit_drawing_annotation(
        self,
        name: str,
        view: str | None = None,
        text: str | None = None,
        position_mm: list[float] | None = None,
        dimension_text: dict[str, Any] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock editing a note's text, a dimension's text parts, or a position."""
        from .solidworks import drawing_annotations as _da

        try:
            request = _da.edit_request(name, view, text, position_mm, dimension_text)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Drawing"}, "edit_drawing_annotation")
        if guard is not None:
            return guard
        try:
            row = _da.find(
                self._mock_annotation_rows(), request["name"], request["view"]
            )
            if request["text"] is not None and row["kind"] != 6:
                raise ValueError(f"{row['name']} is a dimension: text edits a note.")
            if request["dimension_text"] and row["kind"] != 4:
                raise ValueError(
                    f"{row['name']} is a note: prefix, suffix and callouts are a "
                    "dimension's."
                )
        except (LookupError, ValueError) as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        state = self._mock_annotation_edits.setdefault((row["view"], row["name"]), {})
        if request["text"] is not None:
            self._drawing_notes[int(row["name"][10:]) - 1] = request["text"]
        old = state.get("position_mm")
        if request["position_mm"] is not None:
            state["position_mm"] = request["position_mm"]
        state.update(request["dimension_text"])
        self._operation_count += 1
        reply = self._mock_annotation_reply(row)
        if request["position_mm"] is not None:
            reply.update(old_position_mm=old, new_position_mm=reply["position_mm"])
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=reply)

    async def delete_drawing_annotation(
        self, name: str, view: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock deleting a note or a dimension."""
        from .solidworks import drawing_annotations as _da

        guard = self._mock_doc_error({"Drawing"}, "delete_drawing_annotation")
        if guard is not None:
            return guard
        try:
            row = _da.find(
                self._mock_annotation_rows(), _da._name(name, "name"), view or None
            )
        except (LookupError, ValueError) as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if row["kind"] == 6:
            self._drawing_notes[int(row["name"][10:]) - 1] = None
        else:
            self._drawing_dims[row["view"]] = [
                d
                for d in self._drawing_dims[row["view"]]
                if d["name"].split("@")[0] != row["name"]
            ]
        self._mock_annotation_edits.pop((row["view"], row["name"]), None)
        left = self._mock_annotation_rows()
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "deleted": _da.describe(row),
                "count": len(left),
                "annotations": [_da.describe(r) for r in left],
            },
        )

    async def set_drawing_view_exploded(
        self, view: str, exploded: bool
    ) -> AdapterResult[dict[str, Any]]:
        """Mock showing a drawing view exploded (any view of the mock can)."""
        from .solidworks import drawing_views as _dv

        guard = self._mock_doc_error({"Drawing"}, "set_drawing_view_exploded")
        if guard is not None:
            return guard
        if not isinstance(exploded, bool):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="exploded must be true (explode) or false (collapse).",
            )
        match = next(
            (v for v in self._drawing_views if v.casefold() == str(view).casefold()),
            None,
        )
        if match is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=_dv.unknown_view(str(view), self._drawing_views),
            )
        if exploded:
            self._mock_exploded_views.add(match)
        else:
            self._mock_exploded_views.discard(match)
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "view": match,
                "exploded": exploded,
                "scale": None,
                "outline_mm": None,
                "outline_before_mm": None,
            },
        )

    # ---- completeness (add-drawing-details, phase D) -------------------------------

    async def validate_drawing_completeness(self) -> AdapterResult[dict[str, Any]]:
        """Mock the completeness check over the mock's views, dimensions and title."""
        from .solidworks import drawing_inspect as _di
        from .solidworks import drawing_sheet as _ds
        from .solidworks import drawing_views as _dv

        guard = self._mock_doc_error({"Drawing"}, "validate_drawing_completeness")
        if guard is not None:
            return guard
        views = []
        for name in self._drawing_views:
            raw = self._mock_view(name)
            views.append({**_dv.describe(raw), "box": _dv.shrink(raw["outline_mm"])})
        dims = [d for n in self._drawing_views for d in self._drawing_dims.get(n, [])]
        sheet = _ds.describe_sheet(self._mock_sheet_props, self._mock_sheet_template)
        notes = self._mock_sheet_notes()
        model_dims = (
            [
                {"name": n, "value": v, "units": "mm"}
                for n, v in self._dimensions.items()
            ]
            if self._drawing_views
            else []
        )
        found = _di.findings(views, dims, sheet, notes, model_dims)
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=_di.report(
                found,
                {
                    "views": len(views),
                    "dimensions": len(dims),
                    "title_fields": len(notes),
                    "model_dimensions": len(model_dims),
                },
            ),
        )

    # ---- sketch edits (add-sketch-edits) -------------------------------------------

    def _mock_new_line(self, ends: list[float]) -> str:
        # Lines made by an edit are numbered on their own, so they never clash
        # with add_line's random four-digit IDs.
        self._mock_edit_lines = getattr(self, "_mock_edit_lines", 0) + 1
        name = f"Line_e{self._mock_edit_lines}"
        self._mock_lines[name] = [float(v) for v in ends]
        self._sketch_entity_ids.add(name)
        self._mark_modified()
        return name

    def _mock_sketch_reply(
        self, before: set[str], extra: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        from .solidworks import sketch_edits as _se

        segments = []
        for name, (x1, y1, x2, y2) in self._mock_lines.items():
            length = ((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5 / 1000.0
            seg = _se.segment(
                0, length, [[x1 / 1000, y1 / 1000], [x2 / 1000, y2 / 1000]]
            )
            segments.append({"id": name, **seg})
        arcs = self._mock_arcs
        for name, (length_mm, (x1, y1, x2, y2)) in arcs.items():
            seg = _se.segment(
                1, length_mm / 1000.0, [[x1 / 1000, y1 / 1000], [x2 / 1000, y2 / 1000]]
            )
            segments.append({"id": name, **seg})
        now = set(self._mock_lines) | set(arcs)
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                **extra,
                "segments": segments,
                "added": sorted(now - before),
                "removed": sorted(before - now),
            },
        )

    def _mock_corner(
        self, first: str, second: str, cut_first: Any, cut_second: Any
    ) -> tuple[list[float], list[float], float] | None:
        """Cut two lines back from the corner they share; the new ends and the angle.

        ``cut_first`` and ``cut_second`` map the corner angle (radians) to how
        far each line is cut back. None when they share no corner or a cut
        does not fit.
        """
        import math

        a, b = self._mock_lines[first], self._mock_lines[second]
        ends_a = [(a[0], a[1]), (a[2], a[3])]
        ends_b = [(b[0], b[1]), (b[2], b[3])]
        shared = [
            (i, j)
            for i, pa in enumerate(ends_a)
            for j, pb in enumerate(ends_b)
            if math.dist(pa, pb) < 1e-6
        ]
        if not shared:
            return None
        i, j = shared[0]
        corner = ends_a[i]
        far_a, far_b = ends_a[1 - i], ends_b[1 - j]
        len_a, len_b = math.dist(corner, far_a), math.dist(corner, far_b)
        ua = ((far_a[0] - corner[0]) / len_a, (far_a[1] - corner[1]) / len_a)
        ub = ((far_b[0] - corner[0]) / len_b, (far_b[1] - corner[1]) / len_b)
        angle = math.acos(max(-1.0, min(1.0, ua[0] * ub[0] + ua[1] * ub[1])))
        da, db = cut_first(angle), cut_second(angle)
        if not (0 < da < len_a and 0 < db < len_b):
            return None
        pa = [corner[0] + ua[0] * da, corner[1] + ua[1] * da]
        pb = [corner[0] + ub[0] * db, corner[1] + ub[1] * db]
        self._mock_lines[first] = [*pa, *far_a] if i == 0 else [*far_a, *pa]
        self._mock_lines[second] = [*pb, *far_b] if j == 0 else [*far_b, *pb]
        return pa, pb, angle

    async def sketch_fillet(
        self, entity: str, other: str, radius_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a fillet between two lines sharing a corner."""
        import math

        from .solidworks import sketch_edits as _se
        from .solidworks.part_features import positive

        try:
            target, second = _se.entity_id(entity), _se.entity_id(other, "other")
            radius = positive(radius_mm, "radius_mm")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_sketch_guard([target, second])
        if guard is not None:
            return guard
        before = set(self._mock_lines) | set(self._mock_arcs)
        done = self._mock_corner(
            target,
            second,
            lambda t: radius / math.tan(t / 2),
            lambda t: radius / math.tan(t / 2),
        )
        if done is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=_se.unchanged("fillet")
            )
        pa, pb, angle = done
        name = f"Arc_e{len(self._mock_arcs) + 1}"
        self._mock_arcs[name] = (radius * (math.pi - angle), [*pa, *pb])
        self._sketch_entity_ids.add(name)
        self._mark_modified()
        return self._mock_sketch_reply(
            before, {"entity": target, "other": second, "radius_mm": radius}
        )

    async def sketch_chamfer(
        self,
        entity: str,
        other: str,
        distance_mm: float,
        angle_deg: float | None = None,
        distance2_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a chamfer between two lines sharing a square corner."""
        import math

        from .solidworks import sketch_edits as _se

        try:
            target, second = _se.entity_id(entity), _se.entity_id(other, "other")
            kind, first, rest = _se.chamfer_request(
                distance_mm, angle_deg, distance2_mm
            )
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_sketch_guard([target, second])
        if guard is not None:
            return guard
        before = set(self._mock_lines) | set(self._mock_arcs)
        d1 = first * 1000.0
        d2 = rest * 1000.0 if kind else d1 * math.tan(rest)
        done = self._mock_corner(target, second, lambda t: d1, lambda t: d2)
        if done is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=_se.unchanged("chamfer")
            )
        self._mock_new_line([*done[0], *done[1]])
        return self._mock_sketch_reply(
            before,
            {
                "entity": target,
                "other": second,
                "distance_mm": d1,
                "angle_deg": None if kind else round(math.degrees(rest), 6),
                "distance2_mm": d2 if kind else None,
            },
        )

    async def sketch_split(
        self, entity: str, point_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock splitting a line at a point on it."""
        from .solidworks import sketch_edits as _se

        try:
            target = _se.entity_id(entity)
            point = _se.sketch_point(point_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_sketch_guard([target])
        if guard is not None:
            return guard
        before = set(self._mock_lines) | set(self._mock_arcs)
        x1, y1, x2, y2 = self._mock_lines[target]
        dx, dy = x2 - x1, y2 - y1
        t = ((point[0] - x1) * dx + (point[1] - y1) * dy) / (dx * dx + dy * dy)
        off = (
            abs((point[0] - x1) * dy - (point[1] - y1) * dx)
            / (dx * dx + dy * dy) ** 0.5
        )
        if not 0 < t < 1 or off > _se.TOLERANCE_MM:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=_se.unchanged("split")
            )
        x, y = x1 + t * dx, y1 + t * dy
        self._mock_lines[target] = [x1, y1, x, y]
        self._mock_new_line([x, y, x2, y2])
        return self._mock_sketch_reply(before, {"entity": target, "point_mm": point})

    def _mock_sketch_guard(
        self, names: list[str]
    ) -> AdapterResult[dict[str, Any]] | None:
        from .solidworks import sketch_edits as _se

        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active sketch: open one with create_sketch.",
            )
        for name in names:
            if name not in self._mock_lines:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=_se.unknown_entity(name, sorted(self._mock_lines)),
                )
        return None

    @staticmethod
    def _mock_cross(a: list[float], b: list[float]) -> tuple[float, float] | None:
        """Where the lines through ``a`` and ``b`` meet, as parameters on each."""
        ax, ay, bx, by = a[0], a[1], a[2] - a[0], a[3] - a[1]
        cx, cy, dx, dy = b[0], b[1], b[2] - b[0], b[3] - b[1]
        den = bx * dy - by * dx
        if abs(den) < 1e-12:
            return None
        t = ((cx - ax) * dy - (cy - ay) * dx) / den
        u = ((cx - ax) * by - (cy - ay) * bx) / den
        return t, u

    async def sketch_trim(
        self,
        entity: str,
        point_mm: list[float],
        mode: str = "closest",
        other: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock trimming lines: to the nearest crossings, or to a corner."""
        from .solidworks import sketch_edits as _se

        try:
            target = _se.entity_id(entity)
            point = _se.sketch_point(point_mm)
            how = _se.trim_mode(mode)
            names = [target]
            if how == "corner":
                names.append(_se.entity_id(other, "other"))
            elif other is not None:
                raise ValueError("other goes with mode 'corner' only.")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_sketch_guard(names)
        if guard is not None:
            return guard
        before = set(self._mock_lines)
        line = self._mock_lines[target]
        if how == "corner":
            meet = self._mock_cross(line, self._mock_lines[names[1]])
            if meet is None:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR, error=_se.unchanged("trim")
                )
            x = line[0] + meet[0] * (line[2] - line[0])
            y = line[1] + meet[0] * (line[3] - line[1])
            for name in names:
                seg = self._mock_lines[name]
                near_start = (seg[0] - x) ** 2 + (seg[1] - y) ** 2 < (
                    seg[2] - x
                ) ** 2 + (seg[3] - y) ** 2
                self._mock_lines[name] = (
                    [x, y, seg[2], seg[3]] if near_start else [seg[0], seg[1], x, y]
                )
            return self._mock_sketch_reply(before, {"entity": target, "mode": how})
        dx, dy = line[2] - line[0], line[3] - line[1]
        tp = ((point[0] - line[0]) * dx + (point[1] - line[1]) * dy) / (
            dx * dx + dy * dy
        )
        cuts = sorted(
            hit[0]
            for name, seg in self._mock_lines.items()
            if name != target
            and (hit := self._mock_cross(line, seg)) is not None
            and 0 < hit[0] < 1
            and 0 <= hit[1] <= 1
        )
        low = max([t for t in cuts if t < tp], default=0.0)
        high = min([t for t in cuts if t > tp], default=1.0)
        pieces = [
            [line[0] + a * dx, line[1] + a * dy, line[0] + b * dx, line[1] + b * dy]
            for a, b in ((0.0, low), (high, 1.0))
            if b - a > 1e-9
        ]
        if pieces:
            self._mock_lines[target] = pieces[0]
            for piece in pieces[1:]:
                self._mock_new_line(piece)
        else:
            del self._mock_lines[target]
        return self._mock_sketch_reply(before, {"entity": target, "mode": how})

    async def sketch_extend(
        self, entity: str, point_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock extending a line from its end nearest the point to the next line."""
        from .solidworks import sketch_edits as _se

        try:
            target = _se.entity_id(entity)
            point = _se.sketch_point(point_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_sketch_guard([target])
        if guard is not None:
            return guard
        before = set(self._mock_lines)
        line = self._mock_lines[target]
        from_end = (point[0] - line[2]) ** 2 + (point[1] - line[3]) ** 2 <= (
            point[0] - line[0]
        ) ** 2 + (point[1] - line[1]) ** 2
        hits = [
            hit[0]
            for name, seg in self._mock_lines.items()
            if name != target
            and (hit := self._mock_cross(line, seg)) is not None
            and 0 <= hit[1] <= 1
            and (hit[0] > 1 if from_end else hit[0] < 0)
        ]
        if not hits:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=_se.unchanged("extend")
            )
        t = min(hits) if from_end else max(hits)
        x = line[0] + t * (line[2] - line[0])
        y = line[1] + t * (line[3] - line[1])
        self._mock_lines[target] = (
            [line[0], line[1], x, y] if from_end else [x, y, line[2], line[3]]
        )
        return self._mock_sketch_reply(before, {"entity": target})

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
        """Mock text in the open sketch: 3.175 mm Century Gothic unless set."""
        from .solidworks import sketch_text as _st

        try:
            request = _st.text_request(text, x, y, height, font, bold, italic)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active sketch: open one with create_sketch.",
            )
        fmt = {"height_mm": 3.175, "font": "Century Gothic", "bold": False}
        fmt = {**fmt, "italic": False, **request["format"]}
        made = _st.describe(
            request["text"],
            [v / 1000.0 for v in request["point_mm"]],
            {**fmt, "height": fmt["height_mm"] / 1000.0},
            [None] * (4 * len(request["text"].replace(" ", ""))),
        )
        self._mock_texts.append(made)
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=made)

    async def add_arc_3_point(
        self, start_mm: list[float], end_mm: list[float], through_mm: list[float]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a 3-point arc: the hand geometry, registered as an arc."""
        from .solidworks import sketch_arcs as _sa

        try:
            arc = _sa.arc_through(start_mm, end_mm, through_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if not self._current_sketch:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active sketch: open one with create_sketch.",
            )
        arc_id = f"Arc{len(self._sketch_entity_ids) + 1}"
        self._sketch_entity_ids.add(arc_id)
        self._mark_modified()
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"id": arc_id, **arc}
        )

    async def sketch_intersection_curve(
        self, face_points_mm: list[list[float]]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: each face adds a 40 mm line where the sketch plane cuts it."""
        from .solidworks import sketch_intersect as _si

        try:
            points = _si.faces_request(face_points_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_sketch_guard([])
        if guard is not None:
            return guard
        before = set(self._mock_lines)
        for point in points:
            self._mock_new_line([point[1], -20.0, point[1], 20.0])
        return self._mock_sketch_reply(before, {"faces": len(points)})

    async def sketch_convert_entities(
        self,
        face_point_mm: list[float] | None = None,
        edge_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock converting the canned block's 60 x 40 face, or a 10 mm line per edge."""
        from .solidworks import sketch_edits as _se

        try:
            request = _se.convert_request(face_point_mm, edge_points_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_sketch_guard([])
        if guard is not None:
            return guard
        before = set(self._mock_lines)
        if "face" in request:
            wanted = [[0, 0, 60, 0], [60, 0, 60, 40], [60, 40, 0, 40], [0, 40, 0, 0]]
        else:
            wanted = [[p[0] - 5, p[1], p[0] + 5, p[1]] for p in request["edges"]]
        have = {
            tuple(sorted([tuple(v[:2]), tuple(v[2:])]))
            for v in self._mock_lines.values()
        }
        skipped = 0
        for ends in wanted:
            key = tuple(
                sorted([tuple(map(float, ends[:2])), tuple(map(float, ends[2:]))])
            )
            if key in have:
                skipped += 1
                continue
            self._mock_new_line(ends)
        if skipped == len(wanted):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="Convert entities added nothing new to the sketch (every edge is "
                "already there).",
            )
        return self._mock_sketch_reply(
            before,
            {
                "converted": "face" if "face" in request else "edge",
                "skipped_duplicates": skipped,
            },
        )

    async def list_drawing_views(self) -> AdapterResult[list[str]]:
        """Mock listing the views on the active drawing.

        Returns:
            AdapterResult[list[str]]: The result produced by the operation.
        """
        await asyncio.sleep(self._delays["model_operation"] / 2)
        self._operation_count += 1

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=list(self._drawing_views),
            execution_time=self._delays["model_operation"] / 2,
        )

    async def auto_center_marks(
        self,
        view_name: str,
        mark_holes: bool = True,
        mark_fillets: bool = False,
        mark_slots: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock auto-inserting centre marks on a drawing view.

        The mock has no geometry, so it cannot know how many circular
        features a view holds - it mirrors the live adapter's refusals (not
        a drawing, no feature type selected, unknown view) and, on a valid
        request, records a nominal centre-mark increase per view so
        before/after deltas stay monotonic across calls.

        Args:
            view_name (str): Name of a view on the active drawing.
            mark_holes (bool): Mark holes / bores.
            mark_fillets (bool): Mark fillets.
            mark_slots (bool): Mark slots.

        Returns:
            AdapterResult[dict[str, Any]]: The view, the feature types acted
            on, and before/after centre-mark counts, or an error.
        """
        await asyncio.sleep(self._delays["model_operation"] / 2)

        model = self._current_model
        if model is None or getattr(model, "type", None) != "Drawing":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="auto_center_marks requires an active drawing document",
            )
        if not (mark_holes or mark_fillets or mark_slots):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "Select at least one feature type: mark_holes, "
                    "mark_fillets or mark_slots."
                ),
            )
        if view_name not in self._drawing_views:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"No view named {view_name!r} on the active drawing. "
                    f"Views: {', '.join(self._drawing_views) or 'none'}"
                ),
            )

        self._operation_count += 1
        before = self._center_marks.get(view_name, 0)
        # Nominal: two marks per selected feature type, added once.
        added = 0 if before else 2 * sum((mark_holes, mark_fillets, mark_slots))
        after = before + added
        self._center_marks[view_name] = after

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "view": view_name,
                "feature_types": [
                    label
                    for label, on in (
                        ("holes", mark_holes),
                        ("fillets", mark_fillets),
                        ("slots", mark_slots),
                    )
                    if on
                ],
                "center_marks_before": before,
                "center_marks_after": after,
                "center_marks_added": added,
            },
            execution_time=self._delays["model_operation"] / 2,
        )

    async def save_body_as_part(
        self, body_name: str, file_path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock extracting a solid body from the active part to a new file.

        The mock has no bodies, so it cannot validate ``body_name`` against
        real geometry - it mirrors the live adapter's other refusals (no
        model, not a part, blank arguments, missing parent directory) and, on
        a valid request, writes an empty placeholder file so callers and
        tests can observe the side effect.

        Args:
            body_name (str): Name of a solid body in the active part.
            file_path (str): Absolute path for the new ``.sldprt``.

        Returns:
            AdapterResult[dict[str, Any]]: The body, the written path, and a
            single-element body list, or an error.
        """
        import os as _os

        await asyncio.sleep(self._delays["model_operation"])

        model = self._current_model
        if model is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if getattr(model, "type", None) != "Part":
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="save_body_as_part requires an active part document",
            )
        if not str(body_name or "").strip():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="body_name is required"
            )
        target = str(file_path or "").strip()
        if not target:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="file_path is required"
            )
        target = _os.path.abspath(target)
        parent = _os.path.dirname(target)
        if not _os.path.isdir(parent):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Parent directory does not exist: {parent}",
            )

        with open(target, "w", encoding="utf-8"):
            pass
        self._operation_count += 1

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "body": body_name,
                "file_path": target,
                "feature": f"Save Bodies{self._operation_count}",
                "solid_bodies": [body_name],
            },
            execution_time=self._delays["model_operation"],
        )

    async def check_interference(
        self, params: Any = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock checking the active assembly for interfering components.

        Args:
            params (Any): Optional settings; ``coincident``, ``components``.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        await asyncio.sleep(self._delays["model_operation"])
        options = params if isinstance(params, dict) else {}

        if (
            len(self._components) >= 2
            and self._mates
            and (options.get("coincident") or options.get("mock_blocks"))
        ):
            from .solidworks.clearance import mock_interference

            return mock_interference(self, options)

        if len(self._components) < 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "Interference detection needs at least two components; the "
                    f"assembly has {len(self._components)}."
                ),
            )

        from .solidworks.component_mass import pick

        wanted = options.get("components") or []
        try:
            scope = pick(list(self._components), wanted)
        except LookupError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))

        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                # The real adapter gets this from SolidWorks' interference
                # engine. The mock has no geometry, so it cannot know whether
                # anything overlaps and says so rather than reporting a clean
                # assembly it never checked - a mock that always answered
                # False would make this tool useless wherever mock mode runs.
                "interference_found": None,
                "interference_count": None,
                "interferences": [],
                "between_components": None,
                "within_one_component": None,
                "below_min_volume": 0,
                "coincident_treated_as_interference": bool(
                    options.get("coincident", False)
                ),
                "scope": sorted(scope) if wanted else "whole assembly",
                "tolerance_applied": None,
            },
            execution_time=self._delays["model_operation"],
        )

    # Feature Editing
    async def delete_feature(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Mock deleting a named feature from the active model.

        Args:
            name (str): Feature or sketch name.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        await asyncio.sleep(self._delays["model_operation"])

        # _features is keyed by an internal id, so resolve by feature name.
        before = [f.name for f in self._features.values()]
        key = next((k for k, f in self._features.items() if f.name == name), None)
        if key is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Feature not found: {name}. "
                    f"Available: {', '.join(before) or 'none'}"
                ),
            )

        del self._features[key]
        self._mark_modified()
        self._suppressed_features.discard(name)
        self._operation_count += 1
        after = [f.name for f in self._features.values()]

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "deleted": name,
                "removed_features": [n for n in before if n not in after],
                "features_before": len(before),
                "features_after": len(after),
            },
            execution_time=self._delays["model_operation"],
        )

    async def suppress_feature(
        self, name: str, suppress: bool = True
    ) -> AdapterResult[dict[str, Any]]:
        """Mock suppressing or unsuppressing a named feature.

        Args:
            name (str): Feature name.
            suppress (bool): True to suppress, False to unsuppress.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        await asyncio.sleep(self._delays["model_operation"])

        known = any(f.name == name for f in self._features.values())
        if not known:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Feature not found: {name}"
            )

        was = name in self._suppressed_features
        if was != suppress:
            self._mark_modified()
        if suppress:
            self._suppressed_features.add(name)
        else:
            self._suppressed_features.discard(name)
        self._operation_count += 1

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": name,
                "requested": suppress,
                "suppressed": bool(suppress),
                "was_suppressed": was,
            },
            execution_time=self._delays["model_operation"],
        )

    async def rename_feature(
        self, old_name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock renaming a named feature in the active model.

        Mirrors the real adapter: an empty target name, an unknown feature, or
        a target name already in use are all errors; renaming to the current
        name is a no-op success.

        Args:
            old_name (str): Current feature name.
            new_name (str): New feature name.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        await asyncio.sleep(self._delays["model_operation"])

        new = new_name.split("@", 1)[0].strip()
        if not new:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="new_name must not be empty"
            )

        key = next((k for k, f in self._features.items() if f.name == old_name), None)
        if key is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Feature not found: {old_name}",
            )
        if new == old_name:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={
                    "renamed": False,
                    "old_name": old_name,
                    "new_name": new,
                    "reason": "old and new names are the same",
                },
                execution_time=self._delays["model_operation"],
            )
        if any(f.name == new for f in self._features.values()):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Cannot rename to '{new}': a feature with that name already exists"
                ),
            )

        self._features[key].name = new
        self._mark_modified()
        if old_name in self._suppressed_features:
            self._suppressed_features.discard(old_name)
            self._suppressed_features.add(new)
        self._operation_count += 1

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"renamed": True, "old_name": old_name, "new_name": new},
            execution_time=self._delays["model_operation"],
        )

    async def undo(self, count: int = 1) -> AdapterResult[dict[str, Any]]:
        """Mock undoing the last operations in the active model.

        Removes the most recently added features, mirroring what an undo of
        feature-creation steps does to the tree. ``tree_changed`` is ``False``
        when there was nothing left to undo, which is what the real adapter
        reports too - SolidWorks accepts an undo on an empty stack quietly.

        Args:
            count (int): Number of steps to undo.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        await asyncio.sleep(self._delays["model_operation"])
        steps = max(1, int(count))

        keys = list(self._features)
        before = [self._features[k].name for k in keys]
        doomed = keys[-steps:] if steps <= len(keys) else list(keys)
        removed = [self._features[k].name for k in doomed]
        for key in doomed:
            self._suppressed_features.discard(self._features[key].name)
            del self._features[key]
            self._mark_modified()
        self._operation_count += 1
        after = [f.name for f in self._features.values()]

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "requested_steps": steps,
                "features_before": len(before),
                "features_after": len(after),
                "removed_features": removed,
                "tree_changed": before != after,
            },
            execution_time=self._delays["model_operation"],
        )

    async def list_references(
        self, document_path: str, all_levels: bool = False
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: the references seeded in ``_mock_references``."""
        import os

        from .solidworks import document_references as _dr

        try:
            path = _dr.checked_path(document_path)
            if not os.path.exists(path):
                raise ValueError(f"document_path {path} does not exist.")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        raw = [
            v
            for ref in self._mock_references.get(path, [])
            for v in (os.path.splitext(os.path.basename(ref))[0], ref)
        ]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"document": path, **_dr.describe(raw, document=path)},
        )

    async def replace_references(
        self,
        document_path: str,
        replacements: list[dict[str, str]] | None = None,
        folder_map: dict[str, str] | None = None,
        all_levels: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Use the same preflight and readback on the mock reference graph."""
        import os

        from .solidworks import document_references as dr

        def dependencies(doc: str) -> list[str]:
            return [
                v
                for path in self._mock_references.get(doc, [])
                for v in (os.path.splitext(os.path.basename(path))[0], path)
            ]

        def replace(doc: str, old: str, new: str) -> bool:
            self._mock_references[doc] = [
                new if dr.same(path, old) else path
                for path in self._mock_references[doc]
            ]
            return True

        try:
            data = dr.batch_replace(
                document_path,
                replacements,
                folder_map,
                all_levels,
                {os.path.normcase(m.path) for m in self._models.values()},
                dependencies,
                replace,
            )
        except (ValueError, RuntimeError) as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    async def save_assembly_references(
        self, file_path: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Clear modified flags on the active assembly and loaded dependencies."""
        model = self._current_model
        if (
            not model
            or model.type != "Assembly"
            or not (target := file_path or model.path)
        ):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="save_references requires an active assembly and a path for its first save.",
            )
        saved = [target]
        pending = [model.path]
        seen = set()
        while pending:
            path = pending.pop()
            if path in seen:
                continue
            seen.add(path)
            pending.extend(self._mock_references.get(path, []))
            doc = self._models.get(path)
            if doc and doc.properties and doc.properties.get("modified"):
                doc.properties["modified"] = False
                if doc is not model:
                    saved.append(path)
        if file_path:
            self._mock_references[target] = list(
                self._mock_references.get(model.path, [])
            )
            self._models.pop(model.path, None)
            model.path = target
            self._models[target] = model
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"file_path": target, "saved_documents": saved, "warnings": 0},
        )

    async def replace_reference(
        self, document_path: str, old_reference: str, new_reference: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock repointing a seeded reference."""
        from .solidworks import document_references as _dr

        try:
            request = _dr.replace_request(document_path, old_reference, new_reference)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        refs = self._mock_references.setdefault(request["document"], [])
        index = next(
            (i for i, r in enumerate(refs) if _dr.same(r, request["old"])), None
        )
        if index is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{request['document']} does not reference {request['old']}; "
                f"it references: {', '.join(refs) or 'nothing'}.",
            )
        refs[index] = request["new"]
        listed = await self.list_references(request["document"])
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                **(listed.data or {}),
                "replaced": request["old"],
                "with": request["new"],
            },
        )

    async def import_dxf(
        self, file_path: str, unit: str = "mm", save_as: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a DXF import: a 60 x 40 mm rectangle and a circle in a part sketch."""
        from .solidworks import dxf_import as _dx

        try:
            request = _dx.dxf_request(file_path, unit, save_as)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if not os.path.isfile(request["path"]):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"No file to import at {request['path']!r}.",
            )
        created = await self.create_part(
            name=os.path.splitext(os.path.basename(request["path"]))[0]
        )
        scale = {"mm": 1.0, "cm": 10.0, "m": 1000.0, "in": 25.4, "ft": 304.8}[
            request["unit"]
        ]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "title": getattr(created.data, "name", None),
                "format": request["format"],
                "unit": request["unit"],
                "sketch": "Model",
                "replaced_part": None,
                "saved_as": request["save_as"],
                "segments": {"line": 4, "arc": 1},
                "segment_count": 5,
                "size_mm": [round(60.0 * scale, 4), round(40.0 * scale, 4)],
                "selected": True,
            },
        )

    async def validate_export(
        self,
        file_path: str,
        expected: dict[str, Any] | None = None,
        volume_tolerance_pct: float = 0.5,
    ) -> AdapterResult[dict[str, Any]]:
        """Compare exported geometry with expected measurements or the active model."""
        from .solidworks import model_import as mi

        if expected is None and not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No active model. Supply expected measurements.",
            )
        try:
            if file_path.lower().endswith(".stl"):
                found = mi.read_stl(file_path)
            else:
                mi.checked_paths(file_path, None)
                if os.path.abspath(file_path) not in getattr(
                    self, "_exported_paths", set()
                ):
                    mi.import_request(file_path, None)
                found = self._mock_import_geometry(file_path, None)
            reference = expected or self._mock_imported.get(
                self._mock_doc_key(), {"solid_bodies": 1, "volume_mm3": 24000.0}
            )
            data = mi.compare(file_path, found, reference, volume_tolerance_pct)
        except (ValueError, OSError, RuntimeError) as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    def _mock_import_geometry(
        self, path: str, bodies: list[str | int] | None
    ) -> dict[str, Any]:
        from .solidworks.import_diagnostics import diagnostics, keep_indices

        volumes = self._mock_neutral_files.get(path, {"Body1": 24000.0})
        names = list(volumes)
        if bodies is not None:
            keep = keep_indices(names, bodies)
            names = [name for i, name in enumerate(names) if i in keep]
        solids = [volumes[n] for n in names if volumes[n] is not None]
        sheets = len(names) - len(solids)
        return {
            "solid_body_count": len(solids),
            "solid_bodies": len(solids),
            "surface_bodies": sheets,
            "volume_mm3": sum(solids),
            "body_names": names,
            **diagnostics(0, sheets),
        }

    async def import_model(
        self,
        file_path: str,
        save_as: str | None = None,
        bodies: list[str | int] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock importing a neutral file: the canned 60 x 40 x 10 mm block."""
        from .solidworks import model_import as _mi

        try:
            request = _mi.import_request(file_path, save_as)
            geometry = self._mock_import_geometry(request["path"], bodies)
        except (ValueError, FileNotFoundError) as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if request["save_as"] and not request["save_as"].casefold().endswith(".sldprt"):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=_mi.wrong_kind(request["save_as"], "part"),
            )
        created = await self.create_part(
            name=os.path.splitext(os.path.basename(request["path"]))[0]
        )
        self._mock_imported[self._mock_doc_key()] = geometry
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "document_type": "part",
                "format": request["format"],
                "title": getattr(created.data, "name", None),
                **geometry,
                "bounding_box_mm": [60.0, 40.0, 10.0],
                "saved_as": request["save_as"],
                "route": "LoadFile4",
            },
        )

    def _mock_explode(self, operation: str) -> dict[str, Any] | AdapterResult[Any]:
        guard = self._mock_doc_error({"Assembly"}, operation)
        if guard is not None:
            return guard
        return self._mock_explodes.setdefault(
            self._mock_doc_key(),
            {"views": {}, "current": {}, "exploded": False, "made": 0, "count": 0},
        )

    def _mock_explode_configs(self) -> tuple[str, list[str]]:
        """The active configuration and every configuration of the assembly."""
        tracked = self._mock_tracked_configs()
        if tracked is not None:
            return tracked["active"], list(tracked["names"])
        active = getattr(self._current_model, "configuration", None) or "Default"
        return active, [active]

    @staticmethod
    def _mock_views_of(state: dict[str, Any], config: str) -> list[str]:
        return [v for v, data in state["views"].items() if data["config"] == config]

    def _mock_steps(self, state: dict[str, Any]) -> list[dict[str, Any]]:
        """The current view's steps (an empty, unsaved list when there is none)."""
        view = state["current"].get(self._mock_explode_configs()[0])
        return state["views"][view]["steps"] if view else []

    def _mock_new_view(self, state: dict[str, Any]) -> str:
        active = self._mock_explode_configs()[0]
        state["count"] += 1
        name = f"Exploded View{state['count']}"
        state["views"][name] = {"config": active, "steps": []}
        state["current"][active] = name
        return name

    def _mock_explode_state(self, state: dict[str, Any]) -> dict[str, Any]:
        active, configs = self._mock_explode_configs()
        return {
            "steps": [dict(s) for s in self._mock_steps(state)],
            "exploded": state["exploded"],
            "configuration": active,
            "view": state["current"].get(active),
            "views": self._mock_views_of(state, active),
            "views_by_configuration": {
                c: self._mock_views_of(state, c) for c in configs
            },
        }

    def _mock_copies(
        self, operation: str, components: list[str], copies: int
    ) -> AdapterResult[dict[str, Any]]:
        """Add ``copies`` instances of each component; centres are not modelled."""
        from .solidworks import component_patterns as _cp

        guard = self._mock_doc_error({"Assembly"}, operation)
        if guard is not None:
            return guard
        try:
            seed = _cp.pick(list(self._components), components)
        except LookupError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        added = []
        for _ in range(copies * len(seed)):
            self._components.append(f"component-{len(self._components) + 1}")
            added.append(self._components[-1])
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": operation,
                "seed": seed,
                "added": dict.fromkeys(added),
                "components": dict.fromkeys(self._components),
            },
        )

    async def create_mold_cavity(
        self,
        mold_component: str,
        core_components: list[str],
        scale_percent: float = 0,
        scale_about: str = "centroid",
    ) -> AdapterResult[dict[str, Any]]:
        """Cut the cores into the mold part and report the feature and volumes in mm^3."""
        from .solidworks.component_patterns import pick
        from .solidworks.mold_cavity import cavity_request

        guard = self._mock_doc_error({"Assembly"}, "create_mold_cavity")
        if guard is not None:
            return guard
        try:
            mold, cores = cavity_request(
                mold_component, core_components, scale_percent, scale_about
            )
            mold, *cores = pick(self._components, [mold, *cores])
        except (ValueError, LookupError) as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        # Synthetic volumes assume disjoint, fully enclosed 1000 mm^3 cores.
        count, before = self._mold_state.get(mold, (0, 24000.0))
        factor = 1 + scale_percent / 100
        core_volume = 1000.0 * len(cores)
        if factor >= (before / core_volume) ** (1 / 3):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="No new Cavity feature appeared in the mock mold.",
            )
        removed = core_volume * factor**3
        after = before - removed
        self._mold_state[mold] = (count + 1, after)
        self._mark_modified()
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": f"Cavity{count + 1}",
                "mold_component": mold,
                "core_components": cores,
                "volume_before_mm3": before,
                "volume_after_mm3": after,
                "removed_mm3": removed,
            },
        )

    async def pattern_components_linear(
        self,
        components: list[str],
        edge_point_mm: list[float],
        count: int,
        spacing_mm: float,
        reverse: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a linear component pattern."""
        from .solidworks import component_patterns as _cp

        try:
            wanted = _cp.components_request(components)
            _cp.edge_point(edge_point_mm, "edge_point_mm")
            number = _cp.count_request(count)
            spacing = _cp.positive(spacing_mm, "spacing_mm")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        result = self._mock_copies("pattern_components_linear", wanted, number - 1)
        if result.data:
            result.data.update(count=number, spacing_mm=spacing)
        return result

    async def pattern_components_circular(
        self,
        components: list[str],
        axis_edge_point_mm: list[float],
        count: int,
        angle_deg: float = 360.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a circular component pattern."""
        from .solidworks import component_patterns as _cp

        try:
            wanted = _cp.components_request(components)
            _cp.edge_point(axis_edge_point_mm, "axis_edge_point_mm")
            number = _cp.count_request(count)
            angle = _cp.positive(angle_deg, "angle_deg", 360.0)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        result = self._mock_copies("pattern_components_circular", wanted, number - 1)
        if result.data:
            result.data.update(count=number, angle_deg=angle)
        return result

    async def mirror_components(
        self, components: list[str], plane: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock mirrored copies."""
        from .solidworks import component_patterns as _cp

        try:
            wanted = _cp.components_request(components)
            name = _cp.plane_name(plane)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        result = self._mock_copies("mirror_components", wanted, 1)
        if result.data:
            result.data["plane"] = name
        return result

    async def add_explode_step(
        self, components: list[str], axis: str, distance_mm: float
    ) -> AdapterResult[dict[str, Any]]:
        """Mock an explode step: the components move exactly as asked."""
        from .solidworks import exploded_views as _ev

        try:
            request = _ev.step_request(components, axis, distance_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        state = self._mock_explode("add_explode_step")
        if isinstance(state, AdapterResult):
            return state
        wanted = []
        for name in request["components"]:
            found = _ev.match_name(name, self._components)
            if found is None:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=_ev.unknown(
                        "component", name, self._components, "list_components"
                    ),
                )
            wanted.append(found)
        if state["current"].get(self._mock_explode_configs()[0]) is None:
            self._mock_new_view(state)
        state["made"] += 1
        move = _ev.expected_move(request["axis"], request["distance_mm"])
        self._mock_steps(state).append(
            {
                "name": f"Explode Step{state['made']}",
                "components": wanted,
                "distance_mm": request["distance_mm"],
                "move_mm": move,
            }
        )
        state["exploded"] = True
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                **self._mock_explode_state(state),
                "added": request,
                "moved_mm": {name: list(move) for name in wanted},
            },
        )

    async def list_explode_steps(self) -> AdapterResult[dict[str, Any]]:
        """Mock listing the explode steps."""
        state = self._mock_explode("list_explode_steps")
        if isinstance(state, AdapterResult):
            return state
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data=self._mock_explode_state(state)
        )

    async def delete_explode_step(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Mock deleting an explode step."""
        from .solidworks import exploded_views as _ev

        if not isinstance(name, str) or not name.strip():
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="name must be an explode step's name (list_explode_steps).",
            )
        state = self._mock_explode("delete_explode_step")
        if isinstance(state, AdapterResult):
            return state
        steps = self._mock_steps(state)
        names = [s["name"] for s in steps]
        found = _ev.match_name(name.strip(), names)
        if found is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=_ev.unknown(
                    "explode step", name.strip(), names, "list_explode_steps"
                ),
            )
        steps[:] = [s for s in steps if s["name"] != found]
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={**self._mock_explode_state(state), "deleted": found},
        )

    def _mock_states(
        self, operation: str
    ) -> tuple[str, list[str]] | AdapterResult[Any]:
        """The active configuration and its display states (the active one first)."""
        guard = self._mock_doc_error({"Part", "Assembly"}, operation)
        if guard is not None:
            return guard
        tracked = self._mock_tracked_configs()
        config = (
            tracked["active"]
            if tracked
            else getattr(self._current_model, "configuration", None) or "Default"
        )
        states = self._mock_display_states.setdefault(
            (self._mock_doc_key(), config), [f"<{config}>_Display State 1"]
        )
        return config, states

    def _mock_states_reply(
        self, config: str, states: list[str], **data: Any
    ) -> AdapterResult[dict[str, Any]]:
        from .solidworks import display_states as _ds

        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={**data, **_ds.listing(config, states)},
        )

    async def list_display_states(self) -> AdapterResult[dict[str, Any]]:
        """Mock listing the active configuration's display states."""
        got = self._mock_states("list_display_states")
        if isinstance(got, AdapterResult):
            return got
        return self._mock_states_reply(*got)

    async def add_display_state(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Mock adding a display state; it becomes the active one."""
        from .solidworks import display_states as _ds

        try:
            new = _ds.state_name(name)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        got = self._mock_states("add_display_state")
        if isinstance(got, AdapterResult):
            return got
        config, states = got
        if _ds.match_state(new, states) is not None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Display state {new!r} already exists; the configuration "
                f"has: {', '.join(states)}.",
            )
        states.insert(0, new)
        return self._mock_states_reply(config, states, name=new)

    async def rename_display_state(
        self, name: str, new_name: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock renaming a display state."""
        from .solidworks import display_states as _ds

        try:
            old = _ds.state_name(name)
            new = _ds.state_name(new_name, "new_name")
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        got = self._mock_states("rename_display_state")
        if isinstance(got, AdapterResult):
            return got
        config, states = got
        found = _ds.match_state(old, states)
        if found is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=_ds.unknown_state(old, states)
            )
        taken = _ds.match_state(new, states)
        if taken is not None and taken != found:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Display state {taken!r} already exists.",
            )
        states[states.index(found)] = new
        return self._mock_states_reply(config, states, name=new, previous_name=found)

    async def apply_display_state(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Mock applying a display state (it moves to the front)."""
        from .solidworks import display_states as _ds

        try:
            wanted = _ds.state_name(name)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        got = self._mock_states("apply_display_state")
        if isinstance(got, AdapterResult):
            return got
        config, states = got
        found = _ds.match_state(wanted, states)
        if found is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=_ds.unknown_state(wanted, states),
            )
        previous = states[0]
        states.remove(found)
        states.insert(0, found)
        return self._mock_states_reply(config, states, name=found, previous=previous)

    async def auto_explode(self) -> AdapterResult[dict[str, Any]]:
        """Mock an automatic explode: every component but the first moves 25 mm in z."""
        state = self._mock_explode("auto_explode")
        if isinstance(state, AdapterResult):
            return state
        if self._mock_steps(state):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="The assembly already has explode steps; delete them with "
                "delete_explode_step before auto_explode.",
            )
        if len(self._components) < 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="SOLIDWORKS did not explode the assembly (no step, or no "
                "component moved).",
            )
        if state["current"].get(self._mock_explode_configs()[0]) is None:
            self._mock_new_view(state)
        self._mock_steps(state).append(
            {
                "name": "Chain1",
                "components": list(self._components),
                "distance_mm": 0.0,
                "move_mm": [0.0, 0.0, 0.0],
            }
        )
        state["exploded"] = True
        moved = {
            name: [0.0, 0.0, 0.0 if i == 0 else 25.0]
            for i, name in enumerate(self._components)
        }
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                **self._mock_explode_state(state),
                "moved_mm": moved,
                "moved": list(self._components[1:]),
            },
        )

    async def set_exploded(
        self, exploded: bool, view: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock exploding or collapsing a view, switching configuration for it."""
        from .solidworks import exploded_views as _ev

        if not isinstance(exploded, bool):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="exploded must be true (explode) or false (collapse).",
            )
        try:
            wanted = _ev.view_request(view)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        state = self._mock_explode("set_exploded")
        if isinstance(state, AdapterResult):
            return state
        active = self._mock_explode_configs()[0]
        found = None
        if wanted is not None:
            every = list(state["views"])
            found = _ev.match_name(wanted, every)
            if found is None:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=_ev.unknown(
                        "exploded view", wanted, every, "list_explode_steps"
                    ),
                )
            owner = state["views"][found]["config"]
            if owner != active:
                tracked = self._mock_tracked_configs()
                if tracked is not None:
                    self._mock_set_active(tracked, owner)
                else:
                    self._current_model.configuration = owner
                active = owner
        views = self._mock_views_of(state, active)
        if not views:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="The assembly has no exploded view yet: add a step with "
                "add_explode_step.",
            )
        if exploded:
            state["current"][active] = found or state["current"].get(active) or views[0]
        state["exploded"] = exploded
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data=self._mock_explode_state(state)
        )

    async def add_exploded_view(self) -> AdapterResult[dict[str, Any]]:
        """Mock a new, empty exploded view in the active configuration, shown."""
        state = self._mock_explode("add_exploded_view")
        if isinstance(state, AdapterResult):
            return state
        added = self._mock_new_view(state)
        state["exploded"] = True
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={**self._mock_explode_state(state), "added": added},
        )

    def _mock_mate_view(self, mate: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": mate["name"],
            "type": mate["mate_type"],
            "alignment": mate["alignment"],
            "flipped": mate["flipped"],
            "components": list(mate["components"]),
            "distance_mm": mate["distance"],
            "angle_deg": mate["angle"],
            "limits": mate.get("limits"),
            "suppressed": False,
        }

    def _mate_scope(self, subassembly: str | None) -> Any:
        if subassembly is None:
            return self._mates, {}
        path = self._component_paths.get(subassembly, "")
        if not path.lower().endswith(".sldasm"):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Expected a saved subassembly for {subassembly!r}.",
            )
        return self._saved_mates.setdefault(path.casefold(), []), {
            "subassembly": subassembly,
            "mated_in": path,
        }

    def _mock_find_mate(
        self, operation: str, name: Any, mates: list[dict[str, Any]] | None = None
    ) -> dict[str, Any] | AdapterResult[dict[str, Any]]:
        from .solidworks import mates as _mt

        guard = self._mock_doc_error({"Assembly"}, operation)
        if guard is not None:
            return guard
        mates = self._mates if mates is None else mates
        wanted = name.casefold()
        found = next((m for m in mates if m["name"].casefold() == wanted), None)
        if found is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=_mt.unknown_mate(name, [m["name"] for m in mates]),
            )
        return found

    async def measure_clearance(
        self, component_a: str, component_b: str | list[str]
    ) -> AdapterResult[dict[str, Any]]:
        """Find the nearest component and the two closest points in mm."""
        from .solidworks.clearance import mock_measure

        return await mock_measure(self, component_a, component_b)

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
        from .solidworks.clearance import sweep

        return await sweep(
            self, name, start, end, steps, components, clearance_pairs, count_contact
        )

    async def list_mates(
        self, subassembly: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock listing the mates add_mate made."""
        guard = self._mock_doc_error({"Assembly"}, "list_mates")
        if guard is not None:
            return guard
        scope = self._mate_scope(subassembly)
        if isinstance(scope, AdapterResult):
            return scope
        source, details = scope
        mates = [self._mock_mate_view(m) for m in source]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={**details, "mates": mates, "count": len(mates)},
        )

    async def edit_mate(
        self,
        name: str,
        distance_mm: float | None = None,
        angle_deg: float | None = None,
        flip: bool = False,
        configurations: Any = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock changing a mate's distance or angle, or flipping it."""
        from .solidworks import configurations as _cf
        from .solidworks import mates as _mt

        try:
            wanted = _mt.mate_name(name)
            distance, angle, flipping = _mt.edit_request(distance_mm, angle_deg, flip)
            scope, asked = _mt.mate_scope(configurations, flipping)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        mate = self._mock_find_mate("edit_mate", wanted)
        if isinstance(mate, AdapterResult):
            return mate
        configs = self._mock_configs()
        try:
            targets = {
                "this": [configs["active"]],
                "all": [],
                "named": [],
            }[scope] or (
                _cf.resolve_names(asked, configs["names"]) if scope == "named" else []
            )
        except LookupError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        before = self._mock_mate_view(mate)
        for value, kind in ((distance, "distance"), (angle, "angle")):
            if value is not None and mate["mate_type"] != kind:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=_mt.wrong_kind(mate["name"], mate["mate_type"], kind),
                )
        if distance is not None:
            mate["distance"] = distance
        if angle is not None:
            mate["angle"] = angle
        if flipping and mate["mate_type"] in _mt.ALIGNMENT_FLIP:
            mate["alignment"] = (
                "aligned" if mate["alignment"] == "anti_aligned" else "anti_aligned"
            )
        elif flipping:
            mate["flipped"] = not mate["flipped"]
        self._operation_count += 1
        data: dict[str, Any] = {
            "mate": self._mock_mate_view(mate),
            "before": before,
            # The mock has no geometry to move (see add_mate).
            "moved_components": [],
            "scope": scope,
            "active": configs["active"],
        }
        value = distance if distance is not None else angle
        if value is not None and scope != "all":
            data["values"] = dict.fromkeys(targets, value)
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    async def delete_mate(
        self, name: str, subassembly: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock deleting a mate by name."""
        from .solidworks import mates as _mt

        try:
            wanted = _mt.mate_name(name)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        scope = self._mate_scope(subassembly)
        if isinstance(scope, AdapterResult):
            return scope
        mates, details = scope
        mate = self._mock_find_mate("delete_mate", wanted, mates)
        if isinstance(mate, AdapterResult):
            return mate
        mates.remove(mate)
        self._operation_count += 1
        left = [self._mock_mate_view(m) for m in mates]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                **details,
                "deleted": mate["name"],
                "mates": left,
                "count": len(left),
            },
        )

    async def set_component_state(
        self,
        component: str,
        fixed: bool | None = None,
        flexible: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock fixing, floating and flexing a component.

        Tracks each component's state on ``self._component_states``.

        Args:
            component (str): Instance name.
            fixed (bool | None): True fixes it, False floats it.
            flexible (bool | None): True flexible, False rigid.

        Returns:
            AdapterResult[dict[str, Any]]: The state before and after.
        """
        if fixed is None and flexible is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="Nothing to change: give fixed, flexible or both.",
            )
        states = self._component_states
        before = dict(states.get(component, {"fixed": False, "flexible": False}))
        after = dict(before)
        if fixed is not None:
            after["fixed"] = fixed
        if flexible is not None:
            after["flexible"] = flexible
        states[component] = after
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"component": component, "before": before, "after": after},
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
        """Mock mating two components in the active assembly.

        Args:
            component_a (str): First component instance name.
            component_b (str): Second component instance name.
            entity_a (str): Named feature on the first component. Defaults to
                "Front Plane".
            entity_b (str): Named feature on the second component. Defaults to
                "Front Plane".
            mate_type (str): Mate type. Defaults to "coincident".
            alignment (str): Mate alignment. Defaults to "aligned".
            distance (float): Distance in millimetres, for a distance mate.
                Defaults to 0.0.
            angle (float): Angle in degrees, for an angle mate. Defaults to 0.0.
            face_a (list[float] | None): A point on a face of the first
                component (part coordinates, mm), used instead of entity_a.
            face_b (list[float] | None): The same for the second component.

        Returns:
            AdapterResult[dict[str, Any]]: The result produced by the operation.
        """
        from .solidworks.face_selection import mate_entity_label
        from .solidworks.mates import limit_request

        known_mate_types = {
            "coincident",
            "concentric",
            "perpendicular",
            "parallel",
            "tangent",
            "distance",
            "angle",
            "lock",
        }
        if mate_type not in known_mate_types:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Unknown mate type '{mate_type}'. "
                    f"Use one of: {', '.join(sorted(known_mate_types))}."
                ),
            )

        try:
            bounds = limit_request(mate_type, distance, angle, limits)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        scope = self._mate_scope(subassembly)
        if isinstance(scope, AdapterResult):
            return scope
        mates, details = scope
        if subassembly is not None:
            instances = self._saved_instances.get(details["mated_in"].casefold())
            if instances is not None and not {component_a, component_b}.issubset(
                instances
            ):
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=f"Component(s) not found: choose from {instances}",
                )
        await asyncio.sleep(self._delays["model_operation"])
        self._operation_count += 1
        prefix = ("Limit" if bounds else "") + mate_type.capitalize()
        count = sum(1 for m in mates if m["name"].startswith(prefix)) + 1
        mates.append(
            {
                "name": f"{prefix}{count}",
                "mate_type": mate_type,
                "components": [component_a, component_b],
                "alignment": alignment,
                "flipped": False,
                "distance": float(distance) if mate_type == "distance" else None,
                "angle": float(angle) if mate_type == "angle" else None,
                "limits": None
                if not bounds
                else {"min": float(limits[0]), "max": float(limits[1])},
            }
        )

        if details:
            details.update(
                name=mates[-1]["name"], readback=self._mock_mate_view(mates[-1])
            )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": mates[-1]["name"],
                **details,
                "mate_type": mate_type,
                "alignment": alignment,
                "components": [component_a, component_b],
                "entities": [
                    mate_entity_label(entity_a, face_a),
                    mate_entity_label(entity_b, face_b),
                ],
                "distance": distance or None,
                "angle": angle or None,
                "limits": mates[-1]["limits"],
                # The real adapter fills these by comparing every component's
                # Transform2 before and after the mate. The mock has no
                # geometry to move, so it reports "not determinable" rather
                # than True: this field exists precisely so a caller can tell
                # a mate that positioned something from one SolidWorks
                # accepted and ignored, and a mock that always answers True
                # would make that check useless wherever mock mode is used.
                "moved_components": [],
                "geometry_moved": None,
            },
            execution_time=self._delays["model_operation"],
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
        """Mock creating a reference plane offset from, angled to, or on a face.

        Refuses exactly what the live adapter refuses (the shared
        ``reference_plane_refusal`` in ``solidworks/features.py``). On
        success, invents a sequential ``PlaneN`` name tracked on
        ``self._reference_planes`` and advances the shared mock feature-tree
        counter so ``features_before``/``features_after`` differ by exactly
        one, the same signal the live adapter derives from
        ``IFeatureManager::GetFeatureCount``.

        Args:
            reference (str): Name of the reference plane.
            offset (float): Offset distance in millimetres. Defaults to 0.0.
            angle (float): Angle in degrees about ``axis``. Defaults to 0.0.
            flip (bool): Reverse the offset direction. Defaults to False.
            axis (str | None): Axis to rotate about, for an angle.
            face_point (list[float] | None): Point on a flat face, in mm.

        Returns:
            AdapterResult[dict[str, Any]]: The new plane's name and
            parameters, or error.
        """
        from .solidworks.features import reference_plane_refusal

        refusal = reference_plane_refusal(reference, offset, angle, axis, face_point)
        if refusal is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=refusal)

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1

        before = self._feature_tree_count
        self._feature_tree_count += 1
        after = self._feature_tree_count

        self._reference_planes.append(f"Plane{len(self._reference_planes) + 1}")

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": self._reference_planes[-1],
                "reference": reference if face_point is None else None,
                "face_point": face_point,
                "offset": offset or None,
                "angle": angle or None,
                "axis": axis if angle else None,
                "flip": flip,
                "features_before": before,
                "features_after": after,
            },
            execution_time=self._delays["feature_operation"],
        )

    async def create_axis(
        self,
        reference: str | None = None,
        through_mm: list[float] | None = None,
        direction: list[float] | None = None,
        to_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock creating a reference axis along a principal direction.

        Mirrors the live adapter's plane-pair mapping (``_AXIS_PLANE_PAIRS``
        in ``solidworks/features.py``, imported here directly so the two can
        never drift apart) and validation: only ``x``/``y``/``z``
        (case-insensitive, leading +/- stripped) are accepted.

        Args:
            reference (str): "x", "y" or "z" (case-insensitive; leading +/-
                stripped).

        Returns:
            AdapterResult[dict[str, Any]]: The plane pair used and the
            feature counter before/after, or error for an unknown reference.
        """
        from .solidworks import reference_axis as _ra

        try:
            line = _ra.axis_request(reference, through_mm, direction, to_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if line is not None:
            self._operation_count += 1
            self._feature_tree_count += 2  # the hidden sketch and the axis
            self._axes.append(f"Axis{len(self._axes) + 1}")
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={
                    "name": self._axes[-1],
                    "reference": "line",
                    "sketch": f"3DSketch{len(self._axes)}",
                    **_ra.read_back([v / 1000.0 for v in (*line[0], *line[1])], *line),
                },
            )
        key = str(reference or "").strip().lower().lstrip("+-")
        if key not in _AXIS_PLANE_PAIRS:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Unknown axis reference '{reference}'. "
                    f"Use one of: {', '.join(sorted(_AXIS_PLANE_PAIRS))}."
                ),
            )

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1

        before = self._feature_tree_count
        self._feature_tree_count += 1
        after = self._feature_tree_count

        plane_a, plane_b = _AXIS_PLANE_PAIRS[key]

        # Invent a sequential "AxisN" name, tracked on self._axes, the same
        # way create_reference_plane invents "PlaneN" names on
        # self._reference_planes. The live adapter reads the new axis's name
        # from the end of the feature tree (InsertAxis2 returns only a bool).
        self._axes.append(f"Axis{len(self._axes) + 1}")

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": self._axes[-1],
                "reference": key,
                "planes": [plane_a, plane_b],
                "features_before": before,
                "features_after": after,
            },
            execution_time=self._delays["feature_operation"],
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
        """Mock creating a reference point on the active part.

        The mock has no geometry, so it cannot resolve a coordinate to an
        edge/face - it mirrors the live adapter's *validation* (unknown mode,
        the distance/percent XOR, range checks) and, on a valid request,
        bumps the feature counter the way ``InsertReferencePoint`` would.

        Args:
            mode (str): "along_curve" or "face_center".
            x (float): X of a point on the target entity, in millimetres.
            y (float): Y of a point on the target entity, in millimetres.
            z (float): Z of a point on the target entity, in millimetres.
            distance (float | None): For "along_curve", offset from the edge
                start in millimetres.
            percent (float | None): For "along_curve", 0-100 of edge length.

        Returns:
            AdapterResult[dict[str, Any]]: The mode and feature counts, or an
            error matching the live adapter's refusals.
        """
        key = str(mode or "").strip().lower()
        if key not in ("along_curve", "face_center"):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(f"Unknown mode {mode!r}. Use 'along_curve' or 'face_center'."),
            )
        if key == "along_curve":
            if (distance is None) == (percent is None):
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error="along_curve needs exactly one of distance or percent",
                )
            if distance is not None and float(distance) <= 0.0:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error="distance must be positive",
                )
            if percent is not None and not 0.0 < float(percent) < 100.0:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error="percent must be between 0 and 100 (exclusive)",
                )

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1
        before = self._feature_tree_count
        self._feature_tree_count += 1
        self._reference_points.append(f"Point{len(self._reference_points) + 1}")

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": self._reference_points[-1],
                "mode": key,
                "at_mm": [x, y, z],
                "distance_mm": distance if key == "along_curve" else None,
                "percent": percent if key == "along_curve" else None,
                "features_before": before,
                "features_after": self._feature_tree_count,
            },
            execution_time=self._delays["feature_operation"],
        )

    #: Built-in planes every SolidWorks part starts with. Combined with
    #: ``self._reference_planes`` (planes created via create_reference_plane)
    #: this is the set of plane names ``mirror_feature`` will accept.
    _BUILTIN_PLANES = frozenset({"Front Plane", "Top Plane", "Right Plane"})

    async def mirror_feature(
        self,
        features: list[str],
        mirror_plane: str,
        merge: bool = True,
        mirror_bodies: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock mirroring solid bodies or features about a plane.

        The mock has no geometry engine, so it cannot measure a real volume
        change - it mirrors the live adapter's refusals instead of
        fabricating a result it cannot know. An empty source list or plane
        name is rejected outright (matching ``_mirror_feature_impl`` in
        ``solidworks/features.py`` verbatim), and a source or plane name
        that was never created in this session is rejected the same way
        ``_select_named_feature`` / ``_select_reference_entity`` would fail
        to select it there.

        On success, the tracked ``self._mirror_volume`` figure (seeded at
        the live-measured 1819569.1 mm^3 wing volume) is doubled, matching
        the ~2.0 ratio a correct mirror produces (measured live: 1.998528
        for a lofted wing, exactly 2.0 for a boss whose sketch sits on the
        plane).

        Args:
            features (list[str]): Body or feature names to mirror.
            mirror_plane (str): Plane name to mirror about.
            merge (bool): Merge the mirrored result with the original. Defaults to True.
            mirror_bodies (bool): Mirror whole bodies rather than features. Defaults to True.

        Returns:
            AdapterResult[dict[str, Any]]: The mirror feature's name, inputs
            and volume before/after, or error.
        """
        names = [n for n in (features or []) if n]
        if not names:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="mirror_feature requires at least one body or feature name",
            )
        if not mirror_plane:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="mirror_feature requires a mirror plane name",
            )

        known_sources = {feature.name for feature in self._features.values()} | set(
            self._components
        )
        for name in names:
            if name not in known_sources:
                kind = "body" if mirror_bodies else "feature"
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=f"Failed to select {kind} to mirror: {name}",
                )

        known_planes = self._BUILTIN_PLANES | set(self._reference_planes)
        if mirror_plane not in known_planes:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Failed to select mirror plane: {mirror_plane}",
            )

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1

        volume_before = self._mirror_volume
        volume_after = volume_before * 2
        self._mirror_volume = volume_after

        self._feature_tree_count += 1
        feature_name = f"Mirror{self._feature_tree_count}"

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": feature_name,
                "mirrored": names,
                "mirror_plane": mirror_plane,
                "merge": bool(merge),
                "mirror_bodies": bool(mirror_bodies),
                "volume_before": volume_before,
                "volume_after": volume_after,
                "volume_ratio": round(volume_after / volume_before, 6),
                "change": "added",
            },
            execution_time=self._delays["feature_operation"],
        )

    #: Live-measured "volume added per extra circular-pattern instance", in
    #: mm^3: a hub+blade part measured 48431.5 mm3 for hub + 1 blade, and
    #: 75916.4 mm3 once patterned to 4 blades (3 extra instances) - see
    #: ``_pattern_circular_impl`` in ``solidworks/features.py``. Dividing the
    #: growth by the 3 extra instances gives the per-instance figure used
    #: below to scale ``self._pattern_volume`` by roughly ``count`` without a
    #: real geometry engine.
    _PATTERN_BLADE_VOLUME = (75916.4 - 48431.5) / 3

    async def pattern_circular(
        self,
        features: list[str],
        axis: str,
        count: int,
        angle: float = 360.0,
        equal_spacing: bool = True,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock patterning features around an axis.

        The mock has no geometry engine, so it cannot measure a real volume
        change - it mirrors the live adapter's refusals instead of
        fabricating a result it cannot know (matching
        ``_pattern_circular_impl`` in ``solidworks/features.py`` verbatim
        for the three argument checks below). An axis name that was never
        created via ``create_axis`` in this session is rejected the same
        way ``SelectByID2`` would fail to select it there.

        On success, the tracked ``self._pattern_volume`` figure (seeded at
        the live-measured 48431.5 mm^3 hub+blade volume) grows by
        ``_PATTERN_BLADE_VOLUME * (count - 1)``, the live-derived
        per-instance volume, so volume_before/volume_after/volume_ratio
        stay self-consistent and scale with ``count`` roughly the way
        adding more blades to the hub would - reproducing the live
        48431.5 -> 75916.4 mm^3 measurement exactly for ``count=4``.

        Args:
            features (list[str]): Names of the features to pattern.
            axis (str): Name of the axis to rotate about.
            count (int): Total number of instances including the original.
            angle (float): Total angle in degrees to spread them over. Defaults to 360.0.
            equal_spacing (bool): Space instances evenly across ``angle``. Defaults to True.

        Returns:
            AdapterResult[dict[str, Any]]: The pattern's name, inputs and
            volume before/after, or error.
        """
        names = [n for n in (features or []) if n]
        if not names:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="pattern_circular requires at least one feature name",
            )
        if not axis:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="pattern_circular requires an axis name to rotate about",
            )
        if int(count) < 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"pattern_circular needs a count of at least 2 (got {count}); "
                    "a pattern of one is just the original feature"
                ),
            )

        known_axes = set(self._axes)
        if axis not in known_axes:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Failed to select axis '{axis}'. Create one with "
                    "create_axis first, and pass the name it returns."
                ),
            )

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1

        volume_before = self._pattern_volume
        volume_after = volume_before + self._PATTERN_BLADE_VOLUME * (int(count) - 1)
        self._pattern_volume = volume_after

        self._feature_tree_count += 1
        pattern_name = f"CirPattern{self._feature_tree_count}"

        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": pattern_name,
                "patterned": names,
                "axis": axis,
                "count": int(count),
                "angle": float(angle),
                "equal_spacing": bool(equal_spacing),
                "volume_before": volume_before,
                "volume_after": volume_after,
                "volume_ratio": round(volume_after / volume_before, 6),
                "change": "added",
            },
            execution_time=self._delays["feature_operation"],
        )

    # --- Engineering-data and drawing-documentation methods ---
    # Mirrors SolidWorksDocumentationMixin (solidworks/documentation.py): the
    # same refusals for wrong document types and unknown views, with
    # self-consistent state so set/get pairs round-trip.

    _MOCK_MATERIALS: tuple[dict[str, str], ...] = (
        {
            "name": "AISI 1020",
            "classification": "Steel",
            "database": "solidworks materials",
        },
        {
            "name": "AISI 304",
            "classification": "Steel",
            "database": "solidworks materials",
        },
        {
            "name": "6061-T6 (SS)",
            "classification": "Aluminium Alloys",
            "database": "solidworks materials",
        },
        {
            "name": "ABS",
            "classification": "Plastics",
            "database": "solidworks materials",
        },
    )
    _MOCK_MATERIAL_FOLDER = "mock://sldmaterials"

    def _mock_doc_error(
        self, allowed: set[str], operation: str
    ) -> AdapterResult[Any] | None:
        """Return an error unless the active mock document type is allowed."""
        model = self._current_model
        doc_type = getattr(model, "type", None)
        if model is None or doc_type not in allowed:
            wanted = " or ".join(sorted(t.lower() for t in allowed))
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} needs an active {wanted} document",
            )
        return None

    def _mock_doc_key(self) -> str:
        """Key per-document mock state by path, falling back to name."""
        model = self._current_model
        return str(
            getattr(model, "path", "") or getattr(model, "name", "") or "untitled"
        )

    async def list_model_dimensions(
        self, feature_name: str | None = None
    ) -> AdapterResult[list[dict[str, Any]]]:
        """Mock listing model dimensions from the tracked dimension table."""
        await asyncio.sleep(self._delays["model_operation"] / 2)
        guard = self._mock_doc_error({"Part", "Assembly"}, "list_model_dimensions")
        if guard is not None:
            return guard
        self._operation_count += 1
        dims = []
        for full_name, value in self._dimensions.items():
            feature = full_name.split("@", 1)[1] if "@" in full_name else ""
            if feature_name and feature.lower() != feature_name.lower():
                continue
            dims.append(
                {
                    "full_name": full_name,
                    "feature": feature,
                    "value": value,
                    "system_value": value / 1000.0,
                    "type": "length",
                    "read_only": False,
                }
            )
        if feature_name and not dims:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"No dimensions found on feature {feature_name!r}",
            )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=dims)

    async def measure_entities(
        self, entities: list[str]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock measuring: nominal values with the live adapter's validation."""
        await asyncio.sleep(self._delays["model_operation"] / 2)
        guard = self._mock_doc_error({"Part", "Assembly"}, "measure_entities")
        if guard is not None:
            return guard
        if not entities or len(entities) > 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="measure_entities takes one or two entity specs",
            )
        self._operation_count += 1
        data: dict[str, Any] = {"selected": list(entities)}
        if len(entities) == 1:
            data.update({"area_m2": 0.0025, "perimeter_m": 0.2})
        else:
            data.update({"distance_m": 0.05, "angle_rad": 0.0, "is_parallel": True})
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    #: The mock's appearance library (a few of the install's ``.p2m`` files).
    _MOCK_APPEARANCE_FOLDER = "mock://graphics/Materials"
    _MOCK_APPEARANCES = (
        ("metal/aluminum", "brushed aluminum"),
        ("metal/brass", "brushed brass"),
        ("metal/steel", "brushed steel"),
        ("organic/wood", "oak"),
    )
    #: Any point picks this face and body of the canned part.
    _MOCK_APPEARANCE_FACE = {"kind": "face", "face_area_mm2": 1200.0}
    _MOCK_APPEARANCE_BODY = {"kind": "body", "body": "Boss-Extrude1"}

    def _mock_appearance_index(self) -> list[dict[str, str]]:
        return [
            {
                "name": name,
                "folder": folder,
                "file": f"{self._MOCK_APPEARANCE_FOLDER}/{folder}/{name}.p2m",
            }
            for folder, name in self._MOCK_APPEARANCES
        ]

    def _mock_appearances(self) -> list[dict[str, Any]]:
        store = self.__dict__.setdefault("_appearance_store", {})
        return store.setdefault(self._mock_doc_key(), [])

    async def find_appearances(
        self, search: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock search of the canned appearance library."""
        from .solidworks import library_appearances as _la

        index = self._mock_appearance_index()
        found = _la.search_index(index, search)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "appearances": found,
                "count": len(found),
                "total": len(index),
                "truncated": False,
            },
        )

    async def apply_appearance(
        self, appearance: str, scope: str = "part", point_mm: list[float] | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock applying a canned appearance; any point is on the part."""
        from .solidworks import library_appearances as _la

        try:
            request = _la.appearance_request(scope, point_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Part"}, "apply_appearance")
        if guard is not None:
            return guard
        try:
            file = _la.resolve(self._mock_appearance_index(), appearance)
        except (ValueError, LookupError) as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        target = {
            "part": {"kind": "part"},
            "face": self._MOCK_APPEARANCE_FACE,
            "body": self._MOCK_APPEARANCE_BODY,
        }[request["scope"]]
        listed = self._mock_appearances()
        entry = next((e for e in listed if e["file"] == file), None)
        if entry is None:
            entry = {"name": _la.appearance_name(file), "file": file, "targets": []}
            listed.append(entry)
        if not _la.has_target(entry, target):
            entry["targets"].append(dict(target))
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "appearance": entry["name"],
                "file": file,
                "scope": request["scope"],
                "point_mm": request["point_mm"],
                "target": dict(target),
                "appearances": [dict(e) for e in listed],
            },
        )

    async def list_appearances(self) -> AdapterResult[dict[str, Any]]:
        """Mock listing of the appearances applied to the active part."""
        guard = self._mock_doc_error({"Part"}, "list_appearances")
        if guard is not None:
            return guard
        listed = [dict(e) for e in self._mock_appearances()]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"appearances": listed, "count": len(listed)},
        )

    async def remove_appearance(
        self, appearance: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock removal of one appearance or all of them."""
        from .solidworks import library_appearances as _la

        if appearance is not None and not str(appearance).strip():
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="appearance is a name; leave it out to remove all.",
            )
        guard = self._mock_doc_error({"Part"}, "remove_appearance")
        if guard is not None:
            return guard
        listed = self._mock_appearances()
        chosen = [
            e for e in listed if appearance is None or _la.matches(e, str(appearance))
        ]
        if appearance is not None and not chosen:
            names = sorted({e["name"] for e in listed})
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"The part carries no appearance {appearance!r}; it carries "
                f"{names}.",
            )
        listed[:] = [e for e in listed if e not in chosen]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "removed": sorted({e["name"] for e in chosen}),
                "appearances": [dict(e) for e in listed],
            },
        )

    #: The mock's canned part for cast_rays: a 40 x 30 x 20 mm block.
    _MOCK_RAY_BOX = ([0.0, 0.0, 0.0], [40.0, 30.0, 20.0])

    async def cast_rays(
        self, rays: list[dict[str, Any]]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock rays at a 40 x 30 x 20 mm block, hit as SOLIDWORKS reports them."""
        from .solidworks import ray_casting as _rc

        try:
            checked = _rc.ray_request(rays)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Part"}, "cast_rays")
        if guard is not None:
            return guard
        raw, areas = _rc.box_hits(checked, *self._MOCK_RAY_BOX)
        replies = _rc.hits_by_ray(raw, checked, areas, ["Boss-Extrude1"])
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "rays": replies,
                "hit_count": sum(len(r["hits"]) for r in replies),
            },
        )

    async def _face_samples(self, limit: int) -> AdapterResult[dict[str, Any]]:
        """The mock block's six faces (the cast_rays box), sampled as the real
        adapter samples them: centre point, outward normal, one normal each.
        """
        guard = self._mock_doc_error({"Part"}, "analyze_geometry")
        if guard is not None:
            return guard
        low, high = self._MOCK_RAY_BOX
        size = [h - lo for lo, h in zip(low, high, strict=True)]
        faces = []
        for axis in range(3):
            for sign in (1.0, -1.0):
                normal = [0.0, 0.0, 0.0]
                normal[axis] = sign
                point = [(lo + h) / 2 for lo, h in zip(low, high, strict=True)]
                point[axis] = high[axis] if sign > 0 else low[axis]
                others = [a for a in range(3) if a != axis]
                faces.append(
                    {
                        "index": len(faces),
                        "surface": "plane",
                        "area_mm2": size[others[0]] * size[others[1]],
                        "point_mm": point,
                        "normal": normal,
                        "normals": [normal],
                    }
                )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"faces": faces[:limit], "face_count": len(faces)},
        )

    async def get_material(
        self, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock reading the active part material."""
        guard = self._mock_doc_error({"Part"}, "get_material")
        if guard is not None:
            return guard
        assigned = getattr(self, "_materials", {}).get(self._mock_doc_key())
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "material": assigned["name"] if assigned else None,
                "database": assigned["database"] if assigned else None,
                "configuration": configuration,
            },
        )

    def _mock_model_listing(self) -> dict[str, Any]:
        rows = [dict(r) for r in self._mock_model_notes]
        return {"annotations": rows, "count": len(rows)}

    async def add_model_note(
        self,
        text: str,
        position_mm: list[float],
        face_point_mm: list[float] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock a note on the model; any face point attaches it."""
        from .solidworks import model_notes as _mn

        try:
            request = _mn.note_request(text, position_mm, face_point_mm)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Part", "Assembly"}, "add_model_note")
        if guard is not None:
            return guard
        attached = request["face_point_mm"] is not None
        made = _mn.describe(
            f"DetailItem{len(self._mock_model_notes) + 1}",
            _mn.NOTE,
            request["text"],
            [v / 1000.0 for v in request["position_mm"]],
            [2] if attached else None,
            1 if attached else 0,
        )
        self._mock_model_notes.append(made)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={**made, "model": self._mock_model_listing()},
        )

    async def list_model_annotations(self) -> AdapterResult[dict[str, Any]]:
        """Mock the model's notes."""
        guard = self._mock_doc_error({"Part", "Assembly"}, "list_model_annotations")
        if guard is not None:
            return guard
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data=self._mock_model_listing()
        )

    async def delete_model_annotation(self, name: str) -> AdapterResult[dict[str, Any]]:
        """Mock deleting a note by name."""
        from .solidworks import model_notes as _mn

        try:
            wanted = _mn.annotation_name(name)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Part", "Assembly"}, "delete_model_annotation")
        if guard is not None:
            return guard
        for i, row in enumerate(self._mock_model_notes):
            if row["name"].casefold() == wanted.casefold():
                del self._mock_model_notes[i]
                return AdapterResult(
                    status=AdapterResultStatus.SUCCESS,
                    data={"deleted": row, **self._mock_model_listing()},
                )
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error=_mn.unknown(wanted, [r["name"] for r in self._mock_model_notes]),
        )

    async def set_appearance(
        self,
        color: Any,
        scope: str = "part",
        point_mm: list[float] | None = None,
        transparency: float = 0.0,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock colours on the canned part; any point is on it."""
        from .solidworks import appearance as _ap

        try:
            request = _ap.appearance_request(color, scope, point_mm, transparency)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        guard = self._mock_doc_error({"Part"}, "set_appearance")
        if guard is not None:
            return guard
        raw = (
            None
            if request["rgb"] is None
            else _ap.values(request["rgb"], request["transparency"])
        )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=_ap.describe(request["scope"], request["point_mm"], raw),
        )

    async def set_material(
        self,
        material_name: str,
        database: str | None = None,
        configuration: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock assigning a material; unknown names fail as they do live."""
        guard = self._mock_doc_error({"Part"}, "set_material")
        if guard is not None:
            return guard
        wanted = material_name.strip().lower()
        match = next(
            (m for m in self._mock_material_rows() if m["name"].lower() == wanted),
            None,
        )
        if match is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"Material {material_name!r} not found in "
                    f"{database or 'SOLIDWORKS Materials'!r}; use "
                    "list_available_materials for the exact name and library."
                ),
            )
        if not hasattr(self, "_materials"):
            self._materials: dict[str, dict[str, str]] = {}
        self._materials[self._mock_doc_key()] = match
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "material": match["name"],
                "database": database or "SOLIDWORKS Materials",
                "configuration": configuration,
            },
        )

    async def remove_material(
        self, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock taking the material off the active part."""
        guard = self._mock_doc_error({"Part"}, "remove_material")
        if guard is not None:
            return guard
        held = getattr(self, "_materials", {}).pop(self._mock_doc_key(), None)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "removed": held["name"] if held else None,
                "material": None,
                "configuration": configuration,
            },
        )

    #: Density (kg/m^3) of the canned materials, beside _MOCK_MATERIAL_PROPERTIES.
    _MOCK_DENSITY = {
        "AISI 1020": 7900.0,
        "AISI 304": 8000.0,
        "6061-T6 (SS)": 2700.0,
        "ABS": 1020.0,
    }

    async def get_material_properties(
        self, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock reading the assigned material's library properties."""
        from .solidworks import material_library as _ml

        assigned = await self.get_material(configuration)
        if not assigned.is_success:
            return assigned
        name = (assigned.data or {}).get("material")
        if not name:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=_ml.no_material()
            )
        row = self._materials[self._mock_doc_key()]
        if name in self._MOCK_DENSITY:
            e, nu, yld = self._MOCK_MATERIAL_PROPERTIES[name]
            si = {"DENS": self._MOCK_DENSITY[name], "EX": e * 1e6, "NUXY": nu}
            if yld is not None:
                si["SIGYLD"] = yld * 1e6
            file = f"{self._MOCK_MATERIAL_FOLDER}/{row['database']}.sldmat"
        else:
            library = self._mock_custom_libraries()[row["database"]]
            si = next(m["si"] for m in library if m["name"] == name)
            file = f"{self._MOCK_CUSTOM_FOLDER}/{row['database']}.sldmat"
        properties, missing = _ml.describe_properties(si)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "material": name,
                "database": row["database"],
                "classification": row["classification"],
                "file": file,
                "configuration": configuration,
                "properties": properties,
                "missing": missing,
                "density_read_kg_m3": si["DENS"],
            },
        )

    #: The mock's custom material folder and a library it did not write.
    _MOCK_CUSTOM_FOLDER = "mock://Custom Materials"
    _MOCK_USER_LIBRARY = "Custom Materials"

    def _mock_custom_libraries(self) -> dict[str, list[dict[str, Any]]]:
        if not hasattr(self, "_custom_libraries"):
            self._custom_libraries: dict[str, list[dict[str, Any]]] = {}
        return self._custom_libraries

    def _mock_material_rows(self) -> list[dict[str, str]]:
        """The canned library plus every material the mock created."""
        rows = [dict(m) for m in self._MOCK_MATERIALS]
        for lib, materials in self._mock_custom_libraries().items():
            rows.extend(
                {
                    "name": m["name"],
                    "classification": m["classification"],
                    "database": lib,
                }
                for m in materials
            )
        return rows

    def _mock_library(self, library: str) -> tuple[str, str | None]:
        """The library's mock path, and the refusal for the user's own library."""
        from .solidworks import material_library as _ml

        path = f"{self._MOCK_CUSTOM_FOLDER}/{library}.sldmat"
        if library.casefold() == self._MOCK_USER_LIBRARY.casefold():
            return path, _ml.not_owned(library, path)
        return path, None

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
        """Mock writing a custom material; the canned materials can be a base."""
        from .solidworks import material_library as _ml

        try:
            request = _ml.material_request(name, properties, classification, based_on)
            lib = _ml.library_name(library)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        if apply:
            guard = self._mock_doc_error({"Part"}, "create_material")
            if guard is not None:
                return guard
        path, refused = self._mock_library(lib)
        if refused:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=refused)
        si: dict[str, float] = {}
        if request["based_on"]:
            base = request["based_on"]
            if base not in {m["name"] for m in self._MOCK_MATERIALS}:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=(
                        f"based_on material {base!r} is not in any configured "
                        "library; use list_available_materials for the exact name."
                    ),
                )
            si = {"DENS": 7900.0, "EX": 2.0e11, "NUXY": 0.29}
        si.update(request["si"])
        materials = self._mock_custom_libraries().setdefault(lib, [])
        at = next(
            (
                i
                for i, m in enumerate(materials)
                if m["name"].casefold() == request["name"].casefold()
            ),
            None,
        )
        if at is not None and not replace:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"The library {lib!r} already holds a material "
                    f"{materials[at]['name']!r}; set replace to overwrite it."
                ),
            )
        entry = {
            "name": request["name"],
            "classification": request["classification"],
            "si": si,
        }
        if at is None:
            materials.append(entry)
        else:
            materials[at] = entry
        data: dict[str, Any] = {
            "material": request["name"],
            "classification": request["classification"],
            "library": lib,
            "path": path,
            "based_on": request["based_on"],
            "replaced": at is not None,
            "properties": _ml.user_units(si),
            "materials": [m["name"] for m in materials],
            "applied": False,
            "assigned": None,
            "density_read_kg_m3": None,
        }
        if apply:
            assigned = await self.set_material(request["name"], lib)
            data["applied"] = True
            data["assigned"] = (assigned.data or {}).get("material")
            data["density_read_kg_m3"] = si["DENS"]
        self._operation_count += 1
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    async def delete_material(
        self, name: str, library: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock taking a material out of a library the mock wrote."""
        from .solidworks import material_library as _ml

        try:
            wanted = _ml._text_name(name, "name")
            lib = _ml.library_name(library)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        path, refused = self._mock_library(lib)
        if refused:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=refused)
        libraries = self._mock_custom_libraries()
        if lib not in libraries:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"There is no library {lib!r} ({path}).",
            )
        materials = libraries[lib]
        at = next(
            (
                i
                for i, m in enumerate(materials)
                if m["name"].casefold() == wanted.casefold()
            ),
            None,
        )
        if at is None:
            names = [m["name"] for m in materials]
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"The library {lib!r} has no material {wanted!r}; it holds {names}.",
            )
        deleted = materials.pop(at)
        if not materials:
            del libraries[lib]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "deleted": deleted["name"],
                "library": lib,
                "path": path,
                "materials": [m["name"] for m in materials],
            },
        )

    async def list_available_materials(
        self, search: str | None = None
    ) -> AdapterResult[list[dict[str, str]]]:
        """Mock listing the material library, with the live ``metadata``."""
        needle = (search or "").strip().lower()
        items = [
            dict(m)
            for m in self._mock_material_rows()
            if not needle
            or needle in m["name"].lower()
            or needle in m["classification"].lower()
        ]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=items,
            metadata={
                "folders": [self._MOCK_MATERIAL_FOLDER],
                "total": len(self._mock_material_rows()),
            },
        )

    async def get_custom_properties(
        self, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock reading custom properties."""
        if self._current_model is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        store = getattr(self, "_custom_properties", {})
        props = store.get((self._mock_doc_key(), configuration or ""), {})
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "configuration": configuration or "",
                "properties": {
                    k: {"value": v, "resolved": v} for k, v in props.items()
                },
            },
        )

    async def get_cut_list_properties(self) -> AdapterResult[dict[str, Any]]:
        """Mock cut list: one folder for a sheet metal part, with its gauge."""
        if self._current_model is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        weldment_lists = self._wm_mock_cut_lists() if self._wm_mock_members() else []
        if weldment_lists:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS,
                data={"updated": True, "cut_lists": weldment_lists, "mock": True},
            )
        state = self._mock_sheet_metal()
        if state is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="The active document has no cut list; cut lists belong to "
                "sheet metal and weldment parts",
            )
        thickness = f"{state['thickness_mm']:g}"
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "updated": True,
                "cut_lists": [
                    {
                        "name": "Sheet<1>",
                        "body_count": 1,
                        "properties": {
                            "Sheet Metal Thickness": {
                                "value": '"SW-Sheet Metal Thickness"',
                                "resolved": thickness,
                            }
                        },
                    }
                ],
                "mock": True,
            },
        )

    async def set_custom_property(
        self, name: str, value: str, configuration: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock writing one custom property."""
        if self._current_model is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if not name.strip():
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="name is required"
            )
        if not hasattr(self, "_custom_properties"):
            self._custom_properties: dict[tuple[str, str], dict[str, str]] = {}
        key = (self._mock_doc_key(), configuration or "")
        self._custom_properties.setdefault(key, {})[name] = str(value)
        self._mark_modified()
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "name": name,
                "value": str(value),
                "resolved": str(value),
                "configuration": configuration or "",
            },
        )

    async def export_flat_pattern(
        self, file_path: str
    ) -> AdapterResult[dict[str, Any]]:
        """Mock flat-pattern export: validates the target, writes nothing."""
        guard = self._mock_doc_error({"Part"}, "export_flat_pattern")
        if guard is not None:
            return guard
        if not file_path.lower().endswith((".dxf", ".dwg")):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="file_path must end in .dxf or .dwg",
            )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"file_path": file_path, "size_bytes": 0, "mock": True},
        )

    def _mock_sheet_metal(self) -> dict[str, Any] | None:
        """The active mock part's sheet metal state, or ``None``."""
        return self._sheet_metal.get(self._mock_doc_key())

    def _mock_sheet_metal_error(self, operation: str) -> AdapterResult[Any] | None:
        """Error unless a part is active and it is sheet metal."""
        guard = self._mock_doc_error({"Part"}, operation)
        if guard is not None:
            return guard
        if self._mock_sheet_metal() is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "The active part is not sheet metal (it has no Sheet-Metal "
                    "feature); start one with create_base_flange"
                ),
            )
        return None

    def _mock_sheet_metal_parameters(self) -> dict[str, Any]:
        state = self._mock_sheet_metal() or {}
        spec = state["calculation"]
        return {
            "thickness_mm": state["thickness_mm"],
            "bend_radius_mm": state["bend_radius_mm"],
            "bend_allowance_type": spec["type"],
            "k_factor": spec.get("k_factor"),
            "bend_allowance_mm": spec.get("bend_allowance_mm"),
            "bend_deduction_mm": spec.get("bend_deduction_mm"),
            "bend_table_path": spec.get("bend_table_path"),
            "gauge_table_path": state["gauge_table_path"],
            "gauge": state["gauge"],
            "flattened": state["flattened"],
            "bend_count": state["bend_count"],
        }

    def _mock_sheet_metal_feature(self, kind: str) -> str:
        state = self._mock_sheet_metal() or {}
        state["counts"][kind] = state["counts"].get(kind, 0) + 1
        name = f"{kind}{state['counts'][kind]}"
        self._mark_modified()
        self._features[name] = SolidWorksFeature(
            name=name,
            type=kind,
            id=name,
            parameters={},
            properties={"created": datetime.now().isoformat(), "mock": True},
        )
        return name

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
        """Mock base flange: a sketch the mock made becomes sheet metal.

        The mock cannot see sketch geometry, so a call with ``depth_mm`` is
        taken as an open profile and one without as a closed profile. It
        cannot read a gauge table either: a gauge part reports no thickness.
        """
        guard = self._mock_doc_error({"Part"}, "create_base_flange")
        if guard is not None:
            return guard
        problem = check_base_flange_inputs(
            thickness_mm, bend_radius_mm, k_factor, depth_mm, gauge_table_path, gauge
        ) or check_bend_calculation(
            bend_calculation,
            k_factor,
            bend_allowance_mm,
            bend_deduction_mm,
            bend_table_path,
        )
        if problem is None and self._mock_sheet_metal() is not None:
            problem = (
                "The part already has a base flange; a second base flange "
                "(a tab) is not supported in this version"
            )
        if problem is None and sketch_name not in self._sketches:
            problem = f"No sketch named {sketch_name!r}"
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        self._sheet_metal[self._mock_doc_key()] = {
            "thickness_mm": None if thickness_mm is None else float(thickness_mm),
            "bend_radius_mm": None if bend_radius_mm is None else float(bend_radius_mm),
            "calculation": bend_calculation_spec(
                bend_calculation,
                k_factor,
                bend_allowance_mm,
                bend_deduction_mm,
                bend_table_path,
            ),
            "gauge_table_path": gauge_table_path,
            "gauge": gauge,
            "flattened": False,
            "bend_count": 0 if depth_mm is None else 1,
            "counts": {},
        }
        name = self._mock_sheet_metal_feature("Base-Flange")
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "feature": name,
                "profile": "closed" if depth_mm is None else "open",
                "volume_mm3": None,
                "parameters": self._mock_sheet_metal_parameters(),
                "mock": True,
            },
        )

    async def get_sheet_metal_parameters(self) -> AdapterResult[dict[str, Any]]:
        """Mock read of the sheet metal parameters create_base_flange set."""
        guard = self._mock_sheet_metal_error("get_sheet_metal_parameters")
        if guard is not None:
            return guard
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=self._mock_sheet_metal_parameters(),
        )

    async def set_sheet_metal_bend_parameters(
        self,
        bend_calculation: str,
        k_factor: float | None = None,
        bend_allowance_mm: float | None = None,
        bend_deduction_mm: float | None = None,
        bend_table_path: str | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock change of the bend calculation: every tracked bend takes it."""
        guard = self._mock_sheet_metal_error("set_sheet_metal_bend_parameters")
        if guard is not None:
            return guard
        problem = check_bend_calculation(
            bend_calculation,
            k_factor,
            bend_allowance_mm,
            bend_deduction_mm,
            bend_table_path,
        )
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        state = self._mock_sheet_metal() or {}
        state["calculation"] = bend_calculation_spec(
            bend_calculation,
            k_factor,
            bend_allowance_mm,
            bend_deduction_mm,
            bend_table_path,
        )
        folded = state["flattened"]
        state["flattened"] = False
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "bends_changed": state["bend_count"],
                "folded_first": folded,
                "parameters": self._mock_sheet_metal_parameters(),
                "mock": True,
            },
        )

    async def set_sheet_metal_flat(self, flat: bool) -> AdapterResult[dict[str, Any]]:
        """Mock flatten/fold: flips the tracked state."""
        guard = self._mock_sheet_metal_error("set_sheet_metal_flat")
        if guard is not None:
            return guard
        state = self._mock_sheet_metal() or {}
        changed = state["flattened"] != flat
        state["flattened"] = bool(flat)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "flattened": state["flattened"],
                "changed": changed,
                "volume_mm3": None,
            },
        )

    def _mock_add_bends(
        self,
        operation: str,
        kind: str,
        edge_points_mm: list[list[float]],
        problem: str | None,
        one_feature: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        guard = self._mock_sheet_metal_error(operation)
        if guard is not None:
            return guard
        problem = check_edge_points(edge_points_mm) or problem
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        state = self._mock_sheet_metal() or {}
        folded = bool(state["flattened"])
        state["flattened"] = False
        per_edge = kind == "Edge-Flange" and not one_feature
        count = len(edge_points_mm) if per_edge else 1
        names = [self._mock_sheet_metal_feature(kind) for _ in range(count)]
        state["bend_count"] += len(edge_points_mm)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "features": names,
                "volume_before_mm3": None,
                "volume_after_mm3": None,
                "bend_count": state["bend_count"],
                "folded_first": folded,
                "mock": True,
            },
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
        """Mock edge flange: one bend per edge point; one feature per point,
        or one in all with ``one_feature``."""
        offsets = start_offset_mm is not None or end_offset_mm is not None
        problem = check_edge_flange_inputs(
            length_mm, angle_deg, length_reference, position, bend_radius_mm, gap_mm
        ) or check_offsets(start_offset_mm, end_offset_mm)
        if not problem and offsets and one_feature and len(edge_points_mm) > 1:
            problem = (
                "start_offset_mm and end_offset_mm apply to separate flanges; "
                "give them without one_feature"
            )
        result = self._mock_add_bends(
            "add_edge_flange",
            "Edge-Flange",
            edge_points_mm,
            problem,
            one_feature=one_feature,
        )
        if offsets and result.data is not None:
            result.data["start_offset_mm"] = start_offset_mm or 0.0
            result.data["end_offset_mm"] = end_offset_mm or 0.0
        return result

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
        """Mock hem: one feature, one bend per edge point."""
        result = self._mock_add_bends(
            "add_hem",
            "Hem",
            edge_points_mm,
            check_hem_inputs(
                hem_type, position, length_mm, gap_mm, angle_deg, radius_mm
            )
            or check_hem_width_inputs(inset_start_mm, inset_end_mm, miter_gap_mm),
        )
        if result.data is not None:
            inset = bool(inset_start_mm or inset_end_mm)
            result.data["width_route"] = "split_line" if inset else "full_edge"
            result.data["miter_gap_mm"] = float(miter_gap_mm)
            if inset:
                result.data["inset_start_mm"] = float(inset_start_mm)
                result.data["inset_end_mm"] = float(inset_end_mm)
        return result

    async def add_miter_flange(
        self,
        edge_points_mm: list[list[float]],
        profile_mm: list[list[float]],
        gap_mm: float = 0.1,
        trim_side_bends: bool = False,
        position: str = "material_inside",
        bend_radius_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock miter flange: one feature, one bend per edge point."""
        return self._mock_add_bends(
            "add_miter_flange",
            "Miter Flange",
            edge_points_mm,
            check_miter_flange_inputs(profile_mm, gap_mm, position, bend_radius_mm),
        )

    async def add_closed_corner(
        self,
        face_points_mm: list[list[float]],
        corner_type: str = "overlap",
        gap_mm: float = 0.1,
        overlap_ratio: float | None = None,
        open_bend_region: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock closed corner: one corner feature, no new bends."""
        guard = self._mock_sheet_metal_error("add_closed_corner")
        if guard is not None:
            return guard
        problem = check_closed_corner_inputs(
            face_points_mm, corner_type, gap_mm, overlap_ratio
        )
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        state = self._mock_sheet_metal() or {}
        folded = bool(state["flattened"])
        state["flattened"] = False
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "features": [self._mock_sheet_metal_feature("Closed Corner")],
                "volume_before_mm3": None,
                "volume_after_mm3": None,
                "bend_count": state["bend_count"],
                "folded_first": folded,
                "faces": len(face_points_mm),
                "corner_type": corner_type,
                "gap_mm": gap_mm,
                "overlap_ratio": overlap_ratio,
                "open_bend_region": bool(open_bend_region),
                "mock": True,
            },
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
        """Mock sketched bend: one feature, one bend; the volume is kept."""
        return self._mock_add_line_bends(
            "add_sketched_bend",
            1,
            check_sketched_bend_inputs(
                face_point_mm,
                line_mm,
                fixed_point_mm,
                angle_deg,
                position,
                bend_radius_mm,
            ),
            {},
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
        """Mock jog: two sketched bends, as the real adapter builds it."""
        problem = check_sketched_bend_inputs(
            face_point_mm, line_mm, fixed_point_mm, angle_deg, position, bend_radius_mm
        ) or check_jog_inputs(offset_mm, offset_reference, angle_deg)
        return self._mock_add_line_bends(
            "add_jog", 2, problem, {"route": "two_sketched_bends"}
        )

    def _mock_add_line_bends(
        self, operation: str, count: int, problem: str | None, extra: dict[str, Any]
    ) -> AdapterResult[dict[str, Any]]:
        guard = self._mock_sheet_metal_error(operation)
        if guard is not None:
            return guard
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        state = self._mock_sheet_metal() or {}
        folded = bool(state["flattened"])
        state["flattened"] = False
        names = [self._mock_sheet_metal_feature("Sketched Bend") for _ in range(count)]
        state["bend_count"] += count
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "features": names,
                "volume_before_mm3": None,
                "volume_after_mm3": None,
                "bend_count": state["bend_count"],
                "folded_first": folded,
                **extra,
                "mock": True,
            },
        )

    def _mock_fold_result(
        self, operation: str, kind: str, names: list[str]
    ) -> AdapterResult[dict[str, Any]]:
        state = self._mock_sheet_metal() or {}
        folded = bool(state["flattened"])
        state["flattened"] = False
        state["unfolded"] = names if kind == "Unfold" else []
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "features": [self._mock_sheet_metal_feature(kind)],
                "volume_before_mm3": None,
                "volume_after_mm3": None,
                "bend_count": state["bend_count"],
                "folded_first": folded,
                "bends": names,
                "body_box_mm": None,
                "mock": True,
            },
        )

    def _mock_bend_names(self) -> list[str]:
        state = self._mock_sheet_metal() or {}
        return [f"Bend{n}" for n in range(1, int(state["bend_count"]) + 1)]

    async def add_unfold(
        self,
        fixed_face_point_mm: list[float],
        bend_points_mm: list[list[float]] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock unfold: the mock names its bends Bend1..; a point picks the next one."""
        guard = self._mock_sheet_metal_error("add_unfold")
        if guard is not None:
            return guard
        problem = check_fold_inputs(fixed_face_point_mm, bend_points_mm)
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        bends = self._mock_bend_names()
        names = bends[: len(bend_points_mm)] if bend_points_mm else bends
        if not names:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="The part has no bends to unfold",
            )
        return self._mock_fold_result("add_unfold", "Unfold", names)

    async def add_fold(
        self,
        fixed_face_point_mm: list[float],
        bend_names: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock fold: refolds the last unfold's bends, or the ones named."""
        guard = self._mock_sheet_metal_error("add_fold")
        if guard is not None:
            return guard
        problem = check_fold_inputs(fixed_face_point_mm, bend_names=bend_names)
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        state = self._mock_sheet_metal() or {}
        names = list(bend_names) if bend_names else list(state.get("unfolded") or [])
        if not names:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    "The part has no Unfold to fold back; call add_unfold first, "
                    "or give bend_names"
                ),
            )
        missing = [n for n in names if n not in self._mock_bend_names()]
        if missing:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"{missing[0]!r} is not a bend of the part; its bends: "
                    f"{', '.join(self._mock_bend_names()) or 'none'}"
                ),
            )
        return self._mock_fold_result("add_fold", "Fold", names)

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
        """Mock convert: the part becomes sheet metal, one bend per edge point."""
        guard = self._mock_doc_error({"Part"}, "convert_to_sheet_metal")
        if guard is not None:
            return guard
        problem = check_convert_inputs(
            fixed_face_point_mm,
            thickness_mm,
            bend_radius_mm,
            bend_edge_points_mm,
            rip_gap_mm,
            corner_type,
            overlap_ratio,
        )
        if problem is None and self._mock_sheet_metal() is not None:
            problem = (
                "The active part is already sheet metal; convert_to_sheet_metal "
                "needs a solid part"
            )
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        self._sheet_metal[self._mock_doc_key()] = {
            "thickness_mm": float(thickness_mm),
            "bend_radius_mm": float(bend_radius_mm),
            "calculation": bend_calculation_spec("k_factor", 0.5),
            "gauge_table_path": None,
            "gauge": None,
            "flattened": False,
            "bend_count": len(bend_edge_points_mm),
            "counts": {},
        }
        features = [
            self._mock_sheet_metal_feature("Sheet-Metal"),
            self._mock_sheet_metal_feature("Convert-Solid"),
        ]
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "features": features,
                "bends": self._mock_bend_names(),
                "bend_count": len(bend_edge_points_mm),
                "thickness_mm": float(thickness_mm),
                "bend_radius_mm": float(bend_radius_mm),
                "corner_type": corner_type,
                "body_box_mm": None,
                "volume_before_mm3": None,
                "volume_after_mm3": None,
                "mock": True,
            },
        )

    async def insert_forming_tool(
        self,
        tool: str,
        face_point_mm: list[float],
        rotation_deg: float = 0.0,
        flip: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock forming tool: any name, or a path ending .sldftp."""
        guard = self._mock_sheet_metal_error("insert_forming_tool")
        if guard is not None:
            return guard
        problem = check_forming_tool_inputs(tool, face_point_mm, rotation_deg)
        text = str(tool).strip()
        if problem is None and ("\\" in text or "/" in text or "." in text):
            if not text.lower().endswith(FORM_TOOL_SUFFIX):
                problem = (
                    f"{text!r} is not a forming tool; give a {FORM_TOOL_SUFFIX} part"
                )
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        state = self._mock_sheet_metal() or {}
        folded = bool(state["flattened"])
        state["flattened"] = False
        name = self._mock_sheet_metal_feature(ntpath_stem(text))
        state.setdefault("forms", []).append(name)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "features": [name],
                "tool_path": text,
                "rotation_deg": float(rotation_deg),
                "flip": bool(flip),
                "body_count": 1,
                "volume_before_mm3": None,
                "volume_after_mm3": None,
                "bend_count": state["bend_count"],
                "folded_first": folded,
                "mock": True,
            },
        )

    async def pattern_forming_tool(
        self,
        feature_name: str,
        direction: list[float],
        spacing_mm: float,
        count: int,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock pattern: needs a form tool feature this mock placed."""
        guard = self._mock_sheet_metal_error("pattern_forming_tool")
        if guard is not None:
            return guard
        problem = check_pattern_inputs(feature_name, direction, spacing_mm, count)
        state = self._mock_sheet_metal() or {}
        forms = state.get("forms") or []
        if problem is None and feature_name not in forms:
            problem = (
                f"No form tool feature named {feature_name!r}; its form tool "
                f"features: {', '.join(forms) or 'none'}"
            )
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        folded = bool(state["flattened"])
        state["flattened"] = False
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "features": [self._mock_sheet_metal_feature("LPattern")],
                "route": "linear_pattern",
                "seed": feature_name,
                "count": int(count),
                "spacing_mm": float(spacing_mm),
                "body_count": 1,
                "volume_before_mm3": None,
                "volume_after_mm3": None,
                "bend_count": state["bend_count"],
                "folded_first": folded,
                "mock": True,
            },
        )

    def _mock_edge_flange(self, operation: str, name: str) -> AdapterResult[Any] | None:
        """Error unless ``name`` is an edge flange this mock built."""
        guard = self._mock_sheet_metal_error(operation)
        if guard is not None:
            return guard
        flanges = [n for n, f in self._features.items() if f.type == "Edge-Flange"]
        if name not in flanges:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"No edge flange named {name!r}; the part's edge flanges: "
                    f"{', '.join(flanges) or 'none'}"
                ),
            )
        return None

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
        """Mock profile edit: echoes the change on an edge flange it built."""
        problem = check_edit_inputs(
            start_offset_mm,
            end_offset_mm,
            length_mm,
            profile_mm,
            relief_type,
            relief_width_mm,
            relief_depth_mm,
        )
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        guard = self._mock_edge_flange("edit_flange_profile", feature_name)
        if guard is not None:
            return guard
        state = self._mock_sheet_metal() or {}
        folded = bool(state["flattened"])
        state["flattened"] = False
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "features": [feature_name],
                "volume_before_mm3": None,
                "volume_after_mm3": None,
                "bend_count": state["bend_count"],
                "folded_first": folded,
                "start_offset_mm": start_offset_mm,
                "end_offset_mm": end_offset_mm,
                "length_mm": length_mm,
                "profile_mm": profile_mm,
                "relief_type": relief_type or "default",
                "relief_width_mm": relief_width_mm,
                "relief_depth_mm": relief_depth_mm,
                "mock": True,
            },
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
        """Mock per-flange radius: the part default is left alone."""
        problem = check_bend_radius_inputs(radius_mm) or (
            check_bend_calculation(
                bend_calculation,
                k_factor,
                bend_allowance_mm,
                bend_deduction_mm,
                bend_table_path,
            )
            if bend_calculation is not None
            else None
        )
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        guard = self._mock_edge_flange("set_bend_radius", feature_name)
        if guard is not None:
            return guard
        state = self._mock_sheet_metal() or {}
        folded = bool(state["flattened"])
        state["flattened"] = False
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "features": [feature_name],
                "volume_before_mm3": None,
                "volume_after_mm3": None,
                "bend_count": state["bend_count"],
                "folded_first": folded,
                "bend_radius_mm": float(radius_mm),
                "bend_calculation": bend_calculation_spec(
                    bend_calculation,
                    k_factor,
                    bend_allowance_mm,
                    bend_deduction_mm,
                    bend_table_path,
                )
                if bend_calculation is not None
                else None,
                "part_bend_radius_mm": state["bend_radius_mm"],
                "mock": True,
            },
        )

    async def apply_gauge_table(
        self,
        gauge_table_path: str,
        gauge: str,
        bend_radius_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock gauge table: records the gauge; thickness stays the mock's."""
        guard = self._mock_sheet_metal_error("apply_gauge_table")
        if guard is not None:
            return guard
        problem = check_gauge_inputs(gauge_table_path, gauge, bend_radius_mm)
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        state = self._mock_sheet_metal() or {}
        folded = bool(state["flattened"])
        state["flattened"] = False
        state["gauge"] = {"gauge_table_path": gauge_table_path, "gauge": gauge}
        if bend_radius_mm is not None:
            state["bend_radius_mm"] = float(bend_radius_mm)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "features": ["Base-Flange1"],
                "gauge_table_path": gauge_table_path,
                "gauge": gauge,
                "route": "gauge_table",
                "thickness_mm": state["thickness_mm"],
                "bend_radius_mm": state["bend_radius_mm"],
                "k_factor": state["calculation"].get("k_factor"),
                "bends_changed": state["bend_count"],
                "body_count": 1,
                "volume_before_mm3": None,
                "volume_after_mm3": None,
                "folded_first": folded,
                "parameters": self._mock_sheet_metal_parameters(),
                "mock": True,
            },
        )

    async def check_flat_pattern(self) -> AdapterResult[dict[str, Any]]:
        """Mock flat check: no geometry, so no overlap; the part ends folded."""
        guard = self._mock_sheet_metal_error("check_flat_pattern")
        if guard is not None:
            return guard
        state = self._mock_sheet_metal() or {}
        was_flat = bool(state["flattened"])
        state["flattened"] = False
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "flat_box_mm": None,
                "flat_extents_mm": None,
                "overlaps": False,
                "crossings": 0,
                "overlapping_features": [],
                "was_flat": was_flat,
                "folded": True,
                "volume_mm3": None,
                "mock": True,
            },
        )

    async def insert_model_dimensions(
        self,
        view_name: str | None = None,
        include_hole_wizard: bool = True,
        features: list[str] | None = None,
        marked_only: bool | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock importing model dimensions: three per view, never twice.

        Mirrors the live result shape (``views``, ``dimensions_added``,
        ``unique_dimensions``, ``skipped_pictorial_views``, ``method``,
        ``autodimension_status``) and its refusals.
        """
        await asyncio.sleep(self._delays["model_operation"] / 2)
        guard = self._mock_doc_error({"Drawing"}, "insert_model_dimensions")
        if guard is not None:
            return guard
        names = [view_name] if view_name else list(self._drawing_views)
        unknown = [n for n in names if n not in self._drawing_views]
        if unknown or not names:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"No view named {unknown[0]!r}. Views: "
                    f"{', '.join(self._drawing_views) or 'none'}"
                    if unknown
                    else "No drawing views found to dimension; add views with "
                    "create_technical_drawing or create_drawing_view"
                ),
            )
        from .solidworks.documentation import feature_names

        try:
            owners = feature_names(features)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        inserted_names = []
        removed_count = 0
        if not hasattr(self, "_view_dimensions"):
            self._view_dimensions: dict[str, int] = {}
        per_view = []
        for name in names:
            before = self._view_dimensions.get(name, 0)
            existing = self._imported_dimensions.setdefault(name, set())
            number = 3 * self._drawing_views.index(name) + 1
            candidates = [f"D{number}@Sketch1", f"D{number}@Boss-Extrude1"]
            if not marked_only:
                candidates.append(f"D{number + 1}@Sketch1")
            for candidate in candidates:
                if candidate in existing:
                    continue
                if owners and candidate.split("@")[1].casefold() not in owners:
                    removed_count += 1
                    continue
                existing.add(candidate)
                inserted_names.append(candidate)
            after = len(existing)
            self._view_dimensions[name] = after
            per_view.append(
                {
                    "view": name,
                    "dimensions_before": before,
                    "dimensions_after": after,
                    "dimensions_added": after - before,
                    "duplicates_removed": 0,
                }
            )
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "views": per_view,
                "dimensions_added": sum(v["dimensions_added"] for v in per_view),
                "inserted_names": inserted_names,
                "removed_count": removed_count,
                "unique_dimensions": sum(self._view_dimensions.values()),
                "skipped_pictorial_views": [],
                "method": "insert_model_annotations",
                "autodimension_status": None,
            },
        )

    async def arrange_dimensions(
        self, view_name: str | None = None
    ) -> AdapterResult[dict[str, Any]]:
        """Mock arranging drawing dimensions: reports a clean layout."""
        guard = self._mock_doc_error({"Drawing"}, "arrange_dimensions")
        if guard is not None:
            return guard
        if view_name and view_name not in self._drawing_views:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"No view named {view_name!r}. Views: "
                    f"{', '.join(self._drawing_views) or 'none'}"
                ),
            )
        counts = getattr(self, "_view_dimensions", {})
        total = sum(n for v, n in counts.items() if not view_name or v == view_name)
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "dimensions": total,
                "moved": total,
                "unplaced": [],
                "overlaps_before": total,
                "overlaps_after": 0,
                "remaining_overlaps": [],
                "sheet_size_m": [0.42, 0.297],
            },
        )

    async def insert_bom_table(
        self,
        view_name: str,
        template_path: str | None = None,
        bom_type: str = "top_level_only",
        x_mm: float | None = None,
        y_mm: float | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock inserting a BOM table."""
        guard = self._mock_doc_error({"Drawing"}, "insert_bom_table")
        if guard is not None:
            return guard
        if bom_type not in {"top_level_only", "parts_only", "indented"}:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="bom_type must be top_level_only, parts_only or indented",
            )
        if view_name not in self._drawing_views:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=(
                    f"No view named {view_name!r}. Views: "
                    f"{', '.join(self._drawing_views) or 'none'}"
                ),
            )
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "view": view_name,
                "bom_type": bom_type,
                "template": template_path,
                "row_count": 2,
                "table_box_mm": [0.0, 0.0, 60.0, 15.0],
                "moved_onto_sheet": False,
            },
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
        """Mock adding a feature control frame; refuses what the real one refuses."""
        guard = self._mock_doc_error({"Drawing"}, "add_gtol")
        if guard is not None:
            return guard
        problem = gtol_problem(characteristic, tolerance, material_condition, datums)
        if problem is not None:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "characteristic": characteristic,
                "tolerance": f"{tolerance:g}",
                "diameter_zone": diameter_zone,
                "material_condition": material_condition,
                "datums": [d.strip().upper() for d in datums or []],
                "attached": (
                    dimension[1] if dimension is not None else attach_at_mm is not None
                ),
                "position_mm": None if dimension is not None else [x_mm, y_mm],
                "layout": None,
            },
        )

    async def add_datum_tag(
        self,
        label: str,
        attach_at_mm: tuple[float, float],
        x_mm: float,
        y_mm: float,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock adding a datum tag; refuses what the real one refuses."""
        guard = self._mock_doc_error({"Drawing"}, "add_datum_tag")
        if guard is not None:
            return guard
        letter = label.strip().upper()
        if len(letter) != 1 or not letter.isalpha():
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error="label must be a single letter, e.g. 'A'",
            )
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={"label": letter, "position_mm": [x_mm, y_mm]},
        )

    async def set_sheet_scale(
        self, numerator: float, denominator: float
    ) -> AdapterResult[dict[str, Any]]:
        """Mock setting the sheet scale."""
        guard = self._mock_doc_error({"Drawing"}, "set_sheet_scale")
        if guard is not None:
            return guard
        if numerator <= 0 or denominator <= 0:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="Scale values must be positive"
            )
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "sheet": "Sheet1",
                "scale": f"{numerator:g}:{denominator:g}",
                "requested": f"{numerator:g}:{denominator:g}",
            },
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
        """Mock standard A3 drawing: validates inputs, writes nothing to disk."""
        if not os.path.isfile(model_path):
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"Model file not found: {model_path}",
            )
        stem = os.path.splitext(os.path.basename(model_path))[0]
        number = drawing_number or f"{stem.upper().replace(' ', '-')}-Rev{revision}-01"
        from .solidworks.drawing_standard import check_file_name

        try:
            check_file_name(number)
        except ValueError as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))
        out_dir = output_dir or os.path.dirname(model_path)
        views = {
            "Drawing View1": {"role": "front", "caption": "FRONT VIEW"},
            "Drawing View2": {"role": "plan", "caption": "TOP VIEW"},
            "Drawing View3": {"role": "side", "caption": "SIDE VIEW"},
        }
        if include_isometric:
            views["Drawing View4"] = {"role": "iso", "caption": "ISOMETRIC VIEW"}
        self._operation_count += 1
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "scale": "1:1",
                "isometric_scale": "1:1" if include_isometric else None,
                "views": views,
                "hidden_lines_visible": {
                    n: True for n, v in views.items() if v["role"] != "iso"
                },
                "bom": {"bom_type": "top_level_only", "table_box_mm": None}
                if include_bom
                else None,
                "overlap_check": {"overlaps_after": 0, "annotation_overlaps": []},
                "drawing_number": number,
                "drawing_path": os.path.join(out_dir, f"{number}.SLDDRW"),
                "pdf_path": os.path.join(out_dir, f"{number}.pdf"),
                "properties_written": {
                    "model": {"Description": title or stem}
                    if write_model_properties
                    else {},
                    "drawing": {"DrawnBy": author, "Revision": revision},
                },
                "notes": ["NOTES", *[n.upper() for n in (notes or [])]],
                "title_block": {
                    "drawing number": {"found": True, "fits": True},
                    "title": {"found": True, "fits": True},
                },
                "mock": True,
            },
        )
