"""Tools for SolidWorks MCP Server.

This module provides all the MCP tools for SolidWorks automation, organized by category.
"""

from typing import Any

from fastmcp import FastMCP
from loguru import logger

from .analysis import register_analysis_tools
from .automation import register_automation_tools
from .configurations import register_configuration_tools
from .design_tables import register_design_table_tools
from .docs_discovery import register_docs_discovery_tools
from .drawing import register_drawing_tools
from .drawing_analysis import register_drawing_analysis_tools
from .drawing_automation import register_drawing_automation_tools
from .engineering_data import register_engineering_data_tools
from .export import register_export_tools
from .file_management import register_file_management_tools
from .macro_recording import register_macro_recording_tools
from .modeling import register_modeling_tools
from .part_features import register_part_feature_tools
from .server_admin import register_server_admin_tools
from .sheet_metal import register_sheet_metal_tools
from .simulation import register_simulation_tools
from .sketching import register_sketching_tools
from .surfacing import register_surfacing_tools
from .template_management import register_template_management_tools
from .vba_generation import register_vba_generation_tools
from .weldments import register_weldment_tools


async def register_tools(mcp: FastMCP, adapter: Any, config: Any) -> int:
    """Register all SolidWorks MCP tools.

    Args:
        mcp (FastMCP): The mcp value.
        adapter (Any): Adapter instance used for the operation.
        config (Any): Configuration values for the operation.

    Returns:
        int: The computed numeric result.
    """
    logger.info("Registering SolidWorks MCP tools...")

    # Register tool categories; the enable_* settings leave whole groups out
    await register_modeling_tools(mcp, adapter, config)
    await register_part_feature_tools(mcp, adapter, config)
    await register_configuration_tools(mcp, adapter, config)
    if getattr(config, "enable_design_tables", True):
        await register_design_table_tools(mcp, adapter, config)
    await register_sketching_tools(mcp, adapter, config)
    await register_drawing_tools(mcp, adapter, config)
    await register_drawing_analysis_tools(mcp, adapter, config)
    await register_drawing_automation_tools(mcp, adapter, config)
    await register_engineering_data_tools(mcp, adapter, config)
    await register_sheet_metal_tools(mcp, adapter, config)
    await register_weldment_tools(mcp, adapter, config)
    await register_surfacing_tools(mcp, adapter, config)
    if getattr(config, "enable_analysis_tools", True):
        await register_analysis_tools(mcp, adapter, config)
    await register_export_tools(mcp, adapter, config)
    await register_automation_tools(mcp, adapter, config)
    await register_file_management_tools(mcp, adapter, config)
    await register_vba_generation_tools(mcp, adapter, config)
    await register_template_management_tools(mcp, adapter, config)
    if getattr(config, "enable_macro_recording", True):
        await register_macro_recording_tools(mcp, adapter, config)
    else:
        mcp.local_provider.remove_tool("generate_vba_macro_recorder")
    await register_docs_discovery_tools(mcp, adapter, config)
    await register_server_admin_tools(mcp, adapter, config)
    if getattr(config, "enable_analysis_tools", True):
        await register_simulation_tools(mcp, adapter, config)

    tool_count = len(await mcp.list_tools())

    logger.info(f"Registered {tool_count} SolidWorks tools")
    return tool_count


__all__ = [
    "register_tools",
]
