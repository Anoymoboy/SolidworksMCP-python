"""Tests for SolidWorks automation tools."""

from unittest.mock import AsyncMock, Mock

import pytest
from fastmcp import FastMCP

from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter
from solidworks_mcp.config import (
    AdapterType,
    DeploymentMode,
    SecurityLevel,
    SolidWorksMCPConfig,
)
from solidworks_mcp.tools.automation import (
    BatchProcessInput,
    GenerateVBAInput,
    TemplateInput,
    VBAGenerationInput,
    register_automation_tools,
)


class TestAutomationTools:
    """Test suite for automation tools."""

    @pytest.mark.asyncio
    async def test_register_automation_tools(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test that automation tools register correctly."""
        tool_count = await register_automation_tools(
            mcp_server, mock_adapter, mock_config
        )
        assert tool_count == 3

    @pytest.mark.asyncio
    async def test_generate_vba_code_success(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test successful VBA code generation."""
        await register_automation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.generate_vba_code = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "vba_code": "Sub CreateExtrusion()\n    ' Generated VBA code\n    swModel.FeatureManager.FeatureExtrusion2(...)\nEnd Sub",
                    "operation_type": "Extrusion",
                    "parameter_count": 15,
                    "estimated_execution_time": 2.1,
                    "complexity_level": "High",
                },
                execution_time=0.8,
            )
        )

        input_data = VBAGenerationInput(
            operation_type="Extrusion",
            parameters={
                "sketch_name": "Sketch1",
                "depth": 25.0,
                "direction": "Blind",
                "reverse_direction": False,
                "draft_angle": 0.0,
                "draft_outward": True,
                "thin_feature": False,
                "merge_result": True,
                "start_condition": "SketchPlane",
                "end_condition": "Blind",
                "end_condition_reference": None,
                "offset_parameters": {},
                "feature_scope": "All bodies",
                "auto_select": True,
                "assembly_feature_scope": "All components",
            },
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "generate_vba_code":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert "CreateExtrusion" in result["data"]["vba_code"]
        assert result["data"]["parameter_count"] == 15
        assert result["data"]["complexity_level"] == "High"
        mock_adapter.generate_vba_code.assert_called_once()

    @pytest.mark.asyncio
    async def test_batch_process_files_success(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test successful batch file processing."""
        await register_automation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.batch_process_files = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "total_files": 10,
                    "processed_files": 9,
                    "failed_files": 1,
                    "processing_time": 45.2,
                    "operation": "Update custom properties",
                    "results": [
                        {"file": "part1.sldprt", "status": "success"},
                        {"file": "part2.sldprt", "status": "success"},
                        {
                            "file": "part3.sldprt",
                            "status": "failed",
                            "error": "File locked",
                        },
                        # ... more results
                    ],
                },
                execution_time=45.2,
            )
        )

        input_data = BatchProcessInput(
            source_directory="./parts/",
            operation="Update custom properties",
            operation_parameters={
                "properties": {"Author": "Engineer", "Revision": "A"},
                "overwrite_existing": True,
            },
            file_pattern="*.sldprt",
            include_subdirectories=True,
            parallel_processing=True,
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "batch_process_files":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert result["data"]["total_files"] == 10
        assert result["data"]["processed_files"] == 9
        assert result["data"]["failed_files"] == 1
        mock_adapter.batch_process_files.assert_called_once()

    @pytest.mark.asyncio
    async def test_create_template_success(self, mcp_server, mock_adapter, mock_config):
        """Test successful template creation."""
        await register_automation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.create_template = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "template_file": "custom_part_template.prtdot",
                    "template_type": "Part",
                    "included_features": [
                        "Base sketch",
                        "Custom properties",
                        "Material assignment",
                    ],
                    "settings_captured": 15,
                    "template_size": "125 KB",
                },
                execution_time=2.8,
            )
        )

        input_data = TemplateInput(
            source_model="reference_part.sldprt",
            template_name="Custom Part Template",
            template_type="Part",
            output_path="templates/custom_part_template.prtdot",
            include_custom_properties=True,
            include_materials=True,
            include_features=["Base sketch"],
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "create_template":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert result["data"]["template_file"] == "custom_part_template.prtdot"
        assert result["data"]["settings_captured"] == 15
        mock_adapter.create_template.assert_called_once()

    @pytest.mark.asyncio
    async def test_automation_error_handling(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test error handling in automation operations."""
        await register_automation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.generate_vba_code = AsyncMock(
            return_value=Mock(
                is_success=False,
                error="Invalid operation parameters",
                execution_time=0.1,
            )
        )

        input_data = VBAGenerationInput(
            operation_type="Invalid Operation", parameters={}
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "generate_vba_code":
                tool_func = tool.fn
                break

        result = await tool_func(input_data=input_data)
        assert result["status"] == "error"
        assert "Invalid operation parameters" in result["message"]

    @pytest.mark.unit
    def test_vba_generation_input_validation(self):
        """Test input validation for VBA generation."""
        # Valid input
        valid_input = GenerateVBAInput(
            operation_type="Extrusion", parameters={"depth": 25.0}
        )
        assert valid_input.operation_type == "Extrusion"
        assert valid_input.parameters["depth"] == 25.0

    @pytest.mark.unit
    def test_batch_processing_input_validation(self):
        """Test input validation for batch processing."""
        # Valid input
        valid_input = BatchProcessInput(
            source_directory="./parts/", operation="Export STEP"
        )
        assert valid_input.source_directory == "./parts/"
        assert valid_input.operation == "Export STEP"

        # Test with optional parameters
        full_input = BatchProcessInput(
            source_directory="./parts/",
            operation="Export STEP",
            file_pattern="*.sldprt",
            parallel_processing=True,
        )
        assert full_input.file_pattern == "*.sldprt"
        assert full_input.parallel_processing is True


def _make_mcp():
    """Create a plain FastMCP instance."""
    mcp = FastMCP("test")
    return mcp


def _make_config():
    """Test make config."""

    return SolidWorksMCPConfig(
        deployment_mode=DeploymentMode.LOCAL,
        security_level=SecurityLevel.MINIMAL,
        adapter_type=AdapterType.MOCK,
        mock_solidworks=True,
    )


async def _get_tool(mcp, name: str):
    """Test get tool."""

    for tool in await mcp.list_tools():
        if tool.name == name:
            return tool.fn
    raise KeyError(f"Tool {name!r} not registered in list_tools()")


class TestAutomationExceptionPaths:
    """Test automation exception paths."""

    @pytest.mark.asyncio
    async def test_batch_process_files_exception(self):
        """Line 462 — exception in batch_process_files."""
        from solidworks_mcp.tools.automation import (
            BatchProcessInput,
            register_automation_tools,
        )

        mcp = _make_mcp()
        adapter = MockSolidWorksAdapter({})
        adapter.batch_process_files = AsyncMock(side_effect=RuntimeError("batch boom"))
        await register_automation_tools(mcp, adapter, _make_config())

        fn = await _get_tool(mcp, "batch_process_files")
        result = await fn(
            BatchProcessInput(source_directory="/tmp", operation_type="rebuild")
        )
        assert result["status"] == "error"


@pytest.mark.asyncio
async def test_the_vba_skeleton_has_a_valid_name_and_promises_nothing(
    mcp_server, mock_config
) -> None:
    await register_automation_tools(mcp_server, object(), mock_config)
    (tool,) = [
        t.fn for t in await mcp_server.list_tools() if t.name == "generate_vba_code"
    ]

    result = await tool(
        input_data={
            "operation_description": "3-hole plate, 10mm",
            "parameters": {"depth": 25},
        }
    )
    code = result["vba_code"]["code"]

    assert "Sub Macro_3_hole_plate_10mm()" in code
    assert '\' "depth" =\n\'     "25"' in code
    # The skeleton does nothing, so it must not report success, and an error
    # must end it rather than resume after the failing line.
    assert "completed successfully" not in code
    assert "Resume Next" not in code
