"""Tests for SolidWorks template management tools."""

from unittest.mock import AsyncMock, Mock

import pytest

from solidworks_mcp.tools.template_management import (
    TemplateComparisonInput,
    register_template_management_tools,
)


class TestTemplateManagementTools:
    """Test suite for template management tools."""

    @pytest.mark.asyncio
    async def test_register_template_management_tools(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test that template management tools register correctly."""
        tool_count = await register_template_management_tools(
            mcp_server, mock_adapter, mock_config
        )
        assert tool_count == 2

    @pytest.mark.asyncio
    async def test_compare_templates_success(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test successful template comparison."""
        await register_template_management_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.compare_templates = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "template1": "old_template.prtdot",
                    "template2": "new_template.prtdot",
                    "differences_found": 8,
                    "similarity_percentage": 75.5,
                    "added_properties": ["MaterialDensity", "CostCenter"],
                    "removed_properties": ["OldRevision"],
                    "modified_properties": ["Description", "PartNumber", "Author"],
                    "identical_properties": [
                        "Title",
                        "Subject",
                        "Keywords",
                        "Comments",
                    ],
                    "comparison_details": {
                        "units_different": False,
                        "dimensions_different": True,
                        "materials_different": False,
                        "custom_properties_different": True,
                    },
                },
                execution_time=0.9,
            )
        )

        input_data = TemplateComparisonInput(
            template1_path="templates/old_template.prtdot",
            template2_path="templates/new_template.prtdot",
            comparison_depth="Detailed",
            include_properties=True,
            include_dimensions=True,
            include_materials=True,
        )

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "compare_templates":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert result["data"]["differences_found"] == 8
        assert result["data"]["similarity_percentage"] == 75.5
        assert "MaterialDensity" in result["data"]["added_properties"]
        assert (
            result["data"]["comparison_details"]["custom_properties_different"] is True
        )
        mock_adapter.compare_templates.assert_called_once()

    @pytest.mark.asyncio
    async def test_list_template_library_success(
        self, mcp_server, mock_adapter, mock_config
    ):
        """Test successful template library listing."""
        await register_template_management_tools(mcp_server, mock_adapter, mock_config)

        mock_adapter.list_template_library = AsyncMock(
            return_value=Mock(
                is_success=True,
                data={
                    "library_name": "Engineering Templates",
                    "total_templates": 25,
                    "categories": [
                        "Mechanical Parts",
                        "Electrical",
                        "Structural",
                        "Assemblies",
                    ],
                    "templates": [
                        {
                            "id": "TPL_001",
                            "name": "Standard Part Template",
                            "category": "Mechanical Parts",
                            "version": "2.1",
                            "created": "2024-01-15",
                            "tags": ["Standard", "Engineering"],
                        },
                        {
                            "id": "TPL_002",
                            "name": "Assembly Template",
                            "category": "Assemblies",
                            "version": "1.8",
                            "created": "2024-02-10",
                            "tags": ["Assembly", "Standard"],
                        },
                        # ... more templates
                    ],
                    "library_size": "12.5 MB",
                    "last_updated": "2024-03-15",
                },
                execution_time=0.4,
            )
        )

        input_data = {
            "library_path": "C:\\Templates\\Library\\",
            "filter_category": "",
            "filter_tags": [],
            "sort_by": "created_date",
            "sort_order": "desc",
            "include_details": True,
        }

        tool_func = None
        for tool in await mcp_server.list_tools():
            if tool.name == "list_template_library":
                tool_func = tool.fn
                break

        assert tool_func is not None
        result = await tool_func(input_data=input_data)

        assert result["status"] == "success"
        assert result["data"]["total_templates"] == 25
        assert len(result["data"]["categories"]) == 4
        assert "Mechanical Parts" in result["data"]["categories"]
        assert len(result["data"]["templates"]) >= 2
        mock_adapter.list_template_library.assert_called_once()

    @pytest.mark.asyncio
    async def test_compare_templates_reads_real_files(
        self, mcp_server, mock_config, tmp_path
    ):
        """compare_templates reports honest filesystem facts (existence,
        size, byte-identical check) instead of a fabricated similarity
        score, when no adapter can parse template internals."""
        await register_template_management_tools(mcp_server, object(), mock_config)

        compare_tool = next(
            t.fn for t in await mcp_server.list_tools() if t.name == "compare_templates"
        )

        tpl_a = tmp_path / "a.prtdot"
        tpl_b = tmp_path / "b.prtdot"
        tpl_a.write_bytes(b"template content")
        tpl_b.write_bytes(b"template content")

        identical = await compare_tool(
            input_data=TemplateComparisonInput(
                template1_path=str(tpl_a), template2_path=str(tpl_b)
            )
        )
        assert identical["status"] == "success"
        assert identical["comparison"]["identical"] is True

        tpl_b.write_bytes(b"different template content")
        different = await compare_tool(
            input_data=TemplateComparisonInput(
                template1_path=str(tpl_a), template2_path=str(tpl_b)
            )
        )
        assert different["status"] == "success"
        assert different["comparison"]["identical"] is False

    @pytest.mark.unit
    def test_template_comparison_input_validation(self):
        """Test input validation for template comparison."""
        # Valid input
        valid_input = TemplateComparisonInput(
            template1_path="template1.prtdot", template2_path="template2.prtdot"
        )
        assert valid_input.template1_path == "template1.prtdot"
        assert valid_input.template2_path == "template2.prtdot"

        # Test optional parameters
        full_input = TemplateComparisonInput(
            template1_path="template1.prtdot",
            template2_path="template2.prtdot",
            comparison_depth="Detailed",
            include_properties=True,
            include_dimensions=False,
        )
        assert full_input.comparison_depth == "Detailed"
        assert full_input.include_properties is True
        assert full_input.include_dimensions is False


class TestTemplateManagementBranchCoverage:
    """Additional branch coverage for template management tools."""

    @pytest.mark.asyncio
    async def test_list_template_library_refuses_without_adapter(
        self, mcp_server, mock_config
    ):
        """list_template_library has no local registry to filter/sort, so it
        must refuse rather than inventing a filtered/sorted template list."""
        await register_template_management_tools(mcp_server, object(), mock_config)
        tool = next(
            t.fn
            for t in await mcp_server.list_tools()
            if t.name == "list_template_library"
        )

        usage_sorted = await tool(
            input_data={
                "category": "drawings",
                "search_term": "ISO",
                "sort_by": "usage",
            }
        )
        date_sorted = await tool(
            input_data={
                "category": "all",
                "search_term": "Template",
                "sort_by": "date",
            }
        )

        assert usage_sorted["status"] == "error"
        assert "does not support list_template_library" in usage_sorted["message"]
        assert date_sorted["status"] == "error"
        assert "does not support list_template_library" in date_sorted["message"]
