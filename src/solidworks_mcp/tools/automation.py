"""Automation tools for SolidWorks MCP Server.

Use these when the workflow is already defined and you need repeatable execution.
Recommended order: generate_vba_code for complex steps, batch_process_files for
many files and create_template for reusable standards.
"""

from typing import Any

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import SolidWorksAdapter
from .input_compat import CompatInput
from .tool_boundary import (
    require_capability,
    require_success,
    with_tool_boundary,
)
from .vba_generation import vba_identifier, vba_string

# Input schemas using Python 3.14 built-in types


class GenerateVBAInput(CompatInput):
    """Input schema for generating VBA code.

    Attributes:
        code_style (str): The code style value.
        include_error_handling (bool): The include error handling value.
        operation_description (str | None): The operation description value.
        operation_type (str | None): The operation type value.
        parameters (dict[str, Any]): The parameters value.
        target_document (str): The target document value.
    """

    operation_description: str | None = Field(
        default=None, description="Description of the operation to generate VBA for"
    )
    operation_type: str | None = Field(default=None, description="Operation type alias")
    parameters: dict[str, Any] = Field(
        default_factory=dict,
        description="Operation parameters, listed as comments in the skeleton",
    )
    target_document: str = Field(
        default="Part", description="Target document type (Part, Assembly, Drawing)"
    )
    include_error_handling: bool = Field(
        default=True, description="Include error handling in generated code"
    )
    code_style: str = Field(
        default="professional",
        description=(
            "Label returned as `style`; the skeleton is the same for every style"
        ),
    )

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the generate vbainput.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        if self.operation_description is None:
            self.operation_description = self.operation_type or "SolidWorks Operation"


VBAGenerationInput = GenerateVBAInput


class BatchProcessInput(CompatInput):
    """Input schema for batch processing.

    Attributes:
        batch_operation (str | None): The batch operation value.
        file_pattern (str | None): The file pattern value.
        filter_patterns (list[str]): The filter patterns value.
        operation (str | None): The operation value.
        operation_type (str | None): The operation type value.
        parallel_processing (bool): The parallel processing value.
        recursive (bool): The recursive value.
        source_directory (str): The source directory value.
        target_format (str | None): The target format value.
    """

    source_directory: str = Field(description="Directory containing SolidWorks files")
    operation_type: str | None = Field(
        default=None,
        description="Type of operation (rebuild, save_as, export, update_properties)",
    )
    batch_operation: str | None = Field(
        default=None, description="Batch operation alias"
    )
    target_format: str | None = Field(
        default=None, description="Target format for export operations"
    )
    file_pattern: str | None = Field(default=None, description="File pattern alias")
    parallel_processing: bool = Field(
        default=False, description="Parallel processing alias"
    )
    operation: str | None = Field(default=None, description="Operation alias")
    recursive: bool = Field(
        default=False, description="Process subdirectories recursively"
    )
    filter_patterns: list[str] = Field(
        default=["*.sldprt", "*.sldasm"], description="File patterns to process"
    )

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the batch process input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        if self.operation_type is None:
            self.operation_type = self.batch_operation or self.operation or "export"


class TemplateInput(CompatInput):
    """Input schema for template operations.

    Attributes:
        base_file (str | None): The base file value.
        include_custom_properties (bool): The include custom properties value.
        include_features (list[str]): The include features value.
        include_materials (bool): The include materials value.
        metadata (dict[str, Any]): The metadata value.
        output_path (str | None): The output path value.
        source_model (str | None): The source model value.
        template_name (str): The template name value.
        template_type (str): The template type value.
    """

    template_type: str = Field(description="Type of template (part, assembly, drawing)")
    template_name: str = Field(description="Name for the template")
    base_file: str | None = Field(
        default=None, description="Base file to create template from"
    )
    source_model: str | None = Field(default=None, description="Source model alias")
    output_path: str | None = Field(default=None, description="Output path alias")
    include_custom_properties: bool = Field(
        default=False, description="Include custom properties alias"
    )
    include_materials: bool = Field(
        default=False, description="Include materials alias"
    )
    include_features: list[str] = Field(
        default_factory=list, description="Include features alias"
    )
    metadata: dict[str, Any] = Field(
        default={}, description="Template metadata and properties"
    )


