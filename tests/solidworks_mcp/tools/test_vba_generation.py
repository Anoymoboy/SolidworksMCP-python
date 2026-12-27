"""Tests for SolidWorks VBA generation tools."""

import re
from collections.abc import Mapping
from typing import Any
from unittest.mock import AsyncMock, Mock

import pytest
from fastmcp import FastMCP

from solidworks_mcp.tools.automation import register_automation_tools
from solidworks_mcp.tools.vba_generation import (
    VBAAssemblyInput,
    VBABatchInput,
    VBADrawingInput,
    VBAExtrusionInput,
    VBARevolveInput,
    register_vba_generation_tools,
)


class TestVBAGenerationTools:
    """Test suite for VBA generation tools."""

    @pytest.mark.asyncio
    async def test_register_vba_generation_tools(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test that VBA generation tools register correctly."""
        tool_count = await register_vba_generation_tools(
            mcp_server, mock_adapter, mock_config
        )
        assert tool_count == 10

    @pytest.mark.asyncio
    async def test_generate_vba_extrusion_success(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test successful VBA extrusion code generation."""
        await register_vba_generation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.generate_vba_extrusion = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "vba_code": """Sub CreateAdvancedExtrusion()
    Dim swApp As SldWorks.SldWorks
    Dim swModel As SldWorks.ModelDoc2
    Dim swFeature As SldWorks.Feature

    Set swApp = Application.SldWorks
    Set swModel = swApp.ActiveDoc

    swModel.FeatureManager.FeatureExtrusion2 True, False, False, 0, 0, 25.0, 0.0, False, False, False, False, 0.0, 0.0, False, False, False, False, True, True, True
End Sub""",
                    "operation": "Advanced Extrusion",
                    "parameter_count": 19,
                    "complexity_reason": "Exceeds COM parameter limit",
                    "execution_method": "VBA Macro",
                },
                execution_time=0.5,
            )
        )

        input_data = VBAExtrusionInput(
            sketch_name="Sketch1",
            depth=25.0,
            direction="Blind",
            reverse_direction=False,
            draft_angle=5.0,
            draft_outward=True,
            thin_feature=False,
            thin_thickness1=2.0,
            thin_thickness2=2.0,
            merge_result=True,
            start_condition="SketchPlane",
            end_condition="Blind",
            end_condition_reference="",
            offset_parameters={},
            feature_scope="All bodies",
            auto_select=True,
            assembly_feature_scope="All components",
            custom_properties={"Generated": "VBA Tool"},
            advanced_options={"optimize_geometry": True},
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "generate_vba_extrusion":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert "CreateAdvancedExtrusion" in result["data"]["vba_code"]
        assert result["data"]["parameter_count"] == 19
        assert result["data"]["complexity_reason"] == "Exceeds COM parameter limit"
        mock_adapter.generate_vba_extrusion.assert_called_once()

    @pytest.mark.asyncio
    async def test_generate_vba_revolve_success(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test successful VBA revolve code generation."""
        await register_vba_generation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.generate_vba_revolve = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "vba_code": """Sub CreateAdvancedRevolve()
    Dim swApp As SldWorks.SldWorks
    Dim swModel As SldWorks.ModelDoc2

    Set swApp = Application.SldWorks
    Set swModel = swApp.ActiveDoc

    swModel.FeatureManager.FeatureRevolve2 True, True, False, False, False, False, 6.28318530717959, 0, False, False, 2.0, 2.0, False, False, False, False, True
End Sub""",
                    "operation": "Advanced Revolve",
                    "parameter_count": 17,
                    "axis_reference": "Line1",
                    "angle_degrees": 360.0,
                },
                execution_time=0.4,
            )
        )

        input_data = VBARevolveInput(
            sketch_name="Sketch2",
            axis_reference="Line1",
            angle_degrees=360.0,
            direction="One Direction",
            reverse_direction=False,
            thin_feature=True,
            thin_thickness1=2.0,
            thin_thickness2=2.0,
            merge_result=True,
            start_angle=0.0,
            end_condition="Blind",
            draft_angle=0.0,
            draft_outward=False,
            feature_scope="Selected bodies",
            auto_select=True,
            assembly_feature_scope="Selected components",
            custom_properties={},
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "generate_vba_revolve":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert "CreateAdvancedRevolve" in result["data"]["vba_code"]
        assert result["data"]["parameter_count"] == 17
        assert result["data"]["angle_degrees"] == 360.0
        mock_adapter.generate_vba_revolve.assert_called_once()

    @pytest.mark.asyncio
    async def test_generate_vba_assembly_insert_success(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test successful VBA assembly component insertion."""
        await register_vba_generation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.generate_vba_assembly_insert = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "vba_code": """Sub InsertAssemblyComponent()
    Dim swApp As SldWorks.SldWorks
    Dim swAssembly As SldWorks.AssemblyDoc
    Dim swComponent As SldWorks.Component2

    Set swApp = Application.SldWorks
    Set swAssembly = swApp.ActiveDoc

    Set swComponent = swAssembly.AddComponent5("C:\\Parts\\bracket.sldprt", "", True, "", 0, 0, 0)
End Sub""",
                    "operation": "Assembly Component Insertion",
                    "component_file": "C:\\Parts\\bracket.sldprt",
                    "insertion_point": [0, 0, 0],
                    "suppress_on_insert": False,
                },
                execution_time=0.3,
            )
        )

        input_data = VBAAssemblyInput(
            assembly_file="main_assembly.sldasm",
            component_file="C:\\Parts\\bracket.sldprt",
            insertion_point=[0, 0, 0],
            configuration="Default",
            suppress_on_insert=False,
            reference_component="",
            mate_references=[],
            positioning_method="Origin",
            component_properties={},
            display_state="Default",
            lightweight=False,
            envelope=False,
            exclude_from_bom=False,
            fixed_component=False,
            smart_fasteners=True,
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "generate_vba_assembly_insert":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert "InsertAssemblyComponent" in result["data"]["vba_code"]
        assert result["data"]["component_file"] == "C:\\Parts\\bracket.sldprt"
        mock_adapter.generate_vba_assembly_insert.assert_called_once()

    @pytest.mark.asyncio
    async def test_generate_vba_drawing_views_success(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test successful VBA drawing views generation."""
        await register_vba_generation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.generate_vba_drawing_views = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "vba_code": """Sub CreateDrawingViews()
    Dim swApp As SldWorks.SldWorks
    Dim swDrawing As SldWorks.DrawingDoc
    Dim swView As SldWorks.View

    Set swApp = Application.SldWorks
    Set swDrawing = swApp.ActiveDoc

    Set swView = swDrawing.CreateDrawViewFromModelView3("C:\\Models\\part.sldprt", "*Front", 0.1, 0.1, 0)
End Sub""",
                    "operation": "Drawing Views Creation",
                    "model_file": "C:\\Models\\part.sldprt",
                    "views_to_create": ["Front", "Right", "Top", "Isometric"],
                    "total_views": 4,
                },
                execution_time=1.2,
            )
        )

        input_data = VBADrawingInput(
            drawing_file="part_drawing.slddrw",
            model_file="C:\\Models\\part.sldprt",
            sheet_name="Sheet1",
            views_to_create=["Front", "Right", "Top", "Isometric"],
            view_positions=[[0.1, 0.1], [0.3, 0.1], [0.1, 0.3], [0.3, 0.3]],
            view_scales=["1:1", "1:1", "1:1", "1:2"],
            view_orientations=["*Front", "*Right", "*Top", "*Isometric"],
            sheet_format="A (ANSI) Landscape",
            template_file="",
            auto_position_views=True,
            include_dimensions=True,
            include_annotations=True,
            display_hidden_edges=False,
            view_quality="High",
            custom_properties={},
            advanced_options={},
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "generate_vba_drawing_views":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert "CreateDrawingViews" in result["data"]["vba_code"]
        assert result["data"]["total_views"] == 4
        mock_adapter.generate_vba_drawing_views.assert_called_once()

    @pytest.mark.asyncio
    async def test_generate_vba_batch_export_success(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test successful VBA batch export generation."""
        await register_vba_generation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.generate_vba_batch_export = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "vba_code": """Sub BatchExportFiles()
    Dim swApp As SldWorks.SldWorks
    Dim swModel As SldWorks.ModelDoc2
    Dim errors As Long
    Dim warnings As Long

    Set swApp = Application.SldWorks
    ' Batch export logic here
End Sub""",
                    "operation": "Batch Export",
                    "export_format": "STEP",
                    "file_count": 25,
                    "source_directory": "C:\\Models\\",
                    "export_directory": "C:\\Exports\\",
                },
                execution_time=0.8,
            )
        )

        input_data = VBABatchInput(
            source_directory="C:\\Models\\",
            export_directory="C:\\Exports\\",
            export_format="STEP",
            file_pattern="*.sldprt",
            include_subdirectories=True,
            export_options={
                "step_version": "AP214",
                "units": "mm",
                "precision": "high",
            },
            overwrite_existing=False,
            create_log=True,
            parallel_processing=False,
            error_handling="Continue",
            backup_originals=False,
            custom_naming_pattern="",
            pre_processing_steps=[],
            post_processing_steps=[],
            recursive=True,
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "generate_vba_batch_export":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert "BatchExportFiles" in result["data"]["vba_code"]
        assert result["data"]["export_format"] == "STEP"
        mock_adapter.generate_vba_batch_export.assert_called_once()

    @pytest.mark.asyncio
    async def test_vba_generation_error_handling(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test error handling in VBA generation."""
        await register_vba_generation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.generate_vba_extrusion = AsyncMock(
            return_value=Mock(
                is_success=False, error="Invalid sketch reference", execution_time=0.1
            )
        )

        input_data = VBAExtrusionInput(sketch_name="InvalidSketch", depth=25.0)

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "generate_vba_extrusion":
                tool_func = tool.fn
                break

        result = await tool_func(input_data=input_data)
        assert result["status"] == "error"
        assert "Invalid sketch reference" in result["message"]

    @pytest.mark.unit
    def test_vba_extrusion_input_validation(self):
        """Test input validation for VBA extrusion."""
        # Valid input
        valid_input = VBAExtrusionInput(sketch_name="Sketch1", depth=25.0)
        assert valid_input.sketch_name == "Sketch1"
        assert valid_input.depth == 25.0

        # Test with all optional parameters
        full_input = VBAExtrusionInput(
            sketch_name="Sketch1",
            depth=25.0,
            direction="Blind",
            reverse_direction=False,
            draft_angle=5.0,
            thin_feature=True,
            merge_result=True,
        )
        assert full_input.draft_angle == 5.0
        assert full_input.thin_feature is True

    @pytest.mark.unit
    def test_vba_batch_input_validation(self):
        """Test input validation for VBA batch operations."""
        # Valid input
        valid_input = VBABatchInput(
            source_directory="./models/",
            export_directory="./exports/",
            export_format="STEP",
        )
        assert valid_input.source_directory == "./models/"
        assert valid_input.export_format == "STEP"

        # Test with optional parameters
        full_input = VBABatchInput(
            source_directory="./models/",
            export_directory="./exports/",
            export_format="IGES",
            file_pattern="*.sldprt",
            include_subdirectories=True,
            parallel_processing=False,
        )
        assert full_input.file_pattern == "*.sldprt"
        assert full_input.parallel_processing is False

    @pytest.mark.performance
    async def test_vba_generation_performance(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test performance characteristics of VBA generation."""
        await register_vba_generation_tools(mcp_server, mock_adapter, mock_config)

        # Mock a complex operation that should trigger VBA generation
        mock_adapter.generate_vba_extrusion = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "vba_code": "Test VBA Code",
                    "parameter_count": 25,  # High complexity
                    "generation_time": 0.8,
                },
                execution_time=0.8,
            )
        )

        input_data = VBAExtrusionInput(sketch_name="ComplexSketch", depth=50.0)

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "generate_vba_extrusion":
                tool_func = tool.fn
                break

        result = await tool_func(input_data=input_data)

        # Verify VBA generation is chosen for complex operations
        assert result["status"] == "success"
        assert result["data"]["parameter_count"] == 25
        assert result["data"]["generation_time"] < 1.0  # Should be fast


