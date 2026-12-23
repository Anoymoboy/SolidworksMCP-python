"""Engineering-data tools: dimensions, measurement, material, properties, flat pattern.

These read and edit the data a drawing, BOM or analysis is built from. Every tool
calls a real adapter method (``adapters/solidworks/documentation.py``) and returns
the adapter's own result - nothing here is simulated.
"""

from __future__ import annotations

from typing import Any, Literal

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import AdapterResult, SolidWorksAdapter
from ..adapters.solidworks import appearance as _ap
from ..adapters.solidworks import material_library as _ml
from ..adapters.solidworks import model_notes as _mn
from .input_compat import CompatInput
from .tool_boundary import (
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

# Formats ExportToDWG2 writes a flat pattern to.
_FLAT_PATTERN_SUFFIXES = (".dxf", ".dwg")


class ListModelDimensionsInput(CompatInput):
    """Input schema for listing model dimensions.

    Attributes:
        feature_name (str | None): Only this feature's dimensions.
    """

    feature_name: str | None = Field(
        default=None,
        description="Only list this feature's dimensions, e.g. 'Boss-Extrude1'. "
        "Omit to list every dimension in the model.",
    )


class MeasureEntitiesInput(CompatInput):
    """Input schema for measuring entities.

    Attributes:
        entities (list[str]): One or two entity specs.
    """

    entities: list[str] = Field(
        description=(
            "One or two entities to measure. Each is 'face:x,y,z' (a point inside "
            "the face), 'edge:x,y,z', 'vertex:x,y,z', a bare 'x,y,z' (nearest "
            "edge) or a topology name like 'Edge<1>'. Coordinates are in metres. "
            "One face gives area/perimeter; one edge gives length/radius; two "
            "entities give distance and angle."
        ),
        min_length=1,
        max_length=2,
    )


class RayInput(CompatInput):
    """One ray.

    Attributes:
        origin_mm (list[float]): Start point, mm, model coordinates.
        direction (list[float]): Direction; any length but zero.
    """

    origin_mm: list[float] = Field(
        min_length=3, max_length=3, description="Start point [x, y, z] in mm"
    )
    direction: list[float] = Field(
        min_length=3,
        max_length=3,
        description="Direction [dx, dy, dz]; any length but zero, e.g. [0, 0, -1]",
    )


class CastRaysInput(CompatInput):
    """Input schema for casting rays.

    Attributes:
        rays (list[RayInput]): The rays, 1 to 100.
    """

    rays: list[RayInput] = Field(
        min_length=1, max_length=100, description="1 to 100 rays"
    )


class GetMaterialInput(CompatInput):
    """Input schema for reading a part's material.

    Attributes:
        configuration (str | None): Configuration name.
    """

    configuration: str | None = Field(
        default=None, description="Configuration; the active one when omitted"
    )


class SetMaterialInput(CompatInput):
    """Input schema for assigning a material.

    Attributes:
        material_name (str): Exact library material name.
        database (str | None): Material library name.
        configuration (str | None): Configuration name.
    """

    material_name: str = Field(
        description="Exact library name, e.g. 'AISI 1020', '6061-T6 (SS)', 'ABS'. "
        "Use list_available_materials to find it.",
        min_length=1,
    )
    database: str | None = Field(
        default=None, description="Library; 'SOLIDWORKS Materials' when omitted"
    )
    configuration: str | None = Field(
        default=None, description="Configuration; all configurations when omitted"
    )


class RemoveMaterialInput(CompatInput):
    """Input schema for removing a material.

    Attributes:
        configuration (str | None): Configuration name.
    """

    configuration: str | None = Field(
        default=None, description="Configuration; all configurations when omitted"
    )


class CreateMaterialInput(CompatInput):
    """Input schema for a custom material.

    Attributes:
        name (str): The material's name.
        density_kg_m3 (float | None): Density.
        elastic_modulus_mpa (float | None): Elastic modulus.
        poisson_ratio (float | None): Poisson's ratio.
        shear_modulus_mpa (float | None): Shear modulus.
        yield_strength_mpa (float | None): Yield strength.
        tensile_strength_mpa (float | None): Tensile strength.
        thermal_conductivity_w_mk (float | None): Thermal conductivity.
        specific_heat_j_kgk (float | None): Specific heat.
        thermal_expansion_per_k (float | None): Thermal expansion coefficient.
        classification (str): The folder the material is listed under.
        library (str): The library written to.
        based_on (str | None): A library material whose properties are copied.
        apply (bool): Assign the material to the active part.
        replace (bool): Overwrite a material of the same name.
    """

    name: str = Field(
        description="The material's name, e.g. 'Supplier 6082'", min_length=1
    )
    density_kg_m3: float | None = Field(
        default=None,
        gt=0,
        description="Density in kg/m^3; required unless based_on is given",
    )
    elastic_modulus_mpa: float | None = Field(
        default=None, gt=0, description="Elastic modulus in MPa (steel ~200000)"
    )
    poisson_ratio: float | None = Field(
        default=None, gt=0, lt=0.5, description="Poisson's ratio (steel ~0.29)"
    )
    shear_modulus_mpa: float | None = Field(
        default=None, gt=0, description="Shear modulus in MPa"
    )
    yield_strength_mpa: float | None = Field(
        default=None, gt=0, description="Yield strength in MPa"
    )
    tensile_strength_mpa: float | None = Field(
        default=None, gt=0, description="Tensile strength in MPa"
    )
    thermal_conductivity_w_mk: float | None = Field(
        default=None, gt=0, description="Thermal conductivity in W/(m K)"
    )
    specific_heat_j_kgk: float | None = Field(
        default=None, gt=0, description="Specific heat in J/(kg K)"
    )
    thermal_expansion_per_k: float | None = Field(
        default=None, description="Thermal expansion coefficient in 1/K (steel ~1.2e-5)"
    )
    classification: str = Field(
        default="Custom", min_length=1, description="The folder it is listed under"
    )
    library: str = Field(
        default="MCP Materials",
        min_length=1,
        description="Library name; only libraries this server wrote are changed",
    )
    based_on: str | None = Field(
        default=None,
        description="A library material, e.g. 'AISI 1020', whose properties are "
        "copied first; the values given replace them",
    )
    apply: bool = Field(
        default=True, description="Assign the material to the active part"
    )
    replace: bool = Field(
        default=False, description="Overwrite a material of the same name"
    )


class DeleteMaterialInput(CompatInput):
    """Input schema for deleting a custom material.

    Attributes:
        name (str): The material's name.
        library (str): The library it is in.
    """

    name: str = Field(description="The material's name", min_length=1)
    library: str = Field(
        default="MCP Materials", min_length=1, description="The library it is in"
    )


class FindAppearancesInput(CompatInput):
    """Input schema for searching the appearance library.

    Attributes:
        search (str | None): Words in the name or folder.
    """

    search: str | None = Field(
        default=None,
        description="Words in the name or folder, e.g. 'brushed aluminum' or 'wood'; "
        "all appearances when omitted",
    )


class ApplyAppearanceInput(CompatInput):
    """Input schema for applying a library appearance.

    Attributes:
        appearance (str): Library name, folder/name, or a .p2m path.
        scope (str): part, body or face.
        point_mm (list[float] | None): A point on the body or face.
    """

    appearance: str = Field(
        min_length=1,
        description="Library name ('brushed aluminum'), with its folder when "
        "several share it ('aluminum/brushed aluminum'), or a full .p2m path; "
        "find_appearances lists them",
    )
    scope: Literal["part", "body", "face"] = Field(
        default="part",
        description="The whole part, or the body or face through point_mm",
    )
    point_mm: list[float] | None = Field(
        default=None,
        min_length=3,
        max_length=3,
        description="A point [x, y, z] mm on the body or face; not for the part",
    )


class ListAppearancesInput(CompatInput):
    """Input schema for listing the part's library appearances (no fields)."""


class RemoveAppearanceInput(CompatInput):
    """Input schema for removing library appearances.

    Attributes:
        appearance (str | None): The appearance; all when omitted.
    """

    appearance: str | None = Field(
        default=None,
        description="The appearance's name or .p2m path; every appearance when omitted",
    )


class SetAppearanceInput(CompatInput):
    """Input schema for a colour.

    Attributes:
        color (str | list[float] | None): ``#RRGGBB``, ``[r, g, b]`` or none.
        scope (str): ``part``, ``body`` or ``face``.
        point_mm (list[float] | None): A point on the body or face.
        transparency (float): 0 opaque to 1 clear.
    """

    color: str | list[float] | None = Field(
        description='"#RRGGBB" (e.g. "#C0C0C0"), [r, g, b] from 0 to 255, or '
        "\"none\" to remove a body's or face's own colour",
    )
    scope: str = Field(
        default="part", description="What to colour: 'part', 'body' or 'face'"
    )
    point_mm: list[float] | None = Field(
        default=None,
        description="Model point [x, y, z] in mm on the body or face (list_faces "
        "gives points); not used for the part",
        json_schema_extra={"items": {"type": "number"}},
    )
    transparency: float = Field(default=0.0, description="0 opaque to 1 clear")

    def model_post_init(self, __context: Any) -> None:
        request = _ap.appearance_request(
            self.color, self.scope, self.point_mm, self.transparency
        )
        self.scope = request["scope"]


class AddModelNoteInput(CompatInput):
    """Input schema for a note on the 3D model.

    Attributes:
        text (str): The note.
        position_mm (list[float]): Where the note sits, model mm.
        face_point_mm (list[float] | None): A point on the face to point at.
    """

    text: str = Field(description="The note, e.g. 'MACHINE THIS FACE'")
    position_mm: list[float] = Field(
        description="Model point [x, y, z] in mm where the note text sits",
        json_schema_extra={"items": {"type": "number"}},
    )
    face_point_mm: list[float] | None = Field(
        default=None,
        description="Model point [x, y, z] in mm on a face: the note gets a leader "
        "to it (list_faces gives points)",
        json_schema_extra={"items": {"type": "number"}},
    )

    def model_post_init(self, __context: Any) -> None:
        request = _mn.note_request(self.text, self.position_mm, self.face_point_mm)
        self.text = request["text"]


class ListModelAnnotationsInput(CompatInput):
    """Input schema for listing model annotations (nothing to give)."""


class DeleteModelAnnotationInput(CompatInput):
    """Input schema for deleting a model annotation.

    Attributes:
        name (str): The annotation's name.
    """

    name: str = Field(
        description="The annotation's name, as list_model_annotations gives it, "
        "e.g. 'DetailItem1'"
    )

    def model_post_init(self, __context: Any) -> None:
        self.name = _mn.annotation_name(self.name)


class ListMaterialsInput(CompatInput):
    """Input schema for listing materials.

    Attributes:
        search (str | None): Substring filter.
    """

    search: str | None = Field(
        default=None,
        description="Case-insensitive filter on material name or classification, "
        "e.g. 'steel' or '6061'",
    )


class CustomPropertiesInput(CompatInput):
    """Input schema for reading custom properties.

    Attributes:
        configuration (str | None): Configuration name.
    """

    configuration: str | None = Field(
        default=None,
        description="Configuration-specific properties; file-level (what title "
        "blocks usually read) when omitted",
    )


class CutListPropertiesInput(CompatInput):
    """Input schema for reading cut-list properties (nothing to give)."""


class SetCustomPropertyInput(CompatInput):
    """Input schema for writing one custom property.

    Attributes:
        name (str): Property name.
        value (str): Property value.
        configuration (str | None): Configuration name.
    """

    name: str = Field(
        description="Property name, e.g. 'PartNo', 'Description', 'DrawnBy'",
        min_length=1,
    )
    value: str = Field(description='Text value; may be a $PRP:"SW-Mass" style link')
    configuration: str | None = Field(
        default=None, description="Configuration; file-level when omitted"
    )


class ExportFlatPatternInput(CompatInput):
    """Input schema for sheet-metal flat-pattern export.

    Attributes:
        file_path (str): Output .dxf or .dwg path.
    """

    file_path: str = Field(description="Output path ending in .dxf or .dwg")

    def model_post_init(self, __context: Any) -> None:
        """Refuse an output path that is not a DXF or DWG file.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.

        Raises:
            ValueError: When ``file_path`` does not end in ``.dxf`` or ``.dwg``.
        """
        if not self.file_path.lower().endswith(_FLAT_PATTERN_SUFFIXES):
            raise ValueError(
                f"file_path must end in .dxf or .dwg, got {self.file_path!r}"
            )


def _success(result: AdapterResult[Any], message: str) -> dict[str, Any]:
    """Shape a successful adapter result as the standard tool response.

    Args:
        result: The adapter's successful result.
        message: What was done, for the ``message`` field.

    Returns:
        dict[str, Any]: ``status``, ``message``, ``data`` and ``execution_time``.
    """
    return {
        "status": "success",
        "message": message,
        "data": result.data,
        "execution_time": result.execution_time,
    }


async def register_engineering_data_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register engineering-data tools with FastMCP.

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
    async def list_model_dimensions(
        input_data: ListModelDimensionsInput | None = None,
    ) -> dict[str, Any]:
        """List every dimension in the active part or assembly with its full name and value.

        Use it to find a dimension in an existing model before changing it: each
        `full_name` (e.g. "D1@Sketch1") is the name `get_dimension` and `set_dimension`
        take. Needs: an open part or assembly. Read-only. Returns: `data`, one entry per
        dimension with `full_name`, `feature`, `value` (document units), `system_value`
        (metres or radians), `type` (`length`, `angle` or `count`: `set_dimension` takes
        mm, degrees or a whole number for it) and `read_only`.

        Args:
            input_data: Nothing is required: give `feature_name` to list one
                feature's dimensions, or omit it for every dimension.

        Returns:
            dict[str, Any]: The dimensions.
        """
        input_data = normalize_input(input_data, ListModelDimensionsInput)
        _supports("list_model_dimensions")
        result = await adapter.list_model_dimensions(input_data.feature_name)
        require_success(result, context="Failed to list model dimensions")
        return _success(result, f"Listed {len(result.data or [])} dimension(s)")

    @mcp.tool()
    async def measure_entities(input_data: MeasureEntitiesInput) -> dict[str, Any]:
        """Measure faces, edges or vertices of the active model with SolidWorks' Measure tool.

        One face gives area and perimeter; one edge its length, and radius and diameter
        for an arc; two entities give the distance and angle between them. Use it to
        check a feature's size or position; for the whole model, use `verify_model`.
        Needs: an open part or assembly. Read-only. It clears the selection afterwards.
        Returns: `data` with `selected` and the values in metres, square metres and
        radians (`distance_m`, `angle_rad`, `length_m`, `radius_m`, `diameter_m`,
        `area_m2`, `perimeter_m`; for two entities `is_parallel`).

        Args:
            input_data: What to measure. `entities` (one or two) is required, each
                "face:x,y,z", "edge:x,y,z", "vertex:x,y,z" (a point on it, in metres)
                or a name like "Edge<1>".

        Returns:
            dict[str, Any]: The measurements.
        """
        input_data = normalize_input(input_data, MeasureEntitiesInput)
        _supports("measure_entities")
        result = await adapter.measure_entities(input_data.entities)
        require_success(result, context="Failed to measure")
        return _success(result, f"Measured {', '.join(input_data.entities)}")

    @mcp.tool()
    async def cast_rays(input_data: CastRaysInput) -> dict[str, Any]:
        """Cast rays at the active part: what a line hits, wall thickness, inside or out.

        Each ray (`origin_mm`, `direction`) returns every face it crosses,
        nearest first: `point_mm`, `distance_mm` along the ray, `entering`
        (into material) or `leaving`, the face's outward `normal` and
        `face_area_mm2`. Per ray, `material_mm` is the length inside material
        (a wall's thickness along the ray) and `starts_inside` says whether
        the origin is inside the part. A hit point works as a face point for
        the tools that take one. Read-only. Needs: an active part with a solid
        body. Returns: `data` with `rays` and `hit_count`.

        Args:
            input_data: `rays`, 1 to 100, each with `origin_mm` and `direction`.

        Returns:
            dict[str, Any]: The hits per ray.
        """
        input_data = normalize_input(input_data, CastRaysInput)
        _supports("cast_rays")
        result = await adapter.cast_rays([ray.model_dump() for ray in input_data.rays])
        require_success(result, context="Failed to cast the rays")
        data = result.data or {}
        return _success(
            result,
            f"Cast {len(input_data.rays)} ray(s): {data.get('hit_count', 0)} hit(s)",
        )

    @mcp.tool()
    async def get_material(
        input_data: GetMaterialInput | None = None,
    ) -> dict[str, Any]:
        """Report the material assigned to the active part.

        Use it before `calculate_mass_properties` or `verify_model` with a mass: without
        a material SolidWorks uses a default density. Needs: an open, active part (any
        other document is `wrong_document_type`). Read-only. Returns: `data` with
        `material` (null when none is assigned) and `database`.

        Args:
            input_data: Nothing is required: `configuration` defaults to the active
                one.

        Returns:
            dict[str, Any]: The material.
        """
        input_data = normalize_input(input_data, GetMaterialInput)
        _supports("get_material")
        result = await adapter.get_material(input_data.configuration)
        require_success(result, context="Failed to read the material")
        material = (result.data or {}).get("material")
        return _success(
            result, f"Material: {material}" if material else "No material assigned"
        )

    @mcp.tool()
    async def set_material(input_data: SetMaterialInput) -> dict[str, Any]:
        """Assign a library material to the active part, e.g. "AISI 1020" or "6061-T6 (SS)".

        The material sets the mass and what a title block's Material field shows. The
        name must match the library exactly; find it with `list_available_materials`.
        The material is read back, so success means it applied. Needs: an open, active
        part. Changes: the part's material. Returns: `data` with `material`, `database`
        and `configuration`.

        Args:
            input_data: The material. `material_name` is required; `database`
                ("SOLIDWORKS Materials") and `configuration` (all) have defaults.

        Returns:
            dict[str, Any]: The material assigned.
        """
        input_data = normalize_input(input_data, SetMaterialInput)
        _supports("set_material")
        result = await adapter.set_material(
            input_data.material_name, input_data.database, input_data.configuration
        )
        require_success(result, context="Failed to assign the material")
        return _success(result, f"Assigned {input_data.material_name}")

    @mcp.tool()
    async def remove_material(
        input_data: RemoveMaterialInput | None = None,
    ) -> dict[str, Any]:
        """Take the material off the active part, so it has none again.

        The mass then comes from the default density, 1000 kg/m^3, and a
        title block's Material field is empty. The removal is read back.
        Needs: an open, active part. Changes: the part's material. Returns:
        `data` with `removed` (the material it had, or null), `material`
        (null) and `configuration`.

        Args:
            input_data: Optional `configuration`; all configurations when
                omitted.

        Returns:
            dict[str, Any]: The material removed.
        """
        input_data = normalize_input(
            input_data or RemoveMaterialInput(), RemoveMaterialInput
        )
        _supports("remove_material")
        result = await adapter.remove_material(input_data.configuration)
        require_success(result, context="Failed to remove the material")
        removed = (result.data or {}).get("removed")
        return _success(
            result,
            f"Removed {removed}" if removed else "The part had no material; none now",
        )

    @mcp.tool()
    async def create_material(input_data: CreateMaterialInput) -> dict[str, Any]:
        """Create a custom material (density, strength, thermal values) and assign it.

        For a material no library holds. It is written to a library this server
        owns ("MCP Materials" by default) in the custom material folder set in
        SOLIDWORKS, and SOLIDWORKS uses it at once. `based_on` copies a library
        material's properties first. By default it is assigned to the active part
        and read back, with the density measured from mass / volume. Libraries the
        server did not write are never changed. Needs: a custom material folder
        set in SOLIDWORKS; an active part when `apply`. Changes: the library file
        and the part's material. Returns: `data` with `material`, `library`,
        `path`, `properties`, `materials`, `assigned` and `density_read_kg_m3`.

        Args:
            input_data: The material. `name` and `density_kg_m3` (or
                `based_on`) are required; the rest have defaults.

        Returns:
            dict[str, Any]: The material written and assigned.
        """
        input_data = normalize_input(input_data, CreateMaterialInput)
        _supports("create_material")
        properties = {
            field: getattr(input_data, field)
            for field in _ml.FIELDS
            if getattr(input_data, field) is not None
        }
        result = await adapter.create_material(
            input_data.name,
            properties,
            input_data.classification,
            input_data.library,
            input_data.based_on,
            input_data.apply,
            input_data.replace,
        )
        require_success(result, context="Failed to create the material")
        data = result.data or {}
        message = f"Wrote {data.get('material')} to {data.get('library')}"
        if data.get("applied"):
            message += (
                f" and assigned it; density {data.get('density_read_kg_m3')} kg/m^3"
            )
        return _success(result, message)

    @mcp.tool()
    async def delete_material(input_data: DeleteMaterialInput) -> dict[str, Any]:
        """Delete a custom material from a library this server wrote.

        A part keeps the material's name until it is given another. The library
        file goes once it is empty. Needs: the material in such a library.
        Changes: the library file. Returns: `data` with `deleted`, `library`,
        `path` and `materials` (the names left).

        Args:
            input_data: `name` is required; `library` ("MCP Materials") has a
                default.

        Returns:
            dict[str, Any]: The material deleted.
        """
        input_data = normalize_input(input_data, DeleteMaterialInput)
        _supports("delete_material")
        result = await adapter.delete_material(input_data.name, input_data.library)
        require_success(result, context="Failed to delete the material")
        return _success(result, f"Deleted {input_data.name} from {input_data.library}")

    @mcp.tool()
    async def find_appearances(
        input_data: FindAppearancesInput | None = None,
    ) -> dict[str, Any]:
        """Search SOLIDWORKS's appearance library (brushed metals, plastics, wood, glass).

        Lists the library appearances (.p2m files) `apply_appearance` takes, by
        words in their name or folder. Read-only. Needs: SOLIDWORKS connected.
        Returns: `data` with `appearances` (`name`, `folder`, `file`), `count`,
        `total` and `truncated` (more than 200 found).

        Args:
            input_data: `search` (optional).

        Returns:
            dict[str, Any]: The matching appearances.
        """
        input_data = normalize_input(
            input_data or FindAppearancesInput(), FindAppearancesInput
        )
        _supports("find_appearances")
        result = await adapter.find_appearances(input_data.search)
        require_success(result, context="Failed to search the appearance library")
        data = result.data or {}
        return _success(
            result,
            f"Found {data.get('count', 0)} of {data.get('total', 0)} appearances",
        )

    @mcp.tool()
    async def apply_appearance(input_data: ApplyAppearanceInput) -> dict[str, Any]:
        """Apply a library appearance (a texture and finish, e.g. brushed aluminum).

        Puts a SOLIDWORKS library appearance on the active part, or on the body
        or face through `point_mm`. It is how the model looks, not its material
        (`set_material`); for a plain colour use `set_appearance`. The
        appearance is read back on its target. Needs: an active part. Changes:
        the part's appearances. Returns: `data` with `appearance`, `file`,
        `target` and `appearances` (all the part carries).

        Args:
            input_data: `appearance` is required; `scope` ("part") and
                `point_mm` (body and face) have defaults.

        Returns:
            dict[str, Any]: The appearance applied.
        """
        input_data = normalize_input(input_data, ApplyAppearanceInput)
        _supports("apply_appearance")
        result = await adapter.apply_appearance(
            input_data.appearance, input_data.scope, input_data.point_mm
        )
        require_success(result, context="Failed to apply the appearance")
        data = result.data or {}
        return _success(
            result, f"Applied {data.get('appearance')} to the {input_data.scope}"
        )

    @mcp.tool()
    async def list_appearances(
        input_data: ListAppearancesInput | None = None,
    ) -> dict[str, Any]:
        """List the library appearances on the active part and what each covers.

        Each appearance has its `name`, `file` and `targets`: the part, a body
        by name or a face by area. Plain colours (`set_appearance`) are not
        listed. Read-only. Needs: an active part. Returns: `data` with
        `appearances` and `count`.

        Args:
            input_data: Nothing is required.

        Returns:
            dict[str, Any]: The part's appearances.
        """
        normalize_input(input_data, ListAppearancesInput)
        _supports("list_appearances")
        result = await adapter.list_appearances()
        require_success(result, context="Failed to list the appearances")
        return _success(
            result,
            f"The part carries {(result.data or {}).get('count', 0)} appearance(s)",
        )

    @mcp.tool()
    async def remove_appearance(
        input_data: RemoveAppearanceInput | None = None,
    ) -> dict[str, Any]:
        """Remove a library appearance from the active part (every target), or all.

        The removal is read back. Needs: an active part carrying the
        appearance. Changes: the part's appearances. Returns: `data` with
        `removed` (names) and `appearances` (what is left).

        Args:
            input_data: `appearance` (optional; all when omitted).

        Returns:
            dict[str, Any]: The appearances removed.
        """
        input_data = normalize_input(
            input_data or RemoveAppearanceInput(), RemoveAppearanceInput
        )
        _supports("remove_appearance")
        result = await adapter.remove_appearance(input_data.appearance)
        require_success(result, context="Failed to remove the appearance")
        removed = (result.data or {}).get("removed") or []
        return _success(
            result,
            f"Removed {', '.join(removed)}"
            if removed
            else "The part had no appearance",
        )

    @mcp.tool()
    async def set_appearance(input_data: SetAppearanceInput) -> dict[str, Any]:
        """Colour the active part, one body or one face, e.g. "#C0C0C0" or [200, 30, 30].

        The colour is how the model looks, not its material (set_material). A
        body or face is picked by a model point on it; "none" removes its own
        colour so it shows the part's again. The colour is read back. Needs:
        an open part. Changes: the colour. Returns: `data` with `scope`,
        `color` (#RRGGBB), `rgb` and `transparency`.

        Args:
            input_data: `color` is required; `scope` (part), `point_mm` (for a
                body or face) and `transparency` (0) are optional.

        Returns:
            dict[str, Any]: The colour, read back.
        """
        input_data = normalize_input(input_data, SetAppearanceInput)
        _supports("set_appearance")
        result = await adapter.set_appearance(
            input_data.color,
            input_data.scope,
            input_data.point_mm,
            input_data.transparency,
        )
        require_success(result, context="Failed to set the colour")
        data = result.data or {}
        what = (
            f"Coloured the {data.get('scope')} {data.get('color')}"
            if data.get("color")
            else f"Removed the {data.get('scope')}'s own colour"
        )
        return _success(result, what)

    @mcp.tool()
    async def add_model_note(input_data: AddModelNoteInput) -> dict[str, Any]:
        """Put a note on the 3D part or assembly, optionally with a leader to a face.

        For notes that live on the model rather than a drawing (model-based
        definition): "MACHINE THIS FACE", a part number. On a drawing sheet
        use `add_note`. Needs: an open part or assembly. Changes: adds a
        note. Returns: `data` with the note read back (`name`, `text`,
        `position_mm`, `attached_to`, `leaders`) and every model annotation
        in `model`.

        Args:
            input_data: `text` and `position_mm` are required;
                `face_point_mm` is optional.

        Returns:
            dict[str, Any]: The note, read back.
        """
        input_data = normalize_input(input_data, AddModelNoteInput)
        _supports("add_model_note")
        result = await adapter.add_model_note(
            input_data.text, input_data.position_mm, input_data.face_point_mm
        )
        require_success(result, context="Failed to add the note")
        data = result.data or {}
        leader = " with a leader to the face" if data.get("leaders") else ""
        return _success(
            result, f"Added note {data.get('name')}{leader}: {data.get('text')}"
        )

    @mcp.tool()
    async def list_model_annotations(
        input_data: ListModelAnnotationsInput | None = None,
    ) -> dict[str, Any]:
        """List the notes and other annotations on the 3D part or assembly.

        Needs: an open part or assembly. Read-only. Returns: `data` with
        `annotations` (`name`, `type`, `text`, `position_mm`, `attached_to`,
        `leaders`) and `count`.

        Args:
            input_data: Nothing is required.

        Returns:
            dict[str, Any]: The annotations.
        """
        normalize_input(input_data, ListModelAnnotationsInput)
        _supports("list_model_annotations")
        result = await adapter.list_model_annotations()
        require_success(result, context="Failed to list the annotations")
        data = result.data or {}
        return _success(result, f"{data.get('count')} annotation(s) on the model")

    @mcp.tool()
    async def delete_model_annotation(
        input_data: DeleteModelAnnotationInput,
    ) -> dict[str, Any]:
        """Delete a note or other annotation from the 3D part or assembly by name.

        Needs: an open part or assembly with the annotation. Changes: deletes
        it. Returns: `data` with `deleted` and the annotations left.

        Args:
            input_data: `name` is required.

        Returns:
            dict[str, Any]: What was deleted and what is left.
        """
        input_data = normalize_input(input_data, DeleteModelAnnotationInput)
        _supports("delete_model_annotation")
        result = await adapter.delete_model_annotation(input_data.name)
        require_success(result, context="Failed to delete the annotation")
        data = result.data or {}
        return _success(
            result,
            f"Deleted {data.get('deleted', {}).get('name')}; {data.get('count')} left",
        )

    @mcp.tool()
    async def list_available_materials(
        input_data: ListMaterialsInput | None = None,
    ) -> dict[str, Any]:
        """List the materials in the installed SolidWorks material libraries.

        Use it to find the exact name `set_material` needs; filter with `search` (e.g.
        "steel" or "6061"). It reads every .sldmat library SolidWorks is set to use.
        Needs: SolidWorks installed. Read-only. Returns: `data`, each material's `name`,
        `classification` and `database`; the message gives the total and the folders
        read, so an empty search can be told from a missing library.

        Args:
            input_data: Nothing is required: `search` filters by name or
                classification, not case-sensitive.

        Returns:
            dict[str, Any]: The materials.
        """
        input_data = normalize_input(input_data, ListMaterialsInput)
        _supports("list_available_materials")
        result = await adapter.list_available_materials(input_data.search)
        require_success(result, context="Failed to list materials")
        searched = result.metadata or {}
        found = len(result.data or [])
        message = f"Found {found} material(s)"
        if "total" in searched:
            message += (
                f" of {searched['total']} in {'; '.join(searched.get('folders', []))}"
            )
        return _success(result, message)

    @mcp.tool()
    async def get_custom_properties(
        input_data: CustomPropertiesInput | None = None,
    ) -> dict[str, Any]:
        """Read the active document's custom properties, such as PartNo, Description or Revision.

        File-level properties (the default) are what drawing title blocks and BOMs
        usually read; give `configuration` for that configuration's own. Needs: an open,
        active document. Read-only. Returns: `data` with `properties`, each name mapped
        to its `value` and `resolved` value (a $PRP link evaluated).

        Args:
            input_data: Nothing is required: `configuration` reads that
                configuration's properties instead of the file's.

        Returns:
            dict[str, Any]: The properties.
        """
        input_data = normalize_input(input_data, CustomPropertiesInput)
        _supports("get_custom_properties")
        result = await adapter.get_custom_properties(input_data.configuration)
        require_success(result, context="Failed to read custom properties")
        count = len((result.data or {}).get("properties", {}))
        return _success(result, f"Read {count} custom propert(ies)")

    @mcp.tool()
    async def get_cut_list_properties(
        input_data: CutListPropertiesInput | None = None,
    ) -> dict[str, Any]:
        """Read the active part's cut-list properties, evaluated: a sheet metal part's flat-pattern Bounding Box Length, Width and Area, Cutting Length and Sheet Metal Thickness, or a weldment's member lengths.

        The cut list is updated first, so the values match the current part.
        Needs: an active sheet metal or weldment part. Read-only. Returns: `data`
        with `cut_lists`, each with `name`, `body_count` and `properties` mapping
        each name to its `value` (the link) and `resolved` (the number as text,
        e.g. Bounding Box Area "42963.25").

        Args:
            input_data: Nothing is required.

        Returns:
            dict[str, Any]: The cut lists.
        """
        normalize_input(input_data, CutListPropertiesInput)
        _supports("get_cut_list_properties")
        result = await adapter.get_cut_list_properties()
        require_success(result, context="Failed to read the cut list")
        lists = (result.data or {}).get("cut_lists", [])
        names = ", ".join(str(item.get("name")) for item in lists)
        return _success(result, f"Read {len(lists)} cut list(s): {names}")

    @mcp.tool()
    async def set_custom_property(input_data: SetCustomPropertyInput) -> dict[str, Any]:
        """Create or overwrite one text custom property on the active document, e.g. PartNo or DrawnBy.

        Use it to fill what a title block or BOM reads. The value is read back, so
        success means it was stored. Needs: an open, active document. Changes: writes
        the property, replacing one of the same name (save the file to keep it).
        Returns: `data` with `name`, `value`, `resolved` and `configuration`.

        Args:
            input_data: The property. `name` and `value` (text, or a link such as
                $PRP:"SW-Mass") are required; `configuration` defaults to file-level.

        Returns:
            dict[str, Any]: The property stored.
        """
        input_data = normalize_input(input_data, SetCustomPropertyInput)
        _supports("set_custom_property")
        result = await adapter.set_custom_property(
            input_data.name, input_data.value, input_data.configuration
        )
        require_success(result, context="Failed to set the custom property")
        return _success(result, f"Set custom property {input_data.name}")

    @mcp.tool()
    async def export_flat_pattern(input_data: ExportFlatPatternInput) -> dict[str, Any]:
        """Export the active sheet-metal part's flat pattern to DXF or DWG, for laser or waterjet cutting.

        It writes the flat outline only, without bend lines or sketches. A part with no
        sheet-metal body is `not_found` and nothing is written. Needs: an open, active
        sheet-metal part. Changes: writes the file, replacing one already there.
        Returns: `data` with `file_path` and `size_bytes`.

        Args:
            input_data: The export. `file_path` (ending in .dxf or .dwg) is
                required.

        Returns:
            dict[str, Any]: The file written.
        """
        input_data = normalize_input(input_data, ExportFlatPatternInput)
        _supports("export_flat_pattern")
        result = await adapter.export_flat_pattern(input_data.file_path)
        require_success(result, context="Failed to export the flat pattern")
        written = (result.data or {}).get("file_path")
        return _success(result, f"Exported the flat pattern to {written}")

    return 21
