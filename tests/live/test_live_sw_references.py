r"""List and repoint document references (add-reference-repair), on real SolidWorks.

A 40 x 30 x 20 mm block and a 30 x 30 x 10 mm plate are built and saved,
and an assembly holding the block is saved; all three are closed. The tools
go through MCP as an agent would call them:

- `list_references` on the closed assembly names the block, present;
- the block file is renamed: it is listed as missing;
- `replace_reference` points the assembly at the plate; the references read
  back the plate, nothing missing; replacing it again is refused (not
  referenced any more);
- the assembly opens with the plate as its component; replacing while it
  is open is refused.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\scripts\live_demo.ps1 `
        -Test tests/live/test_live_sw_references.py::test_a_moved_part_is_repointed

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import os
from typing import Any

import pytest

from tests.live.evidence import evidence
from tests.live.test_live_sw_component_mass import _part
from tests.live.test_live_sw_surface_finish import _call


async def _tools(adapter: Any) -> dict[str, Any]:
    from fastmcp import FastMCP

    from solidworks_mcp.tools.file_management import register_file_management_tools

    mcp = FastMCP("references-live")
    await register_file_management_tools(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


def _close(adapter: Any, *titles: str) -> None:
    for title in titles:
        adapter._attempt(lambda t=title: adapter.swApp.CloseDoc(t))


@pytest.mark.asyncio
async def test_a_moved_part_is_repointed(scratch, tmp_path):
    from solidworks_mcp.adapters.solidworks.io import _component_pairs, _sw_type_info

    adapter = scratch.adapter
    tools = await _tools(adapter)
    block = str(tmp_path / "ref_block.SLDPRT")
    plate = str(tmp_path / "ref_plate.SLDPRT")
    asm = str(tmp_path / "ref_asm.SLDASM")
    await _part(scratch, block, 40, 30, 20)
    await _part(scratch, plate, 30, 30, 10)
    assert (await adapter.create_assembly()).is_success
    assert (await adapter.insert_component(block, 0.0, 0.0, 0.0)).is_success
    assert (await adapter.save_file(asm)).is_success
    scratch.written_files.append(asm)
    _close(adapter, "ref_asm", "ref_block", "ref_plate")

    present = await _call(
        tools["list_references"], {"document_path": asm}, "references of the assembly"
    )
    moved = block.replace("ref_block", "ref_block_moved")
    os.rename(block, moved)
    scratch.written_files.append(moved)
    broken = await _call(
        tools["list_references"], {"document_path": asm}, "after moving the block"
    )
    fixed = await _call(
        tools["replace_reference"],
        {"document_path": asm, "old_reference": block, "new_reference": plate},
        "replace the block with the plate",
    )
    again = await _call(
        tools["replace_reference"],
        {"document_path": asm, "old_reference": block, "new_reference": plate},
        "replace the block again",
    )
    opened = await adapter.open_model(asm)
    assert opened.is_success, opened.error
    asmdoc = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
    components = {
        name: adapter._attempt(lambda c=comp: c.GetPathName())
        for name, comp in _component_pairs(adapter, asmdoc)
    }
    evidence("components after opening", components)
    while_open = await _call(
        tools["replace_reference"],
        {"document_path": asm, "old_reference": plate, "new_reference": moved},
        "replace while the assembly is open",
    )

    assert present["data"]["references"][0]["path"].lower() == block.lower()
    assert present["data"]["missing"] == []
    assert [p.lower() for p in broken["data"]["missing"]] == [block.lower()]
    assert fixed["status"] == "success", fixed
    assert [r["path"].lower() for r in fixed["data"]["references"]] == [plate.lower()]
    assert fixed["data"]["missing"] == []
    assert again["status"] == "error" and again["error_type"] == "not_found"
    assert [p.lower() for p in components.values()] == [plate.lower()]
    assert while_open["status"] == "error", while_open
    assert "is open in SOLIDWORKS" in while_open["message"]