class TestVBAGenerationBranchCoverage:
    """Additional branch coverage for uncovered VBA generation tool lines."""

    @pytest.mark.asyncio
    async def test_vba_core_tool_exception_paths(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Cover exception blocks for typed VBA generator tools."""
        await register_vba_generation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.generate_vba_revolve = AsyncMock(
            side_effect=RuntimeError("boom revolve")
        )
        mock_adapter.generate_vba_assembly_insert = AsyncMock(
            side_effect=RuntimeError("boom asm")
        )
        mock_adapter.generate_vba_drawing_views = AsyncMock(
            side_effect=RuntimeError("boom draw")
        )
        mock_adapter.generate_vba_batch_export = AsyncMock(
            side_effect=RuntimeError("boom batch")
        )

        by_name = {t.name: t.fn for t in await mcp_server.list_tools()}

        r1 = await by_name["generate_vba_revolve"](
            VBARevolveInput(sketch_name="S1", axis_reference="A1", angle_degrees=90.0)
        )
        r2 = await by_name["generate_vba_assembly_insert"](
            VBAAssemblyInput(
                assembly_file="a.sldasm",
                component_file="c.sldprt",
                insertion_point=[0, 0, 0],
            )
        )
        r3 = await by_name["generate_vba_drawing_views"](
            VBADrawingInput(
                drawing_file="d.slddrw",
                model_file="m.sldprt",
                views_to_create=["Front"],
            )
        )
        r4 = await by_name["generate_vba_batch_export"](
            VBABatchInput(
                source_directory="./in", export_directory="./out", export_format="STEP"
            )
        )

        for result in (r1, r2, r3, r4):
            assert result["status"] == "error"
            assert result["error_type"] == "internal"

    @pytest.mark.asyncio
    async def test_vba_extrusion_exception_and_adapter_error_paths(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Cover extrusion exception branch and non-success branches for typed VBA tools."""
        await register_vba_generation_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.generate_vba_extrusion = AsyncMock(
            side_effect=RuntimeError("boom extrusion")
        )
        mock_adapter.generate_vba_revolve = AsyncMock(
            return_value=Mock(is_success=False, error=None)
        )
        mock_adapter.generate_vba_assembly_insert = AsyncMock(
            return_value=Mock(is_success=False, error=None)
        )
        mock_adapter.generate_vba_drawing_views = AsyncMock(
            return_value=Mock(is_success=False, error=None)
        )
        mock_adapter.generate_vba_batch_export = AsyncMock(
            return_value=Mock(is_success=False, error=None)
        )

        by_name = {t.name: t.fn for t in await mcp_server.list_tools()}

        extrusion = await by_name["generate_vba_extrusion"](
            VBAExtrusionInput(sketch_name="Sketch1", depth=10.0)
        )
        revolve = await by_name["generate_vba_revolve"](
            VBARevolveInput(sketch_name="S1", axis_reference="A1", angle_degrees=90.0)
        )
        assembly = await by_name["generate_vba_assembly_insert"](
            VBAAssemblyInput(
                assembly_file="a.sldasm",
                component_file="c.sldprt",
                insertion_point=[0, 0, 0],
            )
        )
        drawing = await by_name["generate_vba_drawing_views"](
            VBADrawingInput(
                drawing_file="d.slddrw",
                model_file="m.sldprt",
                views_to_create=["Front"],
            )
        )
        batch = await by_name["generate_vba_batch_export"](
            VBABatchInput(
                source_directory="./in", export_directory="./out", export_format="STEP"
            )
        )

        assert extrusion["error_type"] == "internal"
        assert "boom extrusion" in extrusion["message"]
        for result in (revolve, assembly, drawing, batch):
            assert result["status"] == "error"
            assert result["error_type"] == "operation_failed"
            assert "failed to generate vba code" in result["message"].lower()

    @pytest.mark.asyncio
    async def test_vba_dict_tools_supported_and_unsupported_paths(
        self, mcp_server, mock_config
    ):
        """Cover success, unsupported-operation, and exception branches for dict-input VBA tools."""
        await register_vba_generation_tools(mcp_server, object(), mock_config)
        by_name = {t.name: t.fn for t in await mcp_server.list_tools()}

        part_ok = await by_name["generate_vba_part_modeling"](
            {"operation": "fillet", "radius": 2.5}
        )
        mate_ok = await by_name["generate_vba_assembly_mates"](
            {"mate_type": "distance", "distance": 10.0}
        )
        dim_ok = await by_name["generate_vba_drawing_dimensions"](
            {"dimension_type": "angular", "precision": 4}
        )
        file_custom_props = await by_name["generate_vba_file_operations"](
            {
                "operation": "custom_properties",
                "property_name": "Finish",
                "property_value": "Anodized",
            }
        )
        file_ok = await by_name["generate_vba_file_operations"](
            {"operation": "pack_and_go", "target_folder": "C:\\Out"}
        )
        rec_start = await by_name["generate_vba_macro_recorder"](
            {"operation": "start_recording"}
        )
        rec_stop = await by_name["generate_vba_macro_recorder"](
            {"operation": "stop_recording"}
        )
        rec_ok = await by_name["generate_vba_macro_recorder"](
            {"operation": "create_template", "macro_name": "MyMacro"}
        )

        file_unsupported = await by_name["generate_vba_file_operations"](
            {"operation": "unknown"}
        )
        rec_unsupported = await by_name["generate_vba_macro_recorder"](
            {"operation": "unknown"}
        )
        part_unsupported = await by_name["generate_vba_part_modeling"](
            {"operation": "unknown"}
        )

        # Trigger exception handlers with invalid non-dict payloads
        part_exc = await by_name["generate_vba_part_modeling"](None)
        mate_exc = await by_name["generate_vba_assembly_mates"](None)
        dim_exc = await by_name["generate_vba_drawing_dimensions"](None)
        file_exc = await by_name["generate_vba_file_operations"](None)
        rec_exc = await by_name["generate_vba_macro_recorder"](None)

        for result in (
            part_ok,
            mate_ok,
            dim_ok,
            file_custom_props,
            file_ok,
            rec_start,
            rec_stop,
            rec_ok,
        ):
            assert result["status"] == "success"

        assert "SetCustomProperties" in file_custom_props["vba_code"]
        assert "StartMacroRecording" in rec_start["vba_code"]
        assert "StopMacroRecording" in rec_stop["vba_code"]

        for result in (file_unsupported, rec_unsupported, part_unsupported):
            assert result["status"] == "error"
            assert "unsupported operation" in result["message"].lower()

        for result in (part_exc, mate_exc, dim_exc, file_exc, rec_exc):
            assert result["status"] == "error"
            assert result["error_type"] == "internal"


async def _tool(mcp_server, name: str):
    """Test helper for tool."""
    for registered in await mcp_server.list_tools():
        if registered.name == name:
            return registered.fn
    raise AssertionError(f"Tool not found: {name}")


@pytest.mark.asyncio
async def test_vba_generation_uncovered_branches(mcp_server, mock_config):
    """Test vba generation uncovered branches."""
    await register_vba_generation_tools(mcp_server, object(), mock_config)

    assert (
        await (await _tool(mcp_server, "generate_vba_extrusion"))(
            input_data=VBAExtrusionInput(depth=5)
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "generate_vba_revolve"))(
            input_data=VBARevolveInput(angle_degrees=180)
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "generate_vba_assembly_insert"))(
            input_data=VBAAssemblyInput(component_path="c.sldprt")
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "generate_vba_drawing_views"))(
            input_data=VBADrawingInput(model_path="m.sldprt", scale=1.0)
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "generate_vba_batch_export"))(
            input_data=VBABatchInput(
                operation_type="export",
                file_pattern="*.sldprt",
                source_folder="src",
                target_folder="out",
            )
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "generate_vba_part_modeling"))(
            input_data={"operation": "shell", "thickness": 2.0}
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "generate_vba_part_modeling"))(
            input_data={"operation": "fillet", "radius": 3.0}
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "generate_vba_assembly_mates"))(
            input_data={"mate_type": "concentric"}
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "generate_vba_drawing_dimensions"))(
            input_data={"dimension_type": "angular", "precision": 3}
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "generate_vba_file_operations"))(
            input_data={"operation": "pack_and_go", "target_folder": "C:/tmp"}
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "generate_vba_macro_recorder"))(
            input_data={"operation": "create_template", "macro_name": "MyMacro"}
        )
    )["status"] == "success"

    unsupported = await (await _tool(mcp_server, "generate_vba_file_operations"))(
        input_data={"operation": "unknown"}
    )
    assert unsupported["status"] == "error"


