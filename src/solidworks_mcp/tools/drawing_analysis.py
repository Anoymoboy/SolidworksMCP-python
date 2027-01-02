"""Advanced Drawing Analysis tools for SolidWorks MCP Server.

Provides advanced analysis capabilities for drawing documents including dimension
analysis, view analysis, annotation checking, and compliance verification.
"""

from typing import Any

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import SolidWorksAdapter
from .file_facts import file_fact_snapshot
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

# Input schemas for drawing analysis


class ActiveDrawingInput(CompatInput):
    """Input schema for a read of the active drawing.

    Attributes:
        drawing_path (str | None): A drawing to open first.
    """

    drawing_path: str | None = Field(
        default=None,
        description="A .slddrw to open first; the active drawing when left out",
    )


class AnnotationAnalysisInput(ActiveDrawingInput):
    """Input schema for reading a drawing's annotations.

    Attributes:
        drawing_path (str | None): A drawing to open first.
    """


class DimensionAnalysisInput(ActiveDrawingInput):
    """Input schema for reading a drawing's dimensions.

    Attributes:
        drawing_path (str | None): A drawing to open first.
    """


class DrawingAnalysisInput(CompatInput):
    """Input schema for drawing analysis operations.

    Attributes:
        analysis_depth (str): The analysis depth value.
        analysis_type (str): The analysis type value.
        drawing_path (str): The drawing path value.
        generate_report (bool): The generate report value.
        standards_check (bool): The standards check value.
    """

    drawing_path: str = Field(description="Path to drawing file (.slddrw)")
    analysis_type: str = Field(
        default="comprehensive",
        description="Analysis type (comprehensive, dimensions, views, annotations)",
    )
    analysis_depth: str = Field(default="Basic", description="Analysis depth level")
    standards_check: bool = Field(
        default=True, description="Check against drafting standards"
    )
    generate_report: bool = Field(default=True, description="Generate detailed report")


class ComplianceCheckInput(CompatInput):
    """Input schema for standards compliance checking.

    Attributes:
        check_sheet_format (bool): The check sheet format value.
        check_title_block (bool): The check title block value.
        drawing_path (str): The drawing path value.
        standard (str): The standard value.
        standards_to_check (list[str]): The standards to check value.
    """

    drawing_path: str = Field(description="Path to drawing file")
    standard: str = Field(
        default="ISO", description="Standard to check against (ISO, ANSI, DIN)"
    )
    standards_to_check: list[str] = Field(
        default_factory=lambda: ["ISO"], description="Standards list alias"
    )
    check_title_block: bool = Field(
        default=True, description="Check title block compliance"
    )
    check_sheet_format: bool = Field(
        default=True, description="Check sheet format compliance"
    )


