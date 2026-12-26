"""Tests for tool registration in ``solidworks_mcp.tools``."""

from __future__ import annotations

import pytest
from fastmcp import FastMCP

from solidworks_mcp.config import SolidWorksMCPConfig
from solidworks_mcp.tools import register_tools


async def _names(adapter, **settings) -> set[str]:
    mcp = FastMCP("t")
    config = SolidWorksMCPConfig(mock_solidworks=True, **settings)
    count = await register_tools(mcp, adapter, config)
    names = {tool.name for tool in await mcp.list_tools()}
    assert count == len(names)
    return names


@pytest.mark.asyncio
async def test_the_defaults_keep_every_tool(mock_adapter) -> None:
    assert len(await _names(mock_adapter)) == 381


@pytest.mark.asyncio
async def test_macros_can_be_turned_off(mock_adapter) -> None:
    """The setting existed, but execute_macro stayed available."""
    off = await _names(mock_adapter) - await _names(
        mock_adapter, enable_macro_recording=False
    )
    assert off == {"execute_macro", "generate_vba_macro_recorder"}


@pytest.mark.asyncio
async def test_design_tables_can_be_turned_off(mock_adapter) -> None:
    off = await _names(mock_adapter) - await _names(
        mock_adapter, enable_design_tables=False
    )
    assert off == {
        "create_design_table",
        "delete_design_table",
        "edit_design_table",
        "read_design_table",
    }


@pytest.mark.asyncio
async def test_analysis_can_be_turned_off(mock_adapter) -> None:
    kept = await _names(mock_adapter, enable_analysis_tools=False)
    off = await _names(mock_adapter) - kept
    assert {"calculate_mass_properties", "verify_model", "run_study"} <= off
    assert {"create_part", "save_file", "execute_macro"} <= kept