@pytest.mark.asyncio
async def test_vba_generation_unsupported_branches(mcp_server, mock_config):
    """Test vba generation unsupported branches."""
    await register_vba_generation_tools(mcp_server, object(), mock_config)

    bad_part = await (await _tool(mcp_server, "generate_vba_part_modeling"))(
        input_data={"operation": "does_not_exist"}
    )
    assert bad_part["status"] == "error"

    bad_macro = await (await _tool(mcp_server, "generate_vba_macro_recorder"))(
        input_data={"operation": "nope"}
    )
    assert bad_macro["status"] == "error"


# The macro text itself. SolidWorks' VBA compiler can't run here, so these
# checks cover the rules a generated macro broke before: they don't replace
# compiling one.

#: Every macro shape: a name, the tool, and the input that makes it.
MACROS: dict[str, tuple[str, dict[str, Any]]] = {
    "extrusion": ("generate_vba_extrusion", {"depth": 10}),
    "extrusion thin": (
        "generate_vba_extrusion",
        {
            "depth": 10,
            "sketch_name": "Sketch1",
            "both_directions": True,
            "draft_angle": 3,
            "thin_feature": True,
            "cap_ends": True,
        },
    ),
    "revolve": ("generate_vba_revolve", {}),
    "revolve about an axis": (
        "generate_vba_revolve",
        {
            "sketch_name": "Sketch1",
            "axis_reference": "Axis1",
            "both_directions": True,
            "thin_feature": True,
        },
    ),
    "insert": ("generate_vba_assembly_insert", {"component_path": "C:\\p.sldprt"}),
    "insert into a file": (
        "generate_vba_assembly_insert",
        {"component_path": "C:\\s.sldasm", "assembly_file": "C:\\a.sldasm"},
    ),
    "views": (
        "generate_vba_drawing_views",
        {"model_path": "C:\\p.sldprt", "drawing_file": "C:\\d.slddrw"},
    ),
    "batch": (
        "generate_vba_batch_export",
        {
            "source_folder": "C:\\in",
            "target_folder": "C:\\out",
            "exclude_list": ["a.sldprt", "b.sldprt"],
        },
    ),
    "shell": ("generate_vba_part_modeling", {"operation": "shell"}),
    "fillet": ("generate_vba_part_modeling", {"operation": "fillet"}),
    "mate": ("generate_vba_assembly_mates", {"mate_type": "angle", "angle": 30}),
    "dimensions": ("generate_vba_drawing_dimensions", {}),
    "properties": ("generate_vba_file_operations", {}),
    "pack and go": ("generate_vba_file_operations", {"operation": "pack_and_go"}),
    "start recording": ("generate_vba_macro_recorder", {}),
    "stop recording": (
        "generate_vba_macro_recorder",
        {"operation": "stop_recording"},
    ),
    "template": (
        "generate_vba_macro_recorder",
        {"operation": "create_template", "macro_name": "3 holes!"},
    ),
    "skeleton": (
        "generate_vba_code",
        {
            "operation_description": "3-hole plate, 10mm",
            "parameters": {"depth": 25, "material": "Steel"},
        },
    ),
    "skeleton without a handler": (
        "generate_vba_code",
        {"operation_description": "plate", "include_error_handling": False},
    ),
}

