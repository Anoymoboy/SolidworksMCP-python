"""Tests for SolidWorks export tools."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from fastmcp import FastMCP

from solidworks_mcp.tools.export import (
    BatchExportInput,
    ExportDWGInput,
    ExportFileInput,
    ExportIGESInput,
    ExportImageInput,
    ExportPDFInput,
    ExportSTEPInput,
    ExportSTLInput,
    register_export_tools,
)


class TestExportTools:
    """Test suite for export tools."""

    @pytest.mark.asyncio
    async def test_register_export_tools(self, mcp_server, mock_adapter, mock_config):
        """Test that export tools register correctly."""
        tool_count = await register_export_tools(mcp_server, mock_adapter, mock_config)
        assert tool_count == 19

    @pytest.mark.asyncio
    async def test_export_step_success(self, mcp_server, mock_adapter, mock_config):
        """Test successful STEP file export."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.export_step = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "export_file": "test_part.step",
                    "file_size": "1.8 MB",
                    "export_format": "STEP AP214",
                    "units": "mm",
                    "export_time": 1.2,
                },
                execution_time=1.2,
            )
        )

        input_data = ExportSTEPInput(
            model_path="test_part.sldprt",
            output_path="exports/test_part.step",
            step_version="AP214",
            units="mm",
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "export_step":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert result["data"]["export_file"] == "test_part.step"
        assert result["data"]["units"] == "mm"
        mock_adapter.export_step.assert_called_once()

    @pytest.mark.asyncio
    async def test_export_iges_success(self, mcp_server, mock_adapter, mock_config):
        """Test successful IGES file export."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.export_iges = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "export_file": "test_part.iges",
                    "file_size": "2.1 MB",
                    "export_format": "IGES v2014",
                    "surface_representation": "NURBS",
                    "export_time": 0.9,
                },
                execution_time=0.9,
            )
        )

        input_data = ExportIGESInput(
            model_path="test_part.sldprt",
            output_path="exports/test_part.iges",
            iges_version="2014",
            surface_type="NURBS",
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "export_iges":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert result["data"]["export_file"] == "test_part.iges"
        assert result["data"]["surface_representation"] == "NURBS"
        mock_adapter.export_iges.assert_called_once()

    @pytest.mark.asyncio
    async def test_export_stl_success(self, mcp_server, mock_adapter, mock_config):
        """Test successful STL file export."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.export_stl = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "export_file": "test_part.stl",
                    "file_size": "850 KB",
                    "mesh_quality": "High",
                    "triangle_count": 12500,
                    "file_format": "Binary STL",
                },
                execution_time=0.6,
            )
        )

        input_data = ExportSTLInput(
            model_path="test_part.sldprt",
            output_path="exports/test_part.stl",
            resolution="High",
            file_format="Binary",
            units="mm",
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "export_stl":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert result["data"]["export_file"] == "test_part.stl"
        assert result["data"]["triangle_count"] == 12500
        mock_adapter.export_stl.assert_called_once()

    @pytest.mark.asyncio
    async def test_export_pdf_success(self, mcp_server, mock_adapter, mock_config):
        """Test successful PDF export."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.export_pdf = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "export_file": "test_drawing.pdf",
                    "file_size": "1.2 MB",
                    "page_count": 1,
                    "resolution": "300 DPI",
                    "color_mode": "Color",
                },
                execution_time=0.8,
            )
        )

        input_data = ExportPDFInput(
            drawing_path="test_drawing.slddrw",
            output_path="exports/test_drawing.pdf",
            quality="High",
            color_mode="Color",
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "export_pdf":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert result["data"]["export_file"] == "test_drawing.pdf"
        assert result["data"]["resolution"] == "300 DPI"
        mock_adapter.export_pdf.assert_called_once()

    @pytest.mark.asyncio
    async def test_export_dwg_success(self, mcp_server, mock_adapter, mock_config):
        """Test successful DWG export."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.export_dwg = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "export_file": "test_drawing.dwg",
                    "file_size": "950 KB",
                    "autocad_version": "2020",
                    "export_method": "Native DWG",
                    "layer_mapping": "SolidWorks Standard",
                },
                execution_time=1.1,
            )
        )

        input_data = ExportDWGInput(
            drawing_path="test_drawing.slddrw",
            output_path="exports/test_drawing.dwg",
            autocad_version="2020",
            layer_mapping=True,
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "export_dwg":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert result["data"]["export_file"] == "test_drawing.dwg"
        assert result["data"]["autocad_version"] == "2020"
        mock_adapter.export_dwg.assert_called_once()

    @pytest.mark.asyncio
    async def test_export_image_success(self, mcp_server, mock_adapter, mock_config):
        """Test successful image export."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.export_image = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "export_file": "test_part.png",
                    "file_size": "2.3 MB",
                    "image_format": "PNG",
                    "resolution": "1920x1080",
                    "view_orientation": "Isometric",
                },
                execution_time=0.7,
            )
        )

        input_data = ExportImageInput(
            model_path="test_part.sldprt",
            output_path="exports/test_part.png",
            image_format="PNG",
            resolution="1920x1080",
            view_orientation="Isometric",
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "export_image":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert result["data"]["export_file"] == "test_part.png"
        assert result["data"]["resolution"] == "1920x1080"
        mock_adapter.export_image.assert_called_once()

    @pytest.mark.asyncio
    async def test_batch_export_success(self, mcp_server, mock_adapter, mock_config):
        """Test successful batch export operation."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.batch_export = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "total_files": 5,
                    "exported_files": 5,
                    "failed_files": 0,
                    "export_format": "STEP",
                    "total_time": 3.8,
                    "results": [
                        {
                            "file": "part1.sldprt",
                            "status": "success",
                            "output": "part1.step",
                        },
                        {
                            "file": "part2.sldprt",
                            "status": "success",
                            "output": "part2.step",
                        },
                        {
                            "file": "part3.sldprt",
                            "status": "success",
                            "output": "part3.step",
                        },
                        {
                            "file": "part4.sldprt",
                            "status": "success",
                            "output": "part4.step",
                        },
                        {
                            "file": "part5.sldprt",
                            "status": "success",
                            "output": "part5.step",
                        },
                    ],
                },
                execution_time=3.8,
            )
        )

        input_data = BatchExportInput(
            source_directory="./parts/",
            output_directory="./exports/",
            export_format="STEP",
            file_pattern="*.sldprt",
            include_subdirectories=True,
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "batch_export":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert result["data"]["total_files"] == 5
        assert result["data"]["failed_files"] == 0
        assert result["data"]["export_format"] == "STEP"
        mock_adapter.batch_export.assert_called_once()

    @pytest.mark.asyncio
    async def test_export_error_handling(self, mcp_server, mock_adapter, mock_config):
        """Test error handling in export operations."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.export_step = AsyncMock(
            return_value=Mock(
                is_success=False,
                error="Output directory does not exist",
                execution_time=0.1,
            )
        )

        input_data = ExportSTEPInput(
            model_path="test_part.sldprt", output_path="/invalid_path/test_part.step"
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "export_step":
                tool_func = tool.fn
                break

        result = await tool_func(input_data=input_data)
        assert result["status"] == "error"
        assert "Output directory does not exist" in result["message"]

    @pytest.mark.unit
    def test_export_step_input_validation(self):
        """Test input validation for STEP export."""
        # Valid input
        valid_input = ExportSTEPInput(model_path="test.sldprt", output_path="test.step")
        assert valid_input.model_path == "test.sldprt"
        assert valid_input.output_path == "test.step"

        # Test optional parameters
        full_input = ExportSTEPInput(
            model_path="test.sldprt",
            output_path="test.step",
            step_version="AP214",
            units="mm",
        )
        assert full_input.step_version == "AP214"
        assert full_input.units == "mm"

    @pytest.mark.unit
    def test_batch_export_input_validation(self):
        """Test input validation for batch export."""
        # Valid input
        valid_input = BatchExportInput(
            source_directory="./parts/",
            output_directory="./exports/",
            export_format="STEP",
        )
        assert valid_input.source_directory == "./parts/"
        assert valid_input.export_format == "STEP"

        # Test with optional parameters
        full_input = BatchExportInput(
            source_directory="./parts/",
            output_directory="./exports/",
            export_format="IGES",
            file_pattern="*.sld*",
            include_subdirectories=True,
        )
        assert full_input.file_pattern == "*.sld*"
        assert full_input.include_subdirectories is True


class TestExportToolsBranchCoverage:
    """Additional branch coverage for export error and exception paths."""

    @pytest.mark.asyncio
    async def test_remaining_export_error_paths(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Cover non-success adapter branches across remaining export tools."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.export_iges = AsyncMock(
            return_value=Mock(is_success=False, error="iges failed", execution_time=0.1)
        )
        mock_adapter.export_stl = AsyncMock(
            return_value=Mock(is_success=False, error="stl failed", execution_time=0.1)
        )
        mock_adapter.export_pdf = AsyncMock(
            return_value=Mock(is_success=False, error="pdf failed", execution_time=0.1)
        )
        mock_adapter.export_dwg = AsyncMock(
            return_value=Mock(is_success=False, error="dwg failed", execution_time=0.1)
        )
        # exercise default fallback message branches where error is missing
        mock_adapter.export_image = AsyncMock(
            return_value=Mock(is_success=False, error=None, execution_time=0.1)
        )
        mock_adapter.batch_export = AsyncMock(
            return_value=Mock(is_success=False, error=None, execution_time=0.1)
        )

        by_name = {t.name: t.fn for t in await mcp_server.list_tools()}

        r1 = await by_name["export_iges"](
            input_data=ExportIGESInput(model_path="a.sldprt", output_path="a.iges")
        )
        r2 = await by_name["export_stl"](
            input_data=ExportSTLInput(model_path="a.sldprt", output_path="a.stl")
        )
        r3 = await by_name["export_pdf"](
            input_data=ExportPDFInput(model_path="a.slddrw", output_path="a.pdf")
        )
        r4 = await by_name["export_dwg"](
            input_data=ExportDWGInput(model_path="a.slddrw", output_path="a.dwg")
        )
        r5 = await by_name["export_image"](
            input_data=ExportImageInput(model_path="a.sldprt", output_path="a.png")
        )
        r6 = await by_name["batch_export"](
            input_data=BatchExportInput(
                source_directory="./in",
                output_directory="./out",
                export_format="STEP",
            )
        )

        assert r1["status"] == "error" and "iges failed" in r1["message"].lower()
        assert r2["status"] == "error" and "stl failed" in r2["message"].lower()
        assert r3["status"] == "error" and "pdf failed" in r3["message"].lower()
        assert r4["status"] == "error" and "dwg failed" in r4["message"].lower()
        assert (
            r5["status"] == "error"
            and "failed to export image" in r5["message"].lower()
        )
        assert (
            r6["status"] == "error" and "batch export failed" in r6["message"].lower()
        )

    @pytest.mark.asyncio
    async def test_remaining_export_exception_paths(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Cover exception handlers for IGES/STL/PDF/DWG/image/batch export tools."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.export_iges = AsyncMock(side_effect=RuntimeError("boom iges"))
        mock_adapter.export_stl = AsyncMock(side_effect=RuntimeError("boom stl"))
        mock_adapter.export_pdf = AsyncMock(side_effect=RuntimeError("boom pdf"))
        mock_adapter.export_dwg = AsyncMock(side_effect=RuntimeError("boom dwg"))
        mock_adapter.export_image = AsyncMock(side_effect=RuntimeError("boom image"))
        mock_adapter.batch_export = AsyncMock(side_effect=RuntimeError("boom batch"))

        by_name = {t.name: t.fn for t in await mcp_server.list_tools()}

        results = [
            await by_name["export_iges"](
                ExportIGESInput(model_path="a.sldprt", output_path="a.iges")
            ),
            await by_name["export_stl"](
                ExportSTLInput(model_path="a.sldprt", output_path="a.stl")
            ),
            await by_name["export_pdf"](
                ExportPDFInput(model_path="a.slddrw", output_path="a.pdf")
            ),
            await by_name["export_dwg"](
                ExportDWGInput(model_path="a.slddrw", output_path="a.dwg")
            ),
            await by_name["export_image"](
                ExportImageInput(model_path="a.sldprt", output_path="a.png")
            ),
            await by_name["batch_export"](
                BatchExportInput(
                    source_directory="./in",
                    output_directory="./out",
                    export_format="STEP",
                )
            ),
        ]

        for result in results:
            assert result["status"] == "error"
            assert result["error_type"] == "internal"

    @pytest.mark.asyncio
    async def test_export_step_exception_path(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Cover export_step exception handler."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)
        mock_adapter.export_step = AsyncMock(side_effect=RuntimeError("boom step"))

        tool = next(
            t.fn for t in await mcp_server.list_tools() if t.name == "export_step"
        )
        result = await tool(
            ExportSTEPInput(model_path="test_part.sldprt", output_path="out.step")
        )

        assert result["status"] == "error"
        assert result["error_type"] == "internal"

    @pytest.mark.asyncio
    async def test_export_image_error_and_export_file_fallback_paths(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Cover image adapter explicit-error branch and export_file fallback success branch."""
        await register_export_tools(mcp_server, mock_adapter, mock_config)

        by_name = {t.name: t.fn for t in await mcp_server.list_tools()}

        mock_adapter.export_image = AsyncMock(
            return_value=Mock(
                is_success=False, error="image export failed", execution_time=0.1
            )
        )
        image_error = await by_name["export_image"](
            input_data=ExportImageInput(model_path="a.sldprt", output_path="a.png")
        )
        assert image_error["status"] == "error"
        assert "image export failed" in image_error["message"]

        class _FileOnlyAdapter:
            export_file = AsyncMock(
                return_value=Mock(
                    is_success=True, data={"ok": True}, execution_time=0.2
                )
            )

        fallback_server = FastMCP("Export Fallback Test")
        await register_export_tools(fallback_server, _FileOnlyAdapter(), mock_config)
        fallback_tools = {t.name: t.fn for t in await fallback_server.list_tools()}

        fallback = await fallback_tools["export_image"](
            input_data=ExportImageInput(
                file_path="model.jpg",
                model_path="model.sldprt",
                output_path="model.png",
            )
        )
        assert fallback["status"] == "success"
        assert fallback["export"]["file_path"] == "model.jpg"

        class _FileOnlyErrorAdapter:
            export_file = AsyncMock(
                return_value=Mock(
                    is_success=False, error="file export failed", execution_time=0.2
                )
            )

        error_server = FastMCP("Export Error Fallback Test")
        await register_export_tools(error_server, _FileOnlyErrorAdapter(), mock_config)
        error_tools = {t.name: t.fn for t in await error_server.list_tools()}
        file_error = await error_tools["export_image"](
            input_data=ExportImageInput(
                file_path="model.jpg",
                model_path="model.sldprt",
                output_path="model.png",
            )
        )
        assert file_error["status"] == "error"
        assert "file export failed" in file_error["message"]

        no_method_server = FastMCP("Export Refusal Test")
        await register_export_tools(no_method_server, object(), mock_config)
        no_method_tools = {t.name: t.fn for t in await no_method_server.list_tools()}
        refused = await no_method_tools["export_image"](
            input_data=ExportImageInput(
                file_path="model.jpg",
                model_path="model.sldprt",
                output_path="model.png",
            )
        )
        assert refused["status"] == "error"
        assert "does not support export_image" in refused["message"]


def _ok(data):
    """Test helper for ok."""
    return SimpleNamespace(
        is_success=True,
        data=data,
        error=None,
        execution_time=0.01,
    )


async def _tool(mcp_server, name: str):
    """Test helper for tool."""
    for registered in await mcp_server.list_tools():
        if registered.name == name:
            return registered.fn
    raise AssertionError(f"Tool not found: {name}")


class _ExportFallbackAdapter:
    """Test suite for ExportFallbackAdapter."""

    async def export_file(
        self, file_path: str, format_type: str, *, stl_options=None, selected_only=False
    ):
        """Test helper for export file."""
        if not file_path:
            return SimpleNamespace(
                is_success=False, error="missing path", execution_time=0.01
            )
        return SimpleNamespace(
            is_success=True,
            error=None,
            data={"file": file_path, "fmt": format_type},
            execution_time=0.01,
        )


class _ExportNativeAdapter:
    """Test suite for ExportNativeAdapter."""

    async def export_step(self, *_args, **_kwargs):
        """Test helper for export step."""
        return _ok({"fmt": "step"})

    async def export_iges(self, *_args, **_kwargs):
        """Test helper for export iges."""
        return _ok({"fmt": "iges"})

    async def export_stl(self, *_args, **_kwargs):
        """Test helper for export stl."""
        return _ok({"fmt": "stl"})

    async def export_pdf(self, *_args, **_kwargs):
        """Test helper for export pdf."""
        return _ok({"fmt": "pdf"})

    async def export_dwg(self, *_args, **_kwargs):
        """Test helper for export dwg."""
        return _ok({"fmt": "dwg"})

    async def export_image(self, *_args, **_kwargs):
        """Test helper for export image."""
        return _ok({"fmt": "image"})

    async def batch_export(self, *_args, **_kwargs):
        """Test helper for batch export."""
        return _ok({"count": 2})


@pytest.mark.asyncio
async def test_export_tools_fallback_and_aliases(mcp_server, mock_config):
    """Test export tools fallback and aliases."""
    await register_export_tools(mcp_server, _ExportFallbackAdapter(), mock_config)

    assert (
        await (await _tool(mcp_server, "export_step"))(
            input_data={"file_path": "a.step", "format_type": "step"}
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "export_iges"))(
            input_data=ExportFileInput(file_path="a.igs", format_type="iges")
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "export_stl"))(
            input_data=ExportFileInput(file_path="a.stl", format_type="stl")
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "export_pdf"))(
            input_data=ExportFileInput(file_path="a.pdf", format_type="pdf")
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "export_dwg"))(
            input_data=ExportFileInput(file_path="a.dwg", format_type="dwg")
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "export_image"))(
            input_data=ExportImageInput(
                output_path="a.png", image_format="png", resolution="800x600"
            )
        )
    )["status"] == "success"
    # _ExportFallbackAdapter has no batch_export capability (unlike
    # export_file, which the single-file export tools fall back to), so
    # batch_export must refuse rather than inventing a batch result.
    assert (
        await (await _tool(mcp_server, "batch_export"))(
            input_data=BatchExportInput(
                source_directory="src",
                output_directory="out",
                export_format="step",
                file_pattern="*.sldprt",
            )
        )
    )["status"] == "error"

    error_result = await (await _tool(mcp_server, "export_step"))(
        input_data={"file_path": None, "format_type": "step"}
    )
    assert error_result["status"] == "error"


