r"""Pack and Go through the server's wrapped adapter, on real SolidWorks.

Two 40 x 30 x 20 mm blocks (one part file inserted twice) go into a saved
assembly. Through MCP, with the adapter wrapped in the circuit breaker as the
server runs it (the wrapper lacked the method until 2026-12-15):

- ``pack_and_go_assembly`` copies the assembly and its part into a new
  folder: both files are there and every save status is 0;
- the originals are still open, so SOLIDWORKS reads the copy's reference
  back as the open part (``masked_by_open``); once they are closed,
  ``list_references`` on the copy finds its one part inside the new folder,
  with nothing missing;
- packing into the same, now full, folder without ``overwrite`` is
  ``invalid_input``.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_pack_and_go.py::test_pack_an_assembly

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_static_simulation import _part_template


async def _wrapped_tools(adapter):  # noqa: ANN001, ANN202
    from fastmcp import FastMCP

    from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter
    from solidworks_mcp.tools import register_tools

    mcp = FastMCP("pack-live")
    await register_tools(mcp, CircuitBreakerAdapter(adapter), {})
    return {t.name: t.fn for t in await mcp.list_tools()}


@pytest.mark.asyncio
async def test_pack_an_assembly(scratch, tmp_path):
    from solidworks_mcp.adapters.base import ExtrusionParameters

    adapter = scratch.adapter
    part = str(tmp_path / "pack_block.SLDPRT")
    assembly = str(tmp_path / "pack_arm.SLDASM")
    assert (await adapter.create_part(template=_part_template())).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_rectangle(0, 0, 40, 30)).is_success
    assert (await adapter.exit_sketch()).is_success
    assert (await adapter.create_extrusion(ExtrusionParameters(depth=20))).is_success
    assert (await adapter.save_file(part)).is_success
    scratch.written_files.append(part)
    assert (await adapter.create_assembly()).is_success
    for z in (0.0, 0.06):
        assert (await adapter.insert_component(part, 0.0, 0.0, z)).is_success
    assert (await adapter.save_file(assembly)).is_success
    scratch.written_files.append(assembly)
    tools = await _wrapped_tools(adapter)

    out = tmp_path / "packed"
    packed = await tools["pack_and_go_assembly"](
        {"source_path": assembly, "target_dir": str(out)}
    )
    evidence("pack_and_go_assembly", packed)
    assert packed["status"] == "success", packed
    names = sorted(Path(f).name.lower() for f in packed["copied_files"])
    assert names == ["pack_arm.sldasm", "pack_block.sldprt"]
    assert packed["relinked"] == 1 and packed["references_checked"] == 1
    assert [Path(p).name for p in packed["masked_by_open"]] == ["pack_block.SLDPRT"]

    from solidworks_mcp.adapters.solidworks.com_utils import flag
    from solidworks_mcp.adapters.solidworks.document_references import _app

    app = _app(adapter)
    flag(adapter, app, "CloseDoc")
    for original in (assembly, part):
        app.CloseDoc(original)

    refs = await tools["list_references"](
        {"document_path": str(out / "pack_arm.SLDASM")}
    )
    evidence("references of the copy", refs)
    assert refs["status"] == "success", refs
    paths = [r["path"] for r in refs["data"]["references"]]
    assert paths and all(Path(p).parent.resolve() == out.resolve() for p in paths), (
        paths
    )
    assert refs["data"]["missing"] in (0, [])

    again = await tools["pack_and_go_assembly"](
        {"source_path": assembly, "target_dir": str(out)}
    )
    evidence("same folder without overwrite", again)
    assert again["status"] == "error" and again["error_type"] == "invalid_input"