#: How many arguments each API method takes, from sldworks.tlb of SolidWorks 2025.
ARGUMENT_COUNTS = {
    "FeatureExtrusion3": 23,
    "FeatureExtrusionThin2": 30,
    "FeatureRevolve2": 20,
    "FeatureFillet3": 9,
    "AddMate5": 15,
    "AddComponent5": 8,
    "CreateDrawViewFromModelView3": 5,
    "SelectByID2": 9,
    "OpenDoc6": 6,
    "SaveAs3": 3,
    "AddDimension2": 3,
    "Add3": 4,
    "SetSaveToName": 2,
}


async def _generators() -> dict[str, Any]:
    """Every tool that writes a macro, with no adapter override."""
    mcp = FastMCP("vba")
    await register_vba_generation_tools(mcp, object(), {})
    await register_automation_tools(mcp, object(), {})
    return {
        t.name: t.fn
        for t in await mcp.list_tools()
        if t.name.startswith("generate_vba_")
    }


async def _generate(tool: str, arguments: Mapping[str, Any]) -> dict[str, Any]:
    """Call one generator the way a client does."""
    return await (await _generators())[tool](input_data=dict(arguments))


async def _macro(tool: str, arguments: Mapping[str, Any]) -> str:
    """The text of the macro ``tool`` writes."""
    result = await _generate(tool, arguments)
    assert result["status"] == "success", result
    code = result["vba_code"]
    return code["code"] if isinstance(code, dict) else code