@pytest.mark.asyncio
@pytest.mark.parametrize("adapter_cls", [_ExportFallbackAdapter, _ExportNativeAdapter])
@pytest.mark.parametrize("fmt", ["step", "iges", "stl", "pdf", "dwg"])
async def test_export_tools_accept_a_plain_dict(
    mcp_server, mock_config, adapter_cls, fmt
):
    """A dict argument, as a script calling the tool function passes, works.

    Over MCP the arguments arrive as ``ExportFileInput``; called directly
    they are a dict, which used to fail on ``input_data.file_path``.
    """
    await register_export_tools(mcp_server, adapter_cls(), mock_config)

    result = await (await _tool(mcp_server, f"export_{fmt}"))(
        input_data={"file_path": f"a.{fmt}", "format_type": fmt}
    )

    assert result["status"] == "success"
    assert f"a.{fmt}" in result["message"]


@pytest.mark.asyncio
async def test_export_tools_native_adapter_methods(mcp_server, mock_config):
    """Test export tools native adapter methods."""
    await register_export_tools(mcp_server, _ExportNativeAdapter(), mock_config)

    assert (
        await (await _tool(mcp_server, "export_step"))(
            input_data=ExportFileInput(file_path="a.step", format_type="step")
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "export_iges"))(
            input_data=ExportFileInput(file_path="a.igs", format_type="iges")
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "export_stl"))(
            input_data=ExportFileInput(file_path="a.stl", format_type="stl")
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "export_pdf"))(
            input_data=ExportFileInput(file_path="a.pdf", format_type="pdf")
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "export_dwg"))(
            input_data=ExportFileInput(file_path="a.dwg", format_type="dwg")
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "export_image"))(
            input_data=ExportImageInput(file_path="a.png", format_type="png")
        )
    )["status"] == "success"
    assert (
        await (await _tool(mcp_server, "batch_export"))(
            input_data=BatchExportInput(
                source_directory="src", output_directory="out", format_type="step"
            )
        )
    )["status"] == "success"


