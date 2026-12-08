"""Template Management tools for SolidWorks MCP Server.

Provides compare_templates and list_template_library.
"""

from typing import Any

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import SolidWorksAdapter
from .file_facts import file_fact_snapshot
from .input_compat import CompatInput
from .tool_boundary import (
    ToolOperationError,
    require_capability,
    require_success,
    with_tool_boundary,
)

# Input schemas for template management


class TemplateComparisonInput(CompatInput):
    """Input schema for comparing templates.

    Attributes:
        comparison_depth (str): The comparison depth value.
        comparison_type (str): The comparison type value.
        generate_report (bool): The generate report value.
        include_dimensions (bool): The include dimensions value.
        include_materials (bool): The include materials value.
        include_properties (bool): The include properties value.
        template1_path (str): The template1 path value.
        template2_path (str): The template2 path value.
    """

    template1_path: str = Field(description="Path to first template")
    template2_path: str = Field(description="Path to second template")
    comparison_type: str = Field(
        default="full", description="Comparison type (full, properties, dimensions)"
    )
    comparison_depth: str = Field(default="full", description="Comparison depth alias")
    include_properties: bool = Field(default=True, description="Include properties")
    include_dimensions: bool = Field(default=True, description="Include dimensions")
    include_materials: bool = Field(default=True, description="Include materials")
    generate_report: bool = Field(
        default=True, description="Generate comparison report"
    )


async def register_template_management_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: Any
) -> int:
    """Register template management tools with FastMCP.

    Args:
        mcp (FastMCP): The mcp value.
        adapter (SolidWorksAdapter): Adapter instance used for the operation.
        config (Any): Configuration values for the operation.

    Returns:
        int: The computed numeric result.

    Example:
                        >>> tool_count = await register_template_management_tools(mcp, adapter, config)
    """
    mcp = with_tool_boundary(mcp)
    tool_count = 0

    @mcp.tool()
    async def compare_templates(input_data: TemplateComparisonInput) -> dict[str, Any]:
        """Compare two template files on disk: whether they are byte-identical, and how their sizes differ.

        Use it to tell whether two templates are the same file. It does not read the
        templates' settings, so it can't say which properties or dimensions differ.
        Needs: both files on disk. Read-only. Returns: `comparison` with `file_1` and
        `file_2` (size, modified time, SHA-256), `identical` and `size_delta_bytes`.

        Args:
            input_data: The two templates. `template1_path` and `template2_path`
                are required; the comparison switches have defaults and are not used
                yet.

        Returns:
            dict[str, Any]: The comparison.
        """
        if hasattr(adapter, "compare_templates"):
            result = await adapter.compare_templates(input_data.model_dump())
            require_success(result, "Failed to compare templates")
            return {
                "status": "success",
                "message": "Template comparison completed",
                "data": result.data,
                "execution_time": result.execution_time,
            }

        file_1 = file_fact_snapshot(input_data.template1_path)
        file_2 = file_fact_snapshot(input_data.template2_path)

        missing = [
            path
            for path, snapshot in (
                (input_data.template1_path, file_1),
                (input_data.template2_path, file_2),
            )
            if snapshot is None
        ]
        if missing:
            raise ToolOperationError(
                "Cannot compare templates; file(s) not found on "
                f"disk: {', '.join(missing)}. No template-property "
                "diff was performed."
            )

        assert file_1 is not None
        assert file_2 is not None
        identical = file_1["sha256"] == file_2["sha256"]

        return {
            "status": "success",
            "message": (
                "Template files are byte-identical"
                if identical
                else "Template files differ on disk"
            ),
            "comparison": {
                "file_1": file_1,
                "file_2": file_2,
                "identical": identical,
                "size_delta_bytes": file_2["size_bytes"] - file_1["size_bytes"],
            },
            "note": (
                "This is a filesystem-level comparison only; template "
                "properties, dimensions, and formatting were not "
                "analyzed."
            ),
        }

    @mcp.tool()
    async def list_template_library(input_data: dict[str, Any]) -> dict[str, Any]:
        """List the templates in the shared template library.

        Not available yet: no adapter implements it, so every call returns an error with
        `error_type: "not_supported"`. It is planned for a future release. Read-only.
        Returns: once available, the library's templates under `data`.

        Args:
            input_data: A mapping of optional filters; none is required.

        Returns:
            dict[str, Any]: The templates, or a `not_supported` error.
        """
        require_capability(
            adapter,
            "list_template_library",
            "Active adapter does not support list_template_library; "
            "there is no local template registry to list.",
        )
        result = await adapter.list_template_library(input_data)
        require_success(result, "Failed to list template library")
        return {
            "status": "success",
            "message": "Template library listed successfully",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    tool_count = 2  # Template management tools
    return tool_count