def _statements(code: str) -> list[str]:
    """The macro's statements: strings emptied, comments gone, continuations joined."""
    lines = [re.sub(r'"(?:[^"]|"")*"', '""', line) for line in code.splitlines()]
    lines = [line.partition("'")[0].rstrip() for line in lines]
    return [
        line.strip()
        for line in re.sub(r" _\n\s*", " ", "\n".join(lines)).splitlines()
        if line.strip()
    ]


def _arguments(statement: str, method: str) -> list[str]:
    """The arguments of ``method(...)`` in one statement."""
    depth, found = 1, [""]
    for char in statement.partition(f".{method}(")[2]:
        depth += (char == "(") - (char == ")")
        if depth == 0:
            return [text.strip() for text in found]
        if char == "," and depth == 1:
            found.append("")
        else:
            found[-1] += char
    raise AssertionError(f"{method}: no closing parenthesis in {statement}")


def _problems(code: str) -> list[str]:
    """What the VBA compiler would refuse in ``code``, as far as text shows it."""
    problems = []
    for line in code.splitlines():
        bare = re.sub(r'"(?:[^"]|"")*"', "", line)
        if re.search(r"\s_\s*'", bare) or re.search(r"\s_\s+$", bare):
            problems.append(f"text after a line continuation: {line}")
        if '"' in bare.partition("'")[0]:
            problems.append(f"open string: {line}")
        if len(line) > 1023:
            problems.append(f"line of {len(line)} characters")
    if re.search(r"(?: _\n[^\n]*){25}", code):
        problems.append("more than 24 line continuations in a statement")

    statements = _statements(code)
    types = {
        name: kind
        for text in statements
        for name, kind in re.findall(
            r"(?:Dim|ByVal) (\w+)(?:\(\d+\))? As ([\w.]+)", text
        )
    }
    types |= {
        name: kind
        for text in statements
        for name, kind in re.findall(r"Function (\w+)\(.*\) As (\w+)", text)
    }
    for text in statements:
        if text.count("(") != text.count(")"):
            problems.append(f"parentheses: {text}")
        assigned = re.match(r"(?:If .* Then )?(Set )?(\w+)(?:\(\d+\))? = ", text)
        if assigned:
            is_set, name = assigned.groups()
            if name not in types:
                problems.append(f"not declared: {name}")
            elif ("." in types[name] or types[name] == "Object") != bool(is_set):
                problems.append(f"Set: {text}")
        for method, count in ARGUMENT_COUNTS.items():
            if f".{method}(" in text and len(_arguments(text, method)) != count:
                problems.append(f"{method} takes {count} arguments: {text}")
    for opening, closing in (
        (r"If .* Then$", "End If"),
        (r"For ", "Next"),
        (r"(?:Private )?Sub ", "End Sub"),
        (r"(?:Private )?Function ", "End Function"),
    ):
        opened = sum(bool(re.match(opening, text)) for text in statements)
        closed = sum(text.startswith(closing) for text in statements)
        if opened != closed:
            problems.append(f"{opened} of '{opening}', {closed} of '{closing}'")
    return problems