@pytest.mark.asyncio
async def test_a_file_export_without_format_type_uses_the_tools_own(
    mcp_server, mock_adapter, mock_config
) -> None:
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    mock_adapter.export_step = AsyncMock(
        return_value=Mock(is_success=True, data={}, execution_time=0.1)
    )
    tool = next(t.fn for t in await mcp_server.list_tools() if t.name == "export_step")

    result = await tool({"file_path": "C:/out/part.step"})

    assert result["status"] == "success"
    assert mock_adapter.export_step.call_args.args[0]["format_type"] == "step"
    assert ExportFileInput(file_path="C:/out/part.step").format_type is None


@pytest.mark.asyncio
async def test_stl_mesh_validation(mcp_server, mock_config):
    adapter = SimpleNamespace(export_file=AsyncMock())
    await register_export_tools(mcp_server, adapter, mock_config)
    export = await _tool(mcp_server, "export_stl")
    for bad in [
        {"file_path": "a.step"},
        {"quality": "high"},
        {"quality": "custom"},
        {"quality": "custom", "deviation_mm": 0.1},
        {"deviation_mm": 0.02},
        {"quality": "custom", "deviation_mm": -1, "angle_deg": 5},
        {"quality": "custom", "deviation_mm": 0.2, "angle_deg": 91},
        {"units": "feet"},
        {"binary": "false"},
        {"max_volume_error_pct": -1},
        {"max_volume_error_pct": float("nan")},
        {"unknown": True},
    ]:
        result = await export({"file_path": "a.stl", **bad})
        assert result["error_type"] == "invalid_input", result
    adapter.export_file.assert_not_awaited()


