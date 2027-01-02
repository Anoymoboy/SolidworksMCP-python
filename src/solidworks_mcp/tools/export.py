"""Export tools for SolidWorks MCP Server.

Provides tools for exporting SolidWorks models to various formats including STEP, IGES,
STL, PDF, DWG, and image formats.
"""

from typing import Any, Literal, TypeVar

from fastmcp import FastMCP
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ..adapters.base import SolidWorksAdapter
from ..adapters.solidworks import bitmap as _bm
from ..adapters.solidworks import export_formats as _ef
from ..adapters.solidworks import printing as _pr
from ..adapters.solidworks.file_conversion import (
    checked_export_path,
    export_selection,
)
from ..adapters.solidworks.output_files import checked_extension
from .input_compat import CompatInput
from .tool_boundary import (
    InvalidInputError,
    ToolOperationError,
    UnsupportedOperationError,
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

TInput = TypeVar("TInput", bound=BaseModel)


# Input schemas using Python 3.14 built-in types


class ExpectedGeometry(CompatInput):
    """Reference measurements in millimetres."""

    volume_mm3: float = Field(
        ge=0,
        allow_inf_nan=False,
        description="Expected total solid volume in cubic millimetres",
    )
    solid_bodies: int | None = Field(
        default=None,
        ge=0,
        strict=True,
        description="Expected solid count for a neutral CAD file",
    )


class ValidateExportInput(CompatInput):
    """Check a neutral CAD file or STL mesh."""

    file_path: str = Field(
        min_length=1, description="Path to a STEP, IGES, Parasolid or STL export"
    )
    expected: ExpectedGeometry | None = Field(
        default=None,
        description="Reference volume_mm3 and optional solid_bodies. Defaults to the active model.",
    )
    volume_tolerance_pct: float = Field(
        default=0.5,
        ge=0,
        allow_inf_nan=False,
        description="Maximum absolute volume difference as a percentage of the expected volume",
    )


class ExportFileInput(CompatInput):
    """Input schema for exporting files.

    Attributes:
        file_path (str): The file path value.
        format_type (str): The format type value.
        options (dict[str, Any] | None): The options value.
    """

    file_path: str = Field(description="Full path for the exported file")
    format_type: str | None = Field(
        default=None,
        description=(
            "Not needed: the file extension sets the format; defaults to the "
            "tool's own format"
        ),
    )
    options: dict[str, Any] | None = Field(
        default=None, description="Format-specific export options"
    )


class ModelExportInput(ExportFileInput):
    """STEP or IGES export of the active model."""

    selected_only: bool = Field(
        default=False,
        strict=True,
        description="Keep a nonempty selection. By default export the whole model and clear all selections.",
    )


class ExportReadBackInput(CompatInput):
    """Input schema for an export that is read back.

    Attributes:
        file_path (str): Where to write the file.
    """

    file_path: str = Field(description="Full path for the exported file")
    selected_only: bool = Field(
        default=False,
        strict=True,
        description="Keep a nonempty selection. By default export the whole model and clear all selections.",
    )


class ModelSectionInput(CompatInput):
    """Input schema for an on-screen section cut.

    Attributes:
        plane (str): The cutting plane's name.
        offset_mm (float): How far along the plane's normal to cut, mm.
        reverse (bool): Keep the other side.
    """

    plane: str = Field(
        min_length=1,
        description="Cutting plane, e.g. 'Front Plane' (or 'Front', 'Top', "
        "'Right') or a reference plane's name",
    )
    offset_mm: float = Field(
        default=0.0,
        description="Distance of the cut from the plane along its normal, mm",
    )
    reverse: bool = Field(default=False, description="Keep the other side of the cut")


class SetViewInput(CompatInput):
    """Input schema for the on-screen view.

    Attributes:
        orientation (str | None): A standard view; None keeps the current one.
        zoom_to_fit (bool): Zoom so the whole model fills the window.
        display_mode (str | None): How the model is drawn; None keeps it.
    """

    orientation: (
        Literal[
            "front",
            "back",
            "left",
            "right",
            "top",
            "bottom",
            "isometric",
            "dimetric",
            "trimetric",
        ]
        | None
    ) = Field(
        default=None, description="A standard view; leave out to keep the current one"
    )
    zoom_to_fit: bool = Field(
        default=True, description="Zoom so the whole model fills the window"
    )
    display_mode: (
        Literal[
            "wireframe",
            "hidden_lines_removed",
            "hidden_lines_visible",
            "shaded",
            "shaded_with_edges",
        ]
        | None
    ) = Field(default=None, description="How the model is drawn; leave out to keep it")


class ExportImageInput(CompatInput):
    """Input schema for exporting images.

    Attributes:
        file_path (str | None): The file path value.
        format (str | None): The format value.
        format_type (str): The format type value.
        height (int): The height value.
        image_format (str | None): The image format value.
        model_path (str | None): The active document's file, to be sure of it.
        orientation (str | None): Another name for ``view_orientation``.
        output_path (str | None): The output path value.
        resolution (str | None): The resolution value.
        view_orientation (str): The view orientation value.
        width (int): The width value.
    """

    file_path: str | None = Field(
        default=None, description="Full path for the exported image"
    )
    output_path: str | None = Field(default=None, description="Alternative output path")
    model_path: str | None = Field(
        default=None,
        description="The model you expect to picture; refused unless it is the "
        "active document (open_model or activate_document first)",
    )
    format_type: str = Field(
        default="jpg", description="Image format (jpg, png, bmp, tiff)"
    )
    format: str | None = Field(default=None, description="Alternative format field")
    image_format: str | None = Field(default=None, description="Image format alias")
    width: int = Field(default=1920, description="Image width in pixels")
    height: int = Field(default=1080, description="Image height in pixels")
    resolution: str | None = Field(default=None, description="Resolution alias")
    view_orientation: str = Field(
        default="isometric",
        description="View orientation (front, back, left, right, top, bottom, "
        "isometric, dimetric, trimetric, or current to keep the view on screen)",
    )
    orientation: str | None = Field(
        default=None, description="Another name for view_orientation"
    )

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the export image input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.

        Raises:
            ValueError: No image path, an unknown view, or two different views.
        """
        if self.orientation is not None:
            wanted = _bm.checked_view(self.orientation)
            if (
                "view_orientation" in self.model_fields_set
                and _bm.checked_view(self.view_orientation) != wanted
            ):
                raise ValueError(
                    "orientation and view_orientation name different views; give one."
                )
            self.view_orientation = wanted
        self.view_orientation = _bm.checked_view(self.view_orientation)
        if self.file_path is None:
            self.file_path = self.output_path
        if not self.file_path:
            raise ValueError("file_path (the image to write) is required.")
        checked_extension(self.file_path, _bm.IMAGE_EXTENSIONS)
        if self.image_format is not None:
            self.format_type = self.image_format.lower()
        if self.resolution and "x" in self.resolution.lower():
            width, height = self.resolution.lower().split("x", 1)
            self.width = int(width)
            self.height = int(height)


class ExportSTEPInput(CompatInput):
    """Input schema for STEP export.

    Attributes:
        file_path (str | None): The file path value.
        model_path (str | None): The model path value.
        output_path (str | None): The output path value.
        precision (float): The precision value.
        step_version (str | None): The step version value.
        units (str): The units value.
        version (str): The version value.
    """

    file_path: str | None = Field(
        default=None, description="Output file path for STEP file"
    )
    model_path: str | None = Field(default=None, description="Path to the model file")
    output_path: str | None = Field(default=None, description="Alternative output path")
    precision: float = Field(default=0.01, description="Export precision")
    units: str = Field(default="mm", description="Units for export")
    version: str = Field(default="AP214", description="STEP version")
    step_version: str | None = Field(
        default=None, description="Alternative STEP version"
    )

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the export stepinput.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        if self.file_path is None:
            self.file_path = self.output_path


class ExportIGESInput(CompatInput):
    """Input schema for IGES export.

    Attributes:
        file_path (str | None): The file path value.
        iges_version (str | None): The iges version value.
        model_path (str | None): The model path value.
        output_path (str | None): The output path value.
        precision (float): The precision value.
        surface_type (str): The surface type value.
        units (str): The units value.
    """

    file_path: str | None = Field(
        default=None, description="Output file path for IGES file"
    )
    model_path: str | None = Field(default=None, description="Path to the model file")
    output_path: str | None = Field(default=None, description="Alternative output path")
    precision: float = Field(default=0.01, description="Export precision")
    units: str = Field(default="mm", description="Units for export")
    surface_type: str = Field(default="NURBS", description="Surface type")
    iges_version: str | None = Field(
        default=None, description="Alternative IGES version"
    )

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the export igesinput.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        if self.file_path is None:
            self.file_path = self.output_path


class StlMeshInput(BaseModel):
    """Export a single STL from the active document."""

    model_config = ConfigDict(strict=True, extra="forbid", allow_inf_nan=False)
    selected_only: bool = Field(
        default=False,
        strict=True,
        description="Keep a nonempty selection. By default export the whole model and clear all selections.",
    )
    file_path: str = Field(min_length=5, description="Output path ending in .stl")
    format_type: Literal["stl", "STL"] | None = Field(
        default=None,
        description="Optional format for older clients. The extension sets the format.",
    )
    quality: Literal["coarse", "fine", "custom"] = Field(
        default="fine", description="Mesh quality. Custom requires both tolerances."
    )
    deviation_mm: float | None = Field(
        default=None, gt=0, le=10, description="Custom chord deviation in millimetres"
    )
    angle_deg: float | None = Field(
        default=None, gt=0, le=90, description="Custom angle tolerance in degrees"
    )
    units: Literal["mm", "cm", "m", "in"] = Field(
        default="mm", description="Coordinate units in the STL file"
    )
    binary: bool = Field(
        default=True, description="Write binary STL. False selects ASCII."
    )
    max_volume_error_pct: float | None = Field(
        default=None,
        ge=0,
        description="Fail after writing if absolute volume error exceeds this percentage or cannot be checked.",
    )

    @model_validator(mode="after")
    def validate_mesh(self) -> "StlMeshInput":
        """Check the extension and the custom tolerance pair before writing."""
        if not self.file_path.lower().endswith(".stl"):
            raise ValueError("file_path must end in .stl")
        if self.quality == "custom":
            if self.deviation_mm is None or self.angle_deg is None:
                raise ValueError("custom quality requires deviation_mm and angle_deg")
        elif self.deviation_mm is not None or self.angle_deg is not None:
            raise ValueError("deviation_mm and angle_deg require custom quality")
        return self


class ExportSTLInput(CompatInput):
    """Input schema for STL export.

    Attributes:
        binary_format (bool): The binary format value.
        file_format (str | None): The file format value.
        file_path (str | None): The file path value.
        format_type (str): The format type value.
        model_path (str | None): The model path value.
        output_path (str | None): The output path value.
        resolution (str): The resolution value.
        units (str): The units value.
    """

    file_path: str | None = Field(
        default=None, description="Output file path for STL file"
    )
    model_path: str | None = Field(default=None, description="Path to the model file")
    output_path: str | None = Field(default=None, description="Alternative output path")
    resolution: str = Field(
        default="fine", description="Mesh resolution (coarse, fine, custom)"
    )
    binary_format: bool = Field(default=True, description="Use binary STL format")
    format_type: str = Field(default="Binary", description="STL format type")
    file_format: str | None = Field(
        default=None, description="Alternative STL format field"
    )
    units: str = Field(default="mm", description="Units for export")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the export stlinput.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        if self.file_path is None:
            self.file_path = self.output_path


class ExportPDFInput(CompatInput):
    """Input schema for PDF export.

    Attributes:
        color_mode (str): The color mode value.
        drawing_path (str | None): The drawing path value.
        file_path (str | None): The file path value.
        include_3d (bool): The include 3d value.
        output_path (str | None): The output path value.
        quality (str): The quality value.
    """

    file_path: str | None = Field(
        default=None, description="Output file path for PDF file"
    )
    drawing_path: str | None = Field(
        default=None, description="Path to the drawing file"
    )
    output_path: str | None = Field(default=None, description="Alternative output path")
    quality: str = Field(default="high", description="PDF quality (low, medium, high)")
    include_3d: bool = Field(default=False, description="Include 3D PDF content")
    color_mode: str = Field(default="Color", description="Color mode")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the export pdfinput.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        if self.file_path is None:
            self.file_path = self.output_path


class ExportDWGInput(CompatInput):
    """Input schema for DWG export.

    Attributes:
        autocad_version (str | None): The autocad version value.
        drawing_path (str | None): The drawing path value.
        dwg_version (str): The dwg version value.
        file_path (str | None): The file path value.
        layer_mapping (bool): The layer mapping value.
        output_path (str | None): The output path value.
        units (str): The units value.
        version (str): The version value.
    """

    file_path: str | None = Field(
        default=None, description="Output file path for DWG file"
    )
    drawing_path: str | None = Field(
        default=None, description="Path to the drawing file"
    )
    output_path: str | None = Field(default=None, description="Alternative output path")
    version: str = Field(
        default="2018", description="AutoCAD version (2018, 2014, 2010, etc.)"
    )
    autocad_version: str | None = Field(
        default=None, description="AutoCAD version alias"
    )
    units: str = Field(default="mm", description="Units for export")
    dwg_version: str = Field(default="2018", description="DWG version")
    layer_mapping: bool = Field(default=False, description="Enable layer mapping")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the export dwginput.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        if self.file_path is None:
            self.file_path = self.output_path
        if self.autocad_version is not None:
            self.version = self.autocad_version


class PrintDocumentInput(CompatInput):
    """Input schema for printing the active document.

    Attributes:
        printer (str | None): An installed printer; Windows' default when omitted.
        sheets (str | list[int]): ``all``, ``current`` or ``[first, last]``.
        copies (int): How many copies.
        output_file (str | None): The file a file printer writes.
    """

    printer: str | None = Field(
        default=None,
        description="An installed printer's name, e.g. 'Microsoft Print to PDF'; "
        "Windows' default printer when left out",
    )
    sheets: str | list[int] = Field(
        default="all",
        description="Drawing sheets: 'all', 'current' or [first, last] from 1",
    )
    copies: int = Field(default=1, description="Copies, 1 to 99")
    output_file: str | None = Field(
        default=None,
        description="Full path of the file to write (.pdf, .xps, .oxps, .prn or "
        ".ps), for a printer that prints to a file (required for Microsoft Print "
        "to PDF)",
    )

    def model_post_init(self, __context: Any) -> None:
        request = _pr.print_request(
            self.printer, self.sheets, self.copies, self.output_file
        )
        self.printer, self.sheets = request["printer"], request["sheets"]
        self.output_file = request["output_file"]


class BatchExportInput(CompatInput):
    """Input schema for batch export operations.

    Attributes:
        export_format (str | None): The export format value.
        file_pattern (str | None): The file pattern value.
        file_patterns (list[str]): The file patterns value.
        format_type (str | None): The format type value.
        include_subdirectories (bool): The include subdirectories value.
        output_directory (str): The output directory value.
        recursive (bool): The recursive value.
        source_directory (str): The source directory value.
    """

    selected_only: bool = Field(
        default=False,
        strict=True,
        description="For model exports, keep and require a selection in each source document.",
    )
    source_directory: str = Field(description="Directory containing SolidWorks files")
    output_directory: str = Field(description="Directory for exported files")
    format_type: str | None = Field(default=None, description="Target export format")
    export_format: str | None = Field(
        default=None, description="Alternative export format"
    )
    file_pattern: str | None = Field(default=None, description="File pattern alias")
    recursive: bool = Field(
        default=False, description="Search subdirectories recursively"
    )
    include_subdirectories: bool = Field(
        default=False, description="Include subdirectories in search"
    )
    file_patterns: list[str] = Field(
        default=["*.sldprt", "*.sldasm", "*.slddrw"],
        description="File patterns to include",
    )

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the batch export input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        if self.format_type is None:
            self.format_type = self.export_format
        if self.file_pattern:
            self.file_patterns = [self.file_pattern]
        if self.include_subdirectories:
            self.recursive = True


def _file_input(input_data: Any, format_type: str) -> Any:
    """Fill ``format_type`` with the tool's own format when it was left out.

    The file extension decides the format, so one that is not the tool's is
    refused; the adapter is still told which format the tool exports. The
    per-format models (``ExportSTEPInput`` and the like) pass through
    unchanged.

    Raises:
        InvalidInputError: ``file_path`` is missing or has another extension.
    """
    try:
        checked_export_path(input_data.file_path, format_type)
    except ValueError as exc:
        raise InvalidInputError(str(exc)) from exc
    if not isinstance(input_data, ExportFileInput) or input_data.format_type:
        return input_data
    return input_data.model_copy(update={"format_type": format_type})


async def register_export_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register export tools with FastMCP.

    Registers comprehensive file export tools for SolidWorks automation supporting multiple
    industry-standard formats including neutral CAD formats, manufacturing formats, and
    documentation outputs.

    Args:
        mcp (FastMCP): The mcp value.
        adapter (SolidWorksAdapter): Adapter instance used for the operation.
        config (dict[str, Any]): Configuration values for the operation.

    Returns:
        int: The computed numeric result.

    Example:
                        ```python
                        from solidworks_mcp.tools.export import register_export_tools

                        tool_count = await register_export_tools(mcp, adapter, config)
                        print(f"Registered {tool_count} export tools")
                        ```
    """
    mcp = with_tool_boundary(mcp)
    tool_count = 0

    @mcp.tool()
    async def validate_export(input_data: ValidateExportInput) -> dict[str, Any]:
        """Check an exported STEP, IGES, Parasolid or STL file against the model.

        Needs: an existing file and either an active model or expected measurements.
        Changes: closes the temporary import and restores the original document.
        STL uses millimetres and compares volume only. Returns: data with body
        counts, volume, percentage error, matches and problems.

        Args:
            input_data: File path, optional expected geometry and volume tolerance.

        Returns:
            dict[str, Any]: A completed check, including mismatches.
        """
        args = normalize_input(input_data, ValidateExportInput)
        require_capability(
            adapter,
            "validate_export",
            "The active adapter does not support validate_export.",
        )
        result = await adapter.validate_export(
            args.file_path,
            args.expected.model_dump() if args.expected else None,
            args.volume_tolerance_pct,
        )
        require_success(result, context="Failed to validate export")
        data = result.data or {}
        return {
            "status": "success",
            "message": "Export matches."
            if data["matches"]
            else " ".join(data["problems"]),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def export_step(input_data: ModelExportInput) -> dict[str, Any]:
        """Export the active document to STEP, like File > Save As with the STEP type.

        Use it to hand a model to another CAD system; it is the most widely read
        exchange format. SolidWorks picks the format from the file's extension, so
        `file_path` must end in .step or .stp. Needs: an open, active part or assembly.
        Changes: writes the file, creating its folder and replacing a file already there
        (kept if the export fails); the open document is unchanged. Returns: `export`
        with `file_path` and `format`; `replaced_existing` when a file was replaced.

        Args:
            input_data: The export. `file_path` (ending in .step or .stp) is required;
                `format_type` is not needed: the file extension decides the
                format, and `options` is not used yet.

        Returns:
            dict[str, Any]: The file written.
        """
        input_data = _file_input(input_data, "step")
        file_path = input_data.file_path

        if hasattr(adapter, "export_step"):
            result = await adapter.export_step(input_data.model_dump())
        else:
            result = await adapter.export_file(
                file_path,
                "step",
                selected_only=getattr(input_data, "selected_only", False),
            )

        require_success(result, context="Failed to export STEP")
        if hasattr(adapter, "export_step"):
            return {
                "status": "success",
                "message": f"Exported to STEP format: {file_path}",
                "data": result.data,
                **export_selection(result),
                "execution_time": result.execution_time,
            }
        return {
            "status": "success",
            "message": f"Exported to STEP format: {file_path}",
            "export": {
                "file_path": file_path,
                "format": "STEP",
                "size_estimate": "Unknown",  # Would get actual file size
            },
            **export_selection(result),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def export_iges(input_data: ModelExportInput) -> dict[str, Any]:
        """Export the active document to IGES, like File > Save As with the IGES type.

        Use it only when the receiver can't read STEP; prefer `export_step`. SolidWorks
        picks the format from the file's extension, so `file_path` must end in .igs or
        .iges. Needs: an open, active part or assembly. Changes: writes the file,
        creating its folder and replacing a file already there (kept if the export
        fails); the open document is unchanged. Returns: `export` with `file_path` and
        `format`; `replaced_existing` when a file was replaced.

        Args:
            input_data: The export. `file_path` (ending in .igs or .iges) is required;
                `format_type` is not needed: the file extension decides the
                format, and `options` is not used yet.

        Returns:
            dict[str, Any]: The file written.
        """
        input_data = _file_input(input_data, "iges")
        if hasattr(adapter, "export_iges"):
            result = await adapter.export_iges(input_data.model_dump())
        else:
            result = await adapter.export_file(
                input_data.file_path,
                "iges",
                selected_only=getattr(input_data, "selected_only", False),
            )

        require_success(result, context="Failed to export IGES")
        if hasattr(adapter, "export_iges"):
            return {
                "status": "success",
                "message": f"Exported to IGES format: {input_data.file_path}",
                "data": result.data,
                **export_selection(result),
                "execution_time": result.execution_time,
            }
        return {
            "status": "success",
            "message": f"Exported to IGES format: {input_data.file_path}",
            "export": {
                "file_path": input_data.file_path,
                "format": "IGES",
                "size_estimate": "Unknown",
            },
            **export_selection(result),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def export_stl(input_data: StlMeshInput) -> dict[str, Any]:
        """Export the active document to STL, like File > Save As with the STL type.

        Needs: an active part or assembly. Changes: writes or replaces one .stl
        file, also for an assembly, and restores the export settings. Defaults to
        fine binary output in mm.
        Custom quality requires both tolerances. Smaller values refine curved faces.
        Returns triangle count, enclosed volume, size and `min_mm`/`max_mm` under
        export; SolidWorks may shift a mesh into positive space. When mass properties
        are available, compares the mesh with the model. A failed volume check
        leaves the file in place.

        Args:
            input_data: Output path, mesh settings and optional volume error limit.

        Returns:
            dict[str, Any]: File details and measurements.
        """
        if isinstance(input_data, ExportSTLInput):
            input_data = {
                "file_path": input_data.file_path,
                "units": input_data.units,
                "binary": input_data.binary_format,
                "quality": {"High": "fine", "Low": "coarse"}.get(
                    input_data.resolution, input_data.resolution
                ),
                **(input_data.model_extra or {}),
            }
        elif isinstance(input_data, ExportFileInput):
            input_data = input_data.model_dump(exclude_none=True)
        request = normalize_input(input_data, StlMeshInput)
        if hasattr(adapter, "export_stl"):
            result = await adapter.export_stl(request.model_dump())
        else:
            settings = request.model_dump(
                exclude={
                    "file_path",
                    "format_type",
                    "max_volume_error_pct",
                    "selected_only",
                }
            )
            result = await adapter.export_file(
                request.file_path,
                "stl",
                stl_options=settings,
                selected_only=request.selected_only,
            )
        require_success(result, context="Failed to export STL")
        data = result.data
        limit = request.max_volume_error_pct
        if limit is not None:
            if "volume_error_pct" not in data:
                raise ToolOperationError(
                    f"STL written to {request.file_path}. Cannot check volume because model volume is unavailable.",
                    result.execution_time,
                    data,
                )
            if data["volume_error_pct"] > limit:
                raise ToolOperationError(
                    f"STL written to {request.file_path}. STL volume {data['stl_volume_mm3']:.10g} mm3, "
                    f"model volume {data['model_volume_mm3']:.10g} mm3. "
                    f"Volume error {data['volume_error_pct']:.8g}% exceeds {limit}%. "
                    "Use fine quality or smaller custom tolerances.",
                    result.execution_time,
                    data,
                )
        response = {
            "status": "success",
            "message": f"Exported to STL format: {request.file_path}",
            "export": {
                "file_path": request.file_path,
                "format": "STL",
                "use_case": "3D printing and rapid prototyping",
                "size_estimate": "Unknown",
                **data,
            },
            **export_selection(result),
            "execution_time": result.execution_time,
        }
        if hasattr(adapter, "export_stl"):
            response["data"] = data
        return response

    @mcp.tool()
    async def export_pdf(input_data: ExportFileInput) -> dict[str, Any]:
        """Export the active document to PDF, like File > Save As with the PDF type.

        Use it to share a drawing; `generate_drawing_package` already saves a PDF with
        the drawing it creates. SolidWorks picks the format from the file's extension,
        so `file_path` must end in .pdf. Needs: an open, active drawing (a part or
        assembly gives a PDF of the view). Changes: writes the file, creating its folder
        and replacing a file already there (kept if the export fails, e.g. while the PDF
        is open in a viewer); the open document is unchanged. Returns: `export` with
        `file_path` and `format`; `replaced_existing` when a file was replaced.

        Args:
            input_data: The export. `file_path` (ending in .pdf) is required;
                `format_type` is not needed: the file extension decides the
                format, and `options` is not used yet.

        Returns:
            dict[str, Any]: The file written.
        """
        input_data = _file_input(input_data, "pdf")
        if hasattr(adapter, "export_pdf"):
            result = await adapter.export_pdf(input_data.model_dump())
        else:
            result = await adapter.export_file(input_data.file_path, "pdf")

        require_success(result, context="Failed to export PDF")
        if hasattr(adapter, "export_pdf"):
            return {
                "status": "success",
                "message": f"Exported to PDF format: {input_data.file_path}",
                "data": result.data,
                **export_selection(result),
                "execution_time": result.execution_time,
            }
        return {
            "status": "success",
            "message": f"Exported to PDF format: {input_data.file_path}",
            "export": {
                "file_path": input_data.file_path,
                "format": "PDF",
                "use_case": "Documentation and sharing",
                "size_estimate": "Unknown",
            },
            **export_selection(result),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def export_dwg(input_data: ExportFileInput) -> dict[str, Any]:
        """Export the active document to DWG, like File > Save As with the DWG type.

        Use it to hand a drawing to AutoCAD users. SolidWorks picks the format from the
        file's extension, so `file_path` must end in .dwg. Needs: an open, active
        drawing (a part or assembly is refused by SolidWorks). Changes: writes the file,
        creating its folder and replacing a file already there (kept if the export
        fails); the open document is unchanged. Returns: `export` with `file_path` and
        `format`; `replaced_existing` when a file was replaced.

        Args:
            input_data: The export. `file_path` (ending in .dwg) is required;
                `format_type` is not needed: the file extension decides the
                format, and `options` is not used yet.

        Returns:
            dict[str, Any]: The file written.
        """
        input_data = _file_input(input_data, "dwg")
        if hasattr(adapter, "export_dwg"):
            result = await adapter.export_dwg(input_data.model_dump())
        else:
            result = await adapter.export_file(input_data.file_path, "dwg")

        require_success(result, context="Failed to export DWG")
        if hasattr(adapter, "export_dwg"):
            return {
                "status": "success",
                "message": f"Exported to DWG format: {input_data.file_path}",
                "data": result.data,
                **export_selection(result),
                "execution_time": result.execution_time,
            }
        return {
            "status": "success",
            "message": f"Exported to DWG format: {input_data.file_path}",
            "export": {
                "file_path": input_data.file_path,
                "format": "DWG",
                "use_case": "AutoCAD compatibility",
                "size_estimate": "Unknown",
            },
            **export_selection(result),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def export_image(input_data: ExportImageInput) -> dict[str, Any]:
        """Save a picture of the active model in a standard view, as PNG, JPG, BMP or TIFF, at a chosen size.

        Use it to show a result, or to check a model's shape after a change. The view is
        set first (front, back, left, right, top, bottom, isometric, dimetric,
        trimetric, or current to keep the user's view). Needs: an open, active document.
        Changes: writes the image file, replacing one already there (kept if no picture
        is written), and turns the model to the view asked for. Returns: `data` with
        `file_path`, `format`, `dimensions` (the size written), `requested_dimensions`,
        `view` (the view pictured) and, when a file was replaced, `replaced_existing`.

        Args:
            input_data: The image. `file_path` (or `output_path`) is needed; the
                format follows its extension. `width`/`height` (or `resolution` as
                "1920x1080") and `view_orientation` (or `orientation`; isometric)
                have defaults. `model_path` is refused unless it is the active
                document.

        Returns:
            dict[str, Any]: The image written.
        """
        input_data = normalize_input(input_data, ExportImageInput)
        if hasattr(adapter, "export_image"):
            result = await adapter.export_image(input_data.model_dump())
            require_success(result, "Failed to export image")
            refused = (result.data or {}).get("requested_view")
            return {
                "status": "success",
                "message": f"Exported image: {input_data.file_path}"
                + (
                    f" (SolidWorks did not turn to the {refused} view; this is the "
                    "view on screen)"
                    if refused
                    else ""
                ),
                "data": result.data,
                "execution_time": result.execution_time,
            }

        if hasattr(adapter, "export_file") and input_data.file_path:
            result = await adapter.export_file(  # type: ignore[assignment]
                input_data.file_path, input_data.format_type
            )
            require_success(result, "Failed to export image")
            return {
                "status": "success",
                "message": f"Exported image: {input_data.file_path}",
                "export": {
                    "file_path": input_data.file_path,
                    "format": input_data.format_type.upper(),
                    "dimensions": f"{input_data.width}x{input_data.height}",
                    "view": input_data.view_orientation,
                    "use_case": "Documentation and presentations",
                },
                "execution_time": result.execution_time,
            }

        raise UnsupportedOperationError(
            "Active adapter does not support export_image or "
            "export_file; no image was exported."
        )

    @mcp.tool()
    async def batch_export(input_data: BatchExportInput) -> dict[str, Any]:
        """Export every matching SolidWorks file in a folder to one format.

        Each file is opened silently, exported and closed again (a file already
        open stays open), so SolidWorks ends as it started. Formats as
        `convert_file_format`: drawings are skipped for model formats and parts
        and assemblies for pdf and dwg. Files go to `output_directory` under the
        same sub-folders, named after the source; when two sources share a name
        (bracket.sldasm and bracket.sldprt) the second becomes
        `bracket_sldprt.step`, listed in `renamed`. One failing file is reported
        and the rest go on. At most 100 files per call. Changes: writes one file
        per exported source, replacing one from an earlier export. Returns: `data`
        with `exported` (each file's `target_file` and `size_bytes`), `skipped`,
        `failed`, `renamed` and `counts`; `warnings` for a file that could not
        be closed again.

        Args:
            input_data: The batch. `source_directory`, `output_directory` and
                `format_type` (or `export_format`) are required; `file_patterns`
                (or `file_pattern`) defaults to parts, assemblies and drawings, and
                `recursive` (or `include_subdirectories`) to false.

        Returns:
            dict[str, Any]: The files exported, skipped and failed.
        """
        require_capability(
            adapter,
            "batch_export",
            "Active adapter does not support batch_export; no files were exported.",
        )
        if not input_data.format_type:
            raise InvalidInputError(
                "format_type is required, e.g. step, stl, parasolid or pdf."
            )
        result = await adapter.batch_export(
            input_data.source_directory,
            input_data.output_directory,
            input_data.format_type,
            list(input_data.file_patterns),
            input_data.recursive or input_data.include_subdirectories,
            **({"selected_only": True} if input_data.selected_only else {}),
        )
        require_success(result, "Batch export failed")
        counts = (result.data or {}).get("counts", {})
        return {
            "status": "success",
            "message": (
                f"Exported {counts.get('exported', 0)} of {counts.get('matched', 0)} "
                f"file(s) to {(result.data or {}).get('format')}; "
                f"{counts.get('skipped', 0)} skipped, {counts.get('failed', 0)} failed"
                + "".join(
                    f". Note: {text}"
                    for text in (result.data or {}).get("warnings", ())
                )
            ),
            "data": result.data,
            "execution_time": result.execution_time,
        }

    def _checked(file_path: str, kind: str) -> str:
        try:
            return _ef.checked_path(file_path, kind)
        except ValueError as exc:
            raise InvalidInputError(str(exc)) from exc

    def _read_back(path: str, kind: str) -> dict[str, Any]:
        try:
            return _ef.READERS[kind](path)
        except RuntimeError as exc:
            raise ToolOperationError(str(exc)) from exc

    @mcp.tool()
    async def export_parasolid(input_data: ExportReadBackInput) -> dict[str, Any]:
        """Export the active part or assembly to Parasolid (.x_t text or .x_b binary), the native solid format many CAD and CAM tools read.

        Use it when the receiver's system is Parasolid-based and should get
        the solids without a translation through STEP; `import_model` reads
        it back. Needs: an open, active part or assembly. Changes: writes the
        file (its folder is made, a file already there is replaced). Returns:
        `data` with `file_path`, `format`, `encoding` and `file_size_bytes`.

        Args:
            input_data: `file_path` ending in .x_t or .x_b is required.

        Returns:
            dict[str, Any]: The file written, read back.
        """
        input_data = normalize_input(input_data, ExportReadBackInput)
        path = _checked(input_data.file_path, "parasolid")
        result = await adapter.export_file(
            path, "parasolid", selected_only=input_data.selected_only
        )
        require_success(result, context="Failed to export Parasolid")
        found = _read_back(path, "parasolid")
        return {
            "status": "success",
            "message": f"Exported Parasolid ({found['encoding']}, "
            f"{found['file_size_bytes']} bytes): {found['file_path']}",
            "data": found,
            **export_selection(result),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def export_3mf(input_data: ExportReadBackInput) -> dict[str, Any]:
        """Export the active part or assembly to 3MF for 3D printing, with units, and read the mesh back.

        3MF carries its unit (millimetres here) and a clean triangle mesh,
        where STL has neither. The reply reads the package back so you can
        check the size before printing. Needs: an open, active part or
        assembly. Changes: writes the file. Returns: `data` with `file_path`,
        `file_size_bytes`, `unit`, `objects` (definitions), `instances` (meshes
        placed, repeats included) and, for the whole build, `vertices`,
        `triangles`, `bounding_box_mm`, `min_mm` and `max_mm`.

        Args:
            input_data: `file_path` ending in .3mf is required.

        Returns:
            dict[str, Any]: The file written, read back.
        """
        input_data = normalize_input(input_data, ExportReadBackInput)
        path = _checked(input_data.file_path, "3mf")
        result = await adapter.export_file(
            path, "3mf", selected_only=input_data.selected_only
        )
        require_success(result, context="Failed to export 3MF")
        found = _read_back(path, "3mf")
        return {
            "status": "success",
            "message": f"Exported 3MF: {found['triangles']} triangles, box "
            f"{found['bounding_box_mm']} mm: {found['file_path']}",
            "data": found,
            **export_selection(result),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def export_sat(input_data: ExportReadBackInput) -> dict[str, Any]:
        """Export the active part or assembly to ACIS (.sat), the solid exchange format of ACIS-based CAD tools.

        Use it when the receiver reads ACIS (many older or ACIS-kernel CAD and
        CAM tools); STEP is the safer default otherwise. Needs: an open, active part or assembly. Changes: writes
        the file (its folder is made, a file already there is replaced).
        Returns: `data` with `file_path`, `format`, `acis_version` and `file_size_bytes`.

        Args:
            input_data: `file_path` ending in .sat is required.

        Returns:
            dict[str, Any]: The file written, read back.
        """
        input_data = normalize_input(input_data, ExportReadBackInput)
        path = _checked(input_data.file_path, "sat")
        result = await adapter.export_file(
            path, "sat", selected_only=input_data.selected_only
        )
        require_success(result, context="Failed to export ACIS")
        found = _read_back(path, "sat")
        return {
            "status": "success",
            "message": f"Exported ACIS {found['acis_version']} ({found['file_size_bytes']} bytes): {found['file_path']}",
            "data": found,
            **export_selection(result),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def export_amf(input_data: ExportReadBackInput) -> dict[str, Any]:
        """Export the active part or assembly to AMF for additive manufacturing, with units, and read the mesh back.

        AMF carries its unit (millimetres here) and the triangle mesh; the
        reply reads it back so you can check the size before printing. Needs: an open, active part or assembly. Changes: writes
        the file (its folder is made, a file already there is replaced).
        Returns: `data` with `file_path`, `file_size_bytes`, `unit`, `objects`, `vertices`,
        `triangles` and `bounding_box_mm`.

        Args:
            input_data: `file_path` ending in .amf is required.

        Returns:
            dict[str, Any]: The file written, read back.
        """
        input_data = normalize_input(input_data, ExportReadBackInput)
        path = _checked(input_data.file_path, "amf")
        result = await adapter.export_file(
            path, "amf", selected_only=input_data.selected_only
        )
        require_success(result, context="Failed to export AMF")
        found = _read_back(path, "amf")
        return {
            "status": "success",
            "message": f"Exported AMF: {found['triangles']} triangles, box {found['bounding_box_mm']} mm: {found['file_path']}",
            "data": found,
            **export_selection(result),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def export_ifc(input_data: ExportReadBackInput) -> dict[str, Any]:
        """Export the active part or assembly to IFC (IFC2x3) for building information models.

        Use it to hand equipment or structural models to BIM tools. Needs: an open, active part or assembly. Changes: writes
        the file (its folder is made, a file already there is replaced).
        Returns: `data` with `file_path`, `format`, `schema` and `file_size_bytes`.

        Args:
            input_data: `file_path` ending in .ifc is required.

        Returns:
            dict[str, Any]: The file written, read back.
        """
        input_data = normalize_input(input_data, ExportReadBackInput)
        path = _checked(input_data.file_path, "ifc")
        result = await adapter.export_file(
            path, "ifc", selected_only=input_data.selected_only
        )
        require_success(result, context="Failed to export IFC")
        found = _read_back(path, "ifc")
        return {
            "status": "success",
            "message": f"Exported IFC ({found['schema']}, {found['file_size_bytes']} bytes): {found['file_path']}",
            "data": found,
            **export_selection(result),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def export_vda(input_data: ExportReadBackInput) -> dict[str, Any]:
        """Export the active part or assembly to VDA-FS (.vda), the German automotive surface exchange format.

        Use it when an automotive supplier asks for VDA-FS surfaces. Needs: an open, active part or assembly. Changes: writes
        the file (its folder is made, a file already there is replaced).
        Returns: `data` with `file_path`, `format`, `vda_version` and `file_size_bytes`.

        Args:
            input_data: `file_path` ending in .vda is required.

        Returns:
            dict[str, Any]: The file written, read back.
        """
        input_data = normalize_input(input_data, ExportReadBackInput)
        path = _checked(input_data.file_path, "vda")
        result = await adapter.export_file(
            path, "vda", selected_only=input_data.selected_only
        )
        require_success(result, context="Failed to export VDA-FS")
        found = _read_back(path, "vda")
        return {
            "status": "success",
            "message": f"Exported VDA-FS {found['vda_version']} ({found['file_size_bytes']} bytes): {found['file_path']}",
            "data": found,
            **export_selection(result),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def print_document(input_data: PrintDocumentInput) -> dict[str, Any]:
        """Print the active drawing, part or assembly to an installed printer, with no dialogs.

        Pick drawing `sheets` ('all', 'current' or [first, last]) and
        `copies`. A printer that prints to a file (Microsoft Print to PDF)
        needs `output_file`; the file is read back (size, PDF pages). For a
        PDF of the drawing as SOLIDWORKS saves it, `export_pdf` is the
        other way. An unknown printer is refused with the installed ones.
        Needs: an open document. Changes: sends a print job (and writes
        `output_file`, a .pdf, .xps, .oxps, .prn or .ps, replacing one already
        there; it is kept if nothing is printed). Returns: `data` with
        `printer`, `sheets`, `copies`, the file's `file_size_bytes` and `pages`
        and, when a file was replaced, `replaced_existing`.

        Args:
            input_data: All optional: `printer`, `sheets`, `copies`,
                `output_file`.

        Returns:
            dict[str, Any]: What was printed.
        """
        input_data = normalize_input(input_data, PrintDocumentInput)
        require_capability(
            adapter,
            "print_document",
            "The active adapter does not support print_document; nothing was printed.",
        )
        result = await adapter.print_document(
            input_data.printer,
            input_data.sheets,
            input_data.copies,
            input_data.output_file,
        )
        require_success(result, context="Failed to print")
        data = result.data or {}
        where = (
            f" to {data['output_file']} ({data.get('pages')} page(s))"
            if data.get("output_file")
            else ""
        )
        sheets = data.get("sheets")
        return {
            "status": "success",
            "message": f"Printed {data.get('copies')} copy(ies)"
            + (f" of sheets {sheets[0]}-{sheets[1]}" if sheets else "")
            + f" on {data.get('printer')}{where}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def set_model_section(input_data: ModelSectionInput) -> dict[str, Any]:
        """Cut the active part or assembly on screen with a plane (View > Display > Section View).

        Use it to show the inside in a picture: call it, then `export_image`.
        Only the view is cut; the model, its mass and its drawings are not
        changed. A section already shown is replaced. The section is read
        back. Needs: an open part or assembly. Changes: the view only.
        Returns: `data` with `section` (`plane`, `offset_mm`, `reverse`) and
        `replaced`.

        Args:
            input_data: `plane` is required; `offset_mm` (0) and `reverse`
                are optional.

        Returns:
            dict[str, Any]: The section shown.
        """
        input_data = normalize_input(input_data, ModelSectionInput)
        require_capability(
            adapter,
            "set_model_section",
            "The active adapter does not support set_model_section.",
        )
        result = await adapter.set_model_section(
            input_data.plane, input_data.offset_mm, input_data.reverse
        )
        require_success(result, context="Failed to show the section")
        data = result.data or {}
        shown = data.get("section") or {}
        return {
            "status": "success",
            "message": f"The view is cut at {shown.get('offset_mm')} mm from "
            f"{shown.get('plane')}"
            + (" (the other side kept)" if shown.get("reverse") else ""),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def clear_model_section() -> dict[str, Any]:
        """Take the on-screen section cut off the active part or assembly, so the whole model shows again.

        Needs: an open part or assembly. Changes: the view only. Returns:
        `data` with `removed` (the section that was shown, or null).
        """
        require_capability(
            adapter,
            "clear_model_section",
            "The active adapter does not support clear_model_section.",
        )
        result = await adapter.clear_model_section()
        require_success(result, context="Failed to take the section off")
        removed = (result.data or {}).get("removed")
        return {
            "status": "success",
            "message": f"Took the section on {removed.get('plane')} off"
            if removed
            else "No section was shown",
            "data": result.data or {},
            "execution_time": result.execution_time,
        }

    def _view_reply(result: Any, what: str) -> dict[str, Any]:
        data = result.data or {}
        return {
            "status": "success",
            "message": f"{what}: {data.get('orientation')}, "
            f"{data.get('display_mode')}, scale {data.get('scale')}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def set_view(input_data: SetViewInput) -> dict[str, Any]:
        """Turn the active part or assembly to a standard view, zoom to fit and choose how it is drawn.

        Use it to look at the model from a side, or before `print_document`
        or `set_model_section`; `export_image` sets its own view for the
        picture. The view is read back and a view that does not read as
        asked is an error. Needs: an open part or assembly. Changes: the
        view only (the model is not changed). Returns: `data` with
        `orientation`, `toward_viewer`, `scale`, `display_mode`, `before`
        and `zoomed_to_fit`.

        Args:
            input_data: All optional: `orientation`, `zoom_to_fit` (on) and
                `display_mode`.

        Returns:
            dict[str, Any]: The view, read back.
        """
        input_data = normalize_input(input_data, SetViewInput)
        require_capability(
            adapter, "set_view", "The active adapter does not support set_view."
        )
        result = await adapter.set_view(
            input_data.orientation, input_data.zoom_to_fit, input_data.display_mode
        )
        require_success(result, context="Failed to set the view")
        return _view_reply(result, "The view is")

    @mcp.tool()
    async def get_view() -> dict[str, Any]:
        """Read how the active part or assembly is shown: the view it faces, the zoom and the display mode.

        `orientation` is a standard view's name, or "custom" after the view
        was turned by hand; `toward_viewer` is the direction toward the
        viewer in model coordinates. Read-only. Needs: an open part or
        assembly. Returns: `data` with `orientation`, `toward_viewer`,
        `scale` and `display_mode`.
        """
        require_capability(
            adapter, "get_view", "The active adapter does not support get_view."
        )
        result = await adapter.get_view()
        require_success(result, context="Failed to read the view")
        return _view_reply(result, "The view is")

    tool_count = 19  # Number of tools registered
    return tool_count