def test_the_macro_check_finds_what_it_looks_for() -> None:
    old = """Sub Make()
Dim swModel As SldWorks.ModelDoc2
Dim myFeature As Object
myFeature = swModel.FeatureManager.FeatureExtrusion3( _
    True, _  ' Single direction
    False)
If myFeature Is Nothing Then
MsgBox "3" pipe"
End Sub"""

    found = "\n".join(_problems(old))

    for expected in (
        "text after a line continuation",
        "Set: myFeature",
        "FeatureExtrusion3 takes 23 arguments",
        "open string",
        "'End If'",
    ):
        assert expected in found


@pytest.mark.asyncio
@pytest.mark.parametrize("shape", MACROS)
async def test_every_macro_is_well_formed(shape: str) -> None:
    assert _problems(await _macro(*MACROS[shape])) == []


@pytest.mark.asyncio
async def test_no_generator_is_left_out_of_the_macro_checks() -> None:
    assert {tool for tool, _ in MACROS.values()} == set(await _generators())


#: Every text field a macro repeats, with the rest of the input it needs.
TEXT_FIELDS: list[tuple[str, str, dict[str, Any]]] = [
    ("generate_vba_extrusion", "sketch_name", {"depth": 10}),
    ("generate_vba_revolve", "sketch_name", {}),
    ("generate_vba_revolve", "axis_reference", {}),
    ("generate_vba_assembly_insert", "component_path", {}),
    ("generate_vba_assembly_insert", "component_file", {}),
    ("generate_vba_assembly_insert", "assembly_file", {"component_path": "p.sldprt"}),
    ("generate_vba_drawing_views", "model_path", {}),
    ("generate_vba_drawing_views", "drawing_file", {"model_path": "p.sldprt"}),
    ("generate_vba_batch_export", "source_folder", {"target_folder": "out"}),
    ("generate_vba_batch_export", "source_directory", {"target_folder": "out"}),
    ("generate_vba_batch_export", "target_folder", {"source_folder": "in"}),
    (
        "generate_vba_batch_export",
        "file_pattern",
        {"source_folder": "in", "target_folder": "out"},
    ),
    (
        "generate_vba_batch_export",
        "exclude_list",
        {"source_folder": "in", "target_folder": "out"},
    ),
    ("generate_vba_assembly_mates", "component1", {}),
    ("generate_vba_assembly_mates", "component2", {}),
    ("generate_vba_file_operations", "property_name", {}),
    ("generate_vba_file_operations", "property_value", {}),
    ("generate_vba_file_operations", "target_folder", {"operation": "pack_and_go"}),
    ("generate_vba_code", "operation_description", {}),
    ("generate_vba_code", "target_document", {}),
    ("generate_vba_code", "parameters", {}),
]


def _as_field(field: str, text: str) -> Any:
    """``text`` in the shape ``field`` takes."""
    if field == "exclude_list":
        return [text]
    return {text: text} if field == "parameters" else text


@pytest.mark.asyncio
@pytest.mark.parametrize(("tool", "field", "rest"), TEXT_FIELDS)
async def test_a_quote_in_the_input_stays_text(
    tool: str, field: str, rest: dict[str, Any]
) -> None:
    text = '3/4" pipe " & Kill("x") & "'

    code = await _macro(tool, {**rest, field: _as_field(field, text)})

    assert _problems(code) == []
    assert '"3/4"" pipe "" & Kill(""x"") & """' in code
    assert "Kill(" not in "\n".join(_statements(code))