async def register_automation_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register automation tools with FastMCP.

    Registers comprehensive automation tools for SolidWorks workflow orchestration including
    VBA generation, macro recording, batch processing, and template management.

    Args:
        mcp (FastMCP): The mcp value.
        adapter (SolidWorksAdapter): Adapter instance used for the operation.
        config (dict[str, Any]): Configuration values for the operation.

    Returns:
        int: The computed numeric result.
    """
    mcp = with_tool_boundary(mcp)
    tool_count = 0

    @mcp.tool()
    async def generate_vba_code(input_data: GenerateVBAInput) -> dict[str, Any]:
        """Write a VBA macro skeleton for an operation you describe: the SolidWorks connection, the active document and optional error handling, with the operation itself left as a TODO.

        Use it as a starting point for a custom macro. For a working macro for a
        specific feature, use a `generate_vba_*` tool (extrusion, revolve, mates,
        drawing views, batch export). The macro comes back as text for the SolidWorks
        VBA editor; `execute_macro` runs only binary .swp files. Read-only. Nothing runs
        in SolidWorks. Returns: `vba_code` with `code`, `operation`, `target_document`,
        `style`, `lines_of_code` and `includes_error_handling`.

        Args:
            input_data: The macro to write. Nothing is required: give
                `operation_description` (it also names the Sub, as
                "Macro_...") and `target_document`; `include_error_handling` has
                a default.

        Returns:
            dict[str, Any]: The macro text.
        """
        if hasattr(adapter, "generate_vba_code"):
            result = await adapter.generate_vba_code(input_data.model_dump())
            require_success(result, "Failed to generate VBA code")
            return {
                "status": "success",
                "message": f"Generated VBA code for: {input_data.operation_description}",
                "data": result.data,
                "execution_time": result.execution_time,
            }

        # Build a VBA code skeleton from the operation description. This
        # is real, usable output (a labelled template), not a stand-in
        # for a SolidWorks operation that was supposed to run.
        description = vba_string(
            input_data.operation_description, "operation_description"
        )
        parameters = "\n".join(
            f"' {vba_string(name, 'parameters')} =\n"
            f"'     {vba_string(value, 'parameters')}"
            for name, value in input_data.parameters.items()
        )
        sample_vba = f"""
' Generated VBA code for: {description}
' Target: {vba_string(input_data.target_document, "target_document")}
' Generated by: SolidWorks MCP Server
{parameters}

Option Explicit

Sub {vba_identifier(f"Macro {input_data.operation_description}")}()
Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2

{("On Error GoTo ErrorHandler" if input_data.include_error_handling else "")}

' Connect to SolidWorks
Set swApp = Application.SldWorks
Set swModel = swApp.ActiveDoc

If swModel Is Nothing Then
    MsgBox "No active document found"
    Exit Sub
End If

' Main operation code would go here
' TODO: Implement specific operation, then change this message
MsgBox "Template only: nothing was changed"
Exit Sub

{("ErrorHandler:" if input_data.include_error_handling else "")}
{('    MsgBox "Error: " & Err.Description' if input_data.include_error_handling else "")}

End Sub
"""

        return {
            "status": "success",
            "message": f"Generated VBA code for: {input_data.operation_description}",
            "vba_code": {
                "code": sample_vba.strip(),
                "operation": input_data.operation_description,
                "target_document": input_data.target_document,
                "style": input_data.code_style,
                "lines_of_code": len(sample_vba.strip().split("\n")),
                "includes_error_handling": input_data.include_error_handling,
            },
        }

    @mcp.tool()
    async def batch_process_files(input_data: BatchProcessInput) -> dict[str, Any]:
        """Run one operation (rebuild, save as, export or property update) on every matching file in a folder.

        Not available yet: no adapter implements it, so every call returns an error with
        `error_type: "not_supported"`. It is planned for a future release. To export
        several files today, open each with `open_model` and use `export_step`.
        Changes: once available, opens, changes and saves each file. Returns: once available, a per-file result under `data`.

        Args:
            input_data: The batch. `source_directory` is required; `operation_type`,
                `file_pattern`, `target_format` and `recursive` have defaults.

        Returns:
            dict[str, Any]: The results, or a `not_supported` error.
        """
        require_capability(
            adapter,
            "batch_process_files",
            "Active adapter does not support batch_process_files; no "
            f"files in {input_data.source_directory} were processed.",
        )
        result = await adapter.batch_process_files(input_data.model_dump())
        require_success(result, "Batch processing failed")
        return {
            "status": "success",
            "message": f"Batch {input_data.operation_type} completed",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_template(input_data: TemplateInput) -> dict[str, Any]:
        """Create a part, assembly or drawing template file (.prtdot, .asmdot, .drwdot) with standard settings.

        Not available yet: no adapter implements it, so every call returns an error with
        `error_type: "not_supported"`. It is planned for a future release.
        Changes: once available, writes the template file. Returns: once available, the
        template's path and settings under `data`.

        Args:
            input_data: The template. `template_type` and `template_name` are
                required; `source_model`, `output_path` and the include switches have
                defaults.

        Returns:
            dict[str, Any]: The template, or a `not_supported` error.
        """
        require_capability(
            adapter,
            "create_template",
            "Active adapter does not support create_template; no "
            f"{input_data.template_type} template "
            f"'{input_data.template_name}' was created.",
        )
        result = await adapter.create_template(input_data.model_dump())
        require_success(result, "Template creation failed")
        return {
            "status": "success",
            "message": f"Created {input_data.template_type} template: {input_data.template_name}",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    tool_count = 3  # Number of tools registered
    return tool_count