@pytest.mark.asyncio
async def test_stl_volume_limit(mcp_server, mock_config, tmp_path):
    from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()
    await register_export_tools(mcp_server, adapter, mock_config)
    export = await _tool(mcp_server, "export_stl")
    path = tmp_path / "box.stl"
    args = {"file_path": str(path), "max_volume_error_pct": 0.0}
    result = await export(args)
    assert result["export"]["triangles"] == 12
    assert result["export"]["stl_volume_mm3"] == 24000
    assert path.stat().st_size == 684
    ascii_result = await export(
        {
            **args,
            "quality": "custom",
            "deviation_mm": 0.01,
            "angle_deg": 5,
            "binary": False,
            "units": "cm",
        }
    )
    assert ascii_result["export"]["volume_error_pct"] == 0
    assert b"vertex 6 " in path.read_bytes()

    # Single precision inch coordinates round slightly. A zero limit catches
    # that difference after writing, without changing the mock's geometry.
    rounded = tmp_path / "inches.stl"
    rejected = await export({**args, "file_path": str(rounded), "units": "in"})
    assert rejected["error_type"] == "stl_volume_check", rejected
    assert rejected["data"]["volume_error_pct"] > 0
    assert rounded.stat().st_size == 684

    data = {"stl_volume_mm3": 24000, "triangles": 12}
    adapter.export_file = AsyncMock(return_value=_ok(data))
    unavailable = await export(args)
    assert unavailable["error_type"] == "stl_volume_check", unavailable
    data.update(model_volume_mm3=25000, volume_error_pct=4.0)
    failed = await export(args)
    assert failed["error_type"] == "stl_volume_check", failed
    assert all(
        word in failed["message"] for word in ("written", "24000", "25000", "fine")
    )
    assert failed["data"] == data
    assert path.exists()