@pytest.mark.asyncio
@pytest.mark.parametrize(("tool", "field", "rest"), TEXT_FIELDS)
async def test_a_line_break_in_the_input_is_refused(
    tool: str, field: str, rest: dict[str, Any]
) -> None:
    for line_break in ("\n", "\r", "\u2028"):
        text = f'a{line_break}Kill "x"'
        result = await _generate(tool, {**rest, field: _as_field(field, text)})

        assert result["status"] == "error"
        assert result["error_type"] == "invalid_input"
        assert "line break" in result["message"]


@pytest.mark.asyncio
async def test_text_too_long_for_one_line_is_refused() -> None:
    longest = "a" * 898
    code = await _macro("generate_vba_revolve", {"axis_reference": longest})
    both = await _macro(
        "generate_vba_file_operations",
        {"property_name": longest, "property_value": longest},
    )
    refused = await _generate("generate_vba_revolve", {"axis_reference": longest + "a"})

    assert _problems(code) == _problems(both) == []
    assert refused["error_type"] == "invalid_input"
    assert "too long" in refused["message"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("3 holes!", "Sub Macro_3_holes_Template()"),
        ('x()\nKill "y"', "Sub x_Kill_y_Template()"),
        ("Plate", "Sub PlateTemplate()"),
        ("板", "Sub Template()"),
    ],
)
async def test_a_template_name_becomes_a_valid_sub_name(
    name: str, expected: str
) -> None:
    code = await _macro(
        "generate_vba_macro_recorder",
        {"operation": "create_template", "macro_name": name},
    )

    assert code.splitlines()[0] == expected


def _call(code: str, method: str) -> list[str]:
    """The arguments the macro passes to ``method``."""
    (statement,) = [text for text in _statements(code) if f".{method}(" in text]
    return _arguments(statement, method)


@pytest.mark.asyncio
async def test_extrusion_options_reach_the_call() -> None:
    plain = _call(
        await _macro(
            "generate_vba_extrusion",
            {"depth": 25, "direction": "reverse", "end_condition": "ThroughAll"},
        ),
        "FeatureExtrusion3",
    )
    # Sd, Flip, Dir, T1, T2, D1, D2, Dchk1, Dchk2
    assert plain[:9] == [
        "True", "False", "True", "1", "0", "0.025", "0.0", "False", "False",
    ]  # fmt: skip

    draft = _call(
        await _macro(
            "generate_vba_extrusion",
            {
                "depth": 10,
                "both_directions": True,
                "depth2": 5,
                "draft_angle": 180,
                "draft_outward": False,
                "feature_scope": "Selected bodies",
            },
        ),
        "FeatureExtrusion3",
    )
    assert draft[0] == "False"
    assert draft[5:9] == ["0.01", "0.005", "True", "True"]
    assert draft[9:11] == ["True", "True"]  # inward
    assert draft[11:13] == ["3.141592653589793"] * 2
    assert draft[18] == "True"  # UseFeatScope

    thin = _call(
        await _macro(
            "generate_vba_extrusion",
            {
                "depth": 10,
                "thin_feature": True,
                "thin_thickness1": 2,
                "thin_thickness2": 3,
                "thin_type": "TwoDirection",
                "cap_ends": True,
                "cap_thickness": 4,
            },
        ),
        "FeatureExtrusionThin2",
    )
    # Thk1, Thk2, EndThk, RevThinDir, CapEnds
    assert thin[18:23] == ["0.002", "0.003", "0.004", "3", "1"]


@pytest.mark.asyncio
async def test_the_named_sketch_and_axis_are_selected() -> None:
    code = await _macro(
        "generate_vba_revolve", {"sketch_name": "Sketch7", "axis_reference": "Axis2"}
    )

    assert 'SelectByID2("Sketch7", "SKETCH", 0, 0, 0, False, 0, Nothing, 0)' in code
    assert 'SelectByID2("Axis2", "AXIS", 0, 0, 0, True, 16, Nothing, 0)' in code
    # Nothing is selected without a name: the macro uses the current selection.
    assert "SelectByID2" not in await _macro("generate_vba_revolve", {})


@pytest.mark.asyncio
async def test_revolve_angles_reach_the_call() -> None:
    both = _call(
        await _macro(
            "generate_vba_revolve",
            {"angle": 180, "both_directions": True, "angle2": 90},
        ),
        "FeatureRevolve2",
    )
    assert both[0] == "False"
    assert both[8:10] == ["3.141592653589793", "1.5707963267948966"]


@pytest.mark.asyncio
async def test_insert_loads_the_component_first() -> None:
    code = await _macro(
        "generate_vba_assembly_insert",
        {"component_file": "C:\\sub.SLDASM", "insertion_point": [10, -20, 5]},
    )

    assert code.index("OpenDoc6") < code.index("AddComponent5")
    assert 'OpenDoc6("C:\\sub.SLDASM", 2,' in code
    assert _call(code, "AddComponent5")[-3:] == ["0.01", "-0.02", "0.005"]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("scale", "expected"),
    [
        ({"view_scale": "1:2"}, ("1.0", "2.0")),
        ({"scale": 0.5}, ("0.5", "1.0")),
        ({"view_scale": "3", "scale": 0.5}, ("3.0", "1.0")),
    ],
)
async def test_the_view_scale_is_used(
    scale: dict[str, Any], expected: tuple[str, str]
) -> None:
    code = await _macro(
        "generate_vba_drawing_views", {"model_path": "p.sldprt", **scale}
    )

    assert f"viewScale(0) = {expected[0]}\nviewScale(1) = {expected[1]}" in code
    # SolidWorks ignores ScaleRatio while the view follows the sheet's scale.
    assert (
        code.count("swView.UseSheetScale = False\nswView.ScaleRatio = viewScale") == 3
    )