async def register_drawing_analysis_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: Any
) -> int:
    """Register advanced drawing analysis tools with FastMCP.

    Args:
        mcp (FastMCP): The mcp value.
        adapter (SolidWorksAdapter): Adapter instance used for the operation.
        config (Any): Configuration values for the operation.

    Returns:
        int: The computed numeric result.

    Example:
                        >>> tool_count = await register_drawing_analysis_tools(mcp, adapter, config)
    """
    mcp = with_tool_boundary(mcp)

    async def _open_drawing(path: str | None) -> None:
        if path:
            opened = await adapter.open_model(path)
            require_success(opened, f"Failed to open {path}")

    tool_count = 0

    @mcp.tool()
    async def analyze_drawing_comprehensive(
        input_data: DrawingAnalysisInput,
    ) -> dict[str, Any]:
        """Run every drawing check (dimensions, views, annotations, standards) on a drawing file in one call.

        Not available yet: no adapter implements it, so every call returns an error with
        `error_type: "not_supported"`. It is planned for a future release. To see what a
        drawing holds today, use `list_drawing_views`. Read-only. Returns: once
        available, the combined findings under `data`.

        Args:
            input_data: The drawing to check. `drawing_path` (.slddrw) is required;
                `analysis_type`, `analysis_depth`, `standards_check` and
                `generate_report` have defaults.

        Returns:
            dict[str, Any]: The findings, or a `not_supported` error.
        """
        require_capability(
            adapter,
            "analyze_drawing_comprehensive",
            "Active adapter does not support "
            "analyze_drawing_comprehensive; no analysis of "
            f"{input_data.drawing_path} was performed.",
        )
        result = await adapter.analyze_drawing_comprehensive(input_data.model_dump())
        require_success(result, "Failed to analyze drawing")
        return {
            "status": "success",
            "message": "Comprehensive drawing analysis completed",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def analyze_drawing_dimensions(
        input_data: DimensionAnalysisInput | None = None,
    ) -> dict[str, Any]:
        """List every dimension on the active drawing with its view, value and text.

        Use it to check a drawing's sizes against the model and to see which
        views have no dimensions. Read-only. Needs: an active drawing (or
        `drawing_path`, opened first). Returns: `data` with `dimensions` (each
        `view`, `name`, `kind`, `value` in mm or degrees, `units`, `text` and
        `driven`), `count` and `per_view` counts.

        Args:
            input_data: Optional `drawing_path` to open first.

        Returns:
            dict[str, Any]: The dimensions.
        """
        input_data = normalize_input(input_data or {}, DimensionAnalysisInput)
        require_capability(
            adapter,
            "analyze_drawing_dimensions",
            "The active adapter does not support analyze_drawing_dimensions; "
            "nothing was read.",
        )
        await _open_drawing(input_data.drawing_path)
        result = await adapter.analyze_drawing_dimensions()
        require_success(result, "Failed to read the drawing's dimensions")
        data = result.data or {}
        views = ", ".join(f"{k} {v}" for k, v in (data.get("per_view") or {}).items())
        return {
            "status": "success",
            "message": f"{data.get('count', 0)} dimensions ({views or 'no views'})",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def analyze_drawing_annotations(
        input_data: AnnotationAnalysisInput | None = None,
    ) -> dict[str, Any]:
        """List the notes, symbols, center marks, GD&T, datums and dimensions on the active drawing.

        The sheet format's own items (title block labels and fields) are
        counted apart. Read-only. Needs: an active drawing (or
        `drawing_path`, opened first). Returns: `data` with `annotations`
        (each `view`, `type`, `name`, `text` for notes, `dangling`), `count`,
        `by_type`, `per_view`, `dangling` and `sheet_format_items`.

        Args:
            input_data: Optional `drawing_path` to open first.

        Returns:
            dict[str, Any]: The annotations.
        """
        input_data = normalize_input(input_data or {}, AnnotationAnalysisInput)
        require_capability(
            adapter,
            "analyze_drawing_annotations",
            "The active adapter does not support analyze_drawing_annotations; "
            "nothing was read.",
        )
        await _open_drawing(input_data.drawing_path)
        result = await adapter.analyze_drawing_annotations()
        require_success(result, "Failed to read the drawing's annotations")
        data = result.data or {}
        kinds = ", ".join(f"{k} {v}" for k, v in (data.get("by_type") or {}).items())
        return {
            "status": "success",
            "message": f"{data.get('count', 0)} annotations ({kinds or 'none'}); "
            f"{data.get('dangling', 0)} dangling",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def check_drawing_compliance(
        input_data: ComplianceCheckInput,
    ) -> dict[str, Any]:
        """Check a drawing's title block and sheet format against a drafting standard (ISO, ANSI or DIN).

        Not available yet: no adapter implements it, so every call returns an error with
        `error_type: "not_supported"`. It is planned for a future release. For the same
        check on the active drawing, `check_drawing_standards` is also not available
        yet. Read-only. Returns: once available, the compliance findings under `data`.

        Args:
            input_data: The drawing and standard. `drawing_path` is required;
                `standard` defaults to "ISO", and `check_title_block` and
                `check_sheet_format` default to on.

        Returns:
            dict[str, Any]: The findings, or a `not_supported` error.
        """
        require_capability(
            adapter,
            "check_drawing_compliance",
            "Active adapter does not support check_drawing_compliance; "
            f"no {input_data.standard} compliance check was performed.",
        )
        result = await adapter.check_drawing_compliance(input_data.model_dump())
        require_success(result, "Compliance check failed")
        return {
            "status": "success",
            "message": f"Standards compliance check completed for {input_data.standard}",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def analyze_drawing_views(
        input_data: ActiveDrawingInput | None = None,
    ) -> dict[str, Any]:
        """Describe every view on the active drawing: type, orientation, scale, parent and place.

        Read it to find a view's name before adding a section, detail,
        projection or dimension, and to check what a drawing holds. Read-only.
        Needs: an active drawing (or `drawing_path`, opened first). Returns:
        `data` with `views` (each `name`, `type` such as model, section,
        detail or projected, `orientation`, `scale` such as "2:1",
        `scale_decimal`, `parent`, `model`, `position_mm` and `outline_mm`,
        sheet mm) and `count`.

        Args:
            input_data: Optional `drawing_path` to open first.

        Returns:
            dict[str, Any]: The views.
        """
        input_data = normalize_input(input_data or {}, ActiveDrawingInput)
        require_capability(
            adapter,
            "analyze_drawing_views",
            "The active adapter does not support analyze_drawing_views; nothing "
            "was read.",
        )
        await _open_drawing(input_data.drawing_path)
        result = await adapter.analyze_drawing_views()
        require_success(result, "Failed to analyze the drawing views")
        data = result.data or {}
        kinds = ", ".join(
            f"{v.get('name')} ({v.get('type')}, {v.get('scale')})"
            for v in data.get("views") or []
        )
        return {
            "status": "success",
            "message": f"{data.get('count', 0)} views: {kinds or 'none'}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def generate_drawing_report(input_data: dict[str, Any]) -> dict[str, Any]:
        """Write a quality report that combines every drawing check.

        Not available yet: no adapter implements it, so every call returns an error with
        `error_type: "not_supported"`. It is planned for a future release. Read-only.
        Returns: once available, the report under `data`.

        Args:
            input_data: A mapping with the `drawing_path` of the drawing to report
                on.

        Returns:
            dict[str, Any]: The report, or a `not_supported` error.
        """
        if hasattr(adapter, "generate_drawing_report"):
            result = await adapter.generate_drawing_report(input_data)
            require_success(result, "Failed to generate drawing report")
            return {
                "status": "success",
                "message": "Drawing quality report generated successfully",
                "data": result.data,
                "execution_time": result.execution_time,
            }

        drawing_path = input_data.get("drawing_path", "")

        raise UnsupportedOperationError(
            "Active adapter does not support generate_drawing_report; "
            f"no report for {drawing_path} was generated."
        )

    @mcp.tool()
    async def compare_drawing_versions(input_data: dict[str, Any]) -> dict[str, Any]:
        """Compare two drawing files on disk: whether they are byte-identical, and how their sizes differ.

        Use it to tell whether a drawing changed between two saved versions. It does not
        open SolidWorks, so it can't say which views, dimensions or notes differ. Needs:
        both files on disk. Read-only. Returns: `comparison` with `file_1` and `file_2`
        (size, modified time, SHA-256), `identical` and `size_delta_bytes`.

        Args:
            input_data: A mapping with both full paths, `drawing_version_1` and
                `drawing_version_2`; both are required.

        Returns:
            dict[str, Any]: The comparison.
        """
        drawing_v1 = input_data.get("drawing_version_1", "")
        drawing_v2 = input_data.get("drawing_version_2", "")

        if not drawing_v1 or not drawing_v2:
            raise InvalidInputError(
                "compare_drawing_versions requires both "
                "drawing_version_1 and drawing_version_2 paths."
            )

        file_1 = file_fact_snapshot(drawing_v1)
        file_2 = file_fact_snapshot(drawing_v2)

        missing = [
            path
            for path, snapshot in ((drawing_v1, file_1), (drawing_v2, file_2))
            if snapshot is None
        ]
        if missing:
            raise ToolOperationError(
                "Cannot compare drawing versions; file(s) not found "
                f"on disk: {', '.join(missing)}. No SolidWorks-level "
                "diff was performed."
            )

        assert file_1 is not None
        assert file_2 is not None
        identical = file_1["sha256"] == file_2["sha256"]

        return {
            "status": "success",
            "message": (
                "Drawing files are byte-identical"
                if identical
                else "Drawing files differ on disk"
            ),
            "comparison": {
                "file_1": file_1,
                "file_2": file_2,
                "identical": identical,
                "size_delta_bytes": file_2["size_bytes"] - file_1["size_bytes"],
            },
            "note": (
                "This is a filesystem-level comparison only; no "
                "SolidWorks session was opened, so geometric, "
                "dimension, and annotation differences were not "
                "analyzed."
            ),
        }

    @mcp.tool()
    async def validate_drawing_completeness(
        input_data: ActiveDrawingInput | None = None,
    ) -> dict[str, Any]:
        """Check the active drawing for what it lacks; each finding names the tool that fixes it.

        Finishes a drawing: `complete` is true when nothing is missing.
        Findings (`code`): `no_views`; `view_without_dimensions` (a model,
        projected or section view with none; pictorial and detail views are
        left out); `view_off_sheet`; `empty_title_field` (a field the title
        block shows); `model_dimension_not_shown` (a model dimension whose
        size no drawing dimension shows, by name or by value in the same
        units). Fix each with the tool its `message` names, then check again. Read-only. Needs: an
        active drawing (or `drawing_path`, opened first). Returns: `data` with
        `complete`, `findings` (each `code`, `message`, and `view`, `field` or
        `dimension`), `by_code` and what was `checked`.

        Args:
            input_data: Optional `drawing_path` to open first.

        Returns:
            dict[str, Any]: The findings.
        """
        input_data = normalize_input(input_data or {}, ActiveDrawingInput)
        require_capability(
            adapter,
            "validate_drawing_completeness",
            "The active adapter does not support validate_drawing_completeness; "
            "nothing was checked.",
        )
        await _open_drawing(input_data.drawing_path)
        result = await adapter.validate_drawing_completeness()
        require_success(result, "Failed to check the drawing")
        data = result.data or {}
        codes = ", ".join(f"{k} {v}" for k, v in (data.get("by_code") or {}).items())
        return {
            "status": "success",
            "message": "The drawing is complete"
            if data.get("complete")
            else f"The drawing is not complete: {codes}",
            "data": data,
            "execution_time": result.execution_time,
        }

    tool_count = 8  # Legacy count expected by tests
    return tool_count