@pytest.mark.asyncio
async def test_validate_export(mcp_server, mock_config, tmp_path):
    from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await register_export_tools(mcp_server, adapter, mock_config)
    validate = next(
        t.fn for t in await mcp_server.list_tools() if t.name == "validate_export"
    )
    path = str(tmp_path / "block.step")
    assert (await validate({"file_path": path}))["status"] == "error"
    assert (await validate({"file_path": path, "expected": {"volume_mm3": 1}}))[
        "status"
    ] == "error"
    await adapter.create_part()
    await adapter.export_file(path, "step")
    assert (await validate({"file_path": path}))["data"]["matches"]
    mesh = str(tmp_path / "block.stl")
    await adapter.export_file(mesh, "stl")
    result = await validate({"file_path": mesh, "expected": {"volume_mm3": 12000}})
    assert result["status"] == "success" and not result["data"]["matches"]
    assert (
        result["data"]["volume_error_pct"] == 100
        and result["data"]["triangle_count"] == 12
    )
    assert (await validate({"file_path": path, "volume_tolerance_pct": -1}))[
        "status"
    ] == "error"


# ---- extensions, views and replaced files --------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "wanted"),
    [
        ("export_step", ".step or .stp"),
        ("export_iges", ".igs or .iges"),
        ("export_pdf", ".pdf"),
        ("export_dwg", ".dwg"),
    ],
)
async def test_an_export_refuses_another_kind_of_file(
    mcp_server, mock_adapter, mock_config, tmp_path, tool, wanted
) -> None:
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    await mock_adapter.create_part("arm")
    mock_adapter.export_file = AsyncMock(wraps=mock_adapter.export_file)
    mine = tmp_path / "base.sldprt"
    mine.write_bytes(b"mine")

    result = await (await _tool(mcp_server, tool))({"file_path": str(mine)})

    assert result["error_type"] == "invalid_input"
    assert f"must end in {wanted}" in result["message"]
    mock_adapter.export_file.assert_not_awaited()
    assert mine.read_bytes() == b"mine"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("tool", "name"),
    [("export_step", "a.stp"), ("export_pdf", "a.pdf"), ("export_dwg", "a.dwg")],
)
async def test_an_export_says_when_it_replaced_a_file(
    mcp_server, mock_adapter, mock_config, tmp_path, tool, name
) -> None:
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    await mock_adapter.create_part("arm")
    fn, out = await _tool(mcp_server, tool), tmp_path / name

    first = await fn({"file_path": str(out)})
    out.write_bytes(b"earlier")
    again = await fn({"file_path": str(out)})

    assert first["status"] == "success" and "replaced_existing" not in first
    assert again["replaced_existing"] is True