@pytest.mark.asyncio
async def test_batch_export_options_reach_the_macro() -> None:
    folders = {"source_folder": "C:\\in", "target_folder": "C:\\out"}
    code = await _macro(
        "generate_vba_batch_export",
        {**folders, "export_format": "IGES", "exclude_list": ["Old.sldprt"]},
    )
    flat = await _macro("generate_vba_batch_export", {**folders, "recursive": False})

    assert '& ".igs")' in code
    assert 'If LCase(fileName) = LCase("Old.sldprt") Then IsWanted = False' in code
    assert "    ExportFolder subFolder" in code
    assert "    ExportFolder subFolder" not in flat
    # An existing file is never replaced, and the counts come from the files made.
    assert "fso.FileExists(exportPath) Then\n    skippedCount" in code
    assert "If saveError = 0 And fso.FileExists(exportPath) Then" in code


@pytest.mark.asyncio
async def test_the_mate_keeps_the_selection_it_needs() -> None:
    code = await _macro(
        "generate_vba_assembly_mates", {"mate_type": "distance", "distance": 12}
    )
    call = _call(code, "AddMate5")

    assert call[0] == "5"
    assert call[3:6] == ["0.012"] * 3
    assert "ClearSelection2" not in code[: code.index("AddMate5")]
    assert "mateError <> 1" in code


@pytest.mark.asyncio
async def test_shell_and_fillet_report_only_a_feature_that_was_made() -> None:
    for operation in ("shell", "fillet"):
        code = await _macro("generate_vba_part_modeling", {"operation": operation})
        assert "GetFeatureCount(True) > featuresBefore" in code


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "arguments", "named"),
    [
        ("extrusion", {"depth": 1, "end_condition": "UpToVertex"}, "end_condition"),
        (
            "extrusion",
            {"depth": 1, "end_condition_reference": "F"},
            "end_condition_ref",
        ),
        ("extrusion", {"depth": 1, "offset_parameters": {"d": 1}}, "offset_parameters"),
        ("extrusion", {"depth": 1, "start_condition": "Offset"}, "start_condition"),
        ("extrusion", {"depth": 1, "assembly_feature_scope": "All"}, "assembly_feat"),
        (
            "extrusion",
            {"depth": 1, "custom_properties": {"a": "b"}},
            "`set_custom_property`",
        ),
        ("extrusion", {"depth": 1, "advanced_options": {"a": 1}}, "advanced_options"),
        ("extrusion", {"depth": 1, "direction": "sideways"}, "direction"),
        (
            "extrusion",
            {"depth": 1, "end_condition": "MidPlane", "both_directions": True},
            "MidPlane already goes both ways",
        ),
        ("extrusion", {"depth": float("inf")}, "not a finite number"),
        ("assembly_insert", {}, "component_path"),
        (
            "assembly_insert",
            {"component_path": "p", "rotation": [0, 0, 90]},
            "`insert_component`",
        ),
        (
            "assembly_insert",
            {"component_path": "p", "insertion_point": [1]},
            "[x, y, z]",
        ),
        (
            "assembly_insert",
            {"component_path": "p", "operation_type": "delete"},
            "insert",
        ),
        ("drawing_views", {}, "model_path"),
        (
            "drawing_views",
            {"model_path": "p", "sheet_format": "A3"},
            "`update_sheet_format`",
        ),
        (
            "drawing_views",
            {"model_path": "p", "advanced_options": {"a": 1}},
            "`create_drawing_view`",
        ),
        ("drawing_views", {"model_path": "p", "view_layout": "iso"}, "view_layout"),
        (
            "drawing_views",
            {"model_path": "p", "view_scale": "0:1"},
            "greater than zero",
        ),
        ("batch_export", {"target_folder": "out"}, "source_folder"),
        ("batch_export", {"source_folder": "in"}, "target_folder"),
        (
            "batch_export",
            {"source_folder": "in", "source_directory": "x", "target_folder": "out"},
            "names another one",
        ),
        (
            "batch_export",
            {"source_folder": "in", "target_folder": "out", "export_format": "docx"},
            "export_format",
        ),
        ("assembly_mates", {"mate_type": "gear"}, "mate_type"),
        ("assembly_mates", {"mate_type": "parallel", "distance": 5}, "distance"),
        ("part_modeling", {"thickness": "2 mm"}, "not a number"),
        ("drawing_dimensions", {"dimension_type": "ordinate"}, "dimension_type"),
        ("drawing_dimensions", {"precision": 9}, "0 to 8"),
        ("drawing_dimensions", {"precision": 1.5}, "0 to 8"),
    ],
)
async def test_what_a_macro_cannot_do_is_refused(
    tool: str, arguments: dict[str, Any], named: str
) -> None:
    result = await _generate(f"generate_vba_{tool}", arguments)

    assert result["status"] == "error"
    assert result["error_type"] == "invalid_input"
    assert named in result["message"]


@pytest.mark.asyncio
async def test_a_generated_macro_says_it_was_not_compiled_yet() -> None:
    result = await _generate("generate_vba_extrusion", {"depth": 10})

    assert "not yet been compiled" in result["warning"]
