"""get_model_info's rebuild state, on real SolidWorks.

A 60 x 40 x 10 mm block is built with the adapter's own tools; then, through
the MCP tools as an agent would call them:

- just built, ``get_model_info`` reports ``rebuild_status`` 0 and
  ``needs_rebuild`` false (both used to be null: the adapter called
  ``GetRebuildStatus``, which IModelDoc2 does not have);
- the depth changed through COM with no rebuild, it reports a rebuild is
  needed;
- after ``rebuild_model`` it is 0 and false again.

Run it with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_model_info.py::test_rebuild_status_follows_the_model

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_configurations import DEPTH, _block


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.file_management import register_file_management_tools
    from solidworks_mcp.tools.modeling import register_modeling_tools

    mcp = FastMCP("model-info-live")
    await register_modeling_tools(mcp, adapter, {})
    await register_file_management_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _info(tools: dict[str, Any], label: str) -> dict[str, Any]:
    result = await tools["get_model_info"]()
    info = result["model_info"]
    evidence(
        label,
        {
            k: info[k]
            for k in ("title", "feature_count", "rebuild_status", "needs_rebuild")
        },
    )
    return info


@pytest.mark.asyncio
async def test_rebuild_status_follows_the_model(scratch):
    adapter = scratch.adapter
    await _block(adapter)
    tools = await _tools(adapter)

    built = await _info(tools, "just built")
    assert built["rebuild_status"] == 0
    assert built["needs_rebuild"] is False

    # Change the depth without rebuilding (set_dimension would rebuild).
    dimension = adapter.currentModel.Parameter(DEPTH)
    dimension.SystemValue = 0.02
    stale = await _info(tools, "depth changed, not rebuilt")
    assert stale["rebuild_status"] in (1, 2)
    assert stale["needs_rebuild"] is True

    rebuilt = await tools["rebuild_model"]({})
    evidence("rebuild_model", rebuilt)
    after = await _info(tools, "after rebuild_model")
    assert after["rebuild_status"] == 0
    assert after["needs_rebuild"] is False