def test_image_inputs() -> None:
    named = ExportImageInput(file_path="a.png", orientation="Front")
    both = ExportImageInput(
        file_path="a.png", orientation="iso", view_orientation="isometric"
    )
    assert named.view_orientation == "front"
    assert both.view_orientation == "isometric"
    assert ExportImageInput(output_path="a.PNG").view_orientation == "isometric"
    for fields, message in (
        (
            {"orientation": "front", "view_orientation": "top"},
            "name different views; give one",
        ),
        ({"view_orientation": "sideways"}, "view_orientation must be one of"),
        ({"file_path": None}, "file_path .* is required"),
        ({"file_path": "thesis.docx"}, "file_path must end in .png"),
    ):
        with pytest.raises(ValueError, match=message):
            ExportImageInput(**{"file_path": "a.png", **fields})


@pytest.mark.asyncio
async def test_export_image_uses_orientation_and_checks_the_model(
    mcp_server, mock_adapter, mock_config, tmp_path
) -> None:
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    await mock_adapter.create_part("arm")
    own = str(tmp_path / "arm.sldprt")
    await mock_adapter.save_file(own)
    export_image = await _tool(mcp_server, "export_image")
    out = str(tmp_path / "a.png")

    front = await export_image(
        {"file_path": out, "orientation": "front", "model_path": own}
    )
    other = await export_image({"file_path": out, "model_path": "C:/p/other.sldprt"})

    assert front["data"]["view"] == "front"
    assert other["error_type"] == "invalid_input"
    assert "is not the active document" in other["message"]


@pytest.mark.asyncio
async def test_export_image_says_when_the_view_was_refused(
    mcp_server, mock_adapter, mock_config
) -> None:
    await register_export_tools(mcp_server, mock_adapter, mock_config)
    mock_adapter.export_image = AsyncMock(
        return_value=_ok({"view": "current", "requested_view": "front"})
    )

    result = await (await _tool(mcp_server, "export_image"))({"file_path": "a.png"})

    assert "did not turn to the front view" in result["message"]
